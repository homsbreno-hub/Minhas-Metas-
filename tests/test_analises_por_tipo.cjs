// Análises: o recebido do período da meta separado em salário, projeto e freelance (item 19 da limpeza #16).
// Dados fictícios; os valores esperados estão somados à mão nos comentários.
const test=require('node:test'),assert=require('node:assert/strict');
const p=require('../static/presentation.js');global.MetaPresentation=p;const insights=require('../static/insights.js');

const row=(id,source,status,amount_cents,dates,income_category)=>({id,source,label:'Exemplo '+id,status,amount_cents,received_on:null,due_on:null,work_on:null,received_date_exact:true,...dates,...(income_category?{income_category}:{})});
// Período da meta: 01/10 a 31/12/2026, hoje 20/12/2026.
const ledger=[
 row('a','Felhen','received',300000,{received_on:'2026-12-05'}),                       // antigo sem tipo: salário pela regra fixa
 row('b','NetEasy','received',150000,{received_on:'2026-11-10'}),                      // antigo sem tipo: projeto pela regra fixa
 row('c','Projeto Exemplo','received',80000,{received_on:'2026-12-10'},'project'),
 row('d','Empresa Exemplo','received',200000,{received_on:'2026-11-05'},'salary'),     // salário com outro nome de empresa
 row('e','Buffet Exemplo','received',25000,{received_on:'2026-12-12'},'freelance'),
 row('f','Bar Exemplo','received',12000,{received_on:'2026-10-15'}),                   // antigo sem tipo: freelance
 row('g','Bar Exemplo','received',99999,{received_on:'2026-09-30'},'freelance'),       // antes do início: fora
 row('h','Bar Exemplo','received',77777,{received_on:'2026-12-21'},'freelance'),       // depois de hoje: fora
 row('i','Buffet Exemplo','cancelled',5000,{received_on:'2026-12-01'},'freelance'),    // cancelado: fora
 row('j','Projeto Exemplo','pending',40000,{due_on:'2026-12-28'},'project'),           // a receber: fora do recebido
 row('k','Felhen','scheduled',300000,{due_on:'2026-12-30'}),                           // programado: fora do recebido
];
// Recebido no período (como calculations.goal_totals): 3.000 + 1.500 + 800 + 2.000 + 250 + 120 = 7.670,00.
const state={goal_start:'2026-10-01',deadline:'2026-12-31',date:'2026-12-20',month:'2026-12',month_end:'2026-12-31',goal_cents:3000000,
 received_cents:767000,ledger,schedule:[],workplaces:[]};

test('recebido separado por tipo soma o total recebido do período',()=>{
 const byType=insights.analyze(state).received_by_category;
 // Salário 3.000 + 2.000; projeto 1.500 + 800; freelance 250 + 120.
 assert.deepEqual(byType,{salary:500000,project:230000,freelance:37000});
 assert.equal(byType.salary+byType.project+byType.freelance,state.received_cents);
});

test('projeto e salário de outra empresa não entram mais em "Freelances recebidos"',()=>{
 const a=insights.analyze(state),felhen=a.sources.find(s=>s.source==='Felhen').received_cents;
 // Conta antiga de analysis.js: recebido − Felhen = 4.670,00, com projetos e o salário da Empresa Exemplo dentro.
 assert.equal(state.received_cents-felhen,467000);
 assert.equal(a.received_by_category.freelance,37000);
});

test('as fontes e o tipo medem o mesmo período',()=>{
 const a=insights.analyze(state),bySource=a.sources.reduce((n,s)=>n+s.received_cents,0);
 assert.equal(bySource,state.received_cents);
});

test('sem recebidos, os três tipos ficam em zero',()=>{
 assert.deepEqual(insights.analyze({...state,received_cents:0,ledger:[]}).received_by_category,{salary:0,project:0,freelance:0});
});

test('a etiqueta de salário segue o tipo da origem, não o nome Felhen',()=>{
 const a=insights.analyze(state),tag=name=>a.sources.find(s=>s.source===name).is_salary;
 assert.equal(tag('Felhen'),true);          // antigo sem tipo: salário pela regra fixa
 assert.equal(tag('Empresa Exemplo'),true); // salário de outra empresa
 assert.equal(tag('NetEasy'),false);
 assert.equal(tag('Projeto Exemplo'),false);
 assert.equal(tag('Bar Exemplo'),false);
});
