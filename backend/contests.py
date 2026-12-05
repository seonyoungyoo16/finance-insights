"""Public contest catalogue. Personal participation never enters this service."""
from datetime import datetime
import json
from pathlib import Path
import threading
from time import monotonic
from urllib.parse import urlsplit,parse_qs
from .contest_sources import SOURCES, SEOUL, collect_source, is_accepting
from .contest_groups import group_contests

FIELDS={'name','category','audience','organizer','sponsor','start','end','opensAt','closesAt','total','totalAmount','first','firstAmount','homepage','source','sourceUrl','aiRelated','listedOpen','poster'}

def public_row(row):
    result={k:v for k,v in row.items() if k in FIELDS}
    for key in ['sourceUrl','homepage','poster']:
        value=result.get(key)
        if value:
            try:
                parts=urlsplit(value)
                if parts.scheme not in {'http','https'} or not parts.hostname or parts.username is not None or parts.password is not None or set(parse_qs(parts.query))&{'api_key','access_token','password','client_secret','token'}:result[key]=None
                elif key=='poster' and parts.scheme!='https':result[key]=None
            except ValueError:result[key]=None
    return result

def collected_at(results):
    """Latest source collection time; the freshness key for published snapshots."""
    times=[]
    for saved in (results or {}).values():
        try:times.append(datetime.fromisoformat(saved['collected_at']))
        except (KeyError,TypeError,ValueError):pass
    return max(times) if times else None

def valid_results(results):
    return isinstance(results,dict) and all(isinstance(saved,dict) and isinstance(saved.get('contests',[]),list) and all(isinstance(row,dict) for row in saved.get('contests',[])) for saved in results.values())

class ContestCatalogue:
    def __init__(self, seed, *, collector=collect_source, now=lambda:datetime.now(SEOUL), cooldown=0):
        self.results=seed['results'];self.collector=collector;self.now=now;self.cooldown=cooldown
        self.curated=list({row['sourceUrl']:row for value in seed.get('curatedContests',[]) if (row:=public_row(value)).get('sourceUrl')}.values())
        self.lock=threading.RLock();self.running=False;self.pending=set();self.last_started=None
    def view(self):
        now=self.now();rows=[];sources=[]
        with self.lock:
            for key,source in SOURCES.items():
                saved=self.results.get(key,{});records=saved.get('contests',[])
                rows.extend(records)
                sources.append({'key':key,'name':source.name,'url':source.list_url,'count':sum(is_accepting(r,now) for r in records),'state':'collecting' if key in self.pending else saved.get('state','pending'),'message':saved.get('message'),'collected_at':saved.get('collected_at')})
            running=self.running
        known={row.get('sourceUrl') for row in rows}
        rows.extend(row for row in self.curated if row['sourceUrl'] not in known)
        for index,name in enumerate(dict.fromkeys(row.get('source','공모전') for row in self.curated)):
            records=[row for row in self.curated if row.get('source','공모전')==name]
            sources.append({'key':f'curated-{index}','name':name,'url':records[0].get('homepage') or records[0]['sourceUrl'],'count':sum(is_accepting(row,now) for row in records),'state':'ok','message':None,'collected_at':None})
        latest=collected_at(self.results)
        return {'sources':sources,'contests':group_contests(rows,now),'today':now.date().isoformat(),'collectedAt':latest.isoformat(timespec='seconds') if latest else None,'running':running,'ticktick':{'connected':False,'checked':True,'pending':0},'pcConnected':False}
    def snapshot(self):
        """Public seed file: raw source results, a ready view, and curated entries."""
        with self.lock:results=json.loads(json.dumps(self.results,ensure_ascii=False))
        return {'results':results,'view':self.view(),'curatedContests':[dict(row) for row in self.curated]}
    def adopt(self, seed):
        """Take a newer published snapshot (e.g. the scheduled collection). Never interrupts a running refresh."""
        results=seed.get('results') if isinstance(seed,dict) else None
        if not valid_results(results):return False
        results={key:{**saved,'contests':[row for original in saved.get('contests',[]) if (row:=public_row(original)).get('sourceUrl')]} for key,saved in results.items() if key in SOURCES}
        with self.lock:
            if self.running:return False
            mine,theirs=collected_at(self.results),collected_at(results)
            if theirs is None or (mine is not None and theirs<=mine):return False
            self.results=results;return True
    def refresh(self):
        with self.lock:
            if self.running:return False
            if self.last_started is not None and monotonic()-self.last_started<self.cooldown:return False
            self.last_started=monotonic();self.running=True;self.pending=set(SOURCES)
        threading.Thread(target=self.collect,daemon=True).start();return True
    def collect(self):
        # One browser/source at a time keeps free-host memory use bounded.
        try:
            for key in SOURCES:
                try:
                    batch=self.collector(key,Path('/tmp/contest-posters'),self.now())
                    partial=batch.listing_problem or batch.failed>0
                    new=[r for original in batch.records if (r:=public_row(original)).get('sourceUrl')]
                    old=self.results.get(key,{}).get('contests',[])
                    if partial:
                        known={r['sourceUrl'] for r in new};new.extend(r for r in old if r['sourceUrl'] not in known and is_accepting(r,self.now()))
                    result={'contests':new,'state':'partial' if partial else 'ok','message':'일부 공고를 확인하지 못해 이전 접수 중 공고도 함께 표시합니다.' if partial else None,'collected_at':self.now().isoformat(timespec='seconds')}
                except Exception:
                    result={**self.results.get(key,{}),'state':'error','message':'새 공고를 가져오지 못해 이전 접수 중 공고를 표시합니다.'}
                with self.lock:self.results[key]=result;self.pending.discard(key)
        finally:
            with self.lock:self.running=False;self.pending.clear()
