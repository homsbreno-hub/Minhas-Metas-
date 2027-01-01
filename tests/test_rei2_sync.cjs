/* Rei 2 (3.15.0), fatia S5: tempo real no cliente (static/rei-sync.js e os pontos de app.js e central.js que passam por ele).
 * Contrato em docs/rei2/contratos.md, seção 5.1. Sem navegador e sem rede: ganchos falsos (configure) e o código real de
 * central.js e app.js sobre um documento falso. Só dados fictícios.
 */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const sync=require('../static/rei-sync.js');
const STATIC=path.join(__dirname,'..','static');
const at=n=>'2026-12-29T10:00:00.'+String(n).padStart(6,'0')+'-03:00';
// generated_at de um estado feito no instante ``ms`` (relógio do servidor = relógio do aparelho), no formato do servidor.
const atMs=(ms,n)=>{const local=new Date(ms-3*3600000).toISOString().slice(0,19);return local+'.'+String(n).padStart(6,'0')+'-03:00';};

// Ganchos falsos: guardam tudo o que o ReiSync pediu ao painel.
function harness(initial,extra={}){
 const box={state:initial,busy:false,chatBusy:false,visible:true,updates:[],refreshes:[],posts:[],badges:[],days:0,screens:[],opens:[],timers:[],cleared:[],now:Date.parse('2026-12-29T10:00:00-03:00'),
  versions:[],passiveSeen:[]};
 sync.configure({getState:()=>box.state,setState:n=>{box.state=n;},isBusy:()=>box.busy,chatBusy:()=>box.chatBusy,visible:()=>box.visible,
  update:(n,o)=>{box.updates.push(o);box.passiveSeen.push(sync.passive());},refresh:r=>{box.refreshes.push(r);return Promise.resolve();},
  post:m=>box.posts.push(m),badge:(w,o)=>box.badges.push({w,o}),openDay:()=>{box.days++;},screens:(s,o)=>{box.screens.push(s.date);box.opens.push(!!(o&&o.open));return false;},
  fetchVersion:async()=>{const next=box.versions.shift();if(next instanceof Error)throw next;return next;},
  now:()=>box.now,setTimer:(fn,ms)=>{box.timers.push({fn,ms});return box.timers.length;},clearTimer:id=>box.cleared.push(id),...extra});
 return box;
}
const reply=(status,body)=>({status,ok:status>=200&&status<300,json:async()=>body});

test('apply descarta estado mais velho ou igual e aplica o mais novo',()=>{
 const box=harness({generated_at:at(5),n:1});
 assert.equal(sync.apply({generated_at:at(5),n:2},'poll'),'stale');
 assert.equal(sync.apply({generated_at:at(4),n:3},'broadcast'),'stale');
 assert.equal(sync.apply({generated_at:at(6),n:4},'action'),'applied');
 assert.equal(box.state.n,4);assert.deepEqual(box.updates,['action']);
 assert.equal(sync.apply(null,'poll'),'ignored');assert.equal(sync.apply([1],'poll'),'ignored');
});

test('com centralBusy, guarda só o estado mais novo e aplica no flush; o mais velho que o aplicado depois cai',()=>{
 const box=harness({generated_at:at(1),n:0});box.busy=true;
 assert.equal(sync.apply({generated_at:at(3),n:3},'poll'),'queued');
 assert.equal(sync.apply({generated_at:at(2),n:2},'broadcast'),'queued','o mais velho não substitui o guardado');
 assert.equal(box.state.n,0);assert.equal(sync.flush(),'idle','ainda ocupado');
 box.busy=false;assert.equal(sync.flush(),'applied');assert.equal(box.state.n,3);assert.deepEqual(box.updates,['poll']);
 // A consulta que começou antes da ação desta aba chega depois do resultado dela: não volta o painel para trás.
 box.busy=true;sync.apply({generated_at:at(4),n:4},'poll');box.busy=false;
 assert.equal(sync.apply({generated_at:at(5),n:5},'action'),'applied');assert.equal(sync.flush(),'stale');assert.equal(box.state.n,5);
});

test('mescla o estado novo (campos ai_* de /api/state continuam) e tira a marca otimista',()=>{
 const box=harness({ai_status:'ready',n:1,__optimistic:true});
 sync.apply({n:2},'action');
 assert.deepEqual(box.state,{ai_status:'ready',n:2});
});

