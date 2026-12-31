/* Tempo real do painel (Rei 2, 3.15.0). Contrato em docs/rei2/contratos.md, seção 5.1.
 * Todo estado novo do servidor passa por ReiSync.apply: a resposta de uma escrita desta aba, a releitura depois de uma escrita,
 * a consulta de versão (/api/version, a cada 8 s com a aba visível), o aviso de outra aba (BroadcastChannel, com o evento
 * storage como alternativa) e o vencimento de um campo que depende do relógio (state.rei.next_expiry_at).
 * - Estado mais velho ou igual ao atual (generated_at do servidor) não é aplicado; com uma ação em andamento (centralBusy), só o
 *   último estado fica guardado e entra no flush, quando a ação termina.
 * - O estado é mesclado no atual (as rotas de escrita não trazem os campos ai_*, que só GET /api/state acrescenta) e o painel é
 *   redesenhado pelo caminho de updateEverywhere (central.js): recalculate, render, empresas e relatório.
 * - Depois: o selo do Rei (placeReiBadge, assistant.js), o aviso às outras abas (só quando a mudança veio desta aba), a abertura
 *   do dia quando a data ou o mês mudam, as telas cheias (ReiScreens.check) a cada estado aplicado e o próximo vencimento.
 * - Atualização que veio de fora desta aba (consulta, outra aba, relógio): passive() é verdadeiro durante o redesenho, para o
 *   emotion.js não mostrar frase de recebimento, reação nem comemoração na aba que só acompanha.
 * Os ganchos (`hooks`) existem para os testes em Node; no navegador os padrões usam as funções globais do painel.
 */
