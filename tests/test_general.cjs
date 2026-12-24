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
