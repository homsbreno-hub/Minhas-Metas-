// Forma de pagamento por cliente (issue #34): textos e contas da tela. Dados fictícios; sem navegador e sem rede.
const test=require('node:test'),assert=require('node:assert/strict');
const p=require('../static/presentation.js');

const hourlyProject={id:'p1',name:'Cliente Exemplo',category:'project',mode:'hourly',amount_cents:8000};
const fixedProject={id:'p2',name:'Estudio Fixo',category:'project',mode:'fixed',amount_cents:150000};
const variesProject={id:'p3',name:'Estudio Varia',category:'project',mode:'fixed',amount_cents:0};
const hourlyBar={id:'b1',name:'Bar Teste',category:'freelance',mode:'hourly',amount_cents:3000};
const fixedBuffet={id:'b2',name:'Buffet Teste',category:'freelance',mode:'fixed',amount_cents:18000};
const oldPlace={id:'b3',name:'Local Antigo',mode:'fixed',amount_cents:0};

test('forma de pagamento: a linha mostra o que vale para cada tipo de cliente',()=>{
 assert.equal(p.clientPayLabel(hourlyProject),'Por hora: R$ 80,00/h');
 assert.equal(p.clientPayLabel(fixedProject),'Valor fixo por entrega: R$ 1.500,00');
 assert.equal(p.clientPayLabel(variesProject),'Valor fixo por entrega: varia a cada trabalho');
 assert.equal(p.clientPayLabel(fixedBuffet),'Valor fixo por trabalho: R$ 180,00');
 assert.equal(p.clientPayLabel(oldPlace),'Valor fixo por trabalho: varia a cada trabalho');
 assert.equal(p.clientPayLabel(null),'');
 assert.equal(p.clientCategory(oldPlace),'freelance','cadastro sem tipo é freelance');
});

test('contador: só cliente por hora, freelance ou projeto; valor fixo não tem turno (regra do dono)',()=>{
 const counter=[hourlyProject,fixedProject,variesProject,hourlyBar,fixedBuffet,oldPlace].filter(p.usesCounter).map(place=>place.id);
 assert.deepEqual(counter,['p1','b1']);
 assert.equal(p.usesCounter(undefined),false);
});

test('horas trabalhadas: 3:30, 3h30 e 3,5 valem 3h30; fora de 1 minuto a 24 horas é recusado',()=>{
 for(const value of ['3:30','3h30','3,5','3.5',' 3h30 ','3h30min'])assert.equal(p.hoursMinutes(value),210,value);
 assert.deepEqual(['3','3h','0:01','24','24:00','0,5','1,25'].map(p.hoursMinutes),[180,180,1,1440,1440,30,75]);
 for(const value of ['0','0:00','25','24:01','abc','','3:75','-2','3,555',null,undefined])assert.equal(p.hoursMinutes(value),null,String(value));
 assert.equal(p.hoursLabel(210),'3h30');assert.equal(p.hoursLabel(1440),'24h00');
 assert.equal(p.hourlyCents(210,8000),28000);
 assert.equal(p.hourlyCents(1,2200),37,'mesmo arredondamento do servidor (36,67 → 37)');
 assert.equal(p.hourlyCents(66,3333),3666);
});

// Arquivos reais da tela sobre um documento falso (mesmo recurso de test_agenda_shift.cjs).
const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
function fakeElement(tag='div'){
 const n={tag,className:'',textContent:'',value:'',label:'',hidden:false,required:false,disabled:false,children:[],dataset:{},style:{},listeners:{},attributes:{},open:false,
  append(...items){n.children.push(...items);},replaceChildren(...items){n.children=items;},addEventListener(type,fn){n.listeners[type]=fn;},setAttribute(k,v){n.attributes[k]=v;},removeAttribute(){},
  validationMessage:'',setCustomValidity(text){n.validationMessage=text;},
  closest(){return n.wrapper||(n.wrapper=fakeElement('label'));},showModal(){n.open=true;},close(){n.open=false;},focus(){},select(){},remove(){},after(){},reset(){},contains(){return false;},
  classList:{add(name){n.className+=' '+name;},remove(){},contains(){return false;}},querySelector(){return null;},querySelectorAll(){return [];},
  get options(){return n.children;}};
 return n;
}
function screen(state){
 const elements={};
 const document={getElementById:id=>elements[id]||(elements[id]=fakeElement()),createElement:tag=>fakeElement(tag),addEventListener(){},querySelectorAll:()=>[],querySelector:()=>null,body:fakeElement('body')};
 const context=vm.createContext({document,initialState:state,console,setInterval(){},setTimeout(){},clearTimeout(){},fetch:()=>new Promise(()=>{}),structuredClone,crypto:{randomUUID:()=>'chave'},
  prefersReducedMotion:()=>true,presentToast(){},renderExperience(){},showView(){},showSyncError(){},toggleAssistant(){},addEventListener(){}});
 context.window=context;
 for(const file of ['presentation.js','central.js','work.js','app.js'])vm.runInContext(fs.readFileSync(path.join(__dirname,'..','static',file),'utf8'),context,{filename:file});
 vm.runInContext('state=initialState',context);
 return {elements,run:code=>vm.runInContext(code,context)};
}
const clientState=()=>({date:'2026-12-10',month:'2026-12',month_end:'2026-12-31',goal_start:'2026-10-08',deadline:'2026-12-31',goal_cents:3000000,owner:'Pessoa fictícia',
 workplaces:[hourlyBar,fixedBuffet,hourlyProject,fixedProject],schedule:[],ledger:[],due:[],pending_proposals:[],messages:[],active_shift:null});

