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
  // Campos de valor em reais (issue #89): só a forma de mostrar e de digitar muda. O texto do campo continua sendo lido
  // por moneyCents, centralMoney e domain.money, que dão os mesmos centavos para "20000", "20.000" e "20.000,00".
  // Regra do texto colado (a mesma do servidor): com vírgula, a vírgula é decimal e os pontos são milhar; sem vírgula,
  // ponto seguido de exatamente 3 dígitos (em grupos) é milhar ("20.000") e ponto seguido de 1 ou 2 dígitos é decimal
  // ("20000.50"). Outros formatos ("20000.500", "1,234") ficam como foram colados, para a validação acusar.
  const groupThousands=digits=>digits.replace(/\B(?=(\d{3})+(?!\d))/g,'.');
  const moneyField=cents=>{
    if(cents===null||cents===undefined||cents==='')return '';
    const n=Number(cents);if(!Number.isSafeInteger(n))return '';
    const abs=Math.abs(n);return (n<0?'-':'')+groupThousands(String(Math.floor(abs/100)))+','+String(abs%100).padStart(2,'0');
  };
  // Como moneyCents, para as prévias ao vivo: aceita o valor no meio da digitação ("20.000," e ",5"); vazio dá null.
  const moneyCentsLoose=value=>{
    let raw=String(value??'').trim().replace(/R\$|\s/g,'');
    if(raw.endsWith(','))raw=raw.slice(0,-1);
    if(!raw)return null;
    if(raw.startsWith(','))raw='0'+raw;
    return moneyCents(raw);
  };
  // Texto colado ou preenchido de uma vez: o valor formatado, ou null quando o texto não é um valor válido.
  const moneyPaste=text=>{const t=String(text??'').trim();if(!t)return null;const c=moneyCents(t);return c===null?null:moneyField(c);};
  // Ao sair do campo: completa os centavos ("20.000" vira "20.000,00", ",5" vira "0,50"). Vazio e inválido ficam como estão.
  const moneyBlur=text=>{const t=String(text??'');if(!t.trim())return '';const c=moneyCentsLoose(t);return c===null?t:moneyField(c);};
  const moneyBlurLines=text=>String(text??'').split('\n').map(line=>line.trim()?moneyBlur(line):line).join('\n');
  const significant=text=>String(text??'').replace(/[^\d,]/g,'');
  // Enquanto a pessoa digita: só dígitos e uma vírgula, até 2 centavos, milhar com ponto. text e caret são o campo já
  // com a tecla aplicada; info traz o inputType e o data do evento, o texto de antes (previous) e se o campo está no modo
  // do ponto digitado (literal). O cursor fica depois do mesmo dígito (ou vírgula) em que estava, sem pular para o fim ao
  // editar no meio. O resultado diz se o campo segue no modo do ponto digitado (literal).
  // Ponto digitado (revisão da #89): não vira vírgula na hora. Sem vírgula no campo, o campo passa a guardar o texto como
  // a pessoa digita (os pontos do milhar automático saem, o ponto dela fica) e, ao sair do campo, vale a mesma regra de
  // colar e do servidor: ponto seguido de exatamente 3 dígitos é milhar ("1.500,00", "20.000", "1.234.567"), de 1 ou 2 é
  // decimal ("20000.50"). Assim as mesmas teclas dão os mesmos centavos de antes da #89. Com vírgula no campo, o ponto
  // digitado é ignorado (antes, os pontos eram descartados quando havia vírgula). O modo acaba quando o campo fica sem ponto.
  const moneyTyping=(text,caret,info={})=>{
    let raw=String(text??'');caret=caret===null||caret===undefined?raw.length:Math.max(0,Math.min(raw.length,caret));
    const inputType=info.inputType||'',data=info.data,previous=info.previous===undefined||info.previous===null?null:String(info.previous);
    if(info.literal&&raw.includes('.'))return {value:raw,caret,literal:true};
    if(inputType==='insertText'&&data==='.'&&caret>0&&raw[caret-1]==='.'&&!raw.includes(',')){
      let value='',position=0;
      for(let i=0;i<raw.length;i++){if(raw[i]==='.'&&i!==caret-1)continue;if(i<caret)position++;value+=raw[i];}
      return {value,caret:position,literal:true};
    }
    // Campo com "0,00" (a simulação começa assim): o primeiro dígito substitui o zero, em vez de sumir depois dos centavos.
    if(inputType==='insertText'&&/^\d$/.test(data||'')&&previous==='0,00'&&raw.length===5)return {value:data,caret:1};
    // Apagar só o ponto do milhar não muda nada: apaga o dígito ao lado, como a pessoa espera. No modo do ponto digitado,
    // o ponto apagado é o da pessoa e sai sozinho.
    if(inputType.startsWith('deleteContent')&&!info.literal&&previous!==null&&significant(previous)===significant(raw)&&previous!==raw){
      if(inputType==='deleteContentForward'){for(let i=caret;i<raw.length;i++)if(/\d/.test(raw[i])){raw=raw.slice(0,i)+raw.slice(i+1);break;}}
      else for(let i=caret-1;i>=0;i--)if(/\d/.test(raw[i])){raw=raw.slice(0,i)+raw.slice(i+1);caret=i;break;}
    }
    // Apagar a vírgula com centavos à direita descarta os centavos ("20.000,00" vira "20.000"), em vez de juntá-los à parte
    // inteira (o que multiplicaria o valor por 100). A parte apagada é contínua e o cursor fica no começo dela.
    if(inputType.startsWith('deleteContent')&&previous!==null&&previous.includes(',')&&!raw.includes(','))raw=raw.slice(0,caret);
    // Vírgula digitada agora: começa os centavos, se ainda não houver vírgula.
    const typedAt=inputType==='insertText'&&data===','&&caret>0?caret-1:-1;
    let comma=-1;for(let i=0;i<raw.length;i++)if(raw[i]===','&&i!==typedAt){comma=i;break;}
    if(comma<0&&typedAt>=0)comma=typedAt;
    let int=[],dec=[],seen=false;
    for(let i=0;i<raw.length;i++){
      if(i===comma){seen=true;continue;}
      if(/\d/.test(raw[i]))(seen?dec:int).push({ch:raw[i],at:i});
    }
    // Centavos já completos: o dígito digitado é recusado em qualquer posição (no fim ou no meio), e o campo e o cursor
    // ficam como estavam, em vez de trocar um centavo em silêncio ("10,05" com 7 depois da vírgula não vira "10,70").
    if(dec.length>2&&inputType==='insertText'&&previous!==null&&typeof data==='string'&&data.length===1)return {value:previous,caret:Math.max(0,caret-1)};
    dec=dec.slice(0,2);
    while(int.length>1&&int[0].ch==='0')int.shift();
    if(seen&&!int.length)int=[{ch:'0',at:comma-0.5}];
    const items=[...int,...(seen?[{ch:',',at:comma}]:[]),...dec],before=items.filter(item=>item.at<caret).length;
    const intText=groupThousands(int.map(item=>item.ch).join('')),value=intText+(seen?','+dec.map(item=>item.ch).join(''):'');
    let position=0,count=0;if(before>0)for(let i=0;i<value.length;i++)if(value[i]!=='.'&&++count===before){position=i+1;break;}
    return {value,caret:position};
  };
  // Só dígitos colados num campo que já tem texto (start e end: a seleção). Devolve o texto que substitui o campo inteiro,
  // ou null para o colar seguir como digitação. O campo com "0,00" (simulação) conta como vazio; quando os dígitos não
  // cabem (cairiam depois dos centavos completos), o campo passa a ter o valor colado, em vez de engolir os dígitos.
  const moneyPasteDigits=(value,start,end,text)=>{
    const digits=String(text??'').trim(),current=String(value??'');if(!/^\d+$/.test(digits))return null;
    if(current.trim()==='0,00')return moneyPaste(digits);
    const s=start??current.length,e=end??current.length,combined=current.slice(0,s)+digits+current.slice(e),comma=combined.indexOf(',');
    return comma>=0&&combined.slice(comma+1).replace(/\D/g,'').length>2?moneyPaste(digits):null;
  };
  // Texto com o ponto digitado pela pessoa (modo do ponto, ver moneyTyping): tem ponto e não é um valor já formatado.
  const moneyLiteral=value=>{const t=String(value??'');return t.includes('.')&&!/^\d{1,3}(?:\.\d{3})*(?:,\d{0,2})?$/.test(t);};
  // Marca um campo criado pelo código como campo de valor em reais.
  const moneyInput=input=>{if(input.dataset)input.dataset.money='';input.inputMode='decimal';input.autocomplete='off';return input;};
  if(typeof document!=='undefined'&&document.addEventListener){
    const isMoney=el=>!!(el&&el.matches&&el.matches('input[data-money],textarea[data-money]'));
    const previous=new WeakMap(),rawPaste=new WeakSet(),literal=new WeakSet(),history=new WeakMap();
    const caretOf=el=>{try{return el.selectionStart??el.value.length;}catch(_){return el.value.length;}};
    const place=(el,value,caret)=>{if(value!==el.value)el.value=value;if(document.activeElement===el&&caret!==undefined)try{el.setSelectionRange(caret,caret);}catch(_){}};
    // Desfazer e refazer próprios (Cmd/Ctrl+Z, Cmd/Ctrl+Shift+Z, Ctrl+Y e o desfazer do sistema): a formatação reescreve o
    // campo por código, o que apaga a pilha do navegador. Cada mudança guarda o texto e o cursor de antes e de depois; um
    // texto posto por outro código (abrir outro registro) não bate com o "depois" guardado e limpa a pilha.
    const stacks=el=>{let h=history.get(el);if(!h){h={undo:[],redo:[]};history.set(el,h);}return h;};
    const record=(el,before,beforeCaret,after,afterCaret)=>{if(before===undefined||before===null||before===after)return;const h=stacks(el);h.undo.push({before,beforeCaret,after,afterCaret});if(h.undo.length>200)h.undo.shift();h.redo=[];};
    const travel=(el,kind)=>{
      const h=stacks(el),from=kind==='undo'?h.undo:h.redo,to=kind==='undo'?h.redo:h.undo,step=from.pop();if(!step)return;
      const expected=kind==='undo'?step.after:step.before;if(el.value!==expected){h.undo=[];h.redo=[];return;}
      to.push(step);const value=kind==='undo'?step.before:step.after,caret=kind==='undo'?step.beforeCaret:step.afterCaret;
      place(el,value,Math.min(caret??value.length,value.length));
      if(moneyLiteral(value))literal.add(el);else literal.delete(el);
      el.dispatchEvent(new Event('input',{bubbles:true}));
    };
    document.addEventListener('focusin',e=>{const el=e.target;if(isMoney(el)){if(!el.getAttribute('inputmode'))el.setAttribute('inputmode','decimal');if(!el.getAttribute('autocomplete'))el.setAttribute('autocomplete','off');if(moneyLiteral(el.value))literal.add(el);else literal.delete(el);}},true);
    document.addEventListener('keydown',e=>{
      const el=e.target;if(!isMoney(el)||el.readOnly||e.altKey||!(e.metaKey||e.ctrlKey))return;const key=String(e.key||'').toLowerCase();
      const kind=key==='z'?(e.shiftKey?'redo':'undo'):key==='y'&&e.ctrlKey&&!e.metaKey?'redo':null;
      if(kind){e.preventDefault();travel(el,kind);}
    },true);
    document.addEventListener('beforeinput',e=>{
      const el=e.target;if(!isMoney(el))return;
      if(e.inputType==='historyUndo'||e.inputType==='historyRedo'){if(!el.readOnly){e.preventDefault();travel(el,e.inputType==='historyUndo'?'undo':'redo');}return;}
      previous.set(el,{value:el.value,caret:caretOf(el)});
    },true);
    // Colar um valor com ponto, vírgula ou "R$" sobre o campo vazio (ou todo selecionado) põe o valor formatado. Só dígitos
    // seguem como digitação quando cabem (moneyPasteDigits). Texto que não é valor fica como foi colado.
    document.addEventListener('paste',e=>{
      const el=e.target;if(!isMoney(el)||el.readOnly)return;
      const text=(e.clipboardData||window.clipboardData)?.getData('text')??'',start=el.selectionStart??0,end=el.selectionEnd??el.value.length;
      const rest=el.value.slice(0,start)+el.value.slice(end);
      let formatted=moneyPaste(text);
      if(formatted===null){rawPaste.add(el);return;}
      if(/^\s*\d+\s*$/.test(text)&&rest){formatted=moneyPasteDigits(el.value,start,end,text);if(formatted===null)return;}
      e.preventDefault();const before=el.value,beforeCaret=caretOf(el);
      place(el,formatted,formatted.length);literal.delete(el);record(el,before,beforeCaret,el.value,formatted.length);
      el.dispatchEvent(new Event('input',{bubbles:true}));
    },true);
    const format=(e,el,before)=>{
      if(e.inputType==='insertFromPaste'&&rawPaste.has(el)){rawPaste.delete(el);if(moneyLiteral(el.value))literal.add(el);return;}
      rawPaste.delete(el);
      // Preenchimento de uma vez (preenchimento automático, arrastar, ferramentas que colam o texto inteiro): como colar.
      const whole=typeof e.data==='string'&&e.data.length>1?e.data:['insertFromDrop','insertReplacementText'].includes(e.inputType)?el.value:null;
      if(whole!==null&&!/^\s*\d+\s*$/.test(whole)){const formatted=moneyPaste(whole);if(formatted!==null&&el.value.trim()===whole.trim()){literal.delete(el);place(el,formatted,formatted.length);return;}if(formatted===null&&el.value.trim()===whole.trim()){if(moneyLiteral(el.value))literal.add(el);return;}}
      const result=moneyTyping(el.value,el.selectionStart,{inputType:e.inputType,data:e.data,previous:before?before.value:undefined,literal:literal.has(el)});
      if(result.literal)literal.add(el);else literal.delete(el);
      if(result.value!==el.value)place(el,result.value,result.caret);
    };
    document.addEventListener('input',e=>{
      const el=e.target;if(!isMoney(el)||el.readOnly)return;
      const before=previous.get(el);previous.delete(el);
      if(!e.isTrusted&&!e.inputType)return;
      if(e.inputType==='historyUndo'||e.inputType==='historyRedo'){if(moneyLiteral(el.value))literal.add(el);else literal.delete(el);return;}
      format(e,el,before);
      if(before)record(el,before.value,before.caret,el.value,caretOf(el));
    },true);
    const blur=el=>{const before=el.value;place(el,moneyBlur(el.value));if(el.value!==before){literal.delete(el);record(el,before,before.length,el.value,el.value.length);}};
    document.addEventListener('focusout',e=>{
      const el=e.target;if(!el||!el.matches||el.readOnly)return;
      if(isMoney(el))blur(el);else if(el.matches('textarea[data-money-lines]'))place(el,moneyBlurLines(el.value));
    },true);
    // Enter num campo envia sem sair dele: o formulário recebe o valor completo, como ao sair do campo.
    document.addEventListener('submit',e=>{const form=e.target;if(!form||!form.querySelectorAll)return;for(const el of form.querySelectorAll('input[data-money],textarea[data-money]'))if(!el.readOnly)blur(el);for(const el of form.querySelectorAll('textarea[data-money-lines]'))place(el,moneyBlurLines(el.value));},true);
  }
  const isFixedIncome=source=>String(source).trim().toLowerCase()==='felhen';
  const incomeCategory=entry=>{
    if(['salary','project','freelance'].includes(entry.income_category))return entry.income_category;
    if(isFixedIncome(entry.source))return 'salary';
    if(String(entry.source||'').toLowerCase().replace(/[^a-z0-9]/g,'')==='neteasy')return 'project';
    return 'freelance';
  };
  // Mesma chave de local do servidor (operations.place_key): sem maiúsculas, acentos nem espaços extras.
  const placeKey=name=>String(name||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().split(/\s+/).filter(Boolean).join(' ');
  const isFreelance=entry=>incomeCategory(entry)==='freelance';
  // Decisão do dono (#91): a partir deste mês avaliado, projetos também contam na meta do mês; salário nunca. O corte é pelo mês
  // avaliado (o da meta), nunca pela data de hoje. Mesma constante e mesma regra de calculations.py (teste de paridade).
  const PROJETOS_NA_META_DO_MES_DESDE='2027-01';
  const projectsInMonthly=month=>String(month||'').slice(0,7)>=PROJETOS_NA_META_DO_MES_DESDE;
  const countsInMonthly=(category,month)=>category==='freelance'||(category==='project'&&projectsInMonthly(month));
  // Textos datados da meta do mês (#91): meses antes do corte com os textos de sempre; a partir dele, projetos e freelances.
  const monthlyScope=month=>projectsInMonthly(month)
   ?{title:'Meta do mês (projetos e freelances)',what:'projetos e freelances',amount:'Meta do mês (projetos e freelances), em R$',counts:'Projetos e freelances contam na meta do mês.',plan:'Planejar as metas do mês (opcional)',general:'Salário entra apenas no objetivo geral.'}
   :{title:'Meta de freelance',what:'freelances',amount:'Meta de freelances (R$)',counts:'Só freelances contam na meta mensal.',plan:'Planejar as metas mensais de freelance (opcional)',general:'Salário e projetos entram apenas no objetivo geral.'};
  // Vários meses (o plano de uma meta geral): o texto de um lado só do corte, ou a frase que diz onde a regra muda.
  const monthlyRangeScope=months=>{
   const list=(months||[]).filter(Boolean),after=list.filter(projectsInMonthly).length;
   if(!list.length||after===0||after===list.length)return monthlyScope(list[0]);
   return {...monthlyScope(PROJETOS_NA_META_DO_MES_DESDE),title:'Meta do mês',what:'metas do mês',counts:'Até dezembro de 2026, só freelances contam na meta do mês; a partir de janeiro de 2027, projetos e freelances.'};
  };
  // Tipo de renda que o painel supõe para uma origem digitada: o do lançamento ativo mais recente dessa empresa;
  // sem histórico, a regra fixa (Felhen salário, NetEasy projeto, os demais freelance).
  const sourceCategory=(source,state)=>{
    const key=placeKey(source),ledger=state&&Array.isArray(state.ledger)?state.ledger:[];
    const known=ledger.filter(r=>r&&r.status!=='cancelled'&&placeKey(r.source)===key&&['salary','project','freelance'].includes(r.income_category));
    if(known.length)return known[known.length-1].income_category;
    // Sem histórico, um cliente cadastrado diz o próprio tipo (issue #34): projeto ou freelance.
    const place=(state&&Array.isArray(state.workplaces)?state.workplaces:[]).find(w=>placeKey(w.name)===key);
    return place&&place.category==='project'?'project':incomeCategory({source});
  };
  const categoryLabel=entry=>({salary:'Salário',project:'Projeto',freelance:'Freelance'})[incomeCategory(entry)];
  const commissionDivisor=(place,date)=>place.id==='rt166'?(date>='2026-11-13'?33:11):place.commission_divisor;
  const commissionFormula=divisor=>divisor===33?'÷ 11 ÷ 3':divisor?'÷ '+divisor:'sem comissão';
  const percentage=(value,target)=>target?Math.max(0,Math.min(100,value/target*100)):0;
  const calendarDay=day=>{const [year,month,date]=day.split('-').map(Number);return Date.UTC(year,month-1,date)/86400000;};
  const inclusiveDays=(end,start)=>Math.max(0,calendarDay(end)-calendarDay(start)+1);
  const agendaNeedsAction=(job,ledger,workplaces)=>{
    if(['cancelled','worked'].includes(job.state))return false;
    // Valor fixo com lançamento ligado só espera o recebimento, que já aparece na lista pela data prevista (issue #45).
    if(agendaAwaitsPayment(job,ledger,workplaces))return false;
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
  // Estado do cartão de cancelamento pedido pelo chat, a partir da proposta e do lançamento atual.
  const cancelProposalView=(p,row)=>{
    if(p.status==='pending')return row&&row.status!=='cancelled'&&row.revision===p.entry_revision?{mode:'confirm',label:'Cancelar lançamento'}:{mode:'stale',label:'Este lançamento mudou ou já foi cancelado.'};
    if(p.status==='applied')return row&&row.status!=='cancelled'?{mode:'undone',label:'Cancelamento desfeito'}:{mode:'cancelled',label:'Lançamento cancelado · histórico preservado'};
    return {mode:'kept',label:'Lançamento mantido'};
  };
  // Botões de resposta rápida do chat: só valem enquanto a última mensagem da conversa for a do assistente que os trouxe.
  const quickReplies=state=>{
    const messages=state&&Array.isArray(state.messages)?state.messages:[],last=messages[messages.length-1];
    if(!last||last.role!=='assistant'||!Array.isArray(state.chat_options))return [];
    return state.chat_options.filter(o=>o&&typeof o.label==='string'&&typeof o.value==='string'&&o.label.trim()&&o.value.trim()).slice(0,8).map(o=>({label:o.label,value:o.value}));
  };
  // Abertura do dia: no computador o chat abre sozinho; no celular fica fechado e aparece só uma pré-mensagem que some em 8 segundos.
  // chat: 'closed', 'restored' (aberto no carregamento pela preferência guardada, sem a pessoa ter mexido) ou 'user' (a pessoa abriu
  // ou está usando). No celular, o chat que a própria pessoa abriu nunca é fechado: a conversa da abertura aparece ali mesmo.
  const dayOpeningPlan=(opening,displayMode,chat='closed')=>{
    if(!opening||opening.first!==true)return {show:false,openChat:false,teaser:null,teaserMs:0};
    if(displayMode==='mobile'&&chat!=='user')return {show:true,openChat:false,teaser:String(opening.greeting||'').trim()||'Olá!',teaserMs:8000};
    return {show:true,openChat:true,teaser:null,teaserMs:0};
  };
  // A abertura é pedida uma vez por data do painel: aba que fica aberta de um dia para o outro pede de novo quando a data muda.
  const dayOpeningDue=(askedDate,state)=>!!state&&typeof state.date==='string'&&!!state.date&&askedDate!==state.date;
  // Assinatura de um envio do chat, para reaproveitar a chave só em reenvio de verdade: inclui a última mensagem da conversa.
  // Se a conversa avançou, o envio anterior chegou ao servidor e o mesmo texto ("Hoje" em duas etapas seguidas) é uma resposta nova.
  const chatSignature=(value,photoIds,messages)=>{
    const list=Array.isArray(messages)?messages:[],last=list.length?list[list.length-1]:null;
    return String(value||'')+'|'+(Array.isArray(photoIds)?photoIds:[]).join(',')+'|'+(last&&last.id!==undefined?last.id:0);
  };
  // Resumo de um cartão do passo a passo montado a partir da própria proposta, para onde a mensagem do chat não está à vista
  // (lista "Esperando você"): ninguém confirma um valor sem ver empresa, valor e data.
  const guidedSummary=(p,state)=>{
    const today=state&&state.date?String(state.date):'',ledger=state&&Array.isArray(state.ledger)?state.ledger:[],places=state&&Array.isArray(state.workplaces)?state.workplaces:[];
    const day=iso=>iso?iso.slice(8,10)+'/'+iso.slice(5,7)+(today&&iso.slice(0,4)!==today.slice(0,4)?'/'+iso.slice(0,4):''):'sem data';
    const brl=cents=>{const digits=String(Math.round(cents)).padStart(3,'0');return 'R$ '+digits.slice(0,-2).replace(/\B(?=(\d{3})+(?!\d))/g,'.')+','+digits.slice(-2);};
    const row=p.entry_id?ledger.find(r=>r.id===p.entry_id):null,typed=p.amounts&&p.amounts.length?moneyCents(p.amounts[0]):null,cents=typed||(row?row.amount_cents:null);
    const note=String(p.notes||'').trim().replace(/\s+/g,' ');
    if(p.kind==='receive')return 'Recebimento'+(cents?' de '+brl(cents):'')+(row&&row.source?' de '+row.source:'')+' em '+day(p.date)+', quitando o que já estava a receber.'+(note?' Observação: “'+note+'”.':'');
    const category=incomeCategory(p),situation=p.kind==='payment'?'recebido':p.kind==='pending'?'a receber':category==='freelance'?'agendado':'programado';
    const automatic=categoryLabel(p)+' '+situation,source=String(p.source||'').trim(),parts=[automatic,source||'empresa a conferir',cents?brl(cents):'valor a conferir'];
    const minutes=p.hours?hoursMinutes(p.hours):null;if(minutes)parts[2]+=' ('+hoursLabel(minutes)+')';  // horas de cliente por hora (issue #34)
    if(p.kind==='payment')parts.push('em '+day(p.date));
    else{if(p.work_date)parts.push('trabalho em '+day(p.work_date));parts.push('pagamento previsto para '+day(p.date));}
    const place=p.new_workplace,known=places.some(w=>placeKey(w.name)===placeKey(source));
    // Freelance cadastra um local; projeto, um cliente (issue #34). O valor fixo de projeto é por entrega.
    if(place&&typeof place==='object'&&(category==='freelance'||category==='project')&&!known){const rate=moneyCents(place.amount||''),project=category==='project';parts.push((project?'cliente novo: ':'local novo: ')+(place.mode==='hourly'&&rate?brl(rate)+' por hora':rate?'valor fixo de '+brl(rate)+(project?' por entrega':''):'valor a combinar'));}
    // Troca da forma do cliente cadastrado (issue #45): gravada junto com o lançamento, na confirmação.
    const change=p.workplace_change;
    if(change&&typeof change==='object'){const rate=moneyCents(change.amount||'');parts.push('muda a forma de pagamento de '+(source||'cliente')+' para '+(change.mode==='hourly'?'por hora ('+brl(rate)+'/h)':rate?'valor fixo ('+brl(rate)+')':'valor fixo (a combinar)')+' daqui em diante');}
    const label=String(p.label||'').trim().replace(/\s+/g,' ');
    if(label&&label!==automatic)parts.push('“'+label+'”');
    return parts.join(' · ')+'.';
  };
  // Cliente do trabalho da agenda: pelo id; agenda antiga sem id, pelo nome do local.
  const agendaPlace=(job,workplaces)=>(workplaces||[]).find(w=>job.workplace_id?w.id===job.workplace_id:placeKey(w.name)===placeKey(job.place))||null;
  // Issue #45: trabalho confirmado de freelance de valor fixo com lançamento ligado (agendado ou a receber) não depende de turno.
  // Fica aguardando o recebimento, confirmado pela lista "Esperando você" na data prevista. Devolve esse lançamento, ou null.
  // Regra única da forma de um trabalho da agenda (issue #45): 'hourly', 'fixed' ou null. O servidor a decide pelo próprio trabalho
  // já lançado (condições gravadas do lançamento ligado, ou a forma do cliente quando ele nasceu) e manda em pay_mode; o cadastro
  // atual do cliente só vale sem essa informação (trabalho sem lançamento, ou retrato antigo). Trocar a forma do cliente não muda
  // um trabalho já lançado. Agenda, Início, botão geral do turno e editor da agenda usam esta regra.
  const jobPayMode=(job,state)=>job.pay_mode||agendaPlace(job,state&&state.workplaces)?.mode||null;
  const agendaAwaitsPayment=(job,ledger,workplaces)=>{
    if(!job||job.state!=='confirmed'||!job.entry_id)return null;
    const place=agendaPlace(job,workplaces);
    if(jobPayMode(job,{workplaces})!=='fixed'||(place&&clientCategory(place)!=='freelance'))return null;
    const entry=(ledger||[]).find(r=>r.id===job.entry_id);
    return entry&&['scheduled','pending'].includes(entry.status)?entry:null;
  };
  // Turno e contador são do trabalho por hora (decisão do dono, issue #45): só o cliente por hora usa o turno da agenda.
  const agendaHourly=(job,workplaces)=>jobPayMode(job,{workplaces})==='hourly';
  // Turno pela agenda: o trabalho foi lançado por hora e o cliente continua por hora (o servidor recusa o vínculo com cliente de valor fixo).
  const agendaUsesShift=(job,workplaces)=>agendaHourly(job,workplaces)&&agendaPlace(job,workplaces)?.mode==='hourly';
  // Botão do turno na agenda: só no dia, para o trabalho por hora que ainda espera o turno. Valor fixo nunca mostra turno.
  const agendaShiftLabel=(job,state)=>{
    if(job.date!==state.date||!agendaAwaitsShift(job)||!agendaUsesShift(job,state.workplaces))return null;
    // Com turno aberto, só o trabalho do mesmo cliente leva a ele; outro trabalho espera o turno aberto ser encerrado.
    if(state.active_shift)return state.active_shift.workplace_id===job.workplace_id?'Ver turno':null;
    return 'Iniciar turno';
  };
  // Turno aberto do mesmo cliente no dia do trabalho, mas em outra forma: o encerramento é recusado pelo servidor até este trabalho
  // ser cancelado ou ajustado, então a agenda mostra "Não trabalhei" para ele.
  const shiftMode=shift=>shift.fixed_cents>0&&!shift.rate_cents?'fixed':'hourly';
  const shiftConflict=(job,state)=>{const s=state.active_shift;return !!s&&!!job.entry_id&&job.state==='confirmed'&&s.workplace_id===job.workplace_id&&job.date===state.date&&jobPayMode(job,state)!==shiftMode(s);};
  const dayMonth=day=>day.slice(8,10)+'/'+day.slice(5,7);
  const scheduleStatus=(entry,state)=>{
    const waiting=state?agendaAwaitsPayment(entry,state.ledger,state.workplaces):null;
    if(waiting)return {key:'confirmed',label:'Aguardando recebimento · '+brlText(waiting.amount_cents)+(waiting.due_on?' previsto para '+dayMonth(waiting.due_on):''),icon:'◷'};
    // Pago antes do trabalho: só o por hora ainda espera o turno; o de valor fixo já está resolvido.
    // Pago em parte antes (recebimento parcial): mostra o que ainda falta, em vez de "Recebido antes do trabalho".
    // No trabalho por hora, o turno ainda falta: o aviso continua ("falta o turno").
    if(entry.awaiting_shift&&entry.rest_cents)return {key:'confirmed',label:'Recebido em parte'+(state&&agendaUsesShift(entry,state.workplaces)?' · falta o turno':'')+' · '+brlText(entry.rest_cents)+' a receber'+(entry.rest_due_on?' previsto para '+dayMonth(entry.rest_due_on):''),icon:'◷'};
    // "Antes do trabalho" só quando o recebimento é de um dia anterior ao do trabalho; no mesmo dia ou depois, só "Recebido" (issue #63).
    if(entry.awaiting_shift&&state&&!agendaUsesShift(entry,state.workplaces)){const paid=(state.ledger||[]).find(r=>r.id===entry.entry_id);return {key:'received',label:paid&&paid.received_on&&paid.received_on<entry.date?'Recebido antes do trabalho':'Recebido',icon:'✓'};}
    return scheduleStatusOf(entry);
  };
  const scheduleStatusOf=entry=>entry.awaiting_shift?{key:'received',label:'Pago antes · falta o turno',icon:'✓'}:entry.status==='Possibilidade'?{key:'estimated',label:'Possibilidade',icon:'◇'}:{key:'confirmed',label:'Trabalho confirmado',icon:'✓'};
  // Trabalho que ainda espera o turno: o confirmado e o que consta concluído só porque foi pago antes (awaiting_shift vem do servidor).
  const agendaAwaitsShift=job=>job.state==='confirmed'||job.awaiting_shift===true;
  const agendaListed=(job,day)=>job.date>=day&&(!['cancelled','worked'].includes(job.state)||job.awaiting_shift===true);
  // Trabalho sugerido ao iniciar o turno: o escolhido na agenda; sem escolha, o do dia, confirmado antes do já pago (mesma ordem do fechamento).
  const shiftJob=(state,selectedId)=>{
    // Só trabalho por hora é sugerido e ligado ao turno (issue #45): o de valor fixo aguarda o recebimento.
    const waiting=state.schedule.filter(job=>agendaAwaitsShift(job)&&agendaUsesShift(job,state.workplaces));
    if(selectedId)return waiting.find(job=>job.id===selectedId)||null;
    const today=waiting.filter(job=>job.date===state.date);
    return today.find(job=>job.state==='confirmed')||today[0]||null;
  };
  // No trabalho já pago vale o que foi recebido: o fechamento só reaproveita o lançamento se o valor do turno for igual.
  const shiftJobCents=(job,ledger)=>{
    const paid=job.awaiting_shift?ledger.find(row=>row.id===job.entry_id):null;
    return paid?paid.amount_cents:job.agreed_cents||null;
  };

  // Clientes (issue #34): tipo e forma de pagamento do cadastro. Cadastro sem tipo (base antiga) é freelance.
  const brlText=cents=>{const digits=String(Math.round(cents)).padStart(3,'0');return 'R$ '+digits.slice(0,-2).replace(/\B(?=(\d{3})+(?!\d))/g,'.')+','+digits.slice(-2);};
  const clientCategory=place=>place&&place.category==='project'?'project':'freelance';
  // Linha da forma de pagamento: "Por hora: R$ 80,00/h", "Valor fixo por entrega: R$ 500,00", "Valor fixo por trabalho: R$ 250,00".
  const clientPayLabel=place=>{
    if(!place)return '';
    if(place.mode==='hourly')return 'Por hora: '+brlText(place.amount_cents)+'/h';
    return 'Valor fixo por '+(clientCategory(place)==='project'?'entrega':'trabalho')+': '+(place.amount_cents>0?brlText(place.amount_cents):'varia a cada trabalho');
  };
  // Clientes que usam o contador: só os que pagam por hora, freelance ou projeto (regra do dono, issue #45: valor fixo não tem turno).
  const usesCounter=place=>!!place&&place.mode==='hourly';
  // Horas escritas como 3:30, 3h30, 3h, 3,5 ou 3.5: minutos inteiros de 1 a 24 horas, ou null.
  const hoursMinutes=value=>{
    const raw=String(value==null?'':value).trim().toLowerCase().replace(/\s+/g,'');
    let minutes=null,m=/^(\d{1,2})(?::|h)([0-5]\d)?(?:min)?$/.exec(raw);
    if(m)minutes=Number(m[1])*60+Number(m[2]||0);
    else if((m=/^(\d{1,2})(?:[.,](\d{1,2}))?h?$/.exec(raw))){const fraction=m[2]?Number('0.'+m[2]):0;minutes=Math.round((Number(m[1])+fraction)*60);}
    return minutes!==null&&minutes>=1&&minutes<=1440?minutes:null;
  };
  const hoursLabel=minutes=>Math.floor(minutes/60)+'h'+String(minutes%60).padStart(2,'0');
  // Mesmo arredondamento do servidor (meio centavo para cima).
  const hourlyCents=(minutes,rate)=>Math.floor((2*minutes*rate+60)/120);  // inteiro, sem erro de ponto flutuante

  // Meus trabalhos e ganhos (issue #29). Data ISO somada de dias no calendário (sem fuso: meio-dia UTC).
  const isoAddDays=(iso,days)=>{
    if(!/^\d{4}-\d{2}-\d{2}$/.test(String(iso||''))||!Number.isInteger(days))return null;
    const [year,month,day]=iso.split('-').map(Number),moment=new Date(Date.UTC(year,month-1,day,12)+days*86400000);
    return Number.isNaN(moment.getTime())?null:moment.toISOString().slice(0,10);
  };
  // Prazo habitual do acordo: a data prevista sugerida é o dia do trabalho mais o prazo (0 = no próprio dia).
  const agreementDueDate=(workDate,days)=>Number.isInteger(days)&&days>=0&&days<=365?isoAddDays(workDate,days):null;
  const agreementLabel=days=>!Number.isInteger(days)?'Prazo habitual não informado':days===0?'Paga no dia do trabalho':'Paga '+days+(days===1?' dia':' dias')+' depois do trabalho';
  const durationLabel=minutes=>Number.isInteger(minutes)&&minutes>0?hoursLabel(minutes):'Tempo não informado';
  const hourlyRateLabel=cents=>Number.isInteger(cents)?brlText(cents)+'/h':'Sem base';
  const earningsCaption=report=>{const l=report&&report.labels;return l?[l.period,l.source,l.service,l.status,l.income_category,l.basis,l.undated].filter(Boolean).join(' · '):'';};

  const recalculate=state=>{
    const rows=state.ledger,active=rows.filter(r=>['pending','scheduled'].includes(r.status));
    const received=rows.filter(r=>r.status==='received'&&r.received_on>=state.goal_start&&r.received_on<=state.date&&r.received_on<=state.deadline).reduce((s,r)=>s+r.amount_cents,0);
    const pending=active.filter(r=>r.due_on&&r.due_on>=state.goal_start&&r.due_on<=state.deadline).reduce((s,r)=>s+r.amount_cents,0);
    const mr=rows.filter(r=>r.status==='received'&&r.received_on?.slice(0,7)===state.month&&r.received_on<=state.date&&countsInMonthly(incomeCategory(r),state.month)).reduce((s,r)=>s+r.amount_cents,0);
    const mp=active.filter(r=>r.due_on?.slice(0,7)===state.month&&countsInMonthly(incomeCategory(r),state.month)).reduce((s,r)=>s+r.amount_cents,0);
    return {...state,received_cents:received,pending_cents:pending,mapped_cents:received+pending,gap_cents:Math.max(0,state.goal_cents-received-pending),cash_gap_cents:Math.max(0,state.goal_cents-received),monthly_received_cents:mr,monthly_pending_cents:mp,monthly_gap_cents:state.monthly_target_cents?Math.max(0,state.monthly_target_cents-mr-mp):null,due:active.filter(r=>r.due_on&&r.due_on<=state.date)};
  };
  // Mês conhecido (AAAA-MM) de um lançamento sem a data do critério: pelo recebimento, só o recebido tem (o do recebimento);
  // pelo trabalho, o do recebimento ou, se ainda não entrou, o da previsão. Sem mês, não entra em período nenhum.
  const undatedMonth=(row,basis,wasReceived)=>{const known=String((basis==='work'?(wasReceived?row.received_on:row.due_on):(wasReceived?row.received_on:null))||'').slice(0,7);return /^\d{4}-(0[1-9]|1[0-2])$/.test(known)?known:null;};
  const report=(state,filters)=>{
    const f={from:state.goal_start,to:state.deadline,basis:'payment',status:'all',source:'',income_category:'',...filters};
    if(f.income_category&&!['salary','project','freelance'].includes(f.income_category))throw Error('Escolha um tipo de renda válido.');
    if(f.from>f.to)throw Error('A data inicial precisa ser anterior à final.');
    if(f.include_undated===undefined)f.include_undated=f.from===state.goal_start&&f.to===state.deadline;
    const rows=[],unknown=[],noMonth=[];
    for(const row of state.ledger){
      if(f.income_category&&incomeCategory(row)!==f.income_category)continue;
      if(f.source&&row.source!==f.source||f.status!=='all'&&row.status!==f.status)continue;
      const wasReceived=row.status==='received'||row.status==='cancelled'&&!!row.received_on;
      const when=f.basis==='work'?row.work_on:wasReceived?(row.received_date_exact?row.received_on:null):row.due_on;
      const item={...row,report_date:when};
      if(!when){
        // Regra do dono: valor sem dia exato entra no período pelo mês dele (igual a calculations.undated_month no servidor).
        const month=undatedMonth(row,f.basis,wasReceived);
        if(!month){noMonth.push(item);continue;}
        const last=new Date(Number(month.slice(0,4)),Number(month.slice(5)),0).getDate();
        if(f.to<month+'-01'||f.from>month+'-'+String(last).padStart(2,'0'))continue;
        unknown.push(item);if(f.include_undated)rows.push(item);
      }else if(when>=f.from&&when<=f.to)rows.push(item);
    }
    rows.sort((a,b)=>(b.report_date||'').localeCompare(a.report_date||'')||b.created_at.localeCompare(a.created_at));
    const totals=items=>({received_cents:items.filter(r=>r.status==='received').reduce((s,r)=>s+r.amount_cents,0),pending_cents:items.filter(r=>r.status==='pending').reduce((s,r)=>s+r.amount_cents,0),scheduled_cents:items.filter(r=>r.status==='scheduled').reduce((s,r)=>s+r.amount_cents,0),mapped_cents:items.filter(r=>r.status!=='cancelled').reduce((s,r)=>s+r.amount_cents,0),count:items.length,active_count:items.filter(r=>r.status!=='cancelled').length,undated_cents:items.filter(r=>!r.report_date&&r.status!=='cancelled').reduce((s,r)=>s+r.amount_cents,0)});
    const sources=[...new Set([...state.ledger.map(r=>r.source),...state.workplaces.map(r=>r.name)])].sort();
    const companies=sources.filter(s=>rows.some(r=>r.source===s)).map(source=>({source,...totals(rows.filter(r=>r.source===source))})).sort((a,b)=>b.received_cents-a.received_cents||b.mapped_cents-a.mapped_cents||a.source.localeCompare(b.source));
    return {filters:f,sources,rows,totals:totals(rows),undated:totals(unknown),no_month:totals(noMonth),companies};
  };
  // Avisos de Registros sobre valores sem dia exato: só lançamentos não cancelados, e cada frase só quando há algum.
  const reportNotes=(report,cash)=>{
    const f=report.filters,description=f.basis==='payment'?'dia exato de recebimento':'data do trabalho',parts=[];
    const undated=report.undated||{},noMonth=report.no_month||{};
    if(undated.active_count>0)parts.push(cash(undated.mapped_cents)+' em '+undated.active_count+' lançamento(s) sem '+description+', do mês deste período. '+(f.include_undated?'Esses valores estão incluídos no acumulado desta consulta, pelo mês, sem atribuir um dia a eles.':'Esses valores estão fora deste recorte. Marque a opção acima para consultar também esse acumulado.'));
    if(noMonth.active_count>0)parts.push(cash(noMonth.mapped_cents)+' em '+noMonth.active_count+' lançamento(s) sem data nenhuma ficam fora de qualquer período.');
    return parts;
  };
  /* Rei 3 (3.16.0). Contrato em docs/rei3/contratos.md, seções 7 e 9. Funções puras: nada aqui grava ou lê a rede. */
  const MONTH_NAMES=['janeiro','fevereiro','março','abril','maio','junho','julho','agosto','setembro','outubro','novembro','dezembro'];
  const monthName=month=>{const m=/^\d{4}-(\d{2})$/.exec(String(month||''));return m&&Number(m[1])>=1&&Number(m[1])<=12?MONTH_NAMES[Number(m[1])-1]:'';};
  // Resumo do cartão kind 'workplace' (cadastro pelo Rei, pedido 5). Espelho de rei_cadastro.summary (paridade em
  // tests/test_rei3_resumo.cjs). Forma igual a clients.pay_label; prazo e dia só quando informados. Nenhum valor é lançado.
  const workplaceCardSummary=p=>{
    const q=p&&typeof p==='object'?p:{},category=['freelance','project','salary'].includes(q.category)?q.category:'freelance';
    const name=String(q.name||'').trim().replace(/\s+/g,' ')||'nome a conferir',cents=moneyCents(q.amount===undefined||q.amount===null?'':String(q.amount));
    // Sem "Cadastro novo": é o título do cartão (revisão 3, o resumo não repete o título).
    const parts=[{freelance:'Freelance',project:'Projeto',salary:'Salário'}[category],name];
    if(category==='salary'){
      parts.push(cents>0?brlText(cents)+' por mês':'valor varia');
      parts.push(Number.isInteger(q.pay_day)&&q.pay_day>=1&&q.pay_day<=31?'costuma cair no dia '+q.pay_day:'dia varia');
    }else{
      const mode=q.mode==='hourly'?'hourly':'fixed';
      parts.push(clientPayLabel({mode,category,amount_cents:cents>0?cents:0}));
      parts.push(agreementLabel(q.payment_days));  // o mesmo rótulo da tela de Acordos (rei_cadastro.term_label)
    }
    return parts.join(' · ')+'. Nenhum valor é lançado.';
  };
  /* Visão atual (P2, D4): só na mensagem rei.overview.message_id que o servidor apontou. Números do retrato oficial: o ciclo do
   * mês da Visão (monthly_cycles) ou, no mês do painel, os mesmos números do painel. Sem rei.overview (ou mensagem que não é a
   * apontada), nada. "✓ Lançado. Meta de <mês>: R$ X de R$ Y" só depois de um lançamento confirmado (reason 'confirmed'), com o
   * mês da meta do lançamento (C7: em 02/01, um recebido de 31/12 diz "Meta de dezembro"). */
  const overviewView=(state,messageId)=>{
    const o=state&&state.rei&&state.rei.overview;
    if(!o||typeof o!=='object'||!Number.isInteger(o.message_id)||o.message_id!==messageId)return null;
    const month=/^\d{4}-\d{2}$/.test(String(o.month||''))?o.month:String(state.month||'');
    const cycle=(Array.isArray(state.monthly_cycles)?state.monthly_cycles:[]).find(c=>c&&c.month===month)||null;
    const current=month===state.month;
    const target=current?(Number(state.monthly_target_cents)||0):cycle?Number(cycle.target_cents)||0:0;
    const received=current?(Number(state.monthly_received_cents)||0):cycle?Number(cycle.received_cents)||0:0;
    const pending=current?(Number(state.monthly_pending_cents)||0):cycle?Number(cycle.pending_cents)||0:0;
    const known=target>0,name=monthName(month),percent=known?Math.round(percentage(received,target)):null;
    const gap=known?Math.max(0,target-received):null,confirmed=o.reason==='confirmed';
    const goal=known?'Meta de '+name+': '+brlText(received)+' de '+brlText(target)+'.':'Meta de '+name+' ainda não definida.';
    const receivables=(Array.isArray(o.receivables)?o.receivables:[]).filter(r=>r&&typeof r.label==='string'&&typeof r.value==='string'&&r.label.trim()&&r.value.trim()).slice(0,5)
      .map(r=>({entry_id:r.entry_id,label:r.label,value:r.value,aria:typeof r.aria==='string'&&r.aria.trim()?r.aria:'Caiu: '+r.label}));
    return {message_id:o.message_id,month,monthName:name,reason:confirmed?'confirmed':'question',line:confirmed?'✓ Lançado. '+goal:goal,
      received,pending,target:known?target:null,gap,percent,receivables,
      ring:known?percent+'% da meta de '+name+' recebidos':'Meta de '+name+' ainda não definida'};
  };
  // Opção que é link de painel (seção 9.3): valor começando com "#". O cliente navega; nada vai ao chat.
  const PANEL_LINKS=Object.freeze({'#esperando-voce':'confirmations','#novo-lancamento':'new-entry'});  // new-entry: o menu ＋ (C1, [Abrir formulário])
  const panelLink=value=>typeof value==='string'&&value.startsWith('#')?(PANEL_LINKS[value]||null):null;
  // Bom dia em até 3 bolhas: uma por linha; o que passar da terceira fica na última. Linhas vazias saem.
  const bubbleLines=text=>{const lines=String(text??'').split('\n').map(s=>s.trim()).filter(Boolean);return lines.length<=3?lines:[lines[0],lines[1],lines.slice(2).join(' ')];};
  /* Tecla no campo do chat (P4, D8): Enter envia em todo aparelho; Shift+Enter quebra a linha; durante a composição de acento ou
   * do teclado (isComposing ou keyCode 229) o Enter fica com o teclado ('compose': nada é enviado nem impedido, para o acento
   * ou a palavra se completar); vazio sem foto não envia ('none'). Devolve 'send', 'newline', 'compose' ou 'none'. */
  const composerKey=({key,shiftKey,isComposing,keyCode,text,photos}={})=>{
    if(key!=='Enter')return 'none';
    if(isComposing||keyCode===229)return 'compose';
    if(shiftKey)return 'newline';
    return String(text??'').trim()||Number(photos)>0?'send':'none';
  };
  /* Pagamentos do dia (P6, seção 9.1): a chave (data e horário) do pedido a /api/rei-payday quando o servidor diz que o horário
   * venceu (rei.payday.due); senão null. Lembretes desligados, nunca. */
  const paydayKey=state=>{
    const rei=state&&state.rei,p=rei&&rei.payday;
    if(!p||p.due!==true||!/^\d{4}-\d{2}-\d{2}$/.test(String(p.date||''))||!['09','13','19'].includes(p.slot))return null;
    if(rei.reminders==='off')return null;
    return p.date+':'+p.slot;
  };
  // Texto alternativo da foto anexada: com a data da mensagem (C13).
  const photoAlt=(message,index,total)=>{const iso=message&&typeof message.created_at==='string'?message.created_at.slice(0,10):'',when=/^\d{4}-\d{2}-\d{2}$/.test(iso)?' em '+iso.slice(8,10)+'/'+iso.slice(5,7)+'/'+iso.slice(0,4):'';return 'Foto'+(total>1?' '+(index+1)+' de '+total:'')+' anexada à conversa'+when;};
  const api={workplaceCardSummary,overviewView,panelLink,bubbleLines,composerKey,paydayKey,photoAlt,monthName,moneyField,moneyCentsLoose,moneyPaste,moneyBlur,moneyBlurLines,moneyTyping,moneyPasteDigits,moneyLiteral,moneyInput,undatedMonth,reportNotes,isoAddDays,agreementDueDate,agreementLabel,durationLabel,hourlyRateLabel,earningsCaption,clientCategory,clientPayLabel,usesCounter,hoursMinutes,hoursLabel,hourlyCents,moneyCents,placeKey,sourceCategory,isFixedIncome,incomeCategory,isFreelance,PROJETOS_NA_META_DO_MES_DESDE,projectsInMonthly,countsInMonthly,monthlyScope,monthlyRangeScope,categoryLabel,commissionDivisor,commissionFormula,percentage,inclusiveDays,metrics,status,agendaNeedsAction,scheduleStatus,agendaAwaitsShift,agendaPlace,jobPayMode,shiftConflict,agendaHourly,agendaUsesShift,agendaAwaitsPayment,agendaShiftLabel,agendaListed,shiftJob,shiftJobCents,cancelProposalView,quickReplies,dayOpeningPlan,dayOpeningDue,chatSignature,guidedSummary,recalculate,report};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.MetaPresentation=Object.freeze(api);
})(typeof window!=='undefined'?window:this);
