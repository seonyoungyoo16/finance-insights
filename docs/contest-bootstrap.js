import {connectionCode} from './connection.js';
import {ContestClient} from './contest-client.js';
try {
  const [seed,config]=await Promise.all(['contests.json','config.json'].map(p=>fetch(new URL(p,import.meta.url)).then(r=>{if(!r.ok)throw Error();return r.json();})));
  const code=connectionCode(),form=document.querySelector('#pc-connect-form'),input=document.querySelector('#pc-code'),button=form.querySelector('[type=submit]'),disconnect=document.querySelector('#pc-disconnect'),status=document.querySelector('#pc-connection-status');
  input.required=!code.get();if(code.get())input.placeholder='저장된 본인용 연결 코드 사용';
  let sessionConnected=false;try{sessionConnected=sessionStorage.getItem('contest-pc-connected')==='1';}catch{}
  const paint=connected=>{input.hidden=connected;button.hidden=connected;disconnect.hidden=!connected;form.querySelector('label').hidden=connected;try{if(connected)sessionStorage.setItem('contest-pc-connected','1');else sessionStorage.removeItem('contest-pc-connected');}catch{}};
  const client=new ContestClient(seed,config,code,{candidate:()=>input.value.trim(),changed:connected=>{paint(connected);if(!connected)status.textContent='PC 연결을 확인한 뒤 다시 연결해 주세요. 공개 목록은 계속 읽을 수 있습니다.';}});
  globalThis.contestFetch=(path,options)=>client.request(path,options);
  await import('./board.js');
  const refreshView=()=>document.dispatchEvent(new Event('contest-connection-change'));
  form.addEventListener('submit',async event=>{
    event.preventDefault();button.disabled=true;status.textContent='이 PC에 연결하고 있습니다. 브라우저가 로컬 네트워크 권한을 물으면 허용해 주세요.';
    try{const state=await client.connect(input.value.trim()||code.get());input.value='';input.required=false;status.textContent=state.ticktick.connected?'이 PC와 TickTick Local이 연결되었습니다.':'이 PC에 연결했습니다. TickTick Local 앱을 열면 저장한 일정을 보냅니다.';refreshView();disconnect.focus();}
    catch{status.textContent='PC에 연결하지 못했습니다. 이 PC의 연결 프로그램과 연결 코드, 브라우저의 로컬 네트워크 권한을 확인한 뒤 다시 시도해 주세요.';}
    finally{button.disabled=false;}
  });
  disconnect.addEventListener('click',()=>{client.disconnect();status.textContent='이 브라우저의 PC 연결을 해제했습니다. 기존 참가 정보와 금융 요약 연결은 유지됩니다.';refreshView();input.focus();});
  if(sessionConnected&&code.get())try{await client.connect(code.get());status.textContent='이 PC의 참가·일정에 다시 연결했습니다.';refreshView();}catch{}
} catch(error) {console.error('contest-init-failed',error);const node=document.querySelector('.contest-collection');node.hidden=false;node.textContent='공모전 목록을 불러오지 못했습니다. 페이지를 다시 열어 주세요.';}
