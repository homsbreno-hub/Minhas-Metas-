/* Rei 3 (3.16.0), fatia S6: pagamentos do dia no cliente (static/rei-sync.js e o caminho sem ReiSync de app.js). Contrato em
 * docs/rei3/contratos.md, seções 4 e 9.1. Sem navegador e sem rede: ganchos falsos (configure). Só dados fictícios.
 * - com state.rei.payday.due, um POST /api/rei-payday por (data, horário) nesta aba; a resposta entra por apply(…,'payday'),
 *   que só acompanha (sem frase, reação nem confete);
 * - created:false com retry_at: nova tentativa nesse instante; falha de rede: nova tentativa em 30 s;
 * - ação ou envio do chat em andamento: espera; Lembretes em 'off', horário fora da lista ou due falso: nada.
 */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const sync=require('../static/rei-sync.js');
const p=require('../static/presentation.js');
const at=n=>'2026-12-30T13:00:00.'+String(n).padStart(6,'0')+'-03:00';
const NOW=Date.parse('2026-12-30T13:00:05-03:00');
const payday=(extra={})=>({date:'2026-12-30',slot:'13',due:true,next_slot:'19',next_at:'2026-12-30T19:00:00-03:00',items:['e1'],message_id:null,seen:false,...extra});
const st=(n,rei={})=>({generated_at:at(n),date:'2026-12-30',month:'2026-12',rei:{reminders:'all',waiting:{count:0,items:[]},next_expiry_at:null,...rei}});
const tick=()=>new Promise(resolve=>setImmediate(resolve));

function harness(initial,answers=[]){
 const box={state:initial,busy:false,chatBusy:false,posts:[],updates:[],passive:[],timers:[],cleared:[],now:NOW,answers:[...answers]};
 sync.configure({getState:()=>box.state,setState:n=>{box.state=n;},isBusy:()=>box.busy,chatBusy:()=>box.chatBusy,visible:()=>true,
  update:(n,o)=>{box.updates.push(o);box.passive.push(sync.passive());},refresh:r=>{(box.refreshes||(box.refreshes=[])).push(r);if(box.reread){sync.apply(box.reread,r);box.reread=null;}return Promise.resolve();},post:()=>{},badge:()=>{},openDay:()=>{},screens:()=>false,
  fetchVersion:async()=>({status:404,ok:false}),now:()=>box.now,setTimer:(fn,ms)=>{box.timers.push({fn,ms});return box.timers.length;},clearTimer:id=>box.cleared.push(id),
  requestKey:()=>'chave-'+(box.posts.length+1),
  postPayday:body=>{box.posts.push(body);const next=box.answers.shift();return next instanceof Error?Promise.reject(next):Promise.resolve(next);}});
 return box;
}

test('payday vencido: um pedido por (data, horário); a resposta entra como "payday", que só acompanha',async()=>{
 const box=harness(st(1),[{created:true,message_id:42,state:st(3,{payday:payday({due:false,message_id:42})})}]);
 assert.equal(sync.apply(st(2,{payday:payday()}),'poll'),'applied');
 assert.deepEqual(box.posts,[{request_key:'chave-1'}]);
 await tick();
 assert.deepEqual(box.updates,['poll','payday']);assert.deepEqual(box.passive,[true,true],'"payday" não comemora nem mostra frase');
 assert.equal(box.state.rei.payday.message_id,42);
 // O mesmo horário de novo (outro estado com due ainda verdadeiro): não pede de novo nesta aba.
 sync.apply(st(4,{payday:payday()}),'poll');await tick();assert.equal(box.posts.length,1);
 // O horário seguinte é outro pedido.
 box.answers.push({created:true,state:st(6,{payday:payday({slot:'19',due:false})})});
 sync.apply(st(5,{payday:payday({slot:'19'})}),'expiry');await tick();assert.equal(box.posts.length,2);
 assert.ok(sync.ORIGINS.includes('payday'));
});