test('tela: clientes agrupados por tipo, cada um com Alterar forma de pagamento',()=>{
 const ui=screen(clientState());ui.run('renderPlaces()');
 const list=ui.elements.places.children;
 assert.deepEqual(list.map(n=>n.tag==='h4'?'# '+n.textContent:n.children[0].textContent),['# Freelance','Bar Teste','Buffet Teste','# Projeto','Cliente Exemplo','Estudio Fixo']);
 assert.deepEqual(list.filter(n=>n.tag!=='h4').map(n=>n.children[1].textContent.replace(/\s/g,' ')),['R$ 30,00/h','R$ 180,00 · valor fixo','R$ 80,00/h','R$ 1.500,00/entrega']);
 const edit=list[4].children.find(n=>n.className==='client-actions').children[0];
 assert.equal(edit.textContent,'Alterar forma de pagamento');
 edit.listeners.click();
 assert.equal(ui.elements['place-dialog'].open,true);
 assert.equal(ui.elements['place-heading'].textContent,'Cliente Exemplo · forma de pagamento');
 assert.equal(ui.elements['place-category-field'].hidden,true,'o tipo não muda');
 assert.equal(ui.elements['place-amount'].value,'80,00');
 assert.match(ui.elements['place-note'].textContent,/vale só para o que for lançado depois/);
});

test('tela: o contador lista freelance e projeto por hora, nada vem escolhido e a forma de pagamento aparece abaixo',()=>{
 const ui=screen(clientState());ui.run('renderPlaces()');
 const select=ui.elements['shift-place'];
 assert.deepEqual(select.children.map(n=>n.tag==='optgroup'?[n.label,n.children.map(o=>o.textContent)]:n.textContent),
  ['Escolha o trabalho',['Freelance',['Bar Teste']],['Projeto por hora',['Cliente Exemplo']]]);  // Buffet Teste (valor fixo) não tem turno
 assert.equal(select.value,'');
 ui.run('updateShiftPlace()');
 assert.equal(ui.elements['shift-pay-line'].textContent,'Escolha o trabalho para ver como ele paga.');
 select.value='p1';ui.run('updateShiftPlace()');
 assert.equal(ui.elements['shift-pay-line'].textContent,'Projeto · Por hora: R$ 80,00/h');
 assert.equal(ui.elements['fixed-amount-field'].hidden,true);

 select.value='b2';ui.run('updateShiftPlace()');  // valor fixo vindo de um turno antigo: o texto não promete turno
 assert.equal(ui.elements['shift-pay-line'].textContent,'Freelance · Valor fixo por trabalho: R$ 180,00');
 assert.doesNotMatch(ui.elements['shift-rule'].textContent,/RT166|este turno/);
});

test('tela: a agenda continua so com clientes de freelance',()=>{
 const ui=screen(clientState());ui.run("fillAgendaPlaces('')");
 assert.deepEqual(ui.elements['agenda-place'].children.map(n=>n.textContent),['Local a definir','Bar Teste','Buffet Teste','+ Novo cliente de freelance']);
});

test('tela: lancamento manual escolhe o cliente; por hora envia as horas e a conta, valor fixo vem preenchido',()=>{
 const state={...clientState(),ledger:[{id:'antigo',source:'NetEasy',label:'Parcela antiga',amount_cents:90000,status:'pending',income_category:'project',due_on:'2026-12-20',created_at:'x'}]};
 const ui=screen(state);ui.run("openJob('project')");
 const select=ui.elements['job-client'],groups=select.children;
 assert.deepEqual(groups.map(n=>n.tag==='optgroup'?[n.label,n.children.map(o=>o.textContent)]:n.textContent),
  ['Escolha o cliente',['Cadastrados',['Cliente Exemplo','Estudio Fixo']],['Sem forma de pagamento cadastrada',['NetEasy']],'+ Cliente novo']);
 assert.equal(ui.elements['job-source-field'].hidden,true,'projeto não digita a origem');
 assert.throws(()=>ui.run('jobPayload()'),/Escolha o cliente/);
 select.value='id:p1';select.listeners.change();
 assert.deepEqual([ui.elements['job-hours-field'].hidden,ui.elements['job-value-field'].hidden,ui.elements['job-hours-toggle'].hidden],[false,true,false]);
 assert.equal(ui.elements['job-client-pay'].textContent,'Por hora: R$ 80,00/h');
 ui.elements['job-hours'].value='3:30';ui.run('previewJobHours()');
 assert.equal(ui.elements['job-hours-preview'].textContent.replace(/\s/g,' '),'3h30 × R$ 80,00 = R$ 280,00');
 Object.assign(ui.elements['job-label'],{value:'Suporte'});ui.elements['job-status'].value='pending';
 const hours=ui.run('jobPayload()');
 assert.deepEqual(JSON.parse(JSON.stringify(hours)),{kind:'pending',income_category:'project',label:'Suporte',date:'2026-12-10',work_date:'',notes:'',workplace_id:'p1',source:'Cliente Exemplo',hours:'3:30',amounts:['280.00']});
 ui.elements['job-hours'].value='25';assert.throws(()=>ui.run('jobPayload()'),/Confira as horas/);
 ui.elements['job-hours-toggle'].listeners.click();  // prefere informar o valor
 assert.deepEqual([ui.elements['job-hours-field'].hidden,ui.elements['job-value-field'].hidden],[true,false]);
 ui.elements['job-value'].value='300';assert.deepEqual(JSON.parse(JSON.stringify(ui.run('jobPayload()').amounts)),['300']);assert.equal('hours' in ui.run('jobPayload()'),false);
 select.value='id:p2';select.listeners.change();
 assert.equal(ui.elements['job-value'].value,'1500,00','valor combinado preenchido');
 assert.equal(ui.elements['job-label-text'].textContent,'Entrega');
 assert.equal('hours' in ui.run('jobPayload()'),false);
 select.value='old:NetEasy';select.listeners.change();
 assert.equal(ui.elements['job-new-client'].hidden,false,'projeto antigo sem cadastro pergunta como paga');
 assert.throws(()=>ui.run('jobPayload()'),/Diga como esse cliente paga/);
});

