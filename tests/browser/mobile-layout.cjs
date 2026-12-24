/* Optional visual regression check. Use a temporary Playwright installation:
 * npm install --prefix /tmp/metas-browser playwright
 * NODE_PATH=/tmp/metas-browser/node_modules node tests/browser/mobile-layout.cjs
 * Browser binaries: /tmp/metas-browser/node_modules/.bin/playwright install webkit
 * Synthetic data only; no production connection, credentials or mutations.
 */
const {webkit,chromium}=require('playwright');
const fs=require('node:fs'),path=require('node:path');
const assert=require('node:assert/strict');
const {buildState,startServer,LONG_PLACE,FIXTURE_DATE}=require('./fixture.cjs');
const output=process.env.MOBILE_QA_OUTPUT||'/tmp/minhas-metas-mobile-qa';
fs.mkdirSync(output,{recursive:true});
const state=buildState();
const openBrowsers=[];
const baselineRef=process.env.MOBILE_BASE_REF;
/* The comfort audit always fails on HTML text under 12 px. MOBILE_STRICT=1 also fails on what later steps
 * of issue #25 still have to fix (chart text inside the SVG, touch targets under 44 px in the content);
 * without it those are only recorded in results.json. */
const strict=process.env.MOBILE_STRICT==='1';
let served;
/* Page-side helpers (window.__qa). Read-only: they measure, never change data. */
const helpers=()=>{
 const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none';};
 const name=e=>e.id?'#'+e.id:(typeof e.className==='string'&&e.className?'.'+e.className.trim().split(/\s+/)[0]:e.tagName.toLowerCase());
 /* Size the reader really sees: text inside an SVG scales with the drawing. */
 const effectiveFontSize=e=>{
  const size=parseFloat(getComputedStyle(e).fontSize),svg=e.ownerSVGElement||(e.tagName.toLowerCase()==='svg'?e:null);
  if(!svg)return size;
  const box=svg.viewBox?.baseVal,width=svg.getBoundingClientRect().width;
  return box&&box.width?size*width/box.width:size;
 };
 /* Order, tag, id and classes of the children of the regions display-mode.js rearranges. */
 const domSignature=()=>{
  const regions=['header','main','.dashboard','.command-content','#shift-content','#income-report'].map(selector=>selector+'{'+[...document.querySelectorAll(selector)].map(parent=>[...parent.children].map(child=>child.tagName.toLowerCase()+(child.id?'#'+child.id:'')+(child.classList.length?'.'+[...child.classList].join('.'):'')).join(' ')).join(' | ')+'}');
  const tab=document.querySelector('.view-nav [data-open-view="settings"]');
  return regions.join('\n')+'\nsettings-tab:'+(tab?tab.textContent.trim()+'|'+(tab.getAttribute('aria-label')||''):'');
 };
 const outside=e=>{const r=e.getBoundingClientRect();return r.left< -.5||r.right>innerWidth+.5;};
 const clipped=e=>{const r=e.getBoundingClientRect();for(let a=e.parentElement;a;a=a.parentElement){if(getComputedStyle(a).overflowX==='visible')continue;const box=a.getBoundingClientRect();if(r.left<box.left-1||r.right>box.right+1)return true;}return false;};
 /* Everything of a floating panel must be reachable: inside the screen and not cut by a parent. */
 const reach=panel=>[panel,...panel.querySelectorAll('button,input,select,span')].filter(visible).filter(e=>outside(e)||clipped(e)).map(e=>{const r=e.getBoundingClientRect();return name(e)+' "'+(e.textContent||e.value||'').trim().slice(0,24)+'" '+Math.round(r.left)+'..'+Math.round(r.right);});
 const audit=()=>{
  const smallText=[...document.querySelectorAll('body *')].filter(e=>visible(e)&&[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>1)).map(e=>({size:Math.round(effectiveFontSize(e)*10)/10,where:name(e),text:e.textContent.trim().slice(0,40),svg:!!(e.ownerSVGElement||e.tagName.toLowerCase()==='svg')})).filter(x=>x.size<12);
  const smallTargets=[...document.querySelectorAll('button,a,select,summary,input')].map(e=>['checkbox','radio'].includes(e.type)?e.closest('label')||e:e).filter(visible).map(e=>({height:Math.round(e.getBoundingClientRect().height),where:name(e),text:(e.textContent||e.value||'').trim().slice(0,30)})).filter(x=>x.height<44);
  return {smallText,smallTargets};
 };
 const box=e=>{const r=e.getBoundingClientRect();return {left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height};};
 const within=(inner,outer)=>inner.left>=outer.left-.5&&inner.right<=outer.right+.5&&inner.top>=outer.top-.5&&inner.bottom<=outer.bottom+.5;
 const overlaps=(a,b)=>a.left<b.right-.5&&a.right>b.left+.5&&a.top<b.bottom-.5&&a.bottom>b.top+.5;
 const hit=e=>{const r=e.getBoundingClientRect(),found=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);return !!found&&(found===e||e.contains(found));};
 window.__qa={visible,name,effectiveFontSize,domSignature,reach,audit,box,within,overlaps,hit};
};
const visibleWidths=async page=>page.evaluate(()=>{
 const width=innerWidth;
 return [...document.querySelectorAll('main,header,nav,dialog[open],dialog[open] input,dialog[open] select,dialog[open] textarea')].filter(e=>e.getClientRects().length).filter(e=>{
  const r=e.getBoundingClientRect();return r.left< -1||r.right>width+1;
 }).map(e=>e.id||e.className||e.tagName);
});
/* Agenda (M25-01): a long job title wraps inside its card and never widens the page; money stays on one line. */
const agendaChecks=async(page,check,label)=>{
 const agenda=await page.evaluate(()=>{
  const rows=[...document.querySelectorAll('#schedule .schedule-row')].map(row=>{const title=row.querySelector(':scope>div:first-child>b'),panel=row.closest('.panel');const t=title.getBoundingClientRect(),r=row.getBoundingClientRect(),p=panel.getBoundingClientRect();return {text:title.textContent,titleRight:t.right,rowRight:r.right,panelRight:p.right};});
  const values=[...document.querySelectorAll('.data-line>b')].filter(__qa.visible).map(b=>getComputedStyle(b).whiteSpace);
  return {rows,values};
 });
 check(agenda.rows.some(row=>row.text.includes(LONG_PLACE)),`${label}: fixture must schedule the long company name`);
 for(const row of agenda.rows)check(row.titleRight<=row.rowRight+.5&&row.rowRight<=row.panelRight+.5,`${label}: schedule title "${row.text}" leaves its card (title ends at ${Math.round(row.titleRight)}, card at ${Math.round(row.panelRight)})`);
 check(agenda.values.length>0&&agenda.values.every(value=>value==='nowrap'),`${label}: money in .data-line>b must stay on one line`);
};
/* Registros (M25-02): the "•••" menu and the inline forms that replace it stay inside the screen.
 * Opens and closes only; the buttons that would send a command are never clicked (writes stays 0). */
