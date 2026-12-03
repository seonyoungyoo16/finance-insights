import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from backend.server import SummaryService,Rejected,handler_for
from backend.validation import validate_summary,InvalidSummary
from backend.provider import public_url

ROW={'url':'https://www.fsc.go.kr/in090301/view?dicId=1816','title':'공제','source':'금융위원회','workState':'pending'}
RESULT={'summary':'기관은 새 제도의 도입을 준비하고 있습니다. 시범 운영의 적용 범위를 검토할 예정입니다.','summarySentenceCount':2}

class UnitTests(unittest.TestCase):
    def test_auth_closed_by_default(self):
        with self.assertRaises(Rejected): SummaryService([ROW],'').authorize('Bearer ')
        service=SummaryService([ROW],'test-code');service.authorize('Bearer test-code')
        with self.assertRaises(Rejected):service.authorize('Bearer wrong')
    def test_unknown_url_never_calls_reader(self):
        service=SummaryService([ROW],'x',reader=lambda _:self.fail('Unknown URL was fetched'))
        with self.assertRaises(Rejected) as e:service.run('http://127.0.0.1/')
        self.assertEqual(e.exception.status,400)
    def test_cache_reuses_paid_result(self):
        calls=[]
        service=SummaryService([ROW],'x',reader=lambda u:calls.append(u) or 'body',model=lambda *_:RESULT)
        self.assertEqual(service.run(ROW['url'])['workState'],'done');service.run(ROW['url']);self.assertEqual(len(calls),1)
    def test_daily_cap(self):
        service=SummaryService([ROW],'x',daily_limit=0)
        with self.assertRaises(Rejected) as e:service.run(ROW['url'])
        self.assertEqual(e.exception.status,429)
    def test_failure_does_not_cache_or_leak(self):
        def fail(_):raise ValueError('private-provider-details')
        service=SummaryService([ROW],'x',reader=fail)
        with self.assertRaises(Rejected) as e:service.run(ROW['url'])
        self.assertNotIn('private-provider',str(e.exception.message));self.assertFalse(service.busy);self.assertFalse(service.cache)
    def test_duplicate_in_flight_rejected(self):
        started=threading.Event();release=threading.Event()
        def read(_):started.set();release.wait(3);return 'body'
        service=SummaryService([ROW],'x',reader=read,model=lambda *_:RESULT)
        worker=threading.Thread(target=lambda:service.run(ROW['url']));worker.start();self.assertTrue(started.wait(1))
        try:
            with self.assertRaises(Rejected) as e:service.run(ROW['url'])
            self.assertEqual(e.exception.status,429)
        finally:release.set();worker.join()
    def test_redirect_scope(self):
        host='www.fsc.go.kr'
        self.assertTrue(public_url(ROW['url'],host))
        for url in ['http://www.fsc.go.kr/x','https://www.fsc.go.kr.evil.test/x','https://www.fsc.go.kr:443/x']:
            self.assertFalse(public_url(url,host))
    def test_grounded_two_sentences(self):
        answer={'sentences':[{'text':'기관은 새 제도의 도입을 준비하고 있습니다.','paragraph':1},{'text':'시범 운영의 적용 범위를 검토할 예정입니다.','paragraph':2}]}
        result=validate_summary(answer,'제도 검토',['새로운 방식에 대해 기관은 추가 검토와 향후 도입을 논의했다.','시범 운영 대상과 범위는 향후 검토할 예정이다.'])
        self.assertEqual(result['summarySentenceCount'],2);self.assertEqual(result['summaryMethod'],'claude-api')
        for bad in [{'sentences':answer['sentences'][:1]},{'sentences':[dict(answer['sentences'][0],paragraph=0),answer['sentences'][1]]},{'sentences':[dict(answer['sentences'][0],text='기관은 9999개 기관의 전환을 완료했습니다.'),answer['sentences'][1]]}]:
            with self.assertRaises(InvalidSummary):validate_summary(bad,'제도 검토',['도입과 검토를 준비하는 공공 기관에 관한 자료이다.','시범 운영 대상과 범위를 향후 검토한다는 계획이다.'])

class HttpIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.reads=[];self.models=[]
        def reader(url):self.reads.append(url);return '공개 원문의 내용'
        def model(title,body):self.models.append((title,body));return RESULT
        self.service=SummaryService([ROW],'integration-code',reader=reader,model=model)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),handler_for(self.service,{'https://allowed.test'}))
        self.worker=threading.Thread(target=self.server.serve_forever,daemon=True);self.worker.start()
        self.base='http://127.0.0.1:'+str(self.server.server_port)
    def tearDown(self):self.server.shutdown();self.server.server_close();self.worker.join()
    def post(self,payload,token='integration-code',origin='https://allowed.test',path='/v1/summary'):
        req=Request(self.base+path,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+token,'Origin':origin})
        try:
            with urlopen(req) as res:return res.status,json.load(res),res.headers
        except HTTPError as e:
            with e:return e.code,json.load(e),e.headers
    def test_real_http_to_components_and_cache(self):
        status,result,headers=self.post({'url':ROW['url']})
        self.assertEqual(status,200);self.assertEqual(result['summarySentenceCount'],2)
        self.assertEqual(self.models,[(ROW['title'],'공개 원문의 내용')]);self.assertEqual(headers['Access-Control-Allow-Origin'],'https://allowed.test')
        self.post({'url':ROW['url']});self.assertEqual(len(self.reads),1);self.assertIn(ROW['url'],self.service.cache)
    def test_auth_origin_and_payload_failures_no_paid_call(self):
        for payload,token,origin,status in [({'url':ROW['url']},'wrong','https://allowed.test',401),({'url':ROW['url']},'integration-code','https://other.test',403),({'urls':[ROW['url']]},'integration-code','https://allowed.test',400),({'url':'https://example.com'},'integration-code','https://allowed.test',400)]:
            self.assertEqual(self.post(payload,token,origin)[0],status)
        self.assertFalse(self.reads);self.assertFalse(self.models)
    def test_health_and_connect_never_call_model(self):
        with urlopen(self.base+'/health') as r:self.assertEqual(json.load(r)['catalogue'],1)
        self.assertEqual(self.post({},path='/v1/connect')[0],200);self.assertFalse(self.models)

if __name__=='__main__':unittest.main()
