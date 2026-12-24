const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const p=require('../static/presentation.js');
const DAY='2026-12-05';
const place={id:'local-ficticio',name:'Buffet fictício',mode:'fixed',amount_cents:15000,commission_divisor:null};
const paidJob=(extra={})=>({id:'agenda-paga',state:'worked',awaiting_shift:true,date:DAY,place:place.name,workplace_id:place.id,agreed_cents:20000,due_on:'2026-12-10',entry_id:'recebido',status:'Confirmado por você',time_note:'Horário a reconfirmar',revision:1,...extra});
const paidEntry={id:'recebido',source:place.name,label:'Trabalho agendado de '+DAY,amount_cents:20000,status:'received',received_on:'2026-12-04',due_on:'2026-12-10',work_on:DAY,revision:1,created_at:'fixture'};
const baseState=(schedule,extra={})=>({date:DAY,month:'2026-12',month_end:'2026-12-31',goal_start:'2026-10-08',deadline:'2026-12-31',goal_cents:3000000,owner:'Pessoa fictícia',workplaces:[place,{id:'bar-ficticio',name:'Bar fictício',mode:'hourly',amount_cents:3000,commission_divisor:null}],schedule,ledger:[paidEntry],due:[],pending_proposals:[],messages:[],active_shift:null,...extra});

test('trabalho pago antes continua esperando o turno; concluido de verdade nao',()=>{
 assert.equal(p.agendaAwaitsShift({state:'confirmed'}),true);
 assert.equal(p.agendaAwaitsShift(paidJob()),true);
 assert.equal(p.agendaAwaitsShift({state:'worked',awaiting_shift:false}),false);
 assert.equal(p.agendaAwaitsShift({state:'worked'}),false);
 assert.equal(p.agendaAwaitsShift({state:'cancelled',awaiting_shift:false}),false);
 assert.equal(p.agendaAwaitsShift({state:'possible'}),false);
 assert.equal(p.agendaListed(paidJob(),DAY),true);
 assert.equal(p.agendaListed(paidJob({date:'2026-12-09'}),DAY),true);
 assert.equal(p.agendaListed(paidJob({date:'2026-12-04'}),DAY),false);
 assert.equal(p.agendaListed({state:'worked',date:DAY},DAY),false);
 assert.equal(p.agendaListed({state:'cancelled',date:DAY},DAY),false);
 assert.equal(p.agendaListed({state:'possible',date:DAY},DAY),true);
 assert.equal(p.scheduleStatus(paidJob()).key,'received');
 assert.equal(p.scheduleStatus({state:'confirmed',status:'Confirmado por você'}).label,'Trabalho confirmado');
});
test('sugestao ao iniciar o turno: escolhido, depois confirmado do dia, depois o ja pago',()=>{
 const confirmed={id:'agenda-confirmada',state:'confirmed',date:DAY,workplace_id:'bar-ficticio',agreed_cents:9000};
 const s=baseState([paidJob(),confirmed,{id:'outro-dia',state:'confirmed',date:'2026-12-06',workplace_id:place.id}]);
 assert.equal(p.shiftJob(s,null).id,'agenda-confirmada');
 assert.equal(p.shiftJob(s,'agenda-paga').id,'agenda-paga');
 assert.equal(p.shiftJob(s,'outro-dia').id,'outro-dia');
 assert.equal(p.shiftJob(baseState([paidJob()]),null).id,'agenda-paga');
 assert.equal(p.shiftJob(baseState([paidJob({awaiting_shift:false})]),null),null);
 assert.equal(p.shiftJob(baseState([paidJob({awaiting_shift:false})]),'agenda-paga'),null);
 assert.equal(p.shiftJob(baseState([paidJob({date:'2026-12-06'})]),null),null);
 assert.equal(p.shiftJobCents(paidJob(),[{...paidEntry,amount_cents:18000}]),18000);
 assert.equal(p.shiftJobCents(paidJob(),[]),20000);
 assert.equal(p.shiftJobCents(confirmed,[paidEntry]),9000);
 assert.equal(p.shiftJobCents({state:'confirmed'},[]),null);
});

