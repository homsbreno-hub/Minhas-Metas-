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
/* Baseline mode (captures from a git ref, no checks): MOBILE_LAYOUT_BASELINE_REF. It used to be MOBILE_BASE_REF, the same
 * name desktop-identical.cjs uses for its base, so exporting it for that test silently turned this one into 0 checks. */
const baselineRef=process.env.MOBILE_LAYOUT_BASELINE_REF;
if(process.env.MOBILE_BASE_REF&&!baselineRef)console.log('MOBILE_BASE_REF is for desktop-identical.cjs and is ignored here; use MOBILE_LAYOUT_BASELINE_REF for baseline captures.');
/* The comfort audit always fails on HTML text under 12 px. MOBILE_STRICT=1 also fails on what later steps
 * of issue #25 still have to fix (chart text inside the SVG, touch targets under 44 px in the content);
 * without it those are only recorded in results.json. */
const strict=process.env.MOBILE_STRICT==='1';
let served;
/* Page-side helpers (window.__qa). Read-only: they measure, never change data. */
const helpers=()=>{
 // checkVisibility() tells apart what sits inside a folded <details>: it keeps a box there, but nobody sees it.
 const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none'&&(typeof e.checkVisibility!=='function'||e.checkVisibility());};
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
 /* Lines of text an element really takes, whatever its line-height. */
 const lines=e=>{const range=document.createRange();range.selectNodeContents(e);return new Set([...range.getClientRects()].filter(r=>r.width>0).map(r=>Math.round(r.top/6))).size;};
 /* Phone only: an open record menu (or its inline form) stays in the flow of the page, inside its entry, and pushes the next entry or month down instead of covering it. */
 const inFlow=panel=>{if(document.documentElement.dataset.displayMode!=='mobile')return true;const row=panel.closest('.record-row');let next=row&&(row.nextElementSibling||row.parentElement.nextElementSibling);while(next&&!visible(next))next=next.nextElementSibling;return !!row&&box(panel).bottom<=box(row).bottom+.5&&(!next||box(next).top>=box(panel).bottom-.5);};
 window.__qa={visible,name,effectiveFontSize,domSignature,reach,audit,box,within,overlaps,hit,lines,inFlow};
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
  const opened=await summary.evaluate(e=>{const menu=e.parentElement,panel=menu.querySelector('.record-popover');return {open:menu.open&&__qa.visible(panel),problems:__qa.reach(panel),flow:__qa.inFlow(panel),labels:[...panel.querySelectorAll('button')].map(b=>b.textContent)};});
  check(opened.open,`${label}: record menu ${index+1} must open on tap`);
  check(opened.problems.length===0,`${label}: record menu ${index+1} outside the screen: ${opened.problems.slice(0,3).join('; ')}`);
  check(opened.flow,`${label}: record menu ${index+1} must push the next entry down instead of covering it`);
  for(const [action,back] of [['Outro valor','Voltar'],['Mudar data','Voltar'],['Não vou receber','Manter registro'],['Cancelar registro','Manter registro']]){
   if(!opened.labels.includes(action))continue;
   const form=await summary.evaluate((e,action)=>{const menu=e.parentElement;[...menu.querySelectorAll('.record-popover button')].find(b=>b.textContent===action).click();const form=menu.querySelector('.inline-confirm');return form?{shown:__qa.visible(form),problems:__qa.reach(form),flow:__qa.inFlow(form)}:null;},action);
   check(form?.shown,`${label}: "${action}" must open its inline form in record menu ${index+1}`);
   if(form){inline++;check(form.problems.length===0,`${label}: "${action}" form of record menu ${index+1} outside the screen: ${form.problems.slice(0,3).join('; ')}`);check(form.flow,`${label}: "${action}" form of record menu ${index+1} must push the next entry down instead of covering it`);}
   await summary.evaluate((e,back)=>{const menu=e.parentElement;[...menu.querySelectorAll('.inline-confirm button')].find(b=>b.textContent===back)?.click();return !menu.querySelector('.inline-confirm');},back).then(closed=>check(closed,`${label}: "${back}" must close the inline form`));
  }
  await summary.evaluate(e=>{e.parentElement.open=false;});
 }
 check(inline>=4,`${label}: fixture must exercise "Outro valor", "Mudar data" and the cancel confirmation (${inline} opened)`);
 // Phone: a single rule above each month (the entry right above it draws none).
 const doubled=await page.evaluate(()=>document.documentElement.dataset.displayMode!=='mobile'?null:[...document.querySelectorAll('.record-row:has(+.record-month),.record-month>.record-row:last-child')].map(row=>getComputedStyle(row).borderBottomColor));
 if(doubled)check(doubled.length>0&&doubled.every(color=>color==='rgba(0, 0, 0, 0)'),`${label}: the entry right above a month must not draw a second rule (${doubled.join(', ')})`);
 return {menus:count,inline};
};
/* Issue #25, frame of every screen (M25-03 to M25-06 and the owner's decision of 24/12/2026): one-line header with brand, chat and
 * pending count; bottom navigation; "+" anchored in the bar; page end. */
