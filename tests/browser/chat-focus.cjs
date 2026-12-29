/* #88 (A4): a bolha "digitando" do Rei e o foco depois do envio (campo ou atalho), nos mesmos motores e tamanhos.
 * Bateria 4 do PR #47: Esc ou "Voltar sem gravar" na pergunta "É o mesmo trabalho?" aberta pelo cartão do chat devolve o foco ao
 * "Confirmar" do cartão (ou ao campo do chat), e não ao corpo da página. No navegador de verdade, no WebKit e no Chrome, 390 e 1440 px.
 * O mesmo cartão aparece no chat e em "Esperando você": vale o visível, de preferência o da conversa.
 * Requer Playwright fora do projeto (ver tests/browser/mobile-layout.cjs):
 * NODE_PATH=/tmp/metas-browser/node_modules node tests/browser/chat-focus.cjs
 * Servidor local com relógio fixado (tests/browser/fixed_clock.py), base temporária e dados fictícios; nenhuma conexão externa.
 */
const {webkit,chromium}=require('playwright');
const {spawn}=require('node:child_process');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const CLOCK=process.env.BROWSER_CLOCK||'2026-12-24T15:00';
const clockStart=new Date(CLOCK+':00-03:00');

function startServer(){
 const data=fs.mkdtempSync(path.join(os.tmpdir(),'metas-foco-'));
 const env={...process.env,META_AI_BACKEND:'rules'};delete env.OPENAI_API_KEY;delete env.OPENAI_MODEL;
 const child=spawn('python3',['tests/browser/fixed_clock.py',CLOCK,'--port','0','--data',data,'--agent','rules'],{cwd:root,env,stdio:['ignore','pipe','pipe']});
 return new Promise((resolve,reject)=>{
  let out='',err='';const timer=setTimeout(()=>reject(Error('servidor não subiu: '+err)),20000);
  child.stdout.on('data',chunk=>{out+=chunk;const found=/http:\/\/127\.0\.0\.1:(\d+)/.exec(out);if(found){clearTimeout(timer);resolve({child,data,origin:found[0]});}});
  child.stderr.on('data',chunk=>{err+=chunk;});child.on('exit',code=>{clearTimeout(timer);reject(Error('servidor saiu ('+code+'): '+err));});
 });
}
async function until(page,predicate,arg,timeout=45000){
 const limit=Date.now()+timeout;
 while(!(await page.evaluate(predicate,arg))){if(Date.now()>limit)throw Error('Tempo esgotado esperando: '+predicate);await page.waitForTimeout(100);}
}
async function ready(page){
 await until(page,()=>typeof state!=='undefined'&&!!state&&document.querySelector('#hero-guaranteed')?.dataset.cents!==undefined);
 await page.waitForTimeout(300);
 if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
 await page.evaluate(()=>document.querySelector('#opening-teaser')?.remove());
}
// Dois trabalhos da Buffet Teste em 23/12 (R$ 100 a receber, Manhã; R$ 250 programado, Tarde), gravados pela API como a tela grava.
async function seed(page){
 await page.evaluate(async()=>{
  const post=(route,body)=>fetch(route,{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify(body)}).then(async r=>({status:r.status,body:await r.json()}));
  for(const [kind,amount,label,date] of [['pending','100','Manhã','2026-12-30'],['scheduled','250','Tarde','2026-12-31']]){
   const made=await post('/api/propose',{kind,source:'Buffet Teste',amounts:[amount],date,work_date:'2026-12-23',label,income_category:'freelance',request_key:'semente-'+label});
   const id=made.body.id;let done=await post('/api/apply',{id,revision:0});
   if(done.body.question)done=await post('/api/apply',{id,revision:0,same_job:false,same_job_entry:null,same_job_token:done.body.question.token});
  }
 });
 await page.reload();await ready(page);
}