test('sem horário vencido, com Lembretes desligados ou com dados fora do contrato: nenhum pedido',async()=>{
 const box=harness(st(1));
 for(const [i,rei] of [{payday:payday({due:false})},{payday:null},{},{reminders:'off',payday:payday()},{payday:payday({slot:'10'})},{payday:payday({date:'30/12/2026'})},{payday:payday({due:'true'})}].entries())
  sync.apply(st(10+i,rei),'poll');
 await tick();assert.deepEqual(box.posts,[]);
});

test('created false com retry_at: nada de novo pedido no redesenho; no instante dado, relê o painel e tenta de novo',async()=>{
 const retry='2026-12-30T13:02:05-03:00';
 const box=harness(st(1),[{created:false,retry_at:retry,state:st(3,{payday:payday({due:false})})}]);
 sync.apply(st(2,{payday:payday()}),'poll');await tick();
 assert.equal(box.posts.length,1,'o estado da resposta não dispara outro pedido na hora');
 // Medido no relógio do servidor: retry_at menos o generated_at da resposta (st(3)), não menos o relógio do aparelho.
 const timer=box.timers.at(-1);assert.equal(timer.ms,Date.parse(retry)-Date.parse(at(3))+500,'tentativa marcada para retry_at');
 // No instante: a releitura diz que o horário ainda vale; o pedido sai uma vez só (apply e a conferência depois dele).
 box.answers.push({created:true,state:st(5,{payday:payday({due:false,message_id:7})})});box.reread=st(4,{payday:payday()});
 box.now=Date.parse(retry)+600;timer.fn();await tick();await tick();
 assert.deepEqual(box.refreshes,['expiry']);assert.equal(box.posts.length,2);assert.equal(box.state.rei.payday.message_id,7);
 // Releitura que diz que o horário não vale mais: nenhum pedido.
 const gone=harness(st(1),[{created:false,retry_at:retry,state:st(3,{payday:payday({due:false})})}]);
 sync.apply(st(2,{payday:payday()}),'poll');await tick();gone.reread=st(4,{payday:payday({due:false})});gone.timers.at(-1).fn();await tick();await tick();
 assert.equal(gone.posts.length,1);
});

test('falha de rede: nova tentativa em 30 s; ação ou envio do chat em andamento: espera 5 s sem pedir',async()=>{
 const box=harness(st(1),[Error('sem rede')]);
 sync.apply(st(2,{payday:payday()}),'poll');await tick();
 assert.equal(box.posts.length,1);assert.equal(box.timers.at(-1).ms,30000);
 box.answers.push({created:true,state:st(9,{payday:payday({due:false})})});box.timers.at(-1).fn();await tick();await tick();assert.equal(box.posts.length,2,'depois da releitura, tenta de novo');
 const busy=harness(st(1));busy.chatBusy=true;
 sync.apply(st(2,{payday:payday()}),'poll');await tick();
 assert.equal(busy.posts.length,0,'não interrompe o envio do chat');assert.equal(busy.timers.at(-1).ms,5000);
 busy.chatBusy=false;busy.answers.push({created:true,state:st(3,{payday:payday({due:false})})});busy.timers.at(-1).fn();await tick();assert.equal(busy.posts.length,1);
});

test('dois estados seguidos com o pedido em andamento: um pedido só',async()=>{
 let release;const box=harness(st(1));
 sync.configure({...{getState:()=>box.state,setState:n=>{box.state=n;},isBusy:()=>false,chatBusy:()=>false,visible:()=>true,update:()=>{},refresh:()=>Promise.resolve(),post:()=>{},badge:()=>{},openDay:()=>{},screens:()=>false,
  now:()=>NOW,setTimer:(fn,ms)=>{box.timers.push({fn,ms});return 1;},clearTimer:()=>{},requestKey:()=>'k'},
  postPayday:body=>{box.posts.push(body);return new Promise(resolve=>{release=resolve;});}});
 sync.apply(st(2,{payday:payday()}),'poll');sync.apply(st(3,{payday:payday({slot:'19'})}),'poll');
 assert.equal(box.posts.length,1);release({created:true});await tick();
});

