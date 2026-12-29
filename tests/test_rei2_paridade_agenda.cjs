/* Rei 2 (3.15.0), fatia S3: o lembrete "turno que faltou lançar" do bom dia usa rei_initiatives.agenda_needs_action, porte
 * em Python de MetaPresentation.agendaNeedsAction (static/presentation.js). Os mesmos casos rodam nos dois lados e o
 * resultado tem de ser igual, caso a caso. Dados fictícios. */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {spawnSync}=require('node:child_process');
const path=require('node:path');
const p=require('../static/presentation.js');

const ROOT=path.resolve(__dirname,'..');
const places=[
 {id:'lua',name:'Clínica Lua',mode:'hourly',amount_cents:8000,category:'freelance'},
 {id:'sol',name:'Clínica Sol',mode:'fixed',amount_cents:25000,category:'freelance'},
 {id:'proj',name:'Agência Exemplo',mode:'fixed',amount_cents:50000,category:'project'},
 {id:'semtipo',name:'Bar  Exemplo',mode:'fixed',amount_cents:0}
];
const statuses=['scheduled','pending','received','cancelled'];
const ledger=statuses.map(status=>({id:'e-'+status,status,amount_cents:10000,source:'Clínica Sol'}));

// Todas as combinações que mudam a regra: estado da agenda, lançamento ligado (ou nenhum, ou sumido), forma gravada no trabalho,
// cliente por id, por nome (com acento, caixa e espaços diferentes) ou desconhecido.
function cases(){
 const out=[];let n=0;
 const jobStates=['possible','confirmed','worked','cancelled',undefined];
 const entries=[null,'','e-missing',...statuses.map(s=>'e-'+s)];
 const payModes=[undefined,null,'hourly','fixed'];
 const where=[{workplace_id:'lua'},{workplace_id:'sol'},{workplace_id:'proj'},{workplace_id:'semtipo'},{workplace_id:'sumido'},
  {workplace_id:null,place:'clinica sol'},{workplace_id:null,place:' CLÍNICA   Lua '},{place:'bar exemplo'},{place:'Outro Lugar'},{}];
 for(const state of jobStates)for(const entry_id of entries)for(const pay_mode of payModes)for(const w of where){
  const job={id:'ag-'+(n++),date:'2026-12-20',...w};
  if(state!==undefined)job.state=state;
  if(entry_id!==null)job.entry_id=entry_id;
  if(pay_mode!==undefined)job.pay_mode=pay_mode;
  out.push(job);
 }
 return out;
}

function python(jobs,workplaces){
 const code='import json,sys\nimport rei_initiatives as r\nd=json.load(sys.stdin)\n'+
  'print(json.dumps([r.agenda_needs_action(j,d["ledger"],d["workplaces"]) for j in d["jobs"]]))';
 const run=spawnSync('python3',['-c',code],{cwd:ROOT,input:JSON.stringify({jobs,ledger,workplaces}),encoding:'utf8'});
 assert.equal(run.status,0,run.stderr);
 return JSON.parse(run.stdout);
}

test('agenda_needs_action em Python é igual a agendaNeedsAction em JS, caso a caso',()=>{
 const jobs=cases();
 for(const workplaces of [places,[],undefined]){
  const js=jobs.map(job=>p.agendaNeedsAction(job,ledger,workplaces));
  const py=python(jobs,workplaces===undefined?null:workplaces);
  assert.equal(py.length,js.length);
  const diff=jobs.filter((job,i)=>py[i]!==js[i]).map(job=>JSON.stringify(job));
  assert.deepEqual(diff,[],'divergências');
  // Os dois lados passam por true e por false: o teste não é trivial.
  assert.ok(js.includes(true)&&js.includes(false));
 }
});

test('os casos que importam ao lembrete têm o resultado esperado nos dois lados',()=>{
 const named=[
  [{id:'a',state:'confirmed',workplace_id:'lua',pay_mode:'hourly'},true],             // por hora sem lançamento: falta o turno
  [{id:'b',state:'confirmed',workplace_id:'sol',pay_mode:'fixed',entry_id:'e-scheduled'},false], // valor fixo de freelance: espera o recebimento
  [{id:'c',state:'confirmed',workplace_id:'proj',pay_mode:'fixed',entry_id:'e-scheduled'},true], // projeto de valor fixo agendado: falta registrar
  [{id:'d',state:'possible',workplace_id:'lua'},true],
  [{id:'e',state:'worked',workplace_id:'lua'},false],
  [{id:'f',state:'confirmed',workplace_id:'lua',entry_id:'e-received'},false],
  [{id:'g',state:'confirmed',workplace_id:'lua',entry_id:'e-missing'},true]
 ];
 const py=python(named.map(([job])=>job),places);
 named.forEach(([job,expected],i)=>{
  assert.equal(p.agendaNeedsAction(job,ledger,places),expected,job.id+' (JS)');
  assert.equal(py[i],expected,job.id+' (Python)');
 });
});