test('restore volta ao retrato sem conferir generated_at e sem avisar as outras abas',()=>{
 const box=harness({generated_at:at(9),n:9,__optimistic:true});
 assert.equal(sync.restore({generated_at:at(1),n:1}),'applied');
 assert.deepEqual(box.state,{generated_at:at(1),n:1});assert.deepEqual(box.posts,[]);assert.deepEqual(box.updates,['restore']);
 assert.deepEqual(box.passiveSeen,[true],'retrato restaurado não comemora');
});

test('aviso às outras abas: só quando a mudança veio desta aba (nem consulta nem outra aba)',()=>{
 const box=harness({generated_at:at(1),date:'2026-12-29',month:'2026-12'});
 for(const [i,origin] of ['action','chat','day','seen','expiry','poll','broadcast'].entries())sync.apply({generated_at:at(10+i),version:'v1:'+i},origin);
 assert.deepEqual(box.posts.map(p=>p.version),['v1:0','v1:1','v1:2','v1:3','v1:4']);
 for(const p of box.posts){assert.equal(p.type,'state-changed');assert.equal(p.from,sync.tabId);}
});

test('mensagem de outra aba relê o painel; a própria, a mesma versão e o envio do chat não',async()=>{
 const box=harness({generated_at:at(1)});
 sync.apply({generated_at:at(2),version:'v1:aaaa'},'action');
 assert.equal(sync.receive({type:'state-changed',version:'v1:bbbb',from:'outra-aba'}),'refresh');
 assert.equal(sync.receive({type:'state-changed',version:'v1:bbbb',from:sync.tabId}),'ignored');
 assert.equal(sync.receive({type:'state-changed',version:'v1:aaaa',from:'outra-aba'}),'same');
 assert.equal(sync.receive({type:'outra-coisa',from:'outra-aba'}),'ignored');
 assert.equal(sync.receive(null),'ignored');
 box.chatBusy=true;assert.equal(sync.receive({type:'state-changed',version:null,from:'outra-aba'}),'deferred');
 assert.deepEqual(box.refreshes,['broadcast']);
 box.chatBusy=false;sync.flush();assert.deepEqual(box.refreshes,['broadcast','broadcast'],'o aviso guardado vira releitura no fim do envio');
});

test('consulta de versão: mudou relê, igual não; aba oculta não consulta',async()=>{
 const box=harness({generated_at:at(1)});
 sync.apply({generated_at:at(2),version:'v1:1111'},'action');
 box.versions.push(reply(200,{version:'v1:1111'}));assert.equal(await sync.poll(),'same');
 box.versions.push(reply(200,{version:'v1:2222'}));assert.equal(await sync.poll(),'changed');
 assert.deepEqual(box.refreshes,['poll']);assert.equal(sync.versionLive(),true);
 box.visible=false;box.versions.push(reply(200,{version:'v1:3333'}));assert.equal(await sync.poll(),'hidden');assert.equal(box.versions.length,1,'nada foi pedido');
 box.visible=true;box.chatBusy=true;assert.equal(await sync.poll(),'busy');assert.deepEqual(box.refreshes,['poll']);
});

test('servidor sem version no estado: a versão consultada vira a conhecida',async()=>{
 const box=harness({n:1});
 box.versions.push(reply(200,{version:'v1:aaaa'}),reply(200,{version:'v1:aaaa'}));
 assert.equal(await sync.poll(),'changed');assert.equal(await sync.poll(),'same');assert.deepEqual(box.refreshes,['poll']);
});

test('consulta para com 401 e 503 e só volta no próximo foco; 404 fica com a atualização completa',async()=>{
 for(const status of [401,503]){
  const box=harness({generated_at:at(1)});
  box.versions.push(reply(status,{error:'x'}));assert.equal(await sync.poll(),'stopped');assert.equal(sync.stopped(),true);
  box.versions.push(reply(200,{version:'v1:9'}));assert.equal(await sync.poll(),'stopped');assert.equal(box.versions.length,1,'parada: nada foi pedido');
  assert.equal(await sync.wake(),'changed');assert.deepEqual(box.refreshes,['poll']);assert.equal(sync.stopped(),false);
 }
 const box=harness({generated_at:at(1)});
 box.versions.push(reply(404,{error:'x'}));assert.equal(await sync.poll(),'unsupported');assert.equal(sync.versionLive(),false);
 assert.equal(await sync.poll(),'unsupported');assert.equal(await sync.wake(),'unsupported');assert.deepEqual(box.refreshes,['poll'],'sem /api/version, a volta para a aba relê tudo');
 const offline=harness({generated_at:at(1)});offline.versions.push(new Error('rede'));assert.equal(await sync.poll(),'offline');assert.equal(sync.stopped(),false,'sem rede, tenta de novo na próxima');
});