async function run(engine,width,theme='claro'){
 const server=await startServer();
 const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
 const context=await browser.newContext({viewport:{width,height:900},isMobile:width<1024,hasTouch:width<1024,reducedMotion:'reduce',colorScheme:theme==='escuro'?'dark':'light'});
 if(theme==='escuro')await context.addInitScript(()=>localStorage.setItem('meta-ui:theme','dark'));  // #88: os dois temas
 await context.clock.install({time:clockStart});await context.clock.resume();
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 const results=[];
 try{
  await page.goto(server.origin+'/');await ready(page);await seed(page);
  if(!(await page.locator('#message-input').isVisible()))await page.locator('#open-assistant').click();
  // #88, A4: enviar pelo campo mostra a bolha do Rei com três pontos (no mínimo 400 ms, nunca o "Analisando…") e devolve o foco ao
  // campo; enviar por um atalho (sem passar pelo campo) não leva o foco para o campo.
  for(const via of ['campo','atalho']){
   await page.evaluate(()=>{window.__typing={seen:0,start:0,end:0,analisando:false};const list=document.querySelector('#messages'),status=document.querySelector('#sending');
    new MutationObserver(()=>{const b=document.querySelector('#rei-typing');if(b&&!__typing.start){__typing.start=performance.now();__typing.seen++;
      __typing.dots=b.querySelectorAll('.typing-dots i').length;__typing.left=b.classList.contains('assistant');}
     if(!b&&__typing.start&&!__typing.end)__typing.end=performance.now();}).observe(list,{childList:true});
    new MutationObserver(()=>{if(/Analisando/.test(status.textContent))__typing.analisando=true;}).observe(status,{childList:true,characterData:true,subtree:true});});
   if(via==='campo'){await page.locator('#message-input').fill('quanto falta?');await page.locator('#send-chat').click();}
   else await page.locator('#assistant-shortcuts button',{hasText:'Quanto falta?'}).click();
   await until(page,()=>!!__typing.end&&!busy);await page.waitForTimeout(200);
   const typed=await page.evaluate(()=>({...__typing,ms:Math.round(__typing.end-__typing.start),focus:document.activeElement?.id||document.activeElement?.tagName}));
   assert.ok(typed.seen===1&&typed.dots===3&&typed.left,`${engine} ${width} ${via}: bolha digitando ${JSON.stringify(typed)}`);
   assert.ok(typed.ms>=390,`${engine} ${width} ${via}: a bolha durou só ${typed.ms} ms`);
   assert.ok(!typed.analisando,`${engine} ${width} ${via}: "Analisando…" não aparece mais`);
   if(via==='campo')assert.equal(typed.focus,'message-input',`${engine} ${width}: depois do envio pelo campo o foco volta ao campo`);
   else assert.notEqual(typed.focus,'message-input',`${engine} ${width}: o atalho não leva o foco para o campo`);
   results.push({engine,width,theme,close:'envio por '+via,focus:typed.focus,typing_ms:typed.ms});
  }
  for(const close of ['Escape','Voltar sem gravar']){
   const before=await page.locator('#messages [data-proposal-id]').count();
   await page.locator('#message-input').fill('recebi 150 da Buffet Teste pelo trabalho de 23/12');
   await page.locator('#send-chat').click();
   await until(page,n=>document.querySelectorAll('#messages [data-proposal-id]').length>n,before);
   const card=page.locator('#messages [data-proposal-id]').last();
   await card.getByRole('button',{name:'Confirmar',exact:true}).click();
   await until(page,()=>!!document.querySelector('#same-job-dialog[open]'));
   if(close==='Escape')await page.keyboard.press('Escape');else await page.locator('#same-job-dialog').getByRole('button',{name:'Voltar sem gravar'}).click();
   await until(page,()=>!document.querySelector('#same-job-dialog'));
   await page.waitForTimeout(400);
   const focused=await page.evaluate(()=>{const e=document.activeElement;return {tag:e?.tagName,text:(e?.textContent||'').trim(),id:e?.id||'',inChat:!!e?.closest?.('#messages'),
     card:e?.closest?.('[data-proposal-id]')?.dataset.proposalId||''};});
   const id=await card.getAttribute('data-proposal-id');
   assert.ok((focused.text==='Confirmar'&&focused.inChat&&focused.card===id)||focused.id==='message-input',
             `${engine} ${width} ${close}: o foco foi para ${JSON.stringify(focused)}, não para o cartão do chat`);
   assert.notEqual(focused.tag,'BODY',`${engine} ${width} ${close}: o foco não pode ficar no corpo da página`);
   results.push({engine,width,theme,close,focus:focused.id==='message-input'?'campo do chat':'Confirmar do cartão'});
   // Descarta o cartão para a próxima rodada.
   await page.evaluate(async proposal=>{await fetch('/api/discard',{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify({id:proposal})});await refresh();},id);
  }
  assert.deepEqual(errors,[],`${engine} ${width}: sem erro na página`);
 }finally{await browser.close();server.child.kill();fs.rmSync(server.data,{recursive:true,force:true});}
 return results;
}

(async()=>{
 const all=[];
 for(const engine of ['webkit','chromium'])for(const width of [390,1440])for(const theme of ['claro','escuro'])all.push(...await run(engine,width,theme));
 console.log(JSON.stringify({clock:CLOCK,cases:all.length,results:all}));
})().catch(error=>{console.error(error);process.exit(1);});
