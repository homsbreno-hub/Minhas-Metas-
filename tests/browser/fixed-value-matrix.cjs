/* Issue #45 no navegador: matriz de estados do trabalho × antes, no dia e depois do dia, e o turno de valor fixo aberto pela agenda
 * na versão anterior (o caso real do dono), encerrado pela tela mantendo valor e data prevista.
 * Sobe o servidor da prévia local (server.py) em 127.0.0.1 com bases temporárias montadas pelo próprio código (domain.Store) com
 * dados fictícios, nas datas de ontem, hoje e amanhã do relógio real. WebKit e Chrome, 390 e 1440 px.
 * Requer Playwright fora do projeto: NODE_PATH=<pasta>/node_modules node tests/browser/fixed-value-matrix.cjs
 */
const {webkit,chromium}=require('playwright');
const {spawn,spawnSync}=require('node:child_process');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');

// Monta a base com o próprio código do servidor. Cada estado é um cliente, para os trabalhos não se misturarem no mesmo local e dia.
const SEED=String.raw`
import json, sys, sqlite3
sys.path.insert(0, 'tests/browser')
sys.path.insert(0, 'tests')
import fixed_clock
fixed_clock.install(sys.argv[3])  # o mesmo relógio fixado do servidor e do navegador
from datetime import date, timedelta
from domain import Store, today
from same_job_answer import answer, legacy_fixed_shift
cfg = json.load(open('config.json'))
store = Store(sys.argv[1], cfg)
day = date.fromisoformat(today())
iso = lambda n: (day + timedelta(days=n)).isoformat()
due = iso(5)
keys = iter(range(1000))
def place(name, mode, amount):
    return store.add_workplace({'name': name, 'mode': mode, 'amount': amount})
def book(place_id, when, amount=None):
    known = {j['id'] for j in store.snapshot()['schedule']}
    store.command({'entity': 'agenda', 'action': 'create', 'request_key': f'agenda-{next(keys)}', 'state': 'confirmed', 'workplace_id': place_id,
                   'date': when, **({'amount': amount, 'payment_date': due} if amount else {})})
    return next(j['id'] for j in store.snapshot()['schedule'] if j['id'] not in known)
jobs = {}
if sys.argv[2] == 'matrix':
    ids = {'fixo com lançamento': place('Fixo Lancado', 'fixed', '250'), 'fixo sem lançamento': place('Fixo Sem', 'fixed', '250'),
           'por hora com lançamento': place('Hora Lancado', 'hourly', '30'), 'por hora sem lançamento': place('Hora Sem', 'hourly', '30'),
           'pago antes': place('Pago Antes', 'fixed', '250'), 'troca de forma': place('Troca Forma', 'fixed', '250')}
    for n, phase in ((-1, 'depois'), (0, 'no dia'), (1, 'antes')):
        for state, pid in ids.items():
            amount = '180' if state == 'por hora com lançamento' else None if state.endswith('sem lançamento') else '250'
            jobs[f'{state}|{phase}'] = book(pid, iso(n), amount)
            if state == 'pago antes':
                entry = next(r for r in store.snapshot()['ledger'] if r['work_on'] == iso(n) and r['source'] == 'Pago Antes')
                store.command({'action': 'receive', 'id': entry['id'], 'revision': entry['revision'], 'date': min(iso(n - 1), iso(0)), 'request_key': f'receber-{next(keys)}'})
    store.edit_workplace({'request_key': 'troca', 'id': ids['troca de forma'], 'mode': 'hourly', 'amount': '20', 'expected': {'mode': 'fixed', 'amount_cents': 25000}})
elif sys.argv[2] == 'samejob':
    # Issue #58: pagamento antecipado de R$ 200 lançado sem agenda para hoje e um turno aberto pelo botão geral no mesmo cliente.
    pid = place('Central Fixa', 'fixed', '250')
    store.apply(store.proposal({'kind': 'payment', 'source': 'Central Fixa', 'workplace_id': pid, 'amounts': ['200'], 'date': iso(0), 'work_date': iso(0),
                                'label': 'Pago antes', 'income_category': 'freelance'}))
    legacy_fixed_shift(store, pid, iso(0), '00:00', 25000)  # turno de valor fixo aberto antes da regra "turno só por hora"
elif sys.argv[2] == 'midnight':
    place('Bar Noite', 'hourly', '30')
elif sys.argv[2] == 'partial':
    # Decisão do dono (25/12): R$ 200 programados pela agenda para ontem; "Já recebi R$ 150" do mesmo trabalho é recebimento parcial.
    pid = place('Buffet Parcial', 'fixed', '200')
    jobs['parcial'] = book(pid, iso(-1), '200')
elif sys.argv[2] == 'several':
    # Dois trabalhos a receber do mesmo cliente ontem (R$ 100 de manhã e R$ 200 à tarde): a pergunta mostra os dois.
    pid = place('Buffet Dois', 'fixed', '100')
    for amount, label in (('100', 'Manhã'), ('200', 'Tarde')):
        answer(store, store.proposal({'kind': 'pending', 'source': 'Buffet Dois', 'workplace_id': pid, 'amounts': [amount], 'date': due, 'work_date': iso(-1),
                                      'label': label, 'income_category': 'freelance'}), same_job=False)
elif sys.argv[2] == 'partial-shift':
    # Conta única do trabalho (bateria 2): RT166 com R$ 80 a receber de ontem, R$ 60 adiantados com "Sim" (60 + 20) e o turno de ontem aberto.
    rt = {'source': 'RT166', 'workplace_id': 'rt166', 'work_date': iso(-1), 'income_category': 'freelance'}
    store.apply(store.proposal({'kind': 'pending', **rt, 'amounts': ['80'], 'date': due, 'label': 'Lançado antes'}))
    answer(store, store.proposal({'kind': 'payment', **rt, 'amounts': ['60'], 'date': iso(0), 'label': 'Adiantado'}), same_job=True)
    store.apply(store.proposal({'kind': 'start', 'date': iso(-1), 'start_time': '10:00', 'workplace_id': 'rt166'}))
elif sys.argv[2] == 'shift-partial':
    # Turno da RT166 de ontem, 10h às 15h (5h × R$ 22 = R$ 110), encerrado sem lançamento anterior.
    store.apply(store.proposal({'kind': 'start', 'date': iso(-1), 'start_time': '10:00', 'workplace_id': 'rt166'}))
    store.apply(store.proposal({'kind': 'close', 'date': iso(-1), 'end_time': '15:00', 'payment_date': due}))
elif sys.argv[2] == 'back':
    # "Voltar sem gravar": trabalho de ontem na agenda, sem valor, e R$ 150 a receber do mesmo cliente e dia; e R$ 90 a receber hoje.
    pid = place('Bar Volta', 'hourly', '30')
    for amount, when in (('150', iso(-1)), ('90', iso(0))):
        store.apply(store.proposal({'kind': 'pending', 'source': 'Bar Volta', 'workplace_id': pid, 'amounts': [amount], 'date': due, 'work_date': when,
                                    'label': 'Trabalho fictício', 'income_category': 'freelance'}))
    jobs['ontem'] = book(pid, iso(-1))  # depois dos lançamentos: a agenda fica sem lançamento e pede "Registrar ganhos"
    store.apply(store.proposal({'kind': 'start', 'date': iso(0), 'start_time': '00:00', 'workplace_id': pid}))
else:
    # Turno de valor fixo aberto pela agenda na versão anterior: o vínculo com a agenda fica gravado, como na base do dono.
    pid = place('Central Fixa', 'fixed', '250')
    jobs['fixo aberto'] = book(pid, iso(0), '250')
    legacy_fixed_shift(store, pid, iso(0), '00:00', 25000, jobs['fixo aberto'])
print(json.dumps({'jobs': jobs, 'today': iso(0), 'due': due}))
`;

