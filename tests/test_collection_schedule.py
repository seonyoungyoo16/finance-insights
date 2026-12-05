import json,tempfile,threading,unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from backend.contest_sources import Collection,SEOUL
from backend.contests import ContestCatalogue
from backend.collect_daily import run
from backend.server import SummaryService,handler_for,fetch_seed,follow_published

NOW=datetime(2026,12,5,7,0,tzinfo=SEOUL)
ROW={'name':'검증용 AI 공모전','source':'위비티','sourceUrl':'https://www.wevity.com/?mode=contest&c=find&idx=12345','start':'2026-01-01','end':'2099-01-30','listedOpen':True,'aiRelated':True,'poster':None}
NEW={**ROW,'name':'새로 올라온 AI 공모전','sourceUrl':'https://www.wevity.com/?mode=contest&c=find&idx=67890'}
CURATED={**ROW,'name':'사랑의열매 배분사업 아이디어 공모전','source':'사랑의열매','sourceUrl':'https://www.chest-contest.co.kr/info.asp','aiRelated':False}
OLD_TIME='2026-12-04T08:00:00+09:00'

def seed(time=OLD_TIME,rows=(ROW,)):
    return {'results':{'wevity':{'contests':list(rows),'state':'ok','message':None,'collected_at':time}},'curatedContests':[CURATED]}

def collector(key,*_):
    if key=='wevity':return Collection(records=[dict(ROW),dict(NEW)])
    if key=='detizen':raise OSError('fixture outage')
    return Collection()

class ScheduledCollectionTests(unittest.TestCase):
    def write(self,value):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        path=Path(folder.name)/'contests.json';path.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8');return path
    def test_daily_run_publishes_new_contests_keeps_curated_and_marks_failures(self):
        path=self.write(seed())
        self.assertEqual(run(path,collector=collector,now=lambda:NOW),0)
        value=json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(set(value),{'results','view','curatedContests'})
        urls={r['sourceUrl'] for r in value['view']['contests']}
        self.assertIn(NEW['sourceUrl'],urls);self.assertIn(CURATED['sourceUrl'],urls)
        self.assertEqual(value['view']['collectedAt'],NOW.isoformat(timespec='seconds'))
        self.assertFalse(value['view']['running'])
        self.assertEqual(value['results']['detizen']['state'],'error')
        self.assertEqual(value['curatedContests'][0]['sourceUrl'],CURATED['sourceUrl'])
        # The published file is also a valid seed for the server and the next run.
        self.assertEqual(len(ContestCatalogue(value,now=lambda:NOW).view()['contests']),3)
    def test_daily_run_keeps_previous_file_when_every_source_fails(self):
        path=self.write(seed());before=path.read_text(encoding='utf-8')
        def broken(*_):raise OSError('fixture outage')
        self.assertEqual(run(path,collector=broken,now=lambda:NOW),1)
        self.assertEqual(path.read_text(encoding='utf-8'),before)

class PublishedSnapshotTests(unittest.TestCase):
    def test_adopt_only_newer_valid_snapshots(self):
        board=ContestCatalogue(seed(),now=lambda:NOW)
        self.assertFalse(board.adopt(seed(OLD_TIME,[NEW])))
        self.assertFalse(board.adopt({'results':{'wevity':{'contests':'broken'}}}))
        self.assertFalse(board.adopt(None))
        newer=seed('2026-12-05T07:05:00+09:00',[ROW,{**NEW,'participation':{'status':'submitted'}}])
        self.assertTrue(board.adopt(newer))
        view=board.view()
        self.assertEqual(view['collectedAt'],'2026-12-05T07:05:00+09:00')
        row=next(r for r in view['contests'] if r['sourceUrl']==NEW['sourceUrl'])
        self.assertNotIn('participation',row)
    def test_adopt_never_replaces_a_running_refresh(self):
        board=ContestCatalogue(seed(),now=lambda:NOW);board.running=True
        self.assertFalse(board.adopt(seed('2026-12-05T07:05:00+09:00',[NEW])))

class PublishedFollowIntegrationTests(unittest.TestCase):
    """Real HTTP: published snapshot host -> follower -> public API view."""
    def setUp(self):
        body=json.dumps(seed('2026-12-05T07:05:00+09:00',[ROW,NEW])).encode()
        class Published(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        self.board=ContestCatalogue(seed(),now=lambda:NOW)
        self.servers=[ThreadingHTTPServer(('127.0.0.1',0),Published),ThreadingHTTPServer(('127.0.0.1',0),handler_for(SummaryService([],'fixture-private-code'),{'https://seonyoungyoo16.github.io'},self.board))]
        self.workers=[threading.Thread(target=s.serve_forever,daemon=True) for s in self.servers]
        for worker in self.workers:worker.start()
        self.published,self.api=['http://127.0.0.1:'+str(s.server_port) for s in self.servers]
    def tearDown(self):
        for server in self.servers:server.shutdown();server.server_close()
        for worker in self.workers:worker.join()
    def post_refresh(self):
        req=Request(self.api+'/v1/contest-refresh',data=b'{}',method='POST',headers={'Authorization':'Bearer fixture-private-code','Content-Type':'application/json'})
        try:
            with urlopen(req) as response:return response.status,json.load(response)
        except HTTPError as error:
            with error:return error.code,json.load(error)
    def test_api_serves_the_newer_published_snapshot(self):
        follow_published(self.board,self.published+'/contests.json',fetch=fetch_seed,rounds=1)
        with urlopen(self.api+'/v1/contests') as response:value=json.load(response)
        self.assertEqual(value['collectedAt'],'2026-12-05T07:05:00+09:00')
        self.assertIn(NEW['sourceUrl'],{r['sourceUrl'] for r in value['contests']})
    def test_duplicate_refresh_is_reported_as_conflict(self):
        self.board.running=True
        status,value=self.post_refresh()
        self.assertEqual(status,409);self.assertIn('이미 공모전을 수집',value['error']);self.assertTrue(value['running'])
    def test_unreachable_published_host_keeps_current_list(self):
        follow_published(self.board,'http://127.0.0.1:9/contests.json',rounds=1)
        self.assertEqual(self.board.view()['collectedAt'],OLD_TIME)

if __name__=='__main__':unittest.main()