test('selo: desenhado com state.rei.waiting a cada estado; o pop só quando o número sobe',()=>{
 const box=harness({generated_at:at(1)});
 sync.apply({generated_at:at(2)},'action');assert.deepEqual(box.badges,[],'sem state.rei (servidor antigo), o selo não é tocado');
 const waiting=count=>({count,items:[]});
 sync.apply({generated_at:at(3),rei:{waiting:waiting(1)}},'action');
 sync.apply({generated_at:at(4),rei:{waiting:waiting(1)}},'poll');
 sync.apply({generated_at:at(5),rei:{waiting:waiting(3)}},'broadcast');
 sync.apply({generated_at:at(6),rei:{waiting:waiting(0)}},'action');
 assert.deepEqual(box.badges.map(b=>[b.w.count,b.o.animate]),[[1,true],[1,false],[3,true],[0,false]]);
});

test('dia ou mês novo: abertura do dia; telas cheias (ReiScreens.check) a cada estado aplicado',()=>{
 const box=harness(null);
 sync.apply({generated_at:at(1),date:'2026-12-29',month:'2026-12'},'action');
 sync.apply({generated_at:at(2),date:'2026-12-29',month:'2026-12'},'poll');
 sync.apply({generated_at:at(3),date:'2026-12-30',month:'2026-12'},'expiry');
 sync.apply({generated_at:at(4),date:'2026-12-30',month:'2027-01'},'poll');
 assert.equal(box.days,3,'a abertura do dia só com dia ou mês novo');
 // Revisão da integração: no mesmo dia, o estado de outro aparelho também passa pela tela (fecha a tela do mês não batido
 // fechada lá e acerta os Lembretes do Rei).
 assert.deepEqual(box.screens,['2026-12-29','2026-12-29','2026-12-30','2026-12-30']);
 // Segunda revisão: a tela só pode abrir no primeiro estado e na virada do dia ou do mês; no meio do uso, ela só acompanha.
 assert.deepEqual(box.opens,[true,false,true,true]);
 sync.apply({generated_at:at(4),date:'2026-12-30',month:'2027-01'},'poll');
 assert.equal(box.screens.length,4,'estado velho ou igual não chega à tela');
});

test('next_expiry_at agenda uma releitura; o mesmo instante não dispara duas vezes',async()=>{
 const box=harness({generated_at:at(1)});
 const soon='2026-12-29T10:30:00-03:00';
 sync.apply({generated_at:at(2),rei:{waiting:{count:0,items:[]},next_expiry_at:soon}},'action');
 assert.equal(box.timers.length,1);assert.equal(box.timers[0].ms,30*60000+500);
 sync.apply({generated_at:at(3),rei:{waiting:{count:0,items:[]},next_expiry_at:soon}},'poll');assert.equal(box.timers.length,1,'mesmo instante: o temporizador fica');
 box.timers[0].fn();assert.deepEqual(box.refreshes,['expiry']);
 box.now=Date.parse(soon)+1000;
 sync.apply({generated_at:atMs(box.now,4),rei:{waiting:{count:0,items:[]},next_expiry_at:soon}},'expiry');assert.equal(box.timers.length,1,'instante já disparado não entra em laço');
 sync.apply({generated_at:atMs(box.now,5),rei:{waiting:{count:0,items:[]},next_expiry_at:'2026-12-30T00:00:00-03:00'}},'expiry');
 assert.equal(box.timers.length,2);assert.equal(box.timers[1].ms,Date.parse('2026-12-30T00:00:00-03:00')-box.now+500);
 sync.apply({generated_at:atMs(box.now,6),rei:{waiting:{count:0,items:[]},next_expiry_at:null}},'poll');assert.ok(box.cleared.includes(2),'sem vencimento, o temporizador sai');
});

