(function(root){
  'use strict';
  const moneyCents=value=>{
    let raw=String(value).trim().replace(/R\$|\s/g,'');
    if(!raw)return 0;
    if(raw.includes(','))raw=raw.replace(/\./g,'').replace(',','.');
    else if(/^\d{1,3}(?:\.\d{3})+$/.test(raw))raw=raw.replace(/\./g,'');
    if(!/^\d+(?:\.\d{1,2})?$/.test(raw))return null;
    const parts=raw.split('.'),cents=Number(parts[0])*100+Number((parts[1]||'').padEnd(2,'0'));
    return Number.isSafeInteger(cents)&&cents<=1000000000?cents:null;
  };
  const isFixedIncome=source=>String(source).trim().toLowerCase()==='felhen';
  const incomeCategory=entry=>{
    if(['salary','project','freelance'].includes(entry.income_category))return entry.income_category;
    if(isFixedIncome(entry.source))return 'salary';
    if(String(entry.source||'').toLowerCase().replace(/[^a-z0-9]/g,'')==='neteasy')return 'project';
    return 'freelance';
  };
  const isFreelance=entry=>incomeCategory(entry)==='freelance';
  const categoryLabel=entry=>({salary:'Salário',project:'Projeto',freelance:'Freelance'})[incomeCategory(entry)];
  const commissionDivisor=(place,date)=>place.id==='rt166'?(date>='2026-11-13'?33:11):place.commission_divisor;
  const commissionFormula=divisor=>divisor===33?'÷ 11 ÷ 3':divisor?'÷ '+divisor:'sem comissão';
  const percentage=(value,target)=>target?Math.max(0,Math.min(100,value/target*100)):0;
  const calendarDay=day=>{const [year,month,date]=day.split('-').map(Number);return Date.UTC(year,month-1,date)/86400000;};
  const inclusiveDays=(end,start)=>Math.max(0,calendarDay(end)-calendarDay(start)+1);
  const agendaNeedsAction=(job,ledger)=>{
    if(['cancelled','worked'].includes(job.state))return false;
    const entry=job.entry_id?ledger.find(r=>r.id===job.entry_id):null;
    return !entry||!['received','pending','cancelled'].includes(entry.status);
  };
  const metrics=state=>({
    monthPercent:percentage(state.monthly_received_cents+state.monthly_pending_cents,state.monthly_target_cents),
    goalPercent:percentage(state.mapped_cents,state.goal_cents),
    monthPaceCents:state.monthly_gap_cents===null?null:Math.round(state.monthly_gap_cents/Math.max(1,inclusiveDays(state.month_end,state.date))),
    goalPaceCents:Math.round(state.gap_cents/Math.max(1,inclusiveDays(state.deadline,state.date)))
  });
  const status=(entry,day)=>{
    if(entry.status==='cancelled')return {key:'estimated',label:'Cancelado · fora das metas',icon:'−'};
    if(entry.status==='received')return {key:'received',label:'Recebido',icon:'✓'};
    if(['pending','scheduled'].includes(entry.status)){
      if(entry.due_on&&entry.due_on<day)return {key:'attention',label:'Pagamento atrasado',icon:'!'};
      return {key:'confirmed',label:entry.status==='scheduled'?(isFreelance(entry)?'Agendado · confirmado':'Programado · confirmado'):'Confirmado a receber',icon:'◷'};
    }
    return {key:'estimated',label:'Possibilidade',icon:'◇'};
  };
  const scheduleStatus=entry=>entry.awaiting_shift?{key:'received',label:'Pago antes · falta o turno',icon:'✓'}:entry.status==='Possibilidade'?{key:'estimated',label:'Possibilidade',icon:'◇'}:{key:'confirmed',label:'Trabalho confirmado',icon:'✓'};
  // Trabalho que ainda espera o turno: o confirmado e o que consta concluído só porque foi pago antes (awaiting_shift vem do servidor).
  const agendaAwaitsShift=job=>job.state==='confirmed'||job.awaiting_shift===true;
  const agendaListed=(job,day)=>job.date>=day&&(!['cancelled','worked'].includes(job.state)||job.awaiting_shift===true);
  // Trabalho sugerido ao iniciar o turno: o escolhido na agenda; sem escolha, o do dia, confirmado antes do já pago (mesma ordem do fechamento).
  const shiftJob=(state,selectedId)=>{
    const waiting=state.schedule.filter(agendaAwaitsShift);
    if(selectedId)return waiting.find(job=>job.id===selectedId)||null;
    const today=waiting.filter(job=>job.date===state.date);
    return today.find(job=>job.state==='confirmed')||today[0]||null;
  };
  // No trabalho já pago vale o que foi recebido: o fechamento só reaproveita o lançamento se o valor do turno for igual.
  const shiftJobCents=(job,ledger)=>{
    const paid=job.awaiting_shift?ledger.find(row=>row.id===job.entry_id):null;
    return paid?paid.amount_cents:job.agreed_cents||null;
  };

  const recalculate=state=>{
    const rows=state.ledger,active=rows.filter(r=>['pending','scheduled'].includes(r.status));
    const received=rows.filter(r=>r.status==='received'&&r.received_on>=state.goal_start&&r.received_on<=state.date&&r.received_on<=state.deadline).reduce((s,r)=>s+r.amount_cents,0);
    const pending=active.filter(r=>r.due_on&&r.due_on>=state.goal_start&&r.due_on<=state.deadline).reduce((s,r)=>s+r.amount_cents,0);
    const mr=rows.filter(r=>r.status==='received'&&r.received_on?.slice(0,7)===state.month&&r.received_on<=state.date&&isFreelance(r)).reduce((s,r)=>s+r.amount_cents,0);
    const mp=active.filter(r=>r.due_on?.slice(0,7)===state.month&&isFreelance(r)).reduce((s,r)=>s+r.amount_cents,0);
    return {...state,received_cents:received,pending_cents:pending,mapped_cents:received+pending,gap_cents:Math.max(0,state.goal_cents-received-pending),cash_gap_cents:Math.max(0,state.goal_cents-received),monthly_received_cents:mr,monthly_pending_cents:mp,monthly_gap_cents:state.monthly_target_cents?Math.max(0,state.monthly_target_cents-mr-mp):null,due:active.filter(r=>r.due_on&&r.due_on<=state.date)};
  };
  const report=(state,filters)=>{
    const f={from:state.goal_start,to:state.deadline,basis:'payment',status:'all',source:'',income_category:'',...filters};
    if(f.income_category&&!['salary','project','freelance'].includes(f.income_category))throw Error('Escolha um tipo de renda válido.');
    if(f.from>f.to)throw Error('A data inicial precisa ser anterior à final.');
    if(f.include_undated===undefined)f.include_undated=f.from===state.goal_start&&f.to===state.deadline;
    const rows=[],unknown=[];
    for(const row of state.ledger){
      if(f.income_category&&incomeCategory(row)!==f.income_category)continue;
      if(f.source&&row.source!==f.source||f.status!=='all'&&row.status!==f.status)continue;
      const wasReceived=row.status==='received'||row.status==='cancelled'&&!!row.received_on;
      const when=f.basis==='work'?row.work_on:wasReceived?(row.received_date_exact?row.received_on:null):row.due_on;
      const item={...row,report_date:when};
      if(!when){
        if(f.basis==='payment'&&wasReceived&&row.received_on){
          const month=row.received_on.slice(0,7),last=new Date(Number(month.slice(0,4)),Number(month.slice(5)),0).getDate();
          if(f.to<month+'-01'||f.from>month+'-'+last)continue;
        }
        unknown.push(item);if(f.include_undated)rows.push(item);
      }else if(when>=f.from&&when<=f.to)rows.push(item);
    }
    rows.sort((a,b)=>(b.report_date||'').localeCompare(a.report_date||'')||b.created_at.localeCompare(a.created_at));
    const totals=items=>({received_cents:items.filter(r=>r.status==='received').reduce((s,r)=>s+r.amount_cents,0),pending_cents:items.filter(r=>r.status==='pending').reduce((s,r)=>s+r.amount_cents,0),scheduled_cents:items.filter(r=>r.status==='scheduled').reduce((s,r)=>s+r.amount_cents,0),mapped_cents:items.filter(r=>r.status!=='cancelled').reduce((s,r)=>s+r.amount_cents,0),count:items.length,undated_cents:items.filter(r=>!r.report_date&&r.status!=='cancelled').reduce((s,r)=>s+r.amount_cents,0)});
    const sources=[...new Set([...state.ledger.map(r=>r.source),...state.workplaces.map(r=>r.name)])].sort();
    const companies=sources.filter(s=>rows.some(r=>r.source===s)).map(source=>({source,...totals(rows.filter(r=>r.source===source))})).sort((a,b)=>b.received_cents-a.received_cents||b.mapped_cents-a.mapped_cents||a.source.localeCompare(b.source));
    return {filters:f,sources,rows,totals:totals(rows),undated:totals(unknown),companies};
  };
  const api={moneyCents,isFixedIncome,incomeCategory,isFreelance,categoryLabel,commissionDivisor,commissionFormula,percentage,inclusiveDays,metrics,status,agendaNeedsAction,scheduleStatus,agendaAwaitsShift,agendaListed,shiftJob,shiftJobCents,recalculate,report};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.MetaPresentation=Object.freeze(api);
})(typeof window!=='undefined'?window:this);
