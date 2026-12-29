let selectedAgendaId=null;
function initializeWork(){
 for(const id of ['shift-button','schedule-job']){const old=$(id),copy=old.cloneNode(true);old.replaceWith(copy);copy.addEventListener('click',id==='shift-button'?openProductShift:openSchedule);}
 const old=$('shift-form'),form=old.cloneNode(true);old.replaceWith(form);
 form.querySelector('.close-dialog').addEventListener('click',()=>$('shift-dialog').close());
 const payment=centralField(form,'Previsão de recebimento','date','','shift-payment-date');payment.required=true;
 const agreed=centralField(form,'Valor combinado deste turno (R$)','text','','shift-agreed');MetaPresentation.moneyInput(agreed);
 const tickets=centralField(form,'Total das comandas registradas (R$)','text','','shift-closed-total');tickets.inputMode='decimal';tickets.readOnly=true;
 const photo=centralButton('Enviar foto das comandas',()=>{$('shift-dialog').close();toggleAssistant(true);$('message-input').value='Confira os totais finais destas comandas do turno e prepare o lançamento para eu confirmar.';$('photo-input').click();});photo.id='shift-photo';
 const preview=node('div','closing-preview');preview.id='shift-preview';preview.setAttribute('aria-live','polite');form.insertBefore(payment.closest('label'),$('shift-submit'));form.insertBefore(agreed.closest('label'),$('shift-submit'));form.insertBefore(tickets.closest('label'),$('shift-submit'));form.insertBefore(photo,$('shift-submit'));form.insertBefore(preview,$('shift-submit'));
 $('shift-place').addEventListener('change',()=>{updateShiftPlace();previewProductShift();});for(const id of ['shift-date','shift-time','shift-closed-total','shift-payment-date','shift-fixed','shift-agreed'])$(id).addEventListener('input',previewProductShift);$('shift-date').addEventListener('change',()=>{if(!state.active_shift)updateShiftPlace();});
 form.addEventListener('submit',async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;try{await directAction(shiftPayload());$('shift-dialog').close();selectedAgendaId=null;}catch(error){toast(error.message,!error.cancelled);}finally{b.disabled=false;}});
 renderShift=renderLiveShift;renderLedger=renderCompactRecords;
 const field=node('label','field','Mês');const month=node('input');month.type='month';month.id='filter-month';field.append(month);document.querySelector('.filter-grid').append(field);month.addEventListener('change',event=>{event.stopPropagation();if(!month.value)return;$('filter-from').value=month.value+'-01';$('filter-to').value=MetaInsights.addDays(MetaInsights.addDays(month.value+'-01',32).slice(0,7)+'-01',-1);$('filter-undated').checked=$('filter-basis').value==='payment';filterDirty=true;loadReport(readFilters()).catch(()=>{});});
 document.body.append(template('<dialog id="schedule-dialog"><form id="schedule-form"><div class="dialog-heading"><h2>Agendar freelance</h2><button class="close-dialog" type="button" aria-label="Fechar">×</button></div><label class="field">Situação do trabalho<select id="agenda-state"><option value="confirmed">Confirmado</option><option value="possible">Possibilidade</option></select></label><label class="field">Empresa<select id="agenda-place"></select></label><fieldset class="choice-field" id="agenda-pay" hidden><legend>Como paga?</legend><div class="choice-row"><label class="choice"><input type="radio" name="agenda-mode" value="hourly"><span>Por hora</span></label><label class="choice"><input type="radio" name="agenda-mode" value="fixed"><span>Valor fixo</span></label></div></fieldset><label class="field" id="agenda-rate-field" hidden>Valor da hora (R$)<input id="agenda-rate" data-money inputmode="decimal" placeholder="80,00" autocomplete="off"></label><p class="muted-note pay-line" id="agenda-pay-note" aria-live="polite" hidden></p><label class="field">Data do trabalho<input id="agenda-date" type="date" required></label><label class="field">Chegada prevista (opcional)<input id="agenda-time" type="time"></label><label class="field" id="agenda-amount-field">Valor combinado (opcional, R$)<input id="agenda-amount" data-money inputmode="decimal" autocomplete="off" placeholder="Ex.: 180,00"></label><label class="field">Previsão de recebimento<input id="agenda-payment" type="date"></label><p class="muted-note" id="agenda-rule">Só um valor confirmado com data de pagamento entra na projeção oficial. Possibilidades ficam separadas.</p><p id="schedule-error" role="alert" hidden></p><button class="button primary full" type="submit">Salvar agendamento</button></form></dialog>'));
 $('schedule-dialog').querySelector('.close-dialog').addEventListener('click',()=>$('schedule-dialog').close());
 $('agenda-place').addEventListener('change',e=>{if(e.target.value!=='__new__'){updateAgendaPay(true);return;}e.target.value='';updateAgendaPay(true);agendaPlaceWaiting=true;openClientDialog({category:'freelance',lockCategory:true});});
 for(const input of document.querySelectorAll('input[name="agenda-mode"]'))input.addEventListener('change',()=>pickAgendaMode(input.value));
 $('agenda-state').addEventListener('change',()=>updateAgendaPay());for(const id of ['agenda-amount','agenda-rate'])$(id).addEventListener('input',()=>updateAgendaPay());
 $('schedule-form').addEventListener('submit',submitSchedule);
 if(state){renderShift();if(incomeReport)renderLedger(incomeReport.rows);}setInterval(()=>{if(state?.active_shift)renderLiveShift();},1000);
}
async function submitSchedule(e){
 e.preventDefault();const button=e.submitter;button.disabled=true;try{
  // A troca da forma vai no próprio agendamento, numa transação só no servidor (issue #45).
  const place=agendaPlaceRow();
  $('schedule-error').hidden=true;
  // Recusa do servidor ou "Voltar" na pergunta "É o mesmo trabalho?": o diálogo fica aberto com o que foi digitado e a mensagem nele.
  const saved=await centralCommand({...termsChange(place,agendaPayChange()),entity:'agenda',action:'create',state:$('agenda-state').value,workplace_id:$('agenda-place').value,date:$('agenda-date').value,start_time:$('agenda-time').value,amount:$('agenda-amount').value,payment_date:$('agenda-payment').value},message=>{$('schedule-error').textContent=message;$('schedule-error').hidden=false;});
  if(saved)$('schedule-dialog').close();}catch(error){toast(error.message,true);}finally{button.disabled=false;}}