const frameChecks=async(page,check,label,width)=>{
 const frame=await page.evaluate(()=>{
  const {visible,name,box,within,overlaps,hit}=__qa;
  const nav=document.querySelector('.view-nav'),navBox=box(nav);
  const tabs=[...nav.querySelectorAll('[data-open-view]')].filter(visible).map(tab=>{const range=document.createRange();range.selectNodeContents(tab);const text=range.getBoundingClientRect(),style=getComputedStyle(tab),own=box(tab);return {view:tab.dataset.openView,text:tab.textContent,label:tab.getAttribute('aria-label'),active:tab.classList.contains('active'),fontSize:parseFloat(style.fontSize),background:style.backgroundColor,height:own.height,textHeight:text.height,fits:tab.scrollWidth<=tab.clientWidth&&text.left>=own.left-.5&&text.right<=own.right+.5,box:own};});
  const add=document.querySelector('#quick-add'),addBox=box(add);
  const actions=document.querySelector('.top-actions'),row=[...actions.children].filter(e=>visible(e)&&getComputedStyle(e).position!=='fixed');
  const badge=document.querySelector('#pending-badge'),header=document.querySelector('.topbar'),brand=header.querySelector('.brand'),chat=document.querySelector('#open-assistant'),line=[brand,...row];
  const middle=e=>{const r=e.getBoundingClientRect();return r.top+r.height/2;};
  const top={heights:line.map(e=>({where:name(e),height:Math.round(e.getBoundingClientRect().height*10)/10})),middles:line.map(e=>Math.round(middle(e))),row:row.map(name).join(' '),height:Math.round(box(header).height),
   inside:line.every(e=>within(box(e),box(header)))&&line.every((e,index)=>line.slice(index+1).every(other=>!overlaps(box(e),box(other)))),
   strays:[...header.querySelectorAll('#display-mode-toggle,button:not([id])')].filter(visible).map(e=>e.textContent.trim()),
   brandWidth:Math.round(box(brand.querySelector('.brand-greeting')).width),chat:chat.textContent+'|'+(chat.getAttribute('aria-label')||''),badge:getComputedStyle(badge).backgroundColor,addInHeader:within(addBox,box(header))};
  const anchored=()=>{const now=box(add),bar=box(nav);return {inside:within(now,bar),overTab:[...nav.querySelectorAll('[data-open-view]')].filter(visible).some(tab=>overlaps(now,box(tab))),hit:hit(add)};};
  const start=anchored();
  // Page end: the footer stops right above the bar and nothing of the content stays under it.
  scrollTo(0,document.documentElement.scrollHeight);
  const footer=box(document.querySelector('footer')),bar=box(nav);
  const covered=[...document.querySelectorAll('main button,main a,main summary,main input,main select,footer a,footer button')].filter(visible).filter(e=>overlaps(box(e),bar)).map(name);
  const end={gap:Math.round((bar.top-footer.bottom)*10)/10,covered,add:anchored()};
  scrollTo(0,0);
  return {navBackground:getComputedStyle(nav).backgroundColor,navBox,tabs,top,start,end,addGap:Math.round((box(add).left-Math.max(...tabs.map(tab=>tab.box.right)))*10)/10};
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
 // The last tab (with its mark when it is the current one) and the "+" do not touch: 4 px at 360, 8 px from 375.
 if(width>=360)check(frame.addGap>=(width>=375?7.5:3.5),`${label}: only ${frame.addGap} px between the last tab and the "+"`);
 // Decision of 24/12/2026: the header is one line with the brand, the chat and the pending count only ("+" stays there below 360 px);
 // "Sair" and the layout toggle live in "Empresas e ajustes". M25-06: its controls are comfortable targets.
 check(frame.top.row===(width>=360?'#open-assistant #pending-badge':'#open-assistant #quick-add #pending-badge'),`${label}: the header must show only the chat and the pending count beside the brand (${frame.top.row})`);
 check(frame.top.strays.length===0,`${label}: "Sair" and the layout toggle must not be in the header (${frame.top.strays.join(', ')})`);
 check(Math.max(...frame.top.middles)-Math.min(...frame.top.middles)<=3&&frame.top.inside&&frame.top.height<=76,`${label}: the header must be one line (${frame.top.height} px tall, middles ${frame.top.middles.join(', ')}, inside ${frame.top.inside})`);
 check(frame.top.chat==='Rei|Abrir o Rei, parceiro de metas',`${label}: the chat button must read "Rei" and keep its full name for screen readers (${frame.top.chat})`);  // #88
 if(width>=360){
  for(const item of frame.top.heights)check(item.height>=44,`${label}: header control ${item.where} is ${item.height} px tall`);
  check(frame.top.brandWidth>=90,`${label}: the greeting has only ${frame.top.brandWidth} px in the header`);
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
/* Every dialog, long or short: the main button and the "×" are in view the moment it opens. */
const openedChecks=async(page,check,label)=>{
 const opened=await page.evaluate(()=>{
  const {box,within,hit}=__qa,dialog=document.querySelector('dialog[open]'),submit=dialog?.querySelector('form>button.full[type="submit"]'),close=dialog?.querySelector('.close-dialog');
  if(!submit||!close)return null;
  const screen={left:0,top:0,right:innerWidth,bottom:innerHeight};
  return {submit:within(box(submit),screen)&&within(box(submit),box(dialog))&&hit(submit),close:within(box(close),screen)&&hit(close),sheet:box(dialog).top>=-.5&&box(dialog).bottom<=innerHeight+.5};
 });
 check(opened&&opened.submit&&opened.close&&opened.sheet,`${label}: main button and "×" must be in view when the dialog opens (${JSON.stringify(opened)})`);
};
/* Issue #25, Registros (M25-13, M25-14): filters folded into one line with the shortcut to the totals on the first screen; value and
 * status side by side in each entry. Filters are applied and cleared here: that only reads (writes stays 0). */
const recordChecks=async(page,check,label,width,comfort)=>{
 const phone=[360,390,430].includes(width),caption=()=>page.locator('#filter-caption').innerText();
 if(phone)await page.setViewportSize({width,height:780});
 const fold=await page.evaluate(()=>{
  const {box,visible}=__qa;scrollTo(0,0);
  const details=document.querySelector('.mobile-filter-details'),form=document.querySelector('#income-filter-form');
  return {details:!!details,open:!!details?.open,inside:!!details&&form.parentElement===details,summary:details?box(details.querySelector('summary')).height:0,caption:visible(document.querySelector('#filter-caption')),totals:box(document.querySelector('#records-earnings-entry')).bottom,bar:box(document.querySelector('.view-nav')).top};
 });
 check(fold.details&&fold.inside&&!fold.open,`${label}: the filters must start folded inside "Filtrar período e empresa" (${JSON.stringify(fold)})`);
 check(fold.summary>=44,`${label}: the filter line is ${fold.summary} px tall`);
 check(fold.caption,`${label}: the caption with the current filter must stay visible`);
 if(phone)check(fold.totals<=fold.bar+.5,`${label}: the shortcut to the totals (issue #29: they live in "Meus trabalhos e ganhos") must show on the first screen (ends at ${Math.round(fold.totals)}, bar at ${Math.round(fold.bar)})`);
 if(phone)await page.setViewportSize({width,height:844});
 if(!fold.details)return;
 const initial=await caption();
 await page.locator('.mobile-filter-details>summary').click();
 const opened=await page.evaluate(()=>{
  const {box,visible}=__qa,form=document.querySelector('#income-filter-form');
  return {open:document.querySelector('.mobile-filter-details').open,fields:[...form.querySelectorAll('.filter-grid input,.filter-grid select')].filter(visible).length,buttons:[...form.querySelectorAll('.filter-actions .button')].filter(visible).map(button=>Math.round(box(button).height)),outside:__qa.reach(form).slice(0,3),page:document.documentElement.scrollWidth,screen:innerWidth};
 });
 check(opened.open&&opened.fields===6&&opened.buttons.length===3,`${label}: opening the filters must show six fields and three buttons (${JSON.stringify(opened)})`);
 check(opened.buttons.every(height=>height>=44),`${label}: filter buttons under 44 px (${opened.buttons.join(', ')})`);
 check(opened.outside.length===0&&opened.page<=opened.screen+1,`${label}: open filters leave the screen: ${opened.outside.join('; ')} (page ${opened.page} px)`);
 check(await selectChecks(page,check,`${label} filters`,'main')>=3,`${label}: fixture must show the three filter selects`);
 await comfort('records-filters');
 await page.locator('#filter-this-month').click();
 await page.waitForFunction(text=>document.querySelector('#filter-caption').textContent!==text,initial,{timeout:5000}).catch(()=>{});
 const month=await caption();
 check(month!==initial&&/01\/12/.test(month),`${label}: "Este mês" must apply the month (caption "${month}")`);
 await page.locator('#filter-category').selectOption('freelance');await page.locator('#apply-filters').click();
 await page.waitForFunction(()=>/^Freelances/.test(document.querySelector('#filter-caption').textContent),null,{timeout:5000}).catch(()=>{});
 check(/^Freelances/.test(await caption()),`${label}: "Aplicar filtros" must apply the chosen type (caption "${await caption()}")`);
 await page.locator('#reset-filters').click();
 await page.waitForFunction(text=>document.querySelector('#filter-caption').textContent===text,initial,{timeout:5000}).catch(()=>{});
 check(await caption()===initial,`${label}: "Limpar filtros" must bring the default filter back (caption "${await caption()}")`);
 await page.locator('.mobile-filter-details>summary').click();
 check(await page.evaluate(()=>!document.querySelector('.mobile-filter-details').open),`${label}: the filter line must fold again`);
 const rows=await page.evaluate(()=>{
  const {box,visible}=__qa;
  return [...document.querySelectorAll('.record-row')].filter(visible).map(row=>{
   const value=box(row.querySelector('.record-value>strong')),chip=box(row.querySelector('.record-value .status-chip')),primary=row.querySelector('.record-actions>.button.primary'),own=box(row);
   return {height:own.height,valueLeft:value.left,descriptionLeft:box(row.querySelector('.record-description')).left,chipHeight:chip.height,sameLine:Math.abs((value.top+value.height/2)-(chip.top+chip.height/2))<=6,inside:Math.max(value.right,chip.right)<=own.right+.5,primary:primary?box(primary):null};
  });
 });
 const pending=rows.filter(row=>row.primary);
 check(pending.length>=3,`${label}: fixture must list entries waiting for payment (${pending.length})`);
 for(const [index,row] of rows.entries()){
  check(Math.abs(row.valueLeft-row.descriptionLeft)<=1,`${label}: value of entry ${index+1} must start under its name (${Math.round(row.valueLeft)} vs ${Math.round(row.descriptionLeft)})`);
  check(row.chipHeight<=34&&row.inside,`${label}: status of entry ${index+1} must fit on one line inside the card (${Math.round(row.chipHeight)} px tall)`);
  if(width>=390)check(row.sameLine,`${label}: value and status of entry ${index+1} must share a line`);
  if(row.primary)check(row.primary.height>=48&&(width<360||row.primary.width>=120),`${label}: "Recebi" of entry ${index+1} is ${Math.round(row.primary.width)}x${Math.round(row.primary.height)} px`);
 }
 const average=pending.reduce((total,row)=>total+row.height,0)/(pending.length||1);
 if(width===390)check(average<=280,`${label}: entries waiting for payment average ${Math.round(average)} px (limit 280)`);
};
/* Issue #25, "Esperando você" (M25-15): no frame inside a frame, amount beside the name, main action across the card. */
const confirmationChecks=async(page,check,label,width)=>{
 const screen=await page.evaluate(()=>{
  const {box,visible}=__qa,center=document.querySelector('.confirmation-center');
  const apart=buttons=>{let least=Infinity;for(const [index,a] of buttons.entries())for(const b of buttons.slice(index+1))least=Math.min(least,Math.max(a.left-b.right,b.left-a.right,a.top-b.bottom,b.top-a.bottom));return least;};
  return {focus:document.activeElement?.id,border:getComputedStyle(center).borderTopWidth,page:document.documentElement.scrollWidth,screen:innerWidth,cards:[...center.querySelectorAll('.confirmation-card')].map(card=>{
   const style=getComputedStyle(card),head=card.querySelector('.confirmation-head'),payment=card.querySelector('.payment-actions'),proposal=card.querySelector('.proposal-actions'),actions=payment||proposal,primary=actions?.querySelector('.button.primary'),buttons=[...card.querySelectorAll('button')].filter(visible).map(box);
   const others=proposal?[...proposal.querySelectorAll('.button:not(.primary)')].map(box):[];
   return {inner:card.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight),kind:payment?'payment':proposal?'proposal':'other',
    head:head?{right:box(head).right,valueRight:box(head.querySelector('.confirmation-value')).right,valueTop:box(head.querySelector('.confirmation-value')).top,nameTop:box(head.querySelector('strong')).top,name:head.querySelector('strong').textContent}:null,
    actions:actions?box(actions).width:0,primary:primary?box(primary):null,top:card.firstElementChild?box(card.firstElementChild).top-box(card).top-parseFloat(style.borderTopWidth)-parseFloat(style.paddingTop):0,shortest:Math.min(...buttons.map(button=>button.height)),apart:apart(buttons),between:others.length===2?others[1].left-others[0].right:null};
  })};
 });
 check(screen.focus==='central-title',`${label}: the title must receive focus when the screen opens from the pending count (${screen.focus})`);
 check(screen.border==='0px',`${label}: the confirmations panel must not draw a frame around the cards (${screen.border})`);
 check(screen.page<=screen.screen+1,`${label}: horizontal scrolling (page ${screen.page} px)`);
 check(screen.cards.filter(card=>card.kind==='payment').length>=2&&screen.cards.some(card=>card.kind==='proposal')&&screen.cards.some(card=>card.head?.name===LONG_PLACE),`${label}: fixture must show two payments (one with the long name) and the assistant's proposal`);
 for(const [index,card] of screen.cards.entries()){
  const where=`${label} card ${index+1}`;
  if(width===390)check(card.inner>=320,`${where}: ${Math.round(card.inner)} px of useful width (minimum 320)`);
  if(card.head)check(Math.abs(card.head.valueRight-card.head.right)<=1&&Math.abs(card.head.valueTop-card.head.nameTop)<=4,`${where}: the amount must sit on the right, level with the name (${JSON.stringify(card.head)})`);
  if(card.primary)check(Math.abs(card.primary.width-card.actions)<=1&&card.primary.height>=(card.kind==='payment'?52:48),`${where}: main action is ${Math.round(card.primary.width)}x${Math.round(card.primary.height)} px in ${Math.round(card.actions)} px of actions`);
  check(card.shortest>=44,`${where}: a button is ${Math.round(card.shortest)} px tall`);
  check(Math.abs(card.top)<=1,`${where}: the content starts ${Math.round(card.top)} px below the padding of the card (the cards share one top margin)`);
  check(card.apart>=9.5,`${where}: buttons are ${Math.round(card.apart*10)/10} px apart (minimum 10)`);
  if(card.kind==='proposal')check(card.between!==null&&card.between>=11.5,`${where}: "Editar" and "Descartar" are ${card.between} px apart (minimum 12)`);
 }
};
/* Issue #25, Agenda (M25-16): wide main buttons; in "Próximos freelances" the amount sits on the right, level with the title. */
const agendaComfortChecks=async(page,check,label)=>{
 const agenda=await page.evaluate(()=>{
  const {box}=__qa,useful=e=>{const panel=e.closest('.panel'),style=getComputedStyle(panel);return panel.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);};
  const buttons=['#shift-button','#schedule-job'].map(selector=>{const e=document.querySelector(selector);return {selector,width:box(e).width,height:box(e).height,useful:useful(e)};});
  const measure=line=>{const amount=line.querySelector(':scope>b'),title=line.querySelector(':scope>span'),own=box(line);return {right:own.right,amountRight:box(amount).right,amountTop:box(amount).top,titleTop:box(title).top,inside:[...line.children].every(child=>box(child).left>=own.left-.5&&box(child).right<=own.right+.5)};};
  const lines=[...document.querySelectorAll('#upcoming-jobs .data-line')],first=lines[0]?.querySelector(':scope>b'),text=first?.textContent;
  const normal=lines.map(measure);if(first)first.textContent='R$ 12.450,00';
  const large=lines[0]?{...measure(lines[0]),page:document.documentElement.scrollWidth,screen:innerWidth}:null;if(first)first.textContent=text;
  return {buttons,normal,large,rules:lines.map(line=>getComputedStyle(line).borderBottomWidth)};
 });
 // A rule separates the entries of "Próximos freelances" from the agenda items right below them.
 check(agenda.rules.length>0&&agenda.rules.every(width=>width==='1px'),`${label}: each entry of "Próximos freelances" must end with a rule (${agenda.rules.join(', ')})`);
 for(const button of agenda.buttons)check(Math.abs(button.width-button.useful)<=1&&button.height>=48,`${label}: ${button.selector} is ${Math.round(button.width)}x${Math.round(button.height)} px in a card with ${Math.round(button.useful)} px of useful width`);
 check(agenda.normal.length>0,`${label}: fixture must list an upcoming job`);
 for(const line of [...agenda.normal,...(agenda.large?[agenda.large]:[])])check(Math.abs(line.amountRight-line.right)<=1&&Math.abs(line.amountTop-line.titleTop)<=6&&line.inside,`${label}: the amount of an upcoming job must sit on the right, level with the title (${JSON.stringify(line)})`);
 if(agenda.large)check(agenda.large.page<=agenda.large.screen+1,`${label}: a five-digit amount widens the page (${agenda.large.page} px)`);
 // The wide button still only opens the dialog (start or end of the shift is confirmed there).
 await page.locator('#shift-button').click();
 check(await page.locator('#shift-dialog[open]').count()===1,`${label}: the shift button must open its dialog`);
 await page.evaluate(()=>{for(const dialog of document.querySelectorAll('dialog[open]'))dialog.close();});
};
/* Issue #25, Análises (M25-17, M25-18, M25-20): result right under the field, compact sources, readable chart. */
const chartLabels=(page,date,goal)=>page.evaluate(([date,goal])=>{
 const {box}=__qa,before=[state.date,state.goal_cents];if(date)state.date=date;if(goal)state.goal_cents=goal;renderEvolution();
 const svg=document.querySelector('#evolution-chart svg'),area=box(document.querySelector('.evolution-chart')),overlap=(a,b)=>a.left<b.right&&a.right>b.left&&a.top<b.bottom&&a.bottom>b.top;
 const labels=[...svg.querySelectorAll('text.chart-axis')].map(text=>({text:text.textContent,size:Math.round(__qa.effectiveFontSize(text)*10)/10,box:box(text)}));
 const result={viewBox:svg.getAttribute('viewBox'),height:box(svg).height,labels:labels.map(label=>label.text+' '+label.size),smallest:Math.min(...labels.map(label=>label.size)),outside:labels.filter(label=>label.box.left<area.left-2||label.box.right>area.right+2||label.box.top<area.top-2||label.box.bottom>area.bottom+2).map(label=>label.text),overlapping:labels.flatMap((a,index)=>labels.slice(index+1).filter(b=>overlap(a.box,b.box)).map(b=>a.text+' x '+b.text))};
 [state.date,state.goal_cents]=before;renderEvolution();return result;
},[date,goal]);
const analysisChecks=async(page,check,label,width)=>{
 const comfortable=width>=360;
 await page.locator('#simulation').fill('100000,00');
 const panel=await page.evaluate(()=>{
  const {box,visible}=__qa,area=document.querySelector('.analysis-panel'),style=getComputedStyle(area),result=area.querySelector('.simulation-result'),prefix=box(area.querySelector('.input-prefix')),shortcuts=[...area.querySelectorAll('.simulation-shortcuts .button')].filter(visible);
  const tops=disabled=>shortcuts.filter(button=>button.disabled===disabled).map(button=>box(button).top);
  return {gap:box(result).top-prefix.bottom,height:box(result).height,live:result.getAttribute('aria-live'),total:document.querySelector('#sim-total').textContent,values:[...result.querySelectorAll('b')].map(value=>({text:value.textContent,fits:value.scrollWidth<=value.clientWidth,top:box(value).top})),prefix:prefix.width,useful:area.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight),enabled:tops(false),disabled:tops(true)};
 });
 await page.locator('#simulation').fill('0,00');
 check(/1\d\d\.\d{3},\d\d/.test(panel.total)&&panel.live==='polite',`${label}: typing in the simulation must update the announced total (${panel.total})`);
 check(panel.gap>=0&&panel.gap<=24,`${label}: the simulation result is ${Math.round(panel.gap)} px below the field (limit 24)`);
 check(panel.values.every(value=>value.fits),`${label}: a simulated value overflows (${panel.values.map(value=>value.text).join(' | ')})`);
 if(comfortable)check(panel.height<=100&&Math.abs(panel.values[0].top-panel.values[1].top)<=1,`${label}: the two simulated values must sit side by side in at most 100 px (${Math.round(panel.height)} px)`);
 check(Math.abs(panel.prefix-panel.useful)<=1,`${label}: the simulation field is ${Math.round(panel.prefix)} px wide in ${Math.round(panel.useful)} px`);
 check(panel.enabled.length>0&&panel.disabled.every(top=>top>=Math.max(...panel.enabled)-.5),`${label}: shortcuts without a sample must come after the usable ones`);
 const sources=await page.evaluate(()=>{
  const {box}=__qa;
  const byType=MetaInsights.analyze(state).received_by_category;
  return {split:box(document.querySelector('.income-split')).height,splitCards:[...document.querySelectorAll('.income-split>div')].map(card=>card.textContent),splitExpected:[['Salário recebido',byType.salary],['Projetos recebidos',byType.project],['Freelances recebidos',byType.freelance]].map(([label,value])=>label+cash(value)),splitSum:byType.salary+byType.project+byType.freelance===state.received_cents,rows:[...document.querySelectorAll('.source-row')].map(row=>{const name=row.querySelector('strong'),value=row.querySelector(':scope>div:last-child strong'),own=box(row);return {name:name.textContent,height:own.height,lines:Math.round(box(name).height/parseFloat(getComputedStyle(name).lineHeight)),right:own.right,valueRight:box(value).right,inside:box(name).right<=own.right+.5&&box(value).left>=box(name).left};})};
 });
 check(sources.rows.some(row=>row.name===LONG_PLACE),`${label}: fixture must list the long company name among the sources`);
 for(const row of sources.rows){
  check(Math.abs(row.valueRight-row.right)<=1&&row.inside,`${label}: the amount of source "${row.name}" must sit on the right, inside the card`);
  // A name of up to two lines fits in 115 px; each further line of a very long name adds one line of text.
  if(comfortable)check(row.height<=115+Math.max(0,row.lines-2)*21,`${label}: source "${row.name}" is ${Math.round(row.height)} px tall with a ${row.lines}-line name`);
 }
 check(JSON.stringify(sources.splitCards)===JSON.stringify(sources.splitExpected)&&sources.splitSum,`${label}: the summary must show salary, projects and freelances received, adding up to the received total (${JSON.stringify(sources.splitCards)})`);
 // Same allowance per card as the old two-card summary (110 px): 18 px of frame plus 46 px per card, so three cards get 156 px.
 const splitLimit=18+46*sources.splitCards.length;
 if(comfortable)check(sources.split<=splitLimit,`${label}: the salary, project and freelance summary is ${Math.round(sources.split)} px tall (limit ${splitLimit})`);
 // Chart: today in the middle of the period, a week before the deadline, right after the start, and a goal of 120 mil.
 for(const [moment,date,goal] of [['fixture day',null,null],['a week before the deadline','2026-12-24',null],['right after the start','2026-10-20',null],['six-digit goal',null,12000000]]){
  const chart=await chartLabels(page,date,goal),where=`${label} chart, ${moment}`;
  check(chart.viewBox==='0 0 320 236',`${where}: the phone chart must use its own drawing (${chart.viewBox})`);
  check(chart.outside.length===0,`${where}: labels outside the chart: ${chart.outside.join(', ')}`);
  check(chart.overlapping.length===0,`${where}: labels written over each other: ${chart.overlapping.join(', ')}`);
  if(comfortable)check(chart.smallest>=12,`${where}: chart text of ${chart.smallest} px (${chart.labels.join(', ')})`);
  if([360,390,430].includes(width))check(chart.height>=200&&chart.height<=280,`${where}: the chart is ${Math.round(chart.height)} px tall (200 to 280)`);
 }
};
/* Issue #25, polish (M25-19 to M25-27). Everything here opens, measures and closes; nothing is sent. */
/* Início (M25-21): 44 px lines, wide closing buttons, compact achievements. Runs with the three folds of the phone home open. */
const homePolishChecks=async(page,check,label,width)=>{
 const home=await page.evaluate(()=>{
  const {box,visible,lines}=__qa,one=selector=>document.querySelector(selector),all=selector=>[...document.querySelectorAll(selector)].filter(visible);
  const closing=one('#month-closing'),style=getComputedStyle(closing),useful=closing.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);
  const after=(first,second)=>!!(first.compareDocumentPosition(second)&Node.DOCUMENT_POSITION_FOLLOWING)&&box(second).top>box(first).top;
  const note=one('#goal-countdown-note'),count=one('#goal-countdown');
  return {parent:closing.parentElement.id,order:after(one('.monthly-panel'),closing),
   summaries:all('main summary').map(e=>({text:e.textContent.slice(0,24),height:Math.round(box(e).height)})),
   buttons:all('.closing-panel>.button').map(e=>({width:box(e).width,useful,gap:e.nextElementSibling?box(e.nextElementSibling).top-box(e).bottom:99})),
   badges:all('.achievement-badge').map(e=>({height:box(e).height,lines:lines(e.querySelector('small')),title:lines(e.querySelector('strong')),symbolLeft:box(e.querySelector('.badge-symbol')).right<=box(e.querySelector('strong')).left})),
   count:{lines:lines(note),left:Math.abs(box(note).left-box(count).left)},
   captions:all('.progress-caption').map(e=>({below:box(e.children[1]).top>=box(e.children[0]).bottom-1,left:Math.abs(box(e.children[1]).left-box(e.children[0]).left)})),
   folds:[...document.querySelectorAll('.mobile-home-fold')].map(fold=>{const summary=fold.querySelector('summary'),label=summary.querySelector('span'),inner=[...fold.children].filter(child=>child!==summary&&visible(child)),key=fold.querySelector(':scope>.status-key');
    return {id:fold.id,open:fold.open,frame:getComputedStyle(fold).borderTopWidth,shadow:getComputedStyle(summary).boxShadow,joined:!!inner[0]&&Math.abs(box(inner[0]).top-box(summary).bottom)<=1,inside:inner.every(child=>__qa.within(box(child),box(fold))),
     key:key&&visible(key)?Math.round(Math.abs(box(key.firstElementChild).left-box(label).left)):null};})};
 });
 // An open fold is one card: its line is the header and the panels inside are sections of it, aligned with the text of the line.
 for(const fold of home.folds)check(fold.open&&fold.frame==='1px'&&fold.shadow==='none'&&fold.joined&&fold.inside&&(fold.key===null||fold.key<=1),`${label}: open fold #${fold.id} must read as one card with its line (${JSON.stringify(fold)})`);
 check(home.parent==='mobile-fold-history'&&home.order,`${label}: the monthly history must sit in its fold, after the month goal (${JSON.stringify({parent:home.parent,order:home.order})})`);
 check(home.summaries.length>=4&&home.summaries.every(item=>item.height>=44),`${label}: a foldable line is under 44 px (${home.summaries.map(item=>item.text+' '+item.height).join(' | ')})`);
 check(home.buttons.length>=2,`${label}: fixture must offer two months to close`);
 for(const button of home.buttons)check(Math.abs(button.width-button.useful)<=1&&button.gap>=11.5,`${label}: a "Encerrar meta" button is ${Math.round(button.width)} px wide in ${Math.round(button.useful)} px, ${Math.round(button.gap)} px from the next element`);
 // From 360 px every achievement fits in 100 px, also with a long amount in two lines of detail; below that each further line adds one line of text.
 check(home.badges.length===4,`${label}: fixture must show four achievements`);
 for(const badge of home.badges)check(badge.symbolLeft&&badge.height<=100+(width>=360?0:Math.max(0,badge.lines-1)*23+Math.max(0,badge.title-1)*21),`${label}: an achievement is ${Math.round(badge.height)} px tall with a ${badge.title}-line title and a ${badge.lines}-line detail`);
 check(home.count.lines<=2&&home.count.left<=1,`${label}: the countdown note must be left aligned in at most two lines (${JSON.stringify(home.count)})`);
 check(home.captions.length>=2&&home.captions.every(caption=>caption.below&&caption.left<=1),`${label}: the goal target must sit under the amount, left aligned (${JSON.stringify(home.captions)})`);
 // Composition of the confirmed amount: every value on the right edge.
 await page.locator('.composition>summary').click();
 const rights=await page.evaluate(()=>[...document.querySelectorAll('#year-details .data-line>b')].filter(__qa.visible).map(e=>Math.round(e.getBoundingClientRect().right)));
 check(rights.length>=4&&Math.max(...rights)-Math.min(...rights)<=1,`${label}: values of the composition must share the right edge (${rights.join(', ')})`);
 await page.locator('.composition>summary').click();
 // The moved panels keep working: a month opens, "Encerrar meta" opens its confirmation (closed without sending).
 const month=page.locator('#month-closing .monthly-history>summary').first();
 await month.click();check(await month.evaluate(e=>e.parentElement.open&&__qa.visible(e.parentElement.querySelector('p'))),`${label}: a month of the history must open on tap`);await month.click();
 await page.locator('#month-closing>.button').first().click();
 check(await page.locator('#monthly-close-dialog[open]').count()===1,`${label}: "Encerrar meta" must open its confirmation`);
 await page.evaluate(()=>{for(const dialog of document.querySelectorAll('dialog[open]'))dialog.close();});
 // Still a panel of "Início" only.
 await page.locator('.view-nav [data-open-view="agenda"]').click();
 const away=await page.evaluate(()=>__qa.visible(document.querySelector('#month-closing')));
 await page.locator('.view-nav [data-open-view="home"]').click();
 check(!away&&await page.evaluate(()=>__qa.visible(document.querySelector('#month-closing'))),`${label}: the monthly history must show on "Início" only`);
};
/* Owner's decisions of 24/12/2026. */
const until=async(done,ms=4000)=>{const end=Date.now()+ms;while(Date.now()<end){if(await done())return true;await new Promise(resolve=>setTimeout(resolve,25));}return !!(await done());};
const hideNotice=async page=>{await page.waitForFunction(()=>!document.querySelector('#toast').hidden,null,{timeout:3000}).catch(()=>{});await page.evaluate(()=>{document.querySelector('#toast').hidden=true;});};
const setFolds=async(page,check,label,open)=>{
 for(const id of ['mobile-fold-achievements','mobile-fold-history','mobile-fold-summary']){
  const summary=page.locator(`#${id}>summary`);
  if(await summary.evaluate(e=>e.parentElement.open)!==open)await summary.click();
  check(await summary.evaluate(e=>e.parentElement.open)===open,`${label}: tapping the line of #${id} must ${open?'open':'fold'} it`);
 }
};
/* Início, option B: overall goal, "A receber agora", month goal, "Próximos agendados", then three folded lines. Read only:
 * the two buttons only change the screen, and the "no payment due" case is drawn in memory and drawn back. */
