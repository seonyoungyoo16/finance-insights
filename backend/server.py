"""A small finance-only API. No local application or filesystem endpoints."""
import hmac
import json
import os
from pathlib import Path
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import sleep
from urllib.request import ProxyHandler, Request, build_opener
from .provider import NoRedirect, fetch_body, summarize

ROOT=Path(__file__).resolve().parent.parent
# The daily collection commits this file; raw GitHub serves it without waiting for a Pages build.
PUBLISHED_CONTESTS='https://raw.githubusercontent.com/seonyoungyoo16/finance-insights/main/docs/contests.json'
SEED_LIMIT=4*1024*1024

def fetch_seed(url):
    with build_opener(ProxyHandler({}),NoRedirect()).open(Request(url,headers={'User-Agent':'ContestBoard/0.1'}),timeout=15) as response:
        raw=response.read(SEED_LIMIT+1)
    if len(raw)>SEED_LIMIT: raise ValueError('Published contest list is too large')
    return json.loads(raw)

def follow_published(contests, url, *, fetch=fetch_seed, interval=3*3600, rounds=None):
    """Adopt newer scheduled collections so a long-running or restarted server is not stuck on its image."""
    count=0
    while rounds is None or count<rounds:
        try: contests.adopt(fetch(url))
        except (OSError,ValueError): pass
        count+=1
        if rounds is None or count<rounds: sleep(interval)

class Rejected(Exception):
    def __init__(self,status,message): self.status,self.message=status,message

class SummaryService:
    def __init__(self, catalogue, token, *, reader=fetch_body, model=summarize, daily_limit=100):
        self.catalogue={r['url']:r for r in catalogue}
        self.cache={u:r for u,r in self.catalogue.items() if r.get('summary')}
        self.token=token; self.reader=reader; self.model=model; self.daily_limit=daily_limit
        self.lock=threading.Lock(); self.busy=set(); self.calls=0; self.day=''

    def authorize(self, authorization):
        if not self.token or not hmac.compare_digest(authorization.encode(), ('Bearer '+self.token).encode()):
            raise Rejected(401,'요약 연결 코드를 확인해 주세요.')

    def run(self,url):
        if not isinstance(url,str) or url not in self.catalogue:
            raise Rejected(400,'목록에 저장된 공개 자료만 요약할 수 있습니다.')
        with self.lock:
            if url in self.cache: return self.cache[url]
            if url in self.busy: raise Rejected(429,'같은 자료를 요약하고 있습니다. 잠시 후 다시 확인해 주세요.')
            if len(self.busy)>=2: raise Rejected(429,'진행 중인 요약을 마친 뒤 다시 확인해 주세요.')
            day=datetime.now(timezone.utc).date().isoformat()
            if day!=self.day: self.day,self.calls=day,0
            if self.calls>=self.daily_limit: raise Rejected(429,'오늘의 요약 한도에 도달했습니다. 저장된 요약은 계속 볼 수 있습니다.')
            self.calls+=1; self.busy.add(url)
        try:
            row=self.catalogue[url]
            result={**row,**self.model(row['title'],self.reader(url)),'workState':'done'}
            with self.lock: self.cache[url]=result
            return result
        except Rejected: raise
        except Exception:
            # Provider exceptions and bodies may contain credentials or publisher HTML.
            raise Rejected(502,'공개 본문 또는 요약을 확인하지 못했습니다. 원문을 읽거나 이 페이지를 다시 확인해 주세요.') from None
        finally:
            with self.lock: self.busy.discard(url)

def handler_for(service, origins, contests=None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def permitted(self):
            origin=self.headers.get('Origin')
            return not origin or origin in origins
        def reply(self,status,payload):
            body=json.dumps(payload,ensure_ascii=False).encode()
            self.send_response(status)
            origin=self.headers.get('Origin')
            if origin in origins: self.send_header('Access-Control-Allow-Origin',origin)
            self.send_header('Vary','Origin'); self.send_header('Cache-Control','no-store')
            self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Content-Length',str(len(body)))
            self.end_headers(); self.wfile.write(body)
        def do_OPTIONS(self):
            if not self.permitted(): return self.reply(403,{'error':'허용되지 않은 출처입니다.'})
            self.send_response(204)
            self.send_header('Access-Control-Allow-Origin',self.headers.get('Origin',''))
            self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS')
            self.send_header('Access-Control-Allow-Headers','Authorization,Content-Type')
            self.send_header('Vary','Origin'); self.send_header('Content-Length','0'); self.end_headers()
        def do_GET(self):
            if self.path=='/v1/contests' and contests:return self.reply(200,contests.view())
            if self.path!='/health': return self.reply(404,{'error':'경로를 찾지 못했습니다.'})
            return self.reply(200,{'ok':True,'model':'claude-haiku-5-5','catalogue':len(service.catalogue),'configured':bool(service.token and os.environ.get('ANTHROPIC_API_KEY'))})
        def do_POST(self):
            try:
                if not self.permitted(): raise Rejected(403,'허용되지 않은 출처입니다.')
                if self.path not in {'/v1/summary','/v1/connect','/v1/contest-refresh'}: raise Rejected(404,'경로를 찾지 못했습니다.')
                service.authorize(self.headers.get('Authorization',''))
                if self.path=='/v1/connect': return self.reply(200,{'ok':True})
                if self.path=='/v1/contest-refresh' and contests:
                    if contests.refresh(): return self.reply(202,contests.view())
                    message='이미 공모전을 수집하고 있습니다. 끝나면 목록이 자동으로 갱신됩니다.' if contests.view()['running'] else '방금 수집을 마쳤습니다. 잠시 후 다시 시도해 주세요.'
                    return self.reply(409,{**contests.view(),'error':message})
                try: size=int(self.headers.get('Content-Length','0'))
                except ValueError: size=0
                if not 1<=size<=4096 or self.headers.get('Content-Type','').split(';')[0]!='application/json':
                    raise Rejected(400,'올바른 자료 요청이 필요합니다.')
                try: payload=json.loads(self.rfile.read(size))
                except (ValueError,UnicodeError): raise Rejected(400,'올바른 자료 요청이 필요합니다.')
                if not isinstance(payload,dict) or set(payload)!={'url'}: raise Rejected(400,'자료 URL 한 개가 필요합니다.')
                return self.reply(200,service.run(payload['url']))
            except Rejected as error: return self.reply(error.status,{'error':error.message})
    return Handler

def main():
    from .contests import ContestCatalogue
    data=json.loads((ROOT/'docs/data.json').read_text(encoding='utf-8'))
    service=SummaryService(data['items'],os.environ.get('SUMMARY_ACCESS_TOKEN',''),daily_limit=int(os.environ.get('DAILY_SUMMARY_LIMIT','100')))
    origins=set(os.environ.get('ALLOWED_ORIGINS','https://seonyoungyoo16.github.io').split(','))
    contests=ContestCatalogue(json.loads((ROOT/'docs/contests.json').read_text(encoding='utf-8')))
    published=os.environ.get('CONTEST_SEED_URL',PUBLISHED_CONTESTS)
    if published: threading.Thread(target=follow_published,args=(contests,published),daemon=True).start()
    ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','8781'))),handler_for(service,origins,contests)).serve_forever()

if __name__=='__main__': main()
