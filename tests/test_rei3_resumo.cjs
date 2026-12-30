/* Rei 3 (3.16.0), fatia S6: resumo do cartão kind 'workplace' (cadastro pelo Rei, pedido 5) em static/presentation.js,
 * espelho de rei_cadastro.summary (contrato docs/rei3/contratos.md, seções 6.3 e 9.4). Sem navegador e sem rede; só dados
 * fictícios. A paridade com o Python roda quando rei_cadastro.summary devolve texto (a S2 implementa); com o stub da S0 (texto
 * vazio), o teste de paridade é pulado e diz por quê.
 */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {spawnSync}=require('node:child_process'),path=require('node:path');
const p=require('../static/presentation.js');
const ROOT=path.join(__dirname,'..');

// Casos e textos esperados (os do plano, seção 2.4, e os de borda). As chaves são as do contrato, seção 7.4.
const CASES=[
 [{kind:'workplace',category:'freelance',name:'Bar Exemplo Centro',mode:'hourly',amount:'80.00',payment_days:15,pay_day:null},
  'Cadastro novo · Freelance · Bar Exemplo Centro · Por hora: R$ 80,00/h · prazo habitual: 15 dias depois do trabalho. Nenhum valor é lançado.'],
 [{kind:'workplace',category:'freelance',name:'Padaria Nova',mode:'fixed',amount:'40.00',payment_days:null,pay_day:null},
  'Cadastro novo · Freelance · Padaria Nova · Valor fixo por trabalho: R$ 40,00. Nenhum valor é lançado.'],
 [{kind:'workplace',category:'freelance',name:'Café Exemplo',mode:'fixed',amount:'0.00',payment_days:0,pay_day:null},
  'Cadastro novo · Freelance · Café Exemplo · Valor fixo por trabalho: varia a cada trabalho · prazo habitual: paga no dia do trabalho. Nenhum valor é lançado.'],
 [{kind:'workplace',category:'project',name:'Cliente Exemplo',mode:'fixed',amount:'1500.00',payment_days:1,pay_day:null},
  'Cadastro novo · Projeto · Cliente Exemplo · Valor fixo por entrega: R$ 1.500,00 · prazo habitual: 1 dia depois do trabalho. Nenhum valor é lançado.'],
 [{kind:'workplace',category:'project',name:'Projeto Exemplo',mode:'hourly',amount:'120.00',payment_days:365,pay_day:null},
  'Cadastro novo · Projeto · Projeto Exemplo · Por hora: R$ 120,00/h · prazo habitual: 365 dias depois do trabalho. Nenhum valor é lançado.'],
 [{kind:'workplace',category:'salary',name:'Empresa Exemplo',mode:null,amount:'3000.00',payment_days:null,pay_day:5},
  'Cadastro novo · Salário · Empresa Exemplo · R$ 3.000,00 por mês · costuma cair no dia 5. Nenhum valor é lançado.'],
 [{kind:'workplace',category:'salary',name:'Empresa Exemplo',mode:null,amount:'0.00',payment_days:null,pay_day:null},
  'Cadastro novo · Salário · Empresa Exemplo · valor varia a cada mês · dia do pagamento varia. Nenhum valor é lançado.']
];

test('resumo do cartão de cadastro: textos do plano, forma igual a clients.pay_label, prazo e dia só quando informados',()=>{
 for(const [payload,expected] of CASES)assert.equal(p.workplaceCardSummary(payload),expected,JSON.stringify(payload));
});

test('resumo do cartão de cadastro: prazo fora de 0 a 365 e dia fora de 1 a 31 não aparecem; nome vazio é conferido',()=>{
 assert.equal(p.workplaceCardSummary({category:'freelance',name:'Bar Exemplo',mode:'hourly',amount:'80.00',payment_days:366}),'Cadastro novo · Freelance · Bar Exemplo · Por hora: R$ 80,00/h. Nenhum valor é lançado.');
 assert.equal(p.workplaceCardSummary({category:'freelance',name:'Bar Exemplo',mode:'hourly',amount:'80.00',payment_days:-1}),'Cadastro novo · Freelance · Bar Exemplo · Por hora: R$ 80,00/h. Nenhum valor é lançado.');
 assert.equal(p.workplaceCardSummary({category:'salary',name:'Empresa Exemplo',amount:'3000.00',pay_day:32}),'Cadastro novo · Salário · Empresa Exemplo · R$ 3.000,00 por mês · dia do pagamento varia. Nenhum valor é lançado.');
 assert.equal(p.workplaceCardSummary({category:'freelance',name:'  ',mode:'fixed',amount:'10.00'}),'Cadastro novo · Freelance · nome a conferir · Valor fixo por trabalho: R$ 10,00. Nenhum valor é lançado.');
 assert.equal(p.workplaceCardSummary(null),'Cadastro novo · Freelance · nome a conferir · Valor fixo por trabalho: varia a cada trabalho. Nenhum valor é lançado.');
});

test('resumo do cartão de cadastro: sem "~", sem "≈" e sem flexão de gênero dirigida',()=>{
 for(const [payload] of CASES){const text=p.workplaceCardSummary(payload);assert.equal(/[~≈]/.test(text),false,text);assert.equal(/\b(obrigad[oa]|bem-vind[oa]|pront[oa]|sozinh[oa])\b/i.test(text),false,text);}
});

test('paridade com rei_cadastro.summary (Python)',t=>{
 const script='import json,sys\nimport rei_cadastro\ncases=json.load(sys.stdin)\nprint(json.dumps([rei_cadastro.summary(c) for c in cases],ensure_ascii=False))';
 const run=spawnSync('python3',['-c',script],{cwd:ROOT,input:JSON.stringify(CASES.map(c=>c[0])),encoding:'utf8'});
 assert.equal(run.status,0,run.stderr);
 const python=JSON.parse(run.stdout);
 if(python.every(text=>text===''))return t.skip('rei_cadastro.summary ainda é o stub da S0 (texto vazio): paridade conferida depois da integração da S2');
 assert.deepEqual(python,CASES.map(([payload])=>p.workplaceCardSummary(payload)));
});