const homeOrderChecks=async(page,check,label,width)=>{
 const read=()=>page.evaluate(()=>{
  const {box,visible}=__qa,one=selector=>document.querySelector(selector),selectors=['.command-room','#mobile-due','.monthly-panel','#mobile-upcoming','#mobile-fold-achievements','#mobile-fold-history','#mobile-fold-summary'],parts=selectors.map(one);
  if(parts.some(part=>!part))return {missing:selectors.filter((selector,index)=>!parts[index])};
  const text=selector=>one(selector)?.textContent.trim()||'',due=one('#mobile-due'),upcoming=one('#mobile-upcoming'),useful=panel=>{const style=getComputedStyle(panel);return panel.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);};
  // Same lists as "Próximos freelances" in the agenda: jobs of the agenda and future work registered as an entry (app.js renderPlaces).
  const active=job=>!['cancelled','worked'].includes(job.state);
  const jobs=[...state.schedule.filter(job=>job.date>=state.date&&active(job)),
   ...state.ledger.filter(row=>['pending','scheduled'].includes(row.status)&&row.work_on&&row.work_on>=state.date&&!state.schedule.some(job=>job.entry_id===row.id&&active(job))).map(row=>({date:row.work_on,place:row.source,agreed_cents:row.amount_cents,entry:true}))]
   .sort((a,b)=>(a.date+(a.start_time||'')).localeCompare(b.date+(b.start_time||''))).slice(0,3);
  return {tops:parts.map(part=>Math.round(box(part).top)),shown:parts.map(visible),follows:parts.slice(1).every((part,index)=>!!(parts[index].compareDocumentPosition(part)&Node.DOCUMENT_POSITION_FOLLOWING)),
   hero:{ring:Math.round(box(one('.goal-ring svg')).width),centred:Math.abs((box(one('.goal-ring')).left+box(one('.goal-ring')).right)/2-(box(one('.command-progress')).left+box(one('.command-progress')).right)/2),shown:['#hero-guaranteed','#hero-uncovered','#hero-goal-days','#hero-goal-target','#hero-goal-deadline'].filter(selector=>!visible(one(selector))),deadline:one('.goal-countdown').contains(one('#hero-goal-deadline'))&&!one('.mobile-goal-details').contains(one('#hero-goal-deadline'))&&box(one('#hero-goal-deadline')).top>=box(one('#hero-goal-days')).bottom-1,gone:['.command-room .command-sprint','.command-room .next-step'].filter(selector=>visible(one(selector))),below:box(one('#hero-guaranteed')).top>=box(one('.goal-ring')).bottom-1&&box(one('#hero-uncovered')).top>=box(one('#hero-guaranteed')).bottom-1&&box(one('#hero-goal-days')).top>=box(one('#hero-uncovered')).bottom-1},
   due:{title:text('#mobile-due h2'),count:text('#mobile-due .pill'),total:text('#mobile-due .mobile-due-total'),expected:cash(state.due.reduce((total,row)=>total+row.amount_cents,0)),rows:state.due.length,note:text('#mobile-due .mobile-due-note'),first:state.due[0]?.source,fits:one('.mobile-due-total')?one('.mobile-due-total').scrollWidth<=due.clientWidth:false,button:due.querySelector('.button')?{...box(due.querySelector('.button')),text:due.querySelector('.button').textContent,useful:useful(due)}:null},
   month:{gap:text('#mobile-month-gap'),expected:cash(state.monthly_gap_cents),bar:visible(one('#month-track')),legend:visible(one('#month-cash'))&&visible(one('#month-pending')),order:box(one('#mobile-month-gap')).top>=box(one('#month-track')).bottom,more:{open:one('.mobile-month-more').open,summary:Math.round(box(one('.mobile-month-more>summary')).height),inside:one('.mobile-month-more').contains(one('.insight-strip'))&&one('.mobile-month-more').contains(one('#agenda-estimate'))}},
   upcoming:{title:text('#mobile-upcoming h2'),items:[...upcoming.querySelectorAll('li')].map(item=>({when:item.querySelector('b').textContent,value:item.querySelector('strong').textContent,place:item.querySelector('span').textContent,level:Math.abs(box(item.querySelector('b')).top-box(item.querySelector('strong')).top),right:Math.abs(box(item.querySelector('strong')).right-box(item).right),inside:box(item.querySelector('span')).right<=box(item).right+.5})),
    expected:jobs.map(job=>({day:job.date.slice(8,10)+'/'+job.date.slice(5,7),time:job.start_time||'',place:job.place,value:job.agreed_cents?cash(job.agreed_cents):null,entry:!!job.entry})),button:upcoming.querySelector(':scope>.button')?{...box(upcoming.querySelector(':scope>.button')),useful:useful(upcoming)}:null},
   folds:parts.slice(4).map(fold=>({id:fold.id,open:fold.open,summary:Math.round(box(fold.querySelector('summary')).height),label:fold.querySelector('summary>span').textContent,hint:fold.querySelector('.mobile-fold-hint').textContent,inside:[...fold.children].filter(child=>child.tagName!=='SUMMARY').map(child=>child.id||[...child.classList].pop()).join(' '),hidden:[...fold.children].filter(child=>child.tagName!=='SUMMARY').every(child=>!visible(child))})),
   page:document.documentElement.scrollWidth,screen:innerWidth};
 });
 await page.evaluate(()=>scrollTo(0,0));
 const home=await read();
 check(!home.missing,`${label}: blocks of the phone home are missing: ${home.missing?.join(', ')}`);
 if(home.missing)return;
 check(home.shown.every(Boolean)&&home.follows&&home.tops.every((top,index)=>index===0||top>home.tops[index-1]),`${label}: order must be overall goal, "A receber agora", month goal, "Próximos agendados" and the three folds (tops ${home.tops.join(', ')}, shown ${home.shown.join(',')})`);
 check(home.page<=home.screen+1,`${label}: horizontal scrolling (page ${home.page} px)`);
 // 1: overall goal with the big ring, the amount, what is missing and the days left; month goal and next action are no longer in the hero.
 check(home.hero.ring>=128&&home.hero.centred<=1,`${label}: the ring of the overall goal must be big and centred (${home.hero.ring} px wide, ${home.hero.centred} px off centre)`);
 check(home.hero.shown.length===0&&home.hero.below,`${label}: the hero must show the amount, what is missing, the target and the days left under the ring (not visible: ${home.hero.shown.join(', ')||'none'})`);
 check(home.hero.gone.length===0,`${label}: the month goal and the next action must leave the hero (${home.hero.gone.join(', ')})`);
 check(home.hero.deadline,`${label}: the deadline ("Até …") must stay right under the days left, outside "Detalhes da meta"`);
 // 2: "A receber agora".
 check(home.due.rows>=2&&home.due.title==='A receber agora'&&home.due.total===home.due.expected&&home.due.count.startsWith(home.due.rows+' ')&&home.due.note.includes(home.due.first)&&home.due.fits,`${label}: "A receber agora" must sum the payments due (${JSON.stringify(home.due)})`);
 check(home.due.button&&home.due.button.height>=48&&Math.abs(home.due.button.width-home.due.button.useful)<=1,`${label}: the button of "A receber agora" must be a wide target (${JSON.stringify(home.due.button)})`);
 // 3: month goal with the bar, received and to receive, and what is missing.
 check(home.month.bar&&home.month.legend&&home.month.gap.includes(home.month.expected)&&home.month.order,`${label}: the month goal must show the bar, received and to receive, and what is missing (${JSON.stringify(home.month)})`);
 check(!home.month.more.open&&home.month.more.inside&&home.month.more.summary>=44,`${label}: pace and agenda estimate must be folded into one line of the month goal (${JSON.stringify(home.month.more)})`);
 // 4: up to three next jobs of the agenda, with date, place and agreed amount.
 check(home.upcoming.title==='Próximos agendados'&&home.upcoming.items.length===home.upcoming.expected.length&&home.upcoming.items.length>=2&&home.upcoming.items.length<=3,`${label}: "Próximos agendados" must list the next jobs of the agenda, three at most (${home.upcoming.items.length} of ${home.upcoming.expected.length})`);
 for(const [index,item] of home.upcoming.items.entries()){
  const job=home.upcoming.expected[index]||{};
  check(item.when.includes(job.day)&&item.when.includes(job.time)&&item.place===job.place&&(job.value===null||item.value===job.value),`${label}: upcoming job ${index+1} shows "${item.when} | ${item.place} | ${item.value}", expected ${JSON.stringify(job)}`);
  check(item.level<=6&&item.right<=1&&item.inside,`${label}: upcoming job ${index+1} must have its amount on the right, level with the date (${JSON.stringify(item)})`);
 }
 check(home.upcoming.items.some(item=>item.place===LONG_PLACE)&&home.upcoming.expected.some(job=>job.value),`${label}: fixture must schedule the long company name with an agreed amount`);
 check(home.upcoming.expected.some(job=>job.entry),`${label}: fixture must put a job registered as an entry among the next three (it shows in "Próximos freelances" of the agenda)`);
 check(home.upcoming.button&&home.upcoming.button.height>=48,`${label}: "Ver agenda" must be a comfortable target`);
 // 5: achievements, histories and the consolidated view folded.
 check(home.folds.map(fold=>fold.label).join(' | ')==='Conquistas | Históricos das metas | Consolidado da meta',`${label}: the folded lines read "${home.folds.map(fold=>fold.label).join(' | ')}"`);
 check(home.folds[0].inside==='achievements'&&home.folds[1].inside==='month-closing general-history'&&home.folds[2].inside==='section-title metrics status-key overall-panel goal-journey',`${label}: content of the folds is "${home.folds.map(fold=>fold.inside).join(' | ')}"`);
 for(const fold of home.folds)check(!fold.open&&fold.hidden&&fold.summary>=56,`${label}: #${fold.id} must start folded in a line of at least 56 px (${JSON.stringify(fold)})`);
 check(/^\d+ para encerrar$/.test(home.folds[1].hint),`${label}: the folded histories must say that months wait to be closed ("${home.folds[1].hint}")`);
 // The two buttons only change the screen.
 if(home.due.button)await page.locator('#mobile-due>.button').click();
 check(await page.evaluate(()=>document.body.dataset.view)==='confirmations',`${label}: the button of "A receber agora" must open the confirmations`);
 await page.locator('.view-nav [data-open-view="home"]').click();
 await page.locator('#mobile-upcoming>.button').click();
 check(await page.evaluate(()=>document.body.dataset.view)==='agenda'&&await page.evaluate(()=>!__qa.visible(document.querySelector('#mobile-upcoming'))&&!__qa.visible(document.querySelector('#mobile-fold-summary'))),`${label}: "Ver agenda" must open the agenda, where the blocks of the home are not shown`);
 const settle=()=>page.evaluate(()=>new Promise(resolve=>setTimeout(resolve,0)));
 // The page empties the monthly history while another tab is open: a refresh there must not leave the folded line without its notice.
 await page.evaluate(()=>render());await settle();
 await page.locator('.view-nav [data-open-view="home"]').click();await settle();
 check(await page.evaluate(()=>document.querySelector('#mobile-fold-history .mobile-fold-hint').textContent)===home.folds[1].hint,`${label}: the notice of the folded histories must survive a refresh made on another tab`);
 // With no payment due the block disappears and the others move up; drawn in memory only.
 await page.evaluate(()=>{window.__due=state.due;state.due=[];render();});await settle();
 const none=await page.evaluate(()=>({due:__qa.visible(document.querySelector('#mobile-due')),month:Math.round(__qa.box(document.querySelector('.monthly-panel')).top)}));
 await page.evaluate(()=>{state.due=window.__due;delete window.__due;render();});await settle();
 const back=await read();
 check(!none.due&&none.month===home.tops[1],`${label}: with no payment due "A receber agora" must disappear and the month goal move up (${JSON.stringify(none)}, block was at ${home.tops[1]})`);
 check(back.shown?.[1]&&back.due.total===home.due.total&&back.tops.join()===home.tops.join(),`${label}: "A receber agora" must come back with the payments due`);
 // "Próximos agendados" follows the entries of "Próximos freelances" too: without them it lists only the agenda; drawn in memory only.
 const places=()=>page.evaluate(()=>[...document.querySelectorAll('#mobile-upcoming li>span')].map(span=>span.textContent).join(' | '));
 const before=await places();
 await page.evaluate(()=>{window.__ledger=state.ledger;state.ledger=state.ledger.filter(row=>!(row.work_on&&row.work_on>=state.date));render();});await settle();
 const without=await places();
 await page.evaluate(()=>{state.ledger=window.__ledger;delete window.__ledger;render();});await settle();
 const again=await places();
 check(without!==before&&!without.includes('undefined')&&again===before,`${label}: "Próximos agendados" must follow the future entries ("${before}" → "${without}" → "${again}")`);
};
/* Issue #30, the computer "Início" (sketch approved on 24/12/2026): the overall goal on the left and, stacked on the right, "A receber agora",
 * the month goal and "Próximos agendados", all on the first screen and clear of the floating "Versão celular" button; the rest below as
 * before. Read only: the buttons only change the screen, the "no payment due" case, the open chat and the short windows are drawn in memory
 * or on screen and drawn back. */
