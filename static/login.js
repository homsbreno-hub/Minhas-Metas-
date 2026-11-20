function revealAccess(){
 const panel=document.querySelector('#access-panel'),invitation=document.querySelector('#access-invitation');
 if(panel)panel.hidden=false;if(invitation)invitation.hidden=true;
 document.querySelector('#owner-password').focus({preventScroll:true});
 panel?.scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'center'});
}
for(const button of document.querySelectorAll('[data-open-login]'))button.addEventListener('click',revealAccess);
if(window.location.pathname==='/entrar')revealAccess();
'use strict';
document.querySelector('#owner-login').addEventListener('submit',async event=>{
 event.preventDefault();const button=event.submitter,error=document.querySelector('#login-error'),input=document.querySelector('#owner-password');button.disabled=true;error.hidden=true;
 try{const response=await fetch('/entrar',{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify({password:input.value})});input.value='';if(!response.ok)throw Error(response.status>=500?'O servidor está indisponível. Aguarde e tente entrar novamente.':'Não foi possível entrar. Confira sua senha; após várias tentativas, aguarde 15 minutos.');window.location.replace('/');}
 catch(e){error.textContent=e instanceof TypeError?'Não foi possível conectar ao servidor. Confira sua conexão e tente entrar novamente.':e.message;error.hidden=false;}finally{button.disabled=false;}
});
