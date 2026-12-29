/* Forma de pagamento por cliente (issue #34), de ponta a ponta no navegador.
 * Sobe o servidor da prévia local (server.py) em 127.0.0.1, porta livre, com uma base temporária e dados fictícios,
 * e usa as telas como uma pessoa usaria, em 390 px (celular) e 1440 px (computador), no WebKit e no Chrome.
 * Requer Playwright fora do projeto (ver tests/browser/mobile-layout.cjs):
 * NODE_PATH=/tmp/metas-browser/node_modules node tests/browser/clients-payment.cjs
 * Nenhuma conexão externa, credencial ou base real.
 */
const {webkit,chromium}=require('playwright');
const {spawn}=require('node:child_process');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const output=process.env.CLIENTS_QA_OUTPUT||path.join(os.tmpdir(),'minhas-metas-clientes-qa');
fs.mkdirSync(output,{recursive:true});

function startServer(){
 const data=fs.mkdtempSync(path.join(os.tmpdir(),'metas-clientes-'));
 const env={...process.env,META_AI_BACKEND:'rules'};delete env.OPENAI_API_KEY;delete env.OPENAI_MODEL;
 // Relógio fixado no servidor e no navegador (tests/browser/fixed_clock.py): o teste não depende da hora em que roda.
 const child=spawn('python3',['tests/browser/fixed_clock.py',CLOCK,'--port','0','--data',data,'--agent','rules'],{cwd:root,env,stdio:['ignore','pipe','pipe']});
 return new Promise((resolve,reject)=>{
  let out='',err='';const timer=setTimeout(()=>reject(Error('servidor não subiu: '+err)),20000);
  child.stdout.on('data',chunk=>{out+=chunk;const found=/http:\/\/127\.0\.0\.1:(\d+)/.exec(out);if(found){clearTimeout(timer);resolve({child,data,origin:found[0]});}});
  child.stderr.on('data',chunk=>{err+=chunk;});child.on('exit',code=>{clearTimeout(timer);reject(Error('servidor saiu ('+code+'): '+err));});
 });
}
// Horário de São Paulo, como o painel usa.
// Hora de partida do relógio fixado (São Paulo): BROWSER_CLOCK=2026-12-24T23:50 roda o teste nessa hora; o padrão é o meio da tarde.
const CLOCK=process.env.BROWSER_CLOCK||'2026-12-24T15:00';
const clockStart=new Date(CLOCK+':00-03:00');
// Hora da página no fuso de São Paulo (o relógio do navegador é o fixado, andando a partir de CLOCK).
const spClock=page=>page.evaluate(()=>new Intl.DateTimeFormat('en-GB',{timeZone:'America/Sao_Paulo',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date()));
const minutesOf=clock=>Number(clock.slice(0,2))*60+Number(clock.slice(3));
const plain=text=>text.replace(/\s+/g,' ').trim();
const visibleWidths=page=>page.evaluate(()=>[...document.querySelectorAll('main,header,nav,dialog[open],dialog[open] input,dialog[open] select,dialog[open] textarea,dialog[open] .choice span,dialog[open] button')]
 .filter(e=>e.getClientRects().length).filter(e=>{const r=e.getBoundingClientRect();return r.left< -1||r.right>innerWidth+1;}).map(e=>e.id||e.className||e.tagName));

// A página roda com a política de segurança real do servidor (sem eval): em vez de waitForFunction, a conferência
// é feita por page.evaluate a cada 100 ms.
async function until(page,predicate,arg,timeout=45000){
 const limit=Date.now()+timeout;
 while(!(await page.evaluate(predicate,arg))){if(Date.now()>limit)throw Error('Tempo esgotado esperando: '+predicate);await page.waitForTimeout(100);}
}
// Diagnóstico de layout, para quando a conferência de rolagem lateral falha com a máquina carregada (revisão da #29).
const layoutReport=page=>page.evaluate(()=>({mode:document.documentElement.dataset.displayMode,width:innerWidth,scroll:document.documentElement.scrollWidth-innerWidth,
 sheets:[...document.styleSheets].map(s=>{let n=-1;try{n=s.cssRules.length;}catch{}return (s.href||'inline').replace(location.origin,'')+':'+n;}),
 tab:(t=>t&&{display:getComputedStyle(t).display,parent:t.parentElement?.className})(document.querySelector('#open-earnings')),
 wide:[...document.querySelectorAll('body *')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().right>innerWidth+1).slice(0,8)
  .map(e=>(e.id?'#'+e.id:e.tagName.toLowerCase()+'.'+[...e.classList].join('.'))+' '+Math.round(e.getBoundingClientRect().right))})).then(found=>({...found,failed:page.failedRequests||[]}));
async function ready(page){
 // Se o painel não subir, o erro diz o que faltou e quais pedidos falharam (máquina carregada já derrubou um arquivo estático).
 try{await until(page,()=>typeof state!=='undefined'&&!!state&&document.querySelector('#hero-guaranteed')?.dataset.cents!==undefined);}
 catch(error){
  const seen=await page.evaluate(()=>({readyState:document.readyState,state:typeof state!=='undefined'&&!!state,hero:document.querySelector('#hero-guaranteed')?.dataset.cents??null,error:document.querySelector('#report-error,.load-error')?.textContent||''}));
  throw Error('o painel não subiu: '+JSON.stringify({...seen,failed:page.failedRequests||[],errors:page.pageErrors||[]}));
 }
 await page.waitForTimeout(300);
 if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
 if(await page.locator('#assistant-panel').isVisible())await page.locator('#close-assistant').click();
 await page.evaluate(()=>document.querySelector('#opening-teaser')?.remove());
}
async function view(page,name){
 const tab=page.locator(`.view-nav [data-open-view="${name}"]`);
 if(await tab.isVisible())await tab.click();else await page.evaluate(v=>showView(v),name);
}
async function settle(page){await until(page,()=>!centralBusy&&!document.querySelector('dialog[open]'));}

async function addClient(page,{category,name,mode,amount,varies=false},label){
 await view(page,'settings');await page.locator('#new-place').click();
 assert.equal(await page.locator('#place-dialog').isVisible(),true);
 // Nada vem marcado em "Como paga?" e nenhum campo de valor aparece antes da escolha.
 assert.equal(await page.locator('input[name="place-mode"]:checked').count(),0);
 assert.equal(await page.locator('#place-amount-field').isVisible(),false);
 assert.equal(await page.locator('#place-varies-field').isVisible(),false);
 await page.locator(`#place-dialog label.choice:has(input[name="place-category"][value="${category}"])`).click();
 await page.locator('#place-name').fill(name);
 await page.locator(`#place-dialog label.choice:has(input[name="place-mode"][value="${mode}"])`).click();
 assert.equal(await page.locator('#place-amount-field').isVisible(),true);
 assert.equal(plain(await page.locator('#place-amount-label').innerText()),label);
 assert.equal(await page.locator('#place-varies-field').isVisible(),mode==='fixed','“Varia” só em valor fixo');
 if(varies){await page.locator('#place-varies').check();assert.equal(await page.locator('#place-amount-field').isVisible(),false);}
 else await page.locator('#place-amount').fill(amount);
 assert.deepEqual(await visibleWidths(page),[],name+': o formulário cabe na tela');
 await page.locator('#place-submit').click();
 await until(page,n=>state.workplaces.some(p=>p.name===n),name);await settle(page);
}

async function run(engine,width){
 const server=await startServer();
 const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
 const context=await browser.newContext({viewport:{width,height:900},isMobile:width<1024,hasTouch:width<1024,reducedMotion:'reduce'});
 await context.clock.install({time:clockStart});await context.clock.resume();
 const page=await context.newPage(),errors=[];page.pageErrors=errors;page.on('pageerror',e=>errors.push(e.message));
 page.failedRequests=[];page.on('requestfailed',r=>page.failedRequests.push(r.url()+' '+(r.failure()?.errorText||'')));
 const hosts=new Set();page.on('request',r=>hosts.add(new URL(r.url()).host));
 try{
  await page.goto(server.origin+'/');await ready(page);
  const api=()=>page.evaluate(()=>fetch('/api/state').then(r=>r.json()));

  // 1. Cadastro: por hora e valor fixo, nos dois tipos.
  await addClient(page,{category:'project',name:'Cliente Exemplo',mode:'hourly',amount:'80,00'},'Valor da hora (R$)');
  await addClient(page,{category:'project',name:'Estudio Fixo',mode:'fixed',amount:'1.500,00'},'Valor combinado por entrega (R$)');
  await addClient(page,{category:'freelance',name:'Bar Teste',mode:'hourly',amount:'30,00'},'Valor da hora (R$)');
  await addClient(page,{category:'freelance',name:'Buffet Teste',mode:'fixed',varies:true},'Valor combinado por trabalho (R$)');
  let places=(await api()).workplaces.filter(p=>!['rt166','aplus'].includes(p.id)).map(p=>[p.name,p.category,p.mode,p.amount_cents]).sort();
  assert.deepEqual(places,[['Bar Teste','freelance','hourly',3000],['Buffet Teste','freelance','fixed',0],['Cliente Exemplo','project','hourly',8000],['Estudio Fixo','project','fixed',150000]]);
  await view(page,'settings');
  const list=plain(await page.locator('#places').innerText());
  for(const piece of ['Freelance','Projeto','Cliente Exemplo','R$ 80,00/h','R$ 1.500,00/entrega','Valor fixo a combinar'])assert(list.includes(piece),piece);
  assert.equal(await page.locator('#places .client-edit').count(),6);
  assert.deepEqual(await visibleWidths(page),[],'lista de clientes cabe na tela');
  await page.screenshot({path:path.join(output,`${engine}-${width}-clientes.png`),fullPage:false});

  // 2. Contador de projeto por hora: escolher o trabalho, ver a forma de pagamento, iniciar e encerrar.
  await view(page,'agenda');await page.locator('#shift-button').click();
  const options=await page.locator('#shift-place option').allInnerTexts();
  assert.deepEqual(options.map(plain),['Escolha o trabalho','Bar Teste','RT166','Cliente Exemplo']);  // só clientes por hora: valor fixo não tem turno
  assert.deepEqual(await page.locator('#shift-place optgroup').evaluateAll(groups=>groups.map(g=>g.label)),['Freelance','Projeto por hora']);
  assert.equal(plain(await page.locator('#shift-pay-line').innerText()),'Escolha o trabalho para ver como ele paga.');
  await page.locator('#shift-place').selectOption({label:'Cliente Exemplo'});
  assert.equal(plain(await page.locator('#shift-pay-line').innerText()),'Projeto · Por hora: R$ 80,00/h');
  assert.equal(await page.locator('#fixed-amount-field').isVisible(),false);
  const now=await spClock(page),startMinutes=Math.max(0,minutesOf(now)-125),start=String(Math.floor(startMinutes/60)).padStart(2,'0')+':'+String(startMinutes%60).padStart(2,'0');
  await page.locator('#shift-time').fill(start);
  assert.deepEqual(await visibleWidths(page),[],'contador cabe na tela');
  await page.screenshot({path:path.join(output,`${engine}-${width}-contador.png`)});
  await page.locator('#shift-submit').click();
  await until(page,()=>state.active_shift?.source==='Cliente Exemplo');await settle(page);
  assert.match(plain(await page.locator('#shift-content').innerText()),/Projeto por hora: \dh\d\d × R\$ 80,00\/h/);
  await page.locator('#shift-button').click();
  const end=await spClock(page);await page.locator('#shift-time').fill(end);await page.locator('#shift-submit').click();
  await until(page,()=>!state.active_shift);await settle(page);
  let state=await api();const minutes=minutesOf(end)-startMinutes;
  const hours=state.ledger.find(r=>r.label.startsWith('Horas de'));
  assert.equal(hours.source,'Cliente Exemplo');assert.equal(hours.income_category,'project');assert.equal(hours.status,'pending');
  assert.equal(hours.amount_cents,Math.floor((2*minutes*8000+60)/120));
  assert.equal(state.monthly_pending_cents,0,'horas de projeto ficam fora da meta mensal de freelance');

  // 3. Lançamento manual: entrega de projeto de valor fixo, horas de cliente por hora e cliente novo cadastrado junto.
  const launch=async(shortcut,fill)=>{
   await page.locator('#quick-add').click();await page.locator('#'+shortcut).click();
   assert.equal(await page.locator('#job-dialog').isVisible(),true);
   await fill();assert.deepEqual(await visibleWidths(page),[],'lançamento cabe na tela');
   const count=(await api()).ledger.length;await page.locator('#job-form button[type="submit"]').click();
   await until(page,n=>state.ledger.length>n,count);await settle(page);return (await api()).ledger[0];
  };
  let entry=await launch('quick-project',async()=>{
   assert.equal(await page.locator('#job-source').isVisible(),false,'projeto escolhe o cliente na lista');
   await page.locator('#job-client').selectOption({label:'Estudio Fixo'});
   assert.equal(plain(await page.locator('#job-client-pay').innerText()),'Valor fixo por entrega: R$ 1.500,00');
   assert.equal(await page.locator('#job-value').inputValue(),'1.500,00','valor combinado já preenchido, no formato brasileiro (issue #89)');
   assert.equal(await page.locator('#job-hours-field').isVisible(),false);
   assert.equal(plain(await page.locator('#job-label-text').innerText()),'Entrega');
   await page.locator('#job-label').fill('Etapa 1');await page.locator('#job-status').selectOption('pending');
  });
  assert.deepEqual([entry.source,entry.label,entry.amount_cents,entry.income_category],['Estudio Fixo','Etapa 1',150000,'project']);
  entry=await launch('quick-project',async()=>{
   await page.locator('#job-client').selectOption({label:'Cliente Exemplo'});
   assert.equal(await page.locator('#job-value-field').isVisible(),false,'cliente por hora informa horas');
   assert.equal(await page.locator('#job-hours-field').isVisible(),true);
   await page.locator('#job-hours').fill('3:30');
   assert.equal(plain(await page.locator('#job-hours-preview').innerText()),'3h30 × R$ 80,00 = R$ 280,00');
   await page.locator('#job-hours').fill('25');
   assert.match(plain(await page.locator('#job-hours-preview').innerText()),/Confira as horas/);
   await page.locator('#job-hours').fill('3,5');
   assert.equal(plain(await page.locator('#job-hours-preview').innerText()),'3h30 × R$ 80,00 = R$ 280,00');
   await page.screenshot({path:path.join(output,`${engine}-${width}-horas.png`)});
   await page.locator('#job-label').fill('Horas de suporte');await page.locator('#job-status').selectOption('pending');
  });
  assert.deepEqual([entry.source,entry.amount_cents,entry.income_category],['Cliente Exemplo',28000,'project']);
  entry=await launch('quick-receive',async()=>{
   await page.locator('#job-client').selectOption('new');
   assert.equal(await page.locator('#job-new-client').isVisible(),true);
   assert.equal(await page.locator('#job-rate-field').isVisible(),false,'nenhum valor antes de dizer como paga');
   await page.locator('#job-source').fill('Cafe Novo');
   await page.locator('#job-new-client label.choice:has(input[value="hourly"])').click();
   assert.equal(plain(await page.locator('#job-rate-label').innerText()),'Valor da hora (R$)');
   assert.equal(await page.locator('#job-varies-field').isVisible(),false);
   await page.locator('#job-rate').fill('40,00');await page.locator('#job-hours').fill('2');
   assert.equal(plain(await page.locator('#job-hours-preview').innerText()),'2h00 × R$ 40,00 = R$ 80,00');
   await page.locator('#job-label').fill('Evento fictício');
  });
  assert.deepEqual([entry.source,entry.amount_cents,entry.income_category,entry.status],['Cafe Novo',8000,'freelance','received']);
  assert.deepEqual((await api()).workplaces.filter(p=>p.name==='Cafe Novo').map(p=>[p.category,p.mode,p.amount_cents]),[['freelance','hourly',4000]]);
  // Revisão 3.5.0: RT166 paga por hora e comissão. Horas × valor da hora deixariam a comissão de fora: o valor vai em reais.
  entry=await launch('quick-receive',async()=>{
   await page.locator('#job-client').selectOption({label:'RT166'});
   assert.equal(await page.locator('#job-hours-field').isVisible(),false,'cliente com comissão não lança por horas');
   assert.equal(await page.locator('#job-hours-toggle').isVisible(),false);
   assert.equal(await page.locator('#job-value-field').isVisible(),true);
   assert.match(plain(await page.locator('#job-client-pay').innerText()),/Paga comissão: informe o valor em reais, com a comissão\./);
   await page.locator('#job-value').fill('520,00');await page.locator('#job-label').fill('Turno com comissão');
  });
  assert.deepEqual([entry.source,entry.amount_cents,entry.income_category,entry.status],['RT166',52000,'freelance','received']);

  // 3a. Issue #89: o valor é formatado no padrão brasileiro enquanto a pessoa digita, e o valor gravado é o mesmo de antes.
  const posted=[];const onPost=r=>{if(r.method()==='POST')posted.push(r.postData()||'');};page.on('request',onPost);
  entry=await launch('quick-receive',async()=>{
   await page.locator('#job-client').selectOption({label:'RT166'});
   const value=page.locator('#job-value'),caret=()=>value.evaluate(e=>e.selectionStart);
   assert.equal(await value.getAttribute('inputmode'),'decimal','teclado numérico no celular');
   await value.click();await value.pressSequentially('20000');
   assert.equal(await value.inputValue(),'20.000','milhar enquanto digita');assert.equal(await caret(),6);
   await page.locator('#job-label').click();
   assert.equal(await value.inputValue(),'20.000,00','sair do campo completa os centavos');
   // Editar no meio: cursor depois do 2, digita 5 e apaga; o cursor fica no lugar.
   await value.evaluate(e=>{e.focus();e.setSelectionRange(1,1);});await page.keyboard.press('5');
   assert.equal(await value.inputValue(),'250.000,00');assert.equal(await caret(),2);
   await page.keyboard.press('Backspace');assert.equal(await value.inputValue(),'20.000,00');assert.equal(await caret(),1);
   // Backspace logo depois do ponto do milhar apaga o dígito antes dele, sem travar.
   await value.evaluate(e=>e.setSelectionRange(3,3));await page.keyboard.press('Backspace');
   assert.equal(await value.inputValue(),'2.000,00');assert.equal(await caret(),1);
   // Vírgula começa os centavos (no máximo dois); o ponto digitado segue a regra de colar ao sair (1 ou 2 dígitos: decimal).
   await value.fill('');await value.pressSequentially('1500,257');assert.equal(await value.inputValue(),'1.500,25');
   await value.fill('');await value.pressSequentially('1500.5');assert.equal(await value.inputValue(),'1500.5');
   await page.locator('#job-label').click();assert.equal(await value.inputValue(),'1.500,50');
   // Colar: os cinco formatos da issue sobre o campo todo selecionado.
   for(const [text,shown] of [['20.000,00','20.000,00'],['20000','20.000,00'],['R$ 20.000','20.000,00'],['20000.50','20.000,50'],['20.000','20.000,00']]){
    const got=await value.evaluate((e,t)=>{e.focus();e.select();const data=new DataTransfer();data.setData('text/plain',t);
     e.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));return e.value;},text);
    assert.equal(got,shown,'colar '+text);
   }
   // Outro dia de trabalho: o mesmo cliente e dia do lançamento anterior faria a pergunta "É o mesmo trabalho?".
   await page.locator('#job-label').fill('Valor formatado');await page.locator('#job-work-date').fill('2026-12-20');
  });
  page.off('request',onPost);
  assert.deepEqual([entry.source,entry.amount_cents,entry.status],['RT166',2000000,'received'],'gravado com os centavos certos');
  const sent=posted.map(body=>{try{return JSON.parse(body);}catch{return null;}}).filter(body=>JSON.stringify(body||'').includes('Valor formatado'));
  assert(sent.length>0,'o lançamento foi enviado');
  assert(sent.some(body=>JSON.stringify(body).includes('"20.000,00"')),'vai o texto do campo, que o servidor lê como antes: '+JSON.stringify(sent));
  // Simulação (começa em "0,00"): o primeiro dígito substitui o zero e a prévia acompanha a digitação.
  await view(page,'analysis');const sim=page.locator('#simulation');
  assert.equal(await sim.inputValue(),'0,00');await sim.click();await sim.evaluate(e=>e.setSelectionRange(e.value.length,e.value.length));
  const simBefore=await page.evaluate(()=>simulationExtra());await sim.pressSequentially('1500');
  assert.equal(await sim.inputValue(),'1.500');assert.equal(await page.evaluate(()=>simulationExtra()),simBefore+150000);
  await page.locator('#year-pace').click();assert.equal(await sim.inputValue(),'1.500,00');
  await page.locator('#simulation-shortcuts button',{hasText:'Zerar simulação'}).first().click();assert.equal(await sim.inputValue(),'0,00');

  // 3b. Issue #45: cliente cadastrado também mostra "Por hora" / "Valor fixo", com a forma do cadastro marcada. Trocar avisa
  // que muda a forma do cliente dali em diante; o cadastro muda antes do lançamento, que já segue a forma nova.
  entry=await launch('quick-receive',async()=>{
   await page.locator('#job-client').selectOption({label:'Bar Teste'});
   assert.equal(await page.locator('#job-new-client').isVisible(),true,'a escolha aparece para o cliente cadastrado');
   assert.equal(await page.locator('#job-new-client input[value="hourly"]').isChecked(),true);
   assert.equal(await page.locator('#job-rate').inputValue(),'30,00','valor da hora do cadastro');
   assert.equal(plain(await page.locator('#job-client-pay').innerText()),'Por hora: R$ 30,00/h');
   await page.locator('#job-client').selectOption({label:'Buffet Teste'});
   assert.equal(await page.locator('#job-new-client input[value="fixed"]').isChecked(),true);
   assert.equal(await page.locator('#job-rate-field').isVisible(),false);
   await page.locator('#job-new-client label.choice:has(input[value="hourly"])').click();
   assert.equal(await page.locator('#job-rate-field').isVisible(),true);
   assert.match(plain(await page.locator('#job-client-pay').innerText()),/Isso muda a forma de pagamento de Buffet Teste daqui em diante: este lançamento e os próximos seguem a nova forma\. Lançamentos antigos não mudam\./);
   await page.locator('#job-rate').fill('35,00');await page.locator('#job-hours').fill('2');
   assert.equal(plain(await page.locator('#job-hours-preview').innerText()),'2h00 × R$ 35,00 = R$ 70,00');
   await page.screenshot({path:path.join(output,`${engine}-${width}-troca-forma.png`)});
   await page.locator('#job-label').fill('Evento por hora');
  });
  assert.deepEqual([entry.source,entry.amount_cents,entry.income_category],['Buffet Teste',7000,'freelance']);
  assert.deepEqual((await api()).workplaces.filter(p=>p.name==='Buffet Teste').map(p=>[p.mode,p.amount_cents]),[['hourly',3500]]);
  // "Agendar freelance" pergunta a forma também: por hora pede o valor da hora e esconde o valor fechado.
  await page.locator('#quick-add').click();await page.locator('#quick-schedule').click();
  assert.equal(await page.locator('#schedule-dialog').isVisible(),true);
  assert.equal(await page.locator('#agenda-pay').isVisible(),false,'sem cliente, sem pergunta');
  await page.locator('#agenda-place').selectOption({label:'Bar Teste'});
  assert.equal(await page.locator('#agenda-pay input[value="hourly"]').isChecked(),true);
  assert.equal(await page.locator('#agenda-rate').inputValue(),'30,00');
  assert.equal(await page.locator('#agenda-amount-field').isVisible(),false);
  await page.locator('#agenda-pay label.choice:has(input[value="fixed"])').click();
  assert.equal(await page.locator('#agenda-rate-field').isVisible(),false);
  assert.equal(await page.locator('#agenda-amount-field').isVisible(),true);
  assert.match(plain(await page.locator('#agenda-pay-note').innerText()),/^Isso muda a forma de pagamento de Bar Teste daqui em diante/);
  assert.deepEqual(await visibleWidths(page),[],'agendamento cabe na tela');
  await page.screenshot({path:path.join(output,`${engine}-${width}-agendar.png`)});
  await page.locator('#schedule-dialog .close-dialog').click();
  assert.deepEqual((await api()).workplaces.filter(p=>p.name==='Bar Teste').map(p=>[p.mode,p.amount_cents]),[['hourly',3000]],'fechar sem salvar não muda o cadastro');

  // 4. Alterar a forma de pagamento sem mudar o que já existe.
  state=await api();const before=JSON.stringify(state.ledger);
  await view(page,'settings');await page.locator('button[aria-label="Alterar forma de pagamento de Cliente Exemplo"]').click();
  assert.equal(plain(await page.locator('#place-heading').innerText()),'Cliente Exemplo · forma de pagamento');
  assert.equal(await page.locator('#place-category-field').isVisible(),false);
  assert.equal(await page.locator('#place-name-field').isVisible(),false);
  assert.equal(await page.locator('input[name="place-mode"][value="hourly"]').isChecked(),true);
  assert.equal(await page.locator('#place-amount').inputValue(),'80,00');
  assert.match(plain(await page.locator('#place-note').innerText()),/vale só para o que for lançado depois/);
  await page.locator('#place-amount').fill('100,00');
  assert.deepEqual(await visibleWidths(page),[],'alteração cabe na tela');
  await page.screenshot({path:path.join(output,`${engine}-${width}-alterar.png`)});
  await page.locator('#place-submit').click();
  await until(page,()=>state.workplaces.find(p=>p.name==='Cliente Exemplo')?.amount_cents===10000);await settle(page);
  state=await api();
  assert.equal(JSON.stringify(state.ledger),before,'nenhum lançamento mudou');
  assert(plain(await page.locator('#places').innerText()).includes('R$ 100,00/h'));

  // 5. Revisão: nome com uma palavra longa, sem espaço (site, e-mail; o servidor aceita até 100 caracteres). O título do
  // diálogo alargava o diálogo, que abria rolado para o lado e escondia o formulário. No celular, conferido também em 360 px.
  if(width<1024)await page.setViewportSize({width:360,height:900});
  const longName='contato@restauranteexemplo.com.br'+'x'.repeat(67);
  const added=await page.evaluate(name=>fetch('/api/workplaces',{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},
   body:JSON.stringify({name,category:'freelance',mode:'hourly',amount:'50'})}).then(r=>r.status),longName);
  assert.equal(added,200);
  await page.evaluate(()=>refresh());await until(page,n=>state.workplaces.some(p=>p.name===n),longName);
  await view(page,'settings');await page.locator(`button[aria-label="Alterar forma de pagamento de ${longName}"]`).click();
  const fit=await page.evaluate(()=>{const d=document.querySelector('#place-dialog'),h=document.querySelector('#place-heading').getBoundingClientRect(),r=d.getBoundingClientRect();
   return {overflow:d.scrollWidth-d.clientWidth,scrollLeft:d.scrollLeft,headingInside:h.left>=r.left-1&&h.right<=r.right+1,page:document.documentElement.scrollWidth-document.documentElement.clientWidth};});
  if(fit.page)console.error('rolagem lateral na página: '+JSON.stringify(await layoutReport(page)));
  assert.deepEqual(fit,{overflow:0,scrollLeft:0,headingInside:true,page:0},'o título quebra a linha e o diálogo não rola para o lado');
  assert.deepEqual(await visibleWidths(page),[],'formulário com nome longo cabe na tela');
  assert.equal(await page.locator('#place-submit').isVisible(),true);
  await page.screenshot({path:path.join(output,`${engine}-${width}-nome-longo.png`)});
  await page.locator('#place-dialog .close-dialog').click();

  // 6. Revisão da #89: cada passo reprovava com o código do commit 2d03826.
  const newFixedClient=async name=>{
   await view(page,'settings');await page.locator('#new-place').click();
   await page.locator('#place-dialog label.choice:has(input[name="place-category"][value="project"])').click();
   await page.locator('#place-name').fill(name);
   await page.locator('#place-dialog label.choice:has(input[name="place-mode"][value="fixed"])').click();
   const amount=page.locator('#place-amount');await amount.click();return amount;
  };
  const savedCents=async name=>{await page.locator('#place-submit').click();await until(page,n=>state.workplaces.some(p=>p.name===n),name);await settle(page);
   return page.evaluate(n=>state.workplaces.find(p=>p.name===n).amount_cents,name);};
  const caretOf=locator=>locator.evaluate(e=>e.selectionStart);
  // 6a. Ponto digitado tecla a tecla: "1.500,00" (o placeholder do campo) e "20.000" gravam os centavos de antes da #89.
  let amount=await newFixedClient('Digitado Ponto');
  assert.equal(await amount.getAttribute('placeholder'),'1.500,00');
  await page.keyboard.type('1.500,00');assert.equal(await amount.inputValue(),'1.500,00','ponto digitado não vira vírgula');
  assert.equal(await savedCents('Digitado Ponto'),150000,'1.500,00 digitado grava R$ 1.500,00');
  amount=await newFixedClient('Digitado Milhar');await page.keyboard.type('20.000');
  assert.equal(await savedCents('Digitado Milhar'),2000000,'20.000 digitado grava R$ 20.000,00');
  amount=await newFixedClient('Digitado Decimal');await page.keyboard.type('20000.50');
  await page.locator('#place-name').click();assert.equal(await amount.inputValue(),'20.000,50','ponto com 2 dígitos depois é decimal');
  assert.equal(await savedCents('Digitado Decimal'),2000050);
  // 6b. Desfazer e refazer: um passo de cada vez, o cursor fica onde estava.
  amount=await newFixedClient('Desfazer Teste');await page.keyboard.type('20000');
  assert.deepEqual([await amount.inputValue(),await caretOf(amount)],['20.000',6]);
  await page.keyboard.press('ControlOrMeta+z');assert.deepEqual([await amount.inputValue(),await caretOf(amount)],['2.000',5],'Cmd/Ctrl+Z desfaz a última tecla');
  await page.keyboard.press('ControlOrMeta+z');assert.deepEqual([await amount.inputValue(),await caretOf(amount)],['200',3]);
  await page.keyboard.press('ControlOrMeta+Shift+z');assert.deepEqual([await amount.inputValue(),await caretOf(amount)],['2.000',5],'refazer');
  await page.keyboard.press('ControlOrMeta+Shift+z');assert.deepEqual([await amount.inputValue(),await caretOf(amount)],['20.000',6]);
  // 6c. Dígito no meio dos centavos completos: recusado, sem trocar o valor nem mover o cursor.
  await page.keyboard.type(',05');assert.equal(await amount.inputValue(),'20.000,05');
  await amount.evaluate(e=>e.setSelectionRange(7,7));await page.keyboard.press('7');
  assert.deepEqual([await amount.inputValue(),await caretOf(amount)],['20.000,05',7],'o 5 não some');
  // 6d. Backspace logo depois da vírgula descarta os centavos, sem multiplicar o valor por 100.
  await page.keyboard.press('Backspace');assert.deepEqual([await amount.inputValue(),await caretOf(amount)],['20.000',6]);
  assert.equal(await savedCents('Desfazer Teste'),2000000,'grava R$ 20.000,00, não R$ 2.000.000,00');
  // 6e. Colar só dígitos num campo que já tem valor: a simulação ("0,00") conta como vazia e o que não cabe substitui o campo.
  const paste=(locator,text,at)=>locator.evaluate((e,[t,at])=>{e.focus();const p=at==='end'?e.value.length:at;e.setSelectionRange(p,p);const data=new DataTransfer();data.setData('text/plain',t);
   e.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));return e.value;},[text,at]);
  await view(page,'analysis');const simulation=page.locator('#simulation');const base=await page.evaluate(()=>simulationExtra());
  assert.equal(await simulation.inputValue(),'0,00');
  assert.equal(await paste(simulation,'1500','end'),'1.500,00','cursor no fim');assert.equal(await page.evaluate(()=>simulationExtra()),base+150000);
  await page.locator('#simulation-shortcuts button',{hasText:'Zerar simulação'}).first().click();
  assert.equal(await paste(simulation,'1500',0),'1.500,00','cursor no início');assert.equal(await page.evaluate(()=>simulationExtra()),base+150000);
  assert.equal(await paste(simulation,'4500','end'),'4.500,00','centavos completos: o colado substitui');assert.equal(await page.evaluate(()=>simulationExtra()),base+450000);
  await page.locator('#simulation-shortcuts button',{hasText:'Zerar simulação'}).first().click();
  // 6f. Meta geral, "mesmo valor para todos os meses": os meses ficam com o valor completo, como o campo de origem.
  await page.evaluate(()=>openGeneralGoal());await page.evaluate(()=>{$('general-goal-monthly').open=true;});
  const all=page.locator('#general-goal-monthly-all');await all.click();await page.keyboard.type('3000,5');await page.locator('#general-goal-amount').click();
  assert.equal(await all.inputValue(),'3.000,50');
  const months=await page.locator('#general-goal-monthly-list input').evaluateAll(list=>list.map(i=>i.value));
  assert(months.length>0&&months.every(v=>v==='3.000,50'),'meses: '+JSON.stringify(months));
  await page.evaluate(()=>$('general-goal-dialog').close());

  assert.deepEqual(errors,[],'sem erros de script');
  assert.deepEqual([...hosts],[new URL(server.origin).host],'só o servidor local recebeu pedidos');
  return {engine,width,clients:5,counter:'projeto por hora',manual:['entrega de valor fixo','horas','cliente novo'],edit:'sem mudar lançamentos'};
 }finally{await browser.close();server.child.kill();fs.rmSync(server.data,{recursive:true,force:true});}
}

(async()=>{
 const results=[];
 for(const [engine,width] of [['webkit',390],['webkit',1440],['chromium',390],['chromium',1440]]){try{results.push(await run(engine,width));}catch(error){error.message=engine+' '+width+': '+error.message;throw error;}}
 fs.writeFileSync(path.join(output,'results.json'),JSON.stringify(results,null,2));
 console.log(JSON.stringify({cases:results.length,output}));
})().catch(e=>{console.error(e);process.exitCode=1;});
