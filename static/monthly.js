/* Metas mensais: encerramento manual, sem escrita no histórico financeiro. */
function monthlyName(month){return new Intl.DateTimeFormat('pt-BR',{month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(month+'-01T12:00:00Z'));}
function monthlyShortName(month){return new Intl.DateTimeFormat('pt-BR',{month:'long',timeZone:'UTC'}).format(new Date(month+'-01T12:00:00Z'));}
function monthlyActions(s){
 const cycles=s.monthly_cycles||[],available=s.monthly_available_months||[];
 return {create:available.filter(m=>!Object.hasOwn(s.monthly_goals||{},m)),close:cycles.filter(c=>c.can_close&&!c.closed)};
}
if(typeof module!=='undefined')module.exports={monthlyActions,monthlyName,monthlyShortName};
let monthlyContext=null;
function initializeMonthlyGoals(){
 const controls=node('div','monthly-actions');controls.id='monthly-actions';$('monthly-title').closest('section').append(controls);
 document.body.append(template(`<dialog id="monthly-goal-dialog"><form id="monthly-goal-form"><div class="dialog-heading"><h2 id="monthly-goal-heading">Nova meta mensal</h2><button class="close-dialog" type="button" aria-label="Fechar">×</button></div><label class="field">Mês<select id="monthly-goal-month" required></select></label><label class="field">Meta de freelances (R$)<input id="monthly-goal-amount" data-money inputmode="decimal" autocomplete="off" placeholder="Informe o valor desejado" required></label><p id="monthly-goal-effect" class="muted-note" aria-live="polite"></p><p class="muted-note">A meta mensal faz parte do objetivo geral até <span id="monthly-goal-deadline"></span>. Cadastrar um alvo não cria renda. Recebimentos contam uma vez na meta geral; salário e projetos não entram na meta mensal.</p><p id="monthly-goal-error" role="alert" hidden></p><button class="button primary full" type="submit">Confirmar meta</button></form></dialog><dialog id="monthly-close-dialog"><form id="monthly-close-form"><div class="dialog-heading"><h2 id="monthly-close-heading">Encerrar meta</h2><button class="close-dialog" type="button" aria-label="Fechar">×</button></div><div id="monthly-close-summary"></div><p class="muted-note">O resultado usa apenas o recebido no mês. O programado continua registrado e a meta geral mantém seu prazo. Será guardado um resumo deste momento; os lançamentos permanecem disponíveis.</p><p id="monthly-close-error" role="alert" hidden></p><button class="button primary full" type="submit">Confirmar encerramento</button></form></dialog>`));
 for(const dialog of [$('monthly-goal-dialog'),$('monthly-close-dialog')])dialog.querySelector('.close-dialog').addEventListener('click',()=>dialog.close());
 $('monthly-goal-amount').addEventListener('input',renderMonthlyGoalEffect);
 $('monthly-goal-month').addEventListener('change',()=>{text('monthly-goal-heading','Criar meta de '+monthlyShortName($('monthly-goal-month').value));monthlyAmountLabel($('monthly-goal-month').value);});
 $('monthly-goal-form').addEventListener('submit',e=>submitMonthly(e,'monthly-goal'));
 $('monthly-close-form').addEventListener('submit',e=>submitMonthly(e,'monthly-close'));
}
// Rótulo do valor da meta, datado pelo mês escolhido (#91). Só o texto muda: o campo continua dentro do mesmo rótulo.
function monthlyAmountLabel(month){
 const label=$('monthly-goal-amount').previousSibling;if(label&&label.nodeType===3)label.nodeValue=MetaPresentation.monthlyScope(month).amount;
 const rest=$('monthly-goal-deadline').nextSibling;if(rest&&rest.nodeType===3)rest.nodeValue='. Cadastrar um alvo não cria renda. Recebimentos contam uma vez na meta geral; '+(MetaPresentation.projectsInMonthly(month)?'salário não entra na meta do mês.':'salário e projetos não entram na meta mensal.');
}
function openMonthlyGoal(month){
 const exists=Object.hasOwn(state.monthly_goals||{},month),cycle=(state.monthly_cycles||[]).find(c=>c.month===month);
 if(cycle?.closed){toast('Esta meta foi encerrada e permanece no histórico.');return;}
 if(!(state.monthly_available_months||[]).includes(month)){toast('O cadastro estará disponível no mês vigente ou no último dia do mês anterior.');return;}
 const select=$('monthly-goal-month');select.replaceChildren();
 for(const m of exists?[month]:monthlyActions(state).create){const option=node('option','',monthlyName(m));option.value=m;select.append(option);}
 select.value=month;select.disabled=exists;
 monthlyContext={action:exists?'update':'create',month,expected:exists?state.monthly_goals[month]:null,request_key:crypto.randomUUID()};
 text('monthly-goal-heading',(exists?'Ajustar':'Criar')+' meta de '+monthlyShortName(month));monthlyAmountLabel(month);
 $('monthly-goal-amount').value=exists?MetaPresentation.moneyField(state.monthly_goals[month]):'';
 text('monthly-goal-deadline',fullDate(state.deadline));$('monthly-goal-error').hidden=true;renderMonthlyGoalEffect();$('monthly-goal-dialog').showModal();
}
function renderMonthlyGoalEffect(){
 const cents=MetaPresentation.moneyCentsLoose($('monthly-goal-amount').value);
 text('monthly-goal-effect',monthlyContext?.action==='update'?'Alvo atual: '+cash(monthlyContext.expected)+'. Novo alvo: '+(cents>0?cash(cents):'informe um valor')+'. Seus ganhos permanecem iguais.':'Novo alvo: '+(cents>0?cash(cents):'a definir por você')+'. Seus ganhos permanecem iguais.');
}
function openMonthlyClose(cycle){
 monthlyContext={action:'close',month:cycle.month,expected:{target_cents:cycle.target_cents,received_cents:cycle.received_cents,pending_cents:cycle.pending_cents},request_key:crypto.randomUUID()};
 text('monthly-close-heading','Encerrar meta de '+monthlyShortName(cycle.month));
 const summary=$('monthly-close-summary');summary.replaceChildren(node('p','',monthlyName(cycle.month)),node('p','','Meta: '+cash(cycle.target_cents)),node('p','','Recebido em '+MetaPresentation.monthlyScope(cycle.month).what+': '+cash(cycle.received_cents)),node('p','','Programado no mês, separado: '+cash(cycle.pending_cents)),node('strong','',cycle.received_cents>=cycle.target_cents?'Resultado: meta atingida':'Resultado: meta não atingida'));
 $('monthly-close-error').hidden=true;$('monthly-close-dialog').showModal();
}
async function submitMonthly(event,prefix){
 event.preventDefault();const button=event.submitter,error=$(prefix+'-error');button.disabled=true;error.hidden=true;
 const payload={...monthlyContext};if(payload.action!=='close'){payload.month=$('monthly-goal-month').value;payload.amount=$('monthly-goal-amount').value;}
 try{const result=await api('/api/monthly-goal',payload);syncApply(result.state,'action');$(prefix+'-dialog').close();toast(payload.action==='close'?'Meta encerrada por você. Histórico e programado preservados.':'Meta confirmada. Seus recebimentos permanecem iguais.');}
 catch(e){error.textContent=e.message;error.hidden=false;}
 finally{button.disabled=false;}
}
function renderMonthlyClosing(){
 if(!$('monthly-actions')||!state)return;
 const actions=monthlyActions(state),controls=$('monthly-actions');controls.replaceChildren();
 for(const month of actions.create)controls.append(centralButton('Criar meta de '+monthlyShortName(month),()=>openMonthlyGoal(month),true));
 for(const month of state.monthly_available_months||[])if(month!==state.month&&Object.hasOwn(state.monthly_goals||{},month))controls.append(centralButton('Ajustar meta de '+monthlyShortName(month),()=>openMonthlyGoal(month)));
 const current=(state.monthly_cycles||[]).find(c=>c.month===state.month);
 if(current&&!current.closed){controls.append(centralButton('Ajustar meta do mês',()=>openMonthlyGoal(state.month)));if(current.can_close)controls.append(centralButton('Encerrar meta de '+monthlyShortName(current.month),()=>openMonthlyClose(current)));}
 if(current?.closed)controls.append(node('p','muted-note','Meta encerrada por você. O resumo está no histórico mensal.'));
 const box=$('month-closing');box.replaceChildren();box.hidden=currentView!=='home';if(box.hidden)return;
 box.append(node('span','eyebrow','UM MÊS DE CADA VEZ'),node('h2','','Histórico das metas mensais'));
 for(const cycle of actions.close)if(cycle.month!==state.month)box.append(centralButton('Encerrar meta de '+monthlyShortName(cycle.month),()=>openMonthlyClose(cycle),true));
 for(const cycle of [...(state.monthly_cycles||[])].reverse()){
  const detail=node('details','monthly-history'),closed=cycle.closed,values=closed||cycle;
  const label=closed?'Encerrada · '+(closed.outcome==='reached'?'atingida':'não atingida'):cycle.can_close?'Aguardando seu encerramento':cycle.month>state.month?'Planejada':'Em andamento';
  detail.append(node('summary','',monthlyName(cycle.month)+' · '+label),node('p','',(closed?'No encerramento: ':'')+cash(values.received_cents)+' recebidos de '+cash(values.target_cents)+' em '+MetaPresentation.monthlyScope(cycle.month).what+'.'),node('p','muted-note','Programado no mês: '+cash(values.pending_cents)+'. Não conta como recebido.'));
  if(closed)detail.append(node('p','muted-note','Resumo registrado em '+new Date(closed.closed_at).toLocaleString('pt-BR',{timeZone:'America/Sao_Paulo'})+'. Lançamentos continuam consultáveis nos Registros.'));
  box.append(detail);
 }
 if(!(state.monthly_cycles||[]).length)box.append(node('p','','Crie sua meta do mês para começar o acompanhamento.'));
}

// Refresh across São Paulo midnight even if the page stays open. The server
// remains authoritative; an open confirmation is never submitted automatically.
// Rei 2: com um diálogo aberto também (os dados mudam, o diálogo não); com uma ação em andamento, o ReiSync guarda o estado novo
// e aplica quando ela termina. Com /api/version, state.rei.next_expiry_at já agenda a meia-noite; este é o reforço.
let monthlyRefreshPending=false,monthlyRefreshAttempt=0;
if(typeof document!=='undefined')setInterval(()=>{
 if(typeof state==='undefined'||!state||typeof refresh!=='function')return;
 const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
 const part=k=>parts.find(p=>p.type===k).value,day=part('year')+'-'+part('month')+'-'+part('day');
 if(day===state.date||monthlyRefreshPending||Date.now()-monthlyRefreshAttempt<60000||busy)return;
 monthlyRefreshPending=true;monthlyRefreshAttempt=Date.now();refresh('expiry').catch(()=>{}).finally(()=>monthlyRefreshPending=false);
},1000);
