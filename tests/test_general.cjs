const test=require('node:test'),assert=require('node:assert/strict');
const g=require('../static/general.js');
test('duracao em meses termina no ultimo dia do periodo, igual ao servidor',()=>{
 assert.equal(g.generalAddMonths('2027-01-01',12),'2027-12-31');
 assert.equal(g.generalAddMonths('2027-01-01',1),'2027-01-31');
 assert.equal(g.generalAddMonths('2027-01-01',2),'2027-02-28');
 assert.equal(g.generalAddMonths('2027-01-15',3),'2027-04-14');
 assert.equal(g.generalAddMonths('2027-01-31',1),'2027-02-27');
 assert.equal(g.generalAddMonths('2027-11-01',6),'2028-04-30');
 assert.equal(g.generalMonthsBetween('2027-01-01','2027-12-31'),12);
 assert.equal(g.generalMonthsBetween('2027-01-01','2027-03-15'),null);
 assert.deepEqual(g.generalMonths('2027-11-15','2028-02-14'),['2027-11','2027-12','2028-01','2028-02']);
 assert.equal(g.generalMonths('2027-01-01','2027-12-31').length,12);
});
test('rotulos da meta nao dependem de valor fixo',()=>{
 assert.equal(g.goalLabel(3000000),'R$ 30 mil');
 assert.equal(g.goalLabel(6000000),'R$ 60 mil');
 assert.equal(g.goalLabel(150000000),'R$ 1.500 mil');
 assert.match(g.goalLabel(4550000),/45\.500,00/);
 assert.equal(g.generalPeriod({goal_start:'2027-01-01',deadline:'2027-12-31'}),'01/01/2027 a 31/12/2027');
});
test('acoes: criar a proxima no ultimo mes ou apos encerrar, uma planejada por vez',()=>{
 const base={id:'base',goal_cents:3000000,deadline:'2026-12-31',can_close:false,closed:null,current:true,upcoming:false,can_update:false};
 let a=g.generalActions({date:'2026-10-20',general_goals:[base],general_can_create:true});
 assert.equal(a.create,false);
 a=g.generalActions({date:'2026-12-23',general_goals:[base],general_can_create:true});
 assert.equal(a.create,true);assert.equal(a.close.length,0);assert.equal(a.update,null);
 const next={id:'x',goal_cents:6000000,deadline:'2027-12-31',can_close:false,closed:null,current:false,upcoming:true,can_update:true};
 a=g.generalActions({date:'2026-12-31',general_goals:[{...base,can_close:true},next],general_can_create:false});
 assert.equal(a.create,false);assert.equal(a.close.length,1);assert.equal(a.update.id,'x');assert.equal(a.upcoming.length,1);assert.equal(a.current.id,'base');
 const closed={...base,closed:{outcome:'not_reached'}};
 a=g.generalActions({date:'2027-03-01',general_goals:[closed],general_can_create:true});
 assert.equal(a.create,true);
 assert.deepEqual(g.generalActions({}),{close:[],create:false,update:null,upcoming:[],current:null});
});
test('duracoes diretas de 1, 2 e 3 meses, sem perder 6, 12, outra duracao e data final',()=>{
 assert.deepEqual(g.GENERAL_DURATIONS.map(([value])=>value),['1','2','3','6','12','months','date']);
 assert.equal(g.GENERAL_DURATIONS[0][1],'1 mês');
 for(const months of [1,2,3,6,12])assert.equal(g.generalPreset(months),String(months));
 assert.equal(g.generalPreset(9),'months');
 assert.equal(g.generalPreset(null),'date');
 assert.equal(g.generalAddMonths('2027-01-01',1),'2027-01-31');
 assert.equal(g.generalAddMonths('2027-01-01',2),'2027-02-28');
 assert.equal(g.generalAddMonths('2027-01-01',3),'2027-03-31');
});
test('passo seguinte: meta do mes em que a meta geral comeca',()=>{
 const draft={start:'2027-01-01',deadline:'2027-03-31',months:3,cents:3000000};
 let step=g.generalNextStep({month:'2026-12',monthly_goals:{'2026-12':300000}},draft,{},'create');
 assert.deepEqual(step,{month:'2027-01',title:'Agora a meta de janeiro'});
 step=g.generalNextStep({month:'2027-01',monthly_goals:{}},draft,{},'create');
 assert.deepEqual(step,{month:'2027-01',title:'Agora a meta deste mês'});
 // Mês com meta (existente ou planejada na seção recolhida) não repete o passo.
 assert.equal(g.generalNextStep({month:'2027-01',monthly_goals:{'2027-01':80000}},draft,{},'create'),null);
 assert.equal(g.generalNextStep({month:'2026-12',monthly_goals:{}},draft,{'2027-01':'800'},'create'),null);
 assert.deepEqual(g.generalNextStep({month:'2026-12',monthly_goals:{}},draft,{'2027-02':'800','2027-01':'  '},'create').month,'2027-01');
 // Ajuste e formulário incompleto não abrem o passo.
 assert.equal(g.generalNextStep({month:'2026-12'},draft,{},'update'),null);
 assert.equal(g.generalNextStep({month:'2026-12'},{problem:'Informe quando a meta começa.'},{},'create'),null);
});
test('pular o passo explica quando a meta do mes podera ser criada, pela regra do servidor',()=>{
 assert.equal(g.generalMonthlyOpensOn('2027-01'),'2026-12-31');
 assert.equal(g.generalMonthlyOpensOn('2027-03'),'2027-02-28');
 assert.equal(g.generalSkipNote('2027-01','2026-12-12'),'Se pular, a meta de janeiro poderá ser criada no painel a partir de 31/12/2026, último dia de dezembro.');
 assert.equal(g.generalSkipNote('2027-01','2026-12-31'),'Se preferir, crie depois pelo painel da meta do mês.');
 assert.equal(g.generalSkipNote('2027-01','2027-01-05'),'Se preferir, crie depois pelo painel da meta do mês.');
 assert.equal(g.generalSkipNote('2027-01','2026-12-12',true),'A meta de janeiro poderá ser criada no painel a partir de 31/12/2026, último dia de dezembro.');
 assert.equal(g.generalSkipNote('2027-01','2027-01-05',true),'Crie a meta de janeiro quando quiser, pelo painel da meta do mês.');
 // Mês já encerrado: o painel não aceita, então o aviso não promete a criação depois.
 assert.equal(g.generalSkipNote('2027-01','2027-02-03'),'Se pular, a meta de janeiro não poderá ser criada depois: o painel só cria a meta do mês vigente.');
 assert.equal(g.generalSkipNote('2027-01','2027-02-03',true),'');
});
test('meta anterior encerrada com atraso: o passo oferece o mes vigente, nao um mes que ja passou',()=>{
 // Meta anterior até 31/12/2026, encerrada em 03/02/2027: a nova começa obrigatoriamente em 01/01/2027.
 const draft={start:'2027-01-01',deadline:'2027-03-31',months:3,cents:3000000};
 assert.deepEqual(g.generalNextStep({month:'2027-02',monthly_goals:{}},draft,{},'create'),{month:'2027-02',title:'Agora a meta deste mês'});
 assert.equal(g.generalSkipNote('2027-02','2027-02-03'),'Se preferir, crie depois pelo painel da meta do mês.');
 // Fevereiro já com meta, ou planejado na seção recolhida: sem passo; janeiro planejado não conta.
 assert.equal(g.generalNextStep({month:'2027-02',monthly_goals:{'2027-02':80000}},draft,{},'create'),null);
 assert.equal(g.generalNextStep({month:'2027-02',monthly_goals:{}},draft,{'2027-02':'800'},'create'),null);
 assert.equal(g.generalNextStep({month:'2027-02',monthly_goals:{}},draft,{'2027-01':'800'},'create').month,'2027-02');
 // Período inteiro no passado (1 mês, só janeiro): não há mês que o painel aceite, então não há passo.
 assert.equal(g.generalNextStep({month:'2027-02',monthly_goals:{}},{start:'2027-01-01',deadline:'2027-01-31',months:1},{},'create'),null);
});
test('valor da meta geral e conferido antes do passo seguinte, com a regra do servidor',()=>{
 const parse=require('../static/presentation.js').moneyCents;
 assert.equal(g.generalAmountProblem('30.000',parse),null);
 assert.equal(g.generalAmountProblem('30.000,50',parse),null);
 assert.equal(g.generalAmountProblem('',parse),'Informe quanto você quer conquistar.');
 assert.equal(g.generalAmountProblem('   ',parse),'Informe quanto você quer conquistar.');
 for(const value of ['abc','0','10,555','-5'])assert.match(g.generalAmountProblem(value,parse),/Confira o valor da meta geral/);
});