test('tela: cliente novo com o nome de um cadastro avisa antes de gravar, em vez de usar outra forma de pagamento',()=>{
 // Revisão: "+ Cliente novo" com um nome já cadastrado mostrava a conta com o valor digitado, e o servidor gravava com o do cadastro.
 const ui=screen(clientState());ui.run("openJob('project')");
 const select=ui.elements['job-client'];select.value='new';select.listeners.change();
 ui.elements['job-source'].value='cliente exemplo';ui.elements['job-source'].listeners.input();
 assert.equal(ui.elements['job-client-pay'].hidden,false);
 assert.equal(ui.elements['job-client-pay'].textContent.replace(/\s/g,' '),'“Cliente Exemplo” já está cadastrado (Por hora: R$ 80,00/h). Escolha-o na lista de clientes.');
 assert.equal(ui.elements['job-source'].validationMessage,ui.elements['job-client-pay'].textContent,'o formulário não envia');
 assert.throws(()=>ui.run('jobPayload()'),/já está cadastrado/);
 ui.elements['job-source'].value='BAR TESTE';ui.elements['job-source'].listeners.input();
 assert.equal(ui.elements['job-client-pay'].textContent,'“Bar Teste” já está cadastrado como freelance. Cada nome tem um tipo só; use outro nome.');
 ui.elements['job-source'].value='Cliente Inédito';ui.elements['job-source'].listeners.input();
 assert.equal(ui.elements['job-source'].validationMessage,'');assert.equal(ui.elements['job-client-pay'].hidden,true);
});

test('resumo do cartao do passo a passo mostra as horas e o cliente novo de projeto',()=>{
 const state={date:'2026-12-23',ledger:[],workplaces:[]};
 const card={kind:'pending',guided:true,source:'Cliente Novo',amounts:['280.00'],income_category:'project',date:'2026-12-24',label:'Projeto a receber',hours:'3:30',new_workplace:{mode:'hourly',amount:'80.00'}};
 assert.equal(p.guidedSummary(card,state),'Projeto a receber · Cliente Novo · R$ 280,00 (3h30) · pagamento previsto para 24/12 · cliente novo: R$ 80,00 por hora.');
 assert.equal(p.guidedSummary({...card,hours:'abc'},state),'Projeto a receber · Cliente Novo · R$ 280,00 · pagamento previsto para 24/12 · cliente novo: R$ 80,00 por hora.');
});

// Issue #45: "Por hora" e "Valor fixo" aparecem para todo cliente, também o cadastrado, com a forma do cadastro marcada.
// Os botões de opção são simulados sobre o documento falso; trocar a forma muda o cadastro antes do lançamento.
function withRadios(ui,...names){
 const radios={};for(const name of names)radios[name]=['hourly','fixed'].map(value=>({value,checked:false,addEventListener(){}}));
 const doc=ui.run('document');
 doc.querySelector=sel=>{const m=/input\[name="([^"]+)"\]:checked/.exec(sel);return m&&radios[m[1]]?radios[m[1]].find(r=>r.checked)||null:null;};
 doc.querySelectorAll=sel=>{const m=/input\[name="([^"]+)"\]/.exec(sel);return m&&radios[m[1]]?radios[m[1]]:[];};
 return name=>radios[name].find(r=>r.checked)?.value||'';
}
function recordCalls(ui){ui.run("var calls=[];api=async(path,data)=>{calls.push([path,JSON.parse(JSON.stringify(data))]);return {};};directAction=async p=>{calls.push(['lançamento',JSON.parse(JSON.stringify(p))]);};centralCommand=async a=>{calls.push(['agenda',JSON.parse(JSON.stringify(a))]);};toast=(m,e)=>{calls.push(['aviso',m,!!e]);};");return ()=>JSON.parse(JSON.stringify(ui.run('calls')));}
const submit=(ui,form)=>ui.elements[form].listeners.submit({preventDefault(){},submitter:{disabled:false}});

test('tela: cliente cadastrado mostra Por hora / Valor fixo marcado pelo cadastro; trocar avisa e a troca vai no proprio lancamento',async()=>{
 const ui=screen(clientState()),checked=withRadios(ui,'job-mode'),calls=recordCalls(ui);ui.run("openJob('freelance')");
 const select=ui.elements['job-client'];select.value='id:b2';select.listeners.change();
 assert.equal(checked('job-mode'),'fixed');
 assert.equal(ui.elements['job-new-client'].hidden,false,'a escolha continua visível');
 assert.deepEqual([ui.elements['job-rate-field'].hidden,ui.elements['job-varies-field'].hidden,ui.elements['job-value'].value],[true,true,'180,00']);
 assert.equal(ui.elements['job-client-pay'].textContent.replace(/\s/g,' '),'Valor fixo por trabalho: R$ 180,00');
 // Sem troca, o lançamento vai como antes e o cadastro não muda.
 Object.assign(ui.elements['job-label'],{value:'Evento'});
 await submit(ui,'job-form');
 assert.deepEqual(calls().map(c=>c[0]),['lançamento']);
 assert.equal(calls()[0][1].workplace_id,'b2');assert.deepEqual(calls()[0][1].amounts,['180,00']);
 // Troca para por hora: abre o valor da hora, avisa e grava a forma nova antes do lançamento, que segue por horas.
 ui.run("calls.length=0;setRadio('job-mode','hourly');jobByValue=false;prefillJobTerms();updateJobClient()");
 assert.deepEqual([ui.elements['job-rate-field'].hidden,ui.elements['job-rate'].required,ui.elements['job-rate'].value,ui.elements['job-hours-field'].hidden],[false,true,'',false]);
 assert.match(ui.elements['job-client-pay'].textContent,/Isso muda a forma de pagamento de Buffet Teste daqui em diante: este lançamento e os próximos seguem a nova forma\. Lançamentos antigos não mudam\.$/);
 ui.elements['job-rate'].value='40,00';ui.elements['job-hours'].value='3';
 await submit(ui,'job-form');
 assert.deepEqual(calls(),[
  ['lançamento',{kind:'scheduled',income_category:'freelance',label:'Evento',date:'2026-12-10',work_date:'2026-12-10',notes:'',workplace_id:'b2',source:'Buffet Teste',
   workplace_change:{id:'b2',mode:'hourly',amount:'40,00',expected:{mode:'fixed',amount_cents:18000}},hours:'3',amounts:['120.00']}]]);
});