const recordMenuChecks=async(page,check,label)=>{
 const summaries=page.locator('.record-menu>summary:visible');const count=await summaries.count();let inline=0;
 check(count>0,`${label}: fixture must show record menus`);
 for(let index=0;index<count;index++){
  const summary=summaries.nth(index);
  await summary.evaluate(e=>e.scrollIntoView({block:'center'}));await summary.click();
  const opened=await summary.evaluate(e=>{const menu=e.parentElement,panel=menu.querySelector('.record-popover');return {open:menu.open&&__qa.visible(panel),problems:__qa.reach(panel),labels:[...panel.querySelectorAll('button')].map(b=>b.textContent)};});
  check(opened.open,`${label}: record menu ${index+1} must open on tap`);
  check(opened.problems.length===0,`${label}: record menu ${index+1} outside the screen: ${opened.problems.slice(0,3).join('; ')}`);
  for(const [action,back] of [['Outro valor','Voltar'],['Mudar data','Voltar'],['Não vou receber','Manter registro'],['Cancelar registro','Manter registro']]){
   if(!opened.labels.includes(action))continue;
   const form=await summary.evaluate((e,action)=>{const menu=e.parentElement;[...menu.querySelectorAll('.record-popover button')].find(b=>b.textContent===action).click();const form=menu.querySelector('.inline-confirm');return form?{shown:__qa.visible(form),problems:__qa.reach(form)}:null;},action);
   check(form?.shown,`${label}: "${action}" must open its inline form in record menu ${index+1}`);
   if(form){inline++;check(form.problems.length===0,`${label}: "${action}" form of record menu ${index+1} outside the screen: ${form.problems.slice(0,3).join('; ')}`);}
   await summary.evaluate((e,back)=>{const menu=e.parentElement;[...menu.querySelectorAll('.inline-confirm button')].find(b=>b.textContent===back)?.click();return !menu.querySelector('.inline-confirm');},back).then(closed=>check(closed,`${label}: "${back}" must close the inline form`));
  }
  await summary.evaluate(e=>{e.parentElement.open=false;});
 }
 check(inline>=4,`${label}: fixture must exercise "Outro valor", "Mudar data" and the cancel confirmation (${inline} opened)`);
 return {menus:count,inline};
};
/* Issue #25, frame of every screen (M25-03 to M25-06): header, bottom navigation, "+" anchored in the bar, page end. */
const frameChecks=async(page,check,label,width)=>{
 const frame=await page.evaluate(()=>{
  const {visible,name,box,within,overlaps,hit}=__qa;
  const nav=document.querySelector('.view-nav'),navBox=box(nav);
  const tabs=[...nav.querySelectorAll('[data-open-view]')].filter(visible).map(tab=>{const range=document.createRange();range.selectNodeContents(tab);const text=range.getBoundingClientRect(),style=getComputedStyle(tab),own=box(tab);return {view:tab.dataset.openView,text:tab.textContent,label:tab.getAttribute('aria-label'),active:tab.classList.contains('active'),fontSize:parseFloat(style.fontSize),background:style.backgroundColor,height:own.height,textHeight:text.height,fits:tab.scrollWidth<=tab.clientWidth&&text.left>=own.left-.5&&text.right<=own.right+.5,box:own};});
  const add=document.querySelector('#quick-add'),addBox=box(add);
  const actions=document.querySelector('.top-actions'),row=[...actions.children].filter(e=>visible(e)&&getComputedStyle(e).position!=='fixed');
  const exit=row.find(e=>e.tagName==='BUTTON'&&!e.id),badge=document.querySelector('#pending-badge');
  const top={heights:[document.querySelector('.topbar .brand'),document.querySelector('#display-mode-toggle'),...row].map(e=>({where:name(e),height:Math.round(e.getBoundingClientRect().height*10)/10})),tops:row.map(e=>Math.round(e.getBoundingClientRect().top)),exitGap:exit&&visible(badge)?exit.getBoundingClientRect().left-badge.getBoundingClientRect().right:null,badge:getComputedStyle(badge).backgroundColor,addInHeader:within(addBox,box(document.querySelector('.topbar')))};
  const anchored=()=>{const now=box(add),bar=box(nav);return {inside:within(now,bar),overTab:[...nav.querySelectorAll('[data-open-view]')].filter(visible).some(tab=>overlaps(now,box(tab))),hit:hit(add)};};
  const start=anchored();
  // Page end: the footer stops right above the bar and nothing of the content stays under it.
  scrollTo(0,document.documentElement.scrollHeight);
  const footer=box(document.querySelector('footer')),bar=box(nav);
  const covered=[...document.querySelectorAll('main button,main a,main summary,main input,main select,footer a,footer button')].filter(visible).filter(e=>overlaps(box(e),bar)).map(name);
  const end={gap:Math.round((bar.top-footer.bottom)*10)/10,covered,add:anchored()};
  scrollTo(0,0);
  return {navBackground:getComputedStyle(nav).backgroundColor,navBox,tabs,top,start,end};
 });
 // M25-04: five tabs, one line each, readable and easy to tap; the current tab is marked.
 check(frame.tabs.length===5,`${label}: navigation must show five tabs (${frame.tabs.length})`);
 for(const tab of frame.tabs){
  check(tab.fontSize>=12,`${label}: tab "${tab.text}" has ${tab.fontSize} px text`);
  check(tab.height>=48,`${label}: tab "${tab.text}" is ${tab.height} px tall`);
  check(tab.fits&&tab.textHeight<20,`${label}: tab "${tab.text}" must fit on one line (text ${Math.round(tab.textHeight)} px tall)`);
  if(tab.active)check(tab.background!==frame.navBackground&&tab.background!=='rgba(0, 0, 0, 0)',`${label}: active tab "${tab.text}" must stand out from the bar`);
 }
 const settings=frame.tabs.find(tab=>tab.view==='settings');
 check(settings?.text==='Ajustes'&&settings?.label==='Empresas e ajustes',`${label}: fifth tab must read "Ajustes" and keep its full name for screen readers (${settings?.text} / ${settings?.label})`);
 // M25-03: no empty strip after the footer, nothing hidden behind the bar.
 check(frame.end.gap>=0&&frame.end.gap<=16,`${label}: ${frame.end.gap} px between the footer and the navigation bar (expected 0 to 16)`);
 check(frame.end.covered.length===0,`${label}: content under the navigation bar at the end of the page: ${frame.end.covered.slice(0,3).join(', ')}`);
 // M25-05: from 360 px the "+" lives inside the bar, beside the tabs; below that it stays in the header.
 if(width>=360)for(const [moment,add] of [['top',frame.start],['end',frame.end.add]])check(add.inside&&!add.overTab&&add.hit,`${label}: "+" must sit inside the navigation bar without covering a tab (page ${moment}: ${JSON.stringify(add)})`);
 else check(frame.top.addInHeader,`${label}: below 360 px the "+" stays in the header`);
 // M25-06: header controls are comfortable targets, on one row, with "Sair" away from the pending count.
 if(width>=360){
  for(const item of frame.top.heights)check(item.height>=44,`${label}: header control ${item.where} is ${item.height} px tall`);
  check(Math.max(...frame.top.tops)-Math.min(...frame.top.tops)<=2,`${label}: header actions must stay on one row (tops ${frame.top.tops.join(', ')})`);
  if(frame.top.exitGap!==null)check(frame.top.exitGap>=16,`${label}: "Sair" is ${Math.round(frame.top.exitGap)} px from the pending count (minimum 16)`);
 }
 return frame.top.badge;
};
/* Issue #25, reading floor (M25-07): the title of a card is never smaller than its supporting text. */
const hierarchyChecks=async(page,check,label,selector)=>{
 const rows=await page.evaluate(selector=>[...document.querySelectorAll(selector)].filter(__qa.visible).map(strong=>{const small=strong.parentElement.querySelector('small');return {title:parseFloat(getComputedStyle(strong).fontSize),support:small&&__qa.visible(small)?parseFloat(getComputedStyle(small).fontSize):0};}),selector);
 check(rows.length>0,`${label}: fixture must show ${selector}`);
 check(rows.every(row=>row.title>=row.support),`${label}: ${selector} smaller than its supporting text`);
};
/* Issue #25, long dialogs (M25-09, M25-10): selects are full-height fields; the main button and the "×" stay in view. */
const selectChecks=async(page,check,label,scope)=>{
 const selects=await page.evaluate(scope=>[...document.querySelectorAll(scope+' select')].filter(__qa.visible).map(e=>({where:__qa.name(e),height:Math.round(e.getBoundingClientRect().height),fontSize:getComputedStyle(e).fontSize})),scope);
 for(const select of selects)check(select.height>=44&&select.fontSize==='16px',`${label}: select ${select.where} is ${select.height} px tall with ${select.fontSize} text`);
 return selects.length;
};
const sheetChecks=async(page,check,label)=>{
 const sheet=await page.evaluate(()=>{
  const {visible,box,within,hit}=__qa,dialog=document.querySelector('dialog[open]'),submit=dialog.querySelector('form>button.full[type="submit"]'),close=dialog.querySelector('.close-dialog');
  const screen={left:0,top:0,right:innerWidth,bottom:innerHeight};
  const opened={scrolls:dialog.scrollHeight>dialog.clientHeight+1,submitVisible:within(box(submit),screen)&&within(box(submit),box(dialog)),submitHit:hit(submit)};
  dialog.scrollTop=dialog.scrollHeight;
  const end={closeVisible:within(box(close),screen)&&within(box(close),box(dialog)),closeHit:hit(close)};
  const fields=[...dialog.querySelectorAll('form input,form select,form textarea')].filter(e=>visible(e)&&!e.closest('details:not([open])'));
  const last=fields[fields.length-1];last.scrollIntoView();
  end.lastField=__qa.name(last);end.lastBottom=box(last).bottom;end.submitTop=box(submit).top;
  dialog.scrollTop=0;
  return {opened,end};
 });
 check(sheet.opened.submitVisible&&sheet.opened.submitHit,`${label}: main button must be visible and reachable as soon as the dialog opens (${JSON.stringify(sheet.opened)})`);
 check(sheet.end.closeVisible&&sheet.end.closeHit,`${label}: "×" must stay visible after scrolling the dialog to the end`);
 check(sheet.end.lastBottom<=sheet.end.submitTop+.5,`${label}: last field ${sheet.end.lastField} ends at ${Math.round(sheet.end.lastBottom)}, under the main button (${Math.round(sheet.end.submitTop)})`);
 return sheet.opened.scrolls;
};
const openGeneralGoal=page=>page.evaluate(()=>{const button=[...document.querySelectorAll('#general-actions button')].find(b=>b.textContent.startsWith('Criar metas'));button?.click();return !!button;});
(async()=>{
 served=await startServer(state,baselineRef);
 const origin=served.origin;
 const cases=[['webkit',320],['webkit',360],['webkit',375],['webkit',390],['webkit',430],['webkit',600],['webkit',768],['webkit',1024],['webkit',1440],['chromium',390],['chromium',1440]];
 const results=[],failures=[];
 const check=(ok,message)=>{if(!ok)failures.push(message);};
 const loaded=page=>page.waitForFunction(()=>document.querySelector('#hero-guaranteed[data-cents]')?.dataset.cents);

 for(const [engine,width] of cases){
  const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
  openBrowsers.push(browser);
  const context=await browser.newContext({viewport:{width,height:844},isMobile:width<=1023,hasTouch:width<=1023,reducedMotion:'reduce'});
  await context.addInitScript(helpers);
  if(baselineRef)await context.addInitScript(()=>localStorage.setItem('meta-ui:display-mode',innerWidth<=1023?'mobile':'desktop'));
  const page=await context.newPage(),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  // The browser's day matches the fixture: otherwise monthly.js reloads the state one second after opening
  // (day-change check) and redraws the lists in the middle of a measurement.
  await page.clock.setFixedTime(new Date(FIXTURE_DATE+'T15:00:00-03:00'));
  await page.goto(origin+'/index.html');
  await loaded(page);
  await page.waitForTimeout(200);
  if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
  const financial=await page.locator('#hero-guaranteed').innerText();
  const mode=await page.locator('html').getAttribute('data-display-mode');
  assert.equal(mode,width<=1023?'mobile':'desktop');
  if(width===390||width===1440)await page.screenshot({path:path.join(output,`${baselineRef?'before':'after'}-${engine}-${width}.png`)});
  if(baselineRef){results.push({engine,width,mode,baseline:true});await browser.close();continue;}
  const label=`${engine} ${width}`,mobile=width<=1023,audits={},badges={};
  // Reading floor: HTML text under 12 px always fails; chart text (SVG) and small targets wait for later steps unless MOBILE_STRICT=1.
  const comfort=async where=>{
   const audit=await page.evaluate(()=>__qa.audit());audits[where]=audit;
   const html=audit.smallText.filter(item=>!item.svg),drawn=audit.smallText.filter(item=>item.svg);
   check(html.length===0,`${label} ${where}: ${html.length} text(s) under 12 px, e.g. ${JSON.stringify(html[0])}`);
   if(strict){check(drawn.length===0,`${label} ${where}: ${drawn.length} chart text(s) under 12 px, e.g. ${JSON.stringify(drawn[0])}`);check(audit.smallTargets.length===0,`${label} ${where}: ${audit.smallTargets.length} target(s) under 44 px, e.g. ${JSON.stringify(audit.smallTargets[0])}`);}
  };
  if(mobile){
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
    assert(geometry.maxRadius<geometry.innerRadius,`${label}: ${percent} touches progress stroke`);
    assert(geometry.captionBelow&&geometry.captionWithin,`${label}: caption must be outside progress ring`);
   }
   await page.reload();await loaded(page);
   if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
  }
  const signature=await page.evaluate(()=>__qa.domSignature());
  let menus={menus:0,inline:0};
  for(const view of ['home','agenda','records','analysis','settings']){
   // A tab that cannot be tapped is reported, then opened directly so the remaining checks still run.
   const tab=page.locator(`.view-nav [data-open-view="${view}"]`);
   try{await tab.click({timeout:5000});}catch{check(false,`${label} ${view}: navigation tab cannot be tapped (something covers it)`);await tab.evaluate(e=>e.click());}
   check((await visibleWidths(page)).length===0,`${label} ${view}: elements outside viewport`);
   const scroll=await page.evaluate(()=>({page:document.documentElement.scrollWidth,screen:innerWidth}));
   check(scroll.page<=scroll.screen+1,`${label} ${view}: horizontal scrolling (page ${scroll.page} px on a ${scroll.screen} px screen)`);
   if(view==='agenda')await agendaChecks(page,check,label);
   if(view==='records')menus=await recordMenuChecks(page,check,label);
   if(mobile){
    await comfort(view);
    badges[view]=await frameChecks(page,check,`${label} ${view}`,width);
    if(view==='home'){
     await hierarchyChecks(page,check,`${label} home`,'.achievement-badge strong');
     // The action plan keeps 14 px even without the owner class the hosted page adds.
     const plan=await page.evaluate(()=>{const body=document.body,owner=body.classList.contains('cloud-owner');body.classList.remove('cloud-owner');const size=getComputedStyle(document.querySelector('#hero-action-plan')).fontSize;body.classList.toggle('cloud-owner',owner);return size;});
     check(plan==='14px',`${label}: #hero-action-plan has ${plan} text without the owner class`);
     // A touch leaves :hover behind: the current tab must still be marked.
     await tab.hover();
     check(await tab.evaluate(e=>{const own=getComputedStyle(e).backgroundColor;return own!=='rgba(0, 0, 0, 0)'&&own!==getComputedStyle(e.parentElement).backgroundColor;}),`${label}: active tab loses its mark on hover`);
     await page.mouse.move(1,1);
     // M25-03: the notice floats right above the bar. Shown for the measurement only, nothing is sent.
     const notice=await page.evaluate(()=>{const toast=document.querySelector('#toast'),hidden=toast.hidden,text=toast.textContent;toast.textContent='Aviso de teste';toast.hidden=false;const gap=__qa.box(document.querySelector('.view-nav')).top-__qa.box(toast).bottom;toast.hidden=hidden;toast.textContent=text;return gap;});
     check(notice>=8,`${label}: the notice must float at least 8 px above the navigation bar (${Math.round(notice)} px)`);
    }
    if(view==='records'){
     await hierarchyChecks(page,check,`${label} records`,'.record-description strong');
     check(await selectChecks(page,check,`${label} records`,'main')>=3,`${label} records: fixture must show the three filter selects`);
    }
   }
  }
  if(mobile){
   // "Esperando você" (confirmations) is not a tab: it opens from the pending count in the header.
   await page.locator('#pending-badge').click();
   check(await page.evaluate(()=>document.body.dataset.view)==='confirmations',`${label}: the pending count must open the confirmations screen`);
   await comfort('confirmations');
   badges.confirmations=await frameChecks(page,check,`${label} confirmations`,width);
   check(badges.confirmations!==badges.home,`${label}: the pending count must look selected on the confirmations screen`);
  }
  await page.locator('.view-nav [data-open-view="home"]').click({timeout:5000}).catch(()=>page.locator('.view-nav [data-open-view="home"]').evaluate(e=>e.click()));
  if(mobile&&[360,390,430].includes(width)){
   // M25-08: on a short phone the amount, the ring and the next action fit above the bar without opening "Detalhes da meta".
   await page.setViewportSize({width,height:664});
   const fold=await page.evaluate(()=>{
    const {box,within}=__qa;scrollTo(0,0);
    const area={left:0,top:0,right:innerWidth,bottom:box(document.querySelector('.view-nav')).top},inside=selector=>within(box(document.querySelector(selector)),area);
    return {closed:!document.querySelector('.mobile-goal-details').open,next:inside('#next-action'),amount:inside('#hero-guaranteed'),ring:inside('.goal-ring'),order:[...document.querySelector('.command-content').children].map(e=>e.classList[0]||e.id).join(' ')};
   });
   check(fold.closed&&fold.next&&fold.amount&&fold.ring,`${label}: first fold must show the amount, the ring and the next action (${JSON.stringify(fold)})`);
   check(/command-progress next-step command-sprint mobile-goal-details$/.test(fold.order),`${label}: phone order of the hero is "${fold.order}"`);
   await page.setViewportSize({width,height:844});
  }
  for(const [shortcut,category]of[['quick-receive','freelance'],['quick-salary','salary'],['quick-project','project']]){
   await page.locator('#quick-add').click();await page.locator('#'+shortcut).click();
   assert.equal(await page.locator('#job-category').inputValue(),category);
   assert.equal(await page.locator('#job-work-date').evaluate(e=>e.required),category==='freelance');
   assert.deepEqual(await visibleWidths(page),[],`${label}: form fields fit`);
   if(mobile)check(await selectChecks(page,check,`${label} ${shortcut}`,'dialog[open]')>=2,`${label} ${shortcut}: fixture dialog must show its selects`);
   await page.locator('#job-source').fill('Origem fictícia');await page.locator('#job-value').fill('123,45');
   await page.locator('#job-dialog .close-dialog').click();
  }
  for(const shortcut of ['quick-shift','quick-place','quick-schedule']){
   await page.locator('#quick-add').click();await page.locator('#'+shortcut).click();
   assert.deepEqual(await visibleWidths(page),[],`${label} ${shortcut}: fields fit`);
   if(mobile)check(await selectChecks(page,check,`${label} ${shortcut}`,'dialog[open]')>=1,`${label} ${shortcut}: fixture dialog must show its selects`);
   await page.locator('dialog[open] .close-dialog').click();
  }
  if(mobile&&(width===360||width===390)){
   // M25-10 and M25-11: long dialogs on a 780 px tall phone, then with the keyboard taking half of the screen.
   await page.setViewportSize({width,height:780});
   const longDialogs=[['job',async()=>{await page.locator('#quick-add').click();await page.locator('#quick-receive').click();}],['schedule',async()=>{await page.locator('#quick-add').click();await page.locator('#quick-schedule').click();}],['general-goal',async()=>check(await openGeneralGoal(page),`${label}: fixture must offer "Criar metas"`)]];
   for(const [name,open] of longDialogs){
    await open();await page.locator('dialog[open]').waitFor();
    check(await sheetChecks(page,check,`${label} ${name} dialog`),`${label} ${name} dialog: fixture dialog must be longer than the screen`);
    if(name==='job'){
     await page.setViewportSize({width,height:360});
     await page.waitForFunction(()=>document.documentElement.dataset.compactViewport==='true');
     const onScreen=selector=>page.evaluate(selector=>{const r=__qa.box(document.querySelector(selector));return r.top>=-.5&&r.bottom<=innerHeight+.5;},selector);
     check(await onScreen('dialog[open]'),`${label}: the dialog must fit the space left by the keyboard`);
     await page.locator('#job-notes').focus();await page.waitForTimeout(400);
     check(await onScreen('#job-notes'),`${label}: the focused field must stay visible with the keyboard open`);
     check(await page.evaluate(()=>{const dialog=document.querySelector('dialog[open]'),submit=dialog.querySelector('form>button.full[type="submit"]');dialog.scrollTop=dialog.scrollHeight;const r=__qa.box(submit),reached=r.top>=-.5&&r.bottom<=innerHeight+.5&&__qa.hit(submit);dialog.scrollTop=0;return reached;}),`${label}: the main button must be reachable by scrolling the dialog with the keyboard open`);
     await page.setViewportSize({width,height:780});
     await page.waitForFunction(()=>document.documentElement.dataset.compactViewport==='false');
    }
    await page.locator('dialog[open] .close-dialog').click();
   }
   await page.setViewportSize({width,height:844});
  }
  if(!mobile){
   // M25-11 is phone only: on the computer focusing a field never moves the dialog afterwards.
   await page.locator('#quick-add').click();await page.locator('#quick-receive').click();
   const before=await page.evaluate(()=>{document.querySelector('#job-notes').focus();return document.querySelector('#job-dialog').scrollTop;});
   await page.waitForTimeout(400);
   check(await page.evaluate(()=>document.querySelector('#job-dialog').scrollTop)===before,`${label}: focusing a field must not move the dialog on the computer`);
   await page.locator('#job-dialog .close-dialog').click();
  }
  await page.locator('#open-assistant').click();assert(await page.locator('#message-input').isVisible());
  // M25-12: on the phone opening the chat does not focus the field (no keyboard over the proposal); the computer is unchanged.
  const focus=await page.evaluate(()=>({field:document.activeElement?.id==='message-input',panel:!!document.activeElement?.closest('#assistant-panel')}));
  if(mobile){
   check(!focus.field&&focus.panel,`${label}: opening the chat must focus the panel, not the message field (${JSON.stringify(focus)})`);
   if(width>=360)check(await page.evaluate(()=>{const r=__qa.box(document.querySelector('#quick-add'));return !!document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)?.closest('#assistant-panel');}),`${label}: the open chat must cover the "+"`);
   await comfort('chat');
   await page.locator('#message-input').click();
   check(await page.evaluate(()=>document.activeElement?.id)==='message-input',`${label}: tapping the message field must focus it`);
  }else check(focus.field,`${label}: on the computer the chat still focuses the message field`);
  await page.locator('#message-input').fill('Mensagem fictícia, sem envio');
  if(mobile){
   await page.setViewportSize({width,height:360});
   await page.waitForFunction(()=>document.documentElement.dataset.compactViewport==='true');
   assert(await page.locator('#send-chat').evaluate(e=>{const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight+1;}),`${label}: composer fits a reduced viewport`);
   await page.setViewportSize({width,height:844});
  }
  assert.deepEqual(await visibleWidths(page),[],`${label}: assistant fits`);
  await page.locator('#close-assistant').click();
  const original=await page.evaluate(()=>({ledger:state.ledger,received:state.received_cents,pending:state.pending_cents,mapped:state.mapped_cents,monthly:state.monthly_pending_cents}));
  await page.locator('#display-mode-toggle').click();
  const other=await page.locator('html').getAttribute('data-display-mode');
  assert.notEqual(other,mode);
  // M25-04 and M25-08 undo themselves: the computer gets the full tab name and the original hero order back.
  const swapped=await page.evaluate(()=>{const tab=document.querySelector('.view-nav [data-open-view="settings"]');return {tab:tab.textContent+'|'+(tab.getAttribute('aria-label')||''),hero:[...document.querySelector('.command-content').children].map(e=>e.classList[0]||e.id).join(' ')};});
  check(swapped.tab===(other==='mobile'?'Ajustes|Empresas e ajustes':'Empresas e ajustes|'),`${label}: fifth tab after switching to ${other} is "${swapped.tab}"`);
  check((other==='mobile'?/command-progress next-step command-sprint mobile-goal-details$/:/command-progress command-sprint next-step$/).test(swapped.hero),`${label}: hero order after switching to ${other} is "${swapped.hero}"`);
  await page.locator('#display-mode-toggle').click();
  assert.equal(await page.locator('html').getAttribute('data-display-mode'),mode);
  assert.equal(await page.locator('#hero-guaranteed').innerText(),financial);
  assert.deepEqual(await page.evaluate(()=>({ledger:state.ledger,received:state.received_cents,pending:state.pending_cents,mapped:state.mapped_cents,monthly:state.monthly_pending_cents})),original);
  // Round trip: switching the mode and coming back leaves the page structure exactly as it was.
  assert.equal(await page.evaluate(()=>__qa.domSignature()),signature,`${label}: page structure changed after switching display mode and back`);
  assert.deepEqual(errors,[],'no browser script errors');
  results.push({engine,width,mode,views:5,forms:6,recordMenus:menus.menus,inlineForms:menus.inline,errors:0,...(mobile?{smallText:Object.fromEntries(Object.entries(audits).map(([view,a])=>[view,a.smallText.length])),smallTargets:Object.fromEntries(Object.entries(audits).map(([view,a])=>[view,a.smallTargets.length])),audits}:{})});
  await browser.close();
 }
 for(const browser of openBrowsers)await browser.close();
 const writes=served.writes();
 fs.writeFileSync(path.join(output,baselineRef?'baseline.json':'results.json'),JSON.stringify({cases:results,writes,failures},null,2));
 assert.equal(writes,0,'visual tests never submit financial data');
 assert.deepEqual(failures,[],`${failures.length} layout check(s) failed`);
 const phone=results.filter(r=>r.audits),sum=key=>phone.reduce((total,r)=>total+Object.values(r[key]).reduce((a,b)=>a+b,0),0);
 console.log(JSON.stringify({cases:results.length,viewChecks:baselineRef?0:results.length*5,forms:baselineRef?0:results.length*6,recordMenus:results.reduce((t,r)=>t+(r.recordMenus||0),0),inlineForms:results.reduce((t,r)=>t+(r.inlineForms||0),0),pendingAudit:baselineRef?undefined:{strict,smallText:sum('smallText'),smallTargets:sum('smallTargets')},writes,output}));
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{for(const browser of openBrowsers)await browser.close();served?.close();});
