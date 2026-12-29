/* One state for confirmations, projections and reports. No financial values in URLs. */
let centralBusy=false,centralEpoch=0,centralDialogAction=null,centralUndoTimer;
const centralPending=new Set();
function centralButton(label,fn,primary=false){const b=node('button','button'+(primary?' primary':''),label);b.type='button';b.disabled=centralBusy;b.addEventListener('click',fn);return b;}
// Com filtros alterados e ainda não aplicados (filterDirty), o relatório não é refeito: a pessoa vê o que pediu ao tocar em Aplicar.
function updateEverywhere(){state=MetaPresentation.recalculate(state);render();syncCompanyOptions();if(activeFilters&&!filterDirty){incomeReport=MetaPresentation.report(state,activeFilters);renderReport();}}
function centralExit(a){
 if(prefersReducedMotion())return;
 const card=[...document.querySelectorAll('.confirmation-card')].find(n=>n.dataset.entryId===a.id);
 if(!card||!['receive','cancel'].includes(a.action))return;
 const rect=card.getBoundingClientRect(),ghost=card.cloneNode(true);ghost.inert=true;ghost.setAttribute('aria-hidden','true');Object.assign(ghost.style,{position:'fixed',left:rect.left+'px',top:rect.top+'px',width:rect.width+'px',height:rect.height+'px',zIndex:'30',pointerEvents:'none',margin:'0'});document.body.append(ghost);ghost.animate([{opacity:1,transform:'translateY(0)'},{opacity:0,transform:'translateY(-6px)'}],{duration:140,easing:'ease-out'}).finished.then(()=>ghost.remove());
}
function optimisticCommand(a){
 // A mudança otimista vai numa cópia da linha: o diálogo aberto guardou a linha antiga (com a revisão do servidor) e, se o servidor
 // recusar ou a pessoa voltar da pergunta "É o mesmo trabalho?", o próximo envio ainda usa a revisão certa.
 // P13 (Rei 2): enquanto o estado é otimista, o Rei mantém o último valor oficial (assistant.js lê __optimistic).
 state.__optimistic=true;state.ledger=state.ledger.map(r=>r.id===a.id&&a.entity!=='agenda'?{...r}:r);state.schedule=state.schedule.map(j=>j.id===a.id&&a.entity==='agenda'?{...j}:j);
 const row=state.ledger.find(r=>r.id===a.id);
 if(a.entity!=='agenda'&&row){
  if(a.action==='receive'){row.status='received';row.received_on=a.date||state.date;row.received_date_exact=true;}
  if(a.amount){const cents=centralMoney(a.amount);if(cents>0)row.amount_cents=cents;}
  if(a.action==='reschedule')row.due_on=a.date;
  if(Object.hasOwn(a,'notes'))row.notes=a.notes.trim();
  if(a.action==='edit'&&a.date){if(row.status==='received'){row.received_on=a.date;row.received_date_exact=true;}else row.due_on=a.date;}
  if(a.action==='cancel')row.status='cancelled';row.revision++;
 }else if(a.entity==='agenda'){
  const job=state.schedule.find(j=>j.id===a.id);if(!job)return;
  if(a.action==='cancel')job.state='cancelled';
  if(a.action==='confirm'){job.state='confirmed';job.status='Confirmado por você';}
  if(a.start_time){job.start_time=a.start_time;job.time_note='Chegada confirmada: '+a.start_time;}
  job.revision++;
 }
}
// A mesma leitura do servidor (domain.money): vírgula é decimal; sem vírgula, ponto seguido de grupos de 3 dígitos é milhar ("2.000").
function centralMoney(value){let s=String(value).replace(/R\$|\s/g,'');if(s.includes(','))s=s.replace(/\./g,'').replace(',','.');else if(/^\d{1,3}(?:\.\d{3})+$/.test(s))s=s.replace(/\./g,'');return Math.round(Number(s)*100);}
function centralSnapshot(){return structuredClone(state);}
function centralImpact(a,before){
 const row=state.ledger.find(r=>r.id===a.id);
 // Recebido do mês que alcança a meta do mês: "Meta de <mês> batida." (#88). Previsto não conta: com a falta zerada só pelo
 // previsto, o aviso continua dizendo quanto falta.
 if(a.action==='receive'){
  const month=new Date(state.date+'T12:00:00').toLocaleDateString('pt-BR',{month:'long'});
  // D5 (Rei 2): falta = meta menos recebido; o a receber do mês vem à parte, numa frase separada (o previsto não fecha o mês).
  const missing=Math.max(0,(state.monthly_target_cents||0)-state.monthly_received_cents),pending=state.monthly_pending_cents||0;
  return cash(row?.amount_cents||0)+' confirmado. '+(state.monthly_gap_cents===null?'Mais um passo na sua meta de '+goalName(state.goal_cents)+'.':state.monthly_target_cents>0&&state.monthly_received_cents>=state.monthly_target_cents?'Meta de '+month+' batida.':'Faltam '+cash(missing)+' para fechar '+month+'.'+(pending>0?' '+cash(pending)+' a receber.':''));
 }
 return {notes:'Notas salvas. Os valores e o status foram mantidos.',cancel:'Cancelado. O registro continua no histórico.',reschedule:'Previsão atualizada em todas as metas.',edit:'Dados atualizados.',confirm:'Trabalho confirmado. Ganhos serão registrados depois do turno.',complete:'Trabalho registrado como a receber. Confirme quando o dinheiro entrar.',undo:'Desfeito. Ficou tudo como antes.'}[a.action]||'Atualizado.';
}
function centralNotice(message,result,before){
 presentToast(); const box=$('toast');clearTimeout(toastTimer);clearTimeout(centralUndoTimer);box.replaceChildren(node('span','',message));box.className='toast';box.hidden=false;
 if(result.event_id&&new Date(result.undo_until).getTime()>Date.now()){
  const undo=centralButton('Desfazer (10s)',()=>undoCentral(result,before));undo.classList.add('undo-button');box.append(undo);
  const tick=()=>{const seconds=Math.max(0,Math.ceil((new Date(result.undo_until).getTime()-Date.now())/1000));undo.textContent='Desfazer ('+seconds+'s)';undo.disabled=!seconds||centralBusy;if(seconds)centralUndoTimer=setTimeout(tick,250);else{undo.remove();toastTimer=setTimeout(()=>box.hidden=true,1500);}};tick();
 }else toastTimer=setTimeout(()=>box.hidden=true,6500);
}
// Devolve true quando a ação foi gravada. Recusa do servidor ou "Voltar" na pergunta "É o mesmo trabalho?" devolvem false e chamam
// onRefusal(mensagem), para o diálogo que pediu mostrar a mensagem nele mesmo, sem perder o que foi digitado.
async function centralCommand(a,onRefusal){
 if(centralBusy)return false;centralBusy=true;centralEpoch++;const before=centralSnapshot();
 a={...a,request_key:a.request_key||crypto.randomUUID()};
 centralExit(a);optimisticCommand(a);updateEverywhere();$('due-section').setAttribute('aria-busy','true');
 try{
  const result=await api('/api/action',a);centralBusy=false;syncApply(result.state,'action');$('central-error').hidden=true;
  // Mensagem do servidor quando o resultado depende do caso (por exemplo, "É o mesmo trabalho": nada novo foi lançado).
  centralNotice(result.message||centralImpact(a,before),result,before);if($('central-dialog').open)$('central-dialog').close();
  return true;
 }catch(error){
  centralBusy=false;syncRestore(before);
  try{const canonical=await api('/api/state');if(!centralBusy)syncApply(canonical,'action');}catch{}
  // "Voltar" ou Esc na pergunta: a pessoa desistiu, nada falhou. Sem erro, sem "Tentar de novo"; o diálogo continua aberto.
  if(error.cancelled){toast(error.message);onRefusal?.(error.message);return false;}
  // Recusa do servidor (dados a corrigir): a mensagem real aparece na hora, no diálogo aberto e no aviso, sem "precisa de conferência".
  if(error.status===400||error.status===409){toast(error.message,true);if($('central-dialog').open)text('central-preview',error.message);onRefusal?.(error.message);return false;}
  const box=$('central-error');box.hidden=false;box.replaceChildren(node('span','','Não foi possível confirmar a ação. '+error.message),centralButton('Tentar de novo',()=>centralCommand(a)),centralButton('Atualizar',()=>refresh().then(()=>box.hidden=true).catch(e=>toast(e.message,true))));
  toast('A ação precisa de conferência. Veja o aviso em Esperando você.',true);
  return false;
 }finally{$('due-section').removeAttribute('aria-busy');syncFlush();}
}
async function undoCentral(result,before){
 if(centralBusy)return;centralBusy=true;centralEpoch++;const current=centralSnapshot();
 for(const row of state.ledger){const old=before.ledger.find(r=>r.id===row.id);if(!old)row.status='cancelled';else if(old.revision!==row.revision)Object.assign(row,old,{revision:row.revision+1});}
 for(const job of state.schedule){const old=before.schedule.find(r=>r.id===job.id);if(old&&old.revision!==job.revision)Object.assign(job,old,{revision:job.revision+1});}
 state.__optimistic=true;updateEverywhere();
 try{const saved=await api('/api/action',{action:'undo',event_id:result.event_id,request_key:crypto.randomUUID()});centralBusy=false;syncApply(saved.state,'action');centralNotice('Desfeito. Ficou tudo como antes.'+(saved.removed_workplace?' O cliente “'+saved.removed_workplace+'” (cadastrado junto) também saiu do cadastro.':saved.kept_workplace?' O cliente “'+saved.kept_workplace+'” fica no cadastro: já está em uso.':''),{},current);}
 catch(error){centralBusy=false;syncRestore(current);toast(error.message,true);}
 finally{syncFlush();}
}
function paymentControls(row,compact=false){
 const root=node('div','payment-actions');
 if(row.status==='cancelled'){root.append(node('small','muted-note','Cancelado · preservado no histórico'));return root;}
 const command=(action,extra={})=>centralCommand({action,id:row.id,revision:row.revision,...extra});
 if(row.status!=='received')root.append(centralButton('Recebi '+cash(row.amount_cents),()=>command('receive'),true));
 if(row.status!=='received')root.append(centralButton('Confirmar recebimento com data',()=>openReceiptConfirmation(row)));
 if(!compact&&row.status!=='received'){
  root.append(centralButton('Outro valor',()=>{
   const form=node('form','inline-confirm');const input=node('input');MetaPresentation.moneyInput(input);input.required=true;input.value=MetaPresentation.moneyField(row.amount_cents);input.setAttribute('aria-label','Valor recebido de '+row.source);
   const save=node('button','button primary','Confirmar valor');save.type='submit';form.append(input,save,centralButton('Voltar',()=>{form.remove();root.hidden=false;}));
   form.addEventListener('submit',e=>{e.preventDefault();if(centralMoney(input.value)<=0||!Number.isFinite(centralMoney(input.value))){input.setCustomValidity('Informe um valor positivo.');input.reportValidity();return;}command('receive',{amount:input.value});});input.addEventListener('input',()=>input.setCustomValidity(''));root.after(form);root.hidden=true;input.focus();input.select();
  }));
  root.append(centralButton('Mudar data',()=>{
   const form=node('form','inline-confirm');const input=node('input');input.type='date';input.required=true;input.value=row.due_on;input.setAttribute('aria-label','Nova data prevista de '+row.source);
   const addDays=n=>{const d=new Date(state.date+'T12:00:00');d.setDate(d.getDate()+n);return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');};
   const save=node('button','button','Salvar data');save.type='submit';form.append(centralButton('Amanhã',()=>command('reschedule',{date:addDays(1)})),centralButton('+7 dias',()=>command('reschedule',{date:addDays(7)})),input,save,centralButton('Voltar',()=>{form.remove();root.hidden=false;}));form.addEventListener('submit',e=>{e.preventDefault();command('reschedule',{date:input.value});});root.after(form);root.hidden=true;input.focus();
  }));
 }
 root.append(centralButton(row.status==='received'?'Editar recebimento':compact?'Editar':'Editar dados',()=>openPaymentEditor(row)));
 // Programado da agenda com o turno dela aberto: o servidor recusa o cancelamento (mesma regra de "Não trabalhei"), então o botão não aparece.
 const shiftAgenda=state.active_shift?.agenda_id&&(state.schedule||[]).find(j=>j.id===state.active_shift.agenda_id);
 if(shiftAgenda&&shiftAgenda.entry_id===row.id)return root;
 root.append(centralButton(row.status==='received'?'Cancelar registro':'Não vou receber',()=>{
  const confirm=node('div','inline-confirm cancel-confirm');confirm.append(node('span','','Cancelar '+cash(row.amount_cents)+' de '+row.source+'? O histórico será preservado.'),centralButton('Confirmar cancelamento',()=>command('cancel')),centralButton('Manter registro',()=>{confirm.remove();root.hidden=false;}));root.after(confirm);root.hidden=true;
 }));return root;
}
function centralField(root,label,type,value='',id){const wrap=node('label','field',label),input=node(['select','textarea'].includes(type)?type:'input');if(!['select','textarea'].includes(type))input.type=type;input.value=value;if(id)input.id=id;wrap.append(input);root.append(wrap);return input;}
function entryNotesField(root,value=''){
 const notes=centralField(root,'Notas · NF e observações (opcional)','textarea',value,'central-notes');notes.rows=4;notes.maxLength=3000;notes.placeholder='Ex.: NF 12345 emitida em 05/11/2026 — aguardando recebimento';return notes;
}
function openEntryNotes(row){
 const fields=$('central-fields');fields.replaceChildren();text('central-dialog-title',row.source+' · notas');const notes=entryNotesField(fields,row.notes||'');
 text('central-preview','Notas privadas deste lançamento. Salvar uma nota não confirma pagamento nem altera valores.');
 centralDialogAction=()=>centralCommand({action:'notes',id:row.id,revision:row.revision,notes:notes.value});text('central-submit','Salvar notas');$('central-dialog').showModal();
}
function openReceiptConfirmation(row){
 const fields=$('central-fields');fields.replaceChildren();text('central-dialog-title',row.source+' · confirmar recebimento');
 const amount=centralField(fields,'Valor recebido (R$)','text',MetaPresentation.moneyField(row.amount_cents),'central-amount');MetaPresentation.moneyInput(amount);amount.required=true;
 const date=centralField(fields,'Data em que recebeu','date',state.date,'central-date');date.required=true;date.max=state.date;
 const notes=entryNotesField(fields,row.notes||'');
 text('central-preview','Previsto para '+dateLabel(row.due_on)+'. Informe o dia em que o dinheiro entrou, mesmo se foi antecipado. A previsão original fica no histórico.');
 centralDialogAction=()=>centralCommand({action:'receive',id:row.id,revision:row.revision,amount:amount.value,date:date.value,notes:notes.value});text('central-submit','Confirmar recebimento');$('central-dialog').showModal();
}
function openPaymentEditor(row){
 const fields=$('central-fields');fields.replaceChildren();text('central-dialog-title',row.source+' · editar');const amount=centralField(fields,'Valor (R$)','text',MetaPresentation.moneyField(row.amount_cents),'central-amount');MetaPresentation.moneyInput(amount);amount.required=true;
 const date=centralField(fields,row.status==='received'?'Data do recebimento':'Previsão de recebimento','date',row.status==='received'?(row.received_date_exact?row.received_on:''):row.due_on,'central-date');date.required=row.status!=='received'||row.received_date_exact;if(row.status==='received')date.max=state.date;
 const notes=entryNotesField(fields,row.notes||'');
 text('central-preview',row.status==='received'&&!row.received_date_exact?'A data importada era uma posição de referência. Ao salvar uma data, ela passa a ser o dia exato informado por você.':'A alteração será aplicada em todas as metas. O histórico fica preservado.');
 centralDialogAction=()=>centralCommand({action:'edit',id:row.id,revision:row.revision,amount:amount.value,date:date.value,notes:notes.value});text('central-submit','Salvar alterações');$('central-dialog').showModal();
}
function scheduleControls(job){
 const root=node('div','payment-actions');const cmd=(action,extra={})=>centralCommand({entity:'agenda',action,id:job.id,revision:job.revision,...extra});
 const shiftLabel=MetaPresentation.agendaShiftLabel(job,state);
 if(shiftLabel){root.append(centralButton(shiftLabel,()=>{if(state.active_shift)showView('agenda');else{selectedAgendaId=job.id;openProductShift(true);}},true));}
 // Valor fixo com lançamento ligado (issue #45): não depende de turno e só aguarda o recebimento, que vem pela lista "Esperando você".
 // Ficam a edição e, a partir do dia do trabalho, "Não trabalhei" (cancela o trabalho e o lançamento agendado).
 const waiting=MetaPresentation.agendaAwaitsPayment(job,state.ledger,state.workplaces);
 if(waiting){
  // O servidor só edita a agenda enquanto o lançamento está agendado.
  if(waiting.status==='scheduled')root.append(centralButton(job.start_time?'Editar horário':'Confirmar horário',()=>openAgendaEditor(job)),centralButton('Editar',()=>openAgendaEditor(job)));
  else root.append(node('small','muted-note','Ganhos já registrados: ajustes ficam nos registros.'));
  // Com turno aberto neste cliente no dia (pelo botão geral), o turno é o destino do trabalho: cancelar a agenda agora deixaria outro lançamento.
  const running=state.active_shift&&state.active_shift.workplace_id===job.workplace_id&&job.date===state.date&&!MetaPresentation.shiftConflict(job,state);
  if(job.date<=state.date&&!running)root.append(centralButton('Não trabalhei',()=>cmd('cancel')));
  return root;
 }
 // Já pago antes do trabalho: o por hora só espera o turno; o de valor fixo não tem turno e já está resolvido.
 // Editar ou cancelar a agenda não cabe mais; o recebimento é ajustado nos registros.
 // Pago em parte (rest_cents): o restante continua a receber, e o texto diz isso. No por hora, o encerramento acerta o que falta para as horas.
 if(job.awaiting_shift){const paid=job.rest_cents?'Recebido em parte: '+cash(job.rest_cents)+' continuam a receber.':'Já recebido.';
  root.append(node('small','muted-note',!MetaPresentation.agendaUsesShift(job,state.workplaces)?paid+' Nada mais a registrar na agenda; ajustes do recebimento ficam nos registros.':job.date===state.date?paid+' Inicie o turno para registrar o trabalho; o encerramento lança só o que faltar para o valor das horas.':paid+' No dia do trabalho, inicie o turno por aqui.'));return root;}
 // Turno deste trabalho aberto: o trabalho está acontecendo; "Não trabalhei" não cabe (o servidor também recusa).
 const ownShift=state.active_shift?.agenda_id===job.id;
 const notWorked=()=>ownShift?[]:[centralButton('Não trabalhei',()=>cmd('cancel'))];
 // Com o turno aberto, trocar o dia ou o cliente também não cabe (o servidor recusa com a mesma regra): "Editar" some; o horário continua.
 const editJob=()=>ownShift?[]:[centralButton('Editar',()=>openAgendaEditor(job))];
 if(job.date<state.date){root.append(centralButton('Registrar ganhos',()=>openAgendaEditor(job,true),true),...notWorked());}
 else if(MetaPresentation.shiftConflict(job,state))root.append(centralButton(job.start_time?'Editar horário':'Confirmar horário',()=>openAgendaEditor(job)),...editJob(),...notWorked());
 else if(job.state==='possible')root.append(centralButton('Confirmar trabalho',()=>cmd('confirm'),true),centralButton('Definir local e valor',()=>openAgendaEditor(job)),centralButton('Descartar',()=>cmd('cancel')));
 else root.append(centralButton(job.start_time?'Editar horário':'Confirmar horário',()=>openAgendaEditor(job)),...editJob());
 return root;
}
function openAgendaEditor(job,complete=false){
 const fields=$('central-fields');fields.replaceChildren();text('central-dialog-title',complete?(MetaPresentation.agendaUsesShift(job,state.workplaces)?'Como foi o turno?':'Como foi o trabalho?'):'Detalhes do trabalho');
 const select=centralField(fields,'Local','select','','central-place');const empty=node('option','','Selecione o local');empty.value='';select.append(empty);for(const p of state.workplaces.filter(p=>MetaPresentation.clientCategory(p)==='freelance')){const option=node('option','',p.name);option.value=p.id;select.append(option);}select.value=job.workplace_id||'';select.required=true;
 // "Por hora / Valor fixo" depois do cliente, como no agendamento (issue #45). Trabalho que já tem lançamento mantém a forma com que foi
 // lançado (o servidor recusa mudar); sem lançamento, trocar a forma muda o cadastro do cliente na mesma transação da edição.
 const launched=!!job.entry_id,radio={},pay=node('fieldset','choice-field');pay.append(node('legend','','Como paga?'));const choices=node('div','choice-row');
 for(const [value,label] of [['hourly','Por hora'],['fixed','Valor fixo']]){const wrap=node('label','choice'),input=node('input');input.type='radio';input.name='edit-mode';input.value=value;input.disabled=launched;input.addEventListener('change',()=>pickMode(value));wrap.append(input,node('span','',label));choices.append(wrap);radio[value]=input;}
 pay.append(choices);pay.hidden=complete;fields.append(pay);
 const rate=centralField(fields,'Valor da hora (R$)','text','','central-rate');MetaPresentation.moneyInput(rate);
 const date=centralField(fields,complete?'Previsão de recebimento':'Data do trabalho','date',complete?state.date:job.date,'central-date');date.required=true;
 // Issue #29: ao registrar os ganhos, a previsão vem do acordo do local (dia do trabalho + prazo habitual) e a pessoa confere.
 // Enquanto a pessoa não muda a data, trocar o local troca a sugestão. Sem prazo no acordo, continua o dia de hoje.
 // Previsão já combinada para este trabalho (na agenda ou no lançamento agendado ligado) não é trocada sozinha: ela é a
 // sugestão, e o acordo aparece só como referência (mesma regra da #45).
 const agreement=node('p','muted-note pay-line job-agreement');agreement.id='central-agreement';agreement.hidden=true;agreement.setAttribute('aria-live','polite');
 if(complete)date.closest('label').after(agreement);
 date.addEventListener('input',()=>{date.dataset.userEdited='true';});
 function suggestDue(){
  if(!complete)return;
  const p=state.workplaces.find(r=>r.id===select.value),days=Number.isInteger(p?.payment_days)?p.payment_days:null,notes=String(p?.agreement_notes||'').trim(),parts=[];
  const agreed=job.due_on||state.ledger.find(r=>r.id===job.entry_id)?.due_on||null;
  const suggested=!agreed&&days!==null?MetaPresentation.agreementDueDate(job.date,days):null;
  if(date.dataset.userEdited!=='true')date.value=agreed||suggested||state.date;
  if(agreed&&days!==null)parts.push(MetaPresentation.agreementLabel(days)+' (referência). Este trabalho já tem previsão combinada: '+dateLabel(agreed)+'; confira antes de registrar.');
  else if(suggested)parts.push(MetaPresentation.agreementLabel(days)+'. Previsão sugerida: '+dateLabel(suggested)+'; confira antes de registrar.');
  if(notes)parts.push('Observações: '+notes);
  agreement.hidden=!parts.length;agreement.textContent=parts.length?'Acordo: '+parts.join(' '):'';
 }
 const start=centralField(fields,'Chegada'+(complete?'':' (opcional)'),'time',job.start_time||'','central-start');
 const end=centralField(fields,'Saída','time','','central-end');end.closest('label').hidden=!complete;
 const payment=centralField(fields,'Previsão de recebimento (se houver valor combinado)','date',job.due_on||'','central-payment');payment.closest('label').hidden=complete;
 const amount=centralField(fields,'Valor combinado (R$)','text',job.agreed_cents?MetaPresentation.moneyField(job.agreed_cents):'','central-amount');MetaPresentation.moneyInput(amount);
 const tickets=centralField(fields,'Total das comandas fechadas (R$)','text','','central-tickets');MetaPresentation.moneyInput(tickets);
 // Issue #29: ao registrar os ganhos, serviço ou projeto e duração (opcionais). Por hora, a duração é a chegada até a saída.
 const service=centralField(fields,'Serviço ou projeto (opcional)','text','','central-service');service.maxLength=100;service.closest('label').hidden=!complete;
 const duration=centralField(fields,'Duração do trabalho (opcional)','text','','central-duration');duration.inputMode='decimal';duration.placeholder='3:30 ou 3,5';
 // Mesma regra da forma do trabalho (MetaPresentation.jobPayMode): no cliente do trabalho, a forma com que ele foi lançado; em outro cliente, a dele.
 function preview(){const p=state.workplaces.find(r=>r.id===select.value),hourly=(select.value===job.workplace_id?MetaPresentation.jobPayMode(job,state):p?.mode)==='hourly'&&p?.mode==='hourly';start.closest('label').hidden=complete&&!hourly;end.closest('label').hidden=!complete||!hourly;amount.closest('label').hidden=complete&&hourly;tickets.closest('label').hidden=!complete||p?.id!=='rt166';duration.closest('label').hidden=!complete||hourly;start.required=complete&&hourly;end.required=complete&&hourly;amount.required=complete&&!hourly;
  if(complete){text('central-dialog-title',hourly?'Como foi o turno?':'Valor do trabalho');rate.closest('label').hidden=true;}
  if(!complete){
   // Por hora pede o valor da hora e não tem valor combinado (o valor sai do turno), a não ser que o trabalho já tenha um; valor fixo
   // pede o valor fechado.
   const mode=chosenMode(),byHour=mode==='hourly',keep=!!job.agreed_cents,plain=byHour&&!keep,change=termsChangeOf();
   pay.hidden=!p;rate.closest('label').hidden=!p||!byHour;rate.required=!rate.closest('label').hidden&&!launched;
   amount.closest('label').hidden=plain;payment.closest('label').hidden=plain;if(plain){amount.value='';payment.value='';}
   const head=!p?'':p.mode===mode?MetaPresentation.clientPayLabel(p):launched?(byHour?'Lançado por hora':'Lançado com valor fixo')+', antes da troca da forma do cliente':byHour?'Por hora':'Valor fixo';
   text('central-preview',(head?head+'. ':'')+(change?'Isso muda a forma de pagamento de '+p.name+' daqui em diante: este e os próximos trabalhos seguem a nova forma. O que já foi lançado não muda.':
    launched?'Este trabalho já tem lançamento e mantém a forma com que foi lançado. Para mudar, descarte o trabalho (ou marque “Não trabalhei”) e agende de novo.':
    byHour?'No dia, o turno soma as horas trabalhadas.':'Com o valor e a previsão de recebimento, o trabalho fica aguardando o recebimento, sem turno.'));
   return;
  }
  if(hourly&&start.value&&end.value){let minutes=Number(end.value.slice(0,2))*60+Number(end.value.slice(3))-Number(start.value.slice(0,2))*60-Number(start.value.slice(3));if(minutes<=0)minutes+=1440;const wage=Math.round(minutes*p.amount_cents/60),commission=p.id==='rt166'?Math.round(Math.max(0,centralMoney(tickets.value)||0)/MetaPresentation.commissionDivisor(p,job.date)):0;text('central-preview',Math.floor(minutes/60)+'h'+String(minutes%60).padStart(2,'0')+' × '+cash(p.amount_cents)+'/h'+(p.id==='rt166'?' + comandas '+MetaPresentation.commissionFormula(MetaPresentation.commissionDivisor(p,job.date))+' ('+cash(commission)+')':'')+' = '+cash(wage+commission)+' a receber.');}
  else text('central-preview',hourly?'Informe chegada e saída. Se a saída for menor que a chegada, ela será no dia seguinte.':'Valor fechado, sem comissão. Ainda não é dinheiro recebido.');
 }
 // Forma marcada: no cliente do trabalho, a do trabalho (jobPayMode); em outro cliente, a do cadastro dele.
 function chosenMode(){return radio.hourly.checked?'hourly':radio.fixed.checked?'fixed':'';}
 function resetMode(){const p=state.workplaces.find(r=>r.id===select.value),mode=select.value===job.workplace_id?MetaPresentation.jobPayMode(job,state):p?.mode;radio.hourly.checked=mode==='hourly';radio.fixed.checked=mode==='fixed';rate.value=mode==='hourly'&&p?.mode==='hourly'?MetaPresentation.moneyField(p.amount_cents):'';}
 function pickMode(mode){const p=state.workplaces.find(r=>r.id===select.value);radio.hourly.checked=mode==='hourly';radio.fixed.checked=mode==='fixed';rate.value=mode==='hourly'&&p?.mode==='hourly'?MetaPresentation.moneyField(p.amount_cents):'';preview();}
 function termsChangeOf(){
  const p=state.workplaces.find(r=>r.id===select.value),mode=chosenMode();if(complete||launched||!p||!mode)return null;
  if(mode==='hourly')return mode!==p.mode||MetaPresentation.moneyCents(rate.value)!==p.amount_cents?{mode,amount:rate.value}:null;
  return mode!==p.mode?{mode,amount:amount.value.trim()||'0'}:null;
 }
 select.addEventListener('input',resetMode);resetMode();
 for(const input of [select,start,end,amount,tickets,rate])input.addEventListener('input',preview);preview();
 select.addEventListener('change',suggestDue);suggestDue();
 centralDialogAction=()=>centralCommand({...(complete?{}:termsChange(state.workplaces.find(r=>r.id===select.value),termsChangeOf())),entity:'agenda',action:complete?'complete':'edit',id:job.id,revision:job.revision,workplace_id:select.value,date:date.value,payment_date:payment.value,start_time:start.value,end_time:end.value,amount:amount.value,closed_total:tickets.closest('label').hidden?'':tickets.value,...(complete?{service:service.value,duration:duration.closest('label').hidden?'':duration.value}:{})});text('central-submit',complete?'Registrar a receber':'Salvar detalhes');$('central-dialog').showModal();
}
// Rei 2: uma atualização que não veio desta aba (consulta, outra aba, relógio) não apaga um editor aberto em "Esperando você"
// ("Outro valor", "Mudar data", a confirmação de cancelamento ou a edição de um cartão): o número de confirmações muda na hora e a
// lista é redesenhada quando o editor fecha. A ação desta aba redesenha sempre.
let centralDeferred=false;
const centralEditing=list=>!!list.querySelector?.('.inline-confirm,.proposal-editor');
function renderCentral(){
 const list=$('due-list');
 const jobs=state.schedule.filter(j=>MetaPresentation.agendaNeedsAction(j,state.ledger,state.workplaces)&&(j.date<state.date||MetaPresentation.inclusiveDays(j.date,state.date)<=4&&(j.state==='possible'||!j.start_time)));
 const proposals=state.pending_proposals||[];const count=state.due.length+jobs.length+proposals.length;
 text('due-count',count+' '+(count===1?'confirmação':'confirmações'));text('pending-badge',count+' esperando você');
 if(typeof ReiSync!=='undefined'&&ReiSync.passive()&&centralEditing(list)){centralDeferred=true;return;}
 centralDeferred=false;list.replaceChildren();
 if(!count){const empty=node('div','central-empty');empty.append(node('span','empty-check','✓'),node('div','','Tudo em dia. Bom trabalho, '+state.owner+'.'));const next=state.ledger.filter(r=>['pending','scheduled'].includes(r.status)&&r.due_on>state.date).sort((a,b)=>a.due_on.localeCompare(b.due_on))[0];if(next)empty.append(node('small','muted-note','Próximo pagamento: '+next.source+' · '+dateLabel(next.due_on)+'. Você também pode confirmar antecipadamente nos registros.'));list.append(empty);}
 for(const row of state.due){const card=node('article','confirmation-card');card.dataset.entryId=row.id;const head=node('div','confirmation-head');head.append(node('strong','',row.source),node('strong','confirmation-value',cash(row.amount_cents)));card.append(head,statusBadge(MetaPresentation.status(row,state.date)),node('small','',MetaPresentation.categoryLabel(row)+' · '+row.label+' · previsto '+dateLabel(row.due_on)),paymentControls(row),centralButton(row.notes?'Ver / editar notas':'Adicionar notas',()=>openEntryNotes(row)));if(row.notes)card.append(node('small','entry-note-preview',row.notes));list.append(card);}
 for(const job of jobs){const card=node('article','confirmation-card');card.append(node('strong','',job.place+' · '+dateLabel(job.date)),statusBadge(MetaPresentation.scheduleStatus(job,state)),node('small','',job.date<state.date?(MetaPresentation.agendaUsesShift(job,state.workplaces)?'Como foi o turno?':'Registre o valor do trabalho'):job.state==='possible'?'Possibilidade próxima · defina seu próximo passo':'Trabalho confirmado · horário a reconfirmar'),scheduleControls(job));list.append(card);}
 for(const p of proposals){const card=node('article','confirmation-card');card.append(node('small','muted-note','Do assistente · aguarda sua confirmação'),renderProposal(p));list.append(card);}
}
async function applyCentralProposal(p,amounts){
 if(centralBusy)return;centralBusy=true;centralEpoch++;const before=centralSnapshot();
 if(p.kind==='receive')optimisticCommand({action:'receive',id:p.entry_id,date:p.date,amount:amounts?.[0]||p.amounts?.[0]});
 state.pending_proposals=(state.pending_proposals||[]).filter(r=>r.id!==p.id);state.__optimistic=true;updateEverywhere();
 try{const result=await api('/api/apply',{id:p.id,revision:p.revision||0,...(amounts?{amounts}:{})});centralBusy=false;syncApply(result.state,'action');centralNotice(result.message,result,before);}
 catch(error){centralBusy=false;syncRestore(before);try{const canonical=await api('/api/state');if(!centralBusy)syncApply(canonical,'action');}catch{}
  if(error.cancelled){toast('Nada foi gravado. O cartão segue na conversa para confirmar ou descartar.');
   // Esc ou "Voltar" na pergunta: o foco volta ao "Confirmar" do cartão redesenhado ou, sem ele, ao campo do chat (não ao corpo da página).
   // O cartão pode estar no chat e em "Esperando você" ao mesmo tempo: vale o visível, de preferência o da conversa.
   setTimeout(()=>{const cards=[...document.querySelectorAll('[data-proposal-id]')].filter(n=>n.dataset.proposalId===String(p.id));
    const visible=n=>!n.getClientRects||n.getClientRects().length>0;
    const card=cards.find(n=>n.closest?.('#messages')&&visible(n))||cards.find(visible);
    const target=[...(card?.querySelectorAll('button')||[])].find(b=>/^Confirmar/.test(b.textContent));
    target?.focus?.();
    if(!target||(document.activeElement!==undefined&&document.activeElement!==target))document.getElementById('message-input')?.focus?.();},60);
   return;}
  toast(error.message+' Confira o painel antes de repetir.',true);}
 finally{syncFlush();}
}
document.addEventListener('DOMContentLoaded',()=>{
 if(typeof MutationObserver==='function'){const list=$('due-list');new MutationObserver(()=>{if(centralDeferred&&state&&!centralEditing(list))renderCentral();}).observe(list,{childList:true,subtree:true});}
 $('pending-badge').addEventListener('click',()=>{showView('confirmations');$('central-title').focus({preventScroll:true});});
 $('central-form').addEventListener('submit',e=>{e.preventDefault();if(centralDialogAction)centralDialogAction();});
});
