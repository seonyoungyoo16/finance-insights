export function connectionCode(storage) {
  let token='';
  if(!storage)try{storage=globalThis.localStorage;}catch{}
  try { token=storage.getItem('finance-summary-code')||''; } catch {}
  return {get:()=>token,set(value){token=value;try{if(value)storage.setItem('finance-summary-code',value);else storage.removeItem('finance-summary-code');}catch{}}};
}

export function attachConnection({config,runner,code,fetcher=fetch}) {
  const form=document.querySelector('#summary-connect-form'),input=document.querySelector('#summary-code'),submit=form.querySelector('[type=submit]'),disconnect=document.querySelector('#summary-disconnect'),status=document.querySelector('#summary-connection-status');
  const message=(text,error=false)=>{status.textContent=text;status.dataset.error=String(error);};
  const paint=()=>{const active=!!code.get();input.hidden=active;input.required=!active;form.querySelector('label').hidden=active;submit.hidden=active;disconnect.hidden=!active;};
  paint();if(code.get())message('요약이 연결되어 있습니다. 이 기기에 연결 코드를 보관합니다.');
  form.addEventListener('submit',async event=>{
    event.preventDefault();const value=input.value.trim();if(!value)return;
    submit.disabled=true;message('요약 서버에 연결하고 있습니다. 잠시 기다려 주세요.');
    try {
      const response=await fetcher(`${config.apiBase}/v1/connect`,{method:'POST',headers:{Authorization:`Bearer ${value}`},signal:AbortSignal.timeout(150000)});
      if(!response.ok)throw Error(response.status===401?'연결 코드가 맞지 않습니다. 코드를 확인해 다시 입력해 주세요.':'요약 서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.');
      code.set(value);input.value='';paint();message('연결했습니다. 현재 페이지의 미요약 자료부터 요약합니다.');
      document.querySelector('.finance-refresh').click();disconnect.focus();
    } catch(error){message(error.name==='TimeoutError'?'요약 서버의 시작이 늦어지고 있습니다. 잠시 후 다시 연결해 주세요.':error.message,true);}
    finally {submit.disabled=false;}
  });
  disconnect.addEventListener('click',()=>{code.set('');runner.pause();paint();message('연결을 해제했습니다. 저장된 요약은 계속 읽을 수 있습니다.');input.focus();});
  return {message};
}
