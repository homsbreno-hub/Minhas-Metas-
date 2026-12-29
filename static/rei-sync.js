/* Tempo real do painel (Rei 2, 3.15.0). Contrato em docs/rei2/contratos.md, seção 1.7.
 * STUB DA S0: ainda não está no index.html nem em allowed_files. apply troca o estado e redesenha pelo caminho de hoje
 * (updateEverywhere, central.js), com a fila do centralBusy e o descarte de estado mais velho; refreshNow chama refresh().
 * Ainda não faz: selo (placeReiBadge), BroadcastChannel, consulta de /api/version, openDay/ReiScreens na virada do dia,
 * agenda de next_expiry_at e o repasse de origin ao emotion.js. Quem implementa é a S5 (dona deste arquivo).
 * Os ganchos (`hooks`) existem para os testes em Node; no navegador os padrões usam as funções globais do painel.
 */
(function(root){
 'use strict';
 const ORIGINS=['action','chat','poll','broadcast','day','seen','expiry'];
 const tabId=(()=>{try{return root.crypto&&root.crypto.randomUUID?root.crypto.randomUUID():String(Math.random()).slice(2);}catch{return String(Math.random()).slice(2);}})();
 /* global state, centralBusy, updateEverywhere, refresh */
 const defaults={
  getState:()=>typeof state!=='undefined'?state:null,
  setState:next=>{state=next;},
  isBusy:()=>typeof centralBusy!=='undefined'&&!!centralBusy,
  update:()=>{if(typeof updateEverywhere==='function')updateEverywhere();},
  refresh:()=>typeof refresh==='function'?refresh():Promise.resolve()
 };
 let hooks={...defaults},queued=null;
 // Estado mais velho ou igual ao atual (pelo generated_at do servidor) não é aplicado. Sem generated_at (antes da S2), aplica.
 const older=(next,current)=>!!(current&&next&&typeof next.generated_at==='string'&&typeof current.generated_at==='string'&&next.generated_at<=current.generated_at);
 function apply(next,origin='action'){
  if(!next||typeof next!=='object')return 'ignored';
  if(older(next,hooks.getState()))return 'stale';
  if(hooks.isBusy()){queued={next,origin};return 'queued';}
  // Mescla como os caminhos de hoje (central.js, monthly.js, general.js, earnings.js): o estado das rotas de escrita não traz os
  // campos do agente (ai_*), que só /api/state acrescenta (server.py, do_GET).
  const current=hooks.getState();hooks.setState(current?{...current,...next}:next);hooks.update(next,origin);
  return 'applied';
 }
 // Chamado quando o centralBusy termina: aplica só o último estado guardado.
 function flush(){if(!queued||hooks.isBusy())return 'idle';const {next,origin}=queued;queued=null;return apply(next,origin);}
 function refreshNow(reason){return Promise.resolve(hooks.refresh(reason));}
 function configure(custom){hooks={...defaults,...(custom||{})};queued=null;}
 const api={apply,flush,refreshNow,tabId,ORIGINS,configure};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 else root.ReiSync=api;
})(typeof window!=='undefined'?window:globalThis);