function fakeElement(tag='div'){
 const n={tag,className:'',textContent:'',value:'',hidden:false,required:false,disabled:false,children:[],dataset:{},style:{},listeners:{},open:false,
  append(...items){n.children.push(...items);},replaceChildren(...items){n.children=items;},addEventListener(type,fn){n.listeners[type]=fn;},setAttribute(){},removeAttribute(){},
  closest(){return n.wrapper||(n.wrapper=fakeElement('label'));},showModal(){n.open=true;},close(){n.open=false;},focus(){},select(){},remove(){},after(){},
  classList:{add(){},remove(){},contains(){return false;}},querySelector(){return null;},querySelectorAll(){return [];}};
 return n;
}
// Carrega os arquivos reais da tela sobre um documento falso: o que é testado é o código servido ao navegador.
function screen(state){
 const elements={};
 const document={getElementById:id=>elements[id]||(elements[id]=fakeElement()),createElement:tag=>fakeElement(tag),addEventListener(){},querySelectorAll:()=>[],querySelector:()=>null,body:fakeElement('body')};
 const context=vm.createContext({document,initialState:state,console,setInterval(){},setTimeout(){},clearTimeout(){},fetch:()=>new Promise(()=>{}),structuredClone,
  prefersReducedMotion:()=>true,presentToast(){},renderExperience(){},showView(){},showSyncError(){},toggleAssistant(){},addEventListener(){}});
 context.window=context;  // como no navegador, a janela é o próprio escopo global (app.js escuta pageshow nela)
 for(const file of ['presentation.js','central.js','work.js','app.js'])vm.runInContext(fs.readFileSync(path.join(__dirname,'..','static',file),'utf8'),context,{filename:file});
 vm.runInContext('state=initialState',context);
 const flat=n=>[n,...(n.children||[]).filter(c=>c&&typeof c==='object').flatMap(flat)];
 return {elements,run:code=>vm.runInContext(code,context),buttons:id=>flat(elements[id]).filter(n=>n.tag==='button'),texts:id=>flat(elements[id]).map(n=>n.textContent).filter(Boolean)};
}

test('no dia, a tela sugere o trabalho ja pago com o valor recebido e envia o vinculo',()=>{
 const ui=screen(baseState([paidJob()]));
 ui.run('openProductShift()');
 assert.equal(ui.elements['shift-place'].value,place.id);
 assert.equal(ui.elements['shift-fixed'].value,'200,00');
 assert.equal(ui.elements['shift-dialog'].open,true);
 assert.match(ui.elements['shift-rule'].textContent,/já foi pago/);
 const payload=ui.run('shiftPayload()');
 assert.equal(payload.kind,'start');assert.equal(payload.agenda_id,'agenda-paga');assert.equal(payload.fixed_amount,'200,00');assert.equal(payload.workplace_id,place.id);
 assert.equal('agreed_amount' in payload,false);
});
test('trabalho concluido sem pagamento antecipado nao e sugerido nem vinculado',()=>{
 const ui=screen(baseState([paidJob({awaiting_shift:false})]));
 ui.run('openProductShift()');
 assert.equal(ui.run("$('shift-fixed').value"),'');
 assert.equal('agenda_id' in ui.run('shiftPayload()'),false);
});
test('escolha antiga que deixou de esperar o turno nao e enviada como vinculo',()=>{
 const ui=screen(baseState([paidJob({awaiting_shift:false})]));
 ui.run("selectedAgendaId='agenda-paga';openProductShift()");
 assert.equal(ui.run('selectedAgendaId'),null);
 assert.equal('agenda_id' in ui.run('shiftPayload()'),false);
});
test('lista da agenda mantem o trabalho ja pago e oferece o turno so no dia',()=>{
 let ui=screen(baseState([paidJob(),{id:'feito',state:'worked',awaiting_shift:false,date:DAY,place:place.name,time_note:''},{id:'cancelado',state:'cancelled',awaiting_shift:false,date:DAY,place:place.name,time_note:''}]));
 ui.run('renderPlaces()');
 assert.equal(ui.elements.schedule.children.length,1);
 assert.deepEqual(ui.buttons('schedule').map(b=>b.textContent),['Iniciar turno']);
 assert.ok(ui.texts('schedule').some(t=>/Pago antes/.test(t)));
 ui.buttons('schedule')[0].listeners.click();
 assert.equal(ui.run('selectedAgendaId'),'agenda-paga');
 assert.equal(ui.elements['shift-fixed'].value,'200,00');
 ui=screen(baseState([paidJob({date:'2026-12-09'})]));
 ui.run('renderPlaces()');
 assert.equal(ui.elements.schedule.children.length,1);
 assert.deepEqual(ui.buttons('schedule').map(b=>b.textContent),[]);
});
test('ao encerrar turno de valor combinado, o valor pode ser corrigido e so entao e enviado',()=>{
 const active={id:'turno',workplace_id:place.id,source:place.name,started_at:DAY+'T10:00:00-03:00',rate_cents:0,fixed_cents:15000,commission_divisor:null,commission_cents:0,sales_cents:0,tickets:[]};
 const ui=screen(baseState([paidJob()],{active_shift:active}));
 ui.run('openProductShift()');
 const agreed=ui.elements['shift-agreed'];
 assert.equal(agreed.closest('label').hidden,false);
 assert.equal(agreed.value,'150,00');
 let payload=ui.run('shiftPayload()');
 assert.equal(payload.kind,'close');assert.equal('agreed_amount' in payload,false);assert.equal('agenda_id' in payload,false);
 agreed.value='200,00';
 payload=ui.run('shiftPayload()');
 assert.equal(payload.agreed_amount,'200,00');
 const hourly=screen(baseState([],{active_shift:{...active,workplace_id:'bar-ficticio',rate_cents:3000,fixed_cents:0}}));
 hourly.run('openProductShift()');
 assert.equal(hourly.elements['shift-agreed'].closest('label').hidden,true);
 hourly.elements['shift-agreed'].value='200,00';
 assert.equal('agreed_amount' in hourly.run('shiftPayload()'),false);
});
