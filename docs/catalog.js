const finance = /금융|은행|대출|여신|수신|보험|결제|송금|신용|자산\s*관리|리스크\s*관리|이상\s*거래|사기\s*거래|부정\s*거래|보이스피싱|카드사|카드\s*(거래|내역|결제|데이터|대금)|(?:신한|삼성|현대|롯데|우리|국민|하나|농협)카드|\b(banking|finance|payment|credit)\b/i;
const date = row => Date.parse(row.publishedAt || '') || 0;
export class Catalog {
  constructor(data, rules, now = () => Date.now()) {
    this.data=data; this.rules=rules; this.now=now;
    this.items=new Map(data.items.map(row=>[row.url,{...row}]));
    this.patterns=rules.topics.map(([key,label,pattern])=>[key,label,new RegExp(pattern.replaceAll('(?<![A-Za-z])','(?<![A-Za-z])'),'i')]);
    this.status=new Map(); this.current=[]; this.running=false; this.paused=false;
  }
  annotated(row) {
    const text=`${row.title} ${row.summary||''}`;
    const topics=this.patterns.filter(([key,,pattern])=>pattern.test(text) && (key!=='finance-ai'||finance.test(text)||row.discoveredBy==='provided-bikorea')).map(([key])=>key);
    return {...row,...this.status.get(row.url),topics:topics.length?topics:['other'],kindLabel:this.rules.kinds[row.resourceKind]||'자료'};
  }
  recent(row,days) { const t=date(row); return !!t && t>=this.now()-days*86400000 && t<=this.now()+86400000; }
  save(row) {
    const old=this.items.get(row.url);
    if (!old || row.workState!=='done' || typeof row.summary!=='string' || ![2,3].includes(row.summarySentenceCount)) return false;
    // Persist only the server's summary fields, retaining the exported public identity.
    const allowed=['summary','summaryType','summaryMethod','summaryModel','summarySentenceCount','summaryGeneratedAt','summaryEvidenceParagraphs','contentHash'];
    const update=Object.fromEntries(allowed.filter(k=>k in row).map(k=>[k,row[k]]));
    this.items.set(row.url,{...old,...update,workState:'done'}); this.status.delete(row.url); return true;
  }
  page(query=new URLSearchParams()) {
    let rows=[...this.items.values()].map(r=>this.annotated(r));
    const q=(query.get('q')||'').trim().toLocaleLowerCase(), source=query.get('source'),topic=query.get('topic'),kind=query.get('kind'),state=query.get('state'),days=Number(query.get('days'))||0;
    rows=rows.filter(r=>(!q||`${r.title} ${r.summary||''} ${r.source}`.toLocaleLowerCase().includes(q))&&(!source||r.discoveredBy===source)&&(!topic||r.topics.includes(topic))&&(!kind||(kind==='reference'?r.resourceKind!=='article':r.resourceKind===kind))&&(state!=='ready'||r.workState==='done')&&(state!=='pending'||r.workState!=='done')&&(!days||this.recent(r,days)));
    const sort=query.get('sort');
    rows.sort(sort==='title'?(a,b)=>a.title.localeCompare(b.title,'ko')||a.url.localeCompare(b.url):(a,b)=>(date(a)-date(b)||a.url.localeCompare(b.url))*(sort==='oldest'?1:-1));
    const total=rows.length,pages=Math.max(1,Math.ceil(total/10)),page=Math.min(pages,Math.max(1,Number(query.get('page'))||1));
    return {items:rows.slice((page-1)*10,page*10),total,page,pages,pageSize:10};
  }
  rows(urls) { return urls.filter(u=>this.items.has(u)).slice(0,10).map(u=>this.annotated(this.items.get(u))); }
  overview(days=30) {
    const rows=[...this.items.values()].map(r=>this.annotated(r)), done=rows.filter(r=>r.workState==='done');
    const recent=done.filter(r=>r.resourceKind==='article'&&this.recent(r,days)).sort((a,b)=>date(b)-date(a));
    const relevant=recent.filter(r=>r.topics.some(t=>t!=='other')&&(finance.test(`${r.title} ${r.summary}`)||r.topics.includes('assets')||r.discoveredBy==='provided-bikorea'));
    const briefs=[],used=new Set();
    for (const recipe of this.rules.recipes) {
      const first=new RegExp(recipe.pattern,'i'),second=new RegExp(recipe.second,'i');
      const pool=relevant.filter(r=>r.topics.includes(recipe.topic)&&first.test(`${r.title} ${r.summary}`)&&second.test(`${r.title} ${r.summary}`));
      const evidence=[];
      for (const r of [...pool].sort((a,b)=>Number(used.has(a.url))-Number(used.has(b.url)))) {
        if (!evidence.some(e=>e.title===r.title)) evidence.push(r);
        if (evidence.length===2) break;
      }
      if (evidence.length<2) continue;
      evidence.forEach(r=>used.add(r.url));
      briefs.push({...recipe,summary:evidence.map(r=>(r.summary.match(/^.*?[다요][.。](?=\s|$)/)||[r.summary])[0]).join(' '),evidence,relatedCount:pool.length});
      if(briefs.length===3) break;
    }
    const count=list=>Object.fromEntries(['pending','processing','done','error','unavailable'].map(s=>[s,list.filter(r=>r.workState===s).length]));
    const sources=this.data.sources.map(s=>{const items=rows.filter(r=>r.discoveredBy===s.key);return {...s,resources:count(items),found:items.length,saved:items.filter(r=>r.workState==='done').length,state:'ok'};});
    const pages={done:sources.reduce((n,s)=>n+(s.pages.done||0),0)};
    const archive={discovered:rows.length,resources:count(rows),pages,errors:rows.filter(r=>r.workError).slice(0,50).map(r=>({...r,message:r.workError})),coverageGaps:[],onDemand:true,paused:this.paused,phase:this.running?'running':this.paused?'paused':'ready',pageSummary:{total:this.current.length,states:count(this.rows(this.current))}};
    return {asOf:new Date(this.now()).toISOString(),days,total:done.length,recentArticles:recent.length,relevantArticles:relevant.length,briefs,topics:this.rules.topics.map(([id,label])=>({id,label,count:relevant.filter(r=>r.topics.includes(id)).length,allCount:done.filter(r=>r.topics.includes(id)).length})),sources,archive,running:this.running,related:[...relevant].sort((a,b)=>Number(used.has(b.url))-Number(used.has(a.url))||date(b)-date(a)).slice(0,6),basis:'선택한 기간의 저장 요약에서 공통 논점을 묶은 관찰입니다. 시장 전체의 추세나 전망을 뜻하지 않습니다.'};
  }
}
