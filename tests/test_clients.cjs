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
 assert.equal(p.clientPayLabel(fixedBuffet),'Valor fixo por turno: R$ 180,00');
 assert.equal(p.clientPayLabel(oldPlace),'Valor fixo por turno: varia a cada trabalho');
 assert.equal(p.clientPayLabel(null),'');
 assert.equal(p.clientCategory(oldPlace),'freelance','cadastro sem tipo é freelance');
});

test('contador: freelance (por hora ou fixo por turno) e projeto por hora; projeto de valor fixo fica de fora',()=>{
 const counter=[hourlyProject,fixedProject,variesProject,hourlyBar,fixedBuffet,oldPlace].filter(p.usesCounter).map(place=>place.id);
 assert.deepEqual(counter,['p1','b1','b2','b3']);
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
  closest(){return n.wrapper||(n.wrapper=fakeElement('label'));},showModal(){n.open=true;},close(){n.open=false;},focus(){},select(){},remove(){},after(){},reset(){},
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
 assert.deepEqual(list.filter(n=>n.tag!=='h4').map(n=>n.children[1].textContent.replace(/\s/g,' ')),['R$ 30,00/h','R$ 180,00/turno','R$ 80,00/h','R$ 1.500,00/entrega']);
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
  ['Escolha o trabalho',['Freelance',['Bar Teste','Buffet Teste']],['Projeto por hora',['Cliente Exemplo']]]);
 assert.equal(select.value,'');
 ui.run('updateShiftPlace()');
 assert.equal(ui.elements['shift-pay-line'].textContent,'Escolha o trabalho para ver como ele paga.');
 select.value='p1';ui.run('updateShiftPlace()');
 assert.equal(ui.elements['shift-pay-line'].textContent,'Projeto · Por hora: R$ 80,00/h');
 assert.equal(ui.elements['fixed-amount-field'].hidden,true);
 select.value='b2';ui.run('updateShiftPlace()');
 assert.equal(ui.elements['shift-pay-line'].textContent,'Freelance · Valor fixo por turno: R$ 180,00');
 assert.equal(ui.elements['fixed-amount-field'].hidden,false);
 assert.equal(ui.elements['shift-fixed'].value,'180,00');
 assert.doesNotMatch(ui.elements['shift-rule'].textContent,/RT166/);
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