test('tela: cliente por hora vem com o valor da hora preenchido; mudar o valor tambem atualiza o cadastro',async()=>{
 const ui=screen(clientState()),checked=withRadios(ui,'job-mode'),calls=recordCalls(ui);ui.run("openJob('project')");
 const select=ui.elements['job-client'];select.value='id:p1';select.listeners.change();
 assert.equal(checked('job-mode'),'hourly');
 assert.deepEqual([ui.elements['job-rate-field'].hidden,ui.elements['job-rate'].value],[false,'80,00']);
 assert.equal(ui.elements['job-client-pay'].textContent.replace(/\s/g,' '),'Por hora: R$ 80,00/h');
 Object.assign(ui.elements['job-label'],{value:'Suporte'});ui.elements['job-hours'].value='2';
 await submit(ui,'job-form');
 assert.deepEqual(calls().map(c=>c[0]),['lançamento']);
 ui.run('calls.length=0');ui.elements['job-rate'].value='90,00';ui.run('updateJobClient()');
 assert.match(ui.elements['job-client-pay'].textContent,/Isso muda a forma de pagamento de Cliente Exemplo/);
 await submit(ui,'job-form');
 assert.deepEqual(calls().map(c=>[c[0],c[1].mode||c[1].hours,c[1].amount||c[1].amounts?.[0]]),[['lançamento','2','180.00']]);
 assert.deepEqual(calls()[0][1].workplace_change,{id:'p1',mode:'hourly',amount:'90,00',expected:{mode:'hourly',amount_cents:8000}});
 // Troca para valor fixo por entrega: pede o valor combinado (ou "varia").
 ui.run("calls.length=0;setRadio('job-mode','fixed');prefillJobTerms();updateJobClient()");
 assert.deepEqual([ui.elements['job-rate-field'].hidden,ui.elements['job-varies-field'].hidden,ui.elements['job-rate-label'].textContent],[false,false,'Valor combinado por entrega (R$)']);
 ui.elements['job-varies'].checked=true;ui.run('updateJobClient()');ui.elements['job-value'].value='700';
 await submit(ui,'job-form');
 assert.deepEqual(calls().map(c=>[c[0],c[1].workplace_change.mode,c[1].workplace_change.amount,c[1].amounts?.[0]]),[['lançamento','fixed','0','700']]);
});

test('tela: Agendar freelance pergunta como o cliente paga; por hora pede o valor da hora e nao cria valor programado',async()=>{
 const ui=screen(clientState()),checked=withRadios(ui,'agenda-mode'),calls=recordCalls(ui);ui.run("$('central-error').hidden=true;fillAgendaPlaces('')");
 assert.equal(ui.elements['agenda-pay'].hidden,true,'sem cliente, sem pergunta');
 const select=ui.elements['agenda-place'];
 select.value='b2';ui.run('updateAgendaPay(true)');
 assert.deepEqual([checked('agenda-mode'),ui.elements['agenda-pay'].hidden,ui.elements['agenda-rate-field'].hidden,ui.elements['agenda-amount-field'].hidden,ui.elements['agenda-amount'].value],['fixed',false,true,false,'']);
 // Revisão: o valor do cadastro é só sugestão; preenchido, ele tornava obrigatória a previsão de recebimento.
 assert.equal(ui.elements['agenda-amount'].placeholder,'Ex.: 180,00 (valor do cadastro)');
 assert.equal(ui.elements['agenda-payment'].required,false);
 assert.match(ui.elements['agenda-pay-note'].textContent,/^Valor fixo: com o valor e a previsão de recebimento, o trabalho fica aguardando o recebimento, sem turno\.$/);
 select.value='b1';ui.run('updateAgendaPay(true)');
 assert.deepEqual([checked('agenda-mode'),ui.elements['agenda-rate-field'].hidden,ui.elements['agenda-rate'].value,ui.elements['agenda-amount-field'].hidden,ui.elements['agenda-amount'].value],['hourly',false,'30,00',true,'']);
 assert.equal(ui.elements['agenda-pay-note'].textContent,'Por hora: no dia, o turno soma as horas trabalhadas.');
 ui.run("$('agenda-state').value='confirmed';$('agenda-date').value='2026-12-12'");
 await ui.run("submitSchedule({preventDefault(){},submitter:{disabled:false}})");
 assert.deepEqual(calls().map(c=>[c[0],c[1].workplace_id,c[1].amount,'workplace_change' in c[1]]),[['agenda','b1','',false]]);
 // Trocar o Bar para valor fixo: a troca vai no próprio agendamento.
 ui.run("calls.length=0;setRadio('agenda-mode','fixed');pickAgendaMode('fixed')");
 assert.deepEqual([ui.elements['agenda-rate-field'].hidden,ui.elements['agenda-amount-field'].hidden],[true,false]);
 ui.run("$('agenda-amount').value='200';$('agenda-payment').value='2026-12-15';updateAgendaPay()");
 assert.equal(ui.elements['agenda-payment'].required,true);
 assert.match(ui.elements['agenda-pay-note'].textContent,/^Isso muda a forma de pagamento de Bar Teste daqui em diante/);
 await ui.run("submitSchedule({preventDefault(){},submitter:{disabled:false}})");
 assert.deepEqual(calls().map(c=>[c[0],c[1].workplace_id,c[1].amount]),[['agenda','b1','200']]);
 assert.deepEqual(calls()[0][1].workplace_change,{id:'b1',mode:'fixed',amount:'200',expected:{mode:'hourly',amount_cents:3000}});
});

