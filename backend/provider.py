"""Bounded public HTML fetching and grounded Claude tool output."""
import hashlib
import json
import os
import re
from urllib.parse import urlsplit, urljoin
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request
from urllib.error import HTTPError
from lxml import html
from .validation import MODEL, SYSTEM, SummaryUnavailable, InvalidSummary, summary_paragraphs, validate_summary

SELECTORS = {
    'zdnet.co.kr': '#articleBody', 'www.bikorea.net': '#articleBody',
    'www.etnews.com': '#articleBody', 'biz.chosun.com': 'section.article-body',
    'www.sedaily.com': '#article-body', 'www.fsc.go.kr': '.board-view-wrap .body .cont',
    'www.kisa.or.kr': '.board_detail_contents', 'www.kcmi.re.kr': '.program_box-view',
    'v.daum.net': '.article_view', 'www.yna.co.kr': '.story-news',
}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def public_url(url, host):
    parts = urlsplit(url)
    return parts.scheme == 'https' and parts.hostname == host and parts.port is None and not parts.username and not parts.password

def fetch_body(url):
    host = urlsplit(url).hostname
    if host not in SELECTORS or not public_url(url, host):
        raise SummaryUnavailable('지원하지 않는 공개 자료입니다.')
    opener = build_opener(ProxyHandler({}), NoRedirect())
    current = url
    for _ in range(4):
        try:
            with opener.open(Request(current, headers={'User-Agent': 'FinanceInsights/1.0 public-article-reader'}), timeout=15) as response:
                if 'html' not in response.headers.get('Content-Type', '').lower():
                    raise SummaryUnavailable('공개 HTML 본문을 확인할 수 없습니다.')
                payload = response.read(2 * 1024 * 1024 + 1)
            break
        except HTTPError as error:
            if error.code not in {301,302,303,307,308}:
                raise SummaryUnavailable('원문 사이트에서 자료를 열지 못했습니다.') from None
            current = urljoin(current, error.headers.get('Location', ''))
            if not public_url(current, host):
                raise SummaryUnavailable('허용된 원문 출처 밖으로 이동할 수 없습니다.') from None
    else:
        raise SummaryUnavailable('원문 이동 횟수를 초과했습니다.')
    if len(payload) > 2 * 1024 * 1024:
        raise SummaryUnavailable('원문 크기 제한을 초과했습니다.')
    encoding = 'cp949' if re.search(rb'charset\s*=\s*[\"\x27]?\s*(?:euc-kr|ks_c_5601-1987)', payload[:4096], re.I) else 'utf-8'
    doc = html.fromstring(payload.decode(encoding, errors='replace'))
    nodes = doc.cssselect(SELECTORS[host])
    if not nodes:
        raise SummaryUnavailable('공개 본문을 찾지 못했습니다. 원문을 확인해 주세요.')
    lines=[]
    for node in nodes:
        for unwanted in node.cssselect('script,style,iframe,nav,aside,form,.advertisement,.ad'):
            unwanted.drop_tree()
        text = html.tostring(node, encoding='unicode', method='text')
        lines.extend(re.sub(r'\s+', ' ', s).strip() for s in text.splitlines())
    body = '\n'.join(s for s in lines if len(s) >= 20)
    if len(body) < 40:
        raise SummaryUnavailable('요약할 공개 본문이 충분하지 않습니다.')
    return body

def summarize(title, body, *, key=None, opener=None):
    key = key or os.environ.get('ANTHROPIC_API_KEY')
    if not key:
        raise SummaryUnavailable('요약 서버 연결을 확인해 주세요.')
    paragraphs = summary_paragraphs(body)
    schema = {'type':'object','properties':{'sentences':{'type':'array','minItems':2,'maxItems':3,'items':{'type':'object','properties':{'text':{'type':'string'},'paragraph':{'type':'integer','minimum':1,'maximum':len(paragraphs)}},'required':['text','paragraph'],'additionalProperties':False}}},'required':['sentences'],'additionalProperties':False}
    payload = {'model':MODEL,'max_tokens':700,'system':SYSTEM,
               'messages':[{'role':'user','content':json.dumps({'title':title,'paragraphs':[{'number':i+1,'text':p} for i,p in enumerate(paragraphs)]},ensure_ascii=False)+'\n한국어 두 문장으로 요약하여 submit_summary에 제출하세요.'}],
               'tools':[{'name':'submit_summary','description':'근거 문단을 연결한 한국어 요약을 제출합니다.','input_schema':schema}],
               'tool_choice':{'type':'tool','name':'submit_summary'}}
    request = Request('https://api.anthropic.com/v1/messages', data=json.dumps(payload,ensure_ascii=False).encode(),headers={'Content-Type':'application/json','x-api-key':key,'anthropic-version':'2023-06-01'})
    opener = opener or build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=90) as response:
            raw=response.read(128*1024+1)
        if len(raw)>128*1024:
            raise InvalidSummary('응답 크기 제한을 초과했습니다.')
        result=json.loads(raw)
        outputs=[x['input'] for x in result.get('content',[]) if x.get('type')=='tool_use' and x.get('name')=='submit_summary']
        if len(outputs)!=1:
            raise InvalidSummary('완전한 요약 응답을 받지 못했습니다.')
        validated=validate_summary(outputs[0],title,paragraphs)
        return {**validated,'contentHash':hashlib.sha256(body.encode()).hexdigest()}
    except HTTPError:
        raise SummaryUnavailable('Claude 호출이 지연되거나 거절되었습니다. 잠시 후 다시 확인해 주세요.') from None
