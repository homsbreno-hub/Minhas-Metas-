'use strict';
// Página /entrar: o formulário de e-mail e senha do proprietário. A apresentação (/) não carrega este arquivo.
(()=>{
 const form=document.querySelector('#owner-login');if(!form)return;
 const email=document.querySelector('#owner-email'),input=document.querySelector('#owner-password'),error=document.querySelector('#login-error');
 const fields=[email,input];
 // Foco no primeiro campo vazio (o gerenciador de senhas pode já ter preenchido o e-mail).
 if(!window.location.hash)(email.value?input:email).focus({preventScroll:true});
 form.addEventListener('submit',async event=>{
  event.preventDefault();const button=event.submitter||form.querySelector('[type=submit]');button.disabled=true;error.hidden=true;
  for(const field of fields){field.removeAttribute('aria-invalid');field.removeAttribute('aria-describedby');}
  try{const response=await fetch('/entrar',{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify({email:email.value,password:input.value})});
   // Só a senha sai do campo: o e-mail fica para corrigir ou tentar de novo.
   input.value='';
   if(!response.ok){
    // O servidor diz o motivo (e-mail ou senha que não conferem, bloqueio de 15 minutos ou muitas tentativas ao mesmo tempo); sem ele, o texto geral.
    let reason='';if(response.status<500){try{const body=await response.json();if(body&&typeof body.error==='string')reason=body.error.trim();}catch{}}
    throw Error(response.status>=500?'O servidor está indisponível. Aguarde e tente entrar novamente.':reason||'E-mail ou senha não conferem. Após várias tentativas, aguarde 15 minutos.');
   }
   window.location.replace('/');}
  catch(e){error.textContent=e instanceof TypeError?'Não foi possível conectar ao servidor. Confira sua conexão e tente entrar novamente.':e.message;error.hidden=false;
   for(const field of fields){field.setAttribute('aria-invalid','true');field.setAttribute('aria-describedby','login-error');}
   (email.value.trim()?input:email).focus();}
  finally{button.disabled=false;}
 });
})();
