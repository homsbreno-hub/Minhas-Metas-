/* Shared synthetic fixture and read-only server for the optional browser checks.
 * Synthetic data only; no production connection, credentials or mutations: every
 * non-GET request is counted in writes() and answered with 405, except the day opening
 * (POST /api/day-open), which every load asks for and which is counted in dayOpenings(), and the query of
 * "Meus trabalhos e ganhos" (POST /api/earnings, read only), answered with the report of the initial filters, and the
 * check of today's payments (POST /api/rei-payday, Rei 3), counted in paydayRequests() and answered "nothing created" unless
 * setPayday(fn) gives another answer (fn(body,state) returns the JSON).
 * The data is deliberately heavy: long company names, three pending receipts, an
 * assistant proposal, a "possible" agenda entry, past months and a 5-digit value. */
const {spawnSync,execFileSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),http=require('node:http');
const root=path.resolve(__dirname,'../..');
const LONG_PLACE='Evento Exemplo Com Nome Bem Comprido Ltda';
const FIXTURE_DATE='2026-12-12';
const PYTHON=`
import json,tempfile
from pathlib import Path
from unittest.mock import patch
import domain
from domain import Store
LONG='${LONG_PLACE}'
c=json.loads(Path('config.example.json').read_text())
c.update(owner='Pessoa de teste',seed=[],schedule=[],monthly_goals={'2026-10':300000,'2026-11':400000,'2026-12':300000})
with tempfile.TemporaryDirectory() as d, patch('domain.today',return_value='${FIXTURE_DATE}'):
 s=Store(d,c)
 s.add_workplace({'name':'Bar Exemplo','mode':'hourly','amount':'25,00'})
 s.add_workplace({'name':LONG,'mode':'fixed','amount':'300,00'})
 rows=[('payment','salary','Empresa Exemplo','8500,00','2026-10-05',None),('payment','salary','Empresa Exemplo','8500,00','2026-11-05',None),('payment','salary','Empresa Exemplo','8500,00','2026-12-05',None),
  ('payment','project','Projeto Exemplo','2400,00','2026-11-20',None),('payment','project','Projeto Exemplo','12450,00','2026-12-03',None),('pending','project','Projeto Exemplo','1800,00','2026-12-20',None),
  ('payment','freelance','Bar Exemplo','640,00','2026-10-18','2026-10-17'),('payment','freelance','Bar Exemplo','910,00','2026-11-22','2026-11-21'),('payment','freelance','Bar Exemplo','455,50','2026-12-06','2026-12-05'),
  ('pending','freelance',LONG,'380,00','2026-12-10','2026-12-08'),('pending','freelance','Bar Exemplo','275,00','2026-12-11','2026-12-09'),
  ('scheduled','freelance',LONG,'450,00','2026-12-22','2026-12-19'),('scheduled','salary','Empresa Exemplo','8500,00','2027-01-05',None)]
 for kind,cat,src,amount,date,work in rows:
  p=dict(kind=kind,income_category=cat,source=src,label='Registro ficticio de teste',amounts=[amount],date=date)
  if work:p['work_date']=work
  s.apply(s.proposal(p))
 places={w['name']:w['id'] for w in s.snapshot()['workplaces']}
 s.command({'entity':'agenda','action':'create','request_key':'a1','state':'confirmed','workplace_id':places['Bar Exemplo'],'date':'2026-12-13','start_time':'18:00'})
 s.command({'entity':'agenda','action':'create','request_key':'a2','state':'possible','date':'2026-12-20'})
 s.command({'entity':'agenda','action':'create','request_key':'a3','state':'confirmed','workplace_id':places[LONG],'date':'2026-12-27','amount':'300','payment_date':'2026-12-30'})
 s.message('user','Recebi 455,50 do Bar Exemplo no sabado');s.message('assistant','Confira os dados do lancamento antes de confirmar. Nada foi gravado ainda.')
 pid=s.proposal(dict(kind='pending',income_category='freelance',source='Bar Exemplo',label='Turno de sexta',amounts=['320,00'],date='2026-12-15',work_date='2026-12-11'));s.message('assistant','Confira os dados do lancamento.',proposal_id=pid,request_key='proposal:'+pid)
 data=s.snapshot('${FIXTURE_DATE}');data.update(ai_available=False,ai_connected=False,ai_backend='rules',ai_status='offline')
 # Consulta de "Meus trabalhos e ganhos" (issue #29) com os filtros iniciais da tela, em horário fixo: é uma leitura.
 earnings=s.earnings_report({},'${FIXTURE_DATE}');earnings['generated_at']='${FIXTURE_DATE}T15:00-03:00'
 print(json.dumps({'state':data,'earnings':earnings}))
`;
let earningsReport=null;
function buildState(){
 const generated=spawnSync('python3',['-c',PYTHON],{cwd:root,encoding:'utf8'});
 if(generated.status!==0)throw Error('fixture: '+generated.stderr);
 const {state,earnings}=JSON.parse(generated.stdout);earningsReport=earnings;
 for(const message of state.messages||[])message.created_at=FIXTURE_DATE+'T10:00:00-03:00'; // fixed time: reproducible screenshots
 // Rei 2: the real snapshot carries generated_at (ReiSync ignores a state that is not newer). Fixed here; the server below stamps
 // every answer with a newer one, so a test that changes `state` and calls refresh() sees it, as with the real server.
 if(typeof state.generated_at==='string')state.generated_at=FIXTURE_DATE+'T10:00:00.000000-03:00';
 return state;
}
/* ref: when set, EVERY file of static/ is served from that git ref (unchanged files are
 * identical anyway), so a baseline run really is the old interface, whatever files changed. */
