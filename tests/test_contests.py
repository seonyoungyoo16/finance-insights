import json,tempfile,threading,unittest
from pathlib import Path
from datetime import datetime
from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from backend.contest_sources import Collection,SEOUL,is_accepting
from backend.contests import ContestCatalogue,public_row
from backend.participation import ParticipationBoard
from backend.pc_bridge import PublicCatalogue,handler_for,ORIGIN
from backend.server import SummaryService,handler_for as public_handler

ROW={'name':'검증용 AI 공모전','source':'위비티','sourceUrl':'https://www.wevity.com/?mode=contest&c=find&idx=12345','start':'2026-01-01','end':'2099-01-30','listedOpen':True,'aiRelated':True,'poster':None}
SEED={'results':{'wevity':{'contests':[ROW],'state':'ok'}}}
CURATED={**ROW,'name':'사랑의열매 배분사업 아이디어 공모전','source':'사랑의열매','organizer':'사회복지공동모금회','sourceUrl':'https://www.chest-contest.co.kr/info.asp','homepage':'https://www.chest-contest.co.kr/','aiRelated':False}

class UnitTests(unittest.TestCase):
    def test_curated_non_ai_contest_survives_refresh_and_restart(self):
        seed={**json.loads(json.dumps(SEED)),'curatedContests':[CURATED]}
        board=ContestCatalogue(seed,collector=lambda *_:Collection())
        board.collect()
        view=board.view()
        self.assertEqual([r['sourceUrl'] for r in view['contests']],[CURATED['sourceUrl']])
        self.assertFalse(view['contests'][0]['aiRelated'])
        self.assertEqual(next(s for s in view['sources'] if s['name']=='사랑의열매')['count'],1)
        self.assertEqual(ContestCatalogue(seed).view()['contests'][0]['sourceUrl'],CURATED['sourceUrl'])
    def test_curated_expiry_deduplication_and_private_fields(self):
        row={**CURATED,'end':'2026-12-06','participation':{'status':'submitted'},'token':'fixture-secret'}
        seed={**SEED,'curatedContests':[row,row]}
        board=ContestCatalogue(seed,now=lambda:datetime(2026,12,5,tzinfo=SEOUL))
        current=[r for r in board.view()['contests'] if r['sourceUrl']==row['sourceUrl']]
        self.assertEqual(len(current),1);self.assertNotIn('participation',current[0]);self.assertNotIn('token',current[0])
        board.now=lambda:datetime(2026,12,7,tzinfo=SEOUL)
        self.assertNotIn(row['sourceUrl'],[r['sourceUrl'] for r in board.view()['contests']])
    def test_published_curated_entry_matches_static_and_api_views(self):
        seed=json.loads((Path(__file__).parent.parent/'docs/contests.json').read_text(encoding='utf-8'))
        curated=seed['curatedContests']
        self.assertEqual(len(curated),1);self.assertFalse(curated[0]['aiRelated'])
        self.assertEqual(curated[0]['end'],'2027-01-15')
        for row in curated:
            self.assertEqual(row,public_row(row))
            self.assertTrue(any(r['sourceUrl']==row['sourceUrl'] for r in seed['view']['contests']))
            view=ContestCatalogue(seed,now=lambda:datetime(2026,12,5,tzinfo=SEOUL)).view()
            self.assertTrue(any(r['sourceUrl']==row['sourceUrl'] for r in view['contests']))
    def test_acceptance_boundary(self):
        now=datetime(2026,12,4,12,tzinfo=SEOUL)
        self.assertTrue(is_accepting(ROW,now))
        self.assertFalse(is_accepting({**ROW,'end':'2026-12-03'},now))
        self.assertFalse(is_accepting({**ROW,'closesAt':now.isoformat()},now))
        self.assertFalse(is_accepting({**ROW,'opensAt':'2026-12-05T00:00:00+09:00'},now))
    def test_public_fields_remove_personal_data(self):
        safe=public_row({**ROW,'participation':{'status':'participating'},'settings':{},'token':'fixture','poster':'/posters/local-file.jpg'})
        self.assertNotIn('participation',safe);self.assertNotIn('token',safe);self.assertNotIn('settings',safe);self.assertIsNone(safe['poster'])
    def test_refresh_single_worker_and_keep_previous_on_failure(self):
        entered=threading.Event();release=threading.Event();calls=[]
        def collector(key,*_):
            calls.append(key);entered.set();release.wait(3)
            if key=='wevity':raise OSError('source failed')
            return Collection()
        board=ContestCatalogue(json.loads(json.dumps(SEED)),collector=collector,cooldown=0)
        self.assertTrue(board.refresh());self.assertTrue(entered.wait(1));self.assertFalse(board.refresh())
        release.set()
        for _ in range(100):
            if not board.running:break
            threading.Event().wait(.01)
        self.assertFalse(board.running);self.assertEqual(len(calls),5)
        view=board.view();self.assertEqual(len(view['contests']),1);self.assertEqual(next(s for s in view['sources'] if s['key']=='wevity')['state'],'error')
    def test_static_seed_contains_no_private_fields(self):
        seed=json.loads((Path(__file__).parent.parent/'docs/contests.json').read_text(encoding='utf-8'))
        for source in seed['results'].values():
            for row in source['contests']:
                self.assertNotIn('participation',row);self.assertNotIn('settings',row)
                self.assertFalse((row.get('poster') or '').startswith('/'))