/* Common laptop windows: 1366 x 768 and 1280 x 800 screens leave about 650 px, 1920 x 1080 at 125 % about 730 px. Everything fits from
 * 650 px high at 1280 px wide or more and from 740 px between 1024 and 1279 px (display-mode.css). Lower than that on a narrow window
 * ("partial", 1024 x 660) the overall goal still fits whole and each block on the right shows its start: title and first line. */
const SHORT_WINDOWS={1440:[[1366,657],[1536,730],[1280,720],[1280,650]],1024:[[1024,740],[1024,660,'partial']]};
const desktopHomeChecks=async(page,check,label,width)=>{
 const read=()=>page.evaluate(()=>{
  const {box,visible,within}=__qa,one=selector=>document.querySelector(selector),wrap=one('#desktop-home'),hero=one('.command-room'),side=one('.desktop-home-side');
  if(!wrap||!side)return {missing:true};
  scrollTo(0,0);
  const screen={left:0,top:0,right:innerWidth,bottom:innerHeight},blocks=['#mobile-due','#desktop-month','#mobile-upcoming'].map(one),text=selector=>one(selector)?.textContent.trim()||'';
  const heroBox=box(hero),sideBox=box(side),pad=parseFloat(getComputedStyle(hero).paddingRight);
  const facts=['.goal-ring','#hero-guaranteed','#hero-uncovered','#hero-goal-days','#hero-goal-deadline','#hero-pocket','#hero-confirmed'];
  // The text itself, not its box: an amount on one line can run past the box of its heading.
  const drawn=element=>{const range=document.createRange();range.selectNodeContents(element);return range.getBoundingClientRect();};
  const ring=box(one('.goal-ring')),percent=one('#ring-percent'),amount=one('#hero-guaranteed'),total=one('#mobile-due .mobile-due-total'),pay=one('#mobile-due>.button');
  // Also with a six-digit amount in the hero and in "A receber agora" (written for the measurement only, then put back).
  const fits=()=>{const number=drawn(percent),sum=total&&visible(total)?drawn(total):null;return drawn(amount).right<=heroBox.right-pad+.5&&number.left>=ring.left&&number.right<=ring.right&&(!sum||sum.right<=box(pay).left-8&&sum.right<=box(one('#mobile-due')).right+.5);};
  const swap=(element,text)=>{const before=element?.textContent;if(element)element.textContent=text;return ()=>{if(element)element.textContent=before;};};
  const usual=fits(),undo=[swap(amount,'R$ 123.456,78'),swap(percent,'100,0%'),swap(total,'R$ 123.456,78')],large=fits();undo.forEach(back=>back());
  return {heroIn:hero.parentElement?.classList.contains('desktop-home-main')&&hero.parentElement.parentElement===wrap,sideRight:sideBox.left>=heroBox.right,level:Math.abs(sideBox.top-heroBox.top),
   stacked:blocks.every(Boolean)&&blocks.every(block=>block.parentElement===side)&&blocks.slice(1).every((block,index)=>box(block).top>=box(blocks[index]).bottom),
   firstScreen:blocks.concat([hero]).filter(visible).every(block=>within(box(block),screen)),
   facts:facts.filter(selector=>!(visible(one(selector))&&within(box(one(selector)),heroBox)&&within(box(one(selector)),screen))),
   fit:usual&&large,
   // Text of the first screen under the floating "Versão celular" button.
   covered:(()=>{const toggle=box(one('#display-mode-toggle'));return [...wrap.querySelectorAll('*')].filter(e=>visible(e)&&[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())&&__qa.overlaps(box(e),toggle)).map(e=>e.textContent.trim().slice(0,30));})(),
   // The hero whole, on the first screen and clear of the floating button.
   heroShown:within(heroBox,screen)&&!__qa.overlaps(heroBox,box(one('#display-mode-toggle'))),heroPad:parseFloat(getComputedStyle(hero).paddingTop),
   // Blocks on the right whose start (title and first line) is cut by the bottom of the screen or sits under the floating button.
   starts:(()=>{const toggle=box(one('#display-mode-toggle')),first={'mobile-due':'.mobile-due-total','desktop-month':'.command-sprint>div:first-child','mobile-upcoming':'li,.muted-note'};
    return blocks.filter(block=>block&&visible(block)).filter(block=>{const parts=[block.querySelector('h2'),block.querySelector(first[block.id])];return !parts.every(e=>e&&visible(e)&&within(box(e),screen)&&!__qa.overlaps(box(e),toggle));}).map(block=>block.id);})(),
   gone:hero.contains(one('.command-sprint')),
   next:{shown:visible(one('.command-room .next-step')),label:text('#next-action-label'),button:visible(one('#next-action'))?text('#next-action'):'',hasDue:wrap.classList.contains('has-due')},
   due:{title:text('#mobile-due h2'),count:text('#mobile-due .pill'),total:text('#mobile-due .mobile-due-total'),expected:cash(state.due.reduce((total,row)=>total+row.amount_cents,0)),rows:state.due.length,note:text('#mobile-due .mobile-due-note'),button:text('#mobile-due>.button')},
   month:{title:text('#desktop-month h2'),inside:one('#desktop-month').contains(one('#hero-sprint-gap'))&&one('#desktop-month').contains(one('#hero-month-received')),gap:text('#hero-sprint-gap'),bar:visible(one('#desktop-month .track')),
    legend:text('#desktop-month-legend'),cash:text('#month-cash'),pending:text('#month-pending')},
   upcoming:{title:text('#mobile-upcoming h2'),items:[...document.querySelectorAll('#mobile-upcoming li>span')].map(span=>span.textContent),agenda:text('#mobile-upcoming>.button'),level:Math.abs(box(one('#mobile-upcoming>.button')).top-box(one('#mobile-upcoming h2')).top)<=24},
   // #49 (owner, 29/12/2026): the month goal panel under the hero, the overall goal panel closing the right column, both columns ending
   // together (no gap) and the three numbers across the full width right under them; the histories and the rest below, as before.
   below:!!(wrap.compareDocumentPosition(one('#month-closing'))&Node.DOCUMENT_POSITION_FOLLOWING)&&box(one('.dashboard')).top>=box(wrap).bottom&&one('.desktop-home-main').contains(one('.monthly-panel'))&&box(one('.monthly-panel')).top>=heroBox.bottom&&side.contains(one('.overall-panel'))&&visible(one('#month-cash')),
   even:(()=>{const main=box(one('.desktop-home-main')),metrics=one('#desktop-home>.metrics');const stack=[...one('.desktop-home-main').children,...side.children].filter(visible);const gaps=[];for(const list of [[...one('.desktop-home-main').children],[...side.children]]){const shown=list.filter(visible);for(let i=1;i<shown.length;i++)gaps.push(Math.round(box(shown[i]).top-box(shown[i-1]).bottom));}
    return {ends:Math.abs(main.bottom-sideBox.bottom)<=1||getComputedStyle(wrap).gridTemplateColumns.split(' ').length===1,gaps,metrics:!!metrics&&visible(metrics)&&Math.round(box(metrics).top-Math.max(main.bottom,sideBox.bottom))<=16&&Math.abs(box(metrics).width-box(wrap).width)<=1,blocks:stack.length};})(),
   small:[...side.querySelectorAll('*')].filter(e=>visible(e)&&[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>1)&&parseFloat(getComputedStyle(e).fontSize)<12).map(e=>e.textContent.trim().slice(0,30)),
   page:document.documentElement.scrollWidth,screen:innerWidth};
 });
 const home=await read();
 check(!home.missing,`${label}: the computer home (#desktop-home and its right column) is missing`);
 if(home.missing)return;
 check(home.heroIn&&home.sideRight&&home.level<=1&&home.stacked,`${label}: the overall goal must be on the left and "A receber agora", the month goal and "Próximos agendados" stacked on the right (${JSON.stringify({heroIn:home.heroIn,sideRight:home.sideRight,level:home.level,stacked:home.stacked})})`);
 check(home.firstScreen,`${label}: the overall goal and the three blocks on the right must fit the first screen`);
 check(home.covered.length===0,`${label}: the floating "Versão celular" button covers text of the first screen (${home.covered.join(' | ')})`);
 check(home.facts.length===0,`${label}: ring, amount, what is missing, days left, deadline, in the pocket and to receive must show in the hero, on the first screen (missing: ${home.facts.join(', ')})`);
 check(home.fit,`${label}: the amount and the percentage of the ring must fit the narrower hero, and the total of "A receber agora" must stay clear of its button, also with six digits`);
 check(!home.gone,`${label}: the month bar must leave the hero`);
 // With payments due, "A receber agora" does the job of the next action, which leaves the hero.
 check(home.next.hasDue&&!home.next.shown,`${label}: with payments due the next action must leave the hero (${JSON.stringify(home.next)})`);
 check(home.due.rows>=2&&home.due.title==='A receber agora'&&home.due.total===home.due.expected&&home.due.count.startsWith(home.due.rows+' ')&&home.due.note.length>0&&home.due.button==='Conferir e confirmar',`${label}: "A receber agora" must sum the payments due (${JSON.stringify(home.due)})`);
 check(home.month.title==='Meta do mês'&&home.month.inside&&home.month.bar&&home.month.gap.includes('R$')&&home.month.legend.includes(home.month.cash)&&home.month.legend.includes(home.month.pending),`${label}: the month card must show what is missing, the bar, received and to receive (${JSON.stringify(home.month)})`);
 // The month card follows received and to receive even when only those amounts are written again (no list redrawn). Written on screen only, then put back.
 const follows=await page.evaluate(async()=>{
  const tick=()=>new Promise(resolve=>setTimeout(resolve,0)),legend=()=>document.getElementById('desktop-month-legend').textContent,seen={};
  for(const id of ['month-cash','month-pending']){const element=document.getElementById(id),before=element.textContent;element.textContent='R$ 9.876,54';await tick();seen[id]=legend().includes('R$ 9.876,54');element.textContent=before;await tick();seen[id]=seen[id]&&legend().includes(before);}
  return seen;
 });
 check(follows['month-cash']&&follows['month-pending'],`${label}: the month card must follow received and to receive when only those amounts change (${JSON.stringify(follows)})`);
 const expected=await page.evaluate(()=>{const active=job=>!['cancelled','worked'].includes(job.state);return [...state.schedule.filter(job=>job.date>=state.date&&active(job)).map(job=>({date:job.date,time:job.start_time||'',place:job.place||'Local a definir'})),...state.ledger.filter(row=>['pending','scheduled'].includes(row.status)&&row.work_on&&row.work_on>=state.date&&!state.schedule.some(job=>job.entry_id===row.id&&active(job))).map(row=>({date:row.work_on,time:'',place:row.source}))].sort((a,b)=>(a.date+a.time).localeCompare(b.date+b.time)).slice(0,3).map(job=>job.place);});
 check(home.upcoming.title==='Próximos agendados'&&home.upcoming.items.join(' | ')===expected.join(' | ')&&home.upcoming.items.length===3&&home.upcoming.agenda==='Ver agenda'&&home.upcoming.level,`${label}: "Próximos agendados" must list the next three jobs, with "Ver agenda" beside the title ("${home.upcoming.items.join(' | ')}", expected "${expected.join(' | ')}")`);
 check(home.below,`${label}: the month goal panel under the hero, the overall goal panel on the right and the histories and the rest below`);
 check(home.even.ends&&home.even.gaps.every(gap=>gap<=16)&&home.even.metrics,`${label}: no gap on the computer home (#49): both columns end together, blocks 16 px apart at most and the three numbers across the full width right below (${JSON.stringify(home.even)})`);
 check(home.small.length===0,`${label}: text under 12 px in the right column (${home.small.join(', ')})`);
 check(home.page<=home.screen+1,`${label}: horizontal scrolling (page ${home.page} px)`);
 // The two buttons only change the screen.
 await page.locator('#mobile-due>.button').click();
 check(await page.evaluate(()=>document.body.dataset.view)==='confirmations',`${label}: "Conferir e confirmar" must open the confirmations`);
 await page.locator('.view-nav [data-open-view="home"]').click();
 await page.locator('#mobile-upcoming>.button').click();
 check(await page.evaluate(()=>document.body.dataset.view==='agenda'&&!__qa.visible(document.querySelector('#desktop-home'))),`${label}: "Ver agenda" must open the agenda, where the computer home is not shown`);
 await page.locator('.view-nav [data-open-view="home"]').click();
 const settle=()=>page.evaluate(()=>new Promise(resolve=>setTimeout(resolve,0)));
 // With no payment due the block disappears, the month goal goes up to the top of the column and the next action stays in the hero, as
 // before #30: the fixture still has the assistant's proposal waiting, which only the next action (and the header) points to. Drawn in memory only.
 const monthTop=await page.evaluate(()=>Math.round(__qa.box(document.querySelector('#desktop-month')).top));
 const withoutDue=async()=>{await page.evaluate(()=>{window.__due=state.due;state.due=[];render();});await settle();};
 const withDue=async()=>{await page.evaluate(()=>{state.due=window.__due;delete window.__due;render();});await settle();};
 await withoutDue();
 const none=await page.evaluate(()=>({due:__qa.visible(document.querySelector('#mobile-due')),month:Math.round(__qa.box(document.querySelector('#desktop-month')).top),side:Math.round(__qa.box(document.querySelector('.desktop-home-side')).top),waiting:document.querySelector('#due-count').textContent}));
 const nothingDue=await read();
 await withDue();
 check(!none.due&&none.month===none.side&&none.month<monthTop,`${label}: with no payment due "A receber agora" must disappear and the month goal go up (${JSON.stringify(none)})`);
 check(!nothingDue.next.hasDue&&nothingDue.next.shown&&nothingDue.next.label===none.waiting+' para o próximo passo.'&&nothingDue.next.button==='Conferir',`${label}: with no payment due but "${none.waiting}" waiting, the next action must stay in the hero (${JSON.stringify(nothingDue.next)})`);
 check(nothingDue.firstScreen&&nothingDue.covered.length===0,`${label}: with no payment due everything must still fit the first screen (covered: ${nothingDue.covered.join(' | ')})`);
 const back=await read();
 check(back.due.total===home.due.total&&back.next.hasDue&&!back.next.shown,`${label}: "A receber agora" must come back with the payments due, and the next action leave the hero again (${JSON.stringify(back.next)})`);
 if(width>=1200){
  // Chat open beside the page: the hero numbers still fit, nothing is cut.
  // At 1400 px, the narrowest window where the two columns stay beside the chat, too.
  await page.locator('#open-assistant').click();await page.waitForTimeout(100);
  for(const chatWidth of [width,1400]){
   await page.setViewportSize({width:chatWidth,height:844});await settle();
   const open=await read();
   check(open.fit&&open.facts.length===0&&open.page<=open.screen+1,`${label}: with the chat open at ${chatWidth} px the hero must still show everything, uncut (${JSON.stringify({fit:open.fit,facts:open.facts,page:open.page})})`);
  }
  // Chat open in a short laptop window (1920 x 1080 at 125 %): the hero keeps the tighter spacing of the short window and fits whole.
  await page.setViewportSize({width:1536,height:730});await settle();
  const shortOpen=await read();
  check(shortOpen.heroPad<=20&&shortOpen.heroShown&&shortOpen.fit&&shortOpen.facts.length===0,`${label}: with the chat open at 1536x730 the hero must keep the short window spacing and fit whole (${JSON.stringify({pad:shortOpen.heroPad,shown:shortOpen.heroShown,fit:shortOpen.fit,facts:shortOpen.facts})})`);
  await page.setViewportSize({width,height:844});await settle();
  await page.locator('#close-assistant').click();
 }
 // Short laptop windows: the same first screen, tighter, still clear of the floating button; with and without payments due.
 for(const [shortWidth,shortHeight,partial] of SHORT_WINDOWS[width]||[]){
  const where=`${label} ${shortWidth}x${shortHeight}`;
  await page.setViewportSize({width:shortWidth,height:shortHeight});await settle();
  for(const due of [true,false]){
   if(!due)await withoutDue();
   const short=await read();
   if(!due)await withDue();
   const what=due?'':' with no payment due';
   check(!short.missing&&short.heroShown&&short.facts.length===0&&short.fit,`${where}: the overall goal must fit whole on the first screen, clear of the floating button${what} (missing facts: ${short.facts?.join(', ')}, fit ${short.fit})`);
   check(short.starts?.length===0,`${where}: each block on the right must show its title and first line on the first screen, clear of the floating button${what} (cut: ${short.starts?.join(', ')})`);
   if(!partial){
    check(short.firstScreen,`${where}: the overall goal and the three blocks must fit the first screen${what}`);
    check(short.covered?.length===0,`${where}: the floating "Versão celular" button covers text${what} (${short.covered?.join(' | ')})`);
   }
   check(short.upcoming?.items.length===3&&short.small?.length===0&&short.page<=short.screen+1,`${where}: the three next jobs, text of 12 px or more and no horizontal scrolling${what} (${JSON.stringify({items:short.upcoming?.items,small:short.small,page:short.page})})`);
   check(due?short.next.hasDue&&!short.next.shown:short.next.shown,`${where}: the next action must ${due?'leave':'stay in'} the hero${what}`);
  }
 }
 // #49 (owner): no block of the computer home keeps more than 16 px empty at its top or bottom (besides its padding) when the
 // columns are made to end together; in the short window the hero amounts stay apart and the next jobs clear their side stripe.
 if(width===1440)for(const [w,h] of [[1024,768],[1280,800],[1440,780],[1440,900]]){
  await page.setViewportSize({width:w,height:h});await settle();
  const room=await page.evaluate(()=>{const empty=[];for(const el of document.querySelectorAll('.desktop-home-main>*,.desktop-home-side>*,.desktop-home>.metrics>*')){const b=el.getBoundingClientRect();if(!b.height)continue;const cs=getComputedStyle(el);let top=Infinity,bottom=-Infinity;
    for(const child of el.querySelectorAll('*')){const s=getComputedStyle(child);if(s.position==='absolute'||s.visibility==='hidden'||child.classList.contains('hero-lion'))continue;const r=child.getBoundingClientRect();if(r.height>0&&r.width>0&&(!child.children.length||child.matches('svg,button,img'))){top=Math.min(top,r.top);bottom=Math.max(bottom,r.bottom);}}
    const up=Math.round(top-b.top-parseFloat(cs.paddingTop)),down=Math.round(b.bottom-bottom-parseFloat(cs.paddingBottom));if(up>16||down>16)empty.push(`${el.id||el.classList[0]} ${up}/${down}`);}
   const li=document.querySelector('.desktop-home-side .mobile-upcoming-list>li');
   return {empty,breakdown:document.querySelector('.desktop-home .hero-breakdown').innerText,stripe:li?parseFloat(getComputedStyle(li).paddingLeft):12};});
  check(room.empty.length===0,`${label} ${w}x${h}: blocks of the computer home with more than 16 px empty at the top or bottom (${room.empty.join(', ')})`);
  check(/no bolso\n/.test(room.breakdown)&&!/bolso[ ]*◷/.test(room.breakdown),`${label} ${w}x${h}: "no bolso" and "◷ ... a receber" must stay apart in the hero ("${room.breakdown}")`);
  check(room.stripe>=12,`${label} ${w}x${h}: the next jobs must keep 12 px clear of their side stripe (padding-left ${room.stripe} px)`);
 }
 await page.setViewportSize({width,height:844});await settle();
};
/* "Empresas e ajustes": "Sair" and the layout toggle in a block of their own, the first of the screen. */
const accountChecks=async(page,check,label)=>{
 const block=await page.evaluate(()=>{
  const {box,visible,lines}=__qa,account=document.querySelector('#mobile-account'),toggle=document.querySelector('#display-mode-toggle');if(!account)return null;
  scrollTo(0,0);
  const exit=[...account.querySelectorAll('button:not([id])')].find(button=>button.textContent.trim()==='Sair'),first=[...document.querySelectorAll('.dashboard>*')].filter(visible).sort((a,b)=>box(a).top-box(b).top)[0];
  return {first:first===account,top:Math.round(box(account).top),toggle:toggle.parentElement===account&&visible(toggle)?{...box(toggle),text:toggle.textContent.trim(),lines:lines(toggle.querySelector('span')),hit:__qa.hit(toggle)}:null,exit:exit&&visible(exit)?{...box(exit),hit:__qa.hit(exit)}:null,inside:[toggle,exit].every(e=>e&&__qa.within(box(e),box(account)))};
 });
 check(block&&block.first&&block.top<=160,`${label}: "Sair" and the layout toggle must have a block of their own at the top of the screen (${JSON.stringify(block&&{first:block.first,top:block.top})})`);
 if(!block)return;
 check(block.toggle&&block.toggle.height>=48&&block.toggle.text==='Versão computador'&&block.toggle.lines===1&&block.toggle.hit,`${label}: the layout toggle must be a labelled 48 px button in the block (${JSON.stringify(block.toggle)})`);
 check(block.exit&&block.exit.height>=48&&block.exit.width>=48&&block.exit.hit,`${label}: "Sair" must be a 48 px button in the block (${JSON.stringify(block.exit)})`);
 check(block.inside&&block.toggle&&block.exit&&Math.max(block.exit.left-block.toggle.right,block.exit.top-block.toggle.bottom)>=8,`${label}: the two buttons must sit inside the block, at least 8 px apart`);
};
/* "Sair" and "Descartar" ask first, on the phone and on the computer. The request that would follow is held by the test page (never reaches the
 * server, so writes stays 0) and counted: none before the confirmation, exactly one after it. */
