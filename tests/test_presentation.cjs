const test=require('node:test'),assert=require('node:assert/strict');
const p=require('../static/presentation.js');global.MetaPresentation=p;const insights=require('../static/insights.js');
test('regra RT166 por data',()=>{assert.equal(p.commissionDivisor({id:'rt166',commission_divisor:11},'2026-11-12'),11);assert.equal(p.commissionDivisor({id:'rt166',commission_divisor:11},'2026-11-13'),33);assert.equal(p.commissionDivisor({id:'outro',commission_divisor:null},'2026-11-13'),null);assert.equal(p.commissionFormula(33),'÷ 11 ÷ 3');});
test('formatos monetarios',()=>{for(const [raw,cents]of [['123.45',12345],['123,45',12345],['1.234,56',123456],['1.234',123400],['0',0],['',0],['-1',null],['1,234',null],['abc',null]])assert.equal(p.moneyCents(raw),cents,raw);});
test('renda fixa por nome normalizado',()=>{for(const source of ['Felhen','felhen',' FELHEN '])assert.equal(p.isFixedIncome(source),true);assert.equal(p.isFixedIncome('Empresa freelance'),false);});
test('projecao separada do recebido',()=>{const s={goal_start:'2026-10-08',deadline:'2026-12-31',date:'2026-11-20',month:'2026-11',monthly_target_cents:50000,goal_cents:3000000,ledger:[{status:'received',source:'Freela',received_on:'2026-11-20',amount_cents:10000},{status:'pending',source:'Freela',due_on:'2026-11-21',amount_cents:20000},{status:'received',source:' FELHEN ',received_on:'2026-11-20',amount_cents:50000}]};const r=p.recalculate(s);assert.equal(r.received_cents,60000);assert.equal(r.mapped_cents,80000);assert.equal(r.monthly_received_cents,10000);assert.equal(r.monthly_pending_cents,20000);});
test('mes vazio com zero',()=>{const s={goal_start:'2026-10-08',deadline:'2026-12-31',date:'2026-11-20',month:'2026-11',ledger:[],schedule:[],workplaces:[],goal_cents:3000000};const r=insights.analyze(s);assert.equal(r.closing.month,'2026-10');assert.equal(r.closing.freelance_cents,0);});

test('agenda resolvida financeiramente nao pede novo registro nem cancelamento do recebido',()=>{
 const schedule=['received','pending','cancelled','scheduled'].map((status,i)=>({id:'agenda-'+i,state:'confirmed',entry_id:'entry-'+i,date:'2026-11-01'}));
 const ledger=['received','pending','cancelled','scheduled'].map((status,i)=>({id:'entry-'+i,status,amount_cents:10000}));
 const before=JSON.stringify({schedule,ledger});
 assert.deepEqual(schedule.filter(j=>p.agendaNeedsAction(j,ledger)).map(j=>j.id),['agenda-3']);
 assert.equal(p.agendaNeedsAction({state:'confirmed',entry_id:'missing'},ledger),true);
 assert.equal(p.agendaNeedsAction({state:'cancelled'},ledger),false);
 assert.equal(JSON.stringify({schedule,ledger}),before);
});
test('salario e projetos ficam somente no geral, inclusive NetEasy legado',()=>{
 const s={goal_start:'2026-10-08',deadline:'2026-12-31',date:'2026-12-05',month:'2026-12',monthly_target_cents:50000,goal_cents:3000000,ledger:[
  {id:'legacy',source:'NetEasy',amount_cents:15000,status:'pending',due_on:'2026-12-04',created_at:'fixture'},
  {id:'project',source:'Cliente fictício',income_category:'project',amount_cents:15000,status:'pending',due_on:'2026-12-31',created_at:'fixture'},
  {id:'salary',source:'Empresa fictícia',income_category:'salary',amount_cents:50000,status:'pending',due_on:'2026-12-10',created_at:'fixture'},
  {id:'freela',source:'Freela fictício',income_category:'freelance',amount_cents:8000,status:'pending',due_on:'2026-12-10',created_at:'fixture'}],workplaces:[],schedule:[]};
 const before=JSON.stringify(s),r=p.recalculate(s);assert.equal(r.monthly_pending_cents,8000);assert.equal(r.pending_cents,88000);assert.equal(r.monthly_gap_cents,42000);
 assert.equal(p.report(s,{income_category:'project'}).totals.mapped_cents,30000);
 assert.equal(p.report(s,{income_category:'salary'}).totals.mapped_cents,50000);
 assert.equal(p.report(s,{income_category:'freelance'}).totals.mapped_cents,8000);
 assert.equal(JSON.stringify(s),before);
 s.ledger=s.ledger.slice(0,2);assert.equal(p.recalculate(s).monthly_pending_cents,0);assert.equal(p.recalculate(s).mapped_cents,30000);
 s.ledger[0]={...s.ledger[0],status:'received',received_on:'2026-12-05'};assert.equal(p.recalculate(s).monthly_received_cents,0);assert.equal(p.recalculate(s).received_cents,15000);
});
test('analises de freelance nao incluem salario nem projetos nas medias e conquistas',()=>{
 const s={goal_start:'2026-10-08',deadline:'2026-12-31',date:'2026-12-05',month:'2026-12',month_end:'2026-12-31',goal_cents:3000000,monthly_goals:{'2026-11':50000},monthly_target_cents:50000,ledger:[
  {source:'Cliente fictício',income_category:'project',amount_cents:90000,status:'received',received_on:'2026-11-15',work_on:'2026-11-14',label:'Projeto fictício'},
  {source:'Restaurante fictício',income_category:'freelance',amount_cents:10000,status:'received',received_on:'2026-11-16',work_on:'2026-11-15',label:'Turno fictício'}],workplaces:[],schedule:[]};
 const a=insights.analyze(s);assert.equal(a.average_cents,10000);assert.equal(a.closing.freelance_cents,10000);assert.equal(insights.achievements(s,a).first_month,null);
});
test('frase do Inicio: turno so com trabalho por hora no dia ou turno aberto (issue #45)',()=>{
 const base={date:'2026-12-10',deadline:'2026-12-31',month:'2026-12',month_end:'2026-12-31',goal_cents:3000000,received_cents:100000,monthly_target_cents:500000,monthly_received_cents:150000,owner:'Pessoa fictícia',
  workplaces:[{id:'fixo',mode:'fixed',amount_cents:15000},{id:'hora',mode:'hourly',amount_cents:3000}],schedule:[],active_shift:null};
 const ctx=s=>insights.phrase(s,{closing:{total_cents:0},average_cents:0}).context;
 const job=(workplace_id,extra={})=>({id:workplace_id,date:'2026-12-10',state:'confirmed',workplace_id,...extra});
 assert.notEqual(ctx({...base,schedule:[job('fixo')]}),'shift');
 assert.equal(ctx({...base,schedule:[job('hora')]}),'shift');
 assert.notEqual(ctx({...base,schedule:[job('hora',{pay_mode:'fixed'})]}),'shift');
 assert.equal(ctx({...base,schedule:[job('fixo')],active_shift:{id:'t'}}),'shift');
});