// Revisão da integração (servidor-01): a releitura do vencimento que chega antes do instante no servidor (relógio do aparelho
// adiantado) ou que falha (rede) tenta de novo; sem isso o selo e os botões ficavam velhos até a próxima escrita.
const flushAsync=()=>new Promise(resolve=>setImmediate(resolve));
test('releitura do vencimento que chega cedo (relógio adiantado) tenta de novo até o servidor passar do instante',async()=>{
 const soon='2026-12-29T10:30:00-03:00',midnight='2026-12-30T00:00:00-03:00';
 const replies=[];
 const box=harness({generated_at:at(1)},{refresh:r=>{box.refreshes.push(r);const next=replies.shift();if(next)sync.apply(next,r);return Promise.resolve();}});
 sync.apply({generated_at:at(2),rei:{waiting:{count:1,items:[]},next_expiry_at:soon}},'action');
 box.now=Date.parse(soon)-1000;  // o timer dispara 1 s antes do instante no relógio do servidor
 replies.push({generated_at:atMs(box.now,3),rei:{waiting:{count:1,items:[]},next_expiry_at:soon}});
 box.timers[0].fn();await flushAsync();
 assert.deepEqual(box.refreshes,['expiry']);
 assert.equal(box.timers.length,2,'mesmo instante de volta: nova tentativa');assert.equal(box.timers[1].ms,2000);
 replies.push({generated_at:atMs(box.now,4),rei:{waiting:{count:0,items:[]},next_expiry_at:midnight}});
 box.timers[1].fn();await flushAsync();
 assert.deepEqual(box.refreshes,['expiry','expiry']);assert.equal(box.state.rei.waiting.count,0);
 assert.equal(box.timers.length,3,'a meia-noite fica agendada');assert.equal(box.timers[2].ms,Date.parse(midnight)-box.now+500);
});

test('releitura do vencimento que falha tenta de novo, com limite; a consulta seguinte relê o que ficou devendo',async()=>{
 const soon='2026-12-29T10:30:00-03:00';
 let fail=true;
 const box=harness({generated_at:at(1)},{refresh:r=>{box.refreshes.push(r);return fail?Promise.reject(new Error('sem rede')):Promise.resolve();}});
 sync.apply({generated_at:at(2),version:'v1:1111',rei:{waiting:{count:1,items:[]},next_expiry_at:soon}},'action');
 box.now=Date.parse(soon)+600;
 box.timers[0].fn();await flushAsync();
 assert.deepEqual(box.timers.slice(1).map(t=>t.ms),[2000]);
 box.timers[1].fn();await flushAsync();box.timers[2].fn();await flushAsync();box.timers[3].fn();await flushAsync();
 assert.equal(box.refreshes.length,4);assert.equal(box.timers.length,4,'depois de três novas tentativas, para (sem laço)');
 assert.deepEqual(box.timers.slice(1).map(t=>t.ms),[2000,5000,15000]);
 fail=false;box.versions.push(reply(200,{version:'v1:1111'}));
 assert.equal(await sync.poll(),'same');
 assert.deepEqual(box.refreshes,['expiry','expiry','expiry','expiry','expiry'],'a rede voltou: a consulta relê o vencimento devido');
 box.versions.push(reply(200,{version:'v1:1111'}));await sync.poll();await flushAsync();
 assert.ok(box.refreshes.length<=6,'sem releitura a cada consulta depois de resolvido');
});

test('passive: verdadeiro só durante o redesenho de uma mudança que não veio desta aba',()=>{
 const box=harness({generated_at:at(1)});
 const origins=['action','chat','poll','broadcast','expiry','day','seen'];
 origins.forEach((origin,i)=>sync.apply({generated_at:at(2+i)},origin));
 assert.deepEqual(box.passiveSeen,[false,false,true,true,true,true,true]);
 assert.equal(sync.passive(),false,'fora do redesenho');assert.equal(sync.origin(),null);
});

