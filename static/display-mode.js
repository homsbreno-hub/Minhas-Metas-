/* Owner interface only. This preference never reads or writes financial data. */
(function () {
 'use strict';
 const key='meta-ui:display-mode';
 function readMode(storage,narrow=false){try{const saved=storage.getItem(key);if(saved==='mobile'||saved==='desktop')return saved;}catch{}return narrow?'mobile':'desktop';}
 function writeMode(storage,value){try{storage.setItem(key,value);return true;}catch{return false;}}
 if(typeof module==='object'&&module.exports)module.exports={readMode,writeMode};
 if(typeof document==='undefined')return;
 const root=document.documentElement,viewport=document.querySelector('meta[name="viewport"]');
 const originalViewport=viewport?.content;
 const narrow=window.matchMedia('(max-width: 1023px)').matches;
 let mode;try{mode=readMode(window.localStorage,narrow);}catch{mode=narrow?'mobile':'desktop';}
 const mediaRules=new Map();let toggle,details,moved=[],breakdowns=[],pendingLabel=null,navLabel=null;
 function adaptLegacyMedia(){
  for(const sheet of document.styleSheets){
   if(!sheet.href||!['/style.css','/experience.css','/cloud.css'].includes(new URL(sheet.href,location.href).pathname))continue;
   let rules;try{rules=sheet.cssRules;}catch{continue;}
   for(const rule of rules){
    if(rule.type!==4||!rule.media)continue;
    const query=mediaRules.get(rule)??rule.media.mediaText;
    const max=/max-width\s*:\s*(\d+(?:\.\d+)?)px/i.exec(query);
    if(!max||Number(max[1])>=1024)continue;
    if(!mediaRules.has(rule))mediaRules.set(rule,query);
    rule.media.mediaText=mode==='mobile'?query:'not all';
   }
  }
 }
 function setViewport(){
  if(!viewport)return;
  viewport.content=mode==='desktop'&&window.screen.width<1024?'width=1024,viewport-fit=cover':originalViewport;
 }
 function positionToggle(){
  const visible=window.visualViewport;
  const height=visible?.height||window.innerHeight;
  root.style.setProperty('--owner-viewport-height',height+'px');
  root.style.setProperty('--owner-viewport-bottom',Math.max(0,window.innerHeight-height-(visible?.offsetTop||0))+'px');
  root.dataset.compactViewport=String(height<600);
  if(!toggle)return;
  const scale=mode==='desktop'?Math.max(1,Math.min(4,1/(window.visualViewport?.scale||1))):1;
  toggle.style.setProperty('--toggle-scale',String(scale));
 }
 function compactPending(){
  const badge=document.getElementById('pending-badge');if(!badge)return;
  if(mode==='mobile'){const text=badge.textContent;const count=/^(\d+) esperando/.exec(text);if(count){pendingLabel=text;badge.textContent=count[1]+' pendentes';}}
  else if(pendingLabel!==null){badge.textContent=pendingLabel;pendingLabel=null;}
 }
 /* Phone only: the fifth tab gets a short label so every tab fits on one line; the full name stays for screen readers. */
 function compactNav(){
  const tab=document.querySelector('.view-nav>[data-open-view="settings"]');if(!tab)return;
  if(mode==='mobile'){if(navLabel===null){navLabel=tab.textContent;tab.textContent='Ajustes';tab.setAttribute('aria-label',navLabel);}}
  else if(navLabel!==null){tab.textContent=navLabel;tab.removeAttribute('aria-label');navLabel=null;}
 }
 function addDetails(){
  if(details||!document.querySelector('.command-progress'))return;
  details=document.createElement('details');details.className='mobile-goal-details';
  const summary=document.createElement('summary');summary.textContent='Detalhes da meta';details.append(summary);
  const targets=['#hero-uncovered','#hero-action-plan','#hero-goal-encouragement','#hero-goal-deadline','.command-goal>span:last-child','.goal-relationship'];
  for(const selector of targets){
   const element=document.querySelector(selector);if(!element)continue;
   const marker=document.createComment('mobile-detail-position');element.before(marker);moved.push({element,marker});details.append(element);
  }
  // Phone order: numbers, next action, month goal, then the details. restoreDetails() puts everything back.
  const content=document.querySelector('.command-content'),next=content?.querySelector(':scope>.next-step'),sprint=content?.querySelector(':scope>.command-sprint');
  if(next&&sprint){const marker=document.createComment('mobile-detail-position');next.before(marker);moved.push({element:next,marker});sprint.before(next);}
  (content||document.querySelector('.command-progress')).append(details);
  for(const [index,span] of [...document.querySelectorAll('.hero-breakdown>span')].entries()){
   const value=span.querySelector('b');if(!value)continue;
   breakdowns.push({span,children:[...span.childNodes]});const label=document.createElement('small');label.textContent=index===0?'No bolso':'A receber';span.replaceChildren(value,label);
  }
 }
 function restoreDetails(){for(const {span,children} of breakdowns)span.replaceChildren(...children);breakdowns=[];for(const {element,marker} of moved){marker.before(element);marker.remove();}moved=[];details?.remove();details=null;}
 const phone='<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M10 18h4"/></svg>';
 const monitor='<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M12 17v4M7 21h10"/></svg>';
 function renderToggle(){
  if(!toggle)return;
  toggle.innerHTML=(mode==='mobile'?monitor:phone)+'<span>'+(mode==='mobile'?'Computador':'Versão celular')+'</span>';
  toggle.setAttribute('aria-label',mode==='mobile'?'Ativar versão computador':'Ativar versão celular');
  toggle.title=toggle.getAttribute('aria-label');
  toggle.setAttribute('aria-pressed',String(mode==='mobile'));positionToggle();
 }
 function activate(value,persist=false){
  mode=value;root.dataset.displayMode=mode;setViewport();adaptLegacyMedia();
  if(document.body){if(mode==='mobile')addDetails();else restoreDetails();compactPending();compactNav();renderToggle();}
  if(persist){try{writeMode(window.localStorage,mode);}catch{}requestAnimationFrame(()=>window.scrollTo({top:0,left:0,behavior:'instant'}));}
 }
 activate(mode);
 document.addEventListener('load',event=>{if(event.target?.tagName==='LINK')adaptLegacyMedia();},true);
 document.addEventListener('DOMContentLoaded',()=>{
  toggle=document.createElement('button');toggle.id='display-mode-toggle';toggle.className='display-mode-toggle';toggle.type='button';
  toggle.addEventListener('click',()=>activate(mode==='mobile'?'desktop':'mobile',true));(document.querySelector('.topbar')||document.body).append(toggle);renderToggle();
  const badge=document.getElementById('pending-badge');if(badge)new MutationObserver(()=>compactPending()).observe(badge,{childList:true,subtree:true,characterData:true});
  requestAnimationFrame(()=>activate(mode));
 },{once:true});
 window.addEventListener('resize',positionToggle);window.visualViewport?.addEventListener('resize',positionToggle);window.visualViewport?.addEventListener('scroll',positionToggle);
 /* Phone only: when the keyboard covers a dialog field, bring the field back into the visible part of the sheet. */
 document.addEventListener('focusin',event=>{
  if(root.dataset.displayMode!=='mobile')return;
  const field=event.target,dialog=field.matches?.('input,select,textarea')?field.closest('dialog[open]'):null;if(!dialog)return;
  setTimeout(()=>{
   if(root.dataset.displayMode!=='mobile'||document.activeElement!==field||!dialog.open)return;
   const stuck=selector=>{const element=dialog.querySelector(selector);return element&&getComputedStyle(element).position==='sticky'?element.getBoundingClientRect():null;};
   const view=window.visualViewport,top=view?.offsetTop||0,sheet=dialog.getBoundingClientRect(),box=field.getBoundingClientRect();
   const upper=Math.max(top,sheet.top,stuck('.dialog-heading')?.bottom??0),lower=Math.min(top+(view?.height||window.innerHeight),sheet.bottom,stuck('form>button.full[type="submit"]')?.top??Infinity);
   if(box.top<upper||box.bottom>lower)field.scrollIntoView({block:'center',behavior:'instant'});
  },250);
 });
 /* Phone only: opening the chat from the header does not raise the keyboard; the field is focused when the person taps it. */
 document.addEventListener('click',event=>{
  if(root.dataset.displayMode!=='mobile'||!event.target.closest?.('#open-assistant'))return;
  const panel=document.getElementById('assistant-panel');
  if(!panel||panel.hidden||document.activeElement?.id!=='message-input')return;
  panel.tabIndex=-1;panel.addEventListener('blur',()=>panel.removeAttribute('tabindex'),{once:true});panel.focus({preventScroll:true});
 });
})();
