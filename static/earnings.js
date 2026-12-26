/* Meus trabalhos e ganhos (issue #29): histórico por cliente ou local, por serviço ou projeto, tempo e rendimento,
 * acordo por cliente e exportação (planilha Excel gerada pelo servidor e PDF pela impressão do navegador).
 * Só o painel do dono: a consulta pública não carrega este arquivo. Os números vêm de /api/earnings, a mesma consulta que
 * gera a planilha, com os filtros aplicados na tela. Nada aqui grava lançamentos; só o acordo do cliente é salvo. */
const EARNINGS_NO_SERVICE='__sem_classificacao__';
let earningsReport=null,earningsClients=[],earningsSequence=0,earningsTimer=null,earningsScheduled=false,agreementEditing=null,agreementKey=null;
const earningsOwner=()=>!document.body.classList.contains('public-access');
const earningsDay=iso=>iso?iso.slice(8,10)+'/'+iso.slice(5,7)+'/'+iso.slice(0,4):'';
function earningsPeriod(){return document.querySelector('input[name="earnings-period"]:checked')?.value||'month';}
function earningsFilters(){
 const period=earningsPeriod(),filters={period,source:$('earnings-source').value,service:$('earnings-service').value,status:$('earnings-status').value,income_category:$('earnings-category').value,basis:$('earnings-basis').value,include_undated:$('earnings-undated').checked};
 if(period==='range')Object.assign(filters,{from:$('earnings-from').value,to:$('earnings-to').value});
 return filters;
}
function earningsExportReady(ready){for(const id of ['earnings-xlsx','earnings-print'])$(id).disabled=!ready;}
// A tela mostra exatamente o resultado de `report`: nenhuma consulta agendada, em curso ou com erro depois dele.
function earningsShowing(report,sequence){return !!report&&earningsReport===report&&sequence===earningsSequence&&!earningsScheduled&&!$('earnings-view').hasAttribute('aria-busy')&&$('earnings-error').hidden;}
async function loadEarnings(){
 if(typeof state==='undefined'||!state||!earningsOwner())return;
 clearTimeout(earningsTimer);earningsScheduled=false;
 const filters=earningsFilters(),sequence=++earningsSequence;
 $('earnings-range').hidden=filters.period!=='range';
 // Valores sem data exata: entram pelo mês conhecido deles (earnings.undated_month); a opção só muda algo com período limitado.
 $('earnings-undated-field').hidden=filters.period==='all';
 // Enquanto a tela não mostra o resultado destes filtros, nada é exportado: os arquivos sempre batem com a tela.
 earningsExportReady(false);$('earnings-error').hidden=true;
 if(filters.period==='range'&&(!filters.from||!filters.to)){earningsReport=null;clearEarnings();text('earnings-caption','Escolha o início e o fim do período.');return;}
 $('earnings-view').setAttribute('aria-busy','true');text('earnings-caption','Consultando seus trabalhos…');
 try{
  const report=await api('/api/earnings',filters);if(sequence!==earningsSequence)return;
  // Filtro trocado enquanto esta consulta voltava (consulta nova agendada): a tela mostra esta, mas nada é exportado até a nova.
  earningsReport=report;if(renderEarnings()!==false&&!earningsScheduled)earningsExportReady(true);
 }catch(error){
  if(sequence!==earningsSequence)return;
  // Nada de números de uma consulta anterior na tela: eles podem incluir um lançamento já desfeito.
  earningsReport=null;clearEarnings();
  $('earnings-error').hidden=false;text('earnings-error',error.message);
  text('earnings-caption','Não foi possível carregar a consulta. Ajuste os filtros para tentar de novo.');
 }finally{if(sequence===earningsSequence)$('earnings-view').removeAttribute('aria-busy');}
}
// A exportação fica desligada desde o instante da mudança até a tela mostrar o resultado novo.
function scheduleEarnings(delay=250){earningsExportReady(false);earningsScheduled=true;clearTimeout(earningsTimer);earningsTimer=setTimeout(loadEarnings,delay);}
// Devolve true quando a opção escolhida sumiu da lista (o único lançamento dela foi desfeito) e o filtro voltou a "Todos".
function fillEarningsOption(select,items,first){
 const chosen=select.value;select.replaceChildren(...first.map(([value,label])=>{const option=node('option','',label);option.value=value;return option;}));
 for(const name of items){const option=node('option','',name);option.value=name;select.append(option);}
 const kept=[...select.options].some(option=>option.value===chosen);select.value=kept?chosen:'';
 return !kept;
}
function clearEarnings(){
 for(const id of ['earnings-received','earnings-to-receive','earnings-total'])text(id,'—');
 for(const id of ['earnings-by-client','earnings-by-service','earnings-rows','earnings-stats'])$(id).replaceChildren();
 $('earnings-notes').hidden=true;text('earnings-count','');
 // Os acordos não dependem do período: continuam editáveis, só sem os valores da consulta.
 renderAgreements();
}
function earningsGroupLine(item){
 const row=node('div','company-result earnings-group'),title=node('div'),values=node('div','company-values');
 const facts=[item.count+(item.count===1?' trabalho':' trabalhos')];
 if(item.minutes)facts.push(MetaPresentation.hoursLabel(item.minutes)+' informadas');
 if(item.hourly_cents!==null)facts.push('média '+MetaPresentation.hourlyRateLabel(item.hourly_cents));
 title.append(node('strong','',item.name),node('small','',facts.join(' · ')));
 if(item.untimed_count)title.append(node('small','',item.untimed_count+' sem tempo informado'));
 if(item.cancelled_count)title.append(node('small','',item.cancelled_count+(item.cancelled_count===1?' cancelado, fora dos totais':' cancelados, fora dos totais')));
 values.append(node('small','','Recebido'),node('b','',cash(item.received_cents)));
 if(item.to_receive_cents)values.append(node('small','company-pending','A receber e agendado: '+cash(item.to_receive_cents)));
 row.append(title,values);return row;
}
function earningsDateLine(row){
 if(row.status==='cancelled')return 'Cancelado · fora dos totais';
 const parts=[];
 if(row.status==='received')parts.push(row.received_date_exact||!row.received_on?'Recebido em '+earningsDay(row.received_on):'Recebido em '+row.received_on.slice(5,7)+'/'+row.received_on.slice(0,4)+' (dia não informado)');
 else parts.push('Previsto para '+earningsDay(row.due_on));
 if(row.work_on)parts.push('trabalho em '+earningsDay(row.work_on));
 return parts.join(' · ');
}
function earningsEntryLine(row){
 const item=node('div','company-result earnings-row'),presentation=MetaPresentation.status(row,state.date),title=node('div'),values=node('div','company-values');
 item.dataset.status=presentation.key;item.dataset.entryId=row.id;
 title.append(node('strong','',row.source),node('small','',[row.label,row.service||'Sem classificação'].join(' · ')),node('small','',earningsDateLine(row)+' · '+MetaPresentation.durationLabel(row.duration_minutes)));
 values.append(node('b','',cash(row.amount_cents)),statusBadge(presentation));
 item.append(title,values);return item;
}
function earningsStats(t){
 const box=$('earnings-stats');box.replaceChildren();
 const waiting=t.projected_timed_cents-t.received_timed_cents;
 for(const [label,value,detail] of [
  ['Horas informadas',MetaPresentation.hoursLabel(t.minutes),t.timed_count+(t.timed_count===1?' trabalho com tempo':' trabalhos com tempo')],
  ['Média por hora do recebido',MetaPresentation.hourlyRateLabel(t.hourly_cents),t.received_minutes?cash(t.received_timed_cents)+' em '+MetaPresentation.hoursLabel(t.received_minutes):'Nenhum recebido com tempo informado'],
  ['Projeção com o que falta receber',MetaPresentation.hourlyRateLabel(t.projected_hourly_cents),waiting>0?'Inclui '+cash(waiting)+' ainda a receber':'Nada a receber com tempo informado'],
  ['Tempo não informado',t.untimed_count+(t.untimed_count===1?' trabalho':' trabalhos'),'Fora da média por hora (salário não entra)']]){
  const stat=node('div','earnings-stat');stat.append(node('span','',label),node('strong','',value),node('small','',detail));box.append(stat);
 }
}
function renderAgreements(){
 // Sem consulta na tela, os acordos vêm da última lista de clientes (acordo atualizado por state.workplaces), sem valores do período.
 const list=$('earnings-agreement-list'),values=!!earningsReport;
 const clients=values?earningsReport.clients:earningsClients.filter(client=>state.workplaces.some(p=>p.id===client.id)).map(client=>{const p=state.workplaces.find(r=>r.id===client.id);return {...client,payment_days:Number.isInteger(p.payment_days)?p.payment_days:null,agreement_notes:p.agreement_notes||''};});
 if(values)earningsClients=earningsReport.clients;
 list.replaceChildren();
 for(const [category,title] of [['freelance','Freelance'],['project','Projeto']]){
  const group=clients.filter(client=>client.category===category);if(!group.length)continue;
  list.append(node('h4','client-group-title',title));
  for(const client of group){
   const row=node('div','company-result earnings-agreement'),info=node('div'),amounts=node('div','company-values'),actions=node('div','earnings-actions');
   row.dataset.clientId=client.id;
   info.append(node('strong','',client.name),node('small','',client.pay_label),node('small','',MetaPresentation.agreementLabel(client.payment_days)));
   if(client.agreement_notes)info.append(node('small','entry-note-preview',client.agreement_notes));
   if(!values)amounts.append(node('small','','Valores do período indisponíveis'));
   else if(client.count){amounts.append(node('small','','No período'),node('b','',cash(client.received_cents)));if(client.to_receive_cents)amounts.append(node('small','company-pending','A receber: '+cash(client.to_receive_cents)));}
   else amounts.append(node('small','','Nenhum trabalho neste período'));
   const edit=node('button','button','Editar acordo');edit.type='button';edit.setAttribute('aria-label','Editar acordo de '+client.name);edit.addEventListener('click',()=>openAgreement(client));actions.append(edit);
   row.append(info,amounts,actions);list.append(row);
  }
 }
 if(!clients.length)list.append(node('p','muted-note',values||state.workplaces.length===0?'Nenhum cliente cadastrado. Cadastre em Empresas e ajustes, com a forma de pagamento.':'Os acordos aparecem quando a consulta carregar.'));
}
function renderEarnings(){
 const report=earningsReport,t=report.totals,captionText=MetaPresentation.earningsCaption(report);
 const goneSource=fillEarningsOption($('earnings-source'),report.options.sources,[['','Todos os clientes']]);
 const goneService=fillEarningsOption($('earnings-service'),report.options.services,[['','Todos os serviços e projetos'],[EARNINGS_NO_SERVICE,'Sem classificação']]);
 // O cliente ou serviço escolhido sumiu: a tela já mostra a consulta vazia dele e pede logo a de "Todos" (exportação desligada até lá).
 if(goneSource||goneService){earningsReport=null;clearEarnings();text('earnings-caption','O filtro escolhido não tem mais lançamentos. Mostrando todos…');scheduleEarnings(0);return false;}
 text('earnings-caption',captionText);
 text('earnings-received',cash(t.received_cents));text('earnings-to-receive',cash(t.to_receive_cents));text('earnings-total',cash(t.total_cents));
 const notes=[];
 if(t.cancelled_count)notes.push(t.cancelled_count+(t.cancelled_count===1?' lançamento cancelado':' lançamentos cancelados')+' ('+cash(t.cancelled_cents)+') ficam fora dos totais e continuam na lista.');
 if(report.undated.count)notes.push(report.undated.count+(report.undated.count===1?' valor sem data exata':' valores sem data exata')+' ('+cash(report.undated.cents)+') '+(report.undated.count===1?'entra':'entram')+' pelo mês conhecido. Desmarque "Incluir valores sem data exata" para deixá-los fora.');
 if(report.outside.count)notes.push(report.outside.count+(report.outside.count===1?' lançamento sem a data usada':' lançamentos sem a data usada')+' ('+cash(report.outside.cents)+') ficaram fora deste período. Escolha "Todo o histórico" para vê-los.');
 $('earnings-notes').hidden=!notes.length;text('earnings-notes',notes.join(' '));
 earningsStats(t);
 for(const [id,items,empty] of [['earnings-by-client',report.by_client,'Nenhum trabalho neste filtro.'],['earnings-by-service',report.by_service,'Nenhum trabalho neste filtro.']]){
  const box=$(id);box.replaceChildren(...items.map(earningsGroupLine));if(!items.length)box.append(node('p','muted-note',empty));
 }
 const rows=$('earnings-rows');rows.replaceChildren(...report.rows.map(earningsEntryLine));if(!report.rows.length)rows.append(node('p','muted-note','Nenhum lançamento neste filtro.'));
 text('earnings-count',report.rows.length+(report.rows.length===1?' lançamento':' lançamentos'));
 // Cabeçalho que só aparece na impressão (PDF): quem, quais filtros e quando.
 text('earnings-print-owner',state.owner||'');text('earnings-print-caption','Filtros: '+captionText);
 const made=new Date(report.generated_at);text('earnings-print-date','Gerado em '+made.toLocaleDateString('pt-BR',{timeZone:'America/Sao_Paulo'})+' às '+made.toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit',timeZone:'America/Sao_Paulo'})+' · previsto não é recebido');
 renderAgreements();
}
async function downloadEarnings(){
 if(!earningsReport)return;const button=$('earnings-xlsx'),report=earningsReport,sequence=earningsSequence;button.disabled=true;
 try{
  // A planilha é pedida com os filtros da consulta que está na tela (e o dia dela: se o dia virou, o servidor pede para atualizar).
  const response=await fetch('/api/earnings/xlsx',{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify({...report.filters,expected_date:report.date})});
  if(response.status===401){window.location.replace('/entrar');return;}
  if(!response.ok){let message='Não foi possível gerar a planilha. Tente de novo.';try{message=(await response.json()).error||message;}catch{}throw Error(message);}
  const blob=await response.blob(),name=/filename="([^"]+)"/.exec(response.headers.get('Content-Disposition')||'')?.[1]||'meus-trabalhos-e-ganhos.xlsx';
  const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=name;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);
  toast('Planilha gerada com os filtros da tela: '+MetaPresentation.earningsCaption(report)+'.');
 }catch(error){toast(error.message,true);}finally{
  // Só religa se a tela ainda mostra esta consulta. Filtros trocados durante o download deixam o botão com a consulta nova:
  // desligado enquanto ela carrega, ligado por loadEarnings quando o resultado aparece.
  if(earningsShowing(report,sequence))button.disabled=false;
 }
}
function openAgreement(client){
 // O acordo salvo agora há pouco já está em state (resposta do salvar), antes de a consulta recarregar: é dele que a edição parte.
 const place=state.workplaces.find(p=>p.id===client.id);
 if(place)client={...client,payment_days:Number.isInteger(place.payment_days)?place.payment_days:null,agreement_notes:place.agreement_notes||''};
 agreementEditing=client;agreementKey=crypto.randomUUID();$('agreement-form').reset();
 text('agreement-heading',client.name+' · acordo');text('agreement-pay',(client.category==='project'?'Projeto · ':'Freelance · ')+client.pay_label);
 $('agreement-days').value=Number.isInteger(client.payment_days)?String(client.payment_days):'';$('agreement-notes').value=client.agreement_notes||'';
 $('agreement-dialog').showModal();
}
function initializeEarnings(){
 if(!earningsOwner()||!document.querySelector('.view-nav'))return;
 // Botão próprio, separado das cinco abas (decisão do dono). No celular a barra já tem cinco abas e o "+": a entrada fica em Registros.
 const tab=node('button','earnings-tab','Meus trabalhos e ganhos');tab.type='button';tab.id='open-earnings';tab.dataset.openView='earnings';tab.addEventListener('click',()=>showView('earnings'));document.querySelector('.view-nav').append(tab);
 const entry=node('button','button earnings-entry','Meus trabalhos e ganhos · totais e exportação');entry.type='button';entry.id='records-earnings-entry';entry.addEventListener('click',()=>showView('earnings'));
 $('income-report').querySelector('.section-title').append(entry);
 const baseShowView=showView;
 showView=view=>{baseShowView(view);if(view==='earnings'){loadEarnings();$('earnings-title').focus({preventScroll:true});}};
 // O painel se atualiza (novo lançamento, recebimento, a cada minuto): a consulta acompanha enquanto a área está aberta.
 const baseRender=render;
 render=()=>{baseRender();if(document.body.dataset.view==='earnings')scheduleEarnings();};
 $('earnings-filters').addEventListener('change',event=>{
  if(event.target.name==='earnings-period'&&earningsPeriod()==='range'&&!$('earnings-from').value){
   const from=earningsReport?.filters.from||state.month+'-01',to=earningsReport?.filters.to||state.month_end;$('earnings-from').value=from;$('earnings-to').value=to;
  }
  scheduleEarnings(event.target.type==='date'?400:0);
 });
 $('earnings-filters').addEventListener('submit',event=>{event.preventDefault();loadEarnings();});
 $('earnings-reset').addEventListener('click',()=>{$('earnings-filters').reset();loadEarnings();});
 $('earnings-xlsx').addEventListener('click',downloadEarnings);
 $('earnings-print').addEventListener('click',()=>{if(earningsReport)window.print();});
 $('agreement-dialog').querySelector('.close-dialog').addEventListener('click',()=>$('agreement-dialog').close());
 $('agreement-change-pay').addEventListener('click',()=>{const place=state.workplaces.find(p=>p.id===agreementEditing?.id);$('agreement-dialog').close();if(place)openClientDialog({place});});
 $('agreement-form').addEventListener('submit',async event=>{
  event.preventDefault();const client=agreementEditing,button=event.submitter;if(!client)return;button.disabled=true;
  try{
   const result=await api('/api/client-agreement',{id:client.id,payment_days:$('agreement-days').value,notes:$('agreement-notes').value,expected:{payment_days:client.payment_days,notes:client.agreement_notes||''},request_key:agreementKey});
   state={...state,...result.state};render();$('agreement-dialog').close();
   toast(result.changed?'Acordo de '+client.name+' salvo. Os lançamentos já feitos continuam iguais.':'Nada mudou no acordo de '+client.name+'.');
   await loadEarnings();
   // O foco volta ao "Editar acordo" do mesmo cliente, redesenhado pela consulta (e não fica no corpo da página).
   [...document.querySelectorAll('#earnings-agreement-list .earnings-agreement')].find(row=>row.dataset.clientId===client.id)?.querySelector('button')?.focus();
  }catch(error){toast(error.message,true);}finally{button.disabled=false;}
 });
}
document.addEventListener('DOMContentLoaded',initializeEarnings);
