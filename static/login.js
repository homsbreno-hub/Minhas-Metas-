'use strict';
// Página /entrar: só o formulário de senha do proprietário. A apresentação (/) não carrega este arquivo.
(()=>{
 const form=document.querySelector('#owner-login');if(!form)return;
 const input=document.querySelector('#owner-password'),error=document.querySelector('#login-error');
 if(!window.location.hash)input.focus({preventScroll:true});
 form.addEventListener('submit',async event=>{
  event.preventDefault();const button=event.submitter||form.querySelector('[type=submit]');button.disabled=true;error.hidden=true;input.removeAttribute('aria-invalid');input.removeAttribute('aria-describedby');
  try{const response=await fetch('/entrar',{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify({password:input.value})});input.value='';
   if(!response.ok){
    // O servidor diz o motivo (senha errada, bloqueio de 15 minutos ou muitas tentativas ao mesmo tempo); sem ele, o texto geral.
    let reason='';if(response.status<500){try{const body=await response.json();if(body&&typeof body.error==='string')reason=body.error.trim();}catch{}}
    throw Error(response.status>=500?'O servidor está indisponível. Aguarde e tente entrar novamente.':reason||'Não foi possível entrar. Confira sua senha; após várias tentativas, aguarde 15 minutos.');
   }
   window.location.replace('/');}
  catch(e){error.textContent=e instanceof TypeError?'Não foi possível conectar ao servidor. Confira sua conexão e tente entrar novamente.':e.message;error.hidden=false;input.setAttribute('aria-invalid','true');input.setAttribute('aria-describedby','login-error');input.focus();}
  finally{button.disabled=false;}
 });
})();
