/* Meus trabalhos e ganhos (issue #29), de ponta a ponta no navegador.
 * Sobe o servidor da prévia local (server.py) em 127.0.0.1, porta livre, com base temporária e dados fictícios, e usa as telas
 * como uma pessoa usaria, em 390 px (celular) e 1440 px (computador), no WebKit e no Chrome: acordo do cliente, lançamento com a
 * data sugerida pelo acordo, serviço e duração, consulta com filtros, planilha baixada e aberta, e impressão (PDF no Chrome).
 * Requer Playwright fora do projeto (ver tests/browser/mobile-layout.cjs):
 * NODE_PATH=/tmp/metas-browser/node_modules node tests/browser/work-earnings.cjs
 * Nenhuma conexão externa, credencial ou base real.
 */
const {webkit,chromium}=require('playwright');
const {spawn,spawnSync}=require('node:child_process');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const output=process.env.EARNINGS_QA_OUTPUT||path.join(os.tmpdir(),'minhas-metas-trabalhos-qa');
fs.mkdirSync(output,{recursive:true});

function startServer(){
 const data=fs.mkdtempSync(path.join(os.tmpdir(),'metas-trabalhos-'));
 const env={...process.env};delete env.OPENAI_API_KEY;delete env.OPENAI_MODEL;
 const child=spawn('python3',['server.py','--port','0','--data',data,'--agent','rules'],{cwd:root,env,stdio:['ignore','pipe','pipe']});
 return new Promise((resolve,reject)=>{
  let out='',err='';const timer=setTimeout(()=>reject(Error('servidor não subiu: '+err)),20000);
  child.stdout.on('data',chunk=>{out+=chunk;const found=/http:\/\/127\.0\.0\.1:(\d+)/.exec(out);if(found){clearTimeout(timer);resolve({child,data,origin:found[0]});}});
  child.stderr.on('data',chunk=>{err+=chunk;});child.on('exit',code=>{clearTimeout(timer);reject(Error('servidor saiu ('+code+'): '+err));});
 });
}
const plain=text=>text.replace(/\s+/g,' ').trim();
const money=cents=>plain(new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100));
const visibleWidths=page=>page.evaluate(()=>[...document.querySelectorAll('main,header,nav,dialog[open],dialog[open] input,dialog[open] select,dialog[open] textarea,dialog[open] button,main section:not([hidden]) button')]
 .filter(e=>e.getClientRects().length).filter(e=>{const r=e.getBoundingClientRect();return r.left< -1||r.right>innerWidth+1;}).map(e=>e.id||e.className||e.tagName));
// A página roda com a política de segurança real do servidor (sem eval): a conferência é feita por page.evaluate a cada 100 ms.
async function until(page,predicate,arg,timeout=45000){
 const limit=Date.now()+timeout;
 while(!(await page.evaluate(predicate,arg))){if(Date.now()>limit)throw Error('Tempo esgotado esperando: '+predicate);await page.waitForTimeout(100);}
}
async function ready(page){
 // O estado pode chegar antes do último script adiado (earnings.js) rodar: espera também o fim do carregamento.
 // Se o painel não subir, o erro diz o que faltou e quais pedidos falharam (máquina carregada já derrubou um arquivo estático).
 try{await until(page,()=>document.readyState==='complete'&&typeof state!=='undefined'&&!!state&&document.querySelector('#hero-guaranteed')?.dataset.cents!==undefined&&!!document.querySelector('#records-earnings-entry'));}
 catch(error){
  const seen=await page.evaluate(()=>({readyState:document.readyState,state:typeof state!=='undefined'&&!!state,nav:!!document.querySelector('.view-nav'),earnings:!!document.querySelector('#records-earnings-entry')}));
  throw Error('o painel não subiu: '+JSON.stringify({...seen,failed:page.failedRequests||[]}));
 }
 await page.waitForTimeout(300);
 if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
 if(await page.locator('#assistant-panel').isVisible())await page.locator('#close-assistant').click();
 await page.evaluate(()=>document.querySelector('#opening-teaser')?.remove());
}
// Diagnóstico de layout, para quando uma conferência do celular falha com a máquina carregada (revisão da #29): modo de
// exibição, folhas de estilo carregadas (com o número de regras), estado da aba nova, pedidos que falharam e os elementos
// mais largos que a tela.
const layoutReport=page=>page.evaluate(()=>({mode:document.documentElement.dataset.displayMode,width:innerWidth,scroll:document.documentElement.scrollWidth-innerWidth,
 sheets:[...document.styleSheets].map(s=>{let n=-1;try{n=s.cssRules.length;}catch{}return (s.href||'inline').replace(location.origin,'')+':'+n;}),
 tab:(t=>t&&{display:getComputedStyle(t).display,parent:t.parentElement?.className})(document.querySelector('#open-earnings')),
 wide:[...document.querySelectorAll('body *')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().right>innerWidth+1).slice(0,8)
  .map(e=>(e.id?'#'+e.id:e.tagName.toLowerCase()+'.'+[...e.classList].join('.'))+' '+Math.round(e.getBoundingClientRect().right))})).then(found=>({...found,failed:page.failedRequests||[]}));