// ---- Código real de central.js e app.js sobre um documento falso (mesma montagem de test_receive_notice.cjs) ----
function fakeElement(tag='div'){
 const n={tag,className:'',textContent:'',value:'',hidden:false,required:false,disabled:false,children:[],dataset:{},style:{},listeners:{},attributes:{},open:false,scrollTop:0,scrollHeight:0,
  append(...items){n.children.push(...items);},replaceChildren(...items){n.children=items;},addEventListener(type,fn){n.listeners[type]=fn;},setAttribute(k,v){n.attributes[k]=v;},removeAttribute(){},
  validationMessage:'',setCustomValidity(text){n.validationMessage=text;},
  closest(){return n.wrapper||(n.wrapper=fakeElement('label'));},showModal(){n.open=true;},close(){n.open=false;},focus(){},select(){},remove(){},after(){},reset(){},contains(){return false;},
  classList:{add(){},remove(){},toggle(){},contains(){return false;}},querySelector(){return null;},querySelectorAll(){return [];}};
 return n;
}
function screen(initial){
 const elements={},calls={recalculate:0,render:0,fetched:[]};
 const document={getElementById:id=>elements[id]||(elements[id]=fakeElement()),createElement:tag=>fakeElement(tag),addEventListener(){},querySelectorAll:()=>[],querySelector:()=>null,body:fakeElement('body'),activeElement:null};
 const timer=(fn,ms)=>{const t=setTimeout(fn,ms);t.unref?.();return t;};
 const context=vm.createContext({document,initialState:initial,console,calls,setInterval(){},setTimeout:timer,clearTimeout,structuredClone,crypto:{randomUUID:()=>'chave'},
  fetch:(...args)=>context.fetchImpl(...args),fetchImpl:()=>new Promise(()=>{}),
  prefersReducedMotion:()=>true,presentToast(){},renderExperience(){},showView(){},showSyncError(){},toggleAssistant(){},addEventListener(){}});
 context.window=context;
 vm.runInContext('let assistantOpen=false,assistantCloseTimer,assistantRestored=false;',context);
 for(const file of ['presentation.js','rei-sync.js','central.js','work.js','app.js'])vm.runInContext(fs.readFileSync(path.join(STATIC,file),'utf8'),context,{filename:file});
 vm.runInContext('state=initialState;const realRecalculate=MetaPresentation.recalculate;MetaPresentation={...MetaPresentation,recalculate:s=>{calls.recalculate++;return realRecalculate(s);}};const realRender=render;render=()=>{calls.render++;realRender();};',context);
 // O ReiSync de verdade, carregado na página falsa: os ganchos padrão usam state, centralBusy e updateEverywhere desta página.
 context.ReiSync.configure({post(){},fetchVersion:()=>new Promise(()=>{})});
 return {context,elements,calls,sync:context.ReiSync,run:code=>vm.runInContext(code,context)};
}
const panel=extra=>({date:'2026-12-29',month:'2026-12',month_end:'2026-12-31',goal_start:'2026-10-08',deadline:'2026-12-31',goal_cents:3000000,owner:'Pessoa fictícia',
 workplaces:[],schedule:[],ledger:[{id:'e1',source:'Clínica Sol',label:'Plantão fictício',amount_cents:20000,status:'pending',due_on:'2026-12-27',income_category:'freelance',revision:0}],
 due:[],pending_proposals:[],messages:[],active_shift:null,monthly_target_cents:800000,monthly_received_cents:0,monthly_pending_cents:20000,monthly_gap_cents:780000,...extra});

test('apply no painel passa por updateEverywhere: recalcula, redesenha e não refaz o relatório com filtros alterados',()=>{
 const ui=screen(panel());
 ui.run("activeFilters={from:'2026-10-08',to:'2026-12-31',basis:'payment',source:'',income_category:'',include_undated:true};filterDirty=false;incomeReport=null;");
 const before=ui.calls.recalculate;
 assert.equal(ui.sync.apply({generated_at:at(1),owner:'Outra pessoa fictícia'},'poll'),'applied');
 assert.equal(ui.calls.recalculate,before+1,'apply chama recalculate');assert.ok(ui.calls.render>0);
 assert.equal(ui.run('state.owner'),'Outra pessoa fictícia');assert.notEqual(ui.run('incomeReport'),null,'relatório refeito');
 ui.run("incomeReport=null;filterDirty=true;");ui.sync.apply({generated_at:at(2)},'poll');
 assert.equal(ui.run('incomeReport'),null,'com filterDirty, o relatório não é refeito');
});

test('atualização passiva não apaga um editor aberto em "Esperando você"; a desta aba redesenha',()=>{
 const ui=screen(panel({due:[{id:'e1',source:'Clínica Sol',label:'Plantão fictício',amount_cents:20000,status:'pending',due_on:'2026-12-27',income_category:'freelance',revision:0}]}));
 const list=ui.elements['due-list']||ui.run("$('due-list')");ui.run('renderCentral()');
 const editor={className:'inline-confirm'};list.children.push(editor);list.querySelector=sel=>list.children.includes(editor)&&/inline-confirm/.test(sel)?editor:null;
 // Outra aba confirmou o recebimento: o lançamento chega como recebido.
 const received=[{id:'e1',source:'Clínica Sol',label:'Plantão fictício',amount_cents:20000,status:'received',received_on:'2026-12-29',due_on:'2026-12-27',income_category:'freelance',revision:1}];
 ui.sync.apply({generated_at:at(1),ledger:received},'broadcast');
 assert.ok(list.children.includes(editor),'o editor continua');assert.equal(ui.elements['due-count'].textContent,'0 confirmações','o número muda na hora');
 ui.sync.apply({generated_at:at(2),ledger:received},'action');
 assert.equal(list.children.includes(editor),false,'a ação desta aba redesenha a lista');
});

