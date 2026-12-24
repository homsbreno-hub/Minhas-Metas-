/* Public visitors can inspect goals and simulate locally; the server rejects every mutation. */
const privateAPI=api;
api=async function(path,data){
 if(path==='/api/report')return MetaPresentation.report(state,data||{});
 if(path!=='/api/state'||data!==undefined)throw Error('Este acesso é somente para acompanhar as metas.');
 return privateAPI(path);
};
const privateRender=render;
render=function(){privateRender();renderPublicAccess();};
function renderPublicAccess(){
 document.title='Metas do Breno · acompanhe a evolução';
 renderMessages=renderPublicAssistant;renderPublicAssistant();
 document.querySelector('.local-tag').textContent='Consulta pública';
 text('greeting','Acompanhe a evolução do Breno.');
 text('next-action-label','Valores atualizados a partir dos registros do Breno.');
 text('next-action','Atualizar');
 $('next-action').onclick=()=>refresh().then(()=>toast('Metas atualizadas.')).catch(e=>toast(e.message,true));
 // Replace the original confirmation listener by cloning this one public action.
 if(!$('next-action').dataset.public){const old=$('next-action'),fresh=old.cloneNode(true);fresh.dataset.public='true';fresh.onclick=()=>refresh().then(()=>toast('Metas atualizadas.')).catch(e=>toast(e.message,true));old.replaceWith(fresh);}
 if($('sticky-add')){$('sticky-add').hidden=true;}
 if(!document.querySelector('[data-public-analysis]')){
  const nav=document.querySelector('.view-nav');
  const b=centralButton('Análises',()=>showView('analysis'));b.dataset.publicAnalysis='true';nav.append(b);
 }
 const phrase=$('context-phrase');if(phrase)phrase.textContent='Um trabalho por vez. Um dia de cada vez.';
 if(!document.querySelector('#public-access-note')){
  const note=node('p','public-access-note','Acompanhamento público · apenas Breno altera os registros. Atualização automática a cada minuto.');note.id='public-access-note';document.querySelector('footer').prepend(note);
 }
}
document.addEventListener('DOMContentLoaded',()=>{
 renderMessages=renderPublicAssistant;if(state){renderPublicAccess();renderMessages();}
});

function renderPublicAssistant(){
 if(!state||!$('messages'))return;
 const root=$('messages');root.replaceChildren();
 const card=node('article','message assistant');card.append(node('span','message-title','Sua meta, à vista'));
 const numbers=node('div','assistant-numbers');numbers.append(miniNumber('No bolso',cash(state.received_cents),'received'),miniNumber('Confirmado',cash(state.pending_cents),'confirmed'),miniNumber('Para fechar o mês',state.monthly_gap_cents===null?'A definir':cash(state.monthly_gap_cents)));
 const explanation=node('p','','Aqui você acompanha os números atuais. Para enviar suas comandas e registrar ganhos em tempo real, entre no seu painel pessoal.');
 card.append(numbers,explanation);root.append(card);
 const shortcuts=$('assistant-shortcuts');if(shortcuts){shortcuts.replaceChildren(centralButton('Quanto falta?',()=>{explanation.textContent='Com o programado, são '+cash(state.gap_cents)+' para a meta de '+goalName(state.goal_cents)+'. Só com o recebido, são '+cash(state.cash_gap_cents)+'.';}),centralButton('Regra da RT166',()=>{explanation.textContent='RT166: R$ 22 por hora + total das comandas fechadas ÷ 11. A+ Gastronomia usa apenas o valor fechado combinado.';}));}
 const access=node('div','public-assistant-access');
 if(state.login_available){const login=node('a','button primary','Entrar para enviar comandas');login.href='/entrar';login.addEventListener('click',()=>preference.set('assistant','open'));access.append(login);text('chat-status','Seu painel pessoal · entre para enviar fotos');}
 else{access.append(node('p','muted-note','O envio de fotos está sendo configurado para o acesso independente.'));text('chat-status','Consulta pública · envio de fotos em configuração');}
 const old=$('public-assistant-access');access.id='public-assistant-access';if(old)old.replaceWith(access);else $('chat-form').before(access);
}
