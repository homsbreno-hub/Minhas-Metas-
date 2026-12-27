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
const hourlyPaidJob=(extra={})=>paidJob({id:'agenda-paga-hora',place:'Bar fictício',workplace_id:'bar-ficticio',...extra});
test('sugestao ao iniciar o turno: so trabalho por hora; escolhido, depois confirmado do dia, depois o ja pago',()=>{
 const confirmed={id:'agenda-confirmada',state:'confirmed',date:DAY,workplace_id:'bar-ficticio',agreed_cents:9000};
 const s=baseState([hourlyPaidJob(),confirmed,{id:'outro-dia',state:'confirmed',date:'2026-12-06',workplace_id:'bar-ficticio'}]);
 assert.equal(p.shiftJob(s,null).id,'agenda-confirmada');
 assert.equal(p.shiftJob(s,'agenda-paga-hora').id,'agenda-paga-hora');
 assert.equal(p.shiftJob(s,'outro-dia').id,'outro-dia');
 assert.equal(p.shiftJob(baseState([hourlyPaidJob()]),null).id,'agenda-paga-hora');
 assert.equal(p.shiftJob(baseState([hourlyPaidJob({awaiting_shift:false})]),null),null);
 assert.equal(p.shiftJob(baseState([hourlyPaidJob({awaiting_shift:false})]),'agenda-paga-hora'),null);
 assert.equal(p.shiftJob(baseState([hourlyPaidJob({date:'2026-12-06'})]),null),null);
 // Revisão da issue #45: trabalho de valor fixo nunca é sugerido nem ligado ao turno, nem escolhido antes.
 assert.equal(p.shiftJob(baseState([paidJob()]),null),null);
 assert.equal(p.shiftJob(baseState([paidJob()]),'agenda-paga'),null);
 assert.equal(p.shiftJob(baseState([{id:'fixo',state:'confirmed',date:DAY,workplace_id:place.id}]),null),null);
 // A forma é a do trabalho lançado (pay_mode), não a do cadastro atual: lançado como fixo, continua fora do turno.
 assert.equal(p.shiftJob(baseState([{...confirmed,pay_mode:'fixed',entry_id:'e'}]),null),null);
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

test('pela agenda, o turno do trabalho por hora ja pago vem com ele e envia o vinculo',()=>{
 const ui=screen(baseState([hourlyPaidJob()]));
 ui.run("selectedAgendaId='agenda-paga-hora';openProductShift(true)");
 assert.equal(ui.elements['shift-place'].value,'bar-ficticio');
 assert.equal(ui.elements['shift-dialog'].open,true);
 assert.match(ui.elements['shift-rule'].textContent,/Já recebido .* O encerramento lança só o que faltar para o valor das horas/);  // bateria 5: o texto da agenda
 const payload=ui.run('shiftPayload()');
 assert.equal(payload.kind,'start');assert.equal(payload.agenda_id,'agenda-paga-hora');assert.equal(payload.workplace_id,'bar-ficticio');
 assert.equal('agreed_amount' in payload,false);
});
test('revisao #45: o botao geral nunca escolhe nem liga trabalho de valor fixo',()=>{
 for(const job of [paidJob(),{id:'fixo',state:'confirmed',date:DAY,place:place.name,workplace_id:place.id,agreed_cents:20000,due_on:'2026-12-10',entry_id:'recebido'}]){
  const ui=screen(baseState([job]));
  ui.run("selectedAgendaId='"+job.id+"';openProductShift()");
  assert.equal(ui.run('selectedAgendaId'),null);
  assert.equal(ui.elements['shift-place'].value,'',job.id);
  assert.equal('agenda_id' in ui.run('shiftPayload()'),false,job.id);
 }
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
test('bateria 2 do PR #47 (decisao 6): turno da RT166 ja recebido mostra "Comandas" para incluir a comanda esquecida',()=>{
 const ui=screen(baseState([]));
 const row={id:'t1',source:'RT166',label:'Turno de 10/12 — 5h00',amount_cents:12000,status:'received',received_on:'2026-12-11',received_date_exact:true,revision:1,shift_id:'s1',
  income_category:'freelance',shift_detail:{workplace_id:'rt166',started_at:'2026-12-10T10:00:00-03:00',ended_at:'2026-12-10T15:00:00-03:00',tickets:[]}};
 const flat=n=>[n,...(n.children||[]).flatMap(flat)];
 const buttons=r=>flat(ui.run('recordRow('+JSON.stringify(r)+')')).filter(n=>n.tag==='button').map(n=>n.textContent);
 assert.ok(buttons(row).includes('Comandas'));
 assert.ok(!buttons({...row,status:'cancelled'}).includes('Comandas'));
 // Limpeza da #16: a regra segue o cliente do turno (rt166), não o nome gravado na origem do lançamento.
 assert.ok(buttons({...row,source:'RT 166 Centro'}).includes('Comandas'),'origem com outro nome, mesmo cliente');
 assert.ok(!buttons({...row,shift_detail:{...row.shift_detail,workplace_id:'bar-exemplo'}}).includes('Comandas'),'outro cliente com a origem RT166');
});
test('bateria 2 do PR #47: agenda de valor fixo paga em parte mostra o que ainda falta, nao "Recebido antes do trabalho"',()=>{
 const job={...agendaJob('fixed-entry',DAY),state:'worked',awaiting_shift:true,rest_cents:5000,rest_due_on:'2026-12-20'};
 const s=baseState([job],{ledger:[{...agendaEntry('fixed-entry','received'),amount_cents:15000,received_on:'2026-12-04'}]});
 assert.deepEqual(p.scheduleStatus(job,s),{key:'confirmed',label:'Recebido em parte · R$ 50,00 a receber previsto para 20/12',icon:'◷'});
 const paid={...job,rest_cents:undefined};
 assert.equal(p.scheduleStatus(paid,s).label,'Recebido antes do trabalho');
});
test('code-review da bateria 2: agenda por hora paga em parte mostra que falta o turno e o restante, e a central nao diz que nada entra a receber',()=>{
 // Por hora, R$ 150,00 recebidos de R$ 200,00 antes do trabalho: R$ 50,00 continuam a receber e o turno ainda falta.
 const job={...agendaJob('hourly',DAY),entry_id:'lanc-hourly',state:'worked',awaiting_shift:true,rest_cents:5000,rest_due_on:'2026-12-20'};
 const s=baseState([job],{ledger:[{...agendaEntry('hourly','received'),amount_cents:15000}]});
 assert.equal(p.scheduleStatus(job,s).label,'Recebido em parte · falta o turno · R$ 50,00 a receber previsto para 20/12');
 const ui=screen(s);const flat=n=>[n,...(n.children||[]).flatMap(flat)];
 const notes=flat(ui.run('scheduleControls(state.schedule[0])')).filter(n=>n.tag==='small').map(n=>n.textContent).join(' ').replace(/\s/g,' ');
 assert.ok(notes.includes('Recebido em parte: R$ 50,00 continuam a receber.'),notes);
 assert.ok(!notes.includes('nenhum valor novo entra a receber'),notes);
});
test('valor fixo sem lancamento nunca mostra turno e pede o valor depois do dia',()=>{
 for(const date of [BEFORE,DAY,AFTER]){const s=agendaState('fixed',date);assert.equal(p.agendaAwaitsPayment(s.schedule[0],s.ledger,s.workplaces),null);assert.equal(p.agendaShiftLabel(s.schedule[0],s),null);assert.equal(p.scheduleStatus(s.schedule[0],s).label,'Trabalho confirmado');}
 assert.deepEqual(agendaButtons('fixed',BEFORE),['Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('fixed',DAY),['Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('fixed',DAY,{active_shift:liveShift()}),['Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('fixed',AFTER),['Registrar ganhos','Não trabalhei']);
 // Sem turno, depois do dia o cartão pede o valor, não "Como foi o turno?" (revisão #45).
 assert.ok(waitingCards('fixed',AFTER).includes('Registre o valor do trabalho'));
 assert.ok(!waitingCards('fixed',AFTER).includes('Como foi o turno?'));
});
test('cliente por hora com lancamento ligado nao muda: turno no dia e ganhos depois',()=>{
 for(const date of [BEFORE,DAY,AFTER]){const s=agendaState('hourly',date);assert.equal(p.agendaAwaitsPayment(s.schedule[0],s.ledger,s.workplaces),null);assert.equal(p.agendaNeedsAction(s.schedule[0],s.ledger,s.workplaces),true);assert.equal(p.scheduleStatus(s.schedule[0],s).label,'Trabalho confirmado');}
 assert.deepEqual(agendaButtons('hourly',BEFORE),['Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('hourly',DAY),['Iniciar turno','Confirmar horário','Editar']);
 // "Ver turno" só para o trabalho do cliente do turno aberto; com turno de outro cliente, nenhum botão de turno.
 assert.deepEqual(agendaButtons('hourly',DAY,{active_shift:liveShift({workplace_id:'bar-ficticio',rate_cents:3000,fixed_cents:0})}),['Ver turno','Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('hourly',DAY,{active_shift:liveShift()}),['Confirmar horário','Editar']);
 assert.deepEqual(agendaButtons('hourly',AFTER),['Registrar ganhos','Não trabalhei']);
 assert.ok(waitingCards('hourly',AFTER).includes('Como foi o turno?'));
 // Turno deste trabalho aberto (pela agenda, ainda aberto no dia seguinte): "Não trabalhei" sai; o servidor também recusa.
 assert.deepEqual(agendaButtons('hourly',AFTER,{active_shift:liveShift({workplace_id:'bar-ficticio',rate_cents:3000,fixed_cents:0,agenda_id:'hourly'})}),['Registrar ganhos']);
 // O botão escolhe o trabalho e abre o diálogo do turno com o local dele.
 const ui=screen(agendaState('hourly',DAY));const root=ui.run('scheduleControls(state.schedule[0])');
 root.children[0].listeners.click();
 assert.equal(ui.run('selectedAgendaId'),'hourly');assert.equal(ui.elements['shift-place'].value,'bar-ficticio');assert.equal(ui.elements['shift-dialog'].open,true);
});

test('revisao #45: o trabalho ja lancado segue a forma com que foi lancado, nao o cadastro atual',()=>{
 // Lançado como valor fixo; depois o cliente passou a cobrar por hora: continua aguardando o recebimento, sem turno.
 const nowHourly=baseState([{...agendaJob('fixed-entry',DAY),pay_mode:'fixed'}],{ledger:[agendaEntry('fixed-entry')],workplaces:[{...place,mode:'hourly',amount_cents:2000},{id:'bar-ficticio',name:'Bar fictício',mode:'hourly',amount_cents:3000}]});
 assert.equal(p.scheduleStatus(nowHourly.schedule[0],nowHourly).label,'Aguardando recebimento · R$ 200,00 previsto para 10/12');
 assert.equal(p.agendaShiftLabel(nowHourly.schedule[0],nowHourly),null);
 assert.equal(p.shiftJob(nowHourly,null),null);
 const ui=screen(nowHourly);const root=ui.run('scheduleControls(state.schedule[0])');
 assert.deepEqual(root.children.filter(n=>n.tag==='button').map(n=>n.textContent),['Confirmar horário','Editar','Não trabalhei']);
 // O contrário: lançado por hora e o cliente virou valor fixo. Não vira "Aguardando recebimento" (foi lançado por hora), mas também
 // não oferece turno pela agenda: o servidor recusa o vínculo com cliente de valor fixo. Depois do dia, "Registrar ganhos".
 const nowFixed=baseState([{...agendaJob('hourly',DAY),pay_mode:'hourly'}],{ledger:[agendaEntry('hourly')],workplaces:[place,{id:'bar-ficticio',name:'Bar fictício',mode:'fixed',amount_cents:3000}]});
 assert.equal(p.agendaAwaitsPayment(nowFixed.schedule[0],nowFixed.ledger,nowFixed.workplaces),null);
 assert.equal(p.agendaShiftLabel(nowFixed.schedule[0],nowFixed),null);
 assert.equal(p.shiftJob(nowFixed,null),null);
});
test('revisao #45: Editar da agenda mostra como o cliente paga; por hora nao pede valor combinado',()=>{
 const field=(ui,id)=>ui.elements['central-fields'].children.map(w=>w.children[0]).find(i=>i.id===id);
 let ui=screen(agendaState('hourly',BEFORE,{schedule:[{...agendaJob('hourly',BEFORE),agreed_cents:undefined,entry_id:undefined,due_on:undefined}],ledger:[]}));
 ui.run('openAgendaEditor(state.schedule[0])');
 assert.deepEqual([field(ui,'central-amount').closest('label').hidden,field(ui,'central-payment').closest('label').hidden],[true,true]);
 assert.equal(ui.elements['central-preview'].textContent,'Por hora: R$ 30,00/h. No dia, o turno soma as horas trabalhadas.');
 ui=screen(agendaState('fixed',BEFORE));ui.run('openAgendaEditor(state.schedule[0])');
 assert.deepEqual([field(ui,'central-amount').closest('label').hidden,field(ui,'central-payment').closest('label').hidden],[false,false]);
 assert.match(ui.elements['central-preview'].textContent,/^Valor fixo por trabalho: R\$ 150,00\. Com o valor e a previsão de recebimento, o trabalho fica aguardando o recebimento, sem turno\./);
 // Trabalho por hora que já tem valor combinado continua podendo editá-lo.
 ui=screen(agendaState('hourly',BEFORE));ui.run('openAgendaEditor(state.schedule[0])');
 assert.equal(field(ui,'central-amount').closest('label').hidden,false);
 // Depois do dia, o valor fixo sem turno pede "Valor do trabalho", não "Como foi o turno?".
 ui=screen(agendaState('fixed',AFTER));ui.run('openAgendaEditor(state.schedule[0],true)');
 assert.equal(ui.elements['central-dialog-title'].textContent,'Valor do trabalho');
 ui=screen(agendaState('hourly',AFTER));ui.run('openAgendaEditor(state.schedule[0],true)');
 assert.equal(ui.elements['central-dialog-title'].textContent,'Como foi o turno?');
});
test('revisao #45: o editor da agenda segue a forma com que o trabalho foi lancado',()=>{
 const field=(ui,id)=>ui.elements['central-fields'].children.map(w=>w.children[0]).find(i=>i.id===id);
 const s=baseState([{...agendaJob('fixed-entry',BEFORE),pay_mode:'fixed'}],{ledger:[agendaEntry('fixed-entry')],workplaces:[{...place,mode:'hourly',amount_cents:2000}]});
 const ui=screen(s);ui.run('openAgendaEditor(state.schedule[0])');
 assert.equal(field(ui,'central-amount').closest('label').hidden,false);
 assert.match(ui.elements['central-preview'].textContent,/^Lançado com valor fixo, antes da troca da forma do cliente\. Este trabalho já tem lançamento e mantém a forma com que foi lançado\. Para mudar, descarte o trabalho \(ou marque “Não trabalhei”\) e agende de novo\.$/);
});
test('revisao #45: turno aberto em outra forma no dia do trabalho lancado deixa "Nao trabalhei" a mao',()=>{
 // Trabalho lançado com valor fixo; o cliente virou por hora e o turno por hora está aberto: o servidor recusa encerrar até o trabalho
 // ser cancelado, então "Não trabalhei" aparece.
 const fixedJob={...agendaJob('fixed-entry',DAY),pay_mode:'fixed'},hourlyShift=liveShift({rate_cents:2000,fixed_cents:0});
 const s=baseState([fixedJob],{ledger:[agendaEntry('fixed-entry')],workplaces:[{...place,mode:'hourly',amount_cents:2000}],active_shift:hourlyShift});
 assert.equal(p.shiftConflict(fixedJob,s),true);
 let ui=screen(s);let root=ui.run('scheduleControls(state.schedule[0])');
 assert.deepEqual(root.children.filter(n=>n.tag==='button').map(n=>n.textContent),['Confirmar horário','Editar','Não trabalhei']);
 // O contrário: lançado por hora, cliente virou fixo, turno fixo aberto.
 const hourlyJob={...agendaJob('hourly',DAY),pay_mode:'hourly'};
 const r=baseState([hourlyJob],{ledger:[agendaEntry('hourly')],workplaces:[place,{id:'bar-ficticio',name:'Bar fictício',mode:'fixed',amount_cents:3000}],active_shift:liveShift({workplace_id:'bar-ficticio'})});
 assert.equal(p.shiftConflict(hourlyJob,r),true);
 ui=screen(r);root=ui.run('scheduleControls(state.schedule[0])');
 assert.deepEqual(root.children.filter(n=>n.tag==='button').map(n=>n.textContent),['Confirmar horário','Editar','Não trabalhei']);
 // Mesma forma: o turno é o destino do trabalho e "Não trabalhei" continua escondido.
 assert.equal(p.shiftConflict({...fixedJob},baseState([fixedJob],{ledger:[agendaEntry('fixed-entry')],active_shift:liveShift()})),false);
});
test('revisao #45: Editar da agenda pergunta Por hora / Valor fixo e a troca vai na propria edicao',()=>{
 const fields=ui=>ui.elements['central-fields'].children;
 const radios=ui=>{const set=fields(ui).find(n=>n.tag==='fieldset');return Object.fromEntries(set.children[1].children.map(w=>[w.children[0].value,w.children[0]]));};
 const field=(ui,id)=>fields(ui).map(w=>w.children[0]).find(i=>i.id===id);
 // Trabalho sem lançamento de cliente de valor fixo: marcado "Valor fixo"; trocar para por hora pede o valor da hora e avisa.
 let ui=screen(agendaState('fixed',BEFORE));ui.run("var sent=[];centralCommand=async a=>{sent.push(JSON.parse(JSON.stringify(a)));}");
 ui.run('openAgendaEditor(state.schedule[0])');
 let r=radios(ui);assert.deepEqual([r.hourly.checked,r.fixed.checked,r.hourly.disabled],[false,true,false]);
 assert.equal(field(ui,'central-rate').closest('label').hidden,true);
 r.hourly.listeners.change();
 assert.deepEqual([field(ui,'central-rate').closest('label').hidden,field(ui,'central-rate').required,field(ui,'central-amount').closest('label').hidden],[false,true,true]);
 field(ui,'central-rate').value='35,00';field(ui,'central-rate').listeners.input();
 assert.equal(ui.elements['central-preview'].textContent,'Por hora. Isso muda a forma de pagamento de Buffet fictício daqui em diante: este e os próximos trabalhos seguem a nova forma. O que já foi lançado não muda.');
 ui.run('centralDialogAction()');
 assert.deepEqual(JSON.parse(JSON.stringify(ui.run('sent')[0].workplace_change)),{id:place.id,mode:'hourly',amount:'35,00',expected:{mode:'fixed',amount_cents:15000}});
 assert.equal(ui.run('sent')[0].action,'edit');
 // Sem troca, nada de workplace_change.
 ui=screen(agendaState('fixed',BEFORE));ui.run("var sent=[];centralCommand=async a=>{sent.push(JSON.parse(JSON.stringify(a)));}");
 ui.run('openAgendaEditor(state.schedule[0]);centralDialogAction()');
 assert.equal('workplace_change' in ui.run('sent')[0],false);
 // Trabalho com lançamento: a forma fica travada e nada de troca é enviado.
 ui=screen(agendaState('fixed-entry',BEFORE));ui.run("var sent=[];centralCommand=async a=>{sent.push(JSON.parse(JSON.stringify(a)));}");
 ui.run('openAgendaEditor(state.schedule[0])');
 r=radios(ui);assert.deepEqual([r.fixed.checked,r.hourly.disabled,r.fixed.disabled],[true,true,true]);
 assert.match(ui.elements['central-preview'].textContent,/Este trabalho já tem lançamento e mantém a forma com que foi lançado\./);
 ui.run('centralDialogAction()');assert.equal('workplace_change' in ui.run('sent')[0],false);
});
test('issue #58: o botao geral do turno nao escolhe trabalho sozinho; o vinculo so vale no local e na data do trabalho',()=>{
 // Botão geral: nada vem escolhido, qualquer cliente e data; o encerramento pergunta se é o mesmo trabalho.
 let ui=screen(baseState([hourlyPaidJob()]));
 ui.run("selectedAgendaId='agenda-paga-hora';openProductShift()");
 assert.equal(ui.run('selectedAgendaId'),null);
 assert.equal('agenda_id' in ui.run('shiftPayload()'),false);
 // Pela agenda, trocar o cliente ou a data faz um turno avulso, sem o vínculo.
 ui=screen(baseState([hourlyPaidJob()]));
 ui.run("selectedAgendaId='agenda-paga-hora';openProductShift(true)");
 assert.equal(ui.run('shiftPayload()').agenda_id,'agenda-paga-hora');
 ui.elements['shift-place'].value=place.id;
 assert.equal('agenda_id' in ui.run('shiftPayload()'),false);
 ui.elements['shift-place'].value='bar-ficticio';ui.elements['shift-date'].value='2026-12-06';
 assert.equal('agenda_id' in ui.run('shiftPayload()'),false);
});
test('issue #58: encerrar o turno vem com o valor do turno e hoje; o valor combinado so vai quando a pessoa o muda',()=>{
 // Com lançamento do mesmo cliente e dia, quem decide é a resposta "É o mesmo trabalho?" no servidor ("Sim" mantém valor e previsão
 // do lançamento existente; "Não" usa o que está no diálogo). A tela não adivinha qual lançamento será usado.
 const job=agendaJob('fixed-entry',DAY),entry=agendaEntry('fixed-entry');
 const ui=screen(baseState([job],{ledger:[entry],active_shift:liveShift({started_at:DAY+'T10:00:00-03:00',fixed_cents:30000})}));
 ui.run('openProductShift()');
 assert.deepEqual([ui.elements['shift-agreed'].value,ui.elements['shift-payment-date'].value],['300,00',DAY]);
 let payload=ui.run('shiftPayload()');
 assert.deepEqual([payload.kind,'agreed_amount' in payload,payload.payment_date],['close',false,DAY]);
 ui.elements['shift-agreed'].value='280,00';
 assert.equal(ui.run('shiftPayload()').agreed_amount,'280,00');
});

test('bateria 3: com o turno da agenda aberto, "Editar" (dia e cliente) some; o horario continua',()=>{
 const own={...liveShift(),agenda_id:'hourly'};
 const shown=agendaButtons('hourly',DAY,{active_shift:own});
 assert.ok(!shown.includes('Editar'),shown.join(', '));
 assert.ok(agendaButtons('hourly',DAY).includes('Editar'),'sem o turno aberto, "Editar" continua');
});

test('issue #63 (item 6): "Recebido antes do trabalho" so com o recebimento de um dia anterior ao do trabalho',()=>{
 // Valor fixo pago no próprio dia do trabalho (depois do trabalho): só "Recebido". Pago na véspera: "Recebido antes do trabalho".
 const job=paidJob();
 for(const [received,label] of [[DAY,'Recebido'],['2026-12-04','Recebido antes do trabalho']]){
  const s=baseState([job],{ledger:[{...paidEntry,received_on:received}]});
  assert.equal(p.scheduleStatus(job,s).label,label,received);
 }
});
