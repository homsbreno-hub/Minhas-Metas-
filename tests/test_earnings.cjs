/* Meus trabalhos e ganhos (issue #29): sugestão de data pelo acordo, rótulos de tempo e de média e a legenda dos filtros.
 * A legenda da tela e a da planilha saem dos mesmos rótulos do servidor: conferido rodando a consulta em Python. */
const test=require('node:test');
const assert=require('node:assert/strict');
const {spawnSync}=require('node:child_process');
const path=require('node:path');
const P=require('../static/presentation.js');

test('a data prevista sugerida é o dia do trabalho mais o prazo do acordo',()=>{
 assert.equal(P.agreementDueDate('2026-12-20',15),'2027-01-04');
 assert.equal(P.agreementDueDate('2026-02-20',10),'2026-03-02');
 assert.equal(P.agreementDueDate('2028-02-28',1),'2028-02-29');
 assert.equal(P.agreementDueDate('2026-12-20',0),'2026-12-20');
 for(const days of [null,undefined,-1,366,1.5,'15'])assert.equal(P.agreementDueDate('2026-12-20',days),null,String(days));
 assert.equal(P.agreementDueDate('',15),null);
 assert.equal(P.agreementDueDate('20/12/2026',15),null);
});

test('rótulos do acordo, da duração e da média por hora',()=>{
 assert.equal(P.agreementLabel(15),'Paga 15 dias depois do trabalho');
 assert.equal(P.agreementLabel(1),'Paga 1 dia depois do trabalho');
 assert.equal(P.agreementLabel(0),'Paga no dia do trabalho');
 assert.equal(P.agreementLabel(null),'Prazo habitual não informado');
 assert.equal(P.durationLabel(210),'3h30');
 assert.equal(P.durationLabel(null),'Tempo não informado');
 assert.equal(P.durationLabel(0),'Tempo não informado');
 assert.equal(P.hourlyRateLabel(3636),'R$ 36,36/h');
 assert.equal(P.hourlyRateLabel(123456),'R$ 1.234,56/h');
 assert.equal(P.hourlyRateLabel(null),'Sem base');
});

test('a legenda da tela é a mesma da planilha, para cada combinação de filtros',()=>{
 const code=`
import json,tempfile,copy
from domain import Store
import earnings
c=json.loads(open('config.example.json').read());c.update(owner='Pessoa',seed=[],schedule=[])
with tempfile.TemporaryDirectory() as d:
 s=Store(d,c)
 s.add_workplace({'name':'Bar Exemplo','mode':'hourly','amount':'30'})
 s.apply(s.proposal(dict(kind='payment',income_category='freelance',source='Bar Exemplo',label='x',amounts=['10'],date='2026-12-05',work_date='2026-12-05',service='Garçom')))
 out=[]
 for f in ({},{'period':'previous','source':'Bar Exemplo','status':'received','basis':'work'},{'period':'all','service':earnings.NO_SERVICE,'income_category':'project'},{'period':'range','from':'2026-12-01','to':'2026-12-10','service':'Garçom'},{'include_undated':False},{'period':'all','include_undated':False}):
  r=s.earnings_report(f,'2026-12-20');out.append([r,earnings.caption(r)])
 print(json.dumps(out))`;
 const run=spawnSync('python3',['-c',code],{cwd:path.resolve(__dirname,'..'),encoding:'utf8'});
 assert.equal(run.status,0,run.stderr);
 const cases=JSON.parse(run.stdout);
 assert.equal(cases.length,6);
 for(const [report,caption] of cases)assert.equal(P.earningsCaption(report),caption);
 assert.equal(cases[0][1],'Dezembro de 2026 · Todos os clientes · Todos os serviços e projetos · Todas as situações · Todos os tipos de renda · Recebimento ou previsão');
 assert.equal(cases[2][1],'Todo o histórico · Todos os clientes · Sem classificação · Todas as situações · Projeto · Recebimento ou previsão');
 // Sem os valores sem data exata, a legenda diz isso; em "Todo o histórico" a opção não muda nada e não aparece.
 assert.equal(cases[4][1],'Dezembro de 2026 · Todos os clientes · Todos os serviços e projetos · Todas as situações · Todos os tipos de renda · Recebimento ou previsão · Valores sem data exata fora do total');
 assert.equal(cases[5][1],'Todo o histórico · Todos os clientes · Todos os serviços e projetos · Todas as situações · Todos os tipos de renda · Recebimento ou previsão');
 assert.equal(P.earningsCaption(null),'');
});