let agendaPlaceWaiting=false;
const centsText=cents=>MetaPresentation.moneyField(cents);
// "Como paga?" no agendamento (issue #45): vem marcada a forma do cadastro do cliente. Por hora pede o valor da hora e segue pelo
// turno; valor fixo pede o valor fechado. Trocar a forma (ou o valor da hora) muda o cadastro dali em diante, sem mexer no que já foi lançado.
function agendaPlaceRow(){return state.workplaces.find(p=>p.id===$('agenda-place').value)||null;}
function agendaPayChange(){
 const place=agendaPlaceRow(),mode=place?radioValue('agenda-mode'):'';if(!mode)return null;
 if(mode==='hourly')return mode!==place.mode||MetaPresentation.moneyCents($('agenda-rate').value)!==place.amount_cents?{mode,amount:$('agenda-rate').value}:null;
 return mode!==place.mode?{mode,amount:$('agenda-amount').value.trim()||'0'}:null;
}
// Troca da forma no agendamento: o valor do cadastro só volta preenchido na forma do cadastro.
function pickAgendaMode(mode){
 const place=agendaPlaceRow();
 $('agenda-rate').value=mode==='hourly'&&place?.mode==='hourly'?centsText(place.amount_cents):'';
 updateAgendaPay();
}
function updateAgendaPay(reset=false){
 const place=agendaPlaceRow();
 if(reset){setRadio('agenda-mode',place?place.mode:'');$('agenda-rate').value=place?.mode==='hourly'?centsText(place.amount_cents):'';}
 // O valor do cadastro fica só como sugestão: com valor, a previsão de recebimento passa a ser obrigatória.
 $('agenda-amount').placeholder=place?.mode==='fixed'&&place.amount_cents?'Ex.: '+centsText(place.amount_cents)+' (valor do cadastro)':'Ex.: 180,00';
 const mode=place?radioValue('agenda-mode'):'',hourly=mode==='hourly',change=agendaPayChange(),note=$('agenda-pay-note');
 $('agenda-pay').hidden=!place;$('agenda-rate-field').hidden=!hourly;$('agenda-rate').required=hourly;
 // Por hora não tem valor fechado: o valor sai do turno.
 $('agenda-amount-field').hidden=hourly;if(hourly)$('agenda-amount').value='';
 $('agenda-place').required=$('agenda-state').value==='confirmed';$('agenda-payment').required=$('agenda-state').value==='confirmed'&&!!$('agenda-amount').value.trim();
 note.hidden=!place;note.textContent=!place?'':change?'Isso muda a forma de pagamento de '+place.name+' daqui em diante: este e os próximos trabalhos seguem a nova forma. O que já foi lançado não muda.':hourly?'Por hora: no dia, o turno soma as horas trabalhadas.':'Valor fixo: com o valor e a previsão de recebimento, o trabalho fica aguardando o recebimento, sem turno.';
}
// A agenda é só de freelance: os clientes de projeto não aparecem aqui.
function fillAgendaPlaces(selectedId){const select=$('agenda-place');select.replaceChildren(node('option','','Local a definir'));select.options[0].value='';for(const place of state.workplaces.filter(p=>MetaPresentation.clientCategory(p)==='freelance')){const option=node('option','',place.name);option.value=place.id;select.append(option);}const add=node('option','','+ Novo cliente de freelance');add.value='__new__';select.append(add);select.value=selectedId||'';updateAgendaPay(true);}
function clockTime(iso){return new Date(iso).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit',timeZone:'America/Sao_Paulo'}).replace(':','h');}
function timeRange(d){return 'Iniciado '+clockTime(d.started_at)+(d.ended_at?' · finalizado '+clockTime(d.ended_at):' · em andamento');}
function openClosedTickets(row){
 const d=row.shift_detail;let dlg=$('closed-tickets-dialog');
 if(!dlg){document.body.append(template('<dialog id="closed-tickets-dialog"><div class="dialog-heading"><h2>Comandas do turno</h2><button class="close-dialog" type="button" aria-label="Fechar">×</button></div><div id="closed-tickets-body"></div></dialog>'));dlg=$('closed-tickets-dialog');dlg.querySelector('.close-dialog').addEventListener('click',()=>dlg.close());}
 const body=$('closed-tickets-body');body.replaceChildren(node('p','',row.source+' · '+row.label+' · '+timeRange(d)));
 const items=d.tickets.map(t=>{const time=new Date(t.created_at).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit',timeZone:'America/Sao_Paulo'});const li=node('li','',time+' · '+cash(t.total_cents));const del=node('button','button','Cancelar');del.type='button';del.addEventListener('click',async()=>{if(!confirm('Cancelar a comanda de '+time+' · '+cash(t.total_cents)+'?'))return;del.disabled=true;try{await directAction({kind:'ticket_delete',ticket_id:t.id});dlg.close();}catch(error){toast(error.message,true);del.disabled=false;}});li.append(' ',del);return li;});
 if(items.length)body.append(node('ol','ticket-items',''));body.querySelector('.ticket-items')?.replaceChildren(...items);
 if(!items.length)body.append(node('p','muted-note','Nenhuma comanda registrada neste turno.'));
 const form=node('form','ticket-entry');const input=node('input','');input.type='text';input.placeholder='Valor total da comanda (R$)';MetaPresentation.moneyInput(input);const time=node('input','');time.type='time';time.required=true;time.setAttribute('aria-label','Horário de fechamento da comanda');const button=node('button','button primary','Adicionar comanda');button.type='submit';form.append(input,time,button);
 form.addEventListener('submit',async e=>{e.preventDefault();button.disabled=true;try{await directAction({kind:'tickets',shift_id:row.shift_id,amounts:[input.value],ticket_times:[time.value]});dlg.close();}catch(error){toast(error.message,true);}finally{button.disabled=false;}});
 body.append(form);dlg.showModal();
}
function openShiftDetail(row){
 const d=row.shift_detail;let dlg=$('shift-detail-dialog');
 if(!dlg){document.body.append(template('<dialog id="shift-detail-dialog"><div class="dialog-heading"><h2>Como este turno foi calculado</h2><button class="close-dialog" type="button" aria-label="Fechar">×</button></div><div id="shift-detail-body"></div></dialog>'));dlg=$('shift-detail-dialog');dlg.querySelector('.close-dialog').addEventListener('click',()=>dlg.close());}
 const body=$('shift-detail-body'),h=Math.floor(d.minutes/60),m=String(d.minutes%60).padStart(2,'0');
 const items=d.tickets.map(t=>{const time=new Date(t.created_at).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit',timeZone:'America/Sao_Paulo'});return node('li','',time+' · '+cash(t.total_cents));});
 body.replaceChildren(node('p','',row.source+' · '+row.label),node('p','',timeRange(d)),node('p','',d.fixed_cents?'Valor fixo combinado: '+cash(d.fixed_cents):'Tempo: '+h+'h'+m+' × '+cash(d.rate_cents)+'/h = '+cash(d.hourly_cents)));
 if(items.length)body.append(node('strong','','Comandas'),node('ol','ticket-items',''));else body.append(node('p','muted-note','Nenhuma comanda registrada neste turno.'));
 if(items.length)body.querySelector('.ticket-items').replaceChildren(...items);
 body.append(node('p','','Soma das comandas: '+cash(d.sales_cents)+' '+MetaPresentation.commissionFormula(d.commission_divisor)+' = '+cash(d.commission_cents)+' de comissão.'),node('strong','','Total do turno: '+cash(d.total_cents)));
 dlg.showModal();
}
function openSchedule(){
 $('schedule-form').reset();$('schedule-error').hidden=true;agendaPlaceWaiting=false;fillAgendaPlaces('');$('agenda-date').value=state.date;$('agenda-place').required=true;$('schedule-dialog').showModal();
}
function fixedShift(shift){return !!shift&&shift.fixed_cents>0&&!shift.rate_cents;}
function shiftPayload(){
 const active=state.active_shift;
 const payload={kind:active?'close':'start',date:$('shift-date').value,[active?'end_time':'start_time']:$('shift-time').value,workplace_id:$('shift-place').value,fixed_amount:$('shift-fixed').value,expected_end:active?null:$('shift-expected').value};
 if(!active){
  // O vínculo com a agenda só vale para o local e a data do trabalho escolhido; trocar o cliente ou a data faz um turno avulso.
  const job=selectedAgendaId?state.schedule.find(j=>j.id===selectedAgendaId):null;
  if(job&&job.workplace_id===payload.workplace_id&&job.date===payload.date)payload.agenda_id=selectedAgendaId;
  return payload;
 }
 payload.payment_date=$('shift-payment-date').value;if(active.workplace_id==='rt166')payload.closed_total=$('shift-closed-total').value||'0';
 // O valor combinado só segue quando foi corrigido no fechamento; sem mudança, o turno fica como foi iniciado.
 if(fixedShift(active)&&centralMoney($('shift-agreed').value)!==active.fixed_cents)payload.agreed_amount=$('shift-agreed').value;
 return payload;
}
function openProductShift(fromAgenda=false){
 // Botão geral: qualquer cliente e qualquer data, sem trabalho da agenda escolhido sozinho (issue #58). Pela agenda, o trabalho dela.
 if(fromAgenda!==true)selectedAgendaId=null;
 const active=state.active_shift;const job=active||!selectedAgendaId?null:MetaPresentation.shiftJob(state,selectedAgendaId);
 // O vínculo só segue para um trabalho que ainda espera o turno e tem local: escolha antiga ou já resolvida é descartada.
 selectedAgendaId=job?.workplace_id?job.id:null;
 if(job?.workplace_id)$('shift-place').value=job.workplace_id;
 if(active)$('shift-place').value=active.workplace_id;
 for(const id of ['shift-dialog-title','shift-submit'])text(id,active?'Encerrar turno':'Iniciar turno');text('shift-time-label',active?'Hora real da saída':'Hora real da chegada');$('shift-location-fields').hidden=!!active;$('shift-place').required=!active;$('expected-end-field').hidden=!!active;$('shift-date').value=state.date;$('shift-time').value=new Date().toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit',timeZone:'America/Sao_Paulo'});updateShiftPlace();
 const agreed=job?MetaPresentation.shiftJobCents(job,state.ledger):null;
 if(agreed){$('shift-fixed').value=MetaPresentation.moneyField(agreed);}
 // Pago antes: o encerramento lança só o que faltar para o valor das horas (decisão 5), como diz a agenda.
 if(job?.awaiting_shift&&selectedAgendaId)text('shift-rule','Já recebido ('+cash(agreed)+'). O encerramento lança só o que faltar para o valor das horas.');
 $('shift-agreed').closest('label').hidden=!fixedShift(active);// O valor do turno e hoje: se já houver lançamento do mesmo cliente e dia, a pergunta "É o mesmo trabalho?" decide (issue #58).
 $('shift-agreed').value=fixedShift(active)?MetaPresentation.moneyField(active.fixed_cents):'';
 $('shift-payment-date').closest('label').hidden=!active;$('shift-payment-date').required=!!active;$('shift-payment-date').value=state.date;
 const rt=active?.workplace_id==='rt166';$('shift-closed-total').closest('label').hidden=!rt;$('shift-photo').hidden=!rt;$('shift-closed-total').value=rt?MetaPresentation.moneyField(active.sales_cents):'';previewProductShift();$('shift-dialog').showModal();
}
function previewProductShift(){
 const s=state.active_shift,box=$('shift-preview');box.replaceChildren();if(!s)return;
 let end=new Date($('shift-date').value+'T'+$('shift-time').value+':00-03:00'),start=new Date(s.started_at);if(end<start&&$('shift-date').value===s.started_at.slice(0,10))end=new Date(end.getTime()+86400000);
 const minutes=Math.floor((end-start)/60000);if(!Number.isFinite(minutes)||minutes<1||minutes>2160){box.append(node('p','','Confira a chegada e a saída. O turno pode passar da meia-noite.'));return;}
 const corrected=fixedShift(s)?centralMoney($('shift-agreed').value):NaN;
 const wage=(corrected>0?corrected:s.fixed_cents)||Math.round(minutes*s.rate_cents/60),totalSales=s.workplace_id==='rt166'?Math.max(0,centralMoney($('shift-closed-total').value)||0):0,commission=s.commission_divisor?Math.round(totalSales/s.commission_divisor):0;
 box.append(node('b','',Math.floor(minutes/60)+'h'+String(minutes%60).padStart(2,'0')+' de trabalho'),node('p','',s.rate_cents?cash(wage)+' pelas horas':cash(wage)+' pelo valor fechado'));
 if(s.workplace_id==='rt166')box.append(node('p','',cash(totalSales)+' de comandas '+MetaPresentation.commissionFormula(s.commission_divisor)+' = '+cash(commission)+' de comissão'),node('small','','O campo é o total final do turno, incluindo as comandas já registradas. Ele não soma as mesmas comandas duas vezes.'));
 // Trabalho da agenda já pago antes: entra a receber só o que falta para o total (o recebido fica como está).
 const agendaJob=s.agenda_id&&(state.schedule||[]).find(j=>j.id===s.agenda_id),paid=agendaJob?(state.ledger||[]).find(r=>r.id===agendaJob.entry_id&&r.status==='received'):null;
 // O total é o que o encerramento grava (decisões 3 e 5): o maior entre o turno e o já lançado do trabalho (o pago e os restantes dele).
 const family=paid?(state.ledger||[]).filter(r=>r.status!=='cancelled'&&(r.id===paid.id||paid.job&&r.job===paid.job)):[],launched=family.reduce((t,r)=>t+r.amount_cents,0);
 const received=family.filter(r=>r.status==='received').reduce((t,r)=>t+r.amount_cents,0),total=Math.max(wage+commission,launched),left=Math.max(0,total-received);
 if(paid)box.append(node('strong','closing-value',cash(total)+' no total; '+(left?cash(left)+' a receber':'nada a receber')),node('small','','Os '+cash(received)+' já recebidos ficam como estão.'));
 else box.append(node('strong','closing-value',cash(wage+commission)+' a receber'),node('small','','A entrada só vira recebida quando você confirmar o pagamento.'));
}
function renderLiveShift(){
 const s=state.active_shift,box=$('shift-content');if(!s){box.replaceChildren(node('p','muted-note','Escolha o trabalho ao começar: freelance ou projeto pago por hora. O contador usa a forma de pagamento cadastrada; comissão por comanda só no cliente que tem comissão.'));text('shift-title','Seu turno');text('shift-button','Iniciar turno');updateTicketPanel(null);return;}
 const elapsed=Math.max(0,Math.floor((Date.now()-Date.parse(s.started_at))/1000)),minutes=Math.floor(elapsed/60),wage=s.fixed_cents||Math.round(minutes*s.rate_cents/60),total=wage+s.commission_cents;
 text('shift-title','Ao vivo · '+s.source);text('shift-button','Encerrar turno');box.replaceChildren();const line=node('div','live-shift'),clock=node('strong','live-clock'),fixed=fixedShift(s);
 // Valor fixo (issue #45): o relógio só registra o tempo; o valor é o combinado e não cresce por minuto.
 if(fixed)clock.append(node('small','live-clock-label','Tempo registrado'));
 clock.append(node('span','',Math.floor(elapsed/3600)+'h '+String(Math.floor(elapsed%3600/60)).padStart(2,'0')+'m '+String(elapsed%60).padStart(2,'0')+'s'));
 line.append(clock,node('strong','live-value',cash(total)));
 const commission=s.commission_divisor||s.commission_cents>0,split=node('div','live-split',s.category==='project'?'Projeto por hora: '+Math.floor(minutes/60)+'h'+String(minutes%60).padStart(2,'0')+' × '+cash(s.rate_cents)+'/h = '+cash(total):fixed?'Valor combinado (fixo): '+cash(wage)+(commission?' + comissão: '+cash(s.commission_cents)+' = total: '+cash(total):''):'Horas: '+cash(wage)+' + comissão: '+cash(s.commission_cents)+' = total: '+cash(total));
 box.append(line,split,node('p','muted-note',fixed?'Valor fechado: o tempo fica registrado e não muda o valor · fora das metas até o fechamento.':'Estimativa atualizada por minuto · fora das metas até o fechamento.'));
 // Projeto não tem comandas. Na meta do mês, projeto conta a partir de jan/2027 (#91): antes, a linha é só do freelance.
 if((s.category!=='project'||MetaPresentation.projectsInMonthly(state.month))&&state.monthly_gap_cents>0)box.append(node('p','shift-coverage','Este turno equivale a '+Math.min(100,total/state.monthly_gap_cents*100).toFixed(1).replace('.',',')+'% do que falta no mês na projeção.'));
 if(s.category!=='project')box.append(node('div','ticket-list',s.tickets.length+' comanda(s) · '+cash(s.sales_cents)+' fechados · '+cash(s.commission_cents)+' de comissão.'));
 updateTicketPanel(s);
}
function updateTicketPanel(s){
 let host=$('ticket-entry-host');
 if(!host){host=node('div','ticket-entry');host.id='ticket-entry-host';$('shift-content').after(host);}
 if(!s||s.workplace_id!=='rt166'){host.hidden=true;return;}
 host.hidden=false;
 if(!host.querySelector('form')){
  const form=node('form','ticket-form');
  const input=node('input');input.type='text';MetaPresentation.moneyInput(input);input.placeholder='Valor da comanda (R$)';input.setAttribute('aria-label','Valor da comanda com os 10%');input.style.cssText='font-size:16px;min-height:44px;flex:1;';
  const button=node('button','button primary','Adicionar comanda');button.type='submit';button.style.minHeight='44px';
  form.append(input,button);
  form.addEventListener('submit',async e=>{e.preventDefault();const cents=centralMoney(input.value);if(!Number.isFinite(cents)||cents<=0){toast('Informe o valor da comanda.',true);return;}button.disabled=true;try{await directAction({kind:'tickets',amounts:[input.value]});input.value='';}catch(err){toast(err.message,true);}finally{button.disabled=false;}});
  host.append(form,node('ol','ticket-items',''),node('small','ticket-note',''));
 }
 const list=host.querySelector('.ticket-items');
 list.replaceChildren(...s.tickets.map(t=>{const time=new Date(t.created_at).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit',timeZone:'America/Sao_Paulo'});return node('li','',time+' · '+cash(t.total_cents)+(s.commission_divisor?' · comissão '+cash(Math.round(t.total_cents/s.commission_divisor)):''));}));
 host.querySelector('.ticket-note').textContent='Comissão = valor '+MetaPresentation.commissionFormula(s.commission_divisor)+' por comanda. Total do turno: '+cash(s.commission_cents)+' de comissão sobre '+cash(s.sales_cents)+'.';
}
function renderCompactRecords(rows){
 const root=$('ledger');root.replaceChildren();text('ledger-count',rows.length+' lançamentos');
 if(!rows.length){root.append(node('p','muted-note','Nenhum registro neste período. Ajuste os filtros ou use o + para registrar um trabalho.'));return;}
 const pending=rows.filter(r=>['pending','scheduled'].includes(r.status));root.append(node('h3','record-group-title','Aguardando · '+cash(pending.reduce((n,r)=>n+r.amount_cents,0))));if(!pending.length)root.append(node('p','muted-note','Nenhum pagamento aguardando neste filtro.'));for(const row of pending)root.append(recordRow(row));
 const months=[...new Set(rows.filter(r=>r.status==='received').map(r=>r.received_on.slice(0,7)))].sort().reverse();for(const month of months){const group=node('details','record-month');const entries=rows.filter(r=>r.status==='received'&&r.received_on.slice(0,7)===month),summary=node('summary','',MetaInsights.monthName(month)+' '+month.slice(0,4)+' · '+cash(entries.reduce((n,r)=>n+r.amount_cents,0))+' · '+entries.length+' recebimento(s)');group.append(summary);for(const row of entries)group.append(recordRow(row));root.append(group);}
 const cancelled=rows.filter(r=>r.status==='cancelled');if(cancelled.length){const group=node('details','record-month');group.append(node('summary','','Cancelados · '+cancelled.length+' · preservados no histórico'));for(const row of cancelled)group.append(recordRow(row));root.append(group);}
}
function recordRow(row){
 const item=node('article','record-row');item.dataset.entryId=row.id;const description=node('div','record-description');description.append(node('strong','',row.source),node('small','',MetaPresentation.categoryLabel(row)+' · '+row.label),node('small','',row.status==='received'?(row.received_date_exact?'Recebido '+dateLabel(row.received_on):'Dia do crédito não informado · posição '+dateLabel(row.received_on)):row.status==='cancelled'?'Cancelado · fora das metas':'Pagamento '+dateLabel(row.due_on)));const value=node('div','record-value');value.append(node('strong','',cash(row.amount_cents)),statusBadge(MetaPresentation.status(row,state.date)));item.append(description,value);
 if(row.shift_detail&&row.shift_detail.started_at)description.append(node('small','',timeRange(row.shift_detail)));if(row.notes)description.append(node('small','entry-note-preview',row.notes));
 const actions=node('div','record-actions');if(row.shift_detail)actions.append(centralButton('Detalhes',()=>openShiftDetail(row)));if(row.shift_detail?.workplace_id==='rt166'&&row.shift_id&&row.status!=='cancelled')actions.append(centralButton('Comandas',()=>openClosedTickets(row)));if(['pending','scheduled'].includes(row.status))actions.append(centralButton('Recebi',()=>centralCommand({action:'receive',id:row.id,revision:row.revision}),true),centralButton('Confirmar com data',()=>openReceiptConfirmation(row)));actions.append(centralButton(row.notes?'Notas':'Adicionar notas',()=>openEntryNotes(row)));if(row.status!=='cancelled'){const menu=node('details','record-menu');const summary=node('summary','','•••');summary.setAttribute('aria-label','Ações do registro de '+row.source+' '+cash(row.amount_cents));const controls=paymentControls(row,false);controls.classList.add('record-popover');if(['pending','scheduled'].includes(row.status))controls.querySelector('button')?.remove();menu.append(summary,controls);actions.append(menu);}item.append(actions);return item;
}
document.addEventListener('DOMContentLoaded',initializeWork);
