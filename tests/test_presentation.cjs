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