(function(root){
 'use strict';
 const ORIGINS=['action','chat','poll','broadcast','day','seen','expiry','payday'];
 // Origens desta aba: a pessoa fez algo aqui. As outras só acompanham o que mudou em outro lugar ou com o relógio.
 const OWN=new Set(['action','chat']),RELAYED=new Set(['poll','broadcast']);
 const POLL_MS=8000,CHANNEL='minhas-metas',STORAGE_KEY='meta-sync:state-changed',DAY_MS=86400000;
 // Nova tentativa da releitura do vencimento que falhou ou chegou antes do instante no servidor (relógio do aparelho adiantado).
 const RETRY_MS=[2000,5000,15000];
 const tabId=(()=>{try{return root.crypto&&root.crypto.randomUUID?root.crypto.randomUUID():String(Math.random()).slice(2);}catch{return String(Math.random()).slice(2);}})();
 /* global state, centralBusy, busy, updateEverywhere, refresh, placeReiBadge, openDay */
 const doc=()=>typeof document!=='undefined'?document:null;
 let channel=null;
 const defaults={
  getState:()=>typeof state!=='undefined'?state:null,
  setState:next=>{state=next;},
  isBusy:()=>typeof centralBusy!=='undefined'&&!!centralBusy,
  // Envio do chat em andamento: o fim do envio relê o painel, então a consulta e o aviso de outra aba esperam por ele.
  chatBusy:()=>typeof busy!=='undefined'&&!!busy,
  update:()=>{if(typeof updateEverywhere==='function')updateEverywhere();},
  refresh:reason=>typeof refresh==='function'?refresh(reason):Promise.resolve(),
  badge:(waiting,options)=>{if(typeof placeReiBadge==='function')placeReiBadge(waiting,options);},
  openDay:()=>{if(typeof openDay==='function')Promise.resolve(openDay()).catch(()=>{});},
  screens:(next,options)=>root.ReiScreens&&typeof root.ReiScreens.check==='function'?root.ReiScreens.check(next,options):false,
  post:message=>{
   if(channel){channel.postMessage(message);return;}
   try{root.localStorage.setItem(STORAGE_KEY,JSON.stringify({...message,at:Date.now()}));}catch{}
  },
  fetchVersion:()=>fetch('/api/version',{cache:'no-store',credentials:'same-origin'}),
  visible:()=>{const d=doc();return !d||d.visibilityState!=='hidden';},
  now:()=>Date.now(),
  setTimer:(fn,ms)=>setTimeout(fn,ms),
  clearTimer:id=>clearTimeout(id),
  // Rei 3 (P6): pedido dos pagamentos do dia. O servidor decide se cria a mensagem (seção 4 do contrato da Rei 3).
  postPayday:body=>typeof root.api==='function'?root.api('/api/rei-payday',body):Promise.reject(Error('sem api')),
  requestKey:()=>{try{return root.crypto&&root.crypto.randomUUID?root.crypto.randomUUID():'payday-'+String(Math.random()).slice(2);}catch{return 'payday-'+String(Math.random()).slice(2);}}
 };
 let hooks={...defaults},queued=null,applying=null,knownVersion=null,lastCount=null;
 let expiryTimer=null,expiryAt=null,expiryFired=-Infinity,retries=0,owed=null;
 let stopped=false,unsupported=false,live=false,inflight=false,pendingBroadcast=false,started=false;
 // Pagamentos do dia: (data:horário) já pedidos nesta aba, o pedido em andamento e a nova tentativa marcada (retry_at).
 let paydayAsked=new Set(),paydayInflight=false,paydayTimer=null;
 // Diferença entre o relógio do servidor e o do aparelho (generated_at do último estado recebido menos a hora em que chegou). Os
 // instantes do servidor (retry_at, next_expiry_at) são medidos no relógio do servidor: aparelho adiantado ou atrasado não muda
 // a hora do pedido (revisão 3: tempo-retry-relogio-adiantado, tempo-relogio-atrasado).
 let skew=0;
 const serverNow=()=>hooks.now()+skew;
 const stamp=s=>s&&typeof s.generated_at==='string'?s.generated_at:null;
 // Mais velho ou igual pelo generated_at (texto ISO, mesmo fuso). Sem generated_at (servidor antes da Rei 2), aplica.
 const older=(next,current)=>{const a=stamp(next),b=stamp(current);return !!(a&&b&&a<=b);};

 function apply(next,origin='action',receivedAt){
  if(!next||typeof next!=='object'||Array.isArray(next))return 'ignored';
  const current=hooks.getState();
  if(older(next,current))return 'stale';
  const arrived=Number.isFinite(receivedAt)?receivedAt:hooks.now();
  if(hooks.isBusy()){if(!queued||!older(next,queued.next))queued={next,origin,arrived};return 'queued';}
  const made=stamp(next)?Date.parse(stamp(next)):NaN;
  if(Number.isFinite(made))skew=made-arrived;
  // P13: o estado do servidor substitui o otimista; a marca __optimistic (lida pelo Rei) sai junto.
  const merged=current?{...current,...next}:{...next};delete merged.__optimistic;
  hooks.setState(merged);
  draw(next,origin);
  after(current,origin);
  return 'applied';
 }
 function draw(next,origin){applying=origin;try{hooks.update(next,origin);}finally{applying=null;}}
 function after(previous,origin){
  const s=hooks.getState()||{};
  if(typeof s.version==='string')knownVersion=s.version;
  // Selo: o número do que o Rei pergunta (state.rei.waiting, calculado no servidor). O pop só quando o número sobe.
  if(s.rei&&typeof s.rei==='object'){
   const waiting=s.rei.waiting||null,count=waiting&&Number.isInteger(waiting.count)?waiting.count:0;
   try{hooks.badge(waiting,{animate:count>(lastCount===null?0:lastCount)});}catch{}
   lastCount=count;
  }
  // Aviso às outras abas: não quando o estado veio de uma consulta ou de outra aba (elas já sabem, e não vira eco).
  if(!RELAYED.has(origin)){try{hooks.post({type:'state-changed',version:typeof s.version==='string'?s.version:null,from:tabId});}catch{}}
  // P15: dia ou mês novo (também no primeiro estado): abertura do dia. As telas cheias (ReiScreens.check, idempotente) veem todo
  // estado aplicado: a tela do mês não batido fecha quando outro aparelho a fecha, e os Lembretes do Rei acompanham o servidor.
  // Abrir a tela, só nessa virada: no meio do uso ela não abre por cima de quem está digitando (segunda revisão).
  const turn=!previous||previous.date!==s.date||previous.month!==s.month;
  if(turn){try{hooks.openDay();}catch{}}
  try{hooks.screens(s,{open:turn});}catch{}
  schedule(s.rei&&s.rei.next_expiry_at);
  payday(s);
 }
 /* Rei 3 (P6, seção 9.1 do contrato): com state.rei.payday.due verdadeiro, POST /api/rei-payday uma vez por (data, horário) nesta
  * aba. A resposta passa por apply(…,'payday'), que só acompanha (sem frase, reação nem confete). Com created false e retry_at
  * (rascunho vivo, cartão esperando, mensagem recente), nova tentativa nesse instante, depois de reler o painel (o horário pode
  * ter deixado de valer). Falha de rede: o mesmo em 30 s. Ação ou envio do chat em andamento: confere de novo em 5 s, para não
  * interromper. Lembretes desligados ou sem horário vencido: nada. */
 // PAYDAY_MIN_MS: piso de qualquer nova tentativa (antes, 1 s; com retry_at já vencido no relógio do aparelho virava um laço).
 const PAYDAY_WAIT_MS=5000,PAYDAY_FAIL_MS=30000,PAYDAY_MIN_MS=5000;
 const paydayKeyOf=s=>{
  const rei=s&&s.rei,p=rei&&rei.payday;
  if(!p||p.due!==true||rei.reminders==='off'||!/^\d{4}-\d{2}-\d{2}$/.test(String(p.date||''))||!['09','13','19'].includes(p.slot))return null;
  return p.date+':'+p.slot;
 };
 function paydayLater(ms,reread=false){
  if(paydayTimer!==null)hooks.clearTimer(paydayTimer);
  paydayTimer=hooks.setTimer(()=>{
   paydayTimer=null;
   if(!reread){payday(hooks.getState());return;}
   // A releitura passa por apply, que já confere o pagamento do dia; a conferência depois cobre a releitura ignorada.
   refreshNow('expiry').then(()=>payday(hooks.getState()),()=>paydayLater(PAYDAY_FAIL_MS,true));
  },Math.max(PAYDAY_MIN_MS,Math.min(DAY_MS,ms)));
 }
 function payday(s){
  const key=paydayKeyOf(s);
  if(!key||paydayAsked.has(key)||paydayInflight)return 'none';
  if(hooks.isBusy()||hooks.chatBusy()){paydayLater(PAYDAY_WAIT_MS);return 'wait';}
  paydayAsked.add(key);paydayInflight=true;
  let request;
  try{request=Promise.resolve(hooks.postPayday({request_key:hooks.requestKey()}));}catch(error){request=Promise.reject(error);}
  request.then(result=>{
   paydayInflight=false;
   // Primeiro o estado (com a chave ainda marcada, o redesenho não pede de novo); depois, se for o caso, a nova tentativa.
   if(result&&result.state)apply(result.state,'payday');
   const retry=result&&result.created===false&&typeof result.retry_at==='string'?Date.parse(result.retry_at):NaN;
   // No relógio do servidor: retry_at menos o generated_at da própria resposta (sem ele, o relógio do servidor estimado).
   const made=result&&result.state&&stamp(result.state)?Date.parse(stamp(result.state)):NaN;
   if(Number.isFinite(retry)){paydayAsked.delete(key);paydayLater(retry-(Number.isFinite(made)?made:serverNow())+500,true);}
  },()=>{paydayInflight=false;paydayAsked.delete(key);paydayLater(PAYDAY_FAIL_MS,true);});
  return 'asked';
 }
 // Volta a um retrato tirado antes de uma ação recusada (central.js): sem mescla e sem conferir generated_at, porque o retrato é
 // o estado que estava na tela. Não avisa as outras abas: nada mudou no servidor.
 function restore(snapshot){
  if(!snapshot||typeof snapshot!=='object')return 'ignored';
  hooks.setState(snapshot);draw(snapshot,'restore');
  const s=hooks.getState()||{};
  if(s.rei&&s.rei.waiting){try{hooks.badge(s.rei.waiting,{animate:false});}catch{}lastCount=Number.isInteger(s.rei.waiting.count)?s.rei.waiting.count:0;}
  return 'applied';
 }
 // Chamado quando a ação em andamento termina: aplica só o último estado guardado. Um aviso de outra aba que chegou durante um
 // envio do chat vira uma releitura agora.
 function flush(){
  if(hooks.isBusy())return 'idle';
  if(queued){const {next,origin,arrived}=queued;queued=null;return apply(next,origin,arrived);}
  if(pendingBroadcast&&!hooks.chatBusy()){pendingBroadcast=false;refreshNow('broadcast').catch(()=>{});}
  return 'idle';
 }
 function refreshNow(reason){
  try{return Promise.resolve(hooks.refresh(reason));}catch(error){return Promise.reject(error);}
 }
 // Próximo instante em que um campo que depende do relógio muda (rascunho, bom dia, opções, memória do chat, meia-noite).
 // Um mesmo instante só dispara uma vez pelo agendamento: se o servidor repetir um instante já disparado, nada entra em laço.
 // A releitura que falha, ou que volta com o mesmo instante (o relógio do aparelho estava adiantado e o servidor ainda não
 // passou dele), tenta de novo em 2, 5 e 15 s; depois disso, a próxima consulta de versão relê (`owed`).
 function schedule(at){
  const when=typeof at==='string'?Date.parse(at):NaN;
  if(when===expiryAt&&expiryTimer!==null)return;
  if(expiryTimer!==null){hooks.clearTimer(expiryTimer);expiryTimer=null;}
  expiryAt=null;
  if(!Number.isFinite(when)||when<=expiryFired)return;
  const delay=Math.min(DAY_MS,Math.max(1000,when-serverNow()+500));  // no relógio do servidor (revisão 3: tempo-relogio-atrasado)
  retries=0;owed=null;
  timer(when,delay);
 }
 function timer(when,delay){expiryAt=when;expiryTimer=hooks.setTimer(()=>{expiryTimer=null;expiryAt=null;fire(when);},delay);}
 function fire(when){
  expiryFired=when;
  refreshNow('expiry').then(()=>settle(when,false),()=>settle(when,true));
 }
 function settle(when,failed){
  if(expiryTimer!==null)return;  // o estado novo já agendou outro instante
  const s=hooks.getState(),rei=s&&s.rei;
  const next=rei&&typeof rei.next_expiry_at==='string'?Date.parse(rei.next_expiry_at):NaN;
  if(!failed&&next!==when){retries=0;owed=null;return;}
  if(retries>=RETRY_MS.length){owed=when;return;}
  timer(when,RETRY_MS[retries++]);
 }
 // Consulta de versão: só agregados no servidor. Mudou: relê o painel. 401 (sessão) ou 503 (servidor ocupado): para até o
 // próximo foco. 404 (servidor sem /api/version): fica com a atualização completa de app.js.
 async function poll(){
  if(stopped)return 'stopped';
  if(unsupported)return 'unsupported';
  if(!hooks.visible())return 'hidden';
  if(inflight)return 'busy';
  inflight=true;
  try{
   let response;
   try{response=await hooks.fetchVersion();}catch{return 'offline';}
   if(response.status===401||response.status===503){stopped=true;live=false;return 'stopped';}
   if(response.status===404){unsupported=true;live=false;return 'unsupported';}
   if(!response.ok)return 'error';
   let body;try{body=await response.json();}catch{return 'error';}
   const version=body&&typeof body.version==='string'?body.version:null;if(!version)return 'error';
   live=true;
   if(version===knownVersion){
    // A releitura de um vencimento ficou devendo (sem rede nas novas tentativas): a versão não muda com o relógio, então relê aqui.
    if(owed!==null&&expiryTimer===null){const when=owed;owed=null;retries=0;fire(when);}
    return 'same';
   }
   if(hooks.chatBusy())return 'busy';
   await refreshNow('poll');
   // Servidor sem version no estado: a versão consultada passa a ser a conhecida.
   const s=hooks.getState();if(!(s&&typeof s.version==='string'))knownVersion=version;
   return 'changed';
  }catch{return 'error';}
  finally{inflight=false;}
 }
 // Aba visível de novo, foco ou volta pelo histórico: a consulta recomeça (mesmo depois de 401 ou 503) e roda na hora.
 async function wake(){
  stopped=false;
  const result=await poll();
  if(result==='unsupported')await refreshNow('poll').catch(()=>{});
  return result;
 }
 function receive(message){
  if(!message||message.type!=='state-changed'||message.from===tabId)return 'ignored';
  if(typeof message.version==='string'&&message.version===knownVersion)return 'same';
  if(hooks.chatBusy()){pendingBroadcast=true;return 'deferred';}
  refreshNow('broadcast').catch(()=>{});
  return 'refresh';
 }
 function start(){
  if(started)return;started=true;
  const d=doc();
  try{if(typeof root.BroadcastChannel==='function'){channel=new root.BroadcastChannel(CHANNEL);channel.onmessage=event=>receive(event.data);}}catch{channel=null;}
  if(!channel&&typeof root.addEventListener==='function')root.addEventListener('storage',event=>{
   if(event.key!==STORAGE_KEY||!event.newValue)return;let message=null;try{message=JSON.parse(event.newValue);}catch{}receive(message);});
  if(d&&typeof d.addEventListener==='function')d.addEventListener('visibilitychange',()=>{if(hooks.visible())wake();});
  if(typeof root.addEventListener==='function'){root.addEventListener('focus',()=>wake());root.addEventListener('pageshow',event=>{if(event.persisted)wake();});}
  setInterval(()=>{poll();},POLL_MS);
 }
 function configure(custom){
  hooks={...defaults,...(custom||{})};queued=null;applying=null;knownVersion=null;lastCount=null;
  if(expiryTimer!==null)defaults.clearTimer(expiryTimer);
  expiryTimer=null;expiryAt=null;expiryFired=-Infinity;retries=0;owed=null;stopped=false;unsupported=false;live=false;inflight=false;pendingBroadcast=false;
  if(paydayTimer!==null)defaults.clearTimer(paydayTimer);
  paydayAsked=new Set();paydayInflight=false;paydayTimer=null;skew=0;
 }
 const api={apply,flush,restore,refreshNow,poll,wake,receive,start,configure,payday,tabId,ORIGINS,POLL_MS,CHANNEL,
  origin:()=>applying,
  // Redesenho de uma mudança que não veio desta aba (consulta, outra aba, relógio, retrato restaurado).
  passive:()=>applying!==null&&!OWN.has(applying),
  versionLive:()=>live&&!stopped&&!unsupported,
  stopped:()=>stopped};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 else root.ReiSync=api;
})(typeof window!=='undefined'?window:globalThis);
