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
const GENERAL_DURATIONS=[['1','1 mês'],['2','2 meses'],['3','3 meses'],['6','6 meses'],['12','12 meses'],['months','Outra duração'],['date','Escolher data final']];
function generalPreset(months){
 // Botão marcado ao reabrir uma meta: durações diretas, outra duração em meses ou data final.
 return GENERAL_DURATIONS.some(([value])=>value===String(months))?String(months):months?'months':'date';
}
function generalMonthName(month,short=true){return new Intl.DateTimeFormat('pt-BR',short?{month:'long',timeZone:'UTC'}:{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(month+'-01T12:00:00Z'));}
function generalNextStep(s,draft,plan,action){
 // Passo seguinte à meta geral nova: a meta de freelance do mês em que ela começa ou, se esse mês já passou
 // (meta anterior encerrada com atraso), a do mês vigente, que é o que o painel do mês ainda aceita.
 // Não aparece ao ajustar, sem período válido, com o período todo no passado, nem quando o mês já tem meta ou foi planejado na seção recolhida.
 if(action!=='create'||!draft||draft.problem||!draft.start||!draft.deadline)return null;
 const first=draft.start.slice(0,7),current=(s&&s.month)||'',month=current>first?current:first;
 if(month>draft.deadline.slice(0,7))return null;
 if(Object.hasOwn((s&&s.monthly_goals)||{},month)||String((plan||{})[month]||'').trim())return null;
 return {month,title:s&&s.month===month?'Agora a meta deste mês':'Agora a meta de '+generalMonthName(month)};
}
function generalMonthlyOpensOn(month){
 // Pela regra do painel do mês, a meta mensal pode ser criada a partir do último dia do mês anterior.
 const [y,m]=month.split('-').map(Number);return new Date(Date.UTC(y,m-1,0)).toISOString().slice(0,10);
}
function generalSkipNote(month,today,skipped=false){
 // Antes de pular, avisa o que acontece; depois de pular, diz quando a meta do mês poderá ser criada no painel.
 const opens=generalMonthlyOpensOn(month),name=generalMonthName(month);
 // Mês já encerrado: o painel só cria a meta do mês vigente, então não há como criar depois.
 if(today&&month<today.slice(0,7))return skipped?'':'Se pular, a meta de '+name+' não poderá ser criada depois: o painel só cria a meta do mês vigente.';
 if(!today||today>=opens)return skipped?'Crie a meta de '+name+' quando quiser, pelo painel da meta do mês.':'Se preferir, crie depois pelo painel da meta do mês.';
 return (skipped?'A meta de ':'Se pular, a meta de ')+name+' poderá ser criada no painel a partir de '+generalDate(opens)+', último dia de '+generalMonthName(opens.slice(0,7))+'.';
}
function generalAmountProblem(value,parse){
 // Mesma leitura de valor do servidor. Conferida antes do passo seguinte, onde o campo da meta geral fica escondido.
 if(!String(value??'').trim())return 'Informe quanto você quer conquistar.';
 return parse(value)>0?null:'Confira o valor da meta geral: use reais com até duas casas, como 30.000,00.';
}
if(typeof module!=='undefined')module.exports={generalAddMonths,generalMonthsBetween,generalMonths,goalLabel,generalPeriod,generalActions,generalPreset,generalNextStep,generalMonthlyOpensOn,generalSkipNote,generalAmountProblem,GENERAL_DURATIONS};
let generalContext=null;
function initializeGeneralGoals(){
 const journey=document.querySelector('.goal-journey'),controls=node('div','monthly-actions general-actions');controls.id='general-actions';journey.append(controls);
 document.body.append(template(`<dialog id="general-goal-dialog"><form id="general-goal-form"><div class="dialog-heading"><div><span class="eyebrow" id="general-goal-eyebrow">O PRÓXIMO OBJETIVO</span><h2 id="general-goal-heading">Nova meta</h2></div><button class="close-dialog" type="button" aria-label="Fechar">×</button></div><div id="general-goal-main"><label class="field">Quanto você quer conquistar (R$)<input id="general-goal-amount" data-money inputmode="decimal" autocomplete="off" placeholder="Informe o valor desejado" required></label><label class="field">Início da meta<input id="general-goal-start" type="date" required></label><fieldset class="duration-field"><legend>Por quanto tempo?</legend><div class="duration-options" id="general-goal-durations"></div></fieldset><label class="field" id="general-goal-months-field" hidden>Quantidade de meses<input id="general-goal-months" type="number" min="1" max="60" step="1" inputmode="numeric" placeholder="Ex.: 9"></label><label class="field" id="general-goal-deadline-field" hidden>Data final<input id="general-goal-deadline" type="date"></label><div id="general-goal-preview" class="goal-preview" aria-live="polite"></div><details id="general-goal-monthly" class="monthly-plan"><summary>Planejar as metas mensais de freelance (opcional)</summary><p class="muted-note">Preencha agora ou crie mês a mês depois. Só freelances contam na meta mensal.</p><label class="field">Mesmo valor para todos os meses (R$)<input id="general-goal-monthly-all" data-money inputmode="decimal" autocomplete="off" placeholder="Ex.: 3.000,00"></label><div id="general-goal-monthly-list" class="monthly-plan-list"></div><p id="general-goal-monthly-total" class="muted-note" aria-live="polite"></p></details><p class="muted-note">Salário, projetos e freelances contam na meta geral; a meta mensal continua só com freelances. Criar uma meta não cria renda nem altera lançamentos. A meta anterior permanece no histórico.</p></div><section id="general-goal-next" class="general-next-step" hidden><div id="general-goal-next-summary" class="goal-preview" aria-live="polite"></div><label class="field"><span id="general-goal-next-label">Meta de freelances (R$)</span><input id="general-goal-next-amount" data-money inputmode="decimal" placeholder="Informe o valor desejado" autocomplete="off"></label><p class="muted-note">Só freelances contam na meta mensal; eles também somam na meta geral. Criar a meta não cria renda nem altera lançamentos.</p><p id="general-goal-next-skip" class="muted-note"></p></section><p id="general-goal-error" role="alert" hidden></p><button id="general-goal-submit" class="button primary full" type="submit">Confirmar meta</button><div id="general-goal-next-actions" class="general-next-actions" hidden><button id="general-goal-skip" class="button" type="button">Agora não</button><button id="general-goal-back" class="button quiet" type="button">Voltar</button></div></form></dialog><dialog id="general-close-dialog"><form id="general-close-form"><div class="dialog-heading"><h2 id="general-close-heading">Encerrar meta</h2><button class="close-dialog" type="button" aria-label="Fechar">×</button></div><div id="general-close-summary"></div><p class="muted-note">O resultado usa apenas o que foi recebido no período. O programado continua registrado. Será guardado um retrato deste momento no histórico; nenhum lançamento é apagado.</p><p id="general-close-error" role="alert" hidden></p><button class="button primary full" type="submit">Confirmar encerramento</button></form></dialog><section class="panel closing-panel" data-view="home" id="general-history" hidden></section>`));
 $('month-closing').after($('general-history'));
 const options=$('general-goal-durations');
 for(const [value,label]of GENERAL_DURATIONS){
  const wrap=node('label','duration-option'),input=document.createElement('input');input.type='radio';input.name='general-goal-duration';input.value=value;wrap.append(input,node('span','',label));options.append(wrap);
 }
 for(const dialog of [$('general-goal-dialog'),$('general-close-dialog')])dialog.querySelector('.close-dialog').addEventListener('click',()=>dialog.close());
 $('general-goal-form').addEventListener('input',renderGeneralPreview);
 // Dados alterados são uma nova solicitação: a chave antiga só vale para o envio idêntico.
 $('general-goal-form').addEventListener('input',()=>{if(generalContext)generalContext.request_key=crypto.randomUUID();});
 // Os meses recebem o valor já completo ("3.000,5" vira "3.000,50"; "3000" vira "3.000,00"), como o campo de origem fica
 // ao sair dele: os meses não passam pelo foco e não seriam completados (revisão da #89). O valor lido é o mesmo.
 $('general-goal-monthly-all').addEventListener('input',()=>{const value=MetaPresentation.moneyBlur($('general-goal-monthly-all').value);for(const input of document.querySelectorAll('#general-goal-monthly-list input'))input.value=value;renderGeneralPlan();});
 $('general-goal-form').addEventListener('submit',e=>submitGeneral(e,'general-goal'));
 $('general-goal-skip').addEventListener('click',()=>submitGeneral(null,'general-goal',false));
 $('general-goal-back').addEventListener('click',()=>showGeneralStep(null));
 $('general-close-form').addEventListener('submit',e=>submitGeneral(e,'general-close'));
}
function generalDuration(){return document.querySelector('input[name="general-goal-duration"]:checked')?.value||'12';}
function generalDraft(){
 // Lê o formulário; devolve o prazo calculado ou o motivo de ainda não ser possível calcular.
 const start=$('general-goal-start').value,mode=generalDuration(),cents=MetaPresentation.moneyCentsLoose($('general-goal-amount').value);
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
 // O botão avisa quando ainda há um passo antes de salvar.
 if(generalContext?.step!=='next')text('general-goal-submit',generalNextStep(state,draft,generalPlan(),generalContext?.action)?'Continuar':'Confirmar meta');
 if(draft.problem){box.append(node('p','muted-note',draft.problem));return;}
 box.append(node('strong','','De '+fullDate(draft.start)+' até '+fullDate(draft.deadline)));
 const days=MetaPresentation.inclusiveDays(draft.deadline,draft.start),length=draft.exact?draft.exact+(draft.exact===1?' mês':' meses'):days+' dias';
 box.append(node('p','',draft.cents>0?goalLabel(draft.cents)+' em '+length+(draft.exact?' · cerca de '+cash(Math.round(draft.cents/draft.exact))+' por mês':' · cerca de '+cash(Math.round(draft.cents/days))+' por dia'):'Duração: '+length+'. Informe o valor para ver o ritmo.'));
}
function renderGeneralPlan(draft=generalDraft()){
 // Uma linha por mês do período; o que já foi digitado é mantido quando o período muda.
 const box=$('general-goal-monthly'),list=$('general-goal-monthly-list');
 // Nota datada pelos meses do período (#91): até dez/2026 a meta do mês é só de freelances; a partir de jan/2027, projetos e freelances.
 const rule=box.nextElementSibling;
 if(rule&&!draft.problem){const all=generalMonths(draft.start,draft.deadline),after=all.filter(MetaPresentation.projectsInMonthly).length;
  rule.textContent='Salário, projetos e freelances contam na meta geral; '+(!after?'a meta mensal continua só com freelances.':after===all.length?'na meta do mês, projetos e freelances.':'na meta do mês, só freelances até dezembro de 2026 e projetos e freelances a partir de janeiro de 2027.')+' Criar uma meta não cria renda nem altera lançamentos. A meta anterior permanece no histórico.';}
 box.hidden=generalContext?.action!=='create'||!!draft.problem;if(box.hidden)return;
 const months=generalMonths(draft.start,draft.deadline).filter(m=>!Object.hasOwn(state.monthly_goals||{},m));
 if(list.dataset.months!==months.join(',')){
  const typed=Object.fromEntries([...list.querySelectorAll('input')].map(i=>[i.dataset.month,i.value]));list.replaceChildren();list.dataset.months=months.join(',');
  // Textos datados do plano (#91), pelos meses dele: só freelances antes de jan/2027; projetos e freelances a partir dele.
  const scope=MetaPresentation.monthlyRangeScope(months),summary=box.querySelector('summary');if(summary)summary.textContent=scope.plan;
  const note=summary?.nextElementSibling;if(note)note.textContent='Preencha agora ou crie mês a mês depois. '+scope.counts;
  for(const month of months){const row=node('label','field monthly-plan-row',monthlyName(month)),input=document.createElement('input');MetaPresentation.moneyInput(input);input.placeholder='Sem meta por enquanto';input.dataset.month=month;input.value=typed[month]??$('general-goal-monthly-all').value;row.append(input);list.append(row);}
 }
 let total=0,filled=0,invalid=0;for(const input of list.querySelectorAll('input')){if(!input.value.trim())continue;const cents=MetaPresentation.moneyCentsLoose(input.value);if(cents>0){total+=cents;filled++;}else invalid++;}
 text('general-goal-monthly-total',invalid?'Confira os valores mensais: use reais com até duas casas.':filled?filled+(filled===1?' mês planejado':' meses planejados')+' · '+cash(total)+' em '+MetaPresentation.monthlyRangeScope(months).what+' no período.':'Nenhuma meta mensal planejada por enquanto.');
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
 $('general-goal-amount').value=goal?MetaPresentation.moneyField(goal.goal_cents):'';
 const start=$('general-goal-start');start.value=goal?goal.goal_start:state.general_next_start;start.min=goal?(minimum?MetaInsights.addDays(minimum,1):''):state.general_next_start;start.readOnly=true;
 const months=goal?generalMonthsBetween(goal.goal_start,goal.deadline):12,preset=generalPreset(months);
 for(const input of document.querySelectorAll('input[name="general-goal-duration"]'))input.checked=input.value===preset;
 $('general-goal-months').value=preset==='months'?months:'';$('general-goal-deadline').value=goal?goal.deadline:'';
 $('general-goal-monthly-all').value='';$('general-goal-monthly-list').replaceChildren();delete $('general-goal-monthly-list').dataset.months;$('general-goal-monthly').open=false;
 $('general-goal-error').hidden=true;$('general-goal-next-amount').value='';showGeneralStep(null);$('general-goal-dialog').showModal();
}
function showGeneralStep(next){
 // Passo 1: a meta geral. Passo seguinte: a meta de freelance do primeiro mês, salva junto com a geral.
 const heading=$('general-goal-heading');
 if(next&&generalContext.step!=='next')generalContext.heading=heading.textContent;
 generalContext.step=next?'next':'goal';generalContext.next=next;
 $('general-goal-main').hidden=!!next;$('general-goal-next').hidden=!next;$('general-goal-next-actions').hidden=!next;$('general-goal-error').hidden=true;
 text('general-goal-eyebrow',next?'PASSO SEGUINTE':'O PRÓXIMO OBJETIVO');
 if(!next){if(generalContext.heading)heading.textContent=generalContext.heading;renderGeneralPreview();return;}
 const draft=generalDraft(),name=generalMonthName(next.month);
 heading.textContent=next.title;
 $('general-goal-next-summary').replaceChildren(node('strong','','Meta geral: '+goalLabel(draft.cents)+' · '+generalDate(draft.start)+' a '+generalDate(draft.deadline)),node('p','','Ela é salva junto com a meta de '+name+'. Para salvar só a meta geral, toque em Agora não.'));
 text('general-goal-next-label',(MetaPresentation.projectsInMonthly(next.month)?'Meta do mês (projetos e freelances) de ':'Meta de freelances de ')+generalMonthName(next.month,false)+' (R$)');
 // Texto datado (#91): a nota logo abaixo do valor diz quem conta na meta desse mês.
 const nextNote=$('general-goal-next-label').closest('label')?.nextElementSibling;if(nextNote)nextNote.textContent=(MetaPresentation.projectsInMonthly(next.month)?'Projetos e freelances contam na meta do mês; eles também somam na meta geral.':'Só freelances contam na meta mensal; eles também somam na meta geral.')+' Criar a meta não cria renda nem altera lançamentos.';
 text('general-goal-next-skip',generalSkipNote(next.month,state.date));
 text('general-goal-submit','Criar meta de '+name);
 $('general-goal-next-amount').focus();
}
function openGeneralClose(goal){
 generalContext={action:'close',id:goal.id,expected:{goal_cents:goal.goal_cents,goal_start:goal.goal_start,deadline:goal.deadline,received_cents:goal.received_cents,pending_cents:goal.pending_cents},request_key:crypto.randomUUID()};
 text('general-close-heading','Encerrar meta de '+goalLabel(goal.goal_cents));
 const reached=goal.received_cents>=goal.goal_cents;
 $('general-close-summary').replaceChildren(node('p','',generalPeriod(goal)),node('p','','Meta: '+cash(goal.goal_cents)),node('p','','Recebido no período: '+cash(goal.received_cents)+' ('+percentage(goal.received_cents,goal.goal_cents).toFixed(1).replace('.',',')+'%)'),node('p','','Programado no período, separado: '+cash(goal.pending_cents)),node('strong','',reached?'Resultado: meta atingida':'Resultado: meta não atingida'));
 $('general-close-error').hidden=true;$('general-close-dialog').showModal();
}
async function submitGeneral(event,prefix,withMonth=true){
 // withMonth=false é o "Agora não" do passo seguinte: salva só a meta geral (e o que foi planejado na seção recolhida).
 event?.preventDefault();const form=$(prefix+'-form'),error=$(prefix+'-error');error.hidden=true;
 const fail=message=>{error.textContent=message;error.hidden=false;};
 const {action,id,expected,request_key}=generalContext,payload={action,id,expected,request_key};let next=null;
 if(action!=='close'){
  // Problema da meta geral volta ao passo 1, onde está o campo a corrigir.
  const draft=generalDraft(),problem=draft.problem||generalAmountProblem($('general-goal-amount').value,MetaPresentation.moneyCents);
  if(problem){if(generalContext.step==='next')showGeneralStep(null);fail(problem);if(!draft.problem)$('general-goal-amount').focus();return;}
  payload.amount=$('general-goal-amount').value;payload.start=draft.start;
  if(draft.months)payload.months=draft.months;else payload.deadline=draft.deadline;
  const plan=action==='create'&&!$('general-goal-monthly').hidden?generalPlan():{};
  next=generalContext.step==='next'?generalContext.next:null;
  if(!next){const step=generalNextStep(state,draft,plan,action);if(step){showGeneralStep(step);return;}}
  if(next&&withMonth){
   const amount=$('general-goal-next-amount').value.trim();
   if(!(MetaPresentation.moneyCents(amount)>0)){fail((MetaPresentation.projectsInMonthly(next.month)?'Informe a meta do mês de ':'Informe a meta de freelances de ')+generalMonthName(next.month)+' ou toque em Agora não.');$('general-goal-next-amount').focus();return;}
   plan[next.month]=amount;
  }
  // Mesmas validações do planejamento mensal da meta geral: mês dentro do período, sem meta anterior, valor em reais.
  if(Object.keys(plan).length)payload.monthly=plan;
 }
 const buttons=[...form.querySelectorAll('button')];for(const b of buttons)b.disabled=true;
 try{
  const result=await api('/api/general-goal',payload);state={...state,...result.state};activeFilters=null;setDefaultFilters();activeFilters=readFilters();updateEverywhere();$(prefix+'-dialog').close();
  // Após encerrar, o próximo passo é a nova meta; o aviso só aparece quando não há diálogo a cobrir.
  if(payload.action==='close'&&state.general_can_create&&state.general_goals[state.general_goals.length-1].id===payload.id){openGeneralGoal();text('general-goal-heading','Meta encerrada. Qual é a próxima?');}
  else if(next)toast(withMonth?'Metas confirmadas: a geral e a de '+generalMonthName(next.month)+'. Seus recebimentos permanecem iguais.':('Meta geral confirmada. '+generalSkipNote(next.month,state.date,true)).trim());
  else toast(payload.action==='close'?'Meta encerrada por você. O resultado ficou guardado no histórico.':'Meta confirmada. Seus recebimentos permanecem iguais.');
 }
 catch(e){fail(e.message);}
 finally{for(const b of buttons)b.disabled=false;}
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
