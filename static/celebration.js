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
 // Textos da tela, na ordem em que aparecem: o que a pessoa fez (recebido e meta), a frase e o botão.
 function view(celebrate,name){
  const mes=monthName(celebrate.month);
  return {eyebrow:'META DO MÊS BATIDA',label:'Recebido em '+mes,value:cash(celebrate.received_cents),
   target:'Meta de '+mes+': '+cash(celebrate.target_cents)+', batida com dinheiro recebido.',phrase:phrase(celebrate,name).text,button:'Continuar'};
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
 const api={PHRASES,COLORS,VENDOR,monthName,situation,phrase,view,cash,burst};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 else root.MetaCelebration=Object.freeze(api);
})(typeof window!=='undefined'?window:globalThis);
