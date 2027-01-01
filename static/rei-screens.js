/* Telas cheias do Rei 2 (3.15.0): mês não batido e a seção "Lembretes do Rei" dos Ajustes. Contrato em docs/rei2/contratos.md,
 * seção 5.3.
 *
 * Mês não batido: o servidor decide se o mês anterior entra (rei_initiatives.missed_month: dias 1 a 7, mês anterior a partir do
 * deploy, meta maior que 0, recebido menor que a meta, sem a marca rei_missed_shown) e manda os números oficiais em
 * state.rei.due.missed_month. Aqui fica só a tela: primeiro os números (recebido "até agora" e a meta), depois a frase e os
 * botões [Manter meta] e [Ajustar]. O previsto nunca aparece. Nenhum dos dois botões grava meta: os dois só pedem ao servidor a
 * marca (POST /api/rei-seen {kind: 'missed_month', month}); [Ajustar] depois abre o formulário da meta do mês atual, onde a
 * pessoa decide. Esc faz o mesmo que [Manter meta].
 *
 * Supressão: ao fechar, o mês fica suprimido nesta página e no localStorage (com try/catch) até um estado do servidor confirmar a
 * marca (missed_month deixa de vir para esse mês). Se o envio falhar (sem rede, 401, 503), a tela não reabre a cada consulta nem
 * no reload; o envio é repetido no próximo foco da janela (ou quando a aba volta a ficar visível ou a rede volta).
 *
 * Uma tela cheia por vez: se a tela da meta batida (#celebration-dialog, 3.14.0) ou outro diálogo estiver aberto, esta espera ele
 * fechar. O bom dia continua só no chat. Se outro aparelho fechar a tela (o estado novo já não traz o mês), ela fecha aqui sem
 * enviar nada.
 *
 * Lembretes do Rei (D3): duas opções (Todos e Sem lembretes, decisão do dono de 30/12/2026) dentro de .experience-settings (criada
 * por emotion.js), gravadas por POST /api/rei-reminders. O bom dia sempre aparece; "Sem lembretes" tira o lembrete de pendência e,
 * desde a Rei 3, as mensagens dos pagamentos do dia (9h, 13h e 19h).
 * O valor antigo 'opening_only' (nunca publicado) é mostrado como "Sem lembretes". A seção só aparece quando o servidor manda
 * state.rei (Rei 2 no ar).
 *
 * Nomes que o Rei conhece (Rei 3, D9): lista de state.aliases nos Ajustes, logo depois dos Lembretes, com [Remover] e
 * confirmação na própria linha (POST /api/rei-alias). Contrato em docs/rei3/contratos.md, seção 9.5.
 *
 * Locais que o Rei não sugere mais (Rei 3, D13): lista de state.places_off logo depois dos Nomes, com [Voltar a sugerir]
 * (POST /api/rei-place-off). Só aparece com algum local na lista.
 *
 * Quem chama check(state,{open}): ReiSync.apply depois de cada estado aplicado (S5). check é idempotente e barato. A cada estado,
 * ele só acompanha: Lembretes, números da tela aberta e fechar a tela que outro aparelho fechou. Abrir a tela só com open
 * verdadeiro (o padrão): no primeiro estado e na virada do dia ou do mês, ou quando uma tela que esperava outra fechar é liberada.
 * No meio do uso (segunda revisão), a tela nunca abre por cima de quem está digitando; ela abre no próximo carregamento.
 */
