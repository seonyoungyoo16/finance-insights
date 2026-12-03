import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {Catalog} from '../docs/catalog.js';
import {PageSummaries,financeAdapter} from '../docs/client.js';
import {connectionCode} from '../docs/connection.js';
const rules=JSON.parse(await readFile(new URL('../docs/rules.json',import.meta.url)));
const data=JSON.parse(await readFile(new URL('../docs/data.json',import.meta.url)));
test('full export, ten per page and filters',()=>{
  const c=new Catalog(data,rules,()=>Date.parse('2026-12-04'));
  assert.equal(c.items.size,3336);assert.equal(c.page().items.length,10);assert.equal(c.page().pages,334);
  assert.equal(c.overview().total,1535);assert.equal(c.page(new URLSearchParams('page=9999')).page,334);
  assert.equal(c.page(new URLSearchParams('state=pending')).total,1801);
  assert.equal(c.page(new URLSearchParams('state=ready')).total,1535);
  assert.ok(c.page(new URLSearchParams('kind=glossary')).items.every(r=>r.kindLabel==='금융용어'));
  assert.equal(c.page(new URLSearchParams('q=this-title-does-not-exist')).total,0);
});
test('dates exclude undated and future records; brief requires evidence',()=>{
  const rows=[{url:'a',title:'금융 AI 에이전트 업무 도입 계획',summary:'은행이 활용을 준비합니다. 시범 도입을 계획합니다.',publishedAt:'2026-12-01',resourceKind:'article',workState:'done'},{url:'b',title:'금융 AI 에이전트 상품 개발 계획',summary:'은행이 출시를 준비합니다. 범위를 검토합니다.',publishedAt:'2026-12-02',resourceKind:'article',workState:'done'}, {url:'c',title:'금융 AI',summary:'x',publishedAt:'2027-02-01',resourceKind:'article',workState:'done'}];
  const c=new Catalog({items:rows,sources:[]},rules,()=>Date.parse('2026-12-04'));
  assert.equal(c.overview().recentArticles,2);assert.equal(c.overview().briefs.length,1);assert.equal(c.overview().briefs[0].evidence.length,2);
  assert.equal(c.page(new URLSearchParams('days=7')).total,2);
});
test('page switching stops unstarted work, two in flight, cache reuse',async()=>{
  const items=Array.from({length:15},(_,i)=>({url:`https://publisher.test/${i}`,title:`article${i}`,workState:'pending'}));
  const c=new Catalog({items,sources:[]},rules);const calls=[],resolvers=[],saved=[];
  const runner=new PageSummaries(c,url=>new Promise(resolve=>{calls.push(url);resolvers.push(()=>resolve({url,summary:'기관이 계획을 밝혔습니다. 도입을 검토할 예정입니다.',summarySentenceCount:2,workState:'done'}));}),async row=>saved.push(row));
  runner.select(items.slice(0,10).map(r=>r.url),1);await new Promise(r=>setImmediate(r));assert.equal(calls.length,2);
  runner.select(items.slice(10).map(r=>r.url),2);resolvers.splice(0).forEach(r=>r());await new Promise(r=>setImmediate(r));
  assert.equal(calls.length,4);assert.ok(!calls.includes(items[2].url));
  runner.pause();resolvers.splice(0).forEach(r=>r());await new Promise(r=>setImmediate(r));assert.equal(calls.length,4);assert.equal(saved.length,4);
  runner.select([items[0].url],3);await new Promise(r=>setImmediate(r));assert.equal(calls.length,4);assert.equal(c.running,false);
  runner.select([items[3].url],2);assert.equal(calls.length,4);
});
test('request adapter fixes page size and does not change the visible window',async()=>{
  const c=new Catalog(data,rules);const runner=new PageSummaries(c,async()=>{throw Error('test offline');},async()=>{});const api=financeAdapter(c,runner);
  const p=await (await api('/api/finance-materials?pageSize=999&page=2')).json();assert.equal(p.items.length,10);
  const urls=p.items.map(r=>r.url);await api('/api/finance-insights/page',{method:'POST',body:JSON.stringify({urls,revision:1})});
  const q=new URLSearchParams();urls.forEach(u=>q.append('url',u));
  assert.deepEqual((await (await api('/api/finance-insights/page?'+q)).json()).items.map(r=>r.url),urls);
  runner.pause();
});
test('no summaries before connection; resume keeps page revision ordering',async()=>{
  const c=new Catalog(data,rules);let connected=false,calls=0;
  const runner=new PageSummaries(c,async()=>{calls++;throw Error('controlled offline');},async()=>{},()=>connected);
  const urls=c.page(new URLSearchParams('state=pending')).items.map(r=>r.url);
  runner.select(urls,1);await new Promise(r=>setImmediate(r));assert.equal(calls,0);assert.equal(c.running,false);
  connected=true;runner.select(urls,2);await new Promise(r=>setImmediate(r));assert.equal(calls,10);
});
test('connection code survives storage failures and supports disconnect',()=>{
  const storage={getItem(){throw Error('blocked');},setItem(){throw Error('blocked');},removeItem(){throw Error('blocked');}};
  const code=connectionCode(storage);assert.equal(code.get(),'');code.set('fixture-code');assert.equal(code.get(),'fixture-code');code.set('');assert.equal(code.get(),'');
});