test('revisao #45: lancamento recusado com troca de forma: a tela continua mostrando a troca e a nova tentativa envia o mesmo pedido',async()=>{
 // A troca e o lançamento são uma transação só no servidor: recusado o lançamento, o cadastro fica como estava e nada é enviado à parte.
 const ui=screen(clientState()),checked=withRadios(ui,'job-mode'),calls=recordCalls(ui);ui.run("openJob('freelance')");
 ui.run("let tries=0;directAction=async p=>{calls.push(['lançamento',JSON.parse(JSON.stringify(p))]);if(!tries++)throw Error('Falha simulada.');};");
 const select=ui.elements['job-client'];select.value='id:b2';select.listeners.change();
 ui.run("setRadio('job-mode','hourly');prefillJobTerms();updateJobClient()");
 ui.elements['job-rate'].value='40,00';ui.elements['job-hours'].value='3';Object.assign(ui.elements['job-label'],{value:'Evento'});
 await submit(ui,'job-form');
 assert.deepEqual(calls().map(c=>c[0]),['lançamento','aviso']);
 assert.equal(calls()[1][1],'Falha simulada.');
 assert.equal(ui.run("state.workplaces.find(p=>p.id==='b2').mode"),'fixed','nada mudou no cadastro');
 assert.match(ui.elements['job-client-pay'].textContent,/Isso muda a forma de pagamento de Buffet Teste/);
 await submit(ui,'job-form');
 assert.deepEqual(calls().map(c=>c[0]),['lançamento','aviso','lançamento']);
 assert.deepEqual(calls()[2][1],calls()[0][1],'o mesmo pedido, com a mesma troca');
});
test('revisao #45: trocar o cliente no Agendar freelance nao apaga o valor combinado digitado',()=>{
 const ui=screen(clientState()),checked=withRadios(ui,'agenda-mode');ui.run("fillAgendaPlaces('')");
 const select=ui.elements['agenda-place'];select.value='b2';ui.run('updateAgendaPay(true)');
 ui.run("$('agenda-amount').value='180'");
 const other={id:'b4',name:'Buffet Dois',category:'freelance',mode:'fixed',amount_cents:15000};ui.run('state.workplaces.push('+JSON.stringify(other)+')');
 select.value='b4';ui.run('updateAgendaPay(true)');
 assert.deepEqual([checked('agenda-mode'),ui.elements['agenda-amount'].value],['fixed','180']);
 select.value='b1';ui.run('updateAgendaPay(true)');  // por hora não tem valor fechado
 assert.equal(ui.elements['agenda-amount'].value,'');
});
test('issue #58: pergunta "E o mesmo trabalho?" reenvia o mesmo pedido com a resposta e a prova; Voltar nao grava nada',async()=>{
 const ui=screen(clientState());
 ui.run(`var sent=[];var answer='e1';apiOnce=async(path,data)=>{sent.push([path,JSON.parse(JSON.stringify(data))]);
  if(!('same_job' in data)){const e=Error('Já existe R$ 200,00 da Buffet Teste para 10/12. É o mesmo trabalho?');e.status=400;e.question={entry_id:'e1',token:'t1',candidates:[{entry_id:'e1',amount_cents:20000,source:'Buffet Teste',status:'pending',due_on:'2026-12-15',situation:'a receber',effect:'Sim: nada novo é lançado.'}]};throw e;}
  return {message:'ok'};};askSameJob=async()=>answer;`);
 for(const [value,expected] of [["'e1'",{same_job:true,same_job_entry:'e1',same_job_token:'t1'}],['false',{same_job:false,same_job_entry:null,same_job_token:'t1'}]]){
  ui.run('sent.length=0;answer='+value);
  const result=await ui.run("api('/api/apply',{id:'cartao',revision:0})");
  assert.equal(result.message,'ok');
  assert.deepEqual(JSON.parse(JSON.stringify(ui.run('sent'))),[['/api/apply',{id:'cartao',revision:0}],['/api/apply',{id:'cartao',revision:0,...expected}]]);
 }
 ui.run('sent.length=0;answer=null');
 await assert.rejects(ui.run("api('/api/action',{action:'complete',id:'j1'})"),error=>error.cancelled===true&&error.message==='Nada foi gravado.');
 assert.equal(ui.run('sent.length'),1,'Voltar não reenvia');
});
test('issue #58: resposta velha (os lancamentos mudaram em outro aparelho) faz a pergunta de novo, com a prova nova',async()=>{
 const ui=screen(clientState());
 ui.run(`var sent=[],asked=[];apiOnce=async(path,data)=>{sent.push(JSON.parse(JSON.stringify(data)));
  const q=t=>{const e=Error('Já existem 2 lançamentos da Buffet Teste para 10/12. Algum deles é o mesmo trabalho?');e.status=400;e.question={entry_id:'e1',token:t,stale:t==='t2',candidates:[{entry_id:'e1'},{entry_id:'e2'}]};return e;};
  if(!('same_job' in data))throw q('t1');if(data.same_job_token==='t1')throw q('t2');return {message:'ok'};};askSameJob=async(message,question)=>{asked.push(question.token);return 'e2';};`);
 assert.equal((await ui.run("api('/api/apply',{id:'cartao'})")).message,'ok');
 assert.deepEqual(JSON.parse(JSON.stringify(ui.run('asked'))),['t1','t2']);
 assert.deepEqual(JSON.parse(JSON.stringify(ui.run('sent'))).map(d=>[d.same_job_entry,d.same_job_token]),[[undefined,undefined],['e2','t1'],['e2','t2']]);
});
test('issue #58: se os lancamentos mudam a cada resposta, o pedido para, nada e gravado e o cartao nao fica pendurado',async()=>{
 const ui=screen(clientState());
 ui.run(`var round=0,discarded=[];apiOnce=async(path,data)=>{if(path==='/api/discard'){discarded.push(data.id);return {ok:true};}if(path==='/api/propose')return {id:'cartao'};
  round++;const e=Error('Os lançamentos desse dia mudaram depois da pergunta.');e.status=400;e.question={entry_id:'e1',token:'t'+round,candidates:[{entry_id:'e1'}]};throw e;};
  askSameJob=async()=>'e1';`);
 await assert.rejects(ui.run("api('/api/apply',{id:'cartao'})"),error=>error.discard===true&&error.status===409&&/mudaram enquanto você respondia/.test(error.message));
 assert.equal(ui.run('round'),4,'a pergunta inicial e três respostas');
 await assert.rejects(ui.run("directAction({kind:'payment',source:'Buffet Teste',amounts:['200'],date:'2026-12-10',work_date:'2026-12-10'})"),/mudaram enquanto você respondia/);
 assert.deepEqual(JSON.parse(JSON.stringify(ui.run('discarded'))),['cartao'],'a proposta criada é descartada');
});
test('issue #58: a pergunta mostra todos os lancamentos do dia, cada um com o que "Sim" faz, e "Nao" e "Voltar"',async()=>{
 const ui=screen(clientState());
 const question={entry_id:'e1',token:'t',candidates:[
  {entry_id:'e1',amount_cents:10000,source:'Buffet Teste',label:'Manhã',status:'pending',due_on:'2026-12-15',situation:'a receber',effect:'Sim: esse lançamento passa a recebido em 10/12. Nada novo é lançado.'},
  {entry_id:'e2',amount_cents:20000,source:'Buffet Teste',label:'Tarde',status:'pending',due_on:'2026-12-15',situation:'a receber',effect:'Sim: recebimento parcial. R$ 150,00 ficam recebidos em 10/12 e R$ 50,00 continuam a receber, previstos para 15/12, ligados ao mesmo trabalho.'}]};
 ui.run('var made=[];const realCreate=document.createElement;document.createElement=tag=>{const n=realCreate(tag);made.push(n);return n;};');
 const pending=ui.run('askSameJob("Já existem 2 lançamentos da Buffet Teste para 10/12. Algum deles é o mesmo trabalho?",'+JSON.stringify(question)+')');
 const dialog=ui.run("made.find(n=>n.tag==='dialog')");
 const box=dialog.children[0],texts=node=>[node.textContent,...node.children.flatMap(texts)];
 const all=texts(box).filter(Boolean).map(t=>t.replace(/\s/g,' '));
 assert.ok(all.includes('R$ 100,00 da Buffet Teste · a receber, previsto para 15/12'),all.join(' | '));
 assert.ok(all.includes('R$ 200,00 da Buffet Teste · a receber, previsto para 15/12'));
 assert.ok(all.some(t=>t.includes('recebimento parcial. R$ 150,00 ficam recebidos')));
 const buttons=box.children.flatMap(n=>n.tag==='button'?[n]:n.children.filter(c=>c.tag==='button'));
 assert.deepEqual(buttons.map(b=>b.textContent.replace(/\s/g,' ')),['Sim, é este: R$ 100,00','Sim, é este: R$ 200,00','Não, nenhum deles: é outro trabalho','Voltar sem gravar']);
 buttons[1].listeners.click();
 assert.equal(await pending,'e2');
});
test('issue #58: Voltar na pergunta, pela central, nao mostra erro nem "Tentar de novo" e o dialogo fica aberto',async()=>{
 const ui=screen(clientState());
 ui.run(`var avisos=[],recusas=[];toast=(m,e)=>avisos.push([m,!!e]);api=async(path)=>{if(path==='/api/state')return state;const e=Error('Nada foi gravado.');e.cancelled=true;throw e;};$('central-error').hidden=true;$('central-dialog').open=true;`);
 const saved=await ui.run("centralCommand({entity:'agenda',action:'complete',id:'j1',revision:0},m=>recusas.push(m))");
 assert.equal(saved,false);
 assert.deepEqual(JSON.parse(JSON.stringify(ui.run('avisos'))),[['Nada foi gravado.',false]]);
 assert.deepEqual(JSON.parse(JSON.stringify(ui.run('recusas'))),['Nada foi gravado.']);
 assert.equal(ui.elements['central-error'].hidden,true);
 assert.equal(ui.elements['central-dialog'].open,true);
});
test('issue #58: a mensagem do servidor (por exemplo "É o mesmo trabalho") vale mais que o texto fixo da acao',async()=>{
 const ui=screen(clientState());
 ui.run(`var avisos=[];centralNotice=(m)=>avisos.push(m);api=async(path)=>path==='/api/state'?state:{state:{},message:'É o mesmo trabalho: R$ 220,00 da Buffet Teste, recebido em 24/12, ficou ligado a este trabalho da agenda. Nada novo foi lançado.'};`);
 assert.equal(await ui.run("centralCommand({entity:'agenda',action:'complete',id:'j1',revision:0})"),true);
 assert.deepEqual(JSON.parse(JSON.stringify(ui.run('avisos'))),['É o mesmo trabalho: R$ 220,00 da Buffet Teste, recebido em 24/12, ficou ligado a este trabalho da agenda. Nada novo foi lançado.']);
});
test('bateria 2 do PR #47: depois de Voltar, o mesmo dialogo da agenda envia de novo com a revisao certa (sem "Agenda alterada")',async()=>{
 const ui=screen({...clientState(),schedule:[{id:'j1',state:'confirmed',date:'2026-12-09',place:'Buffet Teste',workplace_id:'b2',revision:3,status:'Confirmado por você'}]});
 ui.run(`var sent=[];api=async(path,data)=>{if(path==='/api/state')return state;sent.push(data.revision);const e=Error('Nada foi gravado.');e.cancelled=true;throw e;};toast=()=>{};`);
 ui.run("var job=state.schedule[0]");
 await ui.run("centralCommand({entity:'agenda',action:'complete',id:job.id,revision:job.revision,amount:'200',date:'2026-12-15'})");
 await ui.run("centralCommand({entity:'agenda',action:'complete',id:job.id,revision:job.revision,amount:'200',date:'2026-12-15'})");
 assert.deepEqual(JSON.parse(JSON.stringify(ui.run('sent'))),[3,3],'o objeto que o diálogo guardou não muda de revisão');
});
test('bateria 2 do PR #47: a pergunta esconde o aviso antigo e, ao voltar, devolve o foco ao formulario aberto',async()=>{
 const ui=screen(clientState());
 ui.run(`var focused=null;var form=document.createElement('dialog');form.open=true;var submit=document.createElement('button');submit.type='submit';submit.focus=()=>{focused='submit';};
  form.querySelector=sel=>sel.startsWith('button[type="submit"]')?submit:null;document.querySelectorAll=sel=>sel==='dialog[open]'?[form]:[];
  var t=document.getElementById('toast');t.hidden=false;t.className='toast error';t.textContent='Não consegui identificar esse valor.';var timers=[];setTimeout=(fn)=>{timers.push(fn);};`);
 const pending=ui.run("askSameJob('Já existe R$ 200,00 da Buffet Teste para 10/12. É o mesmo trabalho?',{entry_id:'e1',amount_cents:20000,source:'Buffet Teste',status:'pending',situation:'a receber',effect:''})");
 assert.equal(ui.elements.toast.hidden,true,'o aviso antigo some');
 ui.run("document.querySelectorAll=sel=>[]");
 const made=ui.run("[...document.body.children]");
 const dialog=made.find(n=>n.tag==='dialog'),buttons=[];const walk=n=>{if(n.tag==='button')buttons.push(n);(n.children||[]).forEach(walk);};walk(dialog);
 buttons.find(b=>b.textContent==='Voltar sem gravar').listeners.click();
 assert.equal(await pending,null);
 ui.run('timers.forEach(fn=>fn())');
 assert.equal(ui.run('focused'),'submit');
});
test('code-review da bateria 2: a pergunta nao esconde o aviso com Desfazer da acao anterior (o prazo dele ainda corre)',async()=>{
 const ui=screen(clientState());
 ui.run(`var t=document.getElementById('toast');t.hidden=false;t.className='toast';t.textContent='Recebido. Desfazer (8s)';document.querySelectorAll=sel=>[];`);
 const pending=ui.run("askSameJob('Já existe R$ 200,00 da Buffet Teste para 10/12. É o mesmo trabalho?',{entry_id:'e1',amount_cents:20000,source:'Buffet Teste',status:'pending',situation:'a receber',effect:''})");
 assert.equal(ui.elements.toast.hidden,false,'o aviso com Desfazer continua');
 const made=ui.run("[...document.body.children]");
 const dialog=made.find(n=>n.tag==='dialog'),buttons=[];const walk=n=>{if(n.tag==='button')buttons.push(n);(n.children||[]).forEach(walk);};walk(dialog);
 buttons.find(b=>b.textContent==='Voltar sem gravar').listeners.click();
 assert.equal(await pending,null);
});
test('decisao 8: cartao do chat de recebimento menor mostra o parcial (R$ 150 recebidos, R$ 50 continuam a receber), e o maior o que entrou',()=>{
 const ui=screen(clientState());
 ui.run("state.ledger=[{id:'r1',source:'A+ Gastronomia',label:'Trabalho',amount_cents:20000,status:'pending',due_on:'2026-12-20',revision:1}]");
 const flat=n=>[n,...(n.children||[]).flatMap(flat)];
 const lines=amount=>flat(ui.run("renderProposal({id:'c1',status:'pending',kind:'receive',entry_id:'r1',amounts:['"+amount+"'],date:'2026-12-10'})")).filter(n=>n.tag==='pre').map(n=>n.textContent.replace(/\s/g,' '));
 assert.ok(lines('150.00').includes('A+ Gastronomia · R$ 150,00 recebidos, R$ 50,00 continuam a receber'),lines('150.00').join(' | '));
 assert.ok(lines('250.00').includes('A+ Gastronomia · R$ 250,00 recebidos (eram R$ 200,00 previstos)'));
 assert.ok(lines('200.00').includes('A+ Gastronomia · R$ 200,00'));
});
test('revisao do PR #47: Agendar recusado pelo servidor deixa o dialogo aberto, com o que foi digitado e a mensagem nele',async()=>{
 const ui=screen(clientState());ui.run("fillAgendaPlaces('')");const el=id=>ui.run("$('"+id+"')");
 ui.run(`var avisos=[];toast=(m,e)=>avisos.push([m,!!e]);api=async(path)=>{if(path==='/api/state')return state;const e=Error('Não consegui identificar esse valor.');e.status=400;throw e;};`);
 el('agenda-place').value='b2';el('agenda-amount').value='abc';el('agenda-date').value='2026-12-29';el('schedule-dialog').open=true;
 await ui.run("submitSchedule({preventDefault(){},submitter:{disabled:false}})");
 assert.equal(el('schedule-dialog').open,true);
 assert.equal(el('agenda-amount').value,'abc');
 assert.deepEqual([el('schedule-error').hidden,el('schedule-error').textContent],[false,'Não consegui identificar esse valor.']);
 // Gravado: o diálogo fecha.
 ui.run("api=async(path)=>path==='/api/state'?state:{state:{}};");
 await ui.run("submitSchedule({preventDefault(){},submitter:{disabled:false}})");
 assert.equal(el('schedule-dialog').open,false);
});
test('issue #58: recusa do servidor na central mostra a mensagem real, sem "precisa de conferencia"',async()=>{
 const ui=screen(clientState());
 ui.run(`var avisos=[];toast=(m,e)=>avisos.push([m,!!e]);api=async(path)=>{if(path==='/api/state')return state;const e=Error('Informe a previsão de recebimento do valor combinado.');e.status=400;throw e;};$('central-error').hidden=true;$('central-dialog').open=true;`);
 await ui.run("centralCommand({entity:'agenda',action:'create',state:'confirmed',workplace_id:'b2',date:'2026-12-12',amount:'200'})");
 assert.deepEqual(JSON.parse(JSON.stringify(ui.run('avisos'))),[['Informe a previsão de recebimento do valor combinado.',true]]);
 assert.equal(ui.elements['central-error'].hidden,true);
 assert.equal(ui.elements['central-preview'].textContent,'Informe a previsão de recebimento do valor combinado.');
 // Falha de conexão continua com o aviso de conferência.
 ui.run(`avisos.length=0;api=async(path)=>{if(path==='/api/state')return state;throw Error('Não foi possível confirmar o envio.');};`);
 await ui.run("centralCommand({entity:'agenda',action:'create',state:'confirmed',workplace_id:'b2',date:'2026-12-12'})");
 assert.equal(ui.elements['central-error'].hidden,false);
 assert.match(ui.run('avisos')[0][0],/precisa de conferência/);
});

