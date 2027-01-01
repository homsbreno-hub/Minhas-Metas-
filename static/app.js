const $ = id => document.getElementById(id);
const fmt = new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'});
const cash = n => fmt.format(n/100);
const dateLabel = s => s ? new Date(s+'T12:00:00').toLocaleDateString('pt-BR',{day:'2-digit',month:'2-digit'}) : 'A definir';
const fullDate = s => new Date(s+'T12:00:00').toLocaleDateString('pt-BR',{day:'numeric',month:'long',year:'numeric'});
const node = (tag,cls,text) => {const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;};
const goalName=c=>typeof goalLabel==='function'?goalLabel(c):cash(c),goalDay=d=>typeof generalDate==='function'?generalDate(d):fullDate(d);
let state, attached=[], busy=false, toastTimer, incomeReport=null, activeFilters=null, reportSequence=0, filterDirty=false;
function toast(text,error=false){presentToast();const n=$('toast');n.textContent=text;n.className='toast'+(error?' error':'');n.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>n.hidden=true,6500);}
async function api(path,data){
 const sending=data!==undefined;
 try{return await apiOnce(path,data);}
 catch(error){
  // Issue #58: já existe lançamento do mesmo cliente e dia. A pessoa responde e o mesmo pedido segue com a resposta e a prova da
  // pergunta (token). Se os lançamentos do dia mudarem antes da resposta (outro aparelho), o servidor refaz a pergunta.
  if(!sending||!error.question||'same_job' in data)throw error;
  let asked=error;
  for(let round=0;round<3;round++){
   const answer=await askSameJob(asked.message,asked.question);
   if(answer===null){const back=Error('Nada foi gravado.');back.cancelled=true;throw back;}
   try{return await apiOnce(path,{...data,same_job:answer!==false,same_job_entry:answer||null,same_job_token:asked.question.token});}
   catch(next){if(!next.question)throw next;asked=next;}
  }
  // Os lançamentos do dia mudaram a cada resposta (outro aparelho): nada foi gravado e o pedido não fica pendurado.
  const changed=Error('Os lançamentos desse dia mudaram enquanto você respondia. Nada foi gravado; confira os registros e tente de novo.');
  changed.status=409;changed.discard=true;throw changed;
 }
}
// Pergunta "É o mesmo trabalho?": mostra todos os lançamentos do dia, cada um com o que "Sim" faz com ele (texto do servidor).
// Devolve o id do lançamento escolhido, false ("Não": trabalho novo) ou null (Voltar ou Esc: nada é gravado).
function askSameJob(question,detail){
 return new Promise(resolve=>{
  let dialog=document.getElementById('same-job-dialog');if(dialog)dialog.remove();
  // Aviso de erro antigo (de uma recusa) não fica por cima da pergunta. O aviso com "Desfazer" da ação anterior continua: o prazo dele corre.
  const oldToast=document.getElementById('toast');if(oldToast&&!oldToast.hidden&&/\berror\b/.test(oldToast.className)){clearTimeout(toastTimer);oldToast.hidden=true;}
  // Ao voltar, o foco vai para o diálogo que continua aberto (o formulário), não para o corpo da página.
  const under=[...document.querySelectorAll('dialog[open]')].pop()||null;
  dialog=document.createElement('dialog');dialog.id='same-job-dialog';
  const box=node('div','same-job');const title=node('h2','',question);title.id='same-job-title';dialog.setAttribute('aria-labelledby','same-job-title');
  const candidates=detail.candidates?.length?detail.candidates:[detail],single=candidates.length===1;
  // O aviso (toast) pode ter ido para dentro desta pergunta enquanto ela estava aberta: volta para a página antes de ela sair.
  const finish=value=>{const toastBox=document.getElementById('toast');if(toastBox&&dialog.contains(toastBox))document.body.append(toastBox);dialog.close();dialog.remove();resolve(value);
   if(value===null&&under)setTimeout(()=>{const target=under.querySelector('button[type="submit"]:not([disabled])')||under.querySelector('input:not([type="hidden"]),select,textarea,button');target?.focus?.();},50);};
  box.append(title,node('p','muted-note',single?'O que já existe:':'O que já existe neste dia (escolha qual é o mesmo trabalho):'));
  const yesButtons=[];
  for(const row of candidates){
   const when=row.status==='received'&&row.received_on?'recebido em '+dateLabel(row.received_on):row.due_on?row.situation+', previsto para '+dateLabel(row.due_on):row.situation;
   const item=node('div','same-job-option');item.append(node('strong','',cash(row.amount_cents)+' da '+row.source+' · '+when),node('small','',(row.label?row.label+'. ':'')+(row.effect||'')));
   const yes=node('button','button primary full',single?'Sim, é o mesmo trabalho':'Sim, é este: '+cash(row.amount_cents));yes.type='button';yes.addEventListener('click',()=>finish(row.entry_id));
   item.append(yes);yesButtons.push(yes);box.append(item);
  }
  const no=node('button','button full',single?'Não, é outro trabalho':'Não, nenhum deles: é outro trabalho');no.type='button';no.addEventListener('click',()=>finish(false));
  const back=node('button','button quiet full','Voltar sem gravar');back.type='button';back.addEventListener('click',()=>finish(null));
  dialog.addEventListener('cancel',e=>{e.preventDefault();finish(null);});
  box.append(node('p','muted-note','“Não” registra um trabalho novo. “Voltar” não grava nada.'),no,back);dialog.append(box);document.body.append(dialog);dialog.showModal();yesButtons[0].focus();
 });
}
async function apiOnce(path,data){
 const sending=data!==undefined;
 const opts=sending?{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify(data)}:{};
 const uncertain='Não deu para confirmar o envio. Atualize o painel e confira o registro antes de repetir.';
 let r;
 try{r=await fetch(path,opts);}catch{throw Error(sending?uncertain:'Sem conexão com o servidor. Confira a internet e recarregue o painel.');}
 let result;
 try{result=await r.json();}catch{throw Error(sending?uncertain:'O servidor retornou uma resposta inesperada. Tente carregar o painel novamente.');}
 if(r.status===401){window.location.replace('/entrar');throw Error('Sua sessão terminou. Entre novamente com seu e-mail e sua senha.');}
 if(!r.ok){const error=Error(result.error||'Não foi possível concluir.');error.status=r.status;if(result.question)error.question=result.question;throw error;}
 // Meta do mês batida nesta escrita (#88, bloco B): o servidor decide; a tela abre quando o painel redesenhar com o estado novo.
 if(sending&&result&&result.celebrate&&typeof queueCelebration==='function')queueCelebration(result.celebrate);
 // Rei 3: frase extra da escrita (rei_extra: recorde, primeiro trabalho num local, volta depois de parado) e som curto do Confirmar.
 if(sending&&result&&(path==='/api/apply'||path==='/api/action'))reiWriteDone(path,data,result);
 return result;
}
/* Rei 3 (contrato, seções 7.3 e 9.2). rei_extra.text aparece na bolha "✓ Lançado" do cartão no chat (assistant.js) ou, quando o
 * chat não está à vista, numa linha do aviso do painel. Nunca é gravado. O som curto do Confirmar (B6) só toca com Sons ligado. */
function reiWriteDone(path,data,result){
 if(path==='/api/apply'&&typeof playConfirmSound==='function')playConfirmSound();
 const extra=result.rei_extra,id=data&&data.id!==undefined?data.id:null;
 if(!extra||typeof extra.text!=='string'||!extra.text.trim())return;
 if(typeof rememberReiExtra==='function'&&id!==null)rememberReiExtra(id,extra);
 const inChat=typeof assistantOpen!=='undefined'&&assistantOpen&&id!==null&&(state?.messages||[]).some(m=>m.proposal&&String(m.proposal.id)===String(id));
 if(inChat)return;
 // O aviso do painel (centralNotice) é escrito logo depois desta resposta: a linha entra em seguida, sem apagar o Desfazer.
 setTimeout(()=>{const box=$('toast');if(!box)return;box.querySelector('.toast-extra')?.remove();box.append(node('small','toast-extra',extra.text.trim()));if(box.hidden){box.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>box.hidden=true,6500);}},0);
}
function text(id,value){$(id).textContent=value;}

