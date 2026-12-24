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
test('lista da agenda mantem o trabalho ja pago; so o por hora oferece o turno, e so no dia',()=>{
 const hourlyPaid=(extra={})=>paidJob({id:'agenda-paga-hora',place:'Bar fictício',workplace_id:'bar-ficticio',...extra});
 let ui=screen(baseState([hourlyPaid(),{id:'feito',state:'worked',awaiting_shift:false,date:DAY,place:place.name,time_note:''},{id:'cancelado',state:'cancelled',awaiting_shift:false,date:DAY,place:place.name,time_note:''}]));
 ui.run('renderPlaces()');
 assert.equal(ui.elements.schedule.children.length,1);
 assert.deepEqual(ui.buttons('schedule').map(b=>b.textContent),['Iniciar turno']);
 assert.ok(ui.texts('schedule').some(t=>/Pago antes/.test(t)));
 ui.buttons('schedule')[0].listeners.click();
 assert.equal(ui.run('selectedAgendaId'),'agenda-paga-hora');
 assert.equal(ui.elements['shift-place'].value,'bar-ficticio');
 ui=screen(baseState([hourlyPaid({date:'2026-12-09'})]));
 ui.run('renderPlaces()');
 assert.equal(ui.elements.schedule.children.length,1);
 assert.deepEqual(ui.buttons('schedule').map(b=>b.textContent),[]);
 // Valor fixo pago antes (issue #45): sem turno, já resolvido.
 for(const date of [DAY,'2026-12-09']){
  ui=screen(baseState([paidJob({date})]));
  ui.run('renderPlaces()');
  assert.equal(ui.elements.schedule.children.length,1);
  assert.deepEqual(ui.buttons('schedule').map(b=>b.textContent),[]);
  assert.ok(ui.texts('schedule').includes('Recebido antes do trabalho'));
  assert.ok(ui.texts('schedule').some(t=>/Nada mais a registrar/.test(t)));
  assert.ok(!ui.texts('schedule').some(t=>/turno|chegada/i.test(t)),ui.texts('schedule').join(' | '));
 }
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

// Issue #45: turno de valor fixo não é cobrado por minuto; trabalho de valor fixo com lançamento ligado só aguarda o recebimento.
const liveShift=(extra={})=>({id:'turno',workplace_id:place.id,source:place.name,started_at:new Date(Date.now()-(65*60+3)*1000).toISOString(),rate_cents:0,fixed_cents:15000,commission_divisor:null,commission_cents:0,sales_cents:0,tickets:[],category:'freelance',...extra});
const liveTexts=shift=>{const ui=screen(baseState([],{active_shift:shift,monthly_gap_cents:100000}));ui.run('renderLiveShift()');return ui.texts('shift-content');};
const money=cents=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
test('turno ao vivo de valor fixo mostra o valor combinado, sem estimativa por minuto',()=>{
 let texts=liveTexts(liveShift());
 assert.ok(texts.includes('Valor combinado (fixo): '+money(15000)),texts.join(' | '));
 assert.ok(texts.includes('Valor fechado: o tempo fica registrado e não muda o valor · fora das metas até o fechamento.'));
 assert.ok(texts.includes('Tempo registrado'));
 assert.ok(texts.some(t=>/^1h 05m 0\ds$/.test(t)));
 assert.ok(texts.some(t=>/^Este turno equivale a 15,0% do que falta/.test(t)));
 assert.ok(!texts.some(t=>/por minuto|Horas:|comissão:/.test(t)),texts.join(' | '));
 // Com comissão cadastrada, a comissão entra na mesma linha, ainda sem valor por minuto.
 texts=liveTexts(liveShift({commission_divisor:10,commission_cents:2500}));
 assert.ok(texts.includes('Valor combinado (fixo): '+money(15000)+' + comissão: '+money(2500)+' = total: '+money(17500)),texts.join(' | '));
 assert.ok(!texts.some(t=>/por minuto|Horas:/.test(t)));
});
test('turno ao vivo por hora continua com a estimativa por minuto',()=>{
 let texts=liveTexts(liveShift({workplace_id:'bar-ficticio',source:'Bar fictício',rate_cents:3000,fixed_cents:0}));
 assert.ok(texts.includes('Horas: '+money(3250)+' + comissão: '+money(0)+' = total: '+money(3250)),texts.join(' | '));
 assert.ok(texts.includes('Estimativa atualizada por minuto · fora das metas até o fechamento.'));
 assert.ok(!texts.some(t=>/Valor combinado|Tempo registrado|Valor fechado/.test(t)));
 texts=liveTexts(liveShift({workplace_id:'bar-ficticio',source:'Bar fictício',rate_cents:3000,fixed_cents:0,category:'project'}));
 assert.ok(texts.includes('Projeto por hora: 1h05 × '+money(3000)+'/h = '+money(3250)),texts.join(' | '));
 assert.ok(texts.includes('Estimativa atualizada por minuto · fora das metas até o fechamento.'));
});

const BEFORE='2026-12-07',AFTER='2026-12-03';
const agendaJob=(kind,date)=>({id:kind,state:'confirmed',date,place:kind==='hourly'?'Bar fictício':place.name,workplace_id:kind==='hourly'?'bar-ficticio':place.id,time_note:'Horário a reconfirmar',status:'Confirmado por você',revision:1,
 ...(kind==='fixed-entry'||kind==='hourly'?{agreed_cents:20000,due_on:'2026-12-10',entry_id:'lanc-'+kind}:{})});
const agendaEntry=(kind,status='scheduled')=>({id:'lanc-'+kind,source:kind==='hourly'?'Bar fictício':place.name,label:'Trabalho agendado',amount_cents:20000,status,due_on:'2026-12-10',revision:1,created_at:'fixture',income_category:'freelance'});
const agendaState=(kind,date,extra={})=>baseState([agendaJob(kind,date)],{ledger:kind==='fixed'?[]:[agendaEntry(kind)],...extra});
const agendaButtons=(kind,date,extra)=>{const ui=screen(agendaState(kind,date,extra));const root=ui.run('scheduleControls(state.schedule[0])');const flat=n=>[n,...(n.children||[]).flatMap(flat)];return flat(root).filter(n=>n.tag==='button').map(n=>n.textContent);};
const waitingCards=(kind,date)=>{const ui=screen(agendaState(kind,date));ui.run('renderCentral()');return ui.texts('due-list');};
test('valor fixo com lancamento ligado aguarda o recebimento antes, no dia e depois do trabalho',()=>{
 const label='Aguardando recebimento · R$ 200,00 previsto para 10/12';
 for(const date of [BEFORE,DAY,AFTER]){
  const s=agendaState('fixed-entry',date);
  assert.equal(p.agendaAwaitsPayment(s.schedule[0],s.ledger,s.workplaces).id,'lanc-fixed-entry',date);
  assert.equal(p.scheduleStatus(s.schedule[0],s).label,label,date);
  assert.equal(p.agendaNeedsAction(s.schedule[0],s.ledger,s.workplaces),false,date);
  assert.equal(p.agendaShiftLabel(s.schedule[0],s),null,date);
  assert.ok(!waitingCards('fixed-entry',date).some(t=>/Como foi o turno|horário a reconfirmar/.test(t)),date);
 }
 assert.deepEqual(agendaButtons('fixed-entry',BEFORE),['Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('fixed-entry',DAY),['Confirmar horário','Editar','Não trabalhei']);
 assert.deepEqual(agendaButtons('fixed-entry',AFTER),['Confirmar horário','Editar','Não trabalhei']);
 // Turno aberto neste cliente (pelo botão geral): o turno é o destino do trabalho, então "Não trabalhei" sai até o encerramento.
 assert.deepEqual(agendaButtons('fixed-entry',DAY,{active_shift:liveShift()}),['Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('fixed-entry',DAY,{active_shift:liveShift({workplace_id:'bar-ficticio'})}),['Confirmar horário','Editar','Não trabalhei']);
 // Na lista da agenda (do dia em diante), o status é o do recebimento esperado e não há botão de turno.
 const ui=screen(agendaState('fixed-entry',DAY));ui.run('renderPlaces()');
 assert.ok(ui.texts('schedule').includes(label));
 assert.ok(!ui.buttons('schedule').some(b=>/turno|chegada/i.test(b.textContent)));
 // Lançamento já a receber: a agenda não edita mais (o servidor recusa), mas "Não trabalhei" fica a partir do dia.
 const pending=baseState([agendaJob('fixed-entry',DAY)],{ledger:[agendaEntry('fixed-entry','pending')]});
 assert.equal(p.scheduleStatus(pending.schedule[0],pending).label,label);
 const pendingUi=screen(pending);const root=pendingUi.run('scheduleControls(state.schedule[0])');
 assert.deepEqual(root.children.filter(n=>n.tag==='button').map(n=>n.textContent),['Não trabalhei']);
 assert.ok(root.children.some(n=>n.textContent==='Ganhos já registrados: ajustes ficam nos registros.'));
 // Recebido ou cancelado: a regra não vale mais.
 for(const status of ['received','cancelled']){const s=baseState([agendaJob('fixed-entry',DAY)],{ledger:[agendaEntry('fixed-entry',status)]});assert.equal(p.agendaAwaitsPayment(s.schedule[0],s.ledger,s.workplaces),null,status);}
});
test('valor fixo sem lancamento nunca mostra turno e pede o valor depois do dia',()=>{
 for(const date of [BEFORE,DAY,AFTER]){const s=agendaState('fixed',date);assert.equal(p.agendaAwaitsPayment(s.schedule[0],s.ledger,s.workplaces),null);assert.equal(p.agendaShiftLabel(s.schedule[0],s),null);assert.equal(p.scheduleStatus(s.schedule[0],s).label,'Trabalho confirmado');}
 assert.deepEqual(agendaButtons('fixed',BEFORE),['Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('fixed',DAY),['Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('fixed',DAY,{active_shift:liveShift()}),['Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('fixed',AFTER),['Registrar ganhos','Não trabalhei']);
 assert.ok(waitingCards('fixed',AFTER).includes('Como foi o turno?'));
});
test('cliente por hora com lancamento ligado nao muda: turno no dia e ganhos depois',()=>{
 for(const date of [BEFORE,DAY,AFTER]){const s=agendaState('hourly',date);assert.equal(p.agendaAwaitsPayment(s.schedule[0],s.ledger,s.workplaces),null);assert.equal(p.agendaNeedsAction(s.schedule[0],s.ledger,s.workplaces),true);assert.equal(p.scheduleStatus(s.schedule[0],s).label,'Trabalho confirmado');}
 assert.deepEqual(agendaButtons('hourly',BEFORE),['Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('hourly',DAY),['Iniciar turno','Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('hourly',DAY,{active_shift:liveShift()}),['Ver turno','Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('hourly',AFTER),['Registrar ganhos','Não trabalhei']);
 assert.ok(waitingCards('hourly',AFTER).includes('Como foi o turno?'));
 // O botão escolhe o trabalho e abre o diálogo do turno com o local dele.
 const ui=screen(agendaState('hourly',DAY));const root=ui.run('scheduleControls(state.schedule[0])');
 root.children[0].listeners.click();
 assert.equal(ui.run('selectedAgendaId'),'hourly');assert.equal(ui.elements['shift-place'].value,'bar-ficticio');assert.equal(ui.elements['shift-dialog'].open,true);
});
