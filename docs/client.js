export function openCache() {
  return new Promise((resolve,reject)=>{
    const request=indexedDB.open('finance-insights',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('summaries',{keyPath:'url'});
    request.onsuccess=()=>resolve(request.result); request.onerror=()=>reject(request.error);
  });
}
export const cached = db => new Promise((resolve,reject)=>{const r=db.transaction('summaries').objectStore('summaries').getAll();r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);});
export const persist = (db,row) => new Promise((resolve,reject)=>{const tx=db.transaction('summaries','readwrite');tx.objectStore('summaries').put(row);tx.oncomplete=resolve;tx.onerror=()=>reject(tx.error);});

export class PageSummaries {
  constructor(catalog, request, save, ready=()=>true) { this.catalog=catalog;this.request=request;this.save=save;this.ready=ready;this.generation=0;this.queue=[];this.active=0;this.revision=-1; }
  select(urls,revision) {
    if (revision<=this.revision) return;
    this.revision=revision;this.start(urls);
  }
  start(urls) {
    this.generation++;
    this.queue=[];this.catalog.status.clear();this.catalog.current=[...new Set(urls)].filter(u=>this.catalog.items.has(u)).slice(0,10);this.catalog.paused=false;
    this.queue=this.ready()?this.catalog.current.filter(u=>!this.catalog.items.get(u).summary).map(url=>({url,generation:this.generation})):[];this.pump();
  }
  pause() { this.generation++;this.queue=[];this.catalog.paused=true;this.catalog.running=this.active>0; }
  pump() {
    while(this.active<2 && this.queue.length) {
      const job=this.queue.shift();this.active++;this.catalog.status.set(job.url,{workState:'processing'});
      Promise.resolve().then(()=>this.request(job.url)).then(async row=>{if(this.catalog.save(row))await this.save(row);}).catch(error=>{
        if(job.generation===this.generation)this.catalog.status.set(job.url,{workState:'error',workError:error.message||'연결을 확인한 뒤 이 페이지를 다시 확인해 주세요.'});
      }).finally(()=>{this.active--;if(this.catalog.items.get(job.url)?.summary)this.catalog.status.delete(job.url);this.pump();});
    }
    this.catalog.running=this.active>0||this.queue.length>0;
  }
}

export function financeAdapter(catalog,runner) {
  return async (path,options={})=>{
    const url=new URL(path,'https://finance.invalid'),q=url.searchParams;
    let result;
    if(url.pathname==='/api/finance-overview')result=catalog.overview(Number(q.get('days'))||30);
    else if(url.pathname==='/api/finance-materials')result=catalog.page(q);
    else if(url.pathname==='/api/finance-insights/page'&&options.method==='POST'){const body=JSON.parse(options.body);runner.select(body.urls,body.revision);result={ok:true};}
    else if(url.pathname==='/api/finance-insights/page')result={items:catalog.rows(q.getAll('url'))};
    else if(url.pathname==='/api/finance-insights/pause'){runner.pause();result={ok:true};}
    else throw Error('지원하지 않는 요청입니다.');
    return {ok:true,json:async()=>result};
  };
}