function moneyText(id,value){
 const element=$(id),previous=Number(element.dataset.cents);if(element.dataset.cents===String(value))return;element.dataset.cents=String(value);
 if(!Number.isFinite(previous)||prefersReducedMotion()){element.textContent=cash(value);return;}
 if(element.moneyFrame)cancelAnimationFrame(element.moneyFrame);const start=performance.now();
 const tick=now=>{const progress=Math.min(1,(now-start)/240);element.textContent=cash(Math.round(previous+(value-previous)*(1-Math.pow(1-progress,3))));if(progress<1)element.moneyFrame=requestAnimationFrame(tick);};element.moneyFrame=requestAnimationFrame(tick);
}
function percentage(n,d){return MetaPresentation.percentage(n,d);}
function bars(receivedId,pendingId,received,pending,target){const r=percentage(received,target);$(receivedId).style.width=r+'%';$(pendingId).style.width=Math.min(100-r,percentage(pending,target))+'%';}
// Rei 2 (3.15.0): todo estado novo passa por ReiSync (rei-sync.js): descarta o mais velho, espera a ação em andamento, redesenha
// por updateEverywhere, desenha o selo e avisa as outras abas. Sem o arquivo (falha ao carregar ou testes sem ele), o caminho de antes.
function syncApply(next,origin='action'){if(typeof ReiSync!=='undefined')return ReiSync.apply(next,origin);if(!next)return 'ignored';state={...(state||{}),...next};delete state.__optimistic;updateEverywhere();return 'applied';}
function syncRestore(snapshot){if(typeof ReiSync!=='undefined')return ReiSync.restore(snapshot);state=snapshot;updateEverywhere();return 'applied';}
function syncFlush(){if(typeof ReiSync!=='undefined')ReiSync.flush();}
// origin: quem pediu a releitura (ReiSync.ORIGINS). 'action' depois de uma escrita desta aba; 'poll', 'broadcast' e 'expiry' quando
// a mudança veio de fora (sem frase de recebimento nem comemoração nesta aba).
async function refresh(origin='action'){const epoch=centralEpoch;const next=await api('/api/state');
 // Servidor sem generated_at: a leitura que começou antes de uma ação desta aba não sobrescreve o resultado dela (regra de antes).
 if(!next.generated_at&&(centralBusy||epoch!==centralEpoch))return;
 syncApply(next,origin);if(!activeFilters){setDefaultFilters();activeFilters=readFilters();await loadReport(activeFilters);}if($('global-state-error'))$('global-state-error').hidden=true;}
function render(){
 const view=MetaPresentation.metrics(state);
 text('greeting','Vamos juntos, '+state.owner+'.');text('brand-owner',state.owner+'!');text('today',new Date(state.date+'T12:00:00').toLocaleDateString('pt-BR',{weekday:'long',day:'numeric',month:'long'}));
 text('goal-start-label',fullDate(state.goal_start));text('goal-end-label',fullDate(state.deadline));text('goal-end-note','Prazo para alcançar '+goalName(state.goal_cents));text('year-title',goalName(state.goal_cents)+' até '+goalDay(state.deadline));text('year-target','de '+cash(state.goal_cents));text('year-pace-label','Ritmo necessário até '+dateLabel(state.deadline));text('footer-goal',goalName(state.goal_cents)+' até '+goalDay(state.deadline));if($('evolution-title'))text('evolution-title','Sua evolução até '+dateLabel(state.deadline));text('goal-start-note',state.goal_start_estimated?'Início de referência · data aproximada':'Meta iniciada em '+dateLabel(state.goal_start)+' · confirmado por você');
 const daysLeft=MetaPresentation.inclusiveDays(state.deadline,state.date);text('goal-countdown',daysLeft+' '+(daysLeft===1?'dia restante':'dias restantes'));
 text('goal-countdown-note',state.date>state.deadline?'Prazo encerrado':state.date===state.deadline?'Hoje é o último dia da meta':'para concluir sua meta até '+dateLabel(state.deadline));
 moneyText('cash',state.received_cents);text('monthly-gap',state.monthly_gap_cents===null?'A definir':cash(state.monthly_gap_cents));moneyText('year-gap',state.gap_cents);
 text('cash-caption','Entradas recebidas desde '+dateLabel(state.goal_start));
 const month=new Date(state.date+'T12:00:00').toLocaleDateString('pt-BR',{month:'long'});text('monthly-title',MetaPresentation.monthlyScope(state.month).title+' · '+month);moneyText('monthly-mapped',state.monthly_received_cents+state.monthly_pending_cents);text('monthly-target',state.monthly_target_cents?'de '+cash(state.monthly_target_cents)+' até '+dateLabel(state.month_end):'Meta ainda não definida');
 text('monthly-percent',state.monthly_target_cents?view.monthPercent.toFixed(1).replace('.',',')+'% cobertos':'Sem meta');
 moneyText('month-cash',state.monthly_received_cents);moneyText('month-pending',state.monthly_pending_cents);bars('month-received-bar','month-pending-bar',state.monthly_received_cents,state.monthly_pending_cents,state.monthly_target_cents);
 text('monthly-pace',state.monthly_gap_cents===null?'Defina o próximo objetivo para acompanhar o ritmo.':state.monthly_gap_cents===0?'Meta coberta pelos recebimentos e valores programados. Confira os pagamentos pendentes.':cash(view.monthPaceCents)+' por dia em novas receitas até '+dateLabel(state.month_end)+', considerando os valores a receber.');
 moneyText('year-mapped',state.mapped_cents);text('year-percent',view.goalPercent.toFixed(1).replace('.',',')+'% cobertos');bars('year-received-bar','year-pending-bar',state.received_cents,state.pending_cents,state.goal_cents);
 $('month-track').setAttribute('aria-label','Meta mensal: '+cash(state.monthly_received_cents)+' recebidos e '+cash(state.monthly_pending_cents)+' programados.');$('year-track').setAttribute('aria-label','Meta geral de '+goalName(state.goal_cents)+': '+cash(state.received_cents)+' recebidos e '+cash(state.pending_cents)+' programados.');
 const details=$('year-details');details.replaceChildren();addLine(details,'Dinheiro já recebido',cash(state.received_cents),null,{key:'received',label:'Recebido',icon:'✓'});for(const r of state.ledger.filter(r=>['pending','scheduled'].includes(r.status)&&r.due_on&&r.due_on>=state.goal_start&&r.due_on<=state.deadline)){const line=addLine(details,r.source+' · até '+dateLabel(r.due_on),cash(r.amount_cents),null,MetaPresentation.status(r,state.date));if(r.source.toLowerCase().includes('felhen')){const actions=node('div','composition-actions');actions.append(centralButton('Confirmar recebimento',()=>openReceiptConfirmation(r)),centralButton(r.notes?'Ver notas':'Adicionar notas',()=>openEntryNotes(r)));line.append(actions);}}
 text('year-pace',cash(view.goalPaceCents)+' / dia');text('days-left','Ritmo considerando hoje e os valores programados');text('felhen-total',cash(state.ledger.filter(r=>MetaPresentation.isFixedIncome(r.source)&&['pending','scheduled'].includes(r.status)).reduce((n,r)=>n+r.amount_cents,0)));simulate();renderDue();renderShift();renderPlaces();renderMessages();
 const agentStatus={connected:'Agente conectado · memória das metas',ready:'Agente pronto · envie sua mensagem',error:'Conexão interrompida · tente novamente',offline:'Responde na hora'};
 text('chat-status',!state.ai_available?agentStatus.offline:agentStatus[state.ai_status]||agentStatus.ready);
 if(!$('job-date').value)$('job-date').value=state.date;renderExperience();
}
function statusBadge(presentation){const badge=node('span','pill status-chip status-'+presentation.key);badge.dataset.status=presentation.key;const icon=node('span','status-icon',presentation.icon);icon.setAttribute('aria-hidden','true');badge.append(icon,node('span','',presentation.label));return badge;}
function addLine(parent,label,value,note,presentation){const row=node('div','data-line');const left=node('span','',label);if(note)left.append(node('small','',note));if(presentation){row.dataset.status=presentation.key;left.append(statusBadge(presentation));}row.append(left,node('b','',value));parent.append(row);return row;}
function simulate(){if(typeof simulateProduct==='function')simulateProduct();}
const directRequestKeys=new Map();
async function directAction(payload){if(centralBusy)throw Error('Aguarde a confirmação em andamento.');const before=centralSnapshot();centralBusy=true;centralEpoch++;try{const signature=JSON.stringify(payload);if(!directRequestKeys.has(signature))directRequestKeys.set(signature,crypto.randomUUID());const {id}=await api('/api/propose',{...payload,request_key:directRequestKeys.get(signature)});let result;try{result=await api('/api/apply',{id,revision:0});}catch(error){
 // Voltar (ou Esc) na pergunta "É o mesmo trabalho?": a proposta criada é descartada e não vira um cartão em Esperando você.
 if(error.cancelled||error.discard){directRequestKeys.delete(signature);try{await apiOnce('/api/discard',{id});}catch{}}throw error;}centralBusy=false;syncApply(result.state,'action');centralNotice(result.message,result,before);directRequestKeys.delete(signature);}finally{centralBusy=false;syncFlush();}}