(function(root){
 'use strict';
 const MONTHS=['janeiro','fevereiro','março','abril','maio','junho','julho','agosto','setembro','outubro','novembro','dezembro'];
 const DIALOG_ID='rei-missed-dialog';
 const STORAGE_KEY='meta-ui:rei-missed-pending';
 // Rei 3 (seção 9.5 do contrato da Rei 3): o texto cita os três tipos de aviso. O bom dia leva no máximo um lembrete; os
 // pagamentos com data de hoje vêm em mensagem própria às 9h, 13h e 19h (D5 a D7); o local sem trabalho recente vale a partir
 // de 08/01/2027 (A7), sempre dentro do bom dia.
 const REMINDERS=[
  ['all','Todos','Bom dia com, no máximo, um lembrete (recebimento previsto que já venceu, turno que faltou lançar ou local sem trabalho recente) e, enquanto houver pagamento com data de hoje sem confirmar, uma mensagem às 9h, às 13h e às 19h.'],
  ['off','Sem lembretes','Só o bom dia, sem lembretes de pendência e sem as mensagens dos pagamentos do dia.'],
 ];
 const REMINDER_VALUES=REMINDERS.map(r=>r[0]);
 // 'opening_only' (a terceira opção de antes) é lido como 'off'; sem valor ou valor desconhecido, 'all'.
 const reminderValue=value=>value==='opening_only'?'off':REMINDER_VALUES.includes(value)?value:'all';
 const money=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'});
 const cash=cents=>money.format(cents/100);
 const monthName=month=>MONTHS[Number(String(month||'').slice(5,7))-1]||'';
 const isCents=v=>Number.isInteger(v)&&v>=0;

 /* Números vindos do servidor, conferidos antes de desenhar. A elegibilidade é do servidor; aqui só se recusa o que não dá para
  * mostrar com verdade (mês inválido, meta zero, recebido que já alcança a meta). */
 function valid(missed){
  if(!missed||typeof missed!=='object')return null;
  if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(String(missed.month||'')))return null;
  if(!isCents(missed.target_cents)||missed.target_cents<=0||!isCents(missed.received_cents)||missed.received_cents>=missed.target_cents)return null;
  return missed;
 }
 /* Mesma frase de rei_messages.missed_month_text (S3), para quando o estado não trouxer missed.text. */
 function missedText(missed,owner){
  const label=monthName(missed.month),received=cash(missed.received_cents),name=String(owner||'').split(/\s+/).filter(Boolean).join(' ').slice(0,40);
  const head=name?`${name}, até agora você recebeu ${received} em ${label}.`:`Até agora, você recebeu ${received} em ${label}.`;
  return [head,'Nem todo mês é igual, e tudo bem.',`${label.charAt(0).toUpperCase()+label.slice(1)} não foi tão fácil, mas o Rei acredita muito no seu potencial.`,'O mês novo pode ser melhor. Vamos juntos nessa.'].join(' ');
 }
 /* Textos da tela, na ordem em que aparecem: os números primeiro, depois a frase e os botões. */
 function view(missed,owner){
  const mes=monthName(missed.month);
  return {eyebrow:'COMO FOI '+mes.toUpperCase(),label:'Recebido em '+mes+', até agora',value:cash(missed.received_cents),
   target:'Meta de '+mes+': '+cash(missed.target_cents)+'.',phrase:typeof missed.text==='string'&&missed.text.trim()?missed.text.trim():missedText(missed,owner),
   keep:'Manter meta',adjust:'Ajustar'};
 }

 /* Ganchos trocáveis nos testes em Node. No navegador: localStorage, fetch e ReiSync (ou, sem ele, o estado global do painel). */
 /* global state, updateEverywhere, openMonthlyGoal, pendingCelebration */
 const defaults={
  storage:()=>{try{return root.localStorage||null;}catch{return null;}},
  send:async(path,body)=>{
   let response;
   try{response=await root.fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify(body)});}
   catch{const error=Error('Sem conexão com o servidor.');error.status=0;throw error;}
   let result=null;try{result=await response.json();}catch{}
   // 401 e 503 não redirecionam daqui: o painel cuida da sessão na próxima atualização. O envio fica pendente.
   if(!response.ok||!result){const error=Error((result&&result.error)||'Não foi possível concluir.');error.status=response.status;throw error;}
   return result;
  },
  apply:(next,origin)=>{
   if(!next||typeof next!=='object')return;
   if(root.ReiSync&&typeof root.ReiSync.apply==='function'){root.ReiSync.apply(next,origin);return;}
   if(typeof state!=='undefined'&&state){state={...state,...next};if(typeof updateEverywhere==='function')updateEverywhere();}
  },
  current:()=>typeof state!=='undefined'&&state?state:null,
  key:()=>{try{return root.crypto.randomUUID();}catch{return Date.now().toString(36)+Math.random().toString(36).slice(2);}},
  now:()=>new Date().toISOString(),
 };
 let hooks={...defaults};

 /* Meses fechados nesta página (nunca reabrem aqui) e envios pendentes, também no localStorage até o servidor confirmar. */
 const closedHere=new Set();
 let pending={},inflight=new Map(),lastState=null,shown=null,deferred=false,returnFocus=null,reminderSaving=false;
 function readPending(){
  try{const raw=hooks.storage()?.getItem(STORAGE_KEY);const data=raw?JSON.parse(raw):{};const clean={};
   if(data&&typeof data==='object'&&!Array.isArray(data))for(const [month,item]of Object.entries(data))if(/^\d{4}-\d{2}$/.test(month)&&item&&typeof item==='object'&&typeof item.key==='string')clean[month]={key:item.key.slice(0,100),at:String(item.at||'')};
   return clean;}catch{return {};}
 }
 function writePending(){
  try{const store=hooks.storage();if(!store)return;if(Object.keys(pending).length)store.setItem(STORAGE_KEY,JSON.stringify(pending));else store.removeItem(STORAGE_KEY);}catch{}
 }
 pending=readPending();
 const suppressed=month=>closedHere.has(month)||Object.prototype.hasOwnProperty.call(pending,month);
 /* Um estado do servidor com rei.due confirma a marca de todo mês pendente que ele já não traz. Estado sem rei (rota antiga ou
  * servidor anterior à Rei 2) não confirma nada. */
 function reconcile(next){
  const due=next&&next.rei&&next.rei.due;if(!due||typeof due!=='object')return;
  const month=due.missed_month&&due.missed_month.month;let changed=false;
  for(const key of Object.keys(pending))if(key!==month){delete pending[key];changed=true;}
  if(changed)writePending();
 }
 /* Pede a marca ao servidor. Repetir é seguro: o servidor faz INSERT OR IGNORE. */
 function sendSeen(month){
  if(!pending[month])return Promise.resolve('idle');
  if(inflight.has(month))return inflight.get(month);
  const job=(async()=>{
   try{
    const result=await hooks.send('/api/rei-seen',{kind:'missed_month',month,request_key:pending[month].key});
    delete pending[month];writePending();
    if(result&&result.state)hooks.apply(result.state,'seen');
    return 'sent';
   }catch{return 'failed';}
   finally{inflight.delete(month);}
  })();
  inflight.set(month,job);return job;
 }
 /* Fechou a tela (Manter, Ajustar ou Esc): suprime o mês e envia a marca. */
 function dismiss(missed){
  const month=missed.month;closedHere.add(month);
  if(!pending[month])pending[month]={key:hooks.key(),at:hooks.now()};
  writePending();return sendSeen(month);
 }
 /* Próximo foco: repete os envios que falharam. */
 function retry(){return Promise.all(Object.keys(pending).map(sendSeen));}

 /* ---------- Tela (só no navegador) ---------- */
 const doc=()=>root.document||null;
 const byId=id=>doc()?.getElementById(id)||null;
 function make(tag,cls,text,id){const e=doc().createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;if(id)e.id=id;return e;}
 function ensureDialog(){
  let dialog=byId(DIALOG_ID);if(dialog)return dialog;
  dialog=make('dialog','rei-screen',undefined,DIALOG_ID);
  dialog.setAttribute('aria-labelledby','rei-missed-eyebrow rei-missed-phrase');dialog.setAttribute('aria-describedby','rei-missed-numbers');
  const body=make('div','rei-screen-body'),mark=make('img','rei-screen-mark');mark.src='/rei.webp';mark.alt='';mark.width=64;mark.height=64;
  const numbers=make('div','rei-screen-numbers',undefined,'rei-missed-numbers');
  numbers.append(make('p','rei-screen-label','', 'rei-missed-label'),make('strong','rei-screen-value','','rei-missed-value'),make('p','rei-screen-target','','rei-missed-target'));
  const buttons=make('div','rei-screen-buttons'),keep=make('button','button primary','Manter meta','rei-missed-keep'),adjust=make('button','button','Ajustar','rei-missed-adjust');
  keep.type='button';adjust.type='button';buttons.append(keep,adjust);
  body.append(mark,make('span','eyebrow rei-screen-eyebrow','','rei-missed-eyebrow'),numbers,make('h2','rei-screen-phrase','','rei-missed-phrase'),buttons);
  dialog.append(body);doc().body.append(dialog);
  keep.addEventListener('click',()=>finish('keep'));
  adjust.addEventListener('click',()=>finish('adjust'));
  // Esc: o mesmo que [Manter meta] (a tela fecha e a marca é pedida).
  dialog.addEventListener('cancel',event=>{event.preventDefault();finish('keep');});
  // Foco preso: Tab e Shift+Tab giram entre os dois botões.
  // O foco é movido aqui mesmo, porque o WebKit no Mac não leva o Tab a botões e o deixaria sair da tela.
  dialog.addEventListener('keydown',event=>{
   if(event.key!=='Tab')return;event.preventDefault();const items=[keep,adjust],at=items.indexOf(doc().activeElement);
   items[(at+(event.shiftKey?-1:1)+items.length)%items.length].focus();
  });
  return dialog;
 }
 function fill(missed,owner){
  const v=view(missed,owner);
  byId('rei-missed-eyebrow').textContent=v.eyebrow;byId('rei-missed-label').textContent=v.label;byId('rei-missed-value').textContent=v.value;
  byId('rei-missed-target').textContent=v.target;byId('rei-missed-phrase').textContent=v.phrase;
 }
 const isOpen=()=>!!byId(DIALOG_ID)?.open;
 /* Outra tela ou diálogo na frente: a meta batida (inclusive a que vai abrir no próximo desenho) ou qualquer diálogo aberto. */
 function blocked(){
  if(typeof pendingCelebration!=='undefined'&&pendingCelebration)return true;
  return [...doc().querySelectorAll('dialog[open]')].some(d=>d.id!==DIALOG_ID);
 }
 const usable=e=>!!(e&&e.isConnected&&e.getClientRects().length>0&&!e.disabled&&!e.closest('dialog:not([open])'));
 function open(missed,current){
  const dialog=ensureDialog();shown={...missed};fill(missed,current&&current.owner);
  const active=doc().activeElement;returnFocus=active&&active!==doc().body?active:null;
  dialog.showModal();byId('rei-missed-keep').focus();
 }
 function closeDialog(restore){
  const dialog=byId(DIALOG_ID);if(dialog&&dialog.open)dialog.close();shown=null;
  if(!restore){returnFocus=null;return;}
  const target=focusTarget();returnFocus=null;
  setTimeout(()=>{if(target)target.focus({preventScroll:true});},0);
 }
 // Sem um ponto de origem (a tela abriu sozinha no carregamento), o foco vai para o título de "Esperando você" ou, fora do
 // Início, para a marca do topo; nunca para um botão de ação.
 /* Foco perdido: o corpo da página, nada, ou um elemento que não dá para usar (o próprio diálogo já fechado ou algo dentro dele;
  * no WebKit, logo depois do close, o foco ainda está no <dialog> fechado e só depois vai para o corpo da página). */
 const lost=active=>!active||active===doc().body||!usable(active);
 /* Devolve o foco a target se ele se perdeu: no fim da tarefa e de novo depois do próximo quadro, quando o WebKit já moveu o foco
  * do diálogo fechado para o corpo da página. */
 function refocus(target){
  const go=()=>{if(target&&lost(doc().activeElement)&&usable(target))target.focus({preventScroll:true});};
  setTimeout(go,0);
  if(typeof root.requestAnimationFrame==='function')root.requestAnimationFrame(()=>setTimeout(go,120));
 }
 function focusTarget(){return [returnFocus,byId('central-title'),doc().querySelector('.topbar .brand')].find(usable)||null;}
 function finish(choice){
  if(!shown)return;const missed=shown;
  // [Ajustar] abre o formulário da meta, que devolve o foco ao que estava focado antes dele (o botão desta tela, já fechada):
  // o destino é guardado aqui e usado quando o formulário fecha.
  const target=choice==='adjust'?focusTarget():null;
  closeDialog(choice==='keep');dismiss(missed);
  if(choice==='adjust'){const current=hooks.current()||lastState;setTimeout(()=>{
   if(typeof openMonthlyGoal==='function'&&current)openMonthlyGoal(current.month);
   const form=byId('monthly-goal-dialog');
   if(form&&target)form.addEventListener('close',()=>refocus(target),{once:true});
  },0);}
 }

 /* ---------- Lembretes do Rei (Ajustes) ---------- */
 function mountReminders(){
  if(!doc())return null;let box=byId('rei-reminders');if(box)return box;
  const host=doc().querySelector('.experience-settings');if(!host)return null;
  box=make('fieldset','rei-reminders',undefined,'rei-reminders');box.hidden=true;
  box.append(make('legend','','Lembretes do Rei'));
  for(const [value,label,hint]of REMINDERS){
   const option=make('label','rei-reminder-option'),input=make('input');input.type='radio';input.name='rei-reminders';input.value=value;input.id='rei-reminders-'+value;
   const textBox=make('span','rei-reminder-text');textBox.append(make('span','rei-reminder-label',label),make('small','rei-reminder-hint',hint));
   option.append(input,textBox);box.append(option);
   input.addEventListener('change',()=>{if(input.checked)saveReminders(value);});
  }
  const status=make('p','rei-reminders-status','','rei-reminders-status');status.setAttribute('role','status');box.append(status);
  host.append(box);return box;
 }
 function showReminders(value){
  for(const input of doc().querySelectorAll('#rei-reminders input[name="rei-reminders"]'))input.checked=input.value===value;
 }
 function syncReminders(next){
  const box=mountReminders();if(!box)return;
  const rei=next&&next.rei;box.hidden=!rei;if(!rei||reminderSaving)return;
  showReminders(reminderValue(rei.reminders));
 }
 async function saveReminders(value){
  if(!REMINDER_VALUES.includes(value)||reminderSaving)return;
  const status=byId('rei-reminders-status'),inputs=[...doc().querySelectorAll('#rei-reminders input')];
  // Os rádios ficam desabilitados durante o envio e o rádio com foco perde o foco: quem usa teclado ou leitor de tela volta
  // para o rádio marcado no fim, em vez de ficar no corpo da página.
  const focused=inputs.includes(doc().activeElement);
  reminderSaving=true;for(const input of inputs)input.disabled=true;status.textContent='Salvando…';
  try{
   const result=await hooks.send('/api/rei-reminders',{reminders:value,request_key:hooks.key()});
   reminderSaving=false;if(result&&result.state)hooks.apply(result.state,'action');
   const saved=result&&result.state&&result.state.rei&&result.state.rei.reminders;
   showReminders(saved?reminderValue(saved):value);status.textContent='Lembretes do Rei atualizados.';
  }catch{
   reminderSaving=false;const current=hooks.current()||lastState,before=current&&current.rei&&current.rei.reminders;
   showReminders(reminderValue(before));status.textContent='Não foi possível salvar. Confira a conexão e tente de novo.';
  }finally{
   reminderSaving=false;for(const input of inputs)input.disabled=false;
   const active=doc().activeElement;
   if(focused&&lost(active)){const checked=inputs.find(input=>input.checked);if(checked)checked.focus({preventScroll:true});}
  }
 }

 /* ---------- Nomes que o Rei conhece (Rei 3, D9 e seção 9.5) ----------
  * Lista dos apelidos ativos de state.aliases (o servidor só manda os ativos; um item com removed_at, se vier, é ignorado aqui
  * também). Cada linha tem [Remover], que pede confirmação na própria linha antes de enviar POST /api/rei-alias {key,
  * request_key}. O servidor grava removed_at (nunca apaga) e devolve o estado. Remover não muda nenhum lançamento: o Rei só
  * volta a perguntar "Você quis dizer…?" quando esse nome aparecer. A seção só aparece com state.rei e state.aliases (Rei 3 no
  * ar). */
 const ALIAS_TEXT={
  title:'Nomes que o Rei conhece',
  intro:'Quando você responde [Sim, sempre] à pergunta “Você quis dizer…?”, o Rei guarda o nome aqui. Remover não muda nenhum lançamento: o Rei só volta a perguntar.',
  empty:'Nenhum nome guardado ainda.',
  ask:term=>`Remover “${term}”? Depois disso, o Rei volta a perguntar quando você escrever esse nome.`,
  saving:'Removendo…',
  done:term=>`“${term}” saiu da lista. O Rei volta a perguntar quando você escrever esse nome.`,
  failed:'Não foi possível remover. Confira a conexão e tente de novo.',
 };
 const clip=(value,limit)=>{const text=String(value||'').replace(/\s+/g,' ').trim();return text.length>limit?text.slice(0,limit-1)+'…':text;};
 /* Linhas da lista: só ativos, com chave e textos válidos, em ordem alfabética do nome escrito. */
 function aliasRows(next){
  const list=next&&Array.isArray(next.aliases)?next.aliases:[];
  return list.filter(a=>a&&typeof a==='object'&&!a.removed_at&&typeof a.key==='string'&&a.key&&typeof a.alias==='string'&&a.alias.trim()&&typeof a.target==='string'&&a.target.trim())
   .map(a=>({key:a.key,alias:clip(a.alias,60),target:clip(a.target,100)}))
   .sort((x,y)=>x.alias.localeCompare(y.alias,'pt-BR',{sensitivity:'base'})||x.key.localeCompare(y.key));
 }
 let aliasAsking=null,aliasSaving=null,aliasSignature=null;
 function mountAliases(){
  if(!doc())return null;let box=byId('rei-aliases');if(box)return box;
  const host=doc().querySelector('.experience-settings');if(!host)return null;
  box=make('section','rei-aliases',undefined,'rei-aliases');box.hidden=true;box.setAttribute('aria-labelledby','rei-aliases-title');
  const title=make('h3','rei-aliases-title',ALIAS_TEXT.title,'rei-aliases-title');title.tabIndex=-1;
  box.append(title,make('p','rei-aliases-intro',ALIAS_TEXT.intro),make('ul','rei-aliases-list',undefined,'rei-aliases-list'),make('p','rei-aliases-empty',ALIAS_TEXT.empty,'rei-aliases-empty'));
  const status=make('p','rei-aliases-status','','rei-aliases-status');status.setAttribute('role','status');box.append(status);
  // Esc dentro da confirmação: o mesmo que [Manter].
  box.addEventListener('keydown',event=>{if(event.key==='Escape'&&aliasAsking&&!aliasSaving){event.preventDefault();event.stopPropagation();cancelAlias();}});
  const reminders=byId('rei-reminders');if(reminders)reminders.after(box);else host.append(box);
  return box;
 }
 function aliasRow(row){
  const item=make('li','rei-alias');item.dataset.key=row.key;
  if(aliasAsking===row.key){
   item.classList.add('asking');
   const question=make('p','rei-alias-question',ALIAS_TEXT.ask(row.alias));question.id='rei-alias-question';
   const actions=make('div','rei-alias-actions'),yes=make('button','button rei-alias-confirm','Remover'),no=make('button','button quiet rei-alias-keep','Manter');
   yes.type='button';no.type='button';yes.setAttribute('aria-describedby','rei-alias-question');
   const busy=aliasSaving===row.key;yes.disabled=busy;no.disabled=busy;
   yes.addEventListener('click',()=>confirmAlias(row));no.addEventListener('click',cancelAlias);
   actions.append(yes,no);item.append(question,actions);return item;
  }
  const label=make('p','rei-alias-text');
  label.append(make('strong','rei-alias-term','“'+row.alias+'”'),doc().createTextNode(' quer dizer '),make('span','rei-alias-target',row.target));
  const remove=make('button','button quiet rei-alias-remove','Remover');remove.type='button';remove.setAttribute('aria-label',`Remover “${row.alias}”`);
  remove.addEventListener('click',()=>askAlias(row.key));
  item.append(label,remove);return item;
 }
 function renderAliases(rows,focus){
  const box=mountAliases();if(!box)return;
  if(aliasAsking&&!rows.some(r=>r.key===aliasAsking)){aliasAsking=null;aliasSaving=null;}
  const list=byId('rei-aliases-list');list.replaceChildren(...rows.map(aliasRow));
  list.hidden=!rows.length;byId('rei-aliases-empty').hidden=!!rows.length;
  aliasSignature=JSON.stringify([rows,aliasAsking,aliasSaving]);
  if(focus)focusAlias(focus);
 }
 function focusAlias(where){
  const at=key=>key&&[...doc().querySelectorAll('#rei-aliases-list li')].find(li=>li.dataset.key===key);
  let target=null;
  if(where.kind==='keep')target=at(where.key)?.querySelector('.rei-alias-keep');
  else if(where.kind==='remove')target=at(where.key)?.querySelector('.rei-alias-remove');
  else if(where.kind==='after'){
   // Depois de remover: o [Remover] da linha seguinte, ou da anterior, ou o título da seção.
   const buttons=[...doc().querySelectorAll('#rei-aliases-list .rei-alias-remove')];
   target=buttons[Math.min(where.index,buttons.length-1)]||byId('rei-aliases-title');
  }
  if(target)target.focus({preventScroll:false});
 }
 const currentRows=()=>aliasRows(hooks.current()||lastState);
 function askAlias(key){
  if(aliasSaving)return;aliasAsking=key;byId('rei-aliases-status').textContent='';
  renderAliases(currentRows(),{kind:'keep',key});
 }
 function cancelAlias(){
  if(aliasSaving)return;const key=aliasAsking;aliasAsking=null;
  renderAliases(currentRows(),{kind:'remove',key});
 }
 async function confirmAlias(row){
  if(aliasSaving)return;
  const before=currentRows(),index=Math.max(0,before.findIndex(r=>r.key===row.key));
  aliasSaving=row.key;renderAliases(before);
  const status=byId('rei-aliases-status');status.textContent=ALIAS_TEXT.saving;
  try{
   const result=await hooks.send('/api/rei-alias',{key:row.key,request_key:hooks.key()});
   aliasSaving=null;aliasAsking=null;
   if(result&&result.state){lastState={...(lastState||{}),...result.state};hooks.apply(result.state,'action');}
   // A linha sai mesmo que o estado da resposta demore a chegar ao painel.
   const rows=currentRows().filter(r=>r.key!==row.key);
   renderAliases(rows,{kind:'after',index});status.textContent=ALIAS_TEXT.done(row.alias);
  }catch{
   aliasSaving=null;aliasAsking=null;
   renderAliases(currentRows(),{kind:'remove',key:row.key});status.textContent=ALIAS_TEXT.failed;
  }
 }
 function syncAliases(next){
  const box=mountAliases();if(!box)return;
  const on=!!(next&&next.rei&&Array.isArray(next.aliases));box.hidden=!on;if(!on||aliasSaving)return;
  const rows=aliasRows(next);
  if(JSON.stringify([rows,aliasAsking&&rows.some(r=>r.key===aliasAsking)?aliasAsking:null,null])===aliasSignature)return;
  // Outro aparelho mudou a lista: redesenha sem roubar o foco; se a linha com foco sumiu, o foco vai para o título.
  const active=doc().activeElement,inside=!!(active&&box.contains(active)),key=inside?active.closest('li')?.dataset.key:null;
  renderAliases(rows);
  if(inside&&lost(doc().activeElement)){
   const same=key&&[...doc().querySelectorAll('#rei-aliases-list li')].find(li=>li.dataset.key===key);
   (same?.querySelector('button')||byId('rei-aliases-title')).focus({preventScroll:true});
  }
 }

 /* ---------- Locais que o Rei não sugere mais (Rei 3, D13) ----------
  * Lista de state.places_off (marcas rei_place_off:base:<chave> ativas, gravadas pelo botão [Não sugerir mais esse local] do
  * lembrete do local sem trabalho recente). Cada linha tem [Voltar a sugerir], sem confirmação (volta a sugerir não muda nenhum
  * lançamento e dá para marcar de novo pelo próprio lembrete): POST /api/rei-place-off {key, request_key}; o servidor grava
  * removed_at (nunca apaga). A seção só aparece com algum local na lista (ou logo depois de esvaziá-la aqui, com o aviso). */
 const PLACE_TEXT={
  title:'Locais que o Rei não sugere mais',
  intro:'O Rei não lembra destes locais no bom dia. Voltar a sugerir não muda nenhum lançamento.',
  empty:'Nenhum local fora das sugestões.',
  action:'Voltar a sugerir',
  saving:'Salvando…',
  done:place=>`${place} volta a aparecer nas sugestões do Rei.`,
  failed:'Não foi possível salvar. Confira a conexão e tente de novo.',
 };
 /* Linhas da lista: só ativas, com chave e nome, em ordem alfabética do nome. */
 function placeRows(next){
  const list=next&&Array.isArray(next.places_off)?next.places_off:[];
  return list.filter(p=>p&&typeof p==='object'&&!p.removed_at&&typeof p.key==='string'&&p.key&&typeof p.place==='string'&&p.place.trim())
   .map(p=>({key:p.key,place:clip(p.place,100)}))
   .sort((x,y)=>x.place.localeCompare(y.place,'pt-BR',{sensitivity:'base'})||x.key.localeCompare(y.key));
 }
 let placeSaving=null,placeSignature=null,placeEmptied=false;
 function mountPlaces(){
  if(!doc())return null;let box=byId('rei-places-off');if(box)return box;
  const host=doc().querySelector('.experience-settings');if(!host)return null;
  box=make('section','rei-aliases rei-places-off',undefined,'rei-places-off');box.hidden=true;box.setAttribute('aria-labelledby','rei-places-off-title');
  const title=make('h3','rei-aliases-title',PLACE_TEXT.title,'rei-places-off-title');title.tabIndex=-1;
  box.append(title,make('p','rei-aliases-intro',PLACE_TEXT.intro),make('ul','rei-aliases-list',undefined,'rei-places-off-list'),make('p','rei-aliases-empty',PLACE_TEXT.empty,'rei-places-off-empty'));
  const status=make('p','rei-aliases-status','','rei-places-off-status');status.setAttribute('role','status');box.append(status);
  const after=byId('rei-aliases')||byId('rei-reminders');if(after)after.after(box);else host.append(box);
  return box;
 }
 function placeRow(row){
  const item=make('li','rei-alias rei-place-off');item.dataset.key=row.key;
  const label=make('p','rei-alias-text rei-place-off-name',row.place);
  const restore=make('button','button quiet rei-place-off-restore',PLACE_TEXT.action);restore.type='button';
  restore.setAttribute('aria-label',`${PLACE_TEXT.action} ${row.place}`);restore.disabled=placeSaving===row.key;
  restore.addEventListener('click',()=>restorePlace(row));
  item.append(label,restore);return item;
 }
 function renderPlaces(rows,focus){
  const box=mountPlaces();if(!box)return;
  if(rows.length)placeEmptied=false;
  box.hidden=!(rows.length||placeEmptied);
  const list=byId('rei-places-off-list');list.replaceChildren(...rows.map(placeRow));
  list.hidden=!rows.length;byId('rei-places-off-empty').hidden=!!rows.length;
  placeSignature=JSON.stringify([rows,placeSaving,placeEmptied]);
  if(focus){
   // Depois de voltar a sugerir: o botão da linha seguinte, ou da anterior, ou o título da seção.
   const buttons=[...doc().querySelectorAll('#rei-places-off-list .rei-place-off-restore')];
   (buttons[Math.min(focus.index,buttons.length-1)]||byId('rei-places-off-title')).focus({preventScroll:false});
  }
 }
 async function restorePlace(row){
  if(placeSaving)return;
  const before=placeRows(hooks.current()||lastState),index=Math.max(0,before.findIndex(r=>r.key===row.key));
  placeSaving=row.key;renderPlaces(before);
  const status=byId('rei-places-off-status');status.textContent=PLACE_TEXT.saving;
  try{
   const result=await hooks.send('/api/rei-place-off',{key:row.key,request_key:hooks.key()});
   placeSaving=null;
   if(result&&result.state){lastState={...(lastState||{}),...result.state};hooks.apply(result.state,'action');}
   // A linha sai mesmo que o estado da resposta demore a chegar ao painel.
   const rows=placeRows(hooks.current()||lastState).filter(r=>r.key!==row.key);
   placeEmptied=!rows.length;
   renderPlaces(rows,{index});status.textContent=PLACE_TEXT.done(row.place);
  }catch{
   placeSaving=null;
   renderPlaces(placeRows(hooks.current()||lastState));status.textContent=PLACE_TEXT.failed;
   const same=[...doc().querySelectorAll('#rei-places-off-list li')].find(li=>li.dataset.key===row.key);
   same?.querySelector('button')?.focus({preventScroll:true});
  }
 }
 function syncPlaces(next){
  const box=mountPlaces();if(!box)return;
  if(!(next&&next.rei&&Array.isArray(next.places_off))){box.hidden=true;return;}
  if(placeSaving)return;
  const rows=placeRows(next);
  if(JSON.stringify([rows,null,rows.length?false:placeEmptied])===placeSignature)return;
  // Outro aparelho mudou a lista: redesenha sem roubar o foco; se a linha com foco sumiu, o foco vai para o título.
  const active=doc().activeElement,inside=!!(active&&box.contains(active)),key=inside?active.closest('li')?.dataset.key:null;
  renderPlaces(rows);
  if(inside&&lost(doc().activeElement)){
   const same=key&&[...doc().querySelectorAll('#rei-places-off-list li')].find(li=>li.dataset.key===key);
   const target=same?.querySelector('button')||(!box.hidden&&byId('rei-places-off-title'));
   if(target)target.focus({preventScroll:true});
  }
 }

 /* ---------- Entrada ---------- */
 /* Acompanha o estado e, com open (padrão), abre a tela quando ele traz um mês não batido que não foi fechado. Devolve true
  * quando abriu. */
 function check(next,options){
  const mayOpen=!(options&&options.open===false);
  if(!next||typeof next!=='object')return false;
  lastState=next;reconcile(next);
  if(!doc())return false;
  syncReminders(next);syncAliases(next);syncPlaces(next);
  const due=next.rei&&next.rei.due,missed=valid(due&&due.missed_month);
  if(isOpen()){
   // Tempo real: os números acompanham o servidor; se o mês já não vem (fechado em outro aparelho, ou o prazo de 7 dias
   // passou), a tela fecha aqui sem enviar nada.
   if(due&&(!missed||missed.month!==shown?.month)){closedHere.add(shown?.month);closeDialog(true);}
   else if(missed){shown={...missed};fill(missed,next.owner);}
   return false;
  }
  if(!missed||suppressed(missed.month)||!mayOpen)return false;
  if(blocked()){deferred=true;return false;}
  deferred=false;open(missed,next);return true;
 }
 function configure(custom){hooks={...defaults,...(custom||{})};pending=readPending();closedHere.clear();inflight=new Map();lastState=null;shown=null;deferred=false;aliasAsking=null;aliasSaving=null;aliasSignature=null;placeSaving=null;placeSignature=null;placeEmptied=false;}

 if(root.document&&typeof root.addEventListener==='function'){
  // A tela que ficou esperando abre quando o diálogo da frente fecha (o evento close não sobe; a captura pega).
  root.document.addEventListener('close',event=>{
   if(!deferred||event.target?.id===DIALOG_ID)return;
   setTimeout(()=>{if(deferred)check(hooks.current()||lastState);},0);
  },true);
  root.addEventListener('focus',()=>{retry();});
  root.addEventListener('online',()=>{retry();});
  root.document.addEventListener('visibilitychange',()=>{if(root.document.visibilityState==='visible')retry();});
  // A seção dos Ajustes é criada por emotion.js no DOMContentLoaded; monta depois de todos os ouvintes desse evento.
  root.document.addEventListener('DOMContentLoaded',()=>setTimeout(()=>{if(mountReminders())syncReminders(hooks.current()||lastState);if(mountAliases())syncAliases(hooks.current()||lastState);if(mountPlaces())syncPlaces(hooks.current()||lastState);},0));
 }

 /* Uma tela cheia do Rei está aberta ou esperando outra fechar: a abertura do dia não abre o chat sozinha (S5, openDay). */
 function isShowing(){return isOpen()||deferred;}
 const api={check,retry,configure,isShowing,view,valid,missedText,monthName,REMINDERS,reminderValue,STORAGE_KEY,DIALOG_ID,aliasRows,ALIAS_TEXT,placeRows,PLACE_TEXT,
  _pending:()=>({...pending}),_suppressed:suppressed,_dismiss:dismiss};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 else root.ReiScreens=api;
})(typeof window!=='undefined'?window:globalThis);
