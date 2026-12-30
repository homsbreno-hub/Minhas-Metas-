/* Tela de meta do mês batida e confetes (#88, bloco B do Rei; 3.14.0).
 * O servidor decide se comemora (rei_events.py) e manda os números oficiais em `celebrate`; aqui ficam só os textos (catálogo
 * de frases, neutro de gênero, com gírias leves de elogio) e o confete. Os números aparecem antes da frase: primeiro o que a
 * pessoa fez, depois a mensagem. O canvas-confetti (ISC, static/vendor/) só é carregado quando há o que comemorar e nunca
 * com movimento reduzido.
 */
(function(root){
 'use strict';
 const MONTHS=['janeiro','fevereiro','março','abril','maio','junho','julho','agosto','setembro','outubro','novembro','dezembro'];
 const VENDOR='/vendor/canvas-confetti-1.9.4.js';
 // Cores da marca: verde, dourado e creme.
 const COLORS=['#187a50','#e9b44c','#f5f1e6'];
 // Cada frase tem a versão com o nome e, quando o nome faz parte dela, a versão sem nome. {recebido}, {meta} e {mes} vêm dos
 // números oficiais do servidor; {mes_anterior} só existe quando a meta do mês anterior existe.
 const PHRASES={
  normal:[
   ['Você é fera, {nome}! Meta de {mes} batida! 🦁','Você é fera! Meta de {mes} batida! 🦁'],
   ['Mandou bem demais, {nome}!','Mandou bem demais!'],
   ['Brabo! {recebido} recebidos em {mes}!'],
   ['Tá on fire, {nome}! 🔥 Meta no bolso.','Tá on fire! 🔥 Meta no bolso.'],
   ['Arrasou! Mais uma meta no bolso.'],
   ['Só pedrada! O Rei tá orgulhoso. 👑'],
  ],
  // Meta deste mês maior que a do mês anterior (decisão do dono: a frase acompanha a evolução).
  desafio:[
   ['Esse mês foi muito desafiador, e eu sabia que você ia conseguir!'],
   ['Meta maior que a de {mes_anterior}, e você bateu. Brabo! 👑'],
   ['Subiu a régua e mandou bem demais, {nome}! 🦁','Subiu a régua e mandou bem demais! 🦁'],
  ],
  // A meta do mês foi aumentada e a nova também foi batida (a anterior já tinha sido comemorada).
  de_novo:[
   ['Bateu de novo, agora a meta nova! Arrasou, {nome}! 🔥','Bateu de novo, agora a meta nova! Arrasou! 🔥'],
   ['Meta nova, mesma pegada: batida! Só pedrada! 👑'],
  ],
 };
 const money=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'});
 const cash=cents=>money.format(cents/100);
 const monthName=month=>MONTHS[Number(String(month||'').slice(5,7))-1]||'';
 const previousMonth=month=>{const y=Number(String(month).slice(0,4)),m=Number(String(month).slice(5,7));return m===1?`${y-1}-12`:`${y}-${String(m-1).padStart(2,'0')}`;};
 // Situação da frase: meta aumentada e batida de novo, meta maior que a do mês anterior ou o caso comum.
 const situation=c=>c.again?'de_novo':c.previous_target_cents&&c.target_cents>c.previous_target_cents?'desafio':'normal';
 // Variação sem sorteio: a mesma meta mostra sempre a mesma frase (o teste sabe qual), e meses e metas diferentes variam.
 const hash=text=>{let h=0;for(const ch of String(text))h=(h*31+ch.codePointAt(0))>>>0;return h;};
 function phrase(celebrate,name){
  const kind=situation(celebrate),list=PHRASES[kind],[withName,withoutName]=list[hash(celebrate.month+':'+celebrate.target_cents)%list.length];
  const clean=String(name||'').trim(),template=clean||!withoutName?withName:withoutName;
  const values={nome:clean,mes:monthName(celebrate.month),mes_anterior:monthName(previousMonth(celebrate.month)),recebido:cash(celebrate.received_cents),meta:cash(celebrate.target_cents)};
  return {kind,text:template.replace(/\{(\w+)\}/g,(_,k)=>values[k]??'')};
 }
 // Botões do fim (Rei 3, C9): [Manter meta] fecha, como o [Continuar] de antes; [Subir meta] fecha e abre o formulário da meta
 // do mês comemorado. Nenhum dos dois grava nada: quem decide o valor novo é a pessoa, no formulário.
 const KEEP='Manter meta',RAISE='Subir meta';
 // Textos da tela, na ordem em que aparecem: o que a pessoa fez (recebido e meta), a frase e os botões.
 function view(celebrate,name){
  const mes=monthName(celebrate.month);
  return {eyebrow:'META DO MÊS BATIDA',label:'Recebido em '+mes,value:cash(celebrate.received_cents),
   target:'Meta de '+mes+': '+cash(celebrate.target_cents)+', batida com dinheiro recebido.',phrase:phrase(celebrate,name).text,keep:KEEP,raise:RAISE};
 }
 /* Botões do fim na tela (só no navegador). A tela é montada por emotion.js (#celebration-dialog, botão #skip-celebration, que
  * continua sendo o que fecha). Aqui só se acrescenta o [Subir meta] ao lado dele e se troca o rótulo enquanto a tela é a da meta
  * do mês (classe month-celebration); na tela dos marcos gerais nada muda ("Voltar às metas", sem [Subir meta]).
  * O mês vem de `celebrationState.celebrate.month` (emotion.js), com o mês do painel como reserva. */
 /* global celebrationState, state, openMonthlyGoal */
 function monthShown(){
  const shown=typeof celebrationState!=='undefined'&&celebrationState&&celebrationState.celebrate&&celebrationState.celebrate.month;
  if(/^\d{4}-(0[1-9]|1[0-2])$/.test(String(shown||'')))return shown;
  return typeof state!=='undefined'&&state&&state.month||null;
 }
 function mountEndButtons(doc){
  const dialog=doc&&doc.getElementById('celebration-dialog'),keep=doc&&doc.getElementById('skip-celebration');
  if(!dialog||!keep)return null;
  let raise=doc.getElementById('celebration-raise');if(raise)return raise;
  raise=doc.createElement('button');raise.id='celebration-raise';raise.type='button';raise.className='button';raise.textContent=RAISE;raise.hidden=true;
  keep.after(raise);
  const sync=()=>{const month=dialog.open&&dialog.classList.contains('month-celebration');raise.hidden=!month;if(month&&keep.textContent!==KEEP)keep.textContent=KEEP;};
  // emotion.js troca a classe e o rótulo de forma síncrona ao abrir e ao fechar; o observador corre logo depois, antes da pintura.
  new root.MutationObserver(sync).observe(dialog,{attributes:true,attributeFilter:['class','open']});
  new root.MutationObserver(sync).observe(keep,{childList:true,characterData:true,subtree:true});
  raise.addEventListener('click',()=>{
   const month=monthShown();
   // O formulário abre depois que a tela fechou e devolveu o foco (endMonthCelebration, emotion.js): ao fechar o formulário, o
   // foco volta para onde estava antes da comemoração.
   dialog.addEventListener('close',()=>setTimeout(()=>{if(month&&typeof openMonthlyGoal==='function')openMonthlyGoal(month);},0),{once:true});
   dialog.close();
  });
  sync();return raise;
 }
 if(root.document&&typeof root.addEventListener==='function'&&typeof root.MutationObserver==='function'){
  // A tela é criada por emotion.js no DOMContentLoaded (carregado depois deste arquivo): monta depois de todos os ouvintes.
  root.document.addEventListener('DOMContentLoaded',()=>setTimeout(()=>mountEndButtons(root.document),0));
 }
 let loading=null;
 function load(doc){
  if(root.confetti)return Promise.resolve(root.confetti);
  if(!loading)loading=new Promise((resolve,reject)=>{const script=doc.createElement('script');script.src=VENDOR;script.async=true;
   script.onload=()=>root.confetti?resolve(root.confetti):reject(Error('Confete indisponível.'));
   script.onerror=()=>{loading=null;script.remove();reject(Error('Confete indisponível.'));};doc.head.append(script);});
  return loading;
 }
 // Duas rajadas de cerca de 2 s (120 quadros), uma de cada lado, com cerca de 80 partículas cada. Com movimento reduzido não
 // carrega nada e devolve null. Devolve a função do confete (com reset) para quem fecha a tela parar tudo.
 async function burst(canvas,reduced){
  if(reduced||!canvas)return null;
  const lib=await load(canvas.ownerDocument);
  const fire=lib.create(canvas,{resize:true,useWorker:false,disableForReducedMotion:true});
  const common={particleCount:80,spread:70,startVelocity:55,ticks:120,gravity:1.1,colors:COLORS,disableForReducedMotion:true,zIndex:2};
  fire({...common,angle:60,origin:{x:0,y:.75}});
  setTimeout(()=>{if(canvas.isConnected)fire({...common,angle:120,origin:{x:1,y:.75}});},300);
  return fire;
 }
 const api={PHRASES,COLORS,VENDOR,KEEP,RAISE,monthName,situation,phrase,view,cash,burst,mountEndButtons};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 else root.MetaCelebration=Object.freeze(api);
})(typeof window!=='undefined'?window:globalThis);