function startServer(state,ref){
 let writes=0;const fromRef=new Map();
 const read=name=>{
  if(!ref){const file=path.join(root,'static',name);return file.startsWith(path.join(root,'static')+path.sep)&&fs.existsSync(file)&&fs.statSync(file).isFile()?fs.readFileSync(file):null;}
  if(!/^[\w.-]+$/.test(name))return null;
  if(!fromRef.has(name)){let body=null;try{body=execFileSync('git',['show',`${ref}:static/${name}`],{cwd:root,stdio:['ignore','pipe','ignore'],maxBuffer:64*1024*1024});}catch{}fromRef.set(name,body);}
  return fromRef.get(name);
 };
 let dayOpenings=0,openingFirst=false,earningsQueries=0,paydayRequests=[],paydayAnswer=null;
 let answers=0;const stamped=s=>typeof s.generated_at==='string'?{...s,generated_at:FIXTURE_DATE+'T10:00:01.'+String(++answers).padStart(6,'0')+'-03:00'}:s;
 const server=http.createServer((req,res)=>{
  // A abertura do dia é pedida a cada carregamento do painel: não é um lançamento. O servidor de mentira diz que não é o
  // primeiro acesso, a não ser enquanto setOpeningFirst(true) vale (caso que testa a abertura). Qualquer outro envio continua contando como escrita.
  if(req.method==='POST'&&req.url.split('?')[0]==='/api/day-open'){dayOpenings++;res.setHeader('Content-Type','application/json');res.end(JSON.stringify(openingFirst?{ok:true,first:true,greeting:'Bom dia, Pessoa de teste!',text:'Bom dia, Pessoa de teste!\nVamos fazer algum registro hoje ou veio só conferir?',options:[]}:{ok:true,first:false}));return;}
  // "Meus trabalhos e ganhos" consulta por POST, mas só lê: responde a consulta pronta da base fictícia, sem contar como escrita.
  // Rei 3 (P6): o pedido dos pagamentos do dia. Sem setPayday, responde que nada foi criado (o servidor de leitura não grava).
  if(req.method==='POST'&&req.url.split('?')[0]==='/api/rei-payday'){let raw='';req.on('data',chunk=>{raw+=chunk;});req.on('end',()=>{let body=null;try{body=JSON.parse(raw);}catch{}paydayRequests.push(body);
   res.setHeader('Content-Type','application/json');res.end(JSON.stringify(paydayAnswer?paydayAnswer(body,state):{created:false,state:stamped(state)}));});return;}
  if(req.method==='POST'&&req.url.split('?')[0]==='/api/earnings'&&earningsReport){earningsQueries++;res.setHeader('Content-Type','application/json');res.end(JSON.stringify(earningsReport));return;}
  if(req.method!=='GET'){writes++;res.writeHead(405);res.end();return;}
  if(req.url.startsWith('/api/history')){res.setHeader('Content-Type','application/json');res.end(JSON.stringify({mensagens:[]}));return;}
  if(req.url.startsWith('/api/')){res.setHeader('Content-Type','application/json');res.end(JSON.stringify(stamped(state)));return;}
  const name=decodeURIComponent(req.url.split('?')[0]).replace(/^\//,'')||'index.html';
  let body=read(name);
  if(!body){res.writeHead(404);res.end();return;}
  // Same injection the owner's hosted page receives (cloud_app.py).
  if(name==='index.html')body=body.toString().replace('</head>','<link rel="stylesheet" href="/cloud.css"><script src="/cloud.js" defer></script></head>');
  res.setHeader('Content-Type',({'.html':'text/html','.js':'text/javascript','.css':'text/css','.png':'image/png'})[path.extname(name)]||'application/octet-stream');res.end(body);
 });
 return new Promise(resolve=>server.listen(0,'127.0.0.1',()=>resolve({origin:`http://127.0.0.1:${server.address().port}`,stamped,writes:()=>writes,dayOpenings:()=>dayOpenings,earningsQueries:()=>earningsQueries,paydayRequests:()=>paydayRequests.slice(),setPayday:fn=>{paydayAnswer=typeof fn==='function'?fn:null;},setOpeningFirst:value=>{openingFirst=!!value;},close:()=>server.close()})));
}
module.exports={root,LONG_PLACE,FIXTURE_DATE,buildState,startServer};
