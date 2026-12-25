'use strict';
if(!document.body.classList.contains('public-access')){
 const cloudAPI=api;api=async function(path,data){const result=await cloudAPI(path,data);if(path==='/api/state'&&result.access==='public_readonly'){window.location.replace('/entrar');throw Error('Entre novamente para continuar.');}return result;};
}
document.addEventListener('DOMContentLoaded',()=>{
 const actions=document.querySelector('.top-actions');if(!actions)return;
 if(document.body.classList.contains('public-access')){const link=document.createElement('a');link.className='button quiet cloud-login';link.href='/entrar';link.textContent='Entrar e lançar';actions.append(link);}
 else{document.body.classList.add('cloud-owner');const tag=document.querySelector('.local-tag');if(tag)tag.textContent='Seu painel · nuvem';const exit=document.createElement('button');exit.className='button quiet';exit.type='button';exit.textContent='Sair';exit.addEventListener('click',async()=>{exit.disabled=true;try{const r=await fetch('/sair',{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:'{}'});
  // Sessão já vencida: não há o que encerrar. O servidor responde ok com next:'/entrar' (ou 401, se for o de antes desta versão): vai para a senha.
  if(r.status===401){window.location.replace('/entrar');return;}
  if(!r.ok)throw Error();let next='/';try{const body=await r.json();if(body&&body.next==='/entrar')next='/entrar';}catch{}
  window.location.replace(next);}catch{exit.disabled=false;toast('Não foi possível sair. Tente novamente.',true);}});actions.append(exit);}
});
