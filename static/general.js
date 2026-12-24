/* Ciclos da meta geral: encerramento manual e criação da próxima, sem escrita no histórico financeiro. */
function generalAddMonths(start,months){
 // Último dia de um período de N meses iniciado em start (mesma regra do servidor).
 const [y,m,d]=start.split('-').map(Number),index=y*12+m-1+months,year=Math.floor(index/12),month=index%12;
 const last=new Date(Date.UTC(year,month+1,0)).getUTCDate(),end=new Date(Date.UTC(year,month,Math.min(d,last)));
 end.setUTCDate(end.getUTCDate()-1);return end.toISOString().slice(0,10);
}
function generalMonthsBetween(start,deadline){
 // Meses cheios do período, ou null quando o prazo não fecha em meses exatos.
 for(let months=1;months<=60;months++){const end=generalAddMonths(start,months);if(end===deadline)return months;if(end>deadline)return null;}
 return null;
}
function goalLabel(cents){
 if(!Number.isFinite(cents))return 'sua meta';
 if(cents>=100000&&cents%100000===0)return 'R$ '+(cents/100000).toLocaleString('pt-BR')+' mil';
 return new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
}
function generalDate(day){return day.slice(8,10)+'/'+day.slice(5,7)+'/'+day.slice(0,4);}
function generalPeriod(goal){return generalDate(goal.goal_start)+' a '+generalDate(goal.deadline);}
function generalMonths(start,deadline){
 // Meses (AAAA-MM) tocados pelo período, do início ao prazo.
 const months=[];let [y,m]=start.split('-').map(Number);const end=deadline.slice(0,7);
 for(let i=0;i<=60;i++){const key=y+'-'+String(m).padStart(2,'0');if(key>end)break;months.push(key);m++;if(m>12){m=1;y++;}}
 return months;
}
function generalDaysBetween(from,to){return Math.round((Date.parse(to+'T00:00:00Z')-Date.parse(from+'T00:00:00Z'))/86400000);}
function generalActions(s){
 // O servidor aceita planejar a próxima meta a qualquer momento; o painel só oferece o botão no último mês ou após o encerramento.
 const goals=s.general_goals||[],latest=goals[goals.length-1]||null,soon=!!latest&&(!!latest.closed||!s.date||generalDaysBetween(s.date,latest.deadline)<=31);
 return {close:goals.filter(g=>g.can_close&&!g.closed),create:!!s.general_can_create&&soon,update:latest&&latest.can_update?latest:null,
  upcoming:goals.filter(g=>g.upcoming),current:goals.find(g=>g.current)||null};
}
if(typeof module!=='undefined')module.exports={generalAddMonths,generalMonthsBetween,generalMonths,goalLabel,generalPeriod,generalActions};
let generalContext=null;
function initializeGeneralGoals(){
 const journey=document.querySelector('.goal-journey'),controls=node('div','monthly-actions general-actions');controls.id='general-actions';journey.append(controls);
 document.body.append(template(`<dialog id="general-goal-dialog"><form id="general-goal-form"><div class="dialog-heading"><div><span class="eyebrow">O PRÓXIMO OBJETIVO</span><h2 id="general-goal-heading">Nova meta</h2></div><button class="close-dialog" type="button" aria-label="Fechar">×</button></div><label class="field">Quanto você quer conquistar (R$)<input id="general-goal-amount" inputmode="decimal" placeholder="Informe o valor desejado" required></label><label class="field">Início da meta<input id="general-goal-start" type="date" required></label><fieldset class="duration-field"><legend>Por quanto tempo?</legend><div class="duration-options" id="general-goal-durations"></div></fieldset><label class="field" id="general-goal-months-field" hidden>Quantidade de meses<input id="general-goal-months" type="number" min="1" max="60" step="1" inputmode="numeric" placeholder="Ex.: 9"></label><label class="field" id="general-goal-deadline-field" hidden>Data final<input id="general-goal-deadline" type="date"></label><div id="general-goal-preview" class="goal-preview" aria-live="polite"></div><details id="general-goal-monthly" class="monthly-plan"><summary>Planejar as metas mensais de freelance (opcional)</summary><p class="muted-note">Preencha agora ou crie mês a mês depois. Só freelances contam na meta mensal.</p><label class="field">Mesmo valor para todos os meses (R$)<input id="general-goal-monthly-all" inputmode="decimal" placeholder="Ex.: 3.000,00"></label><div id="general-goal-monthly-list" class="monthly-plan-list"></div><p id="general-goal-monthly-total" class="muted-note" aria-live="polite"></p></details><p class="muted-note">Salário, projetos e freelances contam na meta geral; a meta mensal continua só com freelances. Criar uma meta não cria renda nem altera lançamentos. A meta anterior permanece no histórico.</p><p id="general-goal-error" role="alert" hidden></p><button class="button primary full" type="submit">Confirmar meta</button></form></dialog><dialog id="general-close-dialog"><form id="general-close-form"><div class="dialog-heading"><h2 id="general-close-heading">Encerrar meta</h2><button class="close-dialog" type="button" aria-label="Fechar">×</button></div><div id="general-close-summary"></div><p class="muted-note">O resultado usa apenas o que foi recebido no período. O programado continua registrado. Será guardado um retrato deste momento no histórico; nenhum lançamento é apagado.</p><p id="general-close-error" role="alert" hidden></p><button class="button primary full" type="submit">Confirmar encerramento</button></form></dialog><section class="panel closing-panel" data-view="home" id="general-history" hidden></section>`));
 $('month-closing').after($('general-history'));
 const options=$('general-goal-durations');
 for(const [value,label]of[['3','3 meses'],['6','6 meses'],['12','12 meses'],['months','Outra duração'],['date','Escolher data final']]){
  const wrap=node('label','duration-option'),input=document.createElement('input');input.type='radio';input.name='general-goal-duration';input.value=value;wrap.append(input,node('span','',label));options.append(wrap);
 }
 for(const dialog of [$('general-goal-dialog'),$('general-close-dialog')])dialog.querySelector('.close-dialog').addEventListener('click',()=>dialog.close());
 $('general-goal-form').addEventListener('input',renderGeneralPreview);
 // Dados alterados são uma nova solicitação: a chave antiga só vale para o envio idêntico.
 $('general-goal-form').addEventListener('input',()=>{if(generalContext)generalContext.request_key=crypto.randomUUID();});
 $('general-goal-monthly-all').addEventListener('input',()=>{for(const input of document.querySelectorAll('#general-goal-monthly-list input'))input.value=$('general-goal-monthly-all').value;renderGeneralPlan();});
 $('general-goal-form').addEventListener('submit',e=>submitGeneral(e,'general-goal'));
 $('general-close-form').addEventListener('submit',e=>submitGeneral(e,'general-close'));
}
function generalDuration(){return document.querySelector('input[name="general-goal-duration"]:checked')?.value||'12';}
function generalDraft(){
 // Lê o formulário; devolve o prazo calculado ou o motivo de ainda não ser possível calcular.
 const start=$('general-goal-start').value,mode=generalDuration(),cents=MetaPresentation.moneyCents($('general-goal-amount').value);
 if(!start)return {cents,problem:'Informe quando a meta começa.'};
 if(mode==='date'){const deadline=$('general-goal-deadline').value;if(!deadline)return {cents,start,problem:'Escolha a data final.'};if(deadline<=start)return {cents,start,problem:'A data final precisa ser depois do início.'};return {cents,start,deadline,months:null,exact:generalMonthsBetween(start,deadline)};}
 const months=Number(mode==='months'?$('general-goal-months').value:mode);
 if(!Number.isInteger(months)||months<1||months>60)return {cents,start,problem:'Informe de 1 a 60 meses.'};
 return {cents,start,deadline:generalAddMonths(start,months),months,exact:months};
}
function renderGeneralPreview(){
 const mode=generalDuration();$('general-goal-months-field').hidden=mode!=='months';$('general-goal-deadline-field').hidden=mode!=='date';
 $('general-goal-months').required=mode==='months';$('general-goal-deadline').required=mode==='date';
 const draft=generalDraft(),box=$('general-goal-preview');box.replaceChildren();
 renderGeneralPlan(draft);
 if(draft.problem){box.append(node('p','muted-note',draft.problem));return;}
 box.append(node('strong','','De '+fullDate(draft.start)+' até '+fullDate(draft.deadline)));
 const days=MetaPresentation.inclusiveDays(draft.deadline,draft.start),length=draft.exact?draft.exact+(draft.exact===1?' mês':' meses'):days+' dias';
 box.append(node('p','',draft.cents>0?goalLabel(draft.cents)+' em '+length+(draft.exact?' · ≈ '+cash(Math.round(draft.cents/draft.exact))+' por mês':' · ≈ '+cash(Math.round(draft.cents/days))+' por dia'):'Duração: '+length+'. Informe o valor para ver o ritmo.'));
}
function renderGeneralPlan(draft=generalDraft()){
 // Uma linha por mês do período; o que já foi digitado é mantido quando o período muda.
 const box=$('general-goal-monthly'),list=$('general-goal-monthly-list');box.hidden=generalContext?.action!=='create'||!!draft.problem;if(box.hidden)return;
 const months=generalMonths(draft.start,draft.deadline).filter(m=>!Object.hasOwn(state.monthly_goals||{},m));
 if(list.dataset.months!==months.join(',')){
  const typed=Object.fromEntries([...list.querySelectorAll('input')].map(i=>[i.dataset.month,i.value]));list.replaceChildren();list.dataset.months=months.join(',');
  for(const month of months){const row=node('label','field monthly-plan-row',monthlyName(month)),input=document.createElement('input');input.inputMode='decimal';input.placeholder='Sem meta por enquanto';input.dataset.month=month;input.value=typed[month]??$('general-goal-monthly-all').value;row.append(input);list.append(row);}
 }
 let total=0,filled=0,invalid=0;for(const input of list.querySelectorAll('input')){if(!input.value.trim())continue;const cents=MetaPresentation.moneyCents(input.value);if(cents>0){total+=cents;filled++;}else invalid++;}
 text('general-goal-monthly-total',invalid?'Confira os valores mensais: use reais com até duas casas.':filled?filled+(filled===1?' mês planejado':' meses planejados')+' · '+cash(total)+' em freelances no período.':'Nenhuma meta mensal planejada por enquanto.');
}
function generalPlan(){
 const plan={};for(const input of document.querySelectorAll('#general-goal-monthly-list input'))if(input.value.trim())plan[input.dataset.month]=input.value.trim();
 return plan;
}
function openGeneralGoal(goal=null){
 const actions=generalActions(state);
 if(!goal&&!state.general_can_create){toast('Já existe uma próxima meta planejada. Use Ajustar meta.');return;}
 const minimum=goal?(state.general_goals[state.general_goals.indexOf(goal)-1]?.deadline||null):null;
 generalContext={action:goal?'update':'create',id:goal?.id||null,expected:goal?{goal_cents:goal.goal_cents,goal_start:goal.goal_start,deadline:goal.deadline}:null,request_key:crypto.randomUUID()};
 text('general-goal-heading',goal?'Ajustar meta':'Nova meta');
 $('general-goal-amount').value=goal?(goal.goal_cents/100).toFixed(2).replace('.',','):'';
 const start=$('general-goal-start');start.value=goal?goal.goal_start:state.general_next_start;start.min=goal?(minimum?MetaInsights.addDays(minimum,1):''):state.general_next_start;start.readOnly=true;
 const months=goal?generalMonthsBetween(goal.goal_start,goal.deadline):12,preset=['3','6','12'].includes(String(months))?String(months):months?'months':'date';
 for(const input of document.querySelectorAll('input[name="general-goal-duration"]'))input.checked=input.value===preset;
 $('general-goal-months').value=preset==='months'?months:'';$('general-goal-deadline').value=goal?goal.deadline:'';
 $('general-goal-monthly-all').value='';$('general-goal-monthly-list').replaceChildren();delete $('general-goal-monthly-list').dataset.months;$('general-goal-monthly').open=false;
 $('general-goal-error').hidden=true;renderGeneralPreview();$('general-goal-dialog').showModal();
}
function openGeneralClose(goal){
 generalContext={action:'close',id:goal.id,expected:{goal_cents:goal.goal_cents,goal_start:goal.goal_start,deadline:goal.deadline,received_cents:goal.received_cents,pending_cents:goal.pending_cents},request_key:crypto.randomUUID()};
 text('general-close-heading','Encerrar meta de '+goalLabel(goal.goal_cents));
 const reached=goal.received_cents>=goal.goal_cents;
 $('general-close-summary').replaceChildren(node('p','',generalPeriod(goal)),node('p','','Meta: '+cash(goal.goal_cents)),node('p','','Recebido no período: '+cash(goal.received_cents)+' ('+percentage(goal.received_cents,goal.goal_cents).toFixed(1).replace('.',',')+'%)'),node('p','','Programado no período, separado: '+cash(goal.pending_cents)),node('strong','',reached?'Resultado: meta atingida':'Resultado: meta não atingida'));
 $('general-close-error').hidden=true;$('general-close-dialog').showModal();
}
async function submitGeneral(event,prefix){
 event.preventDefault();const button=event.submitter,error=$(prefix+'-error');error.hidden=true;
 const payload={...generalContext};
 if(payload.action!=='close'){
  const draft=generalDraft();if(draft.problem){error.textContent=draft.problem;error.hidden=false;return;}
  payload.amount=$('general-goal-amount').value;payload.start=draft.start;
  if(draft.months)payload.months=draft.months;else payload.deadline=draft.deadline;
  if(payload.action==='create'&&!$('general-goal-monthly').hidden){const plan=generalPlan();if(Object.keys(plan).length)payload.monthly=plan;}
 }
 button.disabled=true;
 try{
  const result=await api('/api/general-goal',payload);state={...state,...result.state};activeFilters=null;setDefaultFilters();activeFilters=readFilters();updateEverywhere();$(prefix+'-dialog').close();
  // Após encerrar, o próximo passo é a nova meta; o aviso só aparece quando não há diálogo a cobrir.
  if(payload.action==='close'&&state.general_can_create&&state.general_goals[state.general_goals.length-1].id===payload.id){openGeneralGoal();text('general-goal-heading','Meta encerrada. Qual é a próxima?');}
  else toast(payload.action==='close'?'Meta encerrada por você. O resultado ficou guardado no histórico.':'Meta confirmada. Seus recebimentos permanecem iguais.');
 }
 catch(e){error.textContent=e.message;error.hidden=false;}
 finally{button.disabled=false;}
}
function renderGeneralGoals(){
 if(!$('general-actions')||!state)return;
 const actions=generalActions(state),controls=$('general-actions');controls.replaceChildren();
 for(const goal of actions.close)controls.append(centralButton('Encerrar meta de '+goalLabel(goal.goal_cents),()=>openGeneralClose(goal),true));
 if(actions.create)controls.append(centralButton('Criar metas de '+state.general_next_start.slice(0,4),()=>openGeneralGoal(),true));
 if(actions.update)controls.append(centralButton('Ajustar meta',()=>openGeneralGoal(actions.update)));
 for(const goal of actions.upcoming)controls.append(node('p','muted-note','Próxima meta: '+goalLabel(goal.goal_cents)+' de '+generalPeriod(goal)+'. Ela passa a valer no dia do início.'));
 if(actions.current?.closed&&!actions.upcoming.length)controls.append(node('p','muted-note',actions.create?'Meta encerrada por você. Quando quiser, crie a próxima.':'Meta encerrada por você. O resumo está no histórico.'));
 $('edit-goal-start').hidden=!!actions.current?.closed||state.goal_id!=='base';
 const box=$('general-history'),goals=state.general_goals||[],relevant=goals.length>1||goals.some(g=>g.closed||g.can_close);
 box.replaceChildren();box.hidden=currentView!=='home'||!relevant;if(box.hidden)return;
 box.append(node('span','eyebrow','UMA META DE CADA VEZ'),node('h2','','Histórico das metas gerais'));
 for(const goal of [...goals].reverse()){
  const detail=node('details','monthly-history'),closed=goal.closed,values=closed||goal;
  const label=closed?'Encerrada · '+(closed.outcome==='reached'?'atingida':'não atingida'):goal.can_close?'Aguardando seu encerramento':goal.upcoming?'Planejada':'Em andamento';
  detail.append(node('summary','',goalLabel(goal.goal_cents)+' · '+generalPeriod(goal)+' · '+label),node('p','',(closed?'No encerramento: ':'')+cash(values.received_cents)+' recebidos de '+cash(values.goal_cents)+'.'),node('p','muted-note','Programado no período: '+cash(values.pending_cents)+'. Não conta como recebido.'));
  if(closed)detail.append(node('p','muted-note','Resumo registrado em '+new Date(closed.closed_at).toLocaleString('pt-BR',{timeZone:'America/Sao_Paulo'})+'. Lançamentos continuam consultáveis nos Registros.'));
  box.append(detail);
 }
}
