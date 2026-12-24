/* Owner interface only. It arranges the screen for the phone or the computer; it reads the data the page already has to summarise it and never writes financial data. */
(function () {
 'use strict';
 const key='meta-ui:display-mode';
 function readMode(storage,narrow=false){try{const saved=storage.getItem(key);if(saved==='mobile'||saved==='desktop')return saved;}catch{}return narrow?'mobile':'desktop';}
 function writeMode(storage,value){try{storage.setItem(key,value);return true;}catch{return false;}}
 const money=cents=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
 /* What "A receber agora" says about the payments due (state.due: forecast date reached, not confirmed). Read only; the same on the phone and on the computer. */
 function dueSummary(rows){
  const names=[...new Set(rows.map(row=>row.source))];
  return {count:rows.length+(rows.length===1?' pagamento':' pagamentos'),total:money(rows.reduce((total,row)=>total+row.amount_cents,0)),
   note:names.slice(0,2).join(names.length===2?' e ':', ')+(names.length>2?' e mais '+(names.length-2):'')+' · esperando sua confirmação'};
 }
 /* The three next jobs of "Próximos agendados": the two lists the agenda shows under "Próximos freelances", jobs of the agenda and future work registered as an entry (app.js renderPlaces). Entries use the same filter; of the agenda only jobs still to be done count, so a job already marked worked that waits for its shift (MetaPresentation.agendaListed keeps it in the agenda) is not "next". Read only. */
 /* The form of a job (issue #45): MetaPresentation.jobPayMode when the page has it; this file also runs alone (node tests), where the
    same rule is the server's pay_mode, else the client's current form. */
 const payMode=(job,data,place)=>typeof MetaPresentation!=='undefined'?MetaPresentation.jobPayMode(job,data):job.pay_mode||place?.mode||null;
 function upcomingLines(data){
  if(!data)return [];
  const active=job=>!['cancelled','worked'].includes(job.state),schedule=data.schedule||[];
  const when=(date,time)=>new Date(date+'T12:00:00').toLocaleDateString('pt-BR',{weekday:'short',day:'2-digit',month:'2-digit'})+(time?' · '+time:'');
  const jobs=schedule.filter(job=>job.date>=data.date&&active(job)).map(job=>{
   const place=(data.workplaces||[]).find(item=>item.id===job.workplace_id);
   return {date:job.date,time:job.start_time||'',when:when(job.date,job.start_time),place:job.place||'Local a definir',possible:job.state==='possible',
    // Valor fixo não tem turno (issue #45): o valor do cadastro aparece como valor fixo, não por turno.
    value:job.agreed_cents?money(job.agreed_cents):place?.amount_cents?money(place.amount_cents)+(payMode(job,data,place)==='hourly'?'/h':' · valor fixo'):'Valor a combinar'};
  });
  const entries=(data.ledger||[]).filter(row=>['pending','scheduled'].includes(row.status)&&row.work_on&&row.work_on>=data.date&&!schedule.some(job=>job.entry_id===row.id&&active(job)))
   .map(row=>({date:row.work_on,time:'',when:when(row.work_on),place:row.source,possible:false,value:money(row.amount_cents)}));
  return [...jobs,...entries].sort((a,b)=>(a.date+a.time).localeCompare(b.date+b.time)).slice(0,3).map(({when,place,possible,value})=>({when,place,possible,value}));
 }
 if(typeof module==='object'&&module.exports)module.exports={readMode,writeMode,dueSummary,upcomingLines};
 if(typeof document==='undefined')return;
 const root=document.documentElement,viewport=document.querySelector('meta[name="viewport"]');
 const originalViewport=viewport?.content;
 const narrow=window.matchMedia('(max-width: 1023px)').matches;
 let mode;try{mode=readMode(window.localStorage,narrow);}catch{mode=narrow?'mobile':'desktop';}
 const mediaRules=new Map();let toggle,details,moved=[],breakdowns=[],pendingLabel=null,navLabel=null,filterDetails=null,filterMarker=null,shiftHelpOpen=false,homeParts=[],desktopHome=null,account=null,accountMoved=[],exitButton=null,chatLabel=null,askBox=null,passing=null;
 /* The public page (body.public-access) has no "Sair" and no settings tab: the owner-only arrangements below leave it as it was. */
 const owner=()=>!document.body.classList.contains('public-access');
 const make=(tag,className,text)=>{const element=document.createElement(tag);if(className)element.className=className;if(text!==undefined)element.textContent=text;return element;};
 /* Moves an element into a container of one layout (phone or computer) and leaves a marker in its place; restoreDetails() brings it back. */
 const lift=(element,target)=>{const marker=document.createComment('mobile-detail-position');element.before(marker);moved.push({element,marker});target.append(element);};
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
  placeNotice();
  if(!toggle)return;
  const scale=mode==='desktop'?Math.max(1,Math.min(4,1/(window.visualViewport?.scale||1))):1;
  toggle.style.setProperty('--toggle-scale',String(scale));
 }
 /* Phone only: with the chat open, the notice (with "Desfazer" after a confirmation) leaves the bottom of the screen, where the message field and the shortcuts are, and floats at the top of the conversation, right under the header and the note of the chat. It never goes over the header nor down to the shortcuts. A notice inside a dialog keeps the place of the dialog. */
 function placeNotice(){
  const notice=document.getElementById('toast'),panel=document.getElementById('assistant-panel');
  if(mode!=='mobile'||!notice||!panel||notice.hidden||panel.hidden||notice.parentElement!==document.body||!document.body.classList.contains('assistant-open')){if(root.dataset.noticeInChat){delete root.dataset.noticeInChat;root.style.removeProperty('--owner-notice-top');}return;}
  const shown=element=>{if(!element||!element.getClientRects().length)return null;const box=element.getBoundingClientRect();return box.height>0?box:null;};
  const header=shown(panel.querySelector('.chat-header')),messages=shown(document.getElementById('messages'));
  const below=['#attachment-list','#assistant-shortcuts','.chat-composer'].map(selector=>shown(panel.querySelector(selector))).filter(Boolean).map(box=>box.top);
  const floor=(header?header.bottom:0)+8,ceiling=(below.length?Math.min(...below):window.innerHeight)-8-notice.getBoundingClientRect().height;
  root.style.setProperty('--owner-notice-top',Math.round(Math.max(floor,Math.min(messages?messages.top+8:floor,ceiling)))+'px');root.dataset.noticeInChat='true';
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
 /* Owner's phone only: the chat button gets a short label so the header fits on one line; the full name stays for screen readers. */
 function compactChat(){
  const button=document.getElementById('open-assistant');if(!button)return;
  if(mode==='mobile'&&owner()){if(chatLabel===null){chatLabel=button.textContent;button.textContent='Chat';button.setAttribute('aria-label','Chat · '+chatLabel);}}
  else if(chatLabel!==null){button.textContent=chatLabel;button.removeAttribute('aria-label');chatLabel=null;}
 }
 /* Phone only: the filters of "Registros" fold into one line so the totals show on the first screen. The form itself moves (listeners and values are kept); restoreFilters() puts it back where the marker is. */
 function collapseFilters(){
  const form=document.getElementById('income-filter-form');if(filterDetails||!form)return;
  filterDetails=document.createElement('details');filterDetails.className='mobile-filter-details';
  const summary=document.createElement('summary');summary.textContent='Filtrar período e empresa';
  filterMarker=document.createComment('mobile-filter-position');form.before(filterMarker);filterMarker.after(filterDetails);filterDetails.append(summary,form);
 }
 function restoreFilters(){if(!filterDetails)return;const form=filterDetails.querySelector(':scope>form');if(form)filterMarker.before(form);filterMarker.remove();filterDetails.remove();filterDetails=null;filterMarker=null;}
 /* Phone only: with no shift running, the long rule of how a shift is paid folds into one line. work.js draws that paragraph again on every refresh, so this runs from activate() and from an observer of #shift-content, which also notes whether the line it replaces was open, to leave the new one the same way. The computer gets the bare paragraph back. */
 function compactShiftHelp(){
  const box=document.getElementById('shift-content');if(!box)return;
  if(mode==='mobile'){
   const note=box.querySelector(':scope>p.muted-note:only-child');if(!note)return;
   const help=document.createElement('details'),summary=document.createElement('summary');help.className='mobile-shift-help';help.open=shiftHelpOpen;summary.textContent='Como o valor do turno é calculado';
   note.before(help);help.append(summary,note);
  }else{const help=box.querySelector(':scope>details.mobile-shift-help'),note=help?.querySelector(':scope>p');if(note)help.replaceWith(note);else help?.remove();}
 }
 /* A part of "Início" that exists only while a layout arranges it: shown with the other "Início" panels, removed by restoreDetails(). */
 const part=(element,id)=>{element.id=id;element.dataset.view='home';element.hidden=(document.body.dataset.view||'home')!=='home';homeParts.push(element);return element;};
 /* "A receber agora" and "Próximos agendados", empty: syncHome() fills them. The phone (buildHome) and the computer (buildDesktopHome) place the same two blocks; their names come from the phone, where they started. */
 function homeBlocks(){
  const due=part(make('section','panel mobile-home-block is-empty'),'mobile-due'),upcoming=part(make('section','panel mobile-home-block'),'mobile-upcoming');
  due.setAttribute('aria-labelledby','mobile-due-title');upcoming.setAttribute('aria-labelledby','mobile-upcoming-title');
  return {due,upcoming};
 }
 /* Owner's "Início" on the phone (decision of 24/12/2026), top to bottom: overall goal (the hero), "A receber agora", month goal, "Próximos agendados" and, folded, achievements, histories and the consolidated view. The two new blocks are created here and filled by syncHome(); existing panels move with markers. restoreDetails() undoes all of it. */
 function buildHome(){
  const monthly=document.querySelector('.dashboard>.monthly-panel');if(!monthly)return;
  const {due,upcoming}=homeBlocks();
  monthly.before(due);monthly.after(upcoming);
  let last=upcoming;
  for(const [id,label,selectors] of [['mobile-fold-achievements','Conquistas',['#achievements']],['mobile-fold-history','Históricos das metas',['#month-closing','#general-history']],['mobile-fold-summary','Consolidado da meta',['.dashboard>.section-title[data-view="home"]','.dashboard>.metrics','.dashboard>.status-key','.dashboard>.overall-panel','.dashboard>.goal-journey']]]){
   const fold=part(make('details','mobile-home-fold'),id),summary=make('summary');summary.append(make('span','',label),make('small','mobile-fold-hint'));fold.append(summary);
   last.after(fold);last=fold;
   for(const selector of selectors){const element=document.querySelector(selector);if(element)lift(element,fold);}
  }
  // Month goal: bar, received and to receive, what is missing; pace and agenda estimate fold into one line.
  const legend=monthly.querySelector(':scope>.legend');
  if(legend){
   const gap=make('p','mobile-month-gap'),more=make('details','mobile-month-more');gap.id='mobile-month-gap';more.append(make('summary','','Ritmo e estimativa da agenda'));
   legend.after(gap,more);homeParts.push(gap,more);
   for(const selector of [':scope>.insight-strip',':scope>#agenda-estimate']){const element=monthly.querySelector(selector);if(element)lift(element,more);}
  }
  syncHome();
 }
 /* Owner's "Início" on the computer (issue #30, sketch approved on 24/12/2026), on the first screen: the overall goal on the left (the hero
  * keeps ring, amount, what is missing, days left and deadline, in the pocket and to receive) and, stacked on the right, "A receber agora",
  * the month goal (the bar of the hero moves into its own card) and "Próximos agendados". While payments are due the next action leaves the
  * hero, "A receber agora" does its job (class has-due, set by syncHome); with none it stays, as before. Everything below the hero stays as
  * it was. restoreDetails() undoes it. */
 function buildDesktopHome(){
  const hero=document.querySelector('main>.command-room'),sprint=hero?.querySelector('.command-sprint');
  if(desktopHome||!owner()||!hero||!sprint)return;
  desktopHome=part(make('div','desktop-home'),'desktop-home');hero.before(desktopHome);lift(hero,desktopHome);
  const side=make('div','desktop-home-side'),{due,upcoming}=homeBlocks(),month=part(make('section','panel mobile-home-block desktop-month'),'desktop-month');
  const head=make('div','section-title'),title=make('h2','','Meta do mês'),legend=make('div','legend desktop-month-legend');
  title.id='desktop-month-title';month.setAttribute('aria-labelledby',title.id);legend.id='desktop-month-legend';head.append(title);month.append(head);
  // The sentence that ties the month goal to the overall goal stays in the hero, under the action plan.
  const relationship=sprint.querySelector('.goal-relationship'),numbers=hero.querySelector('.command-numbers');if(relationship&&numbers)lift(relationship,numbers);
  lift(sprint,month);sprint.querySelector('.track')?.after(legend);homeParts.push(legend);
  side.append(due,month,upcoming);desktopHome.append(side);
  syncHome();
 }
 /* Fills the blocks of "Início" (phone or computer) from the data the page already has (read only). Runs when the lists it mirrors are drawn again. */
 function syncHome(){
  if(!homeParts.length)return;
  let data=null;try{if(typeof state==='object')data=state;}catch{}
  const fresh=(box,value)=>{const key=JSON.stringify(value);if(box.dataset.key===key)return false;box.dataset.key=key;return true;};
  const due=document.getElementById('mobile-due'),upcoming=document.getElementById('mobile-upcoming');
  if(due){
   const rows=data?.due||[];
   if(fresh(due,rows.map(row=>[row.id,row.source,row.amount_cents]))){
    due.classList.toggle('is-empty',!rows.length);due.closest('.desktop-home')?.classList.toggle('has-due',rows.length>0);due.replaceChildren();
    if(rows.length){
     const head=make('div','section-title'),title=make('h2','','A receber agora'),summary=dueSummary(rows),open=make('button','button primary','Conferir e confirmar');
     title.id='mobile-due-title';head.append(title,make('span','pill status-attention',summary.count));
     open.type='button';open.addEventListener('click',()=>document.getElementById('pending-badge')?.click());
     due.append(head,make('strong','mobile-due-total',summary.total),make('p','mobile-due-note',summary.note),open);
    }
   }
  }
  if(upcoming){
   const lines=upcomingLines(data);
   if(fresh(upcoming,[!!data,lines])){
    const head=make('div','section-title'),title=make('h2','','Próximos agendados'),agenda=make('button','button','Ver agenda');
    title.id='mobile-upcoming-title';head.append(title);upcoming.replaceChildren(head);
    if(!lines.length)upcoming.append(make('p','muted-note',data?'Nenhum trabalho agendado daqui para a frente.':'Carregando sua agenda…'));
    else{const list=make('ul','mobile-upcoming-list');for(const line of lines){const item=make('li'),place=make('span','',line.place);if(mode==='desktop')place.title=line.place;item.append(make('b','',line.when),make('strong','',line.value),place);if(line.possible)item.append(make('small','','Possibilidade · ainda sem confirmação'));list.append(item);}upcoming.append(list);}
    agenda.type='button';agenda.addEventListener('click',()=>document.querySelector('.view-nav>[data-open-view="agenda"]')?.click());upcoming.append(agenda);
   }
  }
  // What is missing in the month: the same sentence the hero shows on the computer.
  const gap=document.getElementById('mobile-month-gap');
  if(gap){const left=document.getElementById('hero-sprint-gap')?.textContent||'',days=(document.getElementById('hero-sprint-title')?.textContent||'').split(' · ')[1];gap.textContent=left&&left!=='—'?left+(days?' · '+days:''):'';}
  // Computer: the month card repeats, under its bar, the received and to receive amounts of the month goal panel below.
  const legend=document.getElementById('desktop-month-legend');
  if(legend){
   const amounts=['month-cash','month-pending'].map(id=>document.getElementById(id)?.textContent||'—');
   if(fresh(legend,amounts)){legend.replaceChildren();for(const [index,label] of ['Recebido','Confirmado a receber'].entries()){const item=make('span'),value=make('b','',amounts[index]);item.append(make('i','dot '+(index?'confirmed-dot':'received-dot')),label,value);legend.append(item);}}
  }
  // A folded line says when something inside waits for the person.
  const hint=(id,text)=>{const element=document.querySelector('#'+id+' .mobile-fold-hint');if(element&&element.textContent!==text)element.textContent=text;};
  const closing=document.querySelectorAll('#month-closing>.button').length,waiting=document.querySelectorAll('#general-actions>.button.primary');
  hint('mobile-fold-history',closing?closing+' para encerrar':'');
  hint('mobile-fold-summary',waiting.length===1?waiting[0].textContent:waiting.length?waiting.length+' ações esperando':'');
 }
 function addDetails(){
  if(details||!document.querySelector('.command-progress'))return;
  const optionB=owner();
  details=make('details','mobile-goal-details');details.append(make('summary','','Detalhes da meta'));
  // Owner: the hero keeps ring, amount, what is missing and days left (with the deadline right under them), so the split goes to the details. Public page: what is missing and the deadline go there, as before.
  for(const selector of [optionB?'.hero-breakdown':'#hero-uncovered','#hero-action-plan','#hero-goal-encouragement',...(optionB?[]:['#hero-goal-deadline']),'.command-goal>span:last-child','.goal-relationship']){const element=document.querySelector(selector);if(element)lift(element,details);}
  const content=document.querySelector('.command-content');
  if(optionB)buildHome();
  else{
   // Public page, phone order: numbers, next action, month goal, then the details; histories after the month goal and the bigger goal.
   const next=content?.querySelector(':scope>.next-step'),sprint=content?.querySelector(':scope>.command-sprint');
   if(next&&sprint){const marker=document.createComment('mobile-detail-position');next.before(marker);moved.push({element:next,marker});sprint.before(next);}
   const overall=document.querySelector('.dashboard>.overall-panel');
   if(overall)for(const id of ['general-history','month-closing']){const element=document.getElementById(id);if(!element)continue;const marker=document.createComment('mobile-detail-position');element.before(marker);moved.push({element,marker});overall.after(element);}
  }
  (content||document.querySelector('.command-progress')).append(details);
  for(const [index,span] of [...document.querySelectorAll('.hero-breakdown>span')].entries()){
   const value=span.querySelector('b');if(!value)continue;
   breakdowns.push({span,children:[...span.childNodes]});const label=document.createElement('small');label.textContent=index===0?'No bolso':'A receber';span.replaceChildren(value,label);
  }
 }
 function restoreDetails(){for(const {span,children} of breakdowns)span.replaceChildren(...children);breakdowns=[];for(const {element,marker} of moved){marker.before(element);marker.remove();}moved=[];for(const element of homeParts)element.remove();homeParts=[];desktopHome=null;details?.remove();details=null;}
 /* Owner's phone header (decision of 24/12/2026) keeps the brand, the chat and the pending count on one line: "Sair" and this toggle go to a block of their own at the top of "Empresas e ajustes". restoreAccount() puts both back where the markers are. */
 function moveAccount(){
  if(account||!toggle||!owner())return;
  const first=document.getElementById('places')?.closest('section')||document.querySelector('.dashboard>.experience-settings');if(!first)return;
  account=make('section','panel mobile-account');account.id='mobile-account';account.dataset.view='settings';account.hidden=document.body.dataset.view!=='settings';account.setAttribute('aria-label','Conta e exibição');
  account.append(make('span','eyebrow','CONTA E EXIBIÇÃO'));first.before(account);
  exitButton=[...document.querySelectorAll('.top-actions>button:not([id])')].find(button=>button.textContent.trim()==='Sair')||null;
  for(const element of [toggle,exitButton]){if(!element)continue;const marker=document.createComment('mobile-account-position');element.before(marker);accountMoved.push({element,marker});account.append(element);}
 }
 function restoreAccount(){for(const {element,marker} of accountMoved){marker.before(element);marker.remove();}accountMoved=[];exitButton=null;account?.remove();account=null;}
 /* Phone and computer (decisions of 24/12/2026): "Sair" and "Descartar" (assistant's proposal) ask first. The dialog exists only while it is open. */
 function closeAsk(){
  if(!askBox)return;const box=askBox,notice=document.getElementById('toast');askBox=null;
  if(notice&&box.contains(notice))document.body.append(notice);
  if(box.open)box.close();box.remove();
 }
 function ask(button,copy){
  closeAsk();
  const box=make('dialog','mobile-confirm'),title=make('h2','',copy.title),actions=make('div','mobile-confirm-actions'),yes=make('button','button mobile-confirm-yes',copy.yes),no=make('button','button mobile-confirm-no',copy.no);
  let confirmed=false;
  box.id='mobile-confirm-dialog';title.id='mobile-confirm-title';box.setAttribute('aria-labelledby',title.id);yes.type='button';no.type='button';no.autofocus=true;
  yes.addEventListener('click',()=>{confirmed=true;box.close();});no.addEventListener('click',()=>box.close());
  // Closing by "Manter", by Esc or by the back gesture keeps everything; only the confirm button repeats the held tap.
  box.addEventListener('close',()=>{if(askBox!==box)return;closeAsk();if(confirmed){passing=button;try{button.click();}finally{passing=null;}}else if(button.isConnected)button.focus({preventScroll:true});});
  actions.append(yes,no);box.append(title,make('p','',copy.text),actions);document.body.append(box);askBox=box;box.showModal();
 }
 const phone='<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M10 18h4"/></svg>';
 const monitor='<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M12 17v4M7 21h10"/></svg>';
 function renderToggle(){
  if(!toggle)return;
  toggle.innerHTML=(mode==='mobile'?monitor:phone)+'<span>'+(mode==='mobile'?'Versão computador':'Versão celular')+'</span>';
  toggle.setAttribute('aria-label',mode==='mobile'?'Ativar versão computador':'Ativar versão celular');
  toggle.title=toggle.getAttribute('aria-label');
  toggle.setAttribute('aria-pressed',String(mode==='mobile'));positionToggle();
 }
 function activate(value,persist=false){
  mode=value;root.dataset.displayMode=mode;setViewport();adaptLegacyMedia();
  if(document.body){if(mode==='mobile'){if(desktopHome)restoreDetails();addDetails();collapseFilters();moveAccount();}else{restoreDetails();restoreFilters();restoreAccount();buildDesktopHome();}compactPending();compactNav();compactChat();compactShiftHelp();renderToggle();}
  if(persist){try{writeMode(window.localStorage,mode);}catch{}requestAnimationFrame(()=>window.scrollTo({top:0,left:0,behavior:'instant'}));}
 }
 activate(mode);
 document.addEventListener('load',event=>{if(event.target?.tagName==='LINK')adaptLegacyMedia();},true);
 document.addEventListener('DOMContentLoaded',()=>{
  toggle=document.createElement('button');toggle.id='display-mode-toggle';toggle.className='display-mode-toggle';toggle.type='button';
  toggle.addEventListener('click',()=>activate(mode==='mobile'?'desktop':'mobile',true));(document.querySelector('.topbar')||document.body).append(toggle);renderToggle();
  const badge=document.getElementById('pending-badge');if(badge)new MutationObserver(()=>compactPending()).observe(badge,{childList:true,subtree:true,characterData:true});
  // The notice follows the chat: it is shown, refilled or hidden (attributes and children of #toast), the chat opens or closes (class of body), the notice comes back from a dialog (children of body), or photos and the note of the chat change the room it has (children of #attachment-list and #chat-note).
  const notice=document.getElementById('toast'),place=new MutationObserver(()=>placeNotice());if(notice)place.observe(notice,{attributes:true,attributeFilter:['hidden','class'],childList:true});place.observe(document.body,{attributes:true,attributeFilter:['class'],childList:true});
  for(const id of ['attachment-list','chat-note']){const part=document.getElementById(id);if(part)place.observe(part,{childList:true});}
  const shift=document.getElementById('shift-content');if(shift)new MutationObserver(records=>{for(const record of records)for(const gone of record.removedNodes)if(gone.classList?.contains('mobile-shift-help'))shiftHelpOpen=gone.open;compactShiftHelp();}).observe(shift,{childList:true});
  requestAnimationFrame(()=>{
   // The blocks of "Início" (phone and computer) follow the lists and amounts they summarise, which are drawn again whenever the data changes. Watched from here because two of these lists are only created by the scripts that start after this one. month-cash and month-pending feed the computer month card.
   const feed=new MutationObserver(()=>syncHome());for(const id of ['due-list','schedule','upcoming-jobs','month-closing','general-actions']){const source=document.getElementById(id);if(source)feed.observe(source,{childList:true});}
   for(const id of ['month-cash','month-pending']){const source=document.getElementById(id);if(source)feed.observe(source,{childList:true,characterData:true,subtree:true});}
   activate(mode);
  });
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
 /* Phone only: opening the chat from the header, or from the day teaser right under it, does not raise the keyboard; the field is focused when the person taps it. */
 document.addEventListener('click',event=>{
  if(root.dataset.displayMode!=='mobile'||!event.target.closest?.('#open-assistant,#opening-teaser'))return;
  const panel=document.getElementById('assistant-panel');
  if(!panel||panel.hidden||document.activeElement?.id!=='message-input')return;
  panel.tabIndex=-1;panel.addEventListener('blur',()=>panel.removeAttribute('tabindex'),{once:true});panel.focus({preventScroll:true});
 });
 /* Phone and computer: the tap (or click) on "Sair" or on "Descartar" of a proposal is held here, before the button hears it, and the confirmation opens. Confirming repeats the tap, which then goes through. On the computer "Sair" is still in the header. */
 const isExit=button=>button===exitButton||(!button.id&&button.parentElement?.classList.contains('top-actions')&&button.textContent.trim()==='Sair');
 document.addEventListener('click',event=>{
  const button=event.target.closest?.('button');if(!button||button===passing)return;
  const copy=isExit(button)?{title:'Sair da sua conta?',text:'Para voltar ao painel será preciso entrar de novo com sua senha.',yes:'Sair',no:'Continuar no painel'}
   :button.parentElement?.classList.contains('proposal-actions')&&button.textContent.trim()==='Descartar'?{title:'Descartar esta proposta?',text:'A sugestão do assistente sai da lista e nada é registrado nas suas metas.',yes:'Descartar proposta',no:'Manter proposta'}:null;
  if(!copy)return;
  event.preventDefault();event.stopImmediatePropagation();ask(button,copy);
 },true);
 /* Phone only: one record menu ("•••") open at a time, and a tap outside closes it. composedPath() is used because "Voltar" removes its own form before this runs. */
 document.addEventListener('toggle',event=>{
  const menu=event.target;if(root.dataset.displayMode!=='mobile'||!menu.classList?.contains('record-menu')||!menu.open)return;
  for(const other of document.querySelectorAll('.record-menu[open]'))if(other!==menu)other.open=false;
 },true);
 document.addEventListener('click',event=>{
  if(root.dataset.displayMode!=='mobile'||event.composedPath().some(node=>node.classList?.contains('record-menu')))return;
  for(const menu of document.querySelectorAll('.record-menu[open]'))menu.open=false;
 });
})();