function renderDue(){renderCentral();}
function renderLedger(rows){if(typeof renderCompactRecords==='function')renderCompactRecords(rows);}

function syncCompanyOptions(){const select=$('filter-source'),selected=select.value;const names=[...new Set([...state.ledger.map(r=>r.source),...state.workplaces.map(p=>p.name)])].sort((a,b)=>a.localeCompare(b,'pt-BR'));select.replaceChildren();const all=node('option','','Todas as empresas');all.value='';select.append(all);for(const name of names){const option=node('option','',name);option.value=name;select.append(option);}if(names.includes(selected))select.value=selected;}
function setDefaultFilters(){if($('filter-month'))$('filter-month').value='';$('filter-source').value='';$('filter-category').value='';$('filter-basis').value='payment';$('filter-from').value=state.goal_start;$('filter-to').value=state.deadline;$('filter-undated').checked=true;filterDirty=false;}
function readFilters(){return {source:$('filter-source').value,income_category:$('filter-category').value,basis:$('filter-basis').value,from:$('filter-from').value,to:$('filter-to').value,include_undated:$('filter-undated').checked};}
async function loadReport(filters){const sequence=++reportSequence;const button=$('apply-filters');button.disabled=true;$('report-error').hidden=true;text('filter-caption','Consultando seus lançamentos…');try{const result=MetaPresentation.report(state,filters);if(sequence!==reportSequence)return;incomeReport=result;activeFilters=result.filters;filterDirty=false;renderReport();}catch(error){if(sequence!==reportSequence)return;$('report-error').hidden=false;text('report-error',error.message);text('filter-caption',incomeReport?'Os resultados anteriores permanecem abaixo. Ajuste os filtros para tentar novamente.':'Não foi possível carregar a consulta.');throw error;}finally{if(sequence===reportSequence)button.disabled=false;}}
// Registros fica só com a lista (issue #29): os totais por empresa e período estão em "Meus trabalhos e ganhos" (earnings.js).
function renderReport(){const report=incomeReport,f=report.filters;text('filter-caption',(f.income_category?{salary:'Salário',project:'Projetos',freelance:'Freelances'}[f.income_category]:'Todos os tipos')+' · '+(f.source||'Todas as empresas')+' · '+(f.basis==='work'?'Data do trabalho':'Recebimento / previsão')+' · '+dateLabel(f.from)+' a '+dateLabel(f.to));
 // Sem dia exato, o lançamento entra pelo mês dele; sem mês nenhum, não entra em período nenhum (regra do dono, #59).
 const note=$('undated-note'),parts=MetaPresentation.reportNotes(report,cash);note.hidden=!parts.length;note.textContent=parts.join(' ');
 renderLedger(report.rows);
}
$('income-filter-form').addEventListener('submit',async event=>{event.preventDefault();await loadReport(readFilters()).catch(()=>{});});
$('income-filter-form').addEventListener('change',event=>{if(['filter-from','filter-to','filter-basis'].includes(event.target.id))$('filter-undated').checked=false;filterDirty=true;text('filter-caption','Filtros alterados. Clique em Aplicar filtros para atualizar.');$('report-error').hidden=true;});
$('reset-filters').addEventListener('click',async()=>{setDefaultFilters();await loadReport(readFilters()).catch(()=>{});});
$('filter-this-month').addEventListener('click',async()=>{$('filter-from').value=state.month+'-01';$('filter-to').value=state.month_end;$('filter-undated').checked=$('filter-basis').value==='payment';await loadReport(readFilters()).catch(()=>{});});
$('edit-goal-start').addEventListener('click',()=>{$('goal-start-input').value=state.goal_start;$('goal-start-input').max=state.date;$('goal-start-estimated').checked=state.goal_start_estimated;$('goal-start-dialog').showModal();});
$('goal-start-form').addEventListener('submit',async event=>{event.preventDefault();const button=event.submitter;button.disabled=true;try{await api('/api/goal-start',{date:$('goal-start-input').value,estimated:$('goal-start-estimated').checked});activeFilters=null;await refresh();$('goal-start-dialog').close();toast('Início da meta atualizado. Seus lançamentos foram preservados.');}catch(error){toast(error.message,true);}finally{button.disabled=false;}});
// O cartão do turno é o de work.js (renderLiveShift), também antes de ele se iniciar: este, antigo, chamava o valor fixo de estimativa.
function renderShift(){if(typeof renderLiveShift==='function')renderLiveShift();}
// Clientes agrupados por tipo, cada um com a forma de pagamento e o botão para alterá-la.
function renderClientList(){
 // Revisão 5 (tela-r2-02): o foco num botão da lista ([Editar], [Remover], "Alterar forma de pagamento") volta ao mesmo botão
 // da linha redesenhada, pelo aria-label; o foco dentro de um painel aberto do salário é o de restoreSalaryState.
 const list=$('places'),open=salaryOpenState(list),active=document.activeElement;
 const focusLabel=active&&list.contains(active)&&!active.closest('.salary-edit,.inline-confirm')?active.getAttribute('aria-label'):null;
 list.replaceChildren();
 for(const [category,title] of [['freelance','Freelance'],['project','Projeto']]){
  const group=state.workplaces.filter(p=>MetaPresentation.clientCategory(p)===category);if(!group.length)continue;
  list.append(node('h4','client-group-title',title));
  for(const place of group){
   const value=place.mode==='hourly'?cash(place.amount_cents)+'/h':place.amount_cents?cash(place.amount_cents)+(category==='project'?'/entrega':' · valor fixo'):(category==='project'?'Valor por entrega a combinar':'Valor fixo a combinar');
   const row=addLine(list,place.name,value,place.commission_divisor?'Comissão extraída das comandas fechadas':null);row.classList.add('client-row');row.dataset.clientId=place.id;
   const edit=node('button','button client-edit','Alterar forma de pagamento');edit.type='button';edit.setAttribute('aria-label','Alterar forma de pagamento de '+place.name);edit.addEventListener('click',()=>openClientDialog({place}));const actions=node('div','client-actions');actions.append(edit);row.append(actions);
  }
 }
 renderSalarySources(list);restoreSalaryState(list,open);
 if(focusLabel&&!list.contains(document.activeElement))[...list.querySelectorAll('button[aria-label]')].find(button=>button.getAttribute('aria-label')===focusLabel)?.focus();
 if(!state.workplaces.length&&!(state.salary_sources||[]).length)list.append(node('p','muted-note','Nenhum cliente cadastrado. Toque em “Novo cliente” e diga como ele paga.'));
}
/* Rei 3 (D3): salários que o Rei guarda (state.salary_sources, só os ativos): valor e dia viram botões ao lançar salário dessa
 * empresa. [Editar] muda valor e dia (o anterior fica no histórico do servidor); [Remover] pede confirmação e só marca como
 * removido. Nenhum lançamento muda. Rota POST /api/salary-source. */
function salaryLine(item){return (item.amount_cents>0?cash(item.amount_cents)+' por mês':'Valor varia a cada mês')+' · '+(Number.isInteger(item.pay_day)?'costuma cair no dia '+item.pay_day:'dia do pagamento varia');}
// Depois de salvar ou remover, a lista é redesenhada: o foco volta ao [Editar] da mesma linha, ou, sem ela, ao [Remover] do
// salário seguinte (ou do anterior) e, por último, ao título da seção (revisão 3: tela-salario-foco-vai-para-body).
function focusSalary(key,index){
 const rows=[...document.querySelectorAll('#places .salary-row')];
 let target=key?rows.find(row=>row.dataset.salaryKey===key)?.querySelector('.client-edit'):null;
 if(!target){const removes=rows.map(row=>row.querySelectorAll('.client-edit')[1]).filter(Boolean);target=removes[Math.min(index||0,removes.length-1)]||null;}
 if(!target){target=$('places').closest('section')?.querySelector('h3')||null;if(target)target.tabIndex=-1;}
 target?.focus();
}
async function salaryAction(body){
 try{const result=await api('/api/salary-source',{...body,request_key:crypto.randomUUID()});if(result&&result.state)syncApply(result.state,'action');else await refresh();return true;}
 catch(error){toast(error.message,true);return false;}
}
/* Revisão 4 (tela-salario-form-some-no-redesenho): cada estado novo aplicado (outro aparelho, vencimento, horários dos pagamentos
 * do dia) redesenha a lista. O [Editar] ou o [Remover] aberto volta aberto, com o que a pessoa digitou e o foco no mesmo campo.
 * O que está sendo salvo (data-saving) não volta: o resultado do servidor é que vale. */
