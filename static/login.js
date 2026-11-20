'use strict';
document.querySelector('#owner-login').addEventListener('submit',async event=>{
 event.preventDefault();const button=event.submitter,error=document.querySelector('#login-error'),input=document.querySelector('#owner-password');button.disabled=true;error.hidden=true;
 try{const response=await fetch('/entrar',{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify({password:input.value})});input.value='';if(!response.ok)throw Error('Não foi possível entrar. Confira sua senha; após várias tentativas, aguarde 15 minutos.');window.location.replace('/');}
 catch(e){error.textContent=e.message;error.hidden=false;}finally{button.disabled=false;}
});