const post=(page,url,body)=>page.evaluate(([url,body])=>fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify(body)}).then(async r=>({status:r.status,body:await r.json()})),[url,body]);
const api=page=>page.evaluate(()=>fetch('/api/state').then(r=>r.json()));
async function openEarnings(page,mobile){
 if(mobile){
  if(await page.locator('#open-earnings').isVisible())throw Error('no celular a barra fica com as cinco abas e o "+": '+JSON.stringify(await layoutReport(page)));
  await page.locator('.view-nav [data-open-view="records"]').click();await page.locator('#records-earnings-entry').click();
 }else await page.locator('#open-earnings').click();
 await until(page,()=>document.body.dataset.view==='earnings'&&!document.querySelector('#earnings-xlsx').disabled);
}
async function applied(page){await until(page,()=>!document.querySelector('#earnings-xlsx').disabled&&!document.querySelector('#earnings-view').hasAttribute('aria-busy'));}
// Abre a planilha com o mesmo leitor dos testes Python (zip íntegro, XML válido, partes declaradas).
function readSpreadsheet(file){
 const run=spawnSync('python3',['-c','import json,sys;sys.path.insert(0,"tests");from test_work_earnings import read_xlsx;print(json.dumps(read_xlsx(open(sys.argv[1],"rb").read()),ensure_ascii=False))',file],{cwd:root,encoding:'utf8'});
 if(run.status!==0)throw Error('planilha não abriu: '+run.stderr);
 return JSON.parse(run.stdout);
}