test('bateria 3: Esc ou Voltar na pergunta aberta pelo cartao do chat devolve o foco ao Confirmar do cartao',async()=>{
 const ui=screen(clientState());
 ui.run(`var focused=null,timers=[];setTimeout=(fn)=>{timers.push(fn);};toast=()=>{};
  var confirm=document.createElement('button');confirm.textContent='Confirmar';confirm.focus=()=>{focused='confirmar';};
  var card=document.createElement('div');card.dataset.proposalId='c1';card.querySelectorAll=sel=>sel==='button'?[confirm]:[];
  document.querySelectorAll=sel=>sel==='[data-proposal-id]'?[card]:[];
  document.getElementById('message-input').focus=()=>{focused='chat';};
  api=async(route)=>{if(route==='/api/state')return state;const e=Error('Nada foi gravado.');e.cancelled=true;throw e;};`);
 await ui.run("applyCentralProposal({id:'c1',kind:'payment',amounts:['250'],revision:0})");
 ui.run('timers.forEach(fn=>fn())');
 assert.equal(ui.run('focused'),'confirmar');
 // Sem o cartão na tela, o foco vai para o campo do chat.
 ui.run("document.querySelectorAll=()=>[];focused=null;timers=[]");
 await ui.run("applyCentralProposal({id:'c2',kind:'payment',amounts:['250'],revision:0})");
 ui.run('timers.forEach(fn=>fn())');
 assert.equal(ui.run('focused'),'chat');
});

