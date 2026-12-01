const test=require('node:test'),assert=require('node:assert/strict');
const m=require('../static/monthly.js');
test('novembro pode ser encerrado pelo usuario e dezembro criado separadamente',()=>{
 const s={month:'2026-11',monthly_goals:{'2026-11':40000},monthly_available_months:['2026-11','2026-12'],monthly_cycles:[{month:'2026-11',can_close:true,closed:null}]};
 const result=m.monthlyActions(s);assert.deepEqual(result.create,['2026-12']);assert.equal(result.close[0].month,'2026-11');assert.equal(s.monthly_cycles[0].closed,null);
 assert.equal(m.monthlyShortName('2026-12'),'dezembro');
});
test('apos a virada mantem novembro aberto para encerramento e dezembro disponivel',()=>{
 const s={month:'2026-12',monthly_goals:{'2026-11':40000},monthly_available_months:['2026-12'],monthly_cycles:[{month:'2026-11',can_close:true,closed:null}]};
 assert.deepEqual(m.monthlyActions(s).create,['2026-12']);assert.equal(m.monthlyActions(s).close.length,1);
 s.monthly_goals['2026-12']=50000;s.monthly_cycles[0].closed={outcome:'not_reached'};
 assert.deepEqual(m.monthlyActions(s),{create:[],close:[]});
});