const askState=page=>page.evaluate(()=>{
 const dialog=document.querySelector('#mobile-confirm-dialog');if(!dialog)return {open:false,buttons:[],heights:[]};
 const {box,within,hit}=__qa,screen={left:0,top:0,right:innerWidth,bottom:innerHeight},buttons=[...dialog.querySelectorAll('button')];
 return {open:dialog.open&&dialog.matches(':modal'),title:dialog.querySelector('h2').textContent,text:dialog.querySelector('p').textContent.length,buttons:buttons.map(button=>button.textContent),heights:buttons.map(button=>Math.round(box(button).height)),reach:within(box(dialog),screen)&&buttons.every(button=>within(box(button),screen)&&hit(button)),focus:document.activeElement?.textContent,text12:[...dialog.querySelectorAll('h2,p,button')].every(e=>parseFloat(getComputedStyle(e).fontSize)>=14)};
});
const askChecks=async(page,check,label,trigger,count,expected)=>{
 const before=count(),gone=()=>page.evaluate(()=>!document.querySelector('#mobile-confirm-dialog'));
 await trigger.click();
 const asked=await askState(page);
 check(asked.open&&asked.title===expected.title&&asked.buttons.join('|')===expected.yes+'|'+expected.no&&asked.text>20,`${label}: the tap must open the confirmation "${expected.title}" with "${expected.yes}" and "${expected.no}" (${JSON.stringify(asked)})`);
 check(asked.heights.every(height=>height>=48)&&asked.reach&&asked.text12&&asked.focus===expected.no,`${label}: both buttons of the confirmation must be comfortable and in view, with the focus on "${expected.no}" (${JSON.stringify(asked)})`);
 if(!asked.open){await until(()=>count()>before,1000);check(count()===before,`${label}: the action was sent without a confirmation`);await hideNotice(page);return;}
 check(count()===before,`${label}: nothing may be sent before the confirmation`);
 await page.locator('#mobile-confirm-dialog .mobile-confirm-no').click();
 check(await until(gone)&&count()===before,`${label}: "${expected.no}" must close the confirmation and send nothing`);
 await trigger.click();await page.keyboard.press('Escape');
 check(await until(gone)&&count()===before,`${label}: leaving the confirmation with Esc must send nothing`);
 await trigger.click();await page.locator('#mobile-confirm-dialog .mobile-confirm-yes').click();
 check(await until(()=>count()===before+1)&&await until(gone),`${label}: "${expected.yes}" must close the confirmation and act once (${count()-before} request(s))`);
 await hideNotice(page);
 check(count()===before+1,`${label}: the confirmed action must be sent exactly once (${count()-before})`);
};
const EXIT_COPY={title:'Sair da sua conta?',yes:'Sair',no:'Continuar no painel'},DISCARD_COPY={title:'Descartar esta proposta?',yes:'Descartar proposta',no:'Manter proposta'};
/* The toggle lives in "Empresas e ajustes" while the phone layout is on; afterwards the test goes back to "Início". */
const switchMode=async page=>{
 if(await page.evaluate(()=>!!document.querySelector('#mobile-account #display-mode-toggle')))await page.locator('.view-nav [data-open-view="settings"]').click();
 await page.locator('#display-mode-toggle').click();
 await page.locator('.view-nav [data-open-view="home"]').click();
};
/* Agenda (M25-23): with no shift running the pay rule is one folded line; both lists use the same title style. */
const shiftHelpChecks=async(page,check,label,width)=>{
 const read=()=>page.evaluate(()=>{
  const {box,visible}=__qa,help=document.querySelector('#shift-content>details.mobile-shift-help'),note=help?.querySelector('p.muted-note');
  const upcoming=document.querySelector('#upcoming-jobs .data-line>span'),scheduled=document.querySelector('.schedule-row>div:first-child>b'),estimated=document.querySelector('.schedule-row[data-status="estimated"]');
  const font=e=>{const style=getComputedStyle(e);return style.fontSize+' '+style.fontWeight;};
  return {help:!!help,open:!!help?.open,summary:help?box(help.querySelector('summary')).height:0,note:!!help?.open&&!!note&&visible(note),only:document.querySelector('#shift-content').children.length,fonts:[font(upcoming),font(scheduled)],after:estimated?.nextElementSibling?box(estimated.nextElementSibling).top-box(estimated).bottom:null,first:box(document.querySelector('#upcoming-jobs .data-line')).bottom,bar:box(document.querySelector('.view-nav')).top};
 });
 const phone=[360,390,430].includes(width);
 if(phone)await page.setViewportSize({width,height:780});
 await page.evaluate(()=>scrollTo(0,0));
 const start=await read();
 check(start.help&&!start.open&&start.only===1&&!start.note,`${label}: with no shift running the pay rule must be folded into one line (${JSON.stringify(start)})`);
 check(start.summary>=44,`${label}: the line of the pay rule is ${Math.round(start.summary)} px tall`);
 check(start.fonts[0]===start.fonts[1],`${label}: titles of the two agenda lists differ (${start.fonts.join(' vs ')})`);
 check(start.after!==null&&start.after>=7.5,`${label}: the dashed possibility is ${start.after} px from the next item (minimum 8)`);
 if(phone)check(start.first<=start.bar+.5,`${label}: the first upcoming job must fit above the bar on a 780 px tall phone (ends at ${Math.round(start.first)}, bar at ${Math.round(start.bar)})`);
 if(phone)await page.setViewportSize({width,height:844});
 if(!start.help)return;
 await page.locator('.mobile-shift-help>summary').click();
 const opened=await read();
 check(opened.open&&opened.note,`${label}: tapping the line must show the pay rule`);
 // work.js draws the paragraph again on every refresh: it must be folded again, and stay open if the person opened it.
 await page.evaluate(()=>{renderShift();return new Promise(resolve=>setTimeout(resolve,0));});
 const redrawn=await read();
 check(redrawn.help&&redrawn.only===1&&redrawn.open&&redrawn.note,`${label}: a refresh must keep the pay rule folded in its line, open as the person left it (${JSON.stringify(redrawn)})`);
 await page.locator('.mobile-shift-help>summary').click();
 check(!(await read()).open,`${label}: the pay rule must fold again`);
};
/* Registros (M25-24): one "•••" menu at a time on the phone, closed by a tap outside; the computer keeps every menu open. */
const menuBehaviourChecks=async(page,check,label,mobile,width)=>{
 const open=()=>page.evaluate(()=>document.querySelectorAll('.record-menu[open]').length);
 const settle=()=>page.evaluate(()=>new Promise(resolve=>setTimeout(resolve,50)));
 const tap=index=>page.evaluate(index=>{const all=[...document.querySelectorAll('.record-menu>summary')].filter(__qa.visible);all[index<0?all.length+index:index].click();},index);
 await tap(0);await settle();await tap(-1);await settle();
 if(!mobile){
  check(await open()===2,`${label}: on the computer two record menus stay open (${await open()})`);
  await page.locator('#ledger-count').click();await settle();
  check(await open()===2,`${label}: on the computer a click outside leaves the record menus open (${await open()})`);
  await page.evaluate(()=>{for(const menu of document.querySelectorAll('.record-menu[open]'))menu.open=false;});
  return;
 }
 check(await open()===1,`${label}: opening a second record menu must close the first (${await open()} open)`);
 await page.evaluate(()=>{const menu=document.querySelector('.record-menu[open]');menu.scrollIntoView({block:'center'});[...menu.querySelectorAll('.record-popover button')].find(button=>['Outro valor','Cancelar registro'].includes(button.textContent)).click();});await settle();
 const inside=page.locator('.record-menu[open] .inline-confirm');
 check(await inside.count()===1,`${label}: an action of the record menu must open its inline form`);
 await inside.locator('span,input').first().click();await settle();
 check(await open()===1,`${label}: a tap inside the inline form must keep the record menu open`);
 await page.evaluate(()=>{[...document.querySelectorAll('.record-menu[open] .inline-confirm button')].find(button=>['Voltar','Manter registro'].includes(button.textContent)).click();});await settle();
 check(await open()===1&&await page.evaluate(()=>__qa.visible(document.querySelector('.record-menu[open] .record-popover'))),`${label}: leaving the inline form must go back to the open menu`);
 await page.locator('#ledger-count').click();await settle();
 check(await open()===0,`${label}: a tap outside must close the record menu (${await open()} open)`);
};
/* Meus trabalhos e ganhos (issue #29): own button beside the five tabs on the computer, entry in Registros on the phone (the bar is
 * full); earnings by company moved here from Registros. Read only: the query is answered by the fixture server, never a write. */
