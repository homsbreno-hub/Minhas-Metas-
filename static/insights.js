/* Pure product analysis. Known work dates do not imply known credit dates. */
(function(root){
 'use strict';
 const day=d=>Date.parse(d+'T12:00:00Z')/86400000;
 const sum=rows=>rows.reduce((n,r)=>n+r.amount_cents,0);
 const monthName=month=>new Date(month+'-15T12:00:00Z').toLocaleDateString('pt-BR',{month:'long',timeZone:'UTC'});
 const addDays=(date,n)=>new Date((day(date)+n)*86400000).toISOString().slice(0,10);
 function analyze(state){
  const live=state.ledger.filter(r=>r.status!=='cancelled');
  const received=live.filter(r=>r.status==='received'&&r.received_on>=state.goal_start&&r.received_on<=state.date&&r.received_on<=state.deadline);
  const worked=live.filter(r=>MetaPresentation.isFreelance(r)&&['received','pending'].includes(r.status)&&r.work_on&&r.work_on<=state.date&&(r.shift_id||!/(primeiro lote|pagamento conjunto|sábado \+|sabado \+)/i.test(r.label)));
  // Recebido do período da meta por tipo de renda, com a mesma classificação das metas (calculations.income_category,
  // que o servidor já grava em cada linha; para registros antigos sem tipo vale a regra fixa). A soma é state.received_cents.
  const received_by_category={salary:0,project:0,freelance:0};for(const r of received)received_by_category[MetaPresentation.incomeCategory(r)]+=r.amount_cents;
  const names=[...new Set([...state.workplaces.map(p=>p.name),...live.map(r=>r.source)])];
  const sources=names.map(source=>{
   const own=live.filter(r=>r.source===source),jobs=worked.filter(r=>r.source===source),credits=jobs.filter(r=>r.status==='received'&&r.received_date_exact&&r.received_on>=r.work_on);
   return {source,is_salary:own.length>0&&own.every(r=>MetaPresentation.incomeCategory(r)==='salary'),received_cents:sum(received.filter(r=>r.source===source)),monthly_cents:sum(received.filter(r=>r.source===source&&r.received_on.slice(0,7)===state.month)),jobs:jobs.length,average_cents:jobs.length?Math.round(sum(jobs)/jobs.length):null,payment_days:credits.length?Math.ceil(credits.reduce((n,r)=>n+day(r.received_on)-day(r.work_on),0)/credits.length):null,payment_samples:credits.length};
  });
  const average=worked.length?Math.round(sum(worked)/worked.length):null;
  const calendar=state.schedule.filter(j=>j.state==='confirmed'&&j.date>=state.date);
  const estimates=calendar.map(job=>{
   const source=sources.find(s=>s.source===job.place),alreadyMapped=live.some(r=>r.source===job.place&&r.work_on===job.date&&['pending','scheduled','received'].includes(r.status));
   const expected=source?.payment_days!==null&&source?.payment_days!==undefined?addDays(job.date,source.payment_days):null;
   return {id:job.id,source:job.place,date:job.date,average_cents:source?.average_cents||null,expected_on:expected,already_mapped:alreadyMapped,in_month:!!expected&&expected.slice(0,7)===state.month&&expected<=state.month_end};
  });
  const monthEstimate=estimates.filter(j=>j.in_month&&!j.already_mapped&&j.average_cents);
  const previousMonth=addDays(state.month+'-01',-1).slice(0,7);
  const monthRows=live.filter(r=>r.status==='received'&&r.received_on.slice(0,7)===previousMonth&&r.received_on<=state.date);
  // O que conta na meta do mês anterior, pela regra do mês avaliado (#91): em jan/2027, dez/2026 continua só com freelance.
  const monthFreelas=monthRows.filter(r=>MetaPresentation.countsInMonthly(MetaPresentation.incomeCategory(r),previousMonth));
  const best=worked.filter(r=>r.status==='received'&&r.received_on.slice(0,7)===previousMonth).sort((a,b)=>b.amount_cents-a.amount_cents)[0]||null;
  const weeks=new Set();for(const row of live){const date=row.work_on&&row.work_on<=state.date?row.work_on:row.status==='received'&&row.received_date_exact?row.received_on:null;if(date){const d=new Date(date+'T12:00:00Z'),dow=(d.getUTCDay()+6)%7;weeks.add(addDays(date,-dow));}}
  const todayWeek=addDays(state.date,-(new Date(state.date+'T12:00:00Z').getUTCDay()+6)%7);
  let cursor=weeks.has(todayWeek)?todayWeek:addDays(todayWeek,-7),streak=0;while(weeks.has(cursor)){streak++;cursor=addDays(cursor,-7);}
  return {sources,received_by_category,worked,average_cents:average,sample_count:worked.length,turns_remaining:average?Math.ceil(state.gap_cents/average):null,estimates,agenda_count:calendar.length,agenda_estimate_cents:estimates.filter(j=>!j.already_mapped).reduce((n,j)=>n+(j.average_cents||0),0),month_estimate_cents:monthEstimate.reduce((n,j)=>n+j.average_cents,0),month_estimate_count:monthEstimate.length,unknown_payment_count:estimates.filter(j=>!j.expected_on&&!j.already_mapped).length,streak,closing:{month:previousMonth,total_cents:sum(monthRows),freelance_cents:sum(monthFreelas),sources:names.map(source=>({source,total_cents:sum(monthFreelas.filter(r=>r.source===source))})).filter(s=>s.total_cents),best,goal_contribution:state.goal_cents?sum(monthRows)/state.goal_cents*100:0}};
 }
 function simulate(state,extra,insights){
  extra=Math.max(0,Math.round(extra)||0);const total=state.mapped_cents+extra,gap=Math.max(0,state.goal_cents-total),days=Math.max(1,day(state.deadline)-day(state.date)+1);
  return {total_cents:total,gap_cents:gap,percent:Math.min(100,total/state.goal_cents*100),pace_cents:Math.round(gap/days),turns_remaining:insights.average_cents?Math.ceil(gap/insights.average_cents):null};
 }
 function evolution(state){
  const credits=state.ledger.filter(r=>r.status==='received'&&r.received_on>=state.goal_start&&r.received_on<=state.date&&r.received_on<=state.deadline);
  const plotDay=state.date<state.goal_start?state.goal_start:state.date>state.deadline?state.deadline:state.date;
  const dates=[...new Set([state.goal_start,plotDay,state.deadline,...credits.map(r=>r.received_on),...state.ledger.filter(r=>['pending','scheduled'].includes(r.status)&&r.due_on&&r.due_on<=state.deadline&&r.due_on>=state.goal_start).map(r=>r.due_on<plotDay?plotDay:r.due_on)])].sort();
  const baseline=credits.filter(r=>!r.received_date_exact);const firstKnown=baseline.length?baseline.reduce((d,r)=>r.received_on>d?r.received_on:d,state.goal_start):state.goal_start;
  return {first_known:firstKnown,undated_count:baseline.length,undated_cents:sum(baseline),points:dates.map(date=>({date,received:date<=plotDay&&date>=firstKnown?sum(credits.filter(r=>r.received_on<=date)):null,projected:date>=plotDay?state.received_cents+sum(state.ledger.filter(r=>['pending','scheduled'].includes(r.status)&&r.due_on&&r.due_on>=state.goal_start&&r.due_on<=state.deadline&&r.due_on<=date)):null}))};
 }

 function achievements(state,insights){
  const received=state.ledger.filter(r=>r.status==='received'&&r.received_on>=state.goal_start&&r.received_on<=state.date);
  const months=[...new Set(received.map(r=>r.received_on.slice(0,7)))].sort();
  // Mês batido: o recebido que conta na meta de cada mês, pela regra do mês avaliado (#91; meses de 2026 só com freelance).
  const totals=months.map(month=>({month,total_cents:sum(received.filter(r=>MetaPresentation.countsInMonthly(MetaPresentation.incomeCategory(r),month)&&r.received_on.slice(0,7)===month))}));
  const won=totals.filter(m=>state.monthly_goals?.[m.month]&&m.total_cents>=state.monthly_goals[m.month]);
  // O recorde continua só com freelance em todos os meses até a decisão do dono (pergunta 13 da #91): não compara bases diferentes.
  const freelas=months.map(month=>({month,total_cents:sum(received.filter(r=>MetaPresentation.isFreelance(r)&&r.received_on.slice(0,7)===month))}));
  const completed=freelas.filter(m=>m.month<state.month),latest=completed[completed.length-1];
  const record=completed.length>1&&latest.total_cents>Math.max(...completed.slice(0,-1).map(m=>m.total_cents));
  const best=insights.worked.filter(r=>r.status==='received').sort((a,b)=>b.amount_cents-a.amount_cents)[0]||null;
  let running=0,reached=null;for(const row of [...received].filter(r=>r.received_on<=state.deadline).sort((a,b)=>a.received_on.localeCompare(b.received_on))){running+=row.amount_cents;if(!reached&&running>=state.goal_cents)reached={date:row.received_on,exact:row.received_date_exact};}
  return {milestones:[25,50,75,100].map(percent=>({percent,earned:state.received_cents>=state.goal_cents*percent/100})),first_month:won[0]||null,month_record:record?latest:null,best,half:state.received_cents>=state.goal_cents/2,reached};
 }
 const phraseBank={
  start:['{nome}, o mês começa com {cashgap} para receber na sprint.','O primeiro trabalho do mês já tem direção, {nome}.','{mes} começa com uma meta clara: {cashgap} em novas entradas.','Abra espaço para o próximo trabalho, {nome}.','O mês virou. Seus registros continuam com você.','{nome}, defina o próximo turno e comece {mes}.','A primeira entrada de {mes} vai aparecer aqui.','Um novo mês. O próximo passo continua concreto.'],
  behind:['{nome}, {monthturns} trabalhos na sua média cobrem a distância do mês.','O número está claro: {cashgap} recebidos fecham {mes}.','{nome}, transforme a diferença em um próximo trabalho.','A sprint pede {cashgap} em entradas. Escolha o próximo passo.','{mes} ainda pede trabalho. Seu histórico dá a medida.','{nome}, confira a agenda e ajuste o ritmo de {mes}.','O prazo segue. A próxima entrada faz diferença.','{monthturns} trabalhos na média são o plano para esta sprint.'],
  pace:['Seu trabalho aparece nos números, {nome}.','O ritmo está de pé. Mantenha o próximo compromisso.','{nome}, acompanhe o que entra e siga o plano.','Sua constância está registrada em {mes}.','O próximo recebimento dá continuidade ao mês.','{nome}, confira a próxima data e mantenha o ritmo.','Um turno entregue. O seguinte pode ser planejado.','Os registros dão direção ao próximo dia.'],
  ahead:['{nome}, você abriu espaço no ritmo. Proteja o avanço.','A sprint está adiantada pelas entradas recebidas.','O trabalho recebido está à frente do calendário.','{nome}, use a margem para escolher o próximo passo.','Seu ritmo abriu uma margem concreta em {mes}.','A entrada já aconteceu. Planeje a continuidade.','{nome}, a vantagem está registrada no bolso.','O mês avançou com dinheiro recebido. Siga com clareza.'],
  near:['Mais {milestonegap} recebidos alcançam o próximo marco, {nome}.','O próximo marco está a {milestonegap} no bolso.','{nome}, a próxima faixa do objetivo está perto.','Seu avanço está a {milestonegap} do próximo marco.','O marco se aproxima com entradas reais.','{nome}, confira o próximo pagamento dessa reta.','A próxima conquista pede {milestonegap} recebidos.','O próximo marco tem uma distância concreta: {milestonegap}.'],
  receipt:['Mais uma entrada confirmada, {nome}.','Dinheiro confirmado. A meta já reflete esse passo.','{nome}, o trabalho virou entrada recebida.','Esse recebimento já faz parte do seu avanço.','O valor saiu da previsão e chegou ao bolso.','{nome}, a próxima etapa parte de um número atualizado.','A entrada está registrada. Escolha o próximo passo.','Recebimento conferido. Seu histórico continua consistente.'],
  shift:['Hoje tem trabalho, {nome}. Registre a chegada.','O turno de hoje começa com um horário certo.','{nome}, seu turno pode ser acompanhado daqui.','Hoje a agenda sai do papel, um turno por vez.','Registre o início. Confira as comandas no fechamento.','{nome}, acompanhe o trabalho sem antecipar o recebimento.','Chegada, trabalho, fechamento. Um passo por vez hoje.','O trabalho de hoje tem lugar na sua meta, {nome}.'],
  closing:['{nome}, o mês fechou. Confira o que foi recebido.','O mês concluído já pode orientar a próxima meta.','Seu fechamento está pronto para ser conferido.','{nome}, veja o resultado e decida o próximo mês.','As fontes e os turnos contam a história do mês.','O mês terminou. Os recebimentos ficam no histórico.','{nome}, o próximo objetivo parte do fechamento real.','Confira o mês encerrado antes de definir a nova sprint.'],
  return:['Bom ter você de volta, {nome}. Confira as confirmações.','{nome}, retome pela próxima entrada a conferir.','Seu histórico ficou aqui. O próximo passo está à frente.','De volta aos números, {nome}. Veja o que mudou.','Comece pelas datas que passaram desde a última visita.','{nome}, uma conferência recoloca o plano em movimento.','A agenda e os registros ajudam a retomar o caminho.','Volte pelo passo mais próximo: o que precisa de confirmação.'],
  expired:['O prazo terminou, {nome}. Confira o resultado real.','{nome}, os registros mostram o que foi alcançado até o prazo.','O período fechou. O próximo objetivo pede uma nova decisão.','Confira as entradas até o prazo e planeje a continuidade.','{nome}, a linha de chegada tem um resultado registrado.','O prazo está encerrado. Seu histórico permanece íntegro.','O resultado conhecido é o ponto de partida da próxima meta.','{nome}, revise o objetivo com o que está nos registros.']
 };
 // Frase de turno só com trabalho por hora no dia (issue #45): valor fixo não tem turno nem chegada a registrar.
 const hourlyJob=(state,job)=>{if(typeof MetaPresentation!=='undefined')return MetaPresentation.agendaUsesShift(job,state.workplaces);const place=(state.workplaces||[]).find(w=>w.id===job.workplace_id);return (job.pay_mode||place?.mode)==='hourly'&&place?.mode==='hourly';};
 function phrase(state,insights,history=[],flags={}){
  const next=[25,50,75,100].map(p=>state.goal_cents*p/100).find(v=>v>state.received_cents),cashgap=Math.max(0,(state.monthly_target_cents||0)-state.monthly_received_cents),monthDays=Number(state.month_end.slice(-2)),elapsed=Number(state.date.slice(-2)),progress=state.monthly_target_cents?state.monthly_received_cents/state.monthly_target_cents:0;
  let context=state.date>state.deadline?'expired':flags.receipt?'receipt':flags.returned?'return':Number(state.date.slice(-2))<=3&&insights.closing.total_cents?'closing':state.active_shift||state.schedule.some(j=>j.date===state.date&&j.state==='confirmed'&&hourlyJob(state,j))?'shift':next&&next-state.received_cents<=next*.1?'near':elapsed<=3?'start':progress>elapsed/monthDays+.08?'ahead':progress<elapsed/monthDays-.08?'behind':'pace';
  const recent=history.filter(h=>h.day>=addDays(state.date,-6)&&h.day<=state.date),cached=recent.find(h=>h.day===state.date&&h.context===context),used=new Set(recent.map(h=>h.id));
  const index=cached?.index??phraseBank[context].findIndex((_,index)=>!used.has(context+':'+index)),pick=index<0?0:index;
  const format=cents=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
  const vars={nome:state.owner||'você',mes:monthName(state.month),cashgap:format(cashgap),monthturns:insights.average_cents?Math.ceil(cashgap/insights.average_cents):'novos',milestonegap:format((next||state.goal_cents)-state.received_cents)};
  return {day:state.date,context,index:pick,id:context+':'+pick,text:phraseBank[context][pick].replace(/\{(\w+)\}/g,(_,key)=>vars[key]??'')};
 }
 const api={analyze,simulate,evolution,day,addDays,monthName,achievements,phrase};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.MetaInsights=Object.freeze(api);
})(typeof window!=='undefined'?window:this);