/* Revisão 5 (tempo-r2-01, tela-r2-01): com painéis abertos em mais de um salário, todos voltam abertos, cada um com o que foi
 * digitado; o foco volta só ao campo do painel que o tinha, depois de reabrir todos. */
function salaryOpenState(list){
 const panels=[...list.querySelectorAll('.salary-row .salary-edit:not([data-saving]), .salary-row .inline-confirm:not([data-saving])')];if(!panels.length)return null;
 const active=document.activeElement;
 return panels.map(panel=>{const row=panel.closest('.salary-row'),controls=[...panel.querySelectorAll('input,button')];
  return {key:row.dataset.salaryKey,kind:panel.classList.contains('salary-edit')?'edit':'remove',values:[...panel.querySelectorAll('input')].map(input=>input.value),
   focus:panel.contains(active)?controls.indexOf(active):null};});
}
function restoreSalaryState(list,open){
 if(!open)return;let focused=null;
 for(const item of open){
  const row=[...list.querySelectorAll('.salary-row')].find(line=>line.dataset.salaryKey===item.key);if(!row||!row._salaryOpen)continue;
  const panel=row._salaryOpen[item.kind](false);if(!panel)continue;
  [...panel.querySelectorAll('input')].forEach((input,i)=>{if(i<item.values.length)input.value=item.values[i];});
  if(item.focus!==null&&item.focus>=0)focused=[...panel.querySelectorAll('input,button')][item.focus]||null;
 }
 focused?.focus();
}
function renderSalarySources(list){
 const items=(Array.isArray(state.salary_sources)?state.salary_sources:[]).filter(item=>item&&typeof item.key==='string'&&typeof item.name==='string');if(!items.length)return;
 list.append(node('h4','client-group-title','Salário'));
 for(const item of items){
  const row=addLine(list,item.name,'',salaryLine(item));row.classList.add('client-row','salary-row');row.dataset.salaryKey=item.key;row.querySelector('b')?.remove();
  const actions=node('div','client-actions');
  const edit=node('button','button client-edit','Editar');edit.type='button';edit.setAttribute('aria-label','Editar salário de '+item.name);
  const remove=node('button','button client-edit','Remover');remove.type='button';remove.setAttribute('aria-label','Remover salário de '+item.name);
  const openEdit=(focus=true)=>{
   if(row.querySelector('.salary-edit'))return null;row.querySelector('.inline-confirm')?.remove();
   const form=node('form','salary-edit'),amount=MetaPresentation.moneyInput(centralField(form,'Valor do mês (R$); vazio = varia','text',item.amount_cents>0?MetaPresentation.moneyField(item.amount_cents):'')),day=centralField(form,'Dia do pagamento (1 a 31); vazio = varia','number',Number.isInteger(item.pay_day)?String(item.pay_day):'');
   day.min='1';day.max='31';day.step='1';
   const save=node('button','button primary','Salvar salário');save.type='submit';const back=node('button','button','Voltar');back.type='button';back.addEventListener('click',()=>{form.remove();edit.focus();});
   form.append(save,back);form.addEventListener('submit',async event=>{event.preventDefault();save.disabled=true;form.dataset.saving='1';
    const ok=await salaryAction({action:'edit',key:item.key,amount:amount.value.trim()||'0',pay_day:day.value===''?null:Number(day.value)});
    if(ok){toast('Salário de '+item.name+' atualizado. Os lançamentos continuam iguais.');focusSalary(item.key);}else{save.disabled=false;delete form.dataset.saving;}});
   row.append(form);if(focus)amount.focus();return form;
  };
  edit.addEventListener('click',()=>openEdit());
  const openRemove=(focus=true)=>{
   if(row.querySelector('.inline-confirm'))return null;row.querySelector('.salary-edit')?.remove();
   const confirm=node('div','inline-confirm cancel-confirm');confirm.setAttribute('role','group');confirm.setAttribute('aria-label','Remover salário de '+item.name);
   const yes=node('button','button danger','Remover salário');yes.type='button';const no=node('button','button','Manter');no.type='button';
   yes.addEventListener('click',async()=>{yes.disabled=true;confirm.dataset.saving='1';const index=[...document.querySelectorAll('#places .salary-row')].indexOf(row);
    if(await salaryAction({action:'remove',key:item.key})){toast('Salário de '+item.name+' removido. Os lançamentos continuam iguais.');focusSalary(null,index);}else{yes.disabled=false;delete confirm.dataset.saving;}});
   no.addEventListener('click',()=>{confirm.remove();remove.focus();});
   confirm.append(node('span','','O Rei deixa de sugerir valor e dia do salário de '+item.name+'. Nenhum lançamento muda.'),yes,no);row.append(confirm);if(focus)no.focus();return confirm;
  };
  remove.addEventListener('click',()=>openRemove());row._salaryOpen={edit:openEdit,remove:openRemove};
  actions.append(edit,remove);row.append(actions);
 }
}
// Contador: só os clientes que usam o contador (freelance e projeto por hora), separados por tipo. Nada vem escolhido.
function fillShiftPlaces(){
 const select=$('shift-place'),selected=select.value;select.replaceChildren();
 const empty=node('option','','Escolha o trabalho');empty.value='';select.append(empty);
 for(const [category,title] of [['freelance','Freelance'],['project','Projeto por hora']]){
  const group=state.workplaces.filter(p=>MetaPresentation.clientCategory(p)===category&&MetaPresentation.usesCounter(p));if(!group.length)continue;
  const optgroup=document.createElement('optgroup');optgroup.label=title;
  for(const place of group){const option=node('option','',place.name);option.value=place.id;optgroup.append(option);}
  select.append(optgroup);
 }
 select.value=state.workplaces.some(p=>p.id===selected&&MetaPresentation.usesCounter(p))?selected:'';
}
function renderPlaces(){renderClientList();fillShiftPlaces();const upcoming=$('upcoming-jobs');upcoming.replaceChildren();const jobs=state.ledger.filter(r=>['pending','scheduled'].includes(r.status)&&r.work_on&&r.work_on>=state.date&&!state.schedule.some(j=>j.entry_id===r.id&&!['cancelled','worked'].includes(j.state))).sort((a,b)=>a.work_on.localeCompare(b.work_on));for(const job of jobs){addLine(upcoming,dateLabel(job.work_on)+' · '+job.source,cash(job.amount_cents),job.label+' · pagamento previsto: '+dateLabel(job.due_on),MetaPresentation.status(job,state.date));}if(!jobs.length)upcoming.append(node('div','muted-note','Cadastre o local, a data do trabalho, o valor e a data prevista do recebimento.'));const schedule=$('schedule');schedule.replaceChildren();for(const job of state.schedule.filter(j=>MetaPresentation.agendaListed(j,state.date))){const presentation=MetaPresentation.scheduleStatus(job,state);const row=node('div','data-line schedule-row');row.dataset.status=presentation.key;const label=node('div');label.append(node('b','',dateLabel(job.date)+' · '+job.place),node('small','',job.time_note));row.append(label,statusBadge(presentation));row.append(scheduleControls(job));schedule.append(row);}}
function renderMessages(){if(typeof renderStructuredMessages==='function')renderStructuredMessages();}
function renderProposal(...args){return typeof renderStructuredProposal==='function'?renderStructuredProposal(...args):node('div','proposal');}
function updateShiftPlace(){
 const place=state.workplaces.find(p=>p.id===$('shift-place').value),fixed=place?.mode==='fixed'&&MetaPresentation.clientCategory(place)==='freelance';
 $('fixed-amount-field').hidden=!fixed;if(fixed)$('shift-fixed').value=place.amount_cents?MetaPresentation.moneyField(place.amount_cents):'';
 if($('shift-pay-line'))text('shift-pay-line',place?(MetaPresentation.clientCategory(place)==='project'?'Projeto · ':'Freelance · ')+MetaPresentation.clientPayLabel(place):'Escolha o trabalho para ver como ele paga.');
 // A regra da comissão só aparece para o cliente que tem comissão cadastrada.
 text('shift-rule',!place?'O contador usa a forma de pagamento cadastrada do trabalho escolhido.':place.commission_divisor?place.name+': '+cash(place.amount_cents)+'/h + total com serviço '+MetaPresentation.commissionFormula(state.active_shift?.commission_divisor??MetaPresentation.commissionDivisor(place,$("shift-date").value||state.date))+'.':place.mode==='hourly'?'A estimativa vai somar '+cash(place.amount_cents)+' por hora trabalhada.':'Valor fixo: trabalho de valor fixo não tem turno e fica aguardando o recebimento.');
}
function updateJobCategory(){
 const category=$('job-category').value,freelance=category==='freelance';
 $('job-source').placeholder=freelance?'Ex.: estabelecimento do freelance':category==='salary'?'Empresa pagadora':'Cliente ou nome do projeto';
 text('job-heading',{freelance:'Novo freelance',salary:'Incluir salário',project:'Incluir projeto'}[category]);
 text('job-work-label',freelance?'Data do trabalho':category==='salary'?'Data de referência (opcional)':'Data do projeto (opcional)');$('job-work-date').required=freelance;
 // Projeto conta na meta do mês a partir de jan/2027 (#91), pelo mês da data informada (a do recebimento ou a prevista).
 // Salário nunca conta na meta do mês; desde jan/2027 a nota não fala mais em "meta mensal de freelance".
 const newScope=MetaPresentation.projectsInMonthly($('job-date').value||state.date),projectCounts=category==='project'&&newScope;
 text('job-category-note',freelance?'Freelance entra na meta mensal pela data do recebimento e na meta geral. Programado fica separado do recebido.':projectCounts?'Este projeto entra na meta do mês pela data do recebimento e na meta geral. Programado fica separado do recebido.':'Este '+(category==='salary'?'salário':'projeto')+' entra apenas na meta geral, dentro do prazo. '+(newScope?'Não entra na meta do mês.':'Não entra na meta mensal de freelance.'));
}
// Lançamento manual de freelance e projeto (issue #34): o cliente vem da lista; cliente por hora informa as horas e vê a conta;
// valor fixo já vem preenchido; cliente novo (ou antigo, sem forma de pagamento) diz como paga e é cadastrado junto.
let jobByValue=false;
const nameKey=name=>String(name||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().split(/\s+/).filter(Boolean).join(' ');
function fillJobClients(category){
 const select=$('job-client');select.replaceChildren();const empty=node('option','','Escolha o cliente');empty.value='';select.append(empty);
 const registered=state.workplaces.filter(p=>MetaPresentation.clientCategory(p)===category),known=new Set(state.workplaces.map(p=>nameKey(p.name)));
 const legacy=[...new Map(state.ledger.filter(r=>r.status!=='cancelled'&&MetaPresentation.incomeCategory(r)===category&&!known.has(nameKey(r.source))).map(r=>[nameKey(r.source),r.source])).values()];
 for(const [title,items,value] of [['Cadastrados',registered,p=>'id:'+p.id],['Sem forma de pagamento cadastrada',legacy,name=>'old:'+name]]){
  if(!items.length)continue;const group=document.createElement('optgroup');group.label=title;
  for(const item of items){const option=node('option','',item.name||item);option.value=value(item);group.append(option);}select.append(group);
 }
 const fresh=node('option','','+ Cliente novo');fresh.value='new';select.append(fresh);select.value='';
}
function jobClient(){const value=$('job-client').value;return value.startsWith('id:')?{place:state.workplaces.find(p=>p.id===value.slice(3))}:value.startsWith('old:')?{legacy:value.slice(4)}:value==='new'?{fresh:true}:{};}
// "+ Cliente novo" com o nome de um cadastro (sem diferença de maiúsculas e acentos): o cadastro já existe e tem a forma de pagamento dele.
function freshNameClash(choice){const key=choice.fresh?nameKey($('job-source').value):'';return key?state.workplaces.find(p=>nameKey(p.name)===key)||null:null;}
// "Como paga?" aparece para todo cliente (issue #45); no cadastrado vem marcada a forma do cadastro.
function jobMode(choice){return choice.place||choice.legacy||choice.fresh?radioValue('job-mode')||(choice.place?choice.place.mode:''):'';}
// Cliente cadastrado com outra forma ou outro valor da hora escolhido: o cadastro muda dali em diante, sem reescrever lançamentos antigos.
function jobClientChange(choice){
 const place=choice.place,mode=jobMode(choice);if(!place||!mode)return null;
 if(mode==='hourly')return mode!==place.mode||MetaPresentation.moneyCents($('job-rate').value)!==place.amount_cents?{mode,amount:$('job-rate').value}:null;
 return mode!==place.mode?{mode,amount:$('job-varies').checked?'0':$('job-rate').value}:null;
}
function jobRate(choice){return choice.place&&!jobClientChange(choice)?choice.place.amount_cents:MetaPresentation.moneyCents($('job-rate').value);}
// Ao escolher o cliente ou trocar a forma: o valor da hora do cadastro vem preenchido quando a forma é a dele.
function prefillJobTerms(){const choice=jobClient(),place=choice.place;if(!place)return;$('job-varies').checked=false;$('job-rate').value=jobMode(choice)===place.mode&&place.mode==='hourly'&&place.amount_cents?MetaPresentation.moneyField(place.amount_cents):'';}
// A troca da forma vai no próprio lançamento (workplace_change) e o servidor grava os dois numa transação só (issue #45): recusado o
// lançamento, a forma do cliente fica como estava.
const termsChange=(place,change)=>change?{workplace_change:{id:place.id,...change,expected:{mode:place.mode,amount_cents:place.amount_cents}}}:{};
// Cliente com comissão (RT166): horas × valor da hora deixariam a comissão de fora. O lançamento manual vai em reais.
function jobCommission(choice){return !!(choice.place&&choice.place.commission_divisor);}
function updateJobClient(){
 const category=$('job-category').value,client=category!=='salary',choice=client?jobClient():{},mode=client?jobMode(choice):'',asks=client&&!!(choice.fresh||choice.legacy||choice.place),commission=jobCommission(choice);
 // Os termos do cliente são pedidos no cliente novo ou sem cadastro, e no cadastrado quando a forma escolhida é outra.
 const terms=!!(choice.fresh||choice.legacy)||!!(choice.place&&mode&&mode!==choice.place.mode),change=client?jobClientChange(choice):null;
 $('job-client-field').hidden=!client;$('job-client').required=client;
 const typed=!client||!!choice.fresh;$('job-source-field').hidden=!typed;$('job-source').required=typed;text('job-source-label',client?'Nome do cliente':'Origem');
 $('job-new-client').hidden=!asks;$('job-varies-field').hidden=!asks||!terms||mode!=='fixed';$('job-rate-field').hidden=!asks||!mode||(mode==='fixed'&&(!terms||$('job-varies').checked));$('job-rate').required=!$('job-rate-field').hidden;
 text('job-rate-label',mode==='hourly'?'Valor da hora (R$)':'Valor combinado por '+(category==='project'?'entrega':'trabalho')+' (R$)');
 const clash=client?freshNameClash(choice):null,clashText=clash?'“'+clash.name+'” já está cadastrado'+(MetaPresentation.clientCategory(clash)===category?' ('+MetaPresentation.clientPayLabel(clash)+'). Escolha-o na lista de clientes.':' como '+(MetaPresentation.clientCategory(clash)==='project'?'projeto':'freelance')+'. Cada nome tem um tipo só; use outro nome.'):'';
 $('job-source').setCustomValidity(clashText);
 const pay=$('job-client-pay');pay.hidden=!client||!(choice.place||choice.legacy||clash);pay.textContent=clash?clashText:choice.place?MetaPresentation.clientPayLabel(choice.place)+(commission?'. Paga comissão: informe o valor em reais, com a comissão.':'')+(change?'. Isso muda a forma de pagamento de '+choice.place.name+' daqui em diante: este lançamento e os próximos seguem a nova forma. Lançamentos antigos não mudam.':''):choice.legacy?'Ainda sem forma de pagamento: diga como ele paga e o cadastro é feito junto.':'';
 const hourly=client&&mode==='hourly'&&!jobByValue&&!commission;
 $('job-value-field').hidden=hourly;$('job-value').required=!hourly;$('job-hours-field').hidden=!hourly;$('job-hours').required=hourly;
 $('job-hours-toggle').hidden=!(client&&mode==='hourly'&&!commission);text('job-hours-toggle',jobByValue?'Informar as horas trabalhadas':'Informar o valor em reais');
 const delivery=category==='project'&&mode!=='hourly';text('job-label-text',delivery?'Entrega':'Descrição');$('job-label').placeholder=delivery?'Ex.: etapa 1 do site':category==='project'?'Ex.: horas de suporte':category==='salary'?'Ex.: salário de dezembro':'Ex.: evento de sábado';
 // Duração (issue #29): com as horas de um cliente por hora, as horas já são a duração; o campo some para não pedir duas vezes.
 // Salário não é trabalho com tempo: fica fora do tempo e da média por hora, então a duração não é pedida.
 $('job-duration-field').hidden=hourly||!client;
 previewJobHours();suggestJobDate();
}
// Acordo do cliente (issue #29): o prazo habitual sugere a data prevista a partir do dia do trabalho e as observações aparecem.
// A sugestão só preenche o campo enquanto a pessoa não mudou a data; ela confere e salva. Nada muda no que já foi lançado.
function suggestJobDate(){
 const line=$('job-agreement'),date=$('job-date'),place=$('job-category').value==='salary'?null:jobClient().place||null;
 const days=Number.isInteger(place?.payment_days)?place.payment_days:null,notes=String(place?.agreement_notes||'').trim(),waits=$('job-status').value!=='payment',parts=[];
 if(date.dataset.suggested==='true'&&date.dataset.userEdited!=='true'&&(!waits||days===null)){date.value=state.date;date.dataset.suggested='false';}
 if(days!==null){
  const suggested=waits&&date.dataset.userEdited!=='true'?MetaPresentation.agreementDueDate($('job-work-date').value||state.date,days):null;
  if(suggested){date.value=suggested;date.dataset.suggested='true';}
  parts.push(MetaPresentation.agreementLabel(days)+(suggested?'. Data prevista sugerida: '+dateLabel(suggested)+'; confira antes de salvar.':'.'));
 }
 if(notes)parts.push('Observações: '+notes);
 line.hidden=!parts.length;line.textContent=parts.length?'Acordo: '+parts.join(' '):'';
 updateJobCategory();  // a data prevista pode ter mudado pelo código (sem evento 'change'): a nota da meta do mês acompanha (#91)
}
function jobDetails(){
 const service=$('job-service').value.trim(),duration=$('job-duration-field').hidden?'':$('job-duration').value.trim();
 if(duration&&MetaPresentation.hoursMinutes(duration)===null)throw Error('Confira a duração: use 3:30 ou 3,5, de 1 minuto a 24 horas.');
 return {...(service?{service}:{}),...(duration?{duration}:{})};
}
function previewJobHours(){
 const box=$('job-hours-preview');box.hidden=$('job-hours-field').hidden;if(box.hidden)return;
 const raw=$('job-hours').value.trim(),minutes=MetaPresentation.hoursMinutes(raw),rate=jobRate(jobClient());
 box.textContent=!raw?'Escreva as horas como 3:30 ou 3,5.':minutes===null?'Confira as horas: use 3:30 ou 3,5, de 1 minuto a 24 horas.':!(rate>0)?'Informe o valor da hora para ver a conta.':MetaPresentation.hoursLabel(minutes)+' × '+cash(rate)+' = '+cash(MetaPresentation.hourlyCents(minutes,rate));
}
function openJob(category='freelance'){
 if(typeof category!=='string')category='freelance';$('job-form').reset();jobByValue=false;$('job-category').dataset.userEdited='false';$('job-work-date').dataset.userEdited='false';$('job-date').dataset.userEdited='false';$('job-date').dataset.suggested='false';$('job-category').value=category;updateJobCategory();
 const services=[...new Set(state.ledger.map(r=>r.service).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'pt-BR'));$('job-service-options').replaceChildren(...services.map(name=>{const option=node('option');option.value=name;return option;}));
 $('job-status').value='scheduled';text('job-date-label','Data prevista do pagamento');$('job-date').value=state.date;$('job-work-date').value=category==='freelance'?state.date:'';
 if(category==='salary')$('job-source').value='Felhen';fillJobClients(category);updateJobClient();$('job-dialog').showModal();
}
function jobPayload(){
 const category=$('job-category').value,payload={kind:$('job-status').value,income_category:category,label:$('job-label').value,date:$('job-date').value,work_date:$('job-work-date').value,notes:$('job-notes').value,...jobDetails()};
 if(category==='salary')return {...payload,source:$('job-source').value,amounts:[$('job-value').value]};
 const choice=jobClient(),mode=jobMode(choice);
 if(!choice.place&&!choice.legacy&&!choice.fresh)throw Error('Escolha o cliente ou toque em “+ Cliente novo”.');
 if(choice.place)Object.assign(payload,{workplace_id:choice.place.id,source:choice.place.name},termsChange(choice.place,jobClientChange(choice)));
 else{if(freshNameClash(choice))throw Error($('job-source').validationMessage);if(!mode)throw Error('Diga como esse cliente paga: por hora ou valor fixo.');Object.assign(payload,{source:choice.legacy||$('job-source').value,new_workplace:{mode,amount:mode==='fixed'&&$('job-varies').checked?'0':$('job-rate').value}});}
 if(mode==='hourly'&&!jobByValue&&!jobCommission(choice)){
  const minutes=MetaPresentation.hoursMinutes($('job-hours').value),rate=jobRate(choice);
  if(minutes===null)throw Error('Confira as horas: use 3:30 ou 3,5, de 1 minuto a 24 horas.');if(!(rate>0))throw Error('Informe o valor da hora.');
  // O servidor refaz a conta com as horas; o valor segue só para o cartão mostrar o mesmo total.
  return {...payload,hours:$('job-hours').value.trim(),amounts:[(MetaPresentation.hourlyCents(minutes,rate)/100).toFixed(2)]};
 }
 return {...payload,amounts:[$('job-value').value]};
}
$('job-work-date').addEventListener('input',()=>{$('job-work-date').dataset.userEdited='true';suggestJobDate();});
$('job-date').addEventListener('input',()=>{$('job-date').dataset.userEdited='true';});
$('job-date').addEventListener('change',updateJobCategory);
$('job-category').addEventListener('change',()=>{$('job-category').dataset.userEdited='true';updateJobCategory();if($('job-category').value!=='freelance'&&$('job-work-date').dataset.userEdited!=='true')$('job-work-date').value='';jobByValue=false;fillJobClients($('job-category').value);updateJobClient();});
$('job-client').addEventListener('change',()=>{const choice=jobClient();setRadio('job-mode',choice.place?choice.place.mode:'');$('job-varies').checked=false;$('job-rate').value='';prefillJobTerms();jobByValue=false;
 // Valor fixo combinado: já vem preenchido e pode ser editado.
 $('job-value').value=choice.place?.mode==='fixed'&&choice.place.amount_cents?MetaPresentation.moneyField(choice.place.amount_cents):'';updateJobClient();});
for(const input of document.querySelectorAll('input[name="job-mode"]'))input.addEventListener('change',()=>{jobByValue=false;prefillJobTerms();});
for(const id of ['job-new-client'])$(id).addEventListener('change',updateJobClient);
$('job-rate').addEventListener('input',updateJobClient);
for(const id of ['job-hours','job-rate'])$(id).addEventListener('input',previewJobHours);
$('job-source').addEventListener('input',()=>{if($('job-client').value==='new')updateJobClient();});
$('job-hours-toggle').addEventListener('click',()=>{jobByValue=!jobByValue;updateJobClient();(jobByValue?$('job-value'):$('job-hours')).focus();});
$('job-source').addEventListener('change',()=>{const known=MetaPresentation.incomeCategory({source:$('job-source').value});if(known!=='freelance'&&known!==$('job-category').value&&$('job-category').dataset.userEdited!=='true'){const fresh=$('job-client').value==='new';$('job-category').value=known;if($('job-work-date').dataset.userEdited!=='true')$('job-work-date').value='';updateJobCategory();fillJobClients(known);if(fresh&&known!=='salary')$('job-client').value='new';updateJobClient();}});
$('new-job').addEventListener('click',openJob);$('schedule-job').addEventListener('click',openJob);
$('job-status').addEventListener('change',()=>{text('job-date-label',$('job-status').value==='payment'?'Data em que recebeu':'Data prevista do pagamento');suggestJobDate();});
$('job-form').addEventListener('submit',async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;try{await directAction(jobPayload());$('job-dialog').close();$('job-form').reset();}catch(err){toast(err.message,!err.cancelled);}finally{b.disabled=false;}});
$('shift-button').addEventListener('click',()=>{const close=!!state.active_shift;for(const id of ['shift-dialog-title','shift-submit'])text(id,close?'Encerrar turno':'Iniciar turno');text('shift-time-label',close?'Hora real da saída':'Hora que começa a contar');$('shift-location-fields').hidden=close;$('expected-end-field').hidden=close;$('shift-date').value=state.date;$('shift-time').value=new Date().toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit',timeZone:'America/Sao_Paulo'});updateShiftPlace();$('shift-dialog').showModal();});
$('shift-place').addEventListener('change',updateShiftPlace);
$('shift-form').addEventListener('submit',async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;const close=!!state.active_shift;try{await directAction({kind:close?'close':'start',date:$('shift-date').value,[close?'end_time':'start_time']:$('shift-time').value,workplace_id:$('shift-place').value,fixed_amount:$('shift-fixed').value,expected_end:close?null:$('shift-expected').value});$('shift-dialog').close();}catch(err){toast(err.message,!err.cancelled);}finally{b.disabled=false;}});
// Novo cliente e "Alterar forma de pagamento": uma decisão por vez. O campo de valor só aparece depois de escolher como paga,
// e mostra só o que se aplica (valor da hora ou valor combinado).
let clientEditing=null,clientRequestKey=null;
const radioValue=name=>document.querySelector('input[name="'+name+'"]:checked')?.value||'';
function setRadio(name,value){for(const input of document.querySelectorAll('input[name="'+name+'"]'))input.checked=input.value===value;}
function updateClientDialog(){
 const category=clientEditing?MetaPresentation.clientCategory(clientEditing):radioValue('place-category')||'freelance',mode=radioValue('place-mode'),varies=$('place-varies').checked;
 $('place-amount-field').hidden=!mode||(mode==='fixed'&&varies);$('place-varies-field').hidden=mode!=='fixed';
 $('place-amount').required=!$('place-amount-field').hidden;
 text('place-amount-label',mode==='hourly'?'Valor da hora (R$)':'Valor combinado por '+(category==='project'?'entrega':'trabalho')+' (R$)');
 $('place-amount').placeholder=mode==='hourly'?'80,00':category==='project'?'1.500,00':'180,00';
 text('place-note',clientEditing?'A mudança vale só para o que for lançado depois. Lançamentos antigos e um contador já aberto continuam com o valor da época.':category==='project'?'Projeto por hora usa o contador de iniciar e encerrar. Projeto de valor fixo é lançado entrega por entrega.':'Novos clientes começam sem comissão por comanda.');
}
function openClientDialog({place=null,category='freelance',lockCategory=false}={}){
 $('place-form').reset();clientEditing=place;clientRequestKey=crypto.randomUUID();
 $('place-category-field').hidden=!!place||lockCategory;$('place-name-field').hidden=!!place;$('place-name').required=!place;
 setRadio('place-category',place?MetaPresentation.clientCategory(place):category);setRadio('place-mode',place?place.mode:'');
 if(place){$('place-varies').checked=place.mode==='fixed'&&!place.amount_cents;$('place-amount').value=place.amount_cents?MetaPresentation.moneyField(place.amount_cents):'';}
 text('place-heading',place?place.name+' · forma de pagamento':'Novo cliente');text('place-submit',place?'Salvar forma de pagamento':'Cadastrar cliente');
 updateClientDialog();$('place-dialog').showModal();
}
$('new-place').addEventListener('click',()=>openClientDialog());
$('place-form').addEventListener('change',updateClientDialog);
$('place-form').addEventListener('submit',async e=>{e.preventDefault();const b=e.submitter;const mode=radioValue('place-mode');if(!mode){toast('Escolha como esse cliente paga: por hora ou valor fixo.',true);return;}b.disabled=true;
 const amount=mode==='fixed'&&$('place-varies').checked?'0':$('place-amount').value;
 try{
  if(clientEditing){const place=clientEditing;await api('/api/workplace-edit',{id:place.id,mode,amount,expected:{mode:place.mode,amount_cents:place.amount_cents},request_key:clientRequestKey});await refresh();$('place-dialog').close();toast('Forma de pagamento de '+place.name+' atualizada. O que já foi lançado continua igual.');}
  else{const created=await api('/api/workplaces',{name:$('place-name').value,category:radioValue('place-category')||'freelance',mode,amount});await refresh();if(agendaPlaceWaiting){fillAgendaPlaces(created.id);agendaPlaceWaiting=false;}$('place-dialog').close();toast('Cliente cadastrado com a forma de pagamento.');}
  $('place-form').reset();clientEditing=null;
 }catch(err){toast(err.message,true);}finally{b.disabled=false;}});
for(const b of document.querySelectorAll('.close-dialog'))b.addEventListener('click',()=>b.closest('dialog').close());
$('simulation').addEventListener('input',()=>simulate());$('export').addEventListener('click',()=>{window.location.href='/api/export';});
$('view-history').addEventListener('click',async()=>{try{const history=await api('/api/history');const root=$('history-content');root.replaceChildren();for(const m of history.mensagens){const section=node('section','history-message');section.append(node('h3','',m.numero+' · '+m.autor),node('pre','',m.texto||'[Mensagem sem texto na fonte.]'));root.append(section);}$('history-dialog').showModal();}catch(e){toast(e.message,true);}});
async function imageData(file){if(file.size>20000000)throw Error('Essa foto é muito grande. Escolha uma de até 20 MB.');const bitmap=await createImageBitmap(file);const scale=Math.min(1,1800/Math.max(bitmap.width,bitmap.height));const canvas=document.createElement('canvas');canvas.width=Math.round(bitmap.width*scale);canvas.height=Math.round(bitmap.height*scale);canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);bitmap.close();return canvas.toDataURL('image/jpeg',.88);}
$('photo-input').addEventListener('change',async e=>{const files=[...e.target.files];if(files.length+attached.length>5){toast('Envie até cinco fotos por mensagem.',true);return;}const send=$('send-chat');send.disabled=true;try{for(const file of files){const result=await api('/api/photos',{data:await imageData(file)});if(result.duplicate){toast(result.message);continue;}attached.push({id:result.id,name:file.name});}renderAttachments();}catch(err){toast(err.message,true);}finally{send.disabled=false;e.target.value='';}});
function renderAttachments(){const list=$('attachment-list');list.replaceChildren();for(const image of attached){const chip=node('button','attachment-chip',image.name+' ×');chip.type='button';chip.setAttribute('aria-label','Remover anexo '+image.name);chip.addEventListener('click',()=>{attached=attached.filter(a=>a.id!==image.id);renderAttachments();});list.append(chip);}}
// Reenvio do mesmo conteúdo depois de uma falha reutiliza a chave: o servidor reconhece e não cria outro cartão.
// A chave só é reaproveitada enquanto a conversa não avança: depois de uma falha o painel é atualizado e, se a resposta anterior
// já está lá, o mesmo texto (o botão "Hoje" de duas etapas seguidas) é uma resposta nova, com chave nova.
let chatRetry=null;
const chatMark=()=>MetaPresentation.chatSignature('',[],state?.messages);
// Envia uma mensagem ao chat: o texto digitado (com as fotos anexadas) ou o valor de um botão de resposta rápida.
// #88: enquanto espera a resposta, uma bolha do Rei com três pontos (no mínimo 400 ms, para não piscar). Com movimento reduzido, os
// pontos ficam parados (CSS). A bolha sai sozinha quando a conversa é desenhada de novo.
const TYPING_MIN_MS=400;
function showTyping(){
 const root=$('messages');if(!root)return null;$('rei-typing')?.remove();
 const bubble=node('div','message assistant typing');bubble.id='rei-typing';bubble.setAttribute('role','status');
 const dots=node('span','typing-dots');dots.setAttribute('aria-hidden','true');dots.append(node('i'),node('i'),node('i'));
 bubble.append(node('span','message-title','Rei'),dots,node('span','sr-only','Rei está digitando…'));root.append(bubble);root.scrollTop=root.scrollHeight;return bubble;
}
// fromField: o envio veio do campo de mensagem. Só nesse caso o foco volta ao campo no fim (um botão de resposta não abre o teclado).
async function sendChat(value,photos=[],sent=()=>{},fromField=false){
 if(busy||(!value&&!photos.length))return;busy=true;clearTimeout(assistantCloseTimer);$('send-chat').disabled=true;text('sending','');
 const typing=showTyping(),started=Date.now(),settle=()=>new Promise(resolve=>setTimeout(resolve,Math.max(0,TYPING_MIN_MS-(Date.now()-started))));
 const sig=MetaPresentation.chatSignature(value,photos.map(a=>a.id),state?.messages);if(chatRetry?.sig!==sig)chatRetry={sig,key:crypto.randomUUID()};
 // P12 (Rei 2): o estado que volta com a resposta do chat entra pela mesma fila (ReiSync); servidor sem state, releitura.
 try{const result=await api('/api/chat',{text:value,photo_ids:photos.map(a=>a.id),request_key:chatRetry.key});chatRetry=null;await settle();typing?.remove();sent();if(result.state)syncApply(result.state,'chat');else await refresh('chat');$('messages').scrollTop=$('messages').scrollHeight;
  // "Só vim conferir": a pessoa lê o agradecimento e o painel fecha sozinho, a não ser que ela faça outra coisa no chat antes
  // (novo envio, abrir ou fechar o painel cancelam o temporizador; se a conversa mudou, ele também não fecha).
  if(result.close){const mark=chatMark();assistantCloseTimer=setTimeout(()=>{if(assistantOpen&&!busy&&chatMark()===mark)toggleAssistant(false);},1800);}
 }catch(err){await settle();typing?.remove();toast(err.message,true);await refresh('chat').catch(()=>{});}finally{typing?.remove();busy=false;syncFlush();$('send-chat').disabled=false;text('sending','');
  if(fromField&&assistantOpen&&!document.querySelector('dialog[open]'))$('message-input').focus({preventScroll:true});}
}
$('chat-form').addEventListener('submit',e=>{e.preventDefault();const input=$('message-input');sendChat(input.value.trim(),attached,()=>{input.value='';attached=[];renderAttachments();growComposer();},true);});
/* Rei 3 (P4, D8): Enter envia em todo aparelho (o teclado do celular mostra "Enviar", enterKeyHint); Shift+Enter quebra a linha.
 * Durante a composição de acento ou do teclado (isComposing, keyCode 229) e com o campo vazio sem foto, nada acontece. O envio
 * passa pelo submit do formulário (requestSubmit; sem ele, um evento submit cancelável), o mesmo caminho do botão Enviar. */
