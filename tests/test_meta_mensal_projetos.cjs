// #91, fatia A (3.11.0): projetos na meta do mês a partir do mês avaliado 2027-01, no navegador. Dados fictícios.
const test=require('node:test'),assert=require('node:assert/strict');
const p=require('../static/presentation.js');global.MetaPresentation=p;const insights=require('../static/insights.js');

const row=(id,income_category,status,amount_cents,dates)=>({id,source:'Fonte '+id,label:'Exemplo '+id,status,amount_cents,received_on:null,due_on:null,work_on:null,received_date_exact:true,income_category,created_at:'2026-11-01T00:00:00',...dates});
const ledger=[
 row('f-nov','freelance','received',90000,{received_on:'2026-11-20',work_on:'2026-11-19'}),
 row('f-dez','freelance','received',10000,{received_on:'2026-12-31',work_on:'2026-12-30'}),
 row('p-dez','project','received',20000,{received_on:'2026-12-31',work_on:'2026-12-29'}),
 row('p-jan','project','received',30000,{received_on:'2027-01-01',work_on:'2026-12-28'}),   // trabalho de dez, recebido em jan
 row('p-remarcado','project','scheduled',50000,{due_on:'2027-01-10'}),                       // due_on de dez remarcado para jan
 row('s-jan','salary','received',800000,{received_on:'2027-01-01'}),
];
const state=date=>({date,month:date.slice(0,7),month_end:date.slice(0,7)==='2026-12'?'2026-12-31':'2027-01-31',goal_start:'2026-11-01',deadline:'2027-02-28',
 goal_cents:3000000,gap_cents:1000000,monthly_target_cents:100000,monthly_goals:{'2026-12':15000,'2027-01':25000},ledger,schedule:[],workplaces:[]});

test('corte unico e regra igual a do servidor nas bordas',()=>{
 assert.equal(p.PROJETOS_NA_META_DO_MES_DESDE,'2027-01');
 assert.equal(p.countsInMonthly('project','2026-12'),false);assert.equal(p.countsInMonthly('project','2026-12-31'),false);
 assert.equal(p.countsInMonthly('project','2027-01'),true);assert.equal(p.countsInMonthly('project','2027-01-01'),true);
 for(const m of ['2026-12','2027-01'])assert.equal(p.countsInMonthly('salary',m),false),assert.equal(p.countsInMonthly('freelance',m),true);
});

test('recalculate: dez so freelance, jan com projetos pelo mes de cada valor',()=>{
 const dez=p.recalculate(state('2026-12-31'));
 assert.deepEqual([dez.monthly_received_cents,dez.monthly_pending_cents,dez.monthly_gap_cents],[10000,0,90000]);
 const jan=p.recalculate(state('2027-01-02'));
 // 300 (projeto de dez recebido em jan) + 500 programado remarcado; o salário fica fora.
 assert.deepEqual([jan.monthly_received_cents,jan.monthly_pending_cents,jan.monthly_gap_cents],[30000,50000,20000]);
});

test('analises: fechamento de dez em jan so freelance; media, turnos e recorde nao mudam',()=>{
 const jan=insights.analyze(state('2027-01-02'));
 assert.equal(jan.closing.month,'2026-12');
 assert.equal(jan.closing.freelance_cents,10000);
 // worked (média por trabalho e turnos que faltam) continua só com freelance (sem mudança nesta fatia).
 assert.deepEqual(jan.worked.map(r=>r.id).sort(),['f-dez','f-nov']);
 assert.equal(jan.average_cents,50000);
 const fev=insights.analyze({...state('2027-02-02'),month:'2027-02',month_end:'2027-02-28'});
 assert.equal(fev.closing.freelance_cents,30000);  // fechamento de jan: o projeto recebido em jan conta
 // Mês batido pela regra do mês; recorde só com freelance.
 const awards=insights.achievements({...state('2027-02-02'),month:'2027-02',received_cents:0},fev);
 assert.equal(awards.first_month.month,'2027-01');   // dez: 100 < 150; jan: 300 >= 250 (projeto conta)
 assert.equal(awards.month_record,null);              // freelance: nov 900 > dez 100 > jan 0
});

test('textos datados: antes do corte os de sempre; a partir dele, projetos e freelances',()=>{
 assert.equal(p.monthlyScope('2026-12').title,'Meta de freelance');
 assert.equal(p.monthlyScope('2026-12').amount,'Meta de freelances (R$)');
 assert.equal(p.monthlyScope('2027-01').title,'Meta do mês (projetos e freelances)');
 assert.equal(p.monthlyScope('2027-01').what,'projetos e freelances');
 assert.match(p.monthlyScope('2027-01').general,/^Salário entra apenas/);
 assert.equal(p.monthlyRangeScope(['2026-11','2026-12']).counts,'Só freelances contam na meta mensal.');
 assert.equal(p.monthlyRangeScope(['2027-01','2027-02']).counts,'Projetos e freelances contam na meta do mês.');
 assert.match(p.monthlyRangeScope(['2026-12','2027-01']).counts,/^Até dezembro de 2026, só freelances/);
});
