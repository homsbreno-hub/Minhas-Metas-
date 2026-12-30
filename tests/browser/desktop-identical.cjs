/* Optional proof that a change leaves the computer layout untouched.
 * NODE_PATH=<playwright>/node_modules node tests/browser/desktop-identical.cjs
 * Renders the base commit and the working tree side by side with the same synthetic fixture and a fixed clock, at 1440 and
 * 1024 px, in WebKit and Chrome: 5 screens and "Esperando você" in full page, 7 dialogs, the chat and the chat that opens by
 * itself on the first access of the day (when the base already has it).
 * Base (MOBILE_BASE_REF): by default the commit where this branch left origin/main (git merge-base HEAD origin/main); on the
 * main itself that is origin/main, so the run passes there. Until #59 the default was a fixed commit (7f20c36), from before the
 * computer "Início" of #30, and the run failed on the main forever. The published version (deploy/versao-x/publicacao.json)
 * is not the default either: the main already has interface changes still waiting for a deploy (#30), and they are not this
 * branch's doing. To compare with the published version, run with MOBILE_BASE_REF=<commit of the latest publicacao.json>.
 * A branch that changes the computer layout on purpose declares the captures it changes in MOBILE_QA_EXPECTED (comma
 * separated names, e.g. agenda.png,settings.png): they are listed as ESPERADO and must really differ (a declaration that no
 * longer differs fails the run); every other capture must still be identical.
 * Every pair of PNGs must be byte-identical; the chart SVG must be the same markup; switching to
 * the phone layout and back must leave the screen as it was. The baseline is regenerated from git
 * on every run, so nothing depends on stored screenshots.
 * Synthetic data only; read-only server (any write answers 405 and fails the run).
 */
