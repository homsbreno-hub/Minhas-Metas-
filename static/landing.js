'use strict';
// Apresentação (/): o botão "Assinar o plano mensal" está preparado, mas ainda não existe fluxo de assinatura.
// Ao tocar, só avisa; não navega, não envia nada e não grava nada.
(()=>{
 const MESSAGE='A assinatura ainda não está aberta. Em breve.';
 const VISIBLE_MS=5000;
 const status=document.querySelector('#subscribe-status');if(!status)return;
 let timer=null;
 for(const button of document.querySelectorAll('[data-subscribe]'))button.addEventListener('click',event=>{
  event.preventDefault();
  // O aviso fica na borda oposta à do botão tocado, para não cobrir o botão nem o título ao lado dele.
  const box=button.getBoundingClientRect();
  status.classList.toggle('at-top',box.top+box.height/2>window.innerHeight/2);
  // Esvazia antes de escrever para o leitor de tela anunciar de novo a cada toque.
  status.textContent='';status.classList.add('visible');
  setTimeout(()=>{status.textContent=MESSAGE;},30);
  clearTimeout(timer);timer=setTimeout(()=>status.classList.remove('visible'),VISIBLE_MS);
 });
})();