// Relógio fixado no servidor (tests/browser/fixed_clock.py) e no navegador: o resultado não depende da hora em que o teste roda.
// BROWSER_CLOCK=2026-12-24T23:50 roda a matriz nessa hora de São Paulo; o turno que atravessa a meia-noite tem relógio próprio.
const CLOCK=process.env.BROWSER_CLOCK||'2026-12-24T15:00';
function seed(kind,clock=CLOCK){
 const data=fs.mkdtempSync(path.join(os.tmpdir(),'metas-matriz-'));
 const done=spawnSync('python3',['-c',SEED,data,kind,clock],{cwd:root,encoding:'utf8'});
 if(done.status!==0)throw Error('base não montada: '+done.stderr);
 return {data,clock,...JSON.parse(done.stdout.trim().split('\n').pop())};
}
async function openPage(browser,width,clock){
 const context=await browser.newContext({viewport:{width,height:900},isMobile:width<1024,hasTouch:width<1024,reducedMotion:'reduce'});
 await context.clock.install({time:new Date(clock+':00-03:00')});await context.clock.resume();
 return context.newPage();
}
function startServer(data,clock=CLOCK){
 const env={...process.env,META_AI_BACKEND:'rules'};delete env.OPENAI_API_KEY;delete env.OPENAI_MODEL;
 const child=spawn('python3',['tests/browser/fixed_clock.py',clock,'--port','0','--data',data,'--agent','rules'],{cwd:root,env,stdio:['ignore','pipe','pipe']});
 return new Promise((resolve,reject)=>{
  let out='',err='';const timer=setTimeout(()=>reject(Error('servidor não subiu: '+err)),20000);
  child.stdout.on('data',chunk=>{out+=chunk;const found=/http:\/\/127\.0\.0\.1:(\d+)/.exec(out);if(found){clearTimeout(timer);resolve({child,origin:found[0]});}});
  child.stderr.on('data',chunk=>{err+=chunk;});child.on('exit',code=>{clearTimeout(timer);reject(Error('servidor saiu ('+code+'): '+err));});
 });
}
async function until(page,predicate,arg,timeout=45000){
 const limit=Date.now()+timeout;
 while(!(await page.evaluate(predicate,arg))){if(Date.now()>limit)throw Error('Tempo esgotado esperando: '+predicate);await page.waitForTimeout(100);}
}
// O servidor da prévia (ThreadingHTTPServer, fila curta) às vezes derruba uma conexão com a máquina carregada e um script da página
// não chega: a página é recarregada uma vez, e só os erros da carga que valeu contam.
async function ready(page,errors=[]){
 const loaded=()=>until(page,()=>typeof state!=='undefined'&&!!state&&document.querySelector('#hero-guaranteed')?.dataset.cents!==undefined,undefined,20000);
 try{await loaded();}
 catch{errors.length=0;await page.reload();
  try{await loaded();}catch(error){throw Error(error.message+' | erros da página: '+JSON.stringify(errors));}}
 await page.waitForTimeout(300);
 if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
 if(await page.locator('#assistant-panel').isVisible())await page.locator('#close-assistant').click();
 await page.evaluate(()=>document.querySelector('#opening-teaser')?.remove());
}
const plain=text=>String(text).replace(/\s+/g,' ').trim();
const dm=day=>day.slice(8,10)+'/'+day.slice(5,7);

