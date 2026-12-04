"""Authenticated loopback-only adapter for the existing PC participation journal."""
import argparse,hmac,json,threading,sqlite3
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.request import Request,build_opener,ProxyHandler
from time import monotonic
from .provider import NoRedirect
from .participation import ParticipationBoard,TickTickClient

ORIGIN='https://seonyoungyoo16.github.io'
PUBLIC_API='https://finance-insights-api-sy16.onrender.com/v1/contests'

class PublicCatalogue:
    def __init__(self, seed, *, remote=True):self.value=seed['view'];self.remote=remote;self.checked=0;self.lock=threading.Lock();self.on_change=lambda rows:None
    def view(self):
        with self.lock:
            if self.remote and monotonic()-self.checked>30:
                self.checked=monotonic()
                try:
                    with build_opener(ProxyHandler({}),NoRedirect()).open(PUBLIC_API,timeout=8) as response:raw=response.read(2*1024*1024+1)
                    if len(raw)>2*1024*1024:raise ValueError()
                    value=json.loads(raw)
                    if not isinstance(value.get('contests'),list) or len(value['contests'])>2000:raise ValueError()
                    self.value=value
                    self.on_change(value['contests'])
                except (OSError,ValueError):pass
            return self.value

def handler_for(store,catalogue,token,origin=ORIGIN):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def allowed(self):
            return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}' and self.headers.get('Origin') in {None,origin}
        def authorized(self):return bool(token) and hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+token).encode())
        def reply(self,status,value):
            raw=json.dumps(value,ensure_ascii=False).encode();self.send_response(status)
            if self.headers.get('Origin')==origin:self.send_header('Access-Control-Allow-Origin',origin)
            self.send_header('Vary','Origin');self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        def board(self):
            public=catalogue.view();status=store.view()
            return {**public,'contests':store.decorate(public['contests']),'pcConnected':True,'ticktick':{k:status[k] for k in ['connected','checked','pending','direction']}}
        def gate(self):
            if not self.allowed():self.reply(403,{'message':'허용되지 않은 연결입니다.'});return False
            if not self.authorized():self.reply(401,{'message':'본인용 연결 코드를 확인해 주세요.'});return False
            return True
        def do_OPTIONS(self):
            if not self.allowed() or self.headers.get('Origin')!=origin:return self.reply(403,{'message':'허용되지 않은 출처입니다.'})
            self.send_response(204);self.send_header('Access-Control-Allow-Origin',origin);self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS');self.send_header('Access-Control-Allow-Headers','Authorization,Content-Type');self.send_header('Access-Control-Allow-Private-Network','true');self.send_header('Vary','Origin');self.send_header('Content-Length','0');self.end_headers()
        def do_GET(self):
            if not self.gate():return
            if self.path!='/v1/board':return self.reply(404,{'message':'연결 경로를 확인해 주세요.'})
            return self.reply(200,self.board())
        def do_POST(self):
            if not self.gate():return
            if self.path=='/v1/connect':return self.reply(200,{'ok':True,'service':'contest-board-pc','version':1})
            if self.path=='/v1/sync':store.retry();return self.reply(202,self.board())
            if self.path!='/v1/participation':return self.reply(404,{'message':'연결 경로를 확인해 주세요.'})
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=8192 or self.headers.get('Content-Type')!='application/json':raise ValueError()
                value=json.loads(self.rfile.read(size))
                if not isinstance(value,dict) or set(value)-{'sourceUrl','status','preparationStart','workMinutes'}:raise ValueError()
                url=value.get('sourceUrl');rows=catalogue.view()['contests']
                row=next((r for r in rows if r['sourceUrl']==url or any(l['url']==url for l in r.get('sourceLinks',[]))),None)
                row=row or (store.record_for(url) if isinstance(url,str) else None)
                if not row:return self.reply(404,{'message':'공모전 목록을 다시 확인해 주세요.'})
                store.save(row,value.get('status'),value.get('preparationStart',''),value.get('workMinutes',60))
                return self.reply(202,self.board())
            except (ValueError,TypeError,KeyError):return self.reply(400,{'message':'참가 상태·준비 시간과 마감 전 여유 시간을 확인해 주세요.'})
            except (OSError,sqlite3.Error):return self.reply(503,{'message':'PC에 저장하지 못했습니다. 연결과 저장 공간을 확인해 주세요.'})
    return Handler

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--data',required=True,type=Path);parser.add_argument('--token-file',required=True,type=Path);parser.add_argument('--port',type=int,default=8783);parser.add_argument('--ticktick-profile',type=Path);parser.add_argument('--catalogue-file',type=Path)
    args=parser.parse_args();token=args.token_file.read_text(encoding='utf-8').strip()
    if not 20<=len(token)<=200:raise ValueError('A private connection code is required')
    seed=args.catalogue_file or Path(__file__).resolve().parent.parent/'docs/contests.json'
    catalogue=PublicCatalogue(json.loads(seed.read_text(encoding='utf-8')),remote=not bool(args.catalogue_file))
    store=ParticipationBoard(args.data,client=TickTickClient(args.ticktick_profile));store.start()
    catalogue.on_change=store.reconcile
    try:ThreadingHTTPServer(('127.0.0.1',args.port),handler_for(store,catalogue,token)).serve_forever()
    finally:store.close()

if __name__=='__main__':main()