const earningsChecks=async(page,check,label,mobile,width,comfort)=>{
 const tab=page.locator('#open-earnings');
 check(await tab.isVisible()===!mobile,`${label}: the button of "Meus trabalhos e ganhos" must be ${mobile?'off the phone bar':'in the computer navigation'}`);
 if(mobile){await page.locator('.view-nav [data-open-view="records"]').click();await page.locator('#records-earnings-entry').click();}
 else await tab.click();
 await page.waitForFunction(()=>!document.querySelector('#earnings-xlsx').disabled,null,{timeout:5000}).catch(()=>{});
 const screen=await page.evaluate(()=>{
  const {box,visible}=__qa;
  return {view:document.body.dataset.view,ready:!document.querySelector('#earnings-xlsx').disabled,active:document.querySelector('#open-earnings').classList.contains('active'),
   received:document.querySelector('#earnings-received').textContent,expected:new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(earningsReport.totals.received_cents/100),
   rows:document.querySelectorAll('#earnings-rows .company-result').length,page:document.documentElement.scrollWidth,screen:innerWidth,
   buttons:[...document.querySelectorAll('#earnings-view .earnings-export .button,#earnings-agreement-list .button')].filter(visible).map(button=>Math.round(box(button).height)),
   companies:[...document.querySelectorAll('#earnings-by-client .company-result,#earnings-rows .company-result')].filter(visible).map(row=>{const name=row.querySelector('strong'),values=row.querySelector('.company-values'),own=box(row);return {name:name.textContent,lines:__qa.lines(name),right:Math.abs(box(values).right-own.right),inside:box(values).left>=own.left-.5&&box(values).right<=own.right+.5};})};
 });
 check(screen.view==='earnings'&&screen.ready&&screen.active,`${label}: "Meus trabalhos e ganhos" must open with its query loaded (${JSON.stringify({view:screen.view,ready:screen.ready,active:screen.active})})`);
 check(screen.received===screen.expected&&screen.rows>=5,`${label}: the totals and entries of the query must be on the screen (${screen.received} vs ${screen.expected}, ${screen.rows} entries)`);
 check(screen.page<=screen.screen+1&&(await visibleWidths(page)).length===0,`${label}: "Meus trabalhos e ganhos" scrolls sideways (page ${screen.page} px)`);
 check(screen.buttons.length>=3&&screen.buttons.every(height=>height>=(mobile?48:44)),`${label}: export and agreement buttons under ${mobile?48:44} px (${screen.buttons.join(', ')})`);
 check(screen.companies.length>=3,`${label}: fixture must list earnings by company`);
 for(const company of screen.companies){
  check(company.right<=1&&company.inside,`${label}: values of "${company.name}" must sit on the right, inside the card`);
  if(width>=360&&width<=380)check(company.lines<=2,`${label}: "${company.name}" takes ${company.lines} lines`);
 }
 if(mobile){await comfort('earnings');await frameChecks(page,check,`${label} earnings`,width);}
 // Print (PDF): only the query, with its filters and date; no header, bar, filters or buttons.
 await page.emulateMedia({media:'print'});
 const print=await page.evaluate(()=>{const {visible}=__qa;return {head:visible(document.querySelector('.earnings-print-head')),caption:document.querySelector('#earnings-print-caption').textContent,
  hidden:['.topbar','.view-nav','#earnings-filters','.earnings-export','#earnings-agreements','footer'].filter(selector=>{const element=document.querySelector(selector);return element&&visible(element);}),
  shown:['#earnings-time','#earnings-clients','#earnings-services','#earnings-entries'].every(selector=>visible(document.querySelector(selector))),page:document.documentElement.scrollWidth,screen:innerWidth};});
 await page.emulateMedia({media:'screen'});
 check(print.head&&print.caption==='Filtros: '+await page.locator('#earnings-caption').innerText()&&print.shown&&print.hidden.length===0,`${label}: the print of "Meus trabalhos e ganhos" must show only the query with its filters (${JSON.stringify(print)})`);
 await page.locator('.view-nav [data-open-view="home"]').click();
};
/* Análises (M25-19): the pace is the main number, "Salário a receber" is one line, chart legend in a row, value table that shows it opens. */
const analysisPolishChecks=async(page,check,label,width)=>{
 const comfortable=width>=360;
 const panel=await page.evaluate(()=>{
  const {box}=__qa,size=selector=>parseFloat(getComputedStyle(document.querySelector(selector)).fontSize),table=document.querySelector('.chart-table'),summary=table.querySelector('summary'),mark=()=>getComputedStyle(summary,'::before').content.replace(/"/g,'');
  const bar=document.querySelector('.source-bar'),segments=[...bar.children].map(segment=>Math.abs(box(segment).width-parseFloat(segment.style.width)/100*box(bar).width));
  const closed={open:table.open,mark:mark(),height:box(summary).height};table.open=true;
  const result={pace:size('#year-pace'),felhen:size('#felhen-total'),paceFits:document.querySelector('#year-pace').scrollWidth<=document.querySelector('#year-pace').clientWidth,cell:box(document.querySelector('.analysis-grid>div:nth-child(2)')).height,legend:box(document.querySelector('.evolution-chart .legend')).height,closed,opened:{mark:mark(),scroll:table.scrollWidth-table.clientWidth,rights:[...table.querySelectorAll('tr')].map(row=>Math.round(box(row.lastElementChild).right))},segments};
  table.open=false;return result;
 });
 check(panel.pace>panel.felhen&&panel.paceFits,`${label}: the pace (${panel.pace} px) must be the main number, above "Salário a receber" (${panel.felhen} px)`);
 if(comfortable)check(panel.cell<=80,`${label}: "Salário a receber" is ${Math.round(panel.cell)} px tall (limit 80)`);
 if(comfortable)check(panel.legend<=56,`${label}: the chart legend is ${Math.round(panel.legend)} px tall (limit 56)`);
 check(!panel.closed.open&&panel.closed.mark==='＋'&&panel.opened.mark==='−'&&panel.closed.height>=44,`${label}: the value table must show that it opens (${JSON.stringify(panel.closed)}, open "${panel.opened.mark}")`);
 if(comfortable)check(panel.opened.scroll<=1,`${label}: the open value table scrolls sideways by ${panel.opened.scroll} px`);
 check(panel.segments.length>=2&&panel.segments.every(difference=>difference<=.6),`${label}: the separation must not change the widths of the source bar`);
};
/* Análises with the keyboard open (M25-27): the bar steps aside while a field of the page has focus, and only then. */
const keyboardChecks=async(page,check,label,width)=>{
 const bar=()=>page.evaluate(()=>({bar:__qa.visible(document.querySelector('.view-nav')),add:__qa.visible(document.querySelector('#quick-add'))}));
 const blur=()=>page.evaluate(()=>document.activeElement?.blur());
 await page.locator('#simulation').focus();
 check((await bar()).bar,`${label}: on a tall screen the bar must stay while the simulation field has focus`);
 await blur();
 await page.setViewportSize({width,height:360});
 await page.waitForFunction(()=>document.documentElement.dataset.compactViewport==='true');
 check((await bar()).bar,`${label}: a short screen alone must not hide the bar`);
 await page.locator('#simulation').focus();
 const typing=await page.evaluate(()=>{document.querySelector('#simulation').scrollIntoView({block:'start'});const total=__qa.box(document.querySelector('#sim-total'));return {bar:__qa.visible(document.querySelector('.view-nav')),add:__qa.visible(document.querySelector('#quick-add')),total:total.top>=0&&total.bottom<=innerHeight};});
 check(!typing.bar&&(width<360||!typing.add)&&typing.total,`${label}: with the keyboard open on the simulation field the bar must step aside and the total must be in view (${JSON.stringify(typing)})`);
 await blur();
 const back=await page.evaluate(()=>({bar:__qa.visible(document.querySelector('.view-nav')),tabs:[...document.querySelectorAll('.view-nav [data-open-view]')].filter(__qa.visible).filter(__qa.hit).length}));
 check(back.bar&&back.tabs===5,`${label}: the bar must come back with its five tabs when the field loses focus (${JSON.stringify(back)})`);
 await page.setViewportSize({width,height:844});
 await page.waitForFunction(()=>document.documentElement.dataset.compactViewport==='false');
 await page.evaluate(()=>scrollTo(0,0));
};
/* Ajustes (M25-25): workplaces first, then preferences, then the imported history; values on the right; whole-line toggles. */
const settingsChecks=async(page,check,label,width)=>{
 const screen=await page.evaluate(()=>{
  const {box}=__qa,one=selector=>document.querySelector(selector),card=one('section.panel:has(>#places)'),style=getComputedStyle(card),useful=card.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);
  const settings=one('.experience-settings'),inner=settings.clientWidth-parseFloat(getComputedStyle(settings).paddingLeft)-parseFloat(getComputedStyle(settings).paddingRight);
  return {tops:[card,settings,one('section:has(#view-history)')].map(e=>Math.round(box(e).top)),
   rows:[...document.querySelectorAll('#places .data-line')].map(row=>{const value=row.querySelector(':scope>b'),name=row.querySelector(':scope>span');return {right:Math.round(box(value).right),level:Math.abs(box(value).top-box(name).top),inside:box(name).right<=box(value).left+.5};}),
   add:{...box(one('#new-place')),useful,below:box(one('#new-place')).top>=box(one('#places')).bottom},
   toggles:[...document.querySelectorAll('.setting-toggle')].map(e=>({width:box(e).width,height:box(e).height,inner})),page:document.documentElement.scrollWidth,screen:innerWidth};
 });
 check(screen.tops[0]<screen.tops[1]&&screen.tops[1]<screen.tops[2],`${label}: order must be workplaces, preferences, imported history (tops ${screen.tops.join(', ')})`);
 check(screen.rows.length>=3&&Math.max(...screen.rows.map(row=>row.right))-Math.min(...screen.rows.map(row=>row.right))<=1&&screen.rows.every(row=>row.level<=6&&row.inside),`${label}: the value of each workplace must sit on the right, level with its name (${JSON.stringify(screen.rows)})`);
 check(screen.add.below&&Math.abs(screen.add.width-screen.add.useful)<=1&&screen.add.height>=48,`${label}: "Cadastrar local" must come under the list, across the card (${Math.round(screen.add.width)}x${Math.round(screen.add.height)} px in ${Math.round(screen.add.useful)} px)`);
 check(screen.toggles.length===2&&screen.toggles.every(toggle=>Math.abs(toggle.width-toggle.inner)<=1&&toggle.height>=48),`${label}: each option with a checkbox must be a full-width line of at least 48 px (${JSON.stringify(screen.toggles)})`);
 check(screen.page<=screen.screen+1,`${label}: horizontal scrolling (page ${screen.page} px)`);
 // A tap on the right half of the line toggles the box. It is a local preference: tapped twice, nothing is sent.
 const toggle=page.locator('.setting-toggle').first(),size=await toggle.boundingBox(),state=()=>toggle.locator('input').isChecked(),before=await state();
 await toggle.click({position:{x:size.width*.8,y:size.height/2}});
 check(await state()!==before,`${label}: a tap on the right half of an option must toggle it`);
 await toggle.click({position:{x:size.width*.8,y:size.height/2}});
 check(await state()===before,`${label}: a second tap must bring the option back`);
};
/* Chat and "+" sheet (M25-26). */
const chatPolishChecks=async(page,check,label)=>{
 const chat=await page.evaluate(()=>{const {box,visible}=__qa,close=document.querySelector('#close-assistant'),send=document.querySelector('#send-chat'),field=document.querySelector('#message-input'),title=document.querySelector('.chat-header>div');return {close:box(close),background:getComputedStyle(close).backgroundColor,send:box(send).height,gap:box(send).top-box(field).bottom,resize:getComputedStyle(field).resize,
  outline:getComputedStyle(field).borderTopWidth+' '+getComputedStyle(field).borderTopStyle,dot:(d=>!!d&&visible(d))(document.querySelector('.chat-header .online-dot')),titleGap:box(close).left-box(title).right};});
 // The field shows its shape without focus (the chat no longer focuses it when it opens); the header has only the title and the "×".
 check(chat.outline==='1px solid',`${label}: the message field must have an outline without focus (${chat.outline})`);
 check(!chat.dot&&chat.titleGap<=16,`${label}: no loose dot between the title and the "×" (dot ${chat.dot}, ${Math.round(chat.titleGap)} px from the title to the "×")`);
 check(Math.abs(chat.close.width-44)<=.5&&Math.abs(chat.close.height-44)<=.5&&chat.background!=='rgba(0, 0, 0, 0)',`${label}: the "×" of the chat must be a 44 px button with a background (${Math.round(chat.close.width)}x${Math.round(chat.close.height)}, ${chat.background})`);
 check(chat.send>=48&&chat.gap>=8&&chat.resize==='none',`${label}: "Enviar" is ${Math.round(chat.send)} px tall, ${Math.round(chat.gap)} px from the field (resize ${chat.resize})`);
};
/* Chat open on the phone: the notice of a confirmation made in the chat (with "Desfazer") floats inside the screen and covers neither
 * the header of the chat, the message field, "Enviar" nor the shortcuts, which still answer a tap. Shown by the page's own function
 * (centralNotice) with a made-up event; "Desfazer" is never tapped and the notice is hidden again, so nothing is sent. */