// O que cada estado mostra em cada fase. "Esperando você": o texto do cartão do trabalho depois do dia, ou null quando ele não aparece.
function expected(stateName,phase,due){
 // Até o dia, o trabalho que ainda pede ação e não tem horário aparece em "Esperando você" para confirmar o horário.
 const waiting='Aguardando recebimento · R$ 250,00 previsto para '+dm(due),edit=['Confirmar horário','Editar'],soon='Trabalho confirmado · horário a reconfirmar';
 const fixedEntry={mode:'fixed',label:waiting,buttons:phase==='antes'?edit:[...edit,'Não trabalhei'],card:null};
 const hourly={mode:'hourly',label:'Trabalho confirmado',buttons:phase==='depois'?['Registrar ganhos','Não trabalhei']:phase==='no dia'?['Iniciar turno',...edit]:edit,card:phase==='depois'?'Como foi o turno?':soon};
 return {
  'fixo com lançamento':fixedEntry,
  'troca de forma':fixedEntry,
  'fixo sem lançamento':{mode:'fixed',label:'Trabalho confirmado',buttons:phase==='depois'?['Registrar ganhos','Não trabalhei']:edit,card:phase==='depois'?'Registre o valor do trabalho':soon},
  'por hora com lançamento':hourly,
  'por hora sem lançamento':hourly,
  'pago antes':{mode:'fixed',label:'Recebido antes do trabalho',buttons:[],card:null},
 }[stateName];
}

