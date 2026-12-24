/* Optional visual regression check. Use a temporary Playwright installation:
 * npm install --prefix /tmp/metas-browser playwright
 * NODE_PATH=/tmp/metas-browser/node_modules node tests/browser/mobile-layout.cjs
 * Browser binaries: /tmp/metas-browser/node_modules/.bin/playwright install webkit
 * Synthetic data only; no production connection, credentials or mutations.
 */
const {webkit,chromium}=require('playwright');
const {spawnSync,execFileSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),http=require('node:http');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const output=process.env.MOBILE_QA_OUTPUT||'/tmp/minhas-metas-mobile-qa';
fs.mkdirSync(output,{recursive:true});
const generated=spawnSync('python3',['-c',`
import json,tempfile
from pathlib import Path
from domain import Store
c=json.loads(Path('config.example.json').read_text())
c.update(owner='Pessoa de teste',seed=[],schedule=[],monthly_goals={'2026-12':300000})
with tempfile.TemporaryDirectory() as d:
 s=Store(d,c)
 for kind,cat,src,amount,date in [('payment','salary','Empresa Exemplo','8500,00','2026-12-05'),('pending','project','Projeto Exemplo','2400,00','2026-12-20'),('scheduled','freelance','Evento Exemplo','250,00','2026-12-18')]:
  p=s.proposal(dict(kind=kind,income_category=cat,source=src,label='Registro ficticio de teste',amounts=[amount],date=date,work_date='2026-12-18' if cat=='freelance' else None));s.apply(p)
 data=s.snapshot('2026-12-12');data.update(ai_available=False,ai_connected=False,ai_backend='rules')
 print(json.dumps(data))
`],{cwd:root,encoding:'utf8'});
assert.equal(generated.status,0,generated.stderr);
const state=JSON.parse(generated.stdout);
const openBrowsers=[];
const baselineRef=process.env.MOBILE_BASE_REF;
let writes=0,dayOpenings=0,openingFirst=false;
// handle fica separado do servidor para o mesmo roteiro poder ser exercitado sem abrir porta (interceptando as requisições).
const handle=(req,res)=>{
 // A abertura do dia é pedida a cada carregamento do painel: não é um lançamento. O servidor de mentira diz que não é o
 // primeiro acesso, a não ser no caso que testa a abertura. Qualquer outro envio continua contando como escrita.
 if(req.method==='POST'&&req.url.split('?')[0]==='/api/day-open'){dayOpenings++;res.setHeader('Content-Type','application/json');res.end(JSON.stringify(openingFirst?{ok:true,first:true,greeting:'Bom dia, Pessoa de teste!',text:'Bom dia, Pessoa de teste!\nVamos fazer algum registro hoje ou veio só conferir?',options:[]}:{ok:true,first:false}));return;}
 if(req.method!=='GET'){writes++;res.writeHead(405);res.end();return;}
 if(req.url.startsWith('/api/')){res.setHeader('Content-Type','application/json');res.end(JSON.stringify(state));return;}
 const name=decodeURIComponent(req.url.split('?')[0]).replace(/^\//,'')||'index.html';
 const file=path.join(root,'static',name);
 if(!file.startsWith(path.join(root,'static')+path.sep)||!fs.existsSync(file)){res.writeHead(404);res.end();return;}
 let body=fs.readFileSync(file);
 if(baselineRef&&['display-mode.js','display-mode.css'].includes(name))body=execFileSync('git',['show',`${baselineRef}:static/${name}`],{cwd:root});
 if(name==='index.html')body=body.toString().replace('</head>','<script src="/cloud.js" defer></script></head>');
 res.setHeader('Content-Type',({'.html':'text/html','.js':'text/javascript','.css':'text/css','.png':'image/png'})[path.extname(name)]||'application/octet-stream');res.end(body);
};
const server=http.createServer(handle);
const visibleWidths=async page=>page.evaluate(()=>{
 const width=innerWidth;
 return [...document.querySelectorAll('main,header,nav,dialog[open],dialog[open] input,dialog[open] select,dialog[open] textarea')].filter(e=>e.getClientRects().length).filter(e=>{
  const r=e.getBoundingClientRect();return r.left< -1||r.right>width+1;
 }).map(e=>e.id||e.className||e.tagName);
});
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const origin=`http://127.0.0.1:${server.address().port}`;
 const cases=[['webkit',320],['webkit',375],['webkit',390],['webkit',430],['webkit',600],['webkit',768],['webkit',1024],['webkit',1440],['chromium',390],['chromium',1440]];
 const results=[];

 for(const [engine,width] of cases){
  const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
  openBrowsers.push(browser);
  const context=await browser.newContext({viewport:{width,height:844},isMobile:width<=1023,hasTouch:width<=1023,reducedMotion:'reduce'});
  if(baselineRef)await context.addInitScript(()=>localStorage.setItem('meta-ui:display-mode',innerWidth<=1023?'mobile':'desktop'));
  const page=await context.newPage(),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto(origin+'/index.html');
  await page.waitForFunction(()=>document.querySelector('#hero-guaranteed')?.dataset.cents==='1115000');
  await page.waitForTimeout(200);
  if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
  const financial=await page.locator('#hero-guaranteed').innerText();
  const mode=await page.locator('html').getAttribute('data-display-mode');
  assert.equal(mode,width<=1023?'mobile':'desktop');
  if(width===390||width===1440)await page.screenshot({path:path.join(output,`${baselineRef?'before':'after'}-${engine}-${width}.png`)});
  if(baselineRef){results.push({engine,width,mode,baseline:true});await browser.close();continue;}
  if(width<=1023){
   assert.equal(await page.locator('#assistant-fab').isVisible(),false);
   assert.equal(await page.locator('#display-mode-toggle').evaluate(e=>getComputedStyle(e).position),'static');
   assert(await page.locator('#open-assistant').isVisible());
   assert.equal(await page.locator('#hero-guaranteed').evaluate(e=>e.scrollWidth<=e.clientWidth),true,'main amount fits');
   for(const percent of ['0,0%','82,1%','100,0%']){
    const geometry=await page.locator('.goal-ring').evaluate((ring,value)=>{
     const svg=ring.querySelector('svg'),number=ring.querySelector('strong'),caption=ring.querySelector('span');number.textContent=value;
     const svgBox=svg.getBoundingClientRect(), captionBox=caption.getBoundingClientRect();
     const range=document.createRange();range.selectNodeContents(number);const numberBox=range.getBoundingClientRect();
     const cx=svgBox.left+svgBox.width/2,cy=svgBox.top+svgBox.height/2;
     const maxRadius=Math.max(...[[numberBox.left,numberBox.top],[numberBox.right,numberBox.top],[numberBox.left,numberBox.bottom],[numberBox.right,numberBox.bottom]].map(([x,y])=>Math.hypot(x-cx,y-cy)));
     return {maxRadius,innerRadius:svgBox.width*(46/120),captionBelow:captionBox.top>=svgBox.bottom+2,captionWithin:captionBox.left>=ring.getBoundingClientRect().left&&captionBox.right<=ring.getBoundingClientRect().right};
    },percent);
    assert(geometry.maxRadius<geometry.innerRadius,`${engine} ${width}: ${percent} touches progress stroke`);
    assert(geometry.captionBelow&&geometry.captionWithin,`${engine} ${width}: caption must be outside progress ring`);
   }
   await page.reload();await page.waitForFunction(()=>document.querySelector('#hero-guaranteed')?.dataset.cents==='1115000');
   if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
  }
  for(const view of ['home','agenda','records','analysis','settings']){
   await page.locator(`.view-nav [data-open-view="${view}"]`).click();
   assert.deepEqual(await visibleWidths(page),[],`${engine} ${width} ${view}: elements outside viewport`);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`${engine} ${width} ${view}: horizontal scrolling`);
  }
  await page.locator('.view-nav [data-open-view="home"]').click();
  for(const [shortcut,category]of[['quick-receive','freelance'],['quick-salary','salary'],['quick-project','project']]){
   await page.locator('#quick-add').click();await page.locator('#'+shortcut).click();
   assert.equal(await page.locator('#job-category').inputValue(),category);
   assert.equal(await page.locator('#job-work-date').evaluate(e=>e.required),category==='freelance');
   assert.deepEqual(await visibleWidths(page),[],`${engine} ${width}: form fields fit`);
   await page.locator('#job-source').fill('Origem fictícia');await page.locator('#job-value').fill('123,45');
   await page.locator('#job-dialog .close-dialog').click();
  }
  for(const shortcut of ['quick-shift','quick-place','quick-schedule']){
   await page.locator('#quick-add').click();await page.locator('#'+shortcut).click();
   assert.deepEqual(await visibleWidths(page),[],`${engine} ${width} ${shortcut}: fields fit`);
   await page.locator('dialog[open] .close-dialog').click();
  }
  if(width===390||width===1440){
   // Issue #26: durações curtas como botões diretos e o passo seguinte "Agora a meta..." antes de salvar (sem envio).
   await page.locator('#general-actions button',{hasText:'Criar metas de 2027'}).click();
   assert(await page.locator('#general-goal-dialog').isVisible());
   assert.deepEqual(await page.locator('#general-goal-durations .duration-option span').allInnerTexts(),['1 mês','2 meses','3 meses','6 meses','12 meses','Outra duração','Escolher data final']);
   for(const [value,end]of[['1','31 de janeiro de 2027'],['2','28 de fevereiro de 2027'],['3','31 de março de 2027']]){
    await page.locator(`#general-goal-durations input[value="${value}"]`).click();
    assert.match(await page.locator('#general-goal-preview').innerText(),new RegExp(end));
   }
   // Valor inválido fica no passo 1, com o campo à vista, em vez de aparecer só no passo seguinte.
   await page.locator('#general-goal-amount').fill('abc');
   await page.locator('#general-goal-submit').click();
   assert.match(await page.locator('#general-goal-error').innerText(),/Confira o valor da meta geral/);
   assert(await page.locator('#general-goal-amount').isVisible(),'amount stays visible');
   assert.equal(await page.locator('#general-goal-next').isVisible(),false);
   await page.locator('#general-goal-amount').fill('30.000');
   assert.equal(await page.locator('#general-goal-submit').innerText(),'Continuar');
   assert.deepEqual(await visibleWidths(page),[],`${engine} ${width}: general goal fits`);
   await page.locator('#general-goal-submit').click();
   assert(await page.locator('#general-goal-next').isVisible(),'next step visible');
   assert.equal(await page.locator('#general-goal-heading').innerText(),'Agora a meta de janeiro');
   assert.equal(await page.locator('#general-goal-main').isVisible(),false);
   assert(await page.locator('#general-goal-skip').isVisible());
   assert.equal(await page.locator('#general-goal-submit').innerText(),'Criar meta de janeiro');
   assert.match(await page.locator('#general-goal-next-skip').innerText(),/31\/12\/2026/);
   assert.deepEqual(await visibleWidths(page),[],`${engine} ${width}: next step fits`);
   assert(await page.locator('#general-goal-next-actions').evaluate(e=>[...e.children].every(b=>{const r=b.getBoundingClientRect();return r.width>0&&r.right<=innerWidth+1;})),`${engine} ${width}: next step buttons fit`);
   await page.locator('#general-goal-submit').click();
   assert.match(await page.locator('#general-goal-error').innerText(),/Agora não/);
   await page.screenshot({path:path.join(output,`next-step-${engine}-${width}.png`)});
   await page.locator('#general-goal-back').click();
   assert(await page.locator('#general-goal-main').isVisible());
   assert.equal(await page.locator('#general-goal-heading').innerText(),'Nova meta');
   // Mês planejado na seção recolhida: o passo não se repete e o botão volta a confirmar.
   await page.locator('#general-goal-monthly summary').click();
   await page.locator('#general-goal-monthly-list input[data-month="2027-01"]').fill('800');
   assert.equal(await page.locator('#general-goal-submit').innerText(),'Confirmar meta');
   await page.locator('#general-goal-dialog .close-dialog').click();
   // O fluxo acima rola até os botões da meta geral; volta ao topo para o recarregamento da abertura do dia partir do início.
   await page.evaluate(()=>scrollTo(0,0));
  }
  await page.locator('#open-assistant').click();assert(await page.locator('#message-input').isVisible());
  await page.locator('#message-input').fill('Mensagem fictícia, sem envio');
  if(width<=1023){
   await page.setViewportSize({width,height:360});
   await page.waitForFunction(()=>document.documentElement.dataset.compactViewport==='true');
   assert(await page.locator('#send-chat').evaluate(e=>{const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight+1;}),`${engine} ${width}: composer fits a reduced viewport`);
   await page.setViewportSize({width,height:844});
  }
  assert.deepEqual(await visibleWidths(page),[],`${engine} ${width}: assistant fits`);
  await page.locator('#close-assistant').click();
  const original=await page.evaluate(()=>({ledger:state.ledger,received:state.received_cents,pending:state.pending_cents,mapped:state.mapped_cents,monthly:state.monthly_pending_cents}));
  await page.locator('#display-mode-toggle').click();await page.locator('#display-mode-toggle').click();
  assert.equal(await page.locator('html').getAttribute('data-display-mode'),mode);
  assert.equal(await page.locator('#hero-guaranteed').innerText(),financial);
  assert.deepEqual(await page.evaluate(()=>({ledger:state.ledger,received:state.received_cents,pending:state.pending_cents,mapped:state.mapped_cents,monthly:state.monthly_pending_cents})),original);
  assert.deepEqual(errors,[],'no browser script errors');
  if(width===390||width===1440){
   // Abertura do dia: no computador o chat abre sozinho com a conversa; no celular fica fechado e aparece a pré-mensagem perto do botão do chat.
   openingFirst=true;await page.reload();await page.waitForFunction(()=>document.querySelector('#hero-guaranteed')?.dataset.cents==='1115000');
   await page.waitForTimeout(200);if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
   if(width<=1023){
    await page.waitForSelector('#opening-teaser');
    assert.equal(await page.locator('#assistant-panel').isVisible(),false,`${engine} ${width}: chat stays closed on the first access of the day`);
    assert.equal(await page.locator('#opening-teaser').innerText(),'Bom dia, Pessoa de teste!');
    assert(await page.locator('#opening-teaser').evaluate(e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1&&r.top>=0&&r.bottom<=innerHeight+1;}),`${engine} ${width}: day teaser fits the viewport`);
    await page.locator('#opening-teaser').click();
    assert(await page.locator('#message-input').isVisible(),`${engine} ${width}: tapping the teaser opens the chat`);
    assert.equal(await page.locator('#opening-teaser').count(),0);
   }else{
    await page.waitForFunction(()=>!document.querySelector('#assistant-panel').hidden);
    assert(await page.locator('#message-input').isVisible(),`${engine} ${width}: chat opens by itself on the first access of the day`);
    assert.equal(await page.locator('#opening-teaser').count(),0);
   }
   openingFirst=false;assert.deepEqual(errors,[],'no browser script errors after the day opening');
  }
  results.push({engine,width,mode,views:5,forms:6,errors:0});
  await browser.close();
 }
 for(const browser of openBrowsers)await browser.close();
 assert.equal(writes,0,'visual tests never submit financial data');
 if(!baselineRef)assert(dayOpenings>=cases.length,'every load asks for the day opening');
 fs.writeFileSync(path.join(output,baselineRef?'baseline.json':'results.json'),JSON.stringify({cases:results,writes},null,2));
 console.log(JSON.stringify({cases:results.length,viewChecks:baselineRef?0:results.length*5,forms:baselineRef?0:results.length*6,writes,output}));
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{for(const browser of openBrowsers)await browser.close();server.close();});