const chatNoticeChecks=async(page,check,label,withPhotos)=>{
 const notice=await page.evaluate(withPhotos=>new Promise(resolve=>{
  // The notice moves into any dialog that opens later (experience.js): its earlier content comes back, so no "Desfazer" is left behind.
  // The photos of the page come back too. Whatever fails, the page is restored and the check fails with the error instead of hanging.
  const toast=document.querySelector('#toast'),saved=[...toast.childNodes],savedClass=toast.className,savedPhotos=attached;
  const done=(first,photos,error)=>{clearTimeout(centralUndoTimer);clearTimeout(toastTimer);toast.hidden=true;toast.replaceChildren(...saved);toast.className=savedClass;if(attached!==savedPhotos){attached=savedPhotos;renderAttachments();}resolve(error?{error:String(error)}:{first,photos});};
  const step=action=>requestAnimationFrame(()=>{try{action();}catch(error){done(null,null,error);}});
  centralNotice('R$ 180,00 da Bar Exemplo: recebido registrado.',{event_id:'teste-sem-envio',undo_until:new Date(Date.now()+10000).toISOString()},null);
  const measure=()=>{
   const {box,overlaps,hit,visible,within,name}=__qa,own=box(toast),screen={left:0,top:0,right:innerWidth,bottom:innerHeight};
   const guarded=['.chat-header','#close-assistant','#message-input','#send-chat','#assistant-shortcuts','#attachment-list'].map(selector=>document.querySelector(selector)).filter(e=>e&&visible(e));
   // The shortcut row scrolls sideways: only the shortcuts shown in it right now can be tapped.
   const row=document.querySelector('#assistant-shortcuts'),shortcuts=row&&visible(row)?[...row.querySelectorAll('.button')].filter(e=>visible(e)&&within(box(e),box(row))):[];
   const taps=[document.querySelector('#close-assistant'),document.querySelector('#message-input'),document.querySelector('#send-chat'),...shortcuts,...document.querySelectorAll('#attachment-list .attachment-chip')].filter(e=>e&&visible(e)&&within(box(e),screen));
   return {shown:!toast.hidden&&!!toast.querySelector('.undo-button'),inside:within(own,screen),top:Math.round(own.top),bottom:Math.round(own.bottom),covered:guarded.filter(e=>overlaps(own,box(e))).map(name),blocked:taps.filter(e=>!hit(e)).map(name)};
  };
  step(()=>{
   const first=measure();
   if(!withPhotos){done(first,null);return;}
   // Photos attached while the notice is shown take room above the field: the notice moves up with them. Chips drawn in memory only, nothing is uploaded.
   // Checked on a full-height screen only: with the keyboard open there is no room left between the header and three photos.
   attached=[1,2,3].map(n=>({id:'teste-'+n,name:'comanda-'+n+'.jpg'}));renderAttachments();
   step(()=>done(first,measure()));
  });
 }),withPhotos);
 check(!notice.error,`${label}: the notice check failed: ${notice.error}`);
 if(notice.error)return;
 for(const [moment,result] of [['',notice.first],[' after attaching photos',notice.photos]].filter(([,result])=>result))check(result.shown&&result.inside&&result.covered.length===0&&result.blocked.length===0,`${label}: the notice of a confirmation${moment} must float inside the screen without covering the chat header, the message field, "Enviar", the shortcuts or the photos (${JSON.stringify(result)})`);
};
const quickSheetChecks=async(page,check,label,mobile)=>{
 await page.locator('#quick-add').click();
 const shown=await page.evaluate(()=>[...document.querySelectorAll('#quick-add-dialog .quick-actions>*')].filter(__qa.visible).map(e=>e.id||e.textContent));
 check(shown.join(',')===['quick-receive','quick-salary','quick-project','quick-shift','quick-schedule','quick-place','quick-rei-register'].concat(mobile?[]:['EXPLORAR','Análises e projeções','Empresas e ajustes']).join(','),`${label}: the "+" sheet shows ${shown.join(', ')}`);
 await page.locator('#quick-add-dialog .close-dialog').click();
};
const openMonthlyGoal=page=>page.evaluate(()=>{const button=[...document.querySelectorAll('#monthly-actions button')].find(b=>b.textContent.startsWith('Ajustar meta do m'));button?.click();return !!button;});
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
  // "Sair" and "Descartar" are exercised up to the request, which is answered here with an error: it never reaches the server.
  const held={exit:0,discard:0};
  await context.route('**/sair',route=>{held.exit++;return route.fulfill({status:500,contentType:'application/json',body:'{}'});});
  await context.route('**/api/discard',route=>{held.discard++;return route.fulfill({status:500,contentType:'application/json',body:JSON.stringify({error:'Teste: nada foi descartado.'})});});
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
   assert.equal(await page.locator('#display-mode-toggle').evaluate(e=>e.parentElement.id),'mobile-account','on the phone the layout toggle lives in "Empresas e ajustes"');
   assert.equal(await page.locator('#display-mode-toggle').isVisible(),false,'the layout toggle is not on "Início"');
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
  const chart=await page.evaluate(()=>document.querySelector('#evolution-chart svg').outerHTML);
  check(chart.includes(mobile?'viewBox="0 0 320 236"':'viewBox="0 0 760 280"'),`${label}: the chart must be drawn for the ${mode} layout`);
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
     await homeOrderChecks(page,check,`${label} home`,width);
     // The rest of the home is measured with the three folds open, then they are folded again.
     await setFolds(page,check,`${label} home`,true);
     await comfort('home-open');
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
     await homePolishChecks(page,check,`${label} home`,width);
     await setFolds(page,check,`${label} home`,false);
    }
    if(view==='agenda'){await agendaComfortChecks(page,check,`${label} agenda`);await shiftHelpChecks(page,check,`${label} agenda`,width);}
    if(view==='records'){
     await hierarchyChecks(page,check,`${label} records`,'.record-description strong');
     await recordChecks(page,check,`${label} records`,width,comfort);
    }
    if(view==='analysis'){await analysisChecks(page,check,`${label} analysis`,width);await analysisPolishChecks(page,check,`${label} analysis`,width);await keyboardChecks(page,check,`${label} analysis`,width);}
    if(view==='settings'){
     await settingsChecks(page,check,`${label} settings`,width);
     await accountChecks(page,check,`${label} settings`);
     await askChecks(page,check,`${label} "Sair"`,page.locator('#mobile-account button:not([id])'),()=>held.exit,EXIT_COPY);
     check(await page.locator('html').getAttribute('data-display-mode')==='mobile'&&await page.evaluate(()=>document.body.dataset.view)==='settings',`${label}: the confirmation of "Sair" must leave the screen where it was`);
    }
   }
   if(view==='records')await menuBehaviourChecks(page,check,`${label} records`,mobile,width);
   if(!mobile&&view==='home')await desktopHomeChecks(page,check,`${label} home`,width);
  }
  await earningsChecks(page,check,label,mobile,width,comfort);
  if(mobile){
   // "Esperando você" (confirmations) is not a tab: it opens from the pending count in the header.
   await page.locator('#pending-badge').click();
   check(await page.evaluate(()=>document.body.dataset.view)==='confirmations',`${label}: the pending count must open the confirmations screen`);
   await comfort('confirmations');
   badges.confirmations=await frameChecks(page,check,`${label} confirmations`,width);
   check(badges.confirmations!==badges.home,`${label}: the pending count must look selected on the confirmations screen`);
   await confirmationChecks(page,check,`${label} confirmations`,width);
   await askChecks(page,check,`${label} "Descartar" (proposal; Rei 3: era "Cancelar") in the confirmations`,page.locator('#due-list .proposal-actions button',{hasText:/^Descartar$/}),()=>held.discard,DISCARD_COPY);
  }
  await page.locator('.view-nav [data-open-view="home"]').click({timeout:5000}).catch(()=>page.locator('.view-nav [data-open-view="home"]').evaluate(e=>e.click()));
  if(mobile&&[360,390,430].includes(width)){
   // First fold of the phone home (option B): on a short phone the ring, the amount, what is missing and the days left fit above
   // the bar without opening "Detalhes da meta"; on a tall one "A receber agora" already shows under the hero.
   await page.setViewportSize({width,height:664});
   const first=()=>page.evaluate(()=>{
    const {box,within}=__qa;scrollTo(0,0);
    const area={left:0,top:0,right:innerWidth,bottom:box(document.querySelector('.view-nav')).top},inside=selector=>{const element=document.querySelector(selector);return !!element&&within(box(element),area);};
    return {closed:!document.querySelector('.mobile-goal-details').open,ring:inside('.goal-ring'),amount:inside('#hero-guaranteed'),missing:inside('#hero-uncovered'),days:inside('#hero-goal-days'),due:inside('#mobile-due h2'),total:inside('#mobile-due .mobile-due-total'),order:[...document.querySelector('.command-content').children].map(e=>e.classList[0]||e.id).join(' ')};
   });
   const fold=await first();
   check(fold.closed&&fold.ring&&fold.amount&&fold.missing&&fold.days,`${label}: first fold must show the ring, the amount, what is missing and the days left (${JSON.stringify(fold)})`);
   check(/command-progress command-sprint next-step mobile-goal-details$/.test(fold.order),`${label}: phone order of the hero is "${fold.order}"`);
   // On a 780 px phone (360 and 390 wide) the title and the total of "A receber agora" already show above the bar.
   if(width<=390){
    await page.setViewportSize({width,height:780});
    const mid=await first();
    check(mid.closed&&mid.due&&mid.total,`${label}: at 780 px the title and the total of "A receber agora" must show above the bar (${JSON.stringify(mid)})`);
   }
   await page.setViewportSize({width,height:844});
   check((await first()).due,`${label}: on a tall phone the title of "A receber agora" must show on the first screen`);
  }
  await quickSheetChecks(page,check,label,mobile);
  for(const [shortcut,category]of[['quick-receive','freelance'],['quick-salary','salary'],['quick-project','project']]){
   await page.locator('#quick-add').click();await page.locator('#'+shortcut).click();
   assert.equal(await page.locator('#job-category').inputValue(),category);
   assert.equal(await page.locator('#job-work-date').evaluate(e=>e.required),category==='freelance');
   assert.deepEqual(await visibleWidths(page),[],`${label}: form fields fit`);
   if(mobile)check(await selectChecks(page,check,`${label} ${shortcut}`,'dialog[open]')>=2,`${label} ${shortcut}: fixture dialog must show its selects`);
   if(mobile)await openedChecks(page,check,`${label} ${shortcut}`);
   if(mobile){
    // M25-26: the stacked fields of the dialog keep one rhythm.
    const gaps=await page.evaluate(()=>{const fields=[...document.querySelectorAll('#job-form .field')].filter(__qa.visible);return fields.slice(1).map((field,index)=>Math.round(__qa.box(field).top-__qa.box(fields[index]).bottom));});
    check(gaps.length>=5&&Math.max(...gaps)-Math.min(...gaps)<=8,`${label} ${shortcut}: space between fields varies too much (${gaps.join(', ')})`);
   }
   // Freelance e projeto escolhem o cliente na lista (issue #34); "+ Cliente novo" abre o nome e a forma de pagamento.
   if(category!=='salary'){await page.locator('#job-client').selectOption('new');assert.deepEqual(await visibleWidths(page),[],`${label}: new client fields fit`);}
   await page.locator('#job-source').fill('Origem fictícia');await page.locator('#job-value').fill('123,45');
   await page.locator('#job-dialog .close-dialog').click();
  }
  for(const shortcut of ['quick-shift','quick-place','quick-schedule']){
   await page.locator('#quick-add').click();await page.locator('#'+shortcut).click();
   assert.deepEqual(await visibleWidths(page),[],`${label} ${shortcut}: fields fit`);
   if(mobile&&shortcut==='quick-place'){
    // Novo cliente (issue #34): tipo e forma de pagamento são botões de escolha, não selects; cada um com alvo de 44 px.
    const choices=await page.evaluate(()=>[...document.querySelectorAll('dialog[open] .choice span')].filter(__qa.visible).map(e=>Math.round(e.getBoundingClientRect().height)));
    check(choices.length===4&&choices.every(height=>height>=44),`${label} ${shortcut}: choice buttons must be 4 and 44 px tall (${choices.join(', ')})`);
   }else if(mobile)check(await selectChecks(page,check,`${label} ${shortcut}`,'dialog[open]')>=1,`${label} ${shortcut}: fixture dialog must show its selects`);
   if(mobile)await openedChecks(page,check,`${label} ${shortcut}`);
   await page.locator('dialog[open] .close-dialog').click();
  }
  if(mobile){
   // M25-09 and M25-10 on the monthly goal, the remaining dialog with a select. Opened and closed, never sent.
   check(await openMonthlyGoal(page),`${label}: fixture must offer "Ajustar meta do mês"`);
   if(await page.locator('#monthly-goal-dialog[open]').count()){
    assert.deepEqual(await visibleWidths(page),[],`${label} monthly-goal: fields fit`);
    check(await selectChecks(page,check,`${label} monthly-goal`,'dialog[open]')>=1,`${label} monthly-goal: fixture dialog must show its select`);
    await openedChecks(page,check,`${label} monthly-goal`);
    await page.locator('dialog[open] .close-dialog').click();
   }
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
  if([360,390,1440].includes(width)){
   // Issue #26: durações curtas como botões diretos e o passo seguinte "Agora a meta..." antes de salvar (sem envio).
   // No celular o botão fica na dobra "Consolidado da meta", fechada: abre pelo próprio botão, como as outras verificações de diálogo.
   assert(await page.evaluate(()=>[...document.querySelectorAll('#general-actions button')].some(b=>b.textContent.trim()==='Criar metas de 2027')),`${label}: fixture must offer "Criar metas de 2027"`);
   assert(await openGeneralGoal(page));
   assert(await page.locator('#general-goal-dialog').isVisible());
   assert.deepEqual(await page.locator('#general-goal-durations .duration-option span').allInnerTexts(),['1 mês','2 meses','3 meses','6 meses','12 meses','Outra duração','Escolher data final']);
   if(mobile)await openedChecks(page,check,`${label} general-goal`);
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
   assert.deepEqual(await visibleWidths(page),[],`${label}: general goal fits`);
   await page.locator('#general-goal-submit').click();
   assert(await page.locator('#general-goal-next').isVisible(),'next step visible');
   assert.equal(await page.locator('#general-goal-heading').innerText(),'Agora a meta de janeiro');
   assert.equal(await page.locator('#general-goal-main').isVisible(),false);
   assert(await page.locator('#general-goal-skip').isVisible());
   assert.equal(await page.locator('#general-goal-submit').innerText(),'Criar meta de janeiro');
   assert.match(await page.locator('#general-goal-next-skip').innerText(),/31\/12\/2026/);
   assert.deepEqual(await visibleWidths(page),[],`${label}: next step fits`);
   // "Agora não" e "Voltar" cabem na tela, têm altura de toque e não ficam sob o botão principal (fixo no rodapé do diálogo no celular).
   const nextStep=await page.evaluate(()=>{
    const {box,within,hit,overlaps}=__qa,dialog=document.querySelector('#general-goal-dialog'),submit=box(document.querySelector('#general-goal-submit')),screen={left:0,top:0,right:innerWidth,bottom:innerHeight};
    dialog.scrollTop=dialog.scrollHeight;
    const buttons=[...document.querySelectorAll('#general-goal-next-actions>button')].map(button=>{button.scrollIntoView({block:'nearest'});const own=box(button);return {text:button.textContent,width:own.width,height:own.height,inside:within(own,screen)&&within(own,box(dialog)),hit:hit(button),clear:!overlaps(own,box(document.querySelector('#general-goal-submit')))};});
    const shadow=getComputedStyle(document.querySelector('#general-goal-submit')).boxShadow,actions=document.querySelector('#general-goal-next-actions'),stacked=!!(document.querySelector('#general-goal-submit').compareDocumentPosition(actions)&Node.DOCUMENT_POSITION_FOLLOWING)&&getComputedStyle(actions).position!=='static'&&Number(getComputedStyle(actions).zIndex)>=Number(getComputedStyle(document.querySelector('#general-goal-submit')).zIndex);
    dialog.scrollTop=0;
    return {buttons,submit:{inside:within(submit,screen),hit:hit(document.querySelector('#general-goal-submit'))},shadow,stacked};
   });
   check(nextStep.buttons.length===2&&nextStep.buttons.every(button=>button.width>0&&button.height>=44&&button.inside&&button.hit&&button.clear),`${label}: next step buttons must fit, answer a tap and stay clear of the main button (${JSON.stringify(nextStep.buttons)})`);
   check(nextStep.submit.inside&&nextStep.submit.hit,`${label}: the main button of the next step must be in view (${JSON.stringify(nextStep.submit)})`);
   // No celular a sombra do botão principal (que cobre o que rola por baixo dele) não pode pintar sobre "Agora não" e "Voltar".
   if(mobile)check(nextStep.shadow==='none'||nextStep.stacked,`${label}: the shadow of the sticky main button must not paint over the next step buttons (${nextStep.shadow})`);
   if(mobile)await openedChecks(page,check,`${label} general-goal next step`);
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
   assert.equal(await page.locator('dialog[open]').count(),0,`${label}: the general goal dialog must close`);
   // O fluxo acima rola a página; volta ao topo para o chat e o recarregamento da abertura do dia partirem do início.
   await page.evaluate(()=>scrollTo(0,0));
  }
  if(!mobile){
   // M25-11 is phone only: on the computer focusing a field never moves the dialog afterwards.
   await page.locator('#quick-add').click();await page.locator('#quick-receive').click();
   // The whole form, notes included, fits the dialog on a 844 px tall computer window: no field waits below the fold for the
   // browser to scroll it into view (WebKit on Linux does that a moment after the focus, and the dialog jumps).
   const fold=await page.evaluate(()=>({notes:document.querySelector('#job-notes').getBoundingClientRect().bottom,dialog:document.querySelector('#job-dialog').getBoundingClientRect().bottom}));
   check(fold.notes<=fold.dialog,`${label}: the notes field of the job dialog must be visible without scrolling on the computer (${Math.round(fold.notes)} > ${Math.round(fold.dialog)})`);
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
   check(await page.evaluate(()=>[...document.querySelectorAll('#assistant-panel .proposal-dates,#assistant-panel .mini-number,#assistant-panel .message-date')].filter(__qa.visible).length>=3),`${label}: fixture chat must show the proposal (dates, amount and message time) for the reading audit`);
   await comfort('chat');
   await chatPolishChecks(page,check,`${label} chat`);
   await chatNoticeChecks(page,check,`${label} chat`,true);
   await askChecks(page,check,`${label} "Descartar" (proposal; Rei 3: era "Cancelar") in the chat`,page.locator('#messages .proposal-actions button',{hasText:/^Descartar$/}),()=>held.discard,DISCARD_COPY);
   check(await page.locator('#messages .proposal-actions button',{hasText:/^Descartar$/}).count()===1,`${label}: the proposal must still be in the chat after the held request`);
   await page.locator('#message-input').click();
   check(await page.evaluate(()=>document.activeElement?.id)==='message-input',`${label}: tapping the message field must focus it`);
  }else{
   check(focus.field,`${label}: on the computer the chat still focuses the message field`);
   // Issue #30: "Descartar" asks first on the computer too, with the same words as on the phone.
   await askChecks(page,check,`${label} "Descartar" (proposal; Rei 3: era "Cancelar") in the chat`,page.locator('#messages .proposal-actions button',{hasText:/^Descartar$/}),()=>held.discard,DISCARD_COPY);
   check(await page.locator('#messages .proposal-actions button',{hasText:/^Descartar$/}).count()===1,`${label}: the proposal must still be in the chat after the held request`);
  }
  await page.locator('#message-input').fill('Mensagem fictícia, sem envio');
  if(mobile){
   await page.setViewportSize({width,height:360});
   await page.waitForFunction(()=>document.documentElement.dataset.compactViewport==='true');
   assert(await page.locator('#send-chat').evaluate(e=>{const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight+1;}),`${label}: composer fits a reduced viewport`);
   await chatNoticeChecks(page,check,`${label} chat with the keyboard open`,false);
   await page.setViewportSize({width,height:844});
  }
  assert.deepEqual(await visibleWidths(page),[],`${label}: assistant fits`);
  await page.locator('#close-assistant').click();
  if(!mobile){
   // The computer header keeps "Sair"; the layout toggle lives at its end, not floating (#59: floating, it covered amounts); of the phone
   // home only the two blocks the computer reuses exist.
   const place=await page.evaluate(()=>{const exit=[...document.querySelectorAll('.top-actions>button:not([id])')].find(button=>button.textContent.trim()==='Sair'),toggle=document.querySelector('#display-mode-toggle');return {exit:!!exit&&__qa.visible(exit),toggle:toggle.parentElement.className+'|'+getComputedStyle(toggle).position,chat:document.querySelector('#open-assistant').textContent+'|'+(document.querySelector('#open-assistant').getAttribute('aria-label')||''),extra:[...document.querySelectorAll('[id^="mobile-"],[class*="mobile-home-fold"],[class*="mobile-month"],.mobile-goal-details')].map(e=>e.id||e.className).join(' ')};});
   check(place.exit&&place.toggle==='topbar|static'&&place.chat==='Rei|Abrir o Rei, parceiro de metas'&&place.extra==='mobile-due mobile-due-title mobile-upcoming mobile-upcoming-title',`${label}: the computer header must be untouched and only the computer home blocks must exist (${JSON.stringify(place)})`);
   // Issue #30: "Sair" asks first on the computer too.
   await askChecks(page,check,`${label} "Sair"`,page.locator('.top-actions>button:not([id])',{hasText:'Sair'}),()=>held.exit,EXIT_COPY);
   check(await page.locator('html').getAttribute('data-display-mode')==='desktop',`${label}: the confirmation of "Sair" must leave the computer layout as it was`);
  }
  const original=await page.evaluate(()=>({ledger:state.ledger,received:state.received_cents,pending:state.pending_cents,mapped:state.mapped_cents,monthly:state.monthly_pending_cents}));
  await switchMode(page);
  const other=await page.locator('html').getAttribute('data-display-mode');
  assert.notEqual(other,mode);
  // M25-04 undoes itself: the computer gets the full tab name back; the hero keeps its order on both layouts.
  const swapped=await page.evaluate(()=>{const tab=document.querySelector('.view-nav [data-open-view="settings"]'),form=document.querySelector('#income-filter-form');return {tab:tab.textContent+'|'+(tab.getAttribute('aria-label')||''),hero:[...document.querySelector('.command-content').children].map(e=>e.classList[0]||e.id).join(' '),filters:[document.querySelectorAll('.mobile-filter-details').length,form.parentElement.id||form.parentElement.className,form.previousElementSibling?.className,form.nextElementSibling?.id||''].join('|'),chart:document.querySelector('#evolution-chart svg').getAttribute('viewBox'),shift:[...document.querySelector('#shift-content').children].map(e=>e.tagName.toLowerCase()+'.'+e.className).join(' '),histories:['month-closing','general-history'].map(id=>{const panel=document.getElementById(id),parent=panel.parentElement,previous=panel.previousElementSibling;return (parent.id||parent.tagName.toLowerCase())+'>'+(previous?.id||previous?.classList[0]||previous?.tagName.toLowerCase()||'');}).join(' '),
   account:[document.querySelector('#display-mode-toggle'),[...document.querySelectorAll('button:not([id])')].find(button=>button.textContent.trim()==='Sair')].map(e=>e?e.parentElement.id||e.parentElement.className:'none').join(' '),chat:document.querySelector('#open-assistant').textContent+'|'+(document.querySelector('#open-assistant').getAttribute('aria-label')||''),
   home:['mobile-due','mobile-upcoming','mobile-fold-achievements','mobile-fold-history','mobile-fold-summary','mobile-month-gap','mobile-account'].filter(id=>document.getElementById(id)).length+'|'+document.querySelectorAll('.mobile-month-more,.mobile-goal-details').length+'|'+['.insight-strip','#agenda-estimate','#achievements','.overall-panel','.goal-journey','.status-key'].map(selector=>{const parent=document.querySelector(selector).parentElement;return parent.id||[...parent.classList].pop();}).join(' ')};});
  // M25-13 and M25-20 undo themselves too: the filter form goes back to its place and the chart is redrawn for the layout in use.
  check(swapped.filters===(other==='mobile'?'1|mobile-filter-details||':'0|income-report|section-title|filter-caption'),`${label}: filter form after switching to ${other} is "${swapped.filters}"`);
  check(swapped.chart===(other==='mobile'?'0 0 320 236':'0 0 760 280'),`${label}: chart after switching to ${other} uses "${swapped.chart}"`);
  // The histories go back to their place after the hero and (M25-23) the pay rule is a bare paragraph again.
  check(swapped.shift===(other==='mobile'?'details.mobile-shift-help':'p.muted-note'),`${label}: shift help after switching to ${other} is "${swapped.shift}"`);
  check(swapped.histories===(other==='mobile'?'mobile-fold-history>summary mobile-fold-history>month-closing':'main>desktop-home main>month-closing'),`${label}: histories after switching to ${other} are "${swapped.histories}"`);
  // Decisions of 24/12/2026 undo themselves too: blocks and folds of the phone home, "Sair" and the toggle, the chat label.
  check(swapped.home===(other==='mobile'?'7|2|mobile-month-more mobile-month-more mobile-fold-achievements mobile-fold-summary mobile-fold-summary mobile-fold-summary':'2|0|monthly-panel monthly-panel dashboard desktop-home-side dashboard dashboard'),`${label}: phone home after switching to ${other} is "${swapped.home}"`);
  check(swapped.account===(other==='mobile'?'mobile-account mobile-account':'topbar top-actions'),`${label}: the toggle and "Sair" after switching to ${other} are in "${swapped.account}"`);
  check(swapped.chat==='Rei|Abrir o Rei, parceiro de metas',`${label}: chat button after switching to ${other} is "${swapped.chat}"`);
  check(swapped.tab===(other==='mobile'?'Ajustes|Empresas e ajustes':'Empresas e ajustes|'),`${label}: fifth tab after switching to ${other} is "${swapped.tab}"`);
  check((other==='mobile'?/command-progress command-sprint next-step mobile-goal-details$/:/command-progress next-step$/).test(swapped.hero),`${label}: hero order after switching to ${other} is "${swapped.hero}"`);
  await switchMode(page);
  assert.equal(await page.locator('html').getAttribute('data-display-mode'),mode);
  assert.equal(await page.locator('#hero-guaranteed').innerText(),financial);
  assert.deepEqual(await page.evaluate(()=>({ledger:state.ledger,received:state.received_cents,pending:state.pending_cents,mapped:state.mapped_cents,monthly:state.monthly_pending_cents})),original);
  // Round trip: switching the mode and coming back leaves the page structure exactly as it was.
  assert.equal(await page.evaluate(()=>__qa.domSignature()),signature,`${label}: page structure changed after switching display mode and back`);
  assert.equal(await page.evaluate(()=>document.querySelector('#evolution-chart svg').outerHTML),chart,`${label}: chart markup changed after switching display mode and back`);
  assert.deepEqual(errors,[],'no browser script errors');
  if([360,390,1440].includes(width)){
   // Abertura do dia: no computador o chat abre sozinho com a conversa; no celular fica fechado e aparece a pré-mensagem perto do botão do chat.
   served.setOpeningFirst(true);await page.reload();await loaded(page);
   assert.equal(await page.locator('#hero-guaranteed').innerText(),financial,`${label}: the day opening must not change the amounts`);
   // The branch follows the layout the page really uses after the reload, which must still be the one of this width.
   assert.equal(await page.locator('html').getAttribute('data-display-mode'),mode,`${label}: the reload for the day opening must keep the layout`);
   await page.waitForTimeout(200);if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
   if(mode==='mobile'){
    await page.waitForSelector('#opening-teaser');
    assert.equal(await page.locator('#assistant-panel').isVisible(),false,`${engine} ${width}: chat stays closed on the first access of the day`);
    assert.equal(await page.locator('#opening-teaser').innerText(),'Bom dia, Pessoa de teste!');
    assert(await page.locator('#opening-teaser').evaluate(e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1&&r.top>=0&&r.bottom<=innerHeight+1;}),`${engine} ${width}: day teaser fits the viewport`);
    assert(await page.locator('#opening-teaser').evaluate(e=>e.getBoundingClientRect().height>=44),`${engine} ${width}: the day teaser must be a 44 px touch target (#59)`);
    // With the one-line header the "Chat" button sits on the right: the teaser hangs right under it and covers neither the header
    // controls, the amounts of the hero, the navigation bar nor the "+"; each of them still answers a tap while the teaser is shown.
    const teaser=await page.evaluate(()=>{
     const {box,overlaps,hit,visible}=__qa,bubble=document.querySelector('#opening-teaser'),own=box(bubble),chat=box(document.querySelector('#open-assistant'));
     const targets=['.topbar .brand','#open-assistant','#pending-badge','#quick-add','.view-nav','.goal-ring','#hero-guaranteed','#hero-uncovered','#hero-goal-days'].filter(selector=>visible(document.querySelector(selector)));
     const taps=['#open-assistant','#pending-badge','#quick-add',...[...document.querySelectorAll('.view-nav [data-open-view]')].filter(visible).map(tab=>`.view-nav [data-open-view="${tab.dataset.openView}"]`)];
     return {below:own.top>=chat.bottom-.5&&own.top-chat.bottom<=16,beside:own.right>=chat.left&&own.left<=chat.right,covered:targets.filter(selector=>overlaps(own,box(document.querySelector(selector)))),blocked:taps.filter(selector=>!hit(document.querySelector(selector))),header:document.querySelector('.topbar').contains(bubble)};
    });
    assert(teaser.below&&teaser.beside&&!teaser.header,`${label}: the day teaser must hang right under the "Chat" button (${JSON.stringify(teaser)})`);
    assert.deepEqual(teaser.covered,[],`${label}: the day teaser covers the header, the hero amounts, the bar or the "+"`);
    assert.deepEqual(teaser.blocked,[],`${label}: the header buttons, the tabs and the "+" must still answer a tap while the day teaser is shown`);
    await page.locator('#opening-teaser').click();
    assert(await page.locator('#message-input').isVisible(),`${engine} ${width}: tapping the teaser opens the chat`);
    assert.equal(await page.locator('#opening-teaser').count(),0);
    // Same as opening from the header (M25-12): the panel gets the focus, not the field, and the open chat covers the "+".
    const opened=await page.evaluate(()=>({field:document.activeElement?.id==='message-input',panel:!!document.activeElement?.closest('#assistant-panel')}));
    assert(!opened.field&&opened.panel,`${label}: opening the chat from the day teaser must focus the panel, not the message field (${JSON.stringify(opened)})`);
    if(width>=360)assert(await page.evaluate(()=>{const r=__qa.box(document.querySelector('#quick-add'));return !!document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)?.closest('#assistant-panel');}),`${label}: the chat opened from the day teaser must cover the "+"`);
    await page.locator('#close-assistant').click();
    assert(await page.evaluate(()=>[...document.querySelectorAll('.view-nav [data-open-view]')].filter(__qa.visible).filter(__qa.hit).length===5&&__qa.hit(document.querySelector('#quick-add'))),`${label}: closing the chat must give the tabs and the "+" back`);
   }else{
    await page.waitForFunction(()=>!document.querySelector('#assistant-panel').hidden);
    assert(await page.locator('#message-input').isVisible(),`${engine} ${width}: chat opens by itself on the first access of the day`);
    assert.equal(await page.locator('#opening-teaser').count(),0);
   }
   served.setOpeningFirst(false);assert.deepEqual(errors,[],'no browser script errors after the day opening');
  }
  results.push({engine,width,mode,views:5,forms:6,recordMenus:menus.menus,inlineForms:menus.inline,errors:0,...(mobile?{smallText:Object.fromEntries(Object.entries(audits).map(([view,a])=>[view,a.smallText.length])),smallTargets:Object.fromEntries(Object.entries(audits).map(([view,a])=>[view,a.smallTargets.length])),audits}:{})});
  await browser.close();
 }
 for(const browser of openBrowsers)await browser.close();
 const writes=served.writes();
 fs.writeFileSync(path.join(output,baselineRef?'baseline.json':'results.json'),JSON.stringify({cases:results,writes,failures},null,2));
 assert.equal(writes,0,'visual tests never submit financial data');
 assert.deepEqual(failures,[],`${failures.length} layout check(s) failed`);
 if(!baselineRef)assert(served.dayOpenings()>=cases.length,'every load asks for the day opening');
 if(!baselineRef)assert(served.earningsQueries()>=cases.length,'every case opens "Meus trabalhos e ganhos" and reads its query');
 // A run that checked nothing is not a pass (0 conferências).
 if(!baselineRef&&!results.some(r=>r.views>0))throw Error('no checks ran (0 conferências)');
 if(baselineRef)console.log(`MODO DE BASE (${baselineRef}): só capturas, 0 conferências.`);
 const phone=results.filter(r=>r.audits),sum=key=>phone.reduce((total,r)=>total+Object.values(r[key]).reduce((a,b)=>a+b,0),0);
 console.log(JSON.stringify({cases:results.length,viewChecks:baselineRef?0:results.length*5,forms:baselineRef?0:results.length*6,recordMenus:results.reduce((t,r)=>t+(r.recordMenus||0),0),inlineForms:results.reduce((t,r)=>t+(r.inlineForms||0),0),pendingAudit:baselineRef?undefined:{strict,smallText:sum('smallText'),smallTargets:sum('smallTargets')},writes,output}));
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{for(const browser of openBrowsers)await browser.close();served?.close();});
