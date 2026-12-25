'use strict';
if(!document.body.classList.contains('public-access')){
 const cloudAPI=api;api=async function(path,data){const result=await cloudAPI(path,data);if(path==='/api/state'&&result.access==='public_readonly'){window.location.replace('/entrar');throw Error('Entre novamente para continuar.');}return result;};
}
/* Sair (path '/sair') ou sair e esquecer este aparelho ('/sair-e-esquecer'). Sessão já vencida: não há o que encerrar. O servidor
 * responde ok com next:'/entrar' (ou 401, se for o de antes desta versão): vai para a senha. */
async function cloudLeave(path,button){
 button.disabled=true;
 try{const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:'{}'});
  if(r.status===401){window.location.replace('/entrar');return;}
  if(!r.ok)throw Error();let next='/';try{const body=await r.json();if(body&&body.next==='/entrar')next='/entrar';}catch{}
  window.location.replace(next);}
 catch{button.disabled=false;toast('Não foi possível sair. Tente novamente.',true);}
}
document.addEventListener('DOMContentLoaded',()=>{
 const actions=document.querySelector('.top-actions');if(!actions)return;
 if(document.body.classList.contains('public-access')){const link=document.createElement('a');link.className='button quiet cloud-login';link.href='/entrar';link.textContent='Entrar e lançar';actions.append(link);}
 else{document.body.classList.add('cloud-owner');const tag=document.querySelector('.local-tag');if(tag)tag.textContent='Seu painel · nuvem';const exit=document.createElement('button');exit.className='button quiet';exit.type='button';exit.textContent='Sair';exit.addEventListener('click',()=>cloudLeave('/sair',exit));actions.append(exit);
  /* "Sair" mantém este aparelho conhecido (protege a entrada do dono contra tentativas de terceiros). Em computador
   * emprestado, a opção discreta no fim de "Empresas e ajustes" sai e faz o aparelho ser esquecido; pede confirmação no próprio bloco. */
  const dashboard=document.querySelector('.dashboard');if(!dashboard)return;
  const make=(tag,className,text)=>{const element=document.createElement(tag);if(className)element.className=className;if(text)element.textContent=text;return element;};
  const block=make('section','panel cloud-device');block.id='cloud-device';block.dataset.view='settings';block.hidden=(document.body.dataset.view||'home')!=='settings';block.setAttribute('aria-labelledby','cloud-device-title');
  const title=make('h2','','Computador emprestado?');title.id='cloud-device-title';
  const text=make('p','muted-note','Ao sair por aqui, este navegador deixa de ser reconhecido como seu. No seu celular e no seu computador, use só "Sair".');
  const forget=make('button','button quiet','Sair e esquecer este aparelho');forget.type='button';forget.id='forget-device';
  const confirm=make('div','cloud-device-confirm');confirm.hidden=true;
  const yes=make('button','button','Sair e esquecer');yes.type='button';yes.id='forget-device-yes';
  const no=make('button','button quiet','Cancelar');no.type='button';no.id='forget-device-no';
  confirm.append(yes,no);
  forget.addEventListener('click',()=>{forget.hidden=true;confirm.hidden=false;no.focus();});
  no.addEventListener('click',()=>{confirm.hidden=true;forget.hidden=false;forget.focus();});
  yes.addEventListener('click',()=>cloudLeave('/sair-e-esquecer',yes));
  block.append(make('span','eyebrow','ESTE APARELHO'),title,text,forget,confirm);dashboard.append(block);
 }
});
