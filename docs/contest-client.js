const koreaDayFormatter=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit'});
const koreaDay=now=>koreaDayFormatter.format(new Date(now));
export const accepting=(row,now=Date.now())=>{
  const today=koreaDay(now);
  return !(row.start&&row.start>today)&&!(row.end&&row.end<today)&&!(row.opensAt&&Date.parse(row.opensAt)>now)&&!(row.closesAt&&Date.parse(row.closesAt)<=now)&&!!(row.end||row.listedOpen);
};
const collectedTime=view=>Date.parse(view?.collectedAt||'')||0;
// The API can lag the daily published snapshot (free host restarts, sleeps); show whichever is newer.
export const newerView=(api,published)=>!api?.running&&collectedTime(published)>collectedTime(api)?published:api;
export function privateView(publicView,pc,now=Date.now()) {
  const byUrl=new Map();
  for(const row of pc?.contests||[])for(const url of [row.sourceUrl,...(row.sourceLinks||[]).map(l=>l.url)])if(row.participation)byUrl.set(url,row.participation);
  return {...publicView,today:koreaDay(now),contests:publicView.contests.filter(r=>accepting(r,now)).map(row=>{const participation=[row.sourceUrl,...(row.sourceLinks||[]).map(l=>l.url)].map(u=>byUrl.get(u)).find(Boolean);return participation?{...row,participation}:{...row};}),pcConnected:!!pc,ticktick:pc?.ticktick||{connected:false,checked:true,pending:0}};
}
export class ContestClient {
  constructor(seed,config,code,{fetcher=(...args)=>fetch(...args),candidate=()=>'',changed=()=>{}}={}) {
    this.published=seed.view;this.public=seed.view;this.config=config;this.code=code;this.fetcher=fetcher;this.candidate=candidate;this.changed=changed;this.connected=false;this.checked=0;
    const pc=new URL(config.pcBase);if(pc.protocol!=='http:'||pc.hostname!=='127.0.0.1'||pc.port!=='8783')throw Error('PC 연결 주소를 확인해 주세요.');
  }
  async pc(path,payload) {
    const token=this.code.get()||this.candidate();
    const response=await this.fetcher(this.config.pcBase+path,{method:payload===undefined?'GET':'POST',headers:{Authorization:`Bearer ${token}`,...(payload===undefined?{}:{'Content-Type':'application/json'})},...(payload===undefined?{}:{body:JSON.stringify(payload)}),signal:AbortSignal.timeout(15000),targetAddressSpace:'loopback'});
    const value=await response.json();if(!response.ok)throw Error(value.message||'PC 연결을 확인해 주세요.');return value;
  }
  async connect(value) {
    const previous=this.code.get();this.code.set(value);
    try{await this.pc('/v1/connect',{});this.connected=true;const state=await this.view(true);this.changed(true);return state;}
    catch(error){this.code.set(previous);this.connected=false;this.changed(false);throw error;}
  }
  disconnect(){this.connected=false;this.changed(false);}
  async view(force=false) {
    if(force||this.public.running||Date.now()-this.checked>30000){
      this.checked=Date.now();try{const response=await this.fetcher(this.config.apiBase+'/v1/contests',{signal:AbortSignal.timeout(20000)});if(response.ok)this.public=newerView(await response.json(),this.published);}catch{}
    }
    let pc=null;
    if(this.connected)try{pc=await this.pc('/v1/board');}catch{this.disconnect();}
    return privateView(this.public,pc);
  }
  async request(path,options={}) {
    let value;
    if(path==='/api/contests')value=await this.view();
    else if(path==='/api/refresh'){
      const token=this.code.get()||this.candidate();if(!token)throw Error('본인용 연결 코드를 입력한 뒤 수집 새로고침을 눌러 주세요.');
      const response=await this.fetcher(this.config.apiBase+'/v1/contest-refresh',{method:'POST',headers:{Authorization:`Bearer ${token}`,'Content-Type':'application/json'},body:'{}',signal:AbortSignal.timeout(150000)});
      if(response.status===409){const busy=await response.json();this.code.set(token);this.public=busy;throw Error(busy.error||'이미 공모전을 수집하고 있습니다.');}
      if(!response.ok)throw Error('수집 서버 연결과 본인용 연결 코드를 확인해 주세요.');this.code.set(token);this.public=await response.json();value=await this.view();
    } else {
      if(!this.connected)throw Error('이 PC를 연결한 뒤 참가·일정을 저장해 주세요.');
      const endpoint=path==='/api/contest-participation'?'/v1/participation':path==='/api/contest-participation/sync'?'/v1/sync':null;
      if(!endpoint)throw Error('연결 경로를 확인해 주세요.');
      try{const pc=await this.pc(endpoint,JSON.parse(options.body||'{}'));value=privateView(this.public,pc);}catch(error){throw error;}
    }
    return {ok:true,json:async()=>value};
  }
}