function submitComposer(){const form=$('chat-form');if(typeof form.requestSubmit==='function')form.requestSubmit();else form.dispatchEvent(new Event('submit',{cancelable:true}));}
$('message-input').enterKeyHint='send';
$('message-input').addEventListener('keydown',event=>{
 const action=MetaPresentation.composerKey({key:event.key,shiftKey:event.shiftKey,isComposing:event.isComposing,keyCode:event.keyCode,text:event.target.value,photos:attached.length});
 if(event.key!=='Enter'||action==='newline'||action==='compose')return;
 event.preventDefault();if(action==='send'&&!busy)submitComposer();
});
// Campo de uma linha que cresce com o texto até 5 linhas; depois rola por dentro.
function growComposer(){const input=$('message-input');if(!input||!input.style)return;input.style.height='auto';input.style.height=(input.scrollHeight+input.offsetHeight-input.clientHeight)+'px';}
$('message-input').addEventListener('input',growComposer);
// Abertura do dia: o servidor diz se este é o primeiro acesso da conta hoje. No computador o chat abre com a conversa;
// no celular ele fica fechado e aparece só a pré-mensagem perto do botão do chat.
// O pedido é feito uma vez por data do painel (o controle de "uma vez por conta" é do servidor): a aba que fica aberta de um dia
// para o outro pede de novo quando a data muda. Se o pedido falhar, a próxima atualização tenta outra vez.
let dayOpeningDate=null,dayOpeningBusy=false;
// Rei 2: com a tela do mês não batido aberta ou esperando a vez, o bom dia fica no chat, sem abrir sozinho (a meta batida da 3.14.0
// continua como estava: o chat abre por trás dela).
const fullScreenShowing=()=>typeof ReiScreens!=='undefined'&&typeof ReiScreens.isShowing==='function'&&ReiScreens.isShowing();
async function openDay(){
 if(dayOpeningBusy||!MetaPresentation.dayOpeningDue(dayOpeningDate,state)||typeof toggleAssistant!=='function')return;dayOpeningBusy=true;const day=state.date;
 try{
  const opening=await api('/api/day-open',{});dayOpeningDate=day;
  // O estado do painel é lido depois da resposta: se a pessoa abriu o chat enquanto esperava, ele não é fechado na cara dela.
  const chat=!assistantOpen?'closed':assistantRestored?'restored':'user',plan=MetaPresentation.dayOpeningPlan(opening,document.documentElement.dataset.displayMode,chat);if(!plan.show)return;
  await refresh('day');
  if(plan.openChat){
   if(assistantOpen)$('messages').scrollTop=$('messages').scrollHeight;
   else if(!fullScreenShowing()){const active=document.activeElement;toggleAssistant(true,false);if(active&&active!==document.body&&active.matches?.('input,textarea,select')&&!$('assistant-panel').contains(active))active.focus({preventScroll:true});}  // quem estava digitando em outro campo continua nele
  }else{if(assistantOpen)toggleAssistant(false,false);if(typeof showOpeningTeaser==='function')showOpeningTeaser(plan.teaser,plan.teaserMs);}
  // Rei 2: o selo do Rei sai daqui. Ele é desenhado pelo ReiSync a cada estado, com o número de state.rei.waiting.
 }catch{}finally{dayOpeningBusy=false;}
}
refresh().then(openDay).catch(e=>{showSyncError(e.message);toast('Não consegui carregar o painel. '+e.message,true);$('due-list').replaceChildren(node('p','muted-note','Não foi possível carregar suas confirmações.'),centralButton('Tentar carregar novamente',()=>refresh().catch(error=>toast(error.message,true))));text('due-count','Conexão indisponível');});
// Rei 2 (tempo real): a consulta de versão do ReiSync (a cada 8 s com a aba visível, na hora ao voltar para a aba, ao receber foco
// ou ao voltar pelo histórico) e o aviso das outras abas trazem o que mudou, também com um diálogo aberto (o diálogo não é
// redesenhado). A atualização completa de 1 minuto fica só para o servidor sem /api/version (ou sem o rei-sync.js).
const versionLive=()=>typeof ReiSync!=='undefined'&&ReiSync.versionLive();
/* Rei 3 (P6, seção 9.1): sem o rei-sync.js (ou servidor sem /api/version), a atualização de 1 minuto e a volta à aba também
 * conferem os pagamentos do dia: com state.rei.payday.due, um POST /api/rei-payday por (data, horário) nesta aba. */