test('bateria 4: a previa do valor usa a mesma leitura do servidor (ponto de milhar)',()=>{
 const ui=screen(clientState());
 for(const [typed,cents] of [['2.000',200000],['2.000,50',200050],['2000',200000],['2,5',250],['1.234.567,89',123456789],['R$ 1.500',150000],['150.50',15050]])
  assert.equal(ui.run(`centralMoney(${JSON.stringify(typed)})`),cents,typed);
});
test('bateria 4: programado da agenda com o turno dela aberto nao oferece "Nao vou receber"',()=>{
 const ui=screen(clientState());
 ui.run(`state.ledger=[{id:'p1',source:'Bar Teste',label:'Trabalho',amount_cents:9000,status:'scheduled',due_on:'2026-12-20',revision:1}];
  state.schedule=[{id:'j1',state:'confirmed',date:'2026-12-10',entry_id:'p1',place:'Bar Teste'}];state.active_shift={id:'s1',agenda_id:'j1',source:'Bar Teste'};`);
 const flat=n=>[n,...(n.children||[]).flatMap(flat)];
 const labels=()=>flat(ui.run('paymentControls(state.ledger[0])')).filter(n=>n.tag==='button').map(n=>n.textContent);
 assert.ok(!labels().includes('Não vou receber'),labels().join(', '));
 ui.run('state.active_shift=null');
 assert.ok(labels().includes('Não vou receber'),'sem o turno aberto, o botão continua');
});