test('chave do pagamento do dia (MetaPresentation.paydayKey) é a mesma regra do ReiSync',()=>{
 assert.equal(p.paydayKey({rei:{reminders:'all',payday:payday()}}),'2026-12-30:13');
 for(const rei of [{reminders:'off',payday:payday()},{payday:payday({due:false})},{payday:payday({slot:'12'})},{},null])assert.equal(p.paydayKey({rei}),null);
 assert.equal(p.paydayKey(null),null);
});

test('sem ReiSync (app.js): a atualização de 1 minuto e a volta à aba também conferem os pagamentos do dia',()=>{
 const app=fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8');
 assert.ok(app.includes("refresh('poll').then(openDay).then(paydayFallback)"),'intervalo e visibilitychange');
 assert.equal(app.match(/\.then\(paydayFallback\)/g).length,2);
 assert.ok(app.includes("api('/api/rei-payday',{request_key:crypto.randomUUID()})"));
 assert.ok(app.includes("syncApply(result.state,'payday')"));
});

test('revisão 3 (tempo-retry-relogio-adiantado): com o aparelho 1 h adiantado, a nova tentativa fica para o retry_at do servidor, sem laço',async()=>{
 const server=Date.parse('2026-12-30T13:00:05-03:00'),retry='2026-12-30T13:02:05-03:00';
 const made='2026-12-30T13:00:05.000000-03:00';
 const box=harness(st(1),[{created:false,retry_at:retry,state:{...st(3,{payday:payday({due:false})}),generated_at:made}}]);
 box.now=server+3600000;  // relógio do aparelho 1 h à frente do servidor
 sync.apply({...st(2,{payday:payday()}),generated_at:'2026-12-30T13:00:04.000000-03:00'},'poll');await tick();
 assert.equal(box.posts.length,1);
 assert.equal(box.timers.at(-1).ms,120500,'2 min do servidor, e não o piso de 1 s');
 // Sem generated_at na resposta, vale o relógio do servidor estimado pelo último estado aplicado.
 const bare=harness(st(1),[{created:false,retry_at:retry}]);
 bare.now=server+3600000;
 sync.apply({...st(2,{payday:payday()}),generated_at:made},'poll');await tick();
 assert.equal(bare.timers.at(-1).ms,120500);
 // Nunca abaixo de 5 s, mesmo com retry_at já vencido no servidor.
 const past=harness(st(1),[{created:false,retry_at:'2026-12-30T12:00:00-03:00',state:{...st(3,{payday:payday({due:false})}),generated_at:made}}]);
 sync.apply(st(2,{payday:payday()}),'poll');await tick();
 assert.equal(past.timers.at(-1).ms,5000);
});

test('revisão 3 (tempo-relogio-atrasado): com o aparelho 5 min atrasado, o horário das 13h é pedido às 13h do servidor',()=>{
 const server=Date.parse('2026-12-30T12:50:00-03:00');
 const before={...st(1),generated_at:'2026-12-30T12:49:00.000000-03:00'};
 const box=harness(before);
 box.now=server-5*60000;  // relógio do aparelho 5 min atrás do servidor
 sync.apply({...st(2,{next_expiry_at:'2026-12-30T13:00:00-03:00'}),generated_at:'2026-12-30T12:50:00.000000-03:00'},'poll');
 assert.equal(box.timers.at(-1).ms,10*60000+500,'10 min do servidor, e não 15 min');
 // Adiantado 1 h: o vencimento não vira o piso de 1 s.
 const ahead=harness(before);
 ahead.now=server+3600000;
 sync.apply({...st(2,{next_expiry_at:'2026-12-30T13:00:00-03:00'}),generated_at:'2026-12-30T12:50:00.000000-03:00'},'poll');
 assert.equal(ahead.timers.at(-1).ms,10*60000+500);
});