const paydayAsked=new Set();let paydayWaiting=false;
async function paydayFallback(){
 const key=MetaPresentation.paydayKey(state);if(!key||paydayAsked.has(key)||paydayWaiting||busy||centralBusy)return;
 paydayAsked.add(key);paydayWaiting=true;
 try{const result=await api('/api/rei-payday',{request_key:crypto.randomUUID()});if(result&&result.state)syncApply(result.state,'payday');if(result&&result.created===false&&result.retry_at)paydayAsked.delete(key);}
 catch{paydayAsked.delete(key);}finally{paydayWaiting=false;}
}
setInterval(()=>{if(state&&!busy&&!versionLive())refresh('poll').then(openDay).then(paydayFallback).catch(()=>{});},60000);
if(typeof ReiSync!=='undefined')ReiSync.start();
else{
 // Sem o rei-sync.js: aba que voltou do segundo plano (celular) ou do histórico atualiza na hora; se o dia virou, abre o novo dia.
 document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible'&&state&&!busy)refresh('poll').then(openDay).then(paydayFallback).catch(()=>{});});
 window.addEventListener('pageshow',event=>{if(event.persisted&&state&&!busy)refresh('poll').then(openDay).catch(()=>{});});
}
// Selo de pendências (#59): no celular de menos de 360 px, o número e o resto do texto ficam em partes separadas, para a tela mostrar
// só o número com um ícone (display-mode.css). O texto do selo não muda (quem o escreve continua lendo e gravando textContent), e o
// texto completo fica também no aria-label e no title. Nas telas maiores o selo continua com um único texto, como antes.
(()=>{const badge=$('pending-badge');if(!badge||typeof MutationObserver!=='function'||typeof matchMedia!=='function')return; // sem DOM de verdade (testes em Node), não há selo a separar
 const narrow=matchMedia('(max-width:359px)');
 const split=()=>{
  const text=badge.textContent,match=/^(\s*\d+)(.*)$/s.exec(text);
  const parted=badge.childNodes.length===2&&badge.firstElementChild?.className==='badge-count'&&badge.lastElementChild?.className==='badge-word';
  if(narrow.matches&&match&&!parted){const count=document.createElement('span'),word=document.createElement('span');count.className='badge-count';word.className='badge-word';count.textContent=match[1];word.textContent=match[2];badge.replaceChildren(count,word);}
  else if(!narrow.matches&&badge.children.length)badge.textContent=text;
  const label=badge.textContent.trim();
  if(badge.getAttribute('aria-label')!==label)badge.setAttribute('aria-label',label);
  if(badge.title!==label)badge.title=label;
 };
 new MutationObserver(split).observe(badge,{childList:true,subtree:true,characterData:true});narrow.addEventListener?.('change',split);split();
})();