class FakeTickTick:
    def __init__(self):self.sent=[]
    def status(self):pass
    def send(self,value):self.sent.append(value);return ['fixture-deadline','fixture-preparation']

class PcHttpIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.client=FakeTickTick();self.store=ParticipationBoard(self.temp.name,client=self.client)
        public=ContestCatalogue(json.loads(json.dumps(SEED))).view()
        self.catalogue=PublicCatalogue({'view':public},remote=False)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),handler_for(self.store,self.catalogue,'test-private-code-123456'))
        self.worker=threading.Thread(target=self.server.serve_forever,daemon=True);self.worker.start();self.base='http://127.0.0.1:'+str(self.server.server_port)
    def tearDown(self):self.server.shutdown();self.server.server_close();self.worker.join();self.store.close();self.temp.cleanup()
    def request(self,path,payload=None,token='test-private-code-123456',origin=ORIGIN,method=None):
        req=Request(self.base+path,data=json.dumps(payload).encode() if payload is not None else None,method=method,headers={'Content-Type':'application/json','Authorization':'Bearer '+token,'Origin':origin})
        try:
            with urlopen(req) as response:return response.status,json.load(response),response.headers
        except HTTPError as error:
            with error:return error.code,json.load(error),error.headers
    def test_cors_auth_and_unknown_paths(self):
        self.assertEqual(self.request('/v1/board',token='')[0],401)
        self.assertEqual(self.request('/v1/board',origin='https://other.test')[0],403)
        self.assertEqual(self.request('/v1/secret')[0],404)
        status,body,headers=self.request('/v1/connect',{})
        self.assertEqual(status,200);self.assertTrue(body['ok']);self.assertEqual(headers['Access-Control-Allow-Origin'],ORIGIN)
    def test_curated_contest_http_to_submitted_journal_and_native_contract(self):
        board=ContestCatalogue({**json.loads(json.dumps(SEED)),'curatedContests':[CURATED]})
        self.catalogue.value=board.view()
        status,value,_=self.request('/v1/participation',{'sourceUrl':CURATED['sourceUrl'],'status':'submitted'})
        self.assertEqual(status,202)
        self.store.sync_once()
        self.assertEqual(self.client.sent[0]['status'],'submitted')
        self.assertEqual(self.client.sent[0]['deadline']['date'],CURATED['end'])
        persisted=ParticipationBoard(self.temp.name,client=self.client)
        try:self.assertEqual(persisted.view()['records'][0]['status'],'submitted')
        finally:persisted.close()
        status,value,_=self.request('/v1/board')
        row=next(r for r in value['contests'] if r['sourceUrl']==CURATED['sourceUrl'])
        self.assertEqual(row['participation']['syncState'],'synced')
        self.assertNotIn('participation',next(r for r in board.view()['contests'] if r['sourceUrl']==CURATED['sourceUrl']))
    def test_browser_http_to_journal_to_ticktick_contract(self):
        body={'sourceUrl':ROW['sourceUrl'],'status':'participating','preparationStart':'2099-01-29T10:00','workMinutes':60}
        status,value,_=self.request('/v1/participation',body);self.assertEqual(status,202)
        self.assertEqual(value['contests'][0]['participation']['status'],'participating')
        self.store.sync_once();self.assertEqual(self.client.sent[0]['preparation']['workMinutes'],60)
        status,value,_=self.request('/v1/board');self.assertEqual(value['contests'][0]['participation']['syncState'],'synced')
        self.assertEqual(self.store.record_for(ROW['sourceUrl'])['name'],ROW['name'])
        self.assertEqual(set(value['ticktick']),{'connected','checked','pending','direction'})
    def test_invalid_input_and_deadline_never_save(self):
        for body in [{'sourceUrl':ROW['sourceUrl'],'status':'invalid'},{'sourceUrl':ROW['sourceUrl'],'status':'participating','preparationStart':'2099-01-30T23:58','workMinutes':60}]:
            self.assertEqual(self.request('/v1/participation',body)[0],400)
        self.assertEqual(self.request('/v1/participation',{'sourceUrl':'https://example.test/unknown','status':'participating'})[0],404)
        self.assertEqual(self.store.view()['records'],[])
    def test_public_api_never_exposes_private_journal(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),public_handler(SummaryService([],'fixture'),set(),ContestCatalogue(SEED)))
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        try:
            with urlopen('http://127.0.0.1:'+str(server.server_port)+'/v1/contests') as response:value=json.load(response)
            self.assertNotIn('participation',value['contests'][0]);self.assertFalse(value['pcConnected'])
        finally:server.shutdown();server.server_close();worker.join()

if __name__=='__main__':unittest.main()