const {webkit,chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path');
const {root,buildState,startServer,FIXTURE_DATE}=require('./fixture.cjs');
const git=(...args)=>execFileSync('git',args,{cwd:root,encoding:'utf8',stdio:['ignore','pipe','ignore']}).trim();
const defaultBase=()=>{for(const main of ['origin/main','main']){try{return git('merge-base','HEAD',main);}catch{}}throw Error('origin/main not found; fetch it or set MOBILE_BASE_REF');};
const ref=process.env.MOBILE_BASE_REF||defaultBase();
const EXPECTED=new Set((process.env.MOBILE_QA_EXPECTED||'').split(',').map(name=>name.trim()).filter(Boolean));
const output=process.env.MOBILE_QA_OUTPUT||'/tmp/minhas-metas-desktop-qa';
const ATTEMPTS=Number(process.env.MOBILE_QA_ATTEMPTS)||5; // Chrome dithers large gradients differently from run to run, more under load; a real change differs every time.
const VIEWS=['home','agenda','records','analysis','settings'];
const ROUND_TRIP=VIEWS;
const DIALOGS=[
 ['quick-add',async page=>page.locator('#quick-add').click()],
 ['job',async page=>{await page.locator('#quick-add').click();await page.locator('#quick-receive').click();}],
 ['shift',async page=>{await page.locator('#quick-add').click();await page.locator('#quick-shift').click();}],
 ['schedule',async page=>{await page.locator('#quick-add').click();await page.locator('#quick-schedule').click();}],
 ['place',async page=>{await page.locator('#quick-add').click();await page.locator('#quick-place').click();}],
 ['general-goal',async page=>page.evaluate(()=>{[...document.querySelectorAll('#general-actions button')].find(b=>b.textContent.startsWith('Criar metas'))?.click();})],
 ['monthly-goal',async page=>page.evaluate(()=>{[...document.querySelectorAll('#monthly-actions button')].find(b=>b.textContent.startsWith('Ajustar meta do m'))?.click();})]];
/* Before each capture: fonts and images loaded and two frames painted (under load, a capture right after a click could catch
 * an image still decoding or a font still swapping), then a short pause for the remaining transitions. */
async function settled(page){
 await page.evaluate(()=>Promise.all([document.fonts?document.fonts.ready:null,...[...document.images].map(image=>image.complete?null:new Promise(done=>{image.addEventListener('load',done,{once:true});image.addEventListener('error',done,{once:true});}))]));
 await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
 await page.waitForTimeout(150);
}
async function capture(browser,origin,width,roundTrip){
 const context=await browser.newContext({viewport:{width,height:900},reducedMotion:'reduce',deviceScaleFactor:1});
 const page=await context.newPage(),shots=new Map(),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.clock.setFixedTime(new Date(FIXTURE_DATE+'T15:00:00-03:00'));
 await page.goto(origin+'/index.html');
 await page.waitForFunction(()=>document.querySelector('#hero-guaranteed[data-cents]')?.dataset.cents);
 await page.waitForTimeout(300);
 if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
 const mode=await page.locator('html').getAttribute('data-display-mode');
 if(mode!=='desktop')throw Error(`${width} px must open the computer layout, got ${mode}`);
 const shot=async(name,fullPage,mask=[])=>{await page.mouse.move(1,1);await settled(page);shots.set(name+'.png',await page.screenshot({fullPage,mask:[page.locator('.message-date'),...mask]}));};
 for(const view of VIEWS){await page.locator(`.view-nav [data-open-view="${view}"]`).click();await shot(view,true);}
 shots.set('evolution-chart.svg',Buffer.from(await page.evaluate(()=>document.querySelector('#evolution-chart svg')?.outerHTML||'')));
 await page.locator('.view-nav [data-open-view="home"]').click();
 for(const [name,open] of DIALOGS){
  // 700 ms: WebKit draws a photo shown at several sizes (the lion of the header, the chat and the footer) in low quality and
  // redraws it in high quality 500 ms later; under 500 ms the capture depends on timing, not on layout.
  await open(page);await page.waitForTimeout(700);
  if(await page.locator('dialog[open]').count())await shot('dialog-'+name,false);
  await page.evaluate(()=>{for(const dialog of document.querySelectorAll('dialog[open]'))dialog.close();});
 }
 await page.locator('#open-assistant').click();await shot('assistant',false);await page.locator('#close-assistant').click();
 await page.locator('#pending-badge').click();await shot('confirmations',true);
 if(roundTrip){
  // Phone layout and back, on the working tree: the computer screen must come back pixel for pixel.
  // Photos are masked: WebKit resamples an image again after it was shown smaller, which is not layout.
  const photos=[page.locator('img')];
  for(const view of ROUND_TRIP){await page.locator(`.view-nav [data-open-view="${view}"]`).click();await shot('roundtrip-before-'+view,true,photos);}
  await page.locator('#display-mode-toggle').click();
  if(await page.locator('html').getAttribute('data-display-mode')!=='mobile')throw Error('toggle must open the phone layout');
  // On the phone layout the toggle lives in "Empresas e ajustes".
  await page.locator('.view-nav [data-open-view="settings"]').click();
  await page.locator('#display-mode-toggle').click();await page.waitForTimeout(200);
  for(const view of ROUND_TRIP){await page.locator(`.view-nav [data-open-view="${view}"]`).click();await shot('roundtrip-after-'+view,true,photos);}
  // The chart is redrawn for the phone and again for the computer: the markup must come back the same.
  shots.set('roundtrip-after-chart.svg',Buffer.from(await page.evaluate(()=>document.querySelector('#evolution-chart svg')?.outerHTML||'')));
 }
 if(errors.length)throw Error('script errors: '+errors.join(' | '));
 await context.close();return shots;
}
/* First access of the day on the computer: the chat opens by itself. Own context (clean preferences), and the server answers
 * "first access" only while this capture runs; the opening is a read for the fake server, not a write. */
async function captureOpening(browser,server,width){
 const context=await browser.newContext({viewport:{width,height:900},reducedMotion:'reduce',deviceScaleFactor:1});
 const page=await context.newPage(),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.clock.setFixedTime(new Date(FIXTURE_DATE+'T15:00:00-03:00'));
 server.setOpeningFirst(true);
 try{
  await page.goto(server.origin+'/index.html');
  await page.waitForFunction(()=>document.querySelector('#hero-guaranteed[data-cents]')?.dataset.cents);
  await page.waitForFunction(()=>!document.querySelector('#assistant-panel').hidden,null,{timeout:5000}).catch(()=>{throw Error(`${width} px: the chat must open by itself on the first access of the day`);});
  await page.waitForTimeout(300);
  if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
  const mode=await page.locator('html').getAttribute('data-display-mode');
  if(mode!=='desktop')throw Error(`${width} px must open the computer layout, got ${mode}`);
  await page.mouse.move(1,1);await settled(page);
  const shot=await page.screenshot({fullPage:false,mask:[page.locator('.message-date')]});
  if(errors.length)throw Error('script errors: '+errors.join(' | '));
  return shot;
 }finally{server.setOpeningFirst(false);await context.close();}
}
(async()=>{
 try{execFileSync('git',['rev-parse','--verify','--quiet',ref+'^{commit}'],{cwd:root,stdio:'ignore'});}catch{throw Error(`base ref "${ref}" not found; set MOBILE_BASE_REF`);}
 // The day opening exists from origin/main on; an older base has nothing to compare there, and says so in the result.
 // git grep answers 1 when nothing matches; any other failure stops the run instead of silently skipping the comparison.
 let opening=true;try{execFileSync('git',['grep','-q','api/day-open',ref,'--','static'],{cwd:root,stdio:'ignore'});}catch(error){if(error.status!==1)throw Error(`git grep on "${ref}" failed (${error.status}): cannot tell whether the base has the day opening`);opening=false;}
 fs.rmSync(output,{recursive:true,force:true});fs.mkdirSync(output,{recursive:true});
 const state=buildState(),base=await startServer(state,ref),head=await startServer(state);
 const different=[],expectedSeen=new Set(),expectedRuns=[];let compared=0,retried=0;
 try{
  for(const engine of ['webkit','chromium']){
   const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
   try{
    for(const width of [1440,1024]){
     let pending=null,last={},total=0;
     for(let attempt=1;attempt<=ATTEMPTS&&(pending===null||pending.size);attempt++){
      if(attempt>1)retried++;
      const before=await capture(browser,base.origin,width,false),after=await capture(browser,head.origin,width,true);
      // Without the day opening in the base there is nothing to compare, but the working tree must still open the chat by itself (captureOpening throws otherwise).
      const opened=await captureOpening(browser,head,width);
      if(opening){before.set('assistant-opening.png',await captureOpening(browser,base,width));after.set('assistant-opening.png',opened);}
      // Round trip: compare the working tree with itself (before and after visiting the phone layout).
      const pairs=[...before.keys()].map(name=>[name,before.get(name),after.get(name)]).concat(ROUND_TRIP.map(view=>['roundtrip-'+view+'.png',after.get('roundtrip-before-'+view+'.png'),after.get('roundtrip-after-'+view+'.png')]),[['roundtrip-evolution-chart.svg',before.get('evolution-chart.svg'),after.get('roundtrip-after-chart.svg')]]);
      const expected=opening?16:15;
      if(before.size<expected)throw Error(`${engine} ${width}: only ${before.size} of ${expected} captures, fixture or dialogs changed`);
      if(pending===null){pending=new Set(pairs.map(pair=>pair[0]));total=pairs.length;}
      for(const [name,a,b] of pairs){if(a&&b&&a.equals(b))pending.delete(name);else last[name]=[a,b];}
     }
     compared+=total;
     for(const name of pending){
      if(EXPECTED.has(name)){expectedSeen.add(name);expectedRuns.push(`${engine}-${width}-${name}`);}
      else different.push(`${engine}-${width}-${name}`);
      const [a,b]=last[name];const ext=path.extname(name),stem=`${engine}-${width}-${path.basename(name,ext)}`;
      if(a)fs.writeFileSync(path.join(output,`${stem}.base${ext}`),a);if(b)fs.writeFileSync(path.join(output,`${stem}.head${ext}`),b);
     }
    }
   }finally{await browser.close();}
  }
 }finally{base.close();head.close();}
 const writes=base.writes()+head.writes();
 const stale=[...EXPECTED].filter(name=>!expectedSeen.has(name));
 for(const name of expectedRuns)console.log('ESPERADO '+name);
 for(const name of different)console.log('DIFERENTE '+name);
 for(const name of stale)console.log('ESPERADO SEM DIFERENÇA '+name+' (retire de MOBILE_QA_EXPECTED)');
 if(writes)console.log(`ERRO: ${writes} tentativa(s) de escrita`);
 const failed=different.length||stale.length||writes;
 console.log(JSON.stringify({base:ref,dayOpening:opening,compared,retried,expected:expectedRuns.length,different:different.length,stale:stale.length,writes,output,result:failed?'DIFERENTES':'IDENTICAS'}));
 if(failed)process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1;});
