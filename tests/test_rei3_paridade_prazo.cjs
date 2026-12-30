/* Rei 3 (3.16.0), fatia S3: o prazo de costume (sem acordo), o ticket médio e os turnos que faltam do Rei
 * (rei_habits.compute, ticket e turns_remaining) são os mesmos do painel (MetaInsights.analyze em static/insights.js:
 * sources[].payment_days, average_cents e turns_remaining). Retratos gerados com semente fixa rodam nos dois lados e o
 * resultado tem de ser igual, caso a caso. Dados fictícios. */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {spawnSync}=require('node:child_process');
const path=require('node:path');
const p=require('../static/presentation.js');global.MetaPresentation=p;
const insights=require('../static/insights.js');

const ROOT=path.resolve(__dirname,'..');
const SOURCES=['Bar Fictício','Agência Teste','Clínica Sol','Buffet Exemplo','Empresa Beta','NetEasy','Felhen'];
const LABELS=['Exemplo','Primeiro lote de dezembro','PAGAMENTO CONJUNTO','Sábado + domingo','sabado + feriado',null,undefined,'Turno'];
const CATEGORIES=[undefined,'freelance','freelance','freelance','project','salary'];
const STATUSES=['received','received','received','pending','scheduled','cancelled'];

function rng(seed){let s=seed>>>0;return ()=>{s=(s*1664525+1013904223)>>>0;return s/4294967296;};}
const pick=(r,list)=>list[Math.floor(r()*list.length)];
const iso=(base,n)=>insights.addDays(base,n);

function makeState(seed){
 const r=rng(seed),today='2027-01-20',ledger=[];
 const count=1+Math.floor(r()*30);
 for(let n=0;n<count;n++){
  const status=pick(r,STATUSES),work=r()<.1?null:iso(today,Math.floor(r()*60)-50);
  const row={id:`s${seed}-${n}`,source:pick(r,SOURCES),label:pick(r,LABELS),status,amount_cents:pick(r,[100,101,15000,20000,20000,35000,99999]),
   work_on:work,received_on:null,due_on:null,shift_id:r()<.15?'t'+n:null,received_date_exact:r()<.8,created_at:'2027-01-01T10:00:00-03:00'};
  const category=pick(r,CATEGORIES);if(category)row.income_category=category;
  if(status==='received')row.received_on=work&&r()<.85?iso(work,Math.floor(r()*20)-3):iso(today,-Math.floor(r()*40));
  else row.due_on=iso(today,Math.floor(r()*30)-5);
  if(row.label===undefined)delete row.label;
  ledger.push(row);
 }
 return {date:today,month:'2027-01',month_end:'2027-01-31',goal_start:'2026-10-01',deadline:'2027-06-30',goal_cents:3000000,
  gap_cents:Math.floor(r()*3000000),received_cents:0,ledger,schedule:[],workplaces:[{id:'bar',name:'Bar Fictício',mode:'fixed',amount_cents:0,commission_divisor:null,category:'freelance',payment_days:null}]};
}

function python(states){
 const code='import json,sys\nimport rei_habits as h\nd=json.load(sys.stdin)\nout=[]\n'+
  'for s in d:\n  out.append({"ticket":h.ticket(s),"turns":h.turns_remaining(s),"terms":{n:h.compute(s,n)["term_days"] for n in sorted({r["source"] for r in s["ledger"]})}})\n'+
  'print(json.dumps(out))';
 const run=spawnSync('python3',['-c',code],{cwd:ROOT,input:JSON.stringify(states),encoding:'utf8'});
 assert.equal(run.status,0,run.stderr);
 return JSON.parse(run.stdout);
}

test('prazo pelo histórico, ticket e turnos do Rei são os do painel, retrato a retrato',()=>{
 const states=Array.from({length:400},(_,i)=>makeState(i+1));
 const py=python(states);
 let withTerm=0,withTicket=0,roundedUp=0;
 states.forEach((state,i)=>{
  const js=insights.analyze(state);
  assert.equal(py[i].ticket,js.average_cents,`ticket do retrato ${i+1}`);
  assert.equal(py[i].turns,js.turns_remaining,`turnos do retrato ${i+1}`);
  if(js.average_cents!==null)withTicket++;
  for(const [name,days] of Object.entries(py[i].terms)){
   // Origem só com linhas canceladas não aparece no painel: sem prazo nos dois lados.
   const source=js.sources.find(s=>s.source===name)||{payment_days:null,payment_samples:0};
   assert.equal(days,source.payment_days,`prazo de ${name} no retrato ${i+1}`);
   if(days!==null){withTerm++;if(source.payment_samples>1)roundedUp++;}
  }
 });
 // Os casos não são triviais: há prazos, tickets e médias com mais de uma amostra.
 assert.ok(withTerm>50&&withTicket>200&&roundedUp>10,`${withTerm} ${withTicket} ${roundedUp}`);
});

test('casos à mão: 7,5 dias vira 8, data inexata fica de fora e Math.round no ticket',()=>{
 const row=(id,amount_cents,work_on,received_on,exact=true)=>({id,source:'Agência Teste',label:'Exemplo',status:'received',amount_cents,work_on,received_on,due_on:null,shift_id:null,received_date_exact:exact,income_category:'freelance'});
 const state={date:'2027-01-20',month:'2027-01',month_end:'2027-01-31',goal_start:'2026-10-01',deadline:'2027-06-30',goal_cents:3000000,gap_cents:303,received_cents:0,schedule:[],workplaces:[],
  ledger:[row('a',100,'2027-01-01','2027-01-08'),row('b',101,'2027-01-02','2027-01-10'),row('c',100,'2027-01-02','2027-01-19',false)]};
 const js=insights.analyze(state),[py]=python([state]);
 assert.equal(js.sources.find(s=>s.source==='Agência Teste').payment_days,8);
 assert.equal(py.terms['Agência Teste'],8);
 assert.equal(js.average_cents,100);assert.equal(py.ticket,100); // 301/3 = 100,33
 assert.equal(js.turns_remaining,4);assert.equal(py.turns,4);     // 303/100 = 3,03
 state.ledger=state.ledger.slice(0,2);
 const js2=insights.analyze(state),[py2]=python([state]);
 assert.equal(js2.average_cents,101);assert.equal(py2.ticket,101); // 100,5 arredonda para cima nos dois lados
});
