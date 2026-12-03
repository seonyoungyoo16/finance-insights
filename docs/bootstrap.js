import {Catalog} from './catalog.js';
import {openCache,cached,persist,PageSummaries,financeAdapter} from './client.js';
import {connectionCode,attachConnection} from './connection.js';

try {
  const [data,rules,config]=await Promise.all(['data.json','rules.json','config.json'].map(p=>fetch(new URL(p,import.meta.url)).then(r=>{if(!r.ok)throw Error('자료 파일을 열지 못했습니다.');return r.json();})));
  const catalog=new Catalog(data,rules);
  let db;
  try { db=await openCache();for(const row of await cached(db))catalog.save(row); }
  catch { document.querySelector('#archive-summary').textContent='브라우저 저장소를 사용할 수 없어 새 요약은 이 창에서만 유지됩니다.'; }
  const code=connectionCode();
  const request=async url=>{
    const token=code.get();
    if(!token)throw Error('요약 연결 코드가 필요합니다. 저장된 요약은 계속 읽을 수 있습니다.');
    const response=await fetch(`${config.apiBase}/v1/summary`,{method:'POST',headers:{'Content-Type':'application/json','Authorization':`Bearer ${token}`},body:JSON.stringify({url}),signal:AbortSignal.timeout(150000)});
    const body=await response.json();if(!response.ok)throw Error(body.error||'요약 서버 연결을 확인해 주세요.');return body;
  };
  const runner=new PageSummaries(catalog,request,row=>db?persist(db,row):Promise.resolve(),()=>!!code.get());
  attachConnection({config,runner,code});
  globalThis.financeFetch=financeAdapter(catalog,runner);
  globalThis.financeConnection={config,runner,catalog};
  await import('./finance.js');
} catch {
  const status=document.querySelector('.finance-status');status.hidden=false;status.dataset.error='true';status.textContent='자료를 불러오지 못했습니다. 잠시 후 페이지를 새로 열어 주세요.';
}