test('bateria 5: previa do encerramento de um trabalho da agenda ja pago mostra o total e so o que falta a receber',()=>{
 // Bar Hora R$ 30/h, 10h às 15h = R$ 150; R$ 90 pagos antes pela agenda: "R$ 150,00 no total; R$ 60,00 a receber" (antes: "R$ 150,00 a receber").
 const ui=screen(clientState());
 ui.run(`state.active_shift={id:'s1',agenda_id:'j1',started_at:'2026-12-10T10:00:00-03:00',rate_cents:3000,fixed_cents:0,workplace_id:'b1',commission_divisor:null,sales_cents:0};
  state.schedule=[{id:'j1',entry_id:'e1',state:'worked',date:'2026-12-10'}];state.ledger=[{id:'e1',source:'Bar Teste',status:'received',amount_cents:9000,revision:1}];
  $('shift-date').value='2026-12-10';$('shift-time').value='15:00';previewProductShift();`);
 const flat=n=>[n,...(n.children||[]).flatMap(flat)];
 const texts=flat(ui.elements['shift-preview']).map(n=>n.textContent.replace(/\s/g,' '));
 assert.ok(texts.includes('R$ 150,00 no total; R$ 60,00 a receber'),texts.join(' | '));
});
test('bateria 5: estimativa da agenda fala em trabalhos, nao em turnos',()=>{
 const experience=fs.readFileSync(path.join(__dirname,'..','static','experience.js'),'utf8');
 assert.ok(!experience.includes('turno(s)'));
 assert.ok(experience.includes('Sem trabalhos futuros confirmados para estimar.'));
});

test('issue #63 (item 2): previa do encerramento do trabalho pago antes mostra o total que e gravado',()=>{
 // Bar Hora R$ 30/h, 10h às 13h = R$ 90; R$ 120 pagos antes: o lançado maior fica (decisão 5), "R$ 120,00 no total; nada a receber"
 // (antes: "R$ 90,00 no total; R$ 0,00 a receber").
 const flat=n=>[n,...(n.children||[]).flatMap(flat)];
 const preview=(ledger,time)=>{const ui=screen(clientState());
  ui.run(`state.active_shift={id:'s1',agenda_id:'j1',started_at:'2026-12-10T10:00:00-03:00',rate_cents:3000,fixed_cents:0,workplace_id:'b1',commission_divisor:null,sales_cents:0};
   state.schedule=[{id:'j1',entry_id:'e1',state:'worked',date:'2026-12-10'}];state.ledger=${JSON.stringify(ledger)};
   $('shift-date').value='2026-12-10';$('shift-time').value='${time}';previewProductShift();`);
  return flat(ui.elements['shift-preview']).map(n=>n.textContent.replace(/\s/g,' '));};
 let texts=preview([{id:'e1',source:'Bar Teste',status:'received',amount_cents:12000,revision:1,job:'e1'}],'13:00');
 assert.ok(texts.includes('R$ 120,00 no total; nada a receber'),texts.join(' | '));
 // Pago em parte antes (90 recebidos + 30 a receber, o mesmo trabalho) e turno de 5h (150): 150 no total, 60 a receber.
 texts=preview([{id:'e1',source:'Bar Teste',status:'received',amount_cents:9000,revision:1,job:'e1'},{id:'r1',source:'Bar Teste',status:'pending',amount_cents:3000,revision:0,job:'e1'}],'15:00');
 assert.ok(texts.includes('R$ 150,00 no total; R$ 60,00 a receber'),texts.join(' | '));
});