async function run(engine,width){
 const server=await startServer();
 const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
 const mobile=width<1024;
 const context=await browser.newContext({viewport:{width,height:900},isMobile:mobile,hasTouch:mobile,reducedMotion:'reduce',acceptDownloads:true});
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 page.failedRequests=[];page.on('requestfailed',r=>{if(!r.url().startsWith('blob:'))page.failedRequests.push(r.url()+' '+(r.failure()?.errorText||''));});
 const hosts=new Set();page.on('request',r=>{if(!r.url().startsWith('blob:'))hosts.add(new URL(r.url()).host);});
 try{
  await page.goto(server.origin+'/');await ready(page);
  const today=await page.evaluate(()=>state.date);
  // Cadastro fictício pela rota de cadastro (a tela de cadastro tem teste próprio, tests/browser/clients-payment.cjs).
  const ids={};
  for(const [name,category,mode,amount] of [['Bar Teste','freelance','hourly','30'],['Buffet Teste','freelance','fixed','250'],['Projeto Teste','project','hourly','80'],['Local Vazio','freelance','fixed','0']])
   ids[name]=(await post(page,'/api/workplaces',{name,category,mode,amount})).body.id;
  await post(page,'/api/propose',{kind:'payment',income_category:'project',source:'Projeto Antigo',label:'Entrega antiga',amounts:['1200'],date:today,request_key:'antigo-'+engine+width}).then(r=>post(page,'/api/apply',{id:r.body.id,revision:0}));
  await page.evaluate(()=>refresh());

  // 1. Acordo do cliente: prazo e observações, sem mudar nada lançado.
  await openEarnings(page,mobile);
  const ledgerBefore=JSON.stringify((await api(page)).ledger);
  const agreement=page.locator('button[aria-label="Editar acordo de Buffet Teste"]');
  await agreement.scrollIntoViewIfNeeded();await agreement.click();
  assert.equal(plain(await page.locator('#agreement-heading').innerText()),'Buffet Teste · acordo');
  assert.equal(plain(await page.locator('#agreement-pay').innerText()),'Freelance · Valor fixo por trabalho: R$ 250,00');
  await page.locator('#agreement-days').fill('15');await page.locator('#agreement-notes').fill('Paga por Pix; pede nota até o dia 5.');
  assert.deepEqual(await visibleWidths(page),[],'o acordo cabe na tela');
  await page.screenshot({path:path.join(output,`${engine}-${width}-acordo.png`)});
  await page.locator('#agreement-submit').click();
  await until(page,()=>!document.querySelector('#agreement-dialog').open&&[...document.querySelectorAll('#earnings-agreement-list .earnings-agreement')].some(row=>row.textContent.includes('Paga 15 dias depois do trabalho')));
  assert.equal(JSON.stringify((await api(page)).ledger),ledgerBefore,'o acordo não mexe em nenhum lançamento');
  // Depois de salvar, o foco volta ao "Editar acordo" do mesmo cliente (não fica no corpo da página).
  await until(page,()=>document.activeElement?.closest?.('.earnings-agreement')?.dataset.clientId===earningsReport.clients.find(c=>c.name==='Buffet Teste').id);
  assert.equal(await page.evaluate(()=>document.activeElement.getAttribute('aria-label')),'Editar acordo de Buffet Teste','foco depois de salvar o acordo');
  // Revisão: reabrir o acordo logo depois de salvar (consulta ainda com o acordo antigo) parte do acordo salvo, sem conflito falso.
  const reopened=await page.evaluate(()=>{const stale={...earningsReport.clients.find(c=>c.name==='Buffet Teste'),payment_days:null,agreement_notes:''};openAgreement(stale);
   const shown={days:document.querySelector('#agreement-days').value,notes:document.querySelector('#agreement-notes').value,expected:agreementEditing.payment_days};document.querySelector('#agreement-dialog').close();return shown;});
  assert.deepEqual(reopened,{days:'15',notes:'Paga por Pix; pede nota até o dia 5.',expected:15});
  const empty=plain(await page.locator(`#earnings-agreement-list [data-client-id="${ids['Local Vazio']}"]`).innerText());
  assert.match(empty,/Local Vazio.*Prazo habitual não informado.*Nenhum trabalho neste período/,'local sem trabalhos aparece com o acordo e sem valores');

  // 2. Lançamento: valor e data prevista sugeridos pelo acordo, serviço e duração opcionais.
  const launch=async fill=>{
   await page.locator('#quick-add').click();await page.locator('#quick-receive').click();
   await fill();assert.deepEqual(await visibleWidths(page),[],'lançamento cabe na tela');
   const count=(await api(page)).ledger.length;await page.locator('#job-form button[type="submit"]').click();
   await until(page,n=>state.ledger.length>n&&!centralBusy&&!document.querySelector('dialog[open]'),count);
  };
  await launch(async()=>{
   await page.locator('#job-status').selectOption('pending');
   await page.locator('#job-client').selectOption({label:'Buffet Teste'});
   assert.equal(await page.locator('#job-value').inputValue(),'250,00','valor combinado sugerido');
   const due=await page.evaluate(day=>MetaPresentation.agreementDueDate(day,15),today);
   assert.equal(await page.locator('#job-date').inputValue(),due,'data prevista sugerida pelo prazo do acordo');
   assert.match(plain(await page.locator('#job-agreement').innerText()),/^Acordo: Paga 15 dias depois do trabalho\. Data prevista sugerida: .*confira antes de salvar\. Observações: Paga por Pix; pede nota até o dia 5\.$/);
   assert.equal(await page.locator('#job-duration-field').isVisible(),true);
   await page.locator('#job-label').fill('Casamento fictício');await page.locator('#job-service').fill('Garçom');await page.locator('#job-duration').fill('6');
   await page.screenshot({path:path.join(output,`${engine}-${width}-lancamento.png`)});
  });
  let entry=(await api(page)).ledger.find(row=>row.label==='Casamento fictício');
  assert.deepEqual([entry.status,entry.due_on,entry.amount_cents,entry.service,entry.duration_minutes],['pending',await page.evaluate(day=>MetaPresentation.agreementDueDate(day,15),today),25000,'Garçom',360]);
  await launch(async()=>{
   await page.locator('#job-client').selectOption({label:'Bar Teste'});
   assert.equal(await page.locator('#job-duration-field').isVisible(),false,'com as horas do cliente por hora, a duração não é pedida de novo');
   assert.equal(await page.locator('#job-agreement').isVisible(),false,'sem acordo salvo, nada é sugerido');
   await page.locator('#job-hours').fill('5');await page.locator('#job-label').fill('Turno fictício');await page.locator('#job-service').fill('Garçom');
  });
  entry=(await api(page)).ledger.find(row=>row.label==='Turno fictício');
  assert.deepEqual([entry.status,entry.amount_cents,entry.service,entry.duration_minutes,entry.duration_source],['received',15000,'Garçom',300,'hours']);
  // Nota da meta do mês (#91): acompanha a data prevista sugerida pelo acordo e, em jan/2027, o salário não cita "meta mensal de freelance".
  // Só no navegador: cliente de projeto fictício e data do painel trocados por um momento, sem gravar nada.
  const notes=await page.evaluate(()=>{
   const savedDate=state.date,note=()=>({date:$('job-date').value,note:$('job-category-note').textContent});
   state.workplaces.push({id:'nota-projeto',name:'Projeto Nota Fictício',mode:'fixed',amount_cents:100000,category:'project',payment_days:30,agreement_notes:'',commission_divisor:null});
   try{
    state.date='2026-12-12';openJob('project');
    $('job-client').value=[...$('job-client').options].find(o=>o.textContent==='Projeto Nota Fictício').value;$('job-client').dispatchEvent(new Event('change'));
    $('job-work-date').value='2026-12-28';$('job-work-date').dispatchEvent(new Event('input'));$('job-work-date').dispatchEvent(new Event('change'));
    const january=note();
    $('job-status').value='payment';$('job-status').dispatchEvent(new Event('change'));
    const back=note();$('job-dialog').close();
    state.date='2027-01-04';openJob('salary');const salary=note();$('job-dialog').close();
    return {january,back,salary};
   }finally{state.date=savedDate;state.workplaces=state.workplaces.filter(p=>p.id!=='nota-projeto');}
  });
  assert.deepEqual(notes.january,{date:'2027-01-27',note:'Este projeto entra na meta do mês pela data do recebimento e na meta geral. Programado fica separado do recebido.'},'nota segue a data prevista sugerida');
  assert.deepEqual(notes.back,{date:'2026-12-12',note:'Este projeto entra apenas na meta geral, dentro do prazo. Não entra na meta mensal de freelance.'},'nota volta com a data');
  assert.deepEqual(notes.salary,{date:'2027-01-04',note:'Este salário entra apenas na meta geral, dentro do prazo. Não entra na meta do mês.'},'salário em jan/2027');
  // Mudar o acordo depois não altera o que já foi lançado.
  const afterLaunch=JSON.stringify((await api(page)).ledger);
  const id=ids['Buffet Teste'];
  const changed=await post(page,'/api/client-agreement',{id,payment_days:'30',notes:'',expected:{payment_days:15,notes:'Paga por Pix; pede nota até o dia 5.'},request_key:'muda-'+engine+width});
  assert.equal(changed.body.changed,true);
  assert.equal(JSON.stringify((await api(page)).ledger),afterLaunch,'mudar o acordo não muda lançamentos antigos');
  await page.evaluate(()=>refresh());

  // 3. Consulta: todo o histórico, totais, média por hora e listas.
  await openEarnings(page,mobile);
  // Decisão do dono: em "Mês atual" a opção dos valores sem data exata aparece e vem marcada.
  assert.equal(await page.locator('#earnings-undated-field').isVisible(),true);
  assert.equal(await page.locator('#earnings-undated').isChecked(),true,'valores sem data exata entram por padrão');
  assert.match(plain(await page.locator('#earnings-undated-field').innerText()),/^Incluir valores sem data exata/);
  await page.locator('#earnings-filters label.choice:has(input[value="all"])').click();await applied(page);
  assert.equal(plain(await page.locator('#earnings-caption').innerText()),'Todo o histórico · Todos os clientes · Todos os serviços e projetos · Todas as situações · Todos os tipos de renda · Recebimento ou previsão');
  assert.equal(await page.locator('#earnings-undated-field').isVisible(),false,'em todo o histórico a opção dos valores sem data exata não muda nada e some');
  assert.equal(plain(await page.locator('#earnings-received').innerText()),money(135000));
  assert.equal(plain(await page.locator('#earnings-to-receive').innerText()),money(25000));
  assert.equal(plain(await page.locator('#earnings-total').innerText()),money(160000));
  const stats=plain(await page.locator('#earnings-stats').innerText());
  assert.match(stats,/Horas informadas 11h00 2 trabalhos com tempo/);
  assert.match(stats,/Média por hora do recebido R\$ 30,00\/h R\$ 150,00 em 5h00/,'média = recebido com tempo ÷ horas desses trabalhos');
  assert.match(stats,/Projeção com o que falta receber R\$ 36,36\/h Inclui R\$ 250,00 ainda a receber/);
  assert.match(stats,/Tempo não informado 1 trabalho Fora da média por hora/,'projeto sem duração fica fora da média');
  const services=plain(await page.locator('#earnings-by-service').innerText());
  assert.match(services,/Garçom 2 trabalhos · 11h00 informadas · média R\$ 30,00\/h/);
  assert.match(services,/Sem classificação 1 trabalho 1 sem tempo informado/,'antigos sem serviço: nada classificado por suposição');
  assert.equal(await page.locator('#earnings-rows .company-result').count(),3);
  assert.deepEqual(await visibleWidths(page),[],'a consulta cabe na tela');
  const scroll=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);if(scroll>1)throw Error('sem rolagem lateral: '+JSON.stringify(await layoutReport(page)));
  await page.screenshot({path:path.join(output,`${engine}-${width}-consulta.png`),fullPage:true});

  // 4. Filtros: cliente; a planilha baixada bate com a tela.
  await page.locator('#earnings-source').selectOption('Buffet Teste');await applied(page);
  const caption=plain(await page.locator('#earnings-caption').innerText());
  assert.equal(caption,'Todo o histórico · Buffet Teste · Todos os serviços e projetos · Todas as situações · Todos os tipos de renda · Recebimento ou previsão');
  const screen={received:plain(await page.locator('#earnings-received').innerText()),toReceive:plain(await page.locator('#earnings-to-receive').innerText()),rows:await page.locator('#earnings-rows .company-result').count()};
  const [download]=await Promise.all([page.waitForEvent('download'),page.locator('#earnings-xlsx').click()]);
  assert.equal(download.suggestedFilename(),'meus-trabalhos-e-ganhos-todo-o-historico.xlsx');
  const file=path.join(output,`${engine}-${width}-${download.suggestedFilename()}`);await download.saveAs(file);
  const book=readSpreadsheet(file),summary=Object.fromEntries(book['Resumo'].filter(row=>row.length).map(row=>[row[0],row.slice(1)]));
  assert.deepEqual(Object.keys(book),['Resumo','Por cliente','Por serviço ou projeto','Lançamentos']);
  assert.equal([summary['Período'][0],summary['Cliente ou local'][0],summary['Serviço ou projeto'][0],summary['Situação'][0],summary['Tipo de renda'][0],summary['Data usada'][0]].join(' · '),caption,'os filtros da planilha são os da tela');
  assert.equal(money(summary['Recebido'][0]*100),screen.received);
  assert.equal(money((summary['A receber'][0]+summary['Agendado'][0])*100),screen.toReceive);
  assert.equal(book['Lançamentos'].length-1,screen.rows);
  assert.deepEqual(book['Lançamentos'].slice(1).map(row=>[row[1],row[2],row[6],row[8]]),[['Buffet Teste','Garçom',250,'6h00']]);

  // 5. Impressão (PDF): só a consulta, com os filtros e a data. No Chrome, o PDF é gerado e aberto.
  await page.emulateMedia({media:'print'});
  const printed=await page.evaluate(()=>({head:getComputedStyle(document.querySelector('.earnings-print-head')).display,caption:document.querySelector('#earnings-print-caption').textContent,
   hidden:['.topbar','.view-nav','#earnings-filters','.earnings-export','#earnings-agreements'].map(s=>getComputedStyle(document.querySelector(s)).display),
   entries:document.querySelectorAll('#earnings-rows .company-result').length}));
  assert.deepEqual(printed,{head:'flex',caption:'Filtros: '+caption,hidden:['none','none','none','none','none'],entries:screen.rows});
  // Auditoria (issue #59): a folha impressa (PDF) traz os mesmos totais da tela e da planilha.
  const printedTotals=await page.evaluate(()=>['#earnings-received','#earnings-to-receive'].map(s=>{const e=document.querySelector(s);return getComputedStyle(e).display!=='none'&&e.getClientRects().length?e.textContent.replace(/\s+/g,' ').trim():null;}));
  assert.deepEqual(printedTotals,[screen.received,screen.toReceive],'PDF com os totais da tela');
  if(engine==='chromium'){
   const pdf=await page.pdf({format:'A4',printBackground:true});const pdfFile=path.join(output,`${engine}-${width}-consulta.pdf`);fs.writeFileSync(pdfFile,pdf);
   const text=pdf.toString('latin1');
   assert(text.startsWith('%PDF-')&&text.trimEnd().endsWith('%%EOF'),'PDF íntegro');
   assert((text.match(/\/Type\s*\/Page[^s]/g)||[]).length>=1,'PDF com ao menos uma página');
  }
  await page.emulateMedia({media:'screen'});
  await page.screenshot({path:path.join(output,`${engine}-${width}-filtrado.png`),fullPage:false});

  // 6. Planilha pedida e filtro trocado antes de ela chegar: o botão não volta a valer para os filtros antigos enquanto
  // a consulta nova carrega (revisão da #29). As duas respostas são atrasadas de propósito.
  await page.locator('#earnings-source').selectOption('');await applied(page);
  // Uma resposta atrasada pode chegar depois do unroute (o pedido já seguiu): aí não há o que continuar.
  const slow=ms=>async route=>{await new Promise(done=>setTimeout(done,ms));await route.continue().catch(()=>{});};
  await page.route('**/api/earnings/xlsx',slow(700));await page.route('**/api/earnings',slow(3000));
  const late=page.waitForEvent('download');await page.locator('#earnings-xlsx').click();
  await page.locator('#earnings-status').selectOption('received');
  await late;await page.waitForTimeout(300);
  assert.equal(await page.locator('#earnings-xlsx').isDisabled(),true,'a consulta nova ainda carrega: nada de exportar os filtros antigos');
  await page.unrouteAll({behavior:'wait'});
  await applied(page);
  assert.match(plain(await page.locator('#earnings-caption').innerText()),/ · Recebido · /);
  await page.locator('#earnings-status').selectOption('all');await applied(page);

  // 6b. Revisão do PR #53: desfazer o único lançamento do serviço filtrado não trava a área em erro nem deixa os números dele
  // na tela; o filtro volta a "Todos os serviços e projetos".
  const totalBefore=plain(await page.locator('#earnings-total').innerText());
  const proposed=await post(page,'/api/propose',{kind:'payment',income_category:'project',source:'Projeto Avulso',label:'Lançamento desfeito',amounts:['77'],date:today,work_date:today,service:'Serviço Desfeito'});
  assert.equal(proposed.status,200,JSON.stringify(proposed.body));
  const applied6=await post(page,'/api/apply',{id:proposed.body.id});
  assert.equal(applied6.status,200,JSON.stringify(applied6.body));
  await page.evaluate(()=>refresh());
  await until(page,()=>[...document.querySelectorAll('#earnings-service option')].some(o=>o.value==='Serviço Desfeito'));
  await applied(page);
  await page.locator('#earnings-service').selectOption('Serviço Desfeito');await applied(page);
  assert.equal(plain(await page.locator('#earnings-total').innerText()),money(7700));
  const undone=await post(page,'/api/action',{action:'undo',event_id:applied6.body.event_id,request_key:'desfaz-'+engine+width});
  assert.equal(undone.status,200,JSON.stringify(undone.body));
  await page.evaluate(()=>refresh());
  await until(page,()=>document.querySelector('#earnings-service').value===''&&![...document.querySelectorAll('#earnings-service option')].some(o=>o.value==='Serviço Desfeito'));
  await applied(page);
  assert.equal(await page.locator('#earnings-error').isVisible(),false,'sem erro na tela');
  assert.equal(plain(await page.locator('#earnings-total').innerText()),totalBefore,'nenhum número do lançamento desfeito');
  assert.match(plain(await page.locator('#earnings-rows').innerText()),/Lançamento desfeito · Sem classificação Cancelado · fora dos totais/,'o desfeito fica na lista só como cancelado, fora dos totais');
  assert.doesNotMatch(plain(await page.locator('#earnings-caption').innerText()),/Serviço Desfeito/);

  // 6c. Code-review do PR #53: (a) a resposta de uma consulta que chega com outra já agendada não religa a exportação;
  // (b) "Período" sem uma das datas não deixa números da consulta anterior; (c) com erro na consulta, os acordos seguem editáveis.
  await page.route('**/api/earnings',slow(1500));
  const exportWhileScheduled=await page.evaluate(async()=>{loadEarnings();scheduleEarnings(60000);await new Promise(done=>setTimeout(done,2500));
   const disabled=document.querySelector('#earnings-xlsx').disabled;clearTimeout(earningsTimer);earningsScheduled=false;return disabled;});
  await page.unrouteAll({behavior:'wait'});
  assert.equal(exportWhileScheduled,true,'consulta nova agendada: a resposta antiga não religa a planilha');
  await page.evaluate(()=>loadEarnings());await applied(page);
  await page.locator('#earnings-filters label.choice:has(input[value="range"])').click();
  await until(page,()=>!document.querySelector('#earnings-range').hidden);
  await page.locator('#earnings-to').fill('');
  await until(page,()=>document.querySelector('#earnings-caption').textContent.includes('Escolha o início e o fim'));
  assert.deepEqual(await page.evaluate(()=>['#earnings-received','#earnings-to-receive','#earnings-total'].map(s=>document.querySelector(s).textContent)),['—','—','—'],'sem números da consulta anterior');
  assert.equal(await page.locator('#earnings-xlsx').isDisabled(),true);
  await page.locator('#earnings-from').fill('2026-12-10');await page.locator('#earnings-to').fill('2026-12-01');
  await until(page,()=>!document.querySelector('#earnings-error').hidden);
  assert.deepEqual(await page.evaluate(()=>['#earnings-received','#earnings-total'].map(s=>document.querySelector(s).textContent)),['—','—']);
  assert.equal(await page.locator('button[aria-label="Editar acordo de Buffet Teste"]').count(),1,'com erro na consulta, o acordo continua editável');
  assert.match(plain(await page.locator('#earnings-agreement-list').innerText()),/Buffet Teste.*Paga 30 dias depois do trabalho.*Valores do período indisponíveis/);
  await page.locator('#earnings-filters label.choice:has(input[value="all"])').click();await applied(page);
  assert.equal(plain(await page.locator('#earnings-total').innerText()),totalBefore);

  // 7. Registrar os ganhos de um trabalho da agenda: a previsão vem do acordo (dia do trabalho + prazo) e a pessoa confere.
  const yesterday=await page.evaluate(day=>MetaPresentation.isoAddDays(day,-1),today);
  const made=await post(page,'/api/action',{entity:'agenda',action:'create',request_key:'agenda-'+engine+width,state:'confirmed',workplace_id:id,date:yesterday});
  assert.equal(made.status,200,JSON.stringify(made.body));
  await page.evaluate(()=>refresh());
  await until(page,day=>state.schedule.some(job=>job.date===day&&job.state==='confirmed'),yesterday);
  await page.evaluate(day=>openAgendaEditor(state.schedule.find(job=>job.date===day&&job.state==='confirmed'),true),yesterday);
  const suggested=await page.evaluate(day=>MetaPresentation.agreementDueDate(day,30),yesterday);
  assert.equal(await page.locator('#central-date').inputValue(),suggested,'previsão sugerida pelo prazo do acordo (30 dias)');
  assert.match(plain(await page.locator('#central-agreement').innerText()),/^Acordo: Paga 30 dias depois do trabalho\. Previsão sugerida: .*; confira antes de registrar\.$/);
  await page.locator('#central-place').selectOption(ids['Bar Teste']);
  assert.equal(await page.locator('#central-date').inputValue(),today,'local sem prazo no acordo: a previsão volta para hoje');
  assert.equal(await page.locator('#central-agreement').isVisible(),false);
  await page.locator('#central-place').selectOption(id);
  assert.equal(await page.locator('#central-date').inputValue(),suggested);
  assert.deepEqual(await visibleWidths(page),[],'conclusão da agenda cabe na tela');
  await page.screenshot({path:path.join(output,`${engine}-${width}-agenda-acordo.png`)});
  // A pessoa ainda pode editar: a data que ela escolheu fica, mesmo trocando o local e voltando.
  const chosen=await page.evaluate(day=>MetaPresentation.isoAddDays(day,2),suggested);
  await page.locator('#central-date').fill(chosen);
  await page.locator('#central-place').selectOption(ids['Bar Teste']);await page.locator('#central-place').selectOption(id);
  assert.equal(await page.locator('#central-date').inputValue(),chosen,'a previsão editada não é trocada pela sugestão');
  await page.locator('#central-amount').fill('250');
  const before=(await api(page)).ledger.length;
  await page.locator('#central-submit').click();
  await until(page,n=>state.ledger.length>n&&!centralBusy&&!document.querySelector('dialog[open]'),before);
  const worked=(await api(page)).ledger.find(row=>row.work_on===yesterday&&row.source==='Buffet Teste');
  assert.deepEqual([worked.status,worked.due_on,worked.amount_cents],['pending',chosen,25000],'a previsão conferida (e editada) é a gravada');

  // 7b. Revisão do PR #53: o trabalho que já tem previsão combinada (agenda com data de pagamento) sugere essa data; o acordo
  // aparece só como referência e não troca a data sozinho, nem ao trocar o local.
  const twoDaysAgo=await page.evaluate(day=>MetaPresentation.isoAddDays(day,-2),today),combined=await page.evaluate(day=>MetaPresentation.isoAddDays(day,5),today);
  const booked=await post(page,'/api/action',{entity:'agenda',action:'create',request_key:'agenda-combinada-'+engine+width,state:'confirmed',workplace_id:id,date:twoDaysAgo,amount:'250',payment_date:combined});
  assert.equal(booked.status,200,JSON.stringify(booked.body));
  await page.evaluate(()=>refresh());
  await until(page,day=>state.schedule.some(job=>job.date===day&&job.state==='confirmed'),twoDaysAgo);
  await page.evaluate(day=>openAgendaEditor(state.schedule.find(job=>job.date===day&&job.state==='confirmed'),true),twoDaysAgo);
  assert.equal(await page.locator('#central-date').inputValue(),combined,'a previsão já combinada é a sugerida, não a do acordo');
  assert.match(plain(await page.locator('#central-agreement').innerText()),/^Acordo: Paga 30 dias depois do trabalho \(referência\)\. Este trabalho já tem previsão combinada: .*; confira antes de registrar\.$/);
  await page.locator('#central-place').selectOption(ids['Bar Teste']);await page.locator('#central-place').selectOption(id);
  assert.equal(await page.locator('#central-date').inputValue(),combined,'trocar o local não troca a data combinada');
  await page.locator('#central-amount').fill('250');
  const beforeCombined=(await api(page)).ledger.length;
  await page.locator('#central-submit').click();
  await until(page,()=>!centralBusy&&!document.querySelector('dialog[open]'));
  const combinedRow=(await api(page)).ledger.find(row=>row.work_on===twoDaysAgo&&row.source==='Buffet Teste');
  assert.deepEqual([combinedRow.status,combinedRow.due_on,(await api(page)).ledger.length],['pending',combined,beforeCombined],'grava a data combinada, sem lançamento novo');

  // 7c. Revisão do PR #53: descrição, serviço e nome longos sem espaço não criam rolagem lateral na lista da área nova.
  const longWord=n=>'Palavrasemespaco'.repeat(Math.ceil(n/16)).slice(0,n);
  const longOne=await post(page,'/api/propose',{kind:'payment',income_category:'project',source:longWord(90),label:longWord(200),amounts:['10'],date:today,work_date:today,service:longWord(100)});
  assert.equal(longOne.status,200,JSON.stringify(longOne.body));
  assert.equal((await post(page,'/api/apply',{id:longOne.body.id})).status,200);
  await page.evaluate(()=>refresh());
  await until(page,word=>[...document.querySelectorAll('#earnings-rows .company-result strong')].some(e=>e.textContent===word),longWord(90));
  await applied(page);
  for(const size of mobile?[360,390,430]:[width]){
   await page.setViewportSize({width:size,height:900});await page.waitForTimeout(150);
   const scroll=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
   if(scroll>1)throw Error('texto longo criou rolagem lateral em '+size+' px: '+JSON.stringify(await layoutReport(page)));
   assert.deepEqual(await visibleWidths(page),[],'lista com texto longo cabe em '+size+' px');
  }
  await page.setViewportSize({width,height:900});

  // 8. Registros fica só com a lista: os totais por empresa saíram de lá.
  await page.locator('.view-nav [data-open-view="records"]').click();
  assert.equal(await page.locator('#income-report .report-summary, #company-results').count(),0);
  assert.equal(await page.locator('#records-earnings-entry').isVisible(),true);

  assert.deepEqual(errors,[],'sem erros de script');
  assert.deepEqual([...hosts],[new URL(server.origin).host],'só o servidor local recebeu pedidos');
  return {engine,width,agreement:'sugere data, não muda antigos',launches:2,spreadsheet:path.basename(file),pdf:engine==='chromium'};
 }finally{await browser.close();server.child.kill();fs.rmSync(server.data,{recursive:true,force:true});}
}

(async()=>{
 const results=[];
 for(const [engine,width] of [['webkit',390],['webkit',1440],['chromium',390],['chromium',1440]])results.push(await run(engine,width));
 fs.writeFileSync(path.join(output,'results.json'),JSON.stringify(results,null,2));
 console.log(JSON.stringify({cases:results.length,output}));
})().catch(e=>{console.error(e);process.exitCode=1;});
