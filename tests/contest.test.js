import test from 'node:test';
import assert from 'node:assert/strict';
import {accepting,privateView,newerView,ContestClient} from '../docs/contest-client.js';
const row={name:'검증용 AI 공모전',sourceUrl:'https://publisher.test/contest',end:'2099-01-01',listedOpen:true};
test('open-only dates and deadline instants',()=>{
  const now=Date.parse('2026-12-04T12:00:00+09:00');assert.equal(accepting(row,now),true);
  assert.equal(accepting({...row,end:'2026-12-03'},now),false);assert.equal(accepting({...row,closesAt:'2026-12-04T12:00:00+09:00'},now),false);
});
test('join personal settings without mutating public data; disconnected view is public',()=>{
  const source={contests:[row],sources:[]};const pc={contests:[{...row,participation:{status:'participating'}}],ticktick:{connected:true}};
  assert.equal(privateView(source,pc).contests[0].participation.status,'participating');assert.equal(source.contests[0].participation,undefined);
  assert.equal(privateView(source,null).contests[0].participation,undefined);
});
test('cached catalogue uses the current Korean day across midnight',()=>{
  const now=Date.parse('2026-12-04T15:01:00Z');
  const view=privateView({today:'2026-12-04',contests:[row,{...row,sourceUrl:'https://publisher.test/expired',end:'2026-12-04'}],sources:[]},null,now);
  assert.equal(view.today,'2026-12-05');assert.equal(view.contests.length,1);
});
test('PC access remains loopback and personal writes never use the cloud host',async()=>{
  let value='fixture-private-code';const code={get:()=>value,set:v=>value=v};const calls=[];
  const config={apiBase:'https://public.test',pcBase:'http://127.0.0.1:8783'};
  const fetcher=async(url,options)=>{calls.push({url,options});return {ok:true,json:async()=>url.endsWith('/v1/connect')?{ok:true}:{contests:[row],sources:[],ticktick:{connected:true}}};};
  const client=new ContestClient({view:{contests:[row],sources:[]}},config,code,{fetcher});
  await assert.rejects(()=>client.request('/api/contest-participation',{body:'{}'}));assert.equal(calls.length,0);
  await client.connect(value);await client.request('/api/contest-participation',{body:JSON.stringify({sourceUrl:row.sourceUrl,status:'participating'})});
  assert.ok(calls.filter(c=>c.options.method==='POST').every(c=>c.url.startsWith(config.pcBase)));
  client.disconnect();await assert.rejects(()=>client.request('/api/contest-participation/sync',{body:'{}'}));
  assert.throws(()=>new ContestClient({view:{}},{...config,pcBase:'https://remote.test'},code));
});
test('show the newer of the API list and the daily published list',()=>{
  const api={collectedAt:'2026-12-04T08:00:00+09:00',contests:[],running:false},published={collectedAt:'2026-12-05T07:05:00+09:00',contests:[row]};
  assert.equal(newerView(api,published),published);
  assert.equal(newerView({...api,collectedAt:'2026-12-05T09:00:00+09:00'},published).collectedAt,'2026-12-05T09:00:00+09:00');
  assert.equal(newerView({...api,running:true},published).running,true);
  assert.equal(newerView({contests:[]},{contests:[row]}).contests.length,0);
});
test('client uses the published list when the API lags and explains a duplicate refresh',async()=>{
  let value='fixture-private-code';const code={get:()=>value,set:v=>value=v};
  const config={apiBase:'https://public.test',pcBase:'http://127.0.0.1:8783'};
  const stale={collectedAt:'2026-12-04T08:00:00+09:00',contests:[],sources:[],running:false};
  const busy={...stale,running:true,error:'이미 공모전을 수집하고 있습니다. 끝나면 목록이 자동으로 갱신됩니다.'};
  const fetcher=async url=>url.endsWith('/v1/contest-refresh')?{ok:false,status:409,json:async()=>busy}:{ok:true,status:200,json:async()=>stale};
  const client=new ContestClient({view:{collectedAt:'2026-12-05T07:05:00+09:00',contests:[row],sources:[]}},config,code,{fetcher});
  const view=await (await client.request('/api/contests')).json();
  assert.equal(view.contests.length,1);
  await assert.rejects(()=>client.request('/api/refresh'),/이미 공모전을 수집/);
  assert.equal(client.public.running,true);
});