async function matrix(engine,width){
 const base=seed('matrix'),server=await startServer(base.data);
 const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
 const page=await openPage(browser,width,base.clock),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 try{
  await page.goto(server.origin+'/');await ready(page,errors);
  const checked=[];
  for(const [key,id] of Object.entries(base.jobs)){
   const [stateName,phase]=key.split('|'),want=expected(stateName,phase,base.due);
   const seen=await page.evaluate(id=>{
    const job=state.schedule.find(j=>j.id===id),flat=n=>[n,...[...n.children].flatMap(flat)];
    renderCentral();
    const card=[...document.querySelectorAll('#due-list .confirmation-card')].find(c=>c.textContent.includes(job.place+' · '+new Date(job.date+'T12:00:00').toLocaleDateString('pt-BR',{day:'2-digit',month:'2-digit'})));
    return {mode:MetaPresentation.jobPayMode(job,state),label:MetaPresentation.scheduleStatus(job,state).label,
     buttons:flat(scheduleControls(job)).filter(n=>n.tagName==='BUTTON').map(n=>n.textContent),
     card:card?[...card.querySelectorAll('small')].map(s=>s.textContent).find(t=>/turno|valor do trabalho|horário/.test(t))||'(cartão)':null};
   },id);
   assert.deepEqual(seen,want,`${key}: ${JSON.stringify(seen)}`);
   checked.push(key);
  }
  // A lista da agenda (de hoje em diante), como a pessoa vê: só o trabalho por hora de hoje oferece turno.
  await page.evaluate(()=>showView('agenda'));
  const rows=await page.$$eval('#schedule .schedule-row',rows=>rows.map(r=>({text:r.textContent.replace(/\s+/g,' '),buttons:[...r.querySelectorAll('button')].map(b=>b.textContent)})));
  const turns=rows.filter(r=>r.buttons.includes('Iniciar turno')).map(r=>r.text.split(' · ')[1].split('Horário a reconfirmar')[0].trim()).sort();
  assert.deepEqual(turns,['Hora Lancado','Hora Sem'],'turno só nos trabalhos por hora de hoje');
  // O botão geral não escolhe trabalho sozinho (issue #58): qualquer cliente e data; o encerramento pergunta se é o mesmo trabalho.
  await page.locator('#shift-button').click();
  assert.equal(await page.evaluate(()=>selectedAgendaId),null);
  await page.locator('#shift-dialog .close-dialog').click();
  assert.deepEqual(errors,[],'sem erros de script');
  return {engine,width,checked:checked.length};
 }finally{await browser.close();server.child.kill();fs.rmSync(base.data,{recursive:true,force:true});}
}

async function legacyShift(engine,width){
 const base=seed('legacy'),server=await startServer(base.data);
 const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
 const page=await openPage(browser,width,base.clock),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 try{
  await page.goto(server.origin+'/');await ready(page,errors);
  await until(page,()=>!!document.querySelector('#shift-content .live-split'));
  const live=plain(await page.locator('#shift-content').innerText());
  assert.match(live,/Valor combinado \(fixo\): R\$ 250,00/);assert.doesNotMatch(live,/por minuto|Horas:/);
  await page.evaluate(()=>showView('agenda'));await page.locator('#shift-button').click();
  assert.equal(await page.locator('#shift-agreed').inputValue(),'250,00');
  assert.equal(await page.locator('#shift-payment-date').inputValue(),base.today,'o diálogo vem com hoje; o lançamento do trabalho mantém a previsão dele');
  await page.locator('#shift-submit').click();
  await until(page,()=>!state.active_shift&&!centralBusy);
  const after=await page.evaluate(()=>fetch('/api/state').then(r=>r.json()));
  assert.deepEqual(after.ledger.map(r=>[r.source,r.status,r.amount_cents,r.due_on]),[['Central Fixa','pending',25000,base.due]]);
  assert.deepEqual(after.schedule.map(j=>j.state),['worked']);
  assert.equal(after.due.length,0,'nada passa a vencer hoje');
  assert.deepEqual(errors,[],'sem erros de script');
  return {engine,width,legacy:'encerrado com R$ 250,00 e previsão '+base.due};
 }finally{await browser.close();server.child.kill();fs.rmSync(base.data,{recursive:true,force:true});}
}