test('P13: a mudança otimista marca o estado; o estado do servidor tira a marca',()=>{
 const ui=screen(panel());
 ui.run("optimisticCommand({action:'receive',id:'e1'})");assert.equal(ui.run('state.__optimistic'),true);
 ui.sync.apply({generated_at:at(1)},'action');assert.equal(ui.run('state.__optimistic'),undefined);
});

// Os timers da página falsa usam unref (as releituras de 2, 5 e 15 s não seguram o processo). Nos testes que esperam
// o atraso mínimo do "digitando" (settle), o Node 22 encerraria o laço com a promessa pendente: segura o processo até o fim.
const keepAlive=async fn=>{const hold=setInterval(()=>{},1000);try{return await fn();}finally{clearInterval(hold);}};
test('P12: a resposta do chat com state é aplicada pela fila (origem chat), sem uma releitura a mais',()=>keepAlive(async()=>{
 const ui=screen(panel());const applied=[];
 ui.context.ReiSync={apply:(next,origin)=>{applied.push([next.n,origin]);return 'applied';},flush(){},restore(){},versionLive:()=>true,passive:()=>false};
 ui.context.fetchImpl=async(url,opts)=>{ui.calls.fetched.push(url);return {status:200,ok:true,json:async()=>url==='/api/chat'?{ok:true,mode:'rules',state:{n:7}}:{n:99}};};
 await ui.run("sendChat('oi')");
 assert.deepEqual(applied,[[7,'chat']]);assert.deepEqual(ui.calls.fetched,['/api/chat'],'sem GET /api/state depois');
 // Servidor sem state na resposta: relê o painel, também com a origem chat.
 applied.length=0;ui.calls.fetched.length=0;ui.context.fetchImpl=async url=>{ui.calls.fetched.push(url);return {status:200,ok:true,json:async()=>url==='/api/chat'?{ok:true,mode:'rules'}:{n:8,date:'2026-12-29'}};};
 await ui.run("sendChat('de novo')");
 assert.deepEqual(applied,[[8,'chat']]);assert.deepEqual(ui.calls.fetched,['/api/chat','/api/state']);
}));

test('ação em "Esperando você": resultado pela fila, retrato de volta na recusa e flush no fim',()=>keepAlive(async()=>{
 const due=[{id:'e1',source:'Clínica Sol',label:'Plantão fictício',amount_cents:20000,status:'pending',due_on:'2026-12-27',income_category:'freelance',revision:0}];
 const spy=(ui,log)=>{ui.context.ReiSync={apply:(next,origin)=>{log.push(['apply',origin,ui.run('centralBusy')]);return 'applied';},restore:s=>{log.push(['restore',s.ledger[0].status]);return 'applied';},
  flush:()=>{log.push(['flush',ui.run('centralBusy')]);},versionLive:()=>true,passive:()=>false};};
 const ui=screen(panel({due})),log=[];spy(ui,log);
 ui.context.fetchImpl=async url=>({status:200,ok:true,json:async()=>({ok:true,state:{n:1},message:'ok'})});
 assert.equal(await ui.run("centralCommand({action:'receive',id:'e1',revision:0})"),true);
 assert.deepEqual(log,[['apply','action',false],['flush',false]],'o resultado entra com centralBusy desligado e o flush vem depois');
 const refused=screen(panel({due})),refusedLog=[];spy(refused,refusedLog);
 refused.context.fetchImpl=async url=>url==='/api/action'?{status:409,ok:false,json:async()=>({error:'Este registro mudou em outra ação.'})}:{status:200,ok:true,json:async()=>({n:2})};
 assert.equal(await refused.run("centralCommand({action:'receive',id:'e1',revision:0})"),false);
 assert.deepEqual(refusedLog,[['restore','pending'],['apply','action',false],['flush',false]],'recusa: o retrato de antes (sem o otimista), a leitura oficial e o flush');
}));