async function sameJob(engine,width,answer){
 const base=seed('samejob'),server=await startServer(base.data);
 const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
 const page=await openPage(browser,width,base.clock),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 try{
  await page.goto(server.origin+'/');await ready(page,errors);
  await page.evaluate(()=>showView('agenda'));await page.locator('#shift-button').click();
  await page.locator('#shift-submit').click();
  await until(page,()=>!!document.querySelector('#same-job-dialog[open]'));
  assert.equal(plain(await page.locator('#same-job-title').innerText()),'Já existe R$ 200,00 da Central Fixa para '+dm(base.today)+'. É o mesmo trabalho?');
  assert.deepEqual(await visibleWidthsOf(page),[],'a pergunta cabe na tela');
  await page.locator('#same-job-dialog button',{hasText:answer==='sim'?'Sim, é o mesmo trabalho':'Não, é outro trabalho'}).click();
  await until(page,()=>!state.active_shift&&!centralBusy);
  const after=await page.evaluate(()=>fetch('/api/state').then(r=>r.json()));
  const rows=after.ledger.map(r=>[r.status,r.amount_cents,!!r.shift_id]).sort();
  // "Sim": os R$ 200 recebidos ficam e ganham o turno. "Não": mais R$ 250 a receber, do turno.
  assert.deepEqual(rows,answer==='sim'?[['received',20000,true]]:[['pending',25000,true],['received',20000,false]]);
  assert.deepEqual([after.received_cents,after.pending_cents],answer==='sim'?[20000,0]:[20000,25000]);
  assert.deepEqual(errors,[],'sem erros de script');
  return {engine,width,answer,rows:rows.length};
 }finally{await browser.close();server.child.kill();fs.rmSync(base.data,{recursive:true,force:true});}
}
async function midnight(engine,width){
 // Turno que atravessa a meia-noite e a virada do mês: começa em 30/11 às 23:00 e é encerrado em 01/12 às 00:10, pela tela.
 // 1h10 × R$ 30,00 = R$ 35,00, no dia de trabalho 30/11.
 const base=seed('midnight','2026-12-01T00:10'),server=await startServer(base.data,base.clock);
 const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
 const page=await openPage(browser,width,base.clock),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 try{
  await page.goto(server.origin+'/');await ready(page,errors);
  assert.equal(await page.evaluate(()=>state.date),'2026-12-01');
  await page.evaluate(()=>showView('agenda'));await page.locator('#shift-button').click();
  await page.locator('#shift-place').selectOption({label:'Bar Noite'});
  await page.locator('#shift-date').fill('2026-11-30');await page.locator('#shift-time').fill('23:00');
  await page.locator('#shift-submit').click();
  await until(page,()=>!!state.active_shift&&!centralBusy);
  await page.locator('#shift-button').click();
  assert.equal(await page.locator('#shift-date').inputValue(),'2026-12-01');
  await page.locator('#shift-time').fill('00:10');
  assert.match(plain(await page.locator('#shift-preview').innerText()),/1h10 de trabalho/);
  await page.locator('#shift-submit').click();
  await until(page,()=>!state.active_shift&&!centralBusy);
  const after=await page.evaluate(()=>fetch('/api/state').then(r=>r.json()));
  assert.deepEqual(after.ledger.map(r=>[r.source,r.status,r.amount_cents,r.work_on,r.label]),[['Bar Noite','pending',3500,'2026-11-30','Turno de 30/11 — 1h10']]);
  assert.deepEqual(errors,[],'sem erros de script');
  return {engine,width,midnight:'R$ 35,00 em 30/11'};
 }finally{await browser.close();server.child.kill();fs.rmSync(base.data,{recursive:true,force:true});}
}
async function openFresh(kind,engine,width){
 const base=seed(kind),server=await startServer(base.data);
 const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
 const page=await openPage(browser,width,base.clock),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.goto(server.origin+'/');await ready(page,errors);
 return {base,server,browser,page,errors,state:()=>page.evaluate(()=>fetch('/api/state').then(r=>r.json())),
  done:async()=>{await browser.close();server.child.kill();fs.rmSync(base.data,{recursive:true,force:true});}};
}
async function received(page,client,value,workDate){
 // "Registrar freelance" > "Já recebi": cliente, valor e dia do trabalho; o recebimento é hoje.
 await page.locator('#quick-add').click();await page.locator('#quick-receive').click();
 await page.locator('#job-client').selectOption({label:client});
 await page.locator('#job-value').fill(value);await page.locator('#job-work-date').fill(workDate);await page.locator('#job-label').fill('Recebimento fictício');
 await page.locator('#job-form button[type="submit"]').click();
 await until(page,()=>!!document.querySelector('#same-job-dialog[open]'));
}
async function partialReceipt(engine,width){
 // R$ 200 programados; "Já recebi R$ 150" e "Sim": R$ 150 recebidos + R$ 50 a receber (mesma previsão) = R$ 200. "Desfazer" volta tudo.
 const run=await openFresh('partial',engine,width),{page,base}=run;
 try{
  const work=(await run.state()).ledger[0].work_on;
  await received(page,'Buffet Parcial','150,00',work);
  assert.equal(plain(await page.locator('#same-job-title').innerText()),'Já existe R$ 200,00 da Buffet Parcial para '+dm(work)+'. É o mesmo trabalho?');
  assert.match(plain(await page.locator('#same-job-dialog').innerText()),/Sim: recebimento parcial\. R\$ 150,00 ficam recebidos em \d\d\/\d\d e R\$ 50,00 continuam a receber, previstos para \d\d\/\d\d, ligados ao mesmo trabalho\./);
  assert.deepEqual(await visibleWidthsOf(page),[],'a pergunta cabe na tela');
  await page.locator('#same-job-dialog button',{hasText:'Sim, é o mesmo trabalho'}).click();
  await until(page,()=>!centralBusy&&state.ledger.some(r=>r.status==='received'));
  assert.match(plain(await page.locator('#toast').textContent()),/recebimento parcial\. R\$ 150,00 da Buffet Parcial ficaram recebidos .* R\$ 50,00 continuam a receber/);
  let after=await run.state();
  assert.deepEqual(after.ledger.map(r=>[r.status,r.amount_cents,r.due_on,r.work_on]).sort(),[['pending',5000,base.due,work],['received',15000,base.due,work]]);
  // Meta geral: 150 + 50 = R$ 200, contados uma vez (a do mês depende de a previsão cair no mesmo mês; na virada, cai no seguinte).
  assert.deepEqual([after.received_cents,after.pending_cents],[15000,5000]);
  await page.evaluate(()=>showView('records'));
  const records=plain(await page.evaluate(()=>document.querySelector('[data-view="records"]')?.innerText||document.body.innerText));
  assert.match(records,/Restante de Trabalho agendado de/);
  // Desfazer (10 s): volta aos R$ 200 programados.
  await page.locator('#toast .undo-button').click();
  await until(page,()=>!centralBusy&&!state.ledger.some(r=>r.status==='received'));
  after=await run.state();
  assert.deepEqual(after.ledger.filter(r=>r.status!=='cancelled').map(r=>[r.status,r.amount_cents]),[['scheduled',20000]]);
  assert.deepEqual([after.received_cents,after.pending_cents],[0,20000]);
  assert.deepEqual(run.errors,[],'sem erros de script');
  return {engine,width,partial:'150 recebidos + 50 a receber; desfeito'};
 }finally{await run.done();}
}
async function severalEntries(engine,width){
 // Dois a receber no dia (R$ 100 e R$ 200): a pergunta mostra os dois; "Sim, é este: R$ 200,00" quita a tarde. Total R$ 300.
 const run=await openFresh('several',engine,width),{page}=run;
 try{
  const work=(await run.state()).ledger[0].work_on;
  await received(page,'Buffet Dois','200,00',work);
  assert.equal(plain(await page.locator('#same-job-title').innerText()),'Já existem 2 lançamentos da Buffet Dois para '+dm(work)+'. Algum deles é o mesmo trabalho?');
  const buttons=(await page.locator('#same-job-dialog button').allInnerTexts()).map(plain);
  assert.deepEqual(buttons,['Sim, é este: R$ 100,00','Sim, é este: R$ 200,00','Não, nenhum deles: é outro trabalho','Voltar sem gravar']);
  assert.deepEqual(await visibleWidthsOf(page),[],'a pergunta cabe na tela');
  await page.locator('#same-job-dialog button',{hasText:'Sim, é este: R$ 200,00'}).click();
  await until(page,()=>!centralBusy&&state.ledger.some(r=>r.status==='received'));
  const after=await run.state();
  assert.deepEqual(after.ledger.map(r=>[r.label,r.status,r.amount_cents]).sort(),[['Manhã','pending',10000],['Tarde','received',20000]]);
  assert.deepEqual([after.received_cents,after.pending_cents],[20000,10000]);
  assert.deepEqual(run.errors,[],'sem erros de script');
  return {engine,width,several:'2 lançamentos; a tarde quitada'};
 }finally{await run.done();}
}
async function goBack(engine,width){
 // "Voltar sem gravar" não é erro: sem "precisa de conferência", sem "Tentar de novo", sem cartão pendurado em Esperando você.
 const run=await openFresh('back',engine,width),{page}=run;
 try{
  const before=JSON.stringify((await run.state()).ledger);
  // 1. Pela agenda: "Registrar ganhos" do trabalho de ontem, com R$ 150 a receber do mesmo dia.
  await page.evaluate(()=>showView('confirmations'));
  await page.locator('#due-list button',{hasText:'Registrar ganhos'}).first().click();
  await page.locator('#central-start').fill('10:00');await page.locator('#central-end').fill('15:00');
  await page.locator('#central-submit').click();
  await until(page,()=>!!document.querySelector('#same-job-dialog[open]'));
  await page.keyboard.press('Escape');
  await until(page,()=>!centralBusy&&!document.querySelector('#same-job-dialog'));
  // O aviso vem depois de a tela se atualizar: espera o texto, em vez de ler na hora.
  await until(page,()=>document.getElementById('toast')?.textContent==='Nada foi gravado.');
  assert.equal(await page.locator('#toast').evaluate(n=>n.classList.contains('error')),false);
  assert.equal(await page.locator('#central-error').isVisible(),false);
  assert.equal(await page.locator('#central-dialog').isVisible(),true,'o diálogo continua aberto com o que foi digitado');
  await page.locator('#central-dialog .close-dialog').click();
  // 2. Encerrar o turno de hoje, com R$ 90 a receber do mesmo dia: "Voltar sem gravar".
  await page.evaluate(()=>showView('agenda'));await page.locator('#shift-button').click();await page.locator('#shift-submit').click();
  await until(page,()=>!!document.querySelector('#same-job-dialog[open]'));
  await page.locator('#same-job-dialog button',{hasText:'Voltar sem gravar'}).click();
  await until(page,()=>!centralBusy&&!document.querySelector('#same-job-dialog'));
  // O aviso vem depois de a tela se atualizar: espera o texto, em vez de ler na hora.
  await until(page,()=>document.getElementById('toast')?.textContent==='Nada foi gravado.');
  const after=await run.state();
  assert.deepEqual(after.pending_proposals,[],'nenhum cartão "Encerrar turno" fica esperando');
  assert.ok(after.active_shift,'o turno continua aberto');
  assert.equal(JSON.stringify(after.ledger),before,'nada foi gravado');
  assert.deepEqual(run.errors,[],'sem erros de script');
  return {engine,width,back:'agenda e turno sem erro'};
 }finally{await run.done();}
}
const amounts=async run=>(await run.state()).ledger.filter(r=>r.status!=='cancelled').map(r=>[r.status,r.amount_cents]).sort();
async function undoLast(page){
 await page.locator('#toast .undo-button').click();
 await until(page,()=>!centralBusy&&/desfeita/.test(document.getElementById('toast')?.textContent||''));
}
async function partialThenShift(engine,width){
 // Parcial seguido de turno: R$ 60 recebidos + R$ 20 a receber; turno de R$ 110 pela tela com "Sim" no trabalho: 60 + 50 = 110 (nunca 130).
 const run=await openFresh('partial-shift',engine,width),{page,base}=run;
 try{
  const yesterday=(await run.state()).active_shift.started_at.slice(0,10);
  await page.evaluate(()=>showView('agenda'));await page.locator('#shift-button').click();
  await page.locator('#shift-date').fill(yesterday);await page.locator('#shift-time').fill('15:00');
  await page.locator('#shift-submit').click();
  await until(page,()=>!!document.querySelector('#same-job-dialog[open]'));
  assert.match(plain(await page.locator('#same-job-dialog').innerText()),/R\$ 60,00 recebidos e R\$ 20,00 a receber/);
  assert.deepEqual(await visibleWidthsOf(page),[],'a pergunta cabe na tela');
  await page.locator('#same-job-dialog button',{hasText:'Sim, é o mesmo trabalho'}).click();
  await until(page,()=>!state.active_shift&&!centralBusy);
  assert.deepEqual(await amounts(run),[['pending',5000],['received',6000]]);  // 60 + 50 = R$ 110
  await undoLast(page);  // Desfazer o encerramento: turno aberto de novo, 60 + 20
  assert.deepEqual(await amounts(run),[['pending',2000],['received',6000]]);
  assert.ok((await run.state()).active_shift);
  assert.deepEqual(run.errors,[],'sem erros de script');
  return {engine,width,partialThenShift:'60 + 50 = 110; desfeito'};
 }finally{await run.done();}
}
async function shiftPartialTicket(engine,width){
 // Turno (R$ 110), parcial (100 + 10), comanda tardia (+R$ 10: 100 + 20 = 120), cancelar a comanda (100 + 10) e desfazer em cada passo.
 const run=await openFresh('shift-partial',engine,width),{page,base}=run;
 page.on('dialog',d=>d.accept());
 try{
  const work=(await run.state()).ledger[0].work_on;
  await received(page,'RT166','100,00',work);
  await page.locator('#same-job-dialog button',{hasText:'Sim, é o mesmo trabalho'}).click();
  await until(page,()=>!centralBusy&&state.ledger.some(r=>r.status==='received'));
  assert.deepEqual(await amounts(run),[['pending',1000],['received',10000]]);
  await undoLast(page);
  assert.deepEqual(await amounts(run),[['pending',11000]]);
  await received(page,'RT166','100,00',work);
  await page.locator('#same-job-dialog button',{hasText:'Sim, é o mesmo trabalho'}).click();
  await until(page,()=>!centralBusy&&state.ledger.some(r=>r.status==='received'));
  const addTicket=async()=>{
   // "Comandas" do turno recebido (o botão aparece em Registros também com o turno recebido; ver test_agenda_shift.cjs).
   await page.evaluate(()=>openClosedTickets(state.ledger.find(r=>r.shift_id&&r.status!=='cancelled')));
   await page.locator('#closed-tickets-dialog .ticket-entry input[type="text"]').fill('330');
   await page.locator('#closed-tickets-dialog .ticket-entry input[type="time"]').fill('14:00');
   await page.locator('#closed-tickets-dialog .ticket-entry button[type="submit"]').click();
   await until(page,()=>!centralBusy&&!document.querySelector('#closed-tickets-dialog[open]'));
  };
  await addTicket();
  assert.deepEqual(await amounts(run),[['pending',2000],['received',10000]]);  // 110 + 330 ÷ 33 = 120
  await undoLast(page);
  assert.deepEqual(await amounts(run),[['pending',1000],['received',10000]]);
  await addTicket();
  await page.evaluate(()=>openClosedTickets(state.ledger.find(r=>r.shift_id&&r.status!=='cancelled')));
  await page.locator('#closed-tickets-dialog .ticket-items button',{hasText:'Cancelar'}).first().click();
  await until(page,()=>!centralBusy&&!document.querySelector('#closed-tickets-dialog[open]'));
  assert.deepEqual(await amounts(run),[['pending',1000],['received',10000]]);  // de volta a 110
  await undoLast(page);
  assert.deepEqual(await amounts(run),[['pending',2000],['received',10000]]);
  assert.deepEqual(run.errors,[],'sem erros de script');
  return {engine,width,shiftPartialTicket:'110 → 100 + 10 → 120 → 110, desfeitos'};
 }finally{await run.done();}
}
const visibleWidthsOf=page=>page.evaluate(()=>[...document.querySelectorAll('dialog[open],dialog[open] button')].filter(e=>e.getClientRects().length).filter(e=>{const r=e.getBoundingClientRect();return r.left< -1||r.right>innerWidth+1;}).map(e=>e.id||e.className||e.tagName));

(async()=>{
 const results=[];
 for(const [engine,width] of [['webkit',390],['webkit',1440],['chromium',390],['chromium',1440]]){results.push(await matrix(engine,width));results.push(await legacyShift(engine,width));for(const answer of ['sim','não'])results.push(await sameJob(engine,width,answer));results.push(await midnight(engine,width));
  results.push(await partialReceipt(engine,width));results.push(await severalEntries(engine,width));results.push(await goBack(engine,width));
  results.push(await partialThenShift(engine,width));results.push(await shiftPartialTicket(engine,width));}
 console.log(JSON.stringify({clock:CLOCK,cases:results.length,results}));
})().catch(e=>{console.error(e);process.exitCode=1;});
