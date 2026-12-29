const REI_LABEL='Abrir o Rei, parceiro de metas';  // #88: nome do chat nos botões de abrir (o texto visível é só "Rei")
function initializeAssistant(){
 const panel=$('assistant-panel'),shortcuts=node('div','assistant-shortcuts');shortcuts.id='assistant-shortcuts';
 // Atalhos: fill só preenche o campo, send envia na hora e photos abre a escolha de fotos. Nenhum envia nada ao abrir o painel.
 // O send envia o próprio texto, como os botões de resposta: o rascunho digitado e as fotos anexadas ficam no campo.
 const shortcutList=[{label:'Fazer um registro',mode:'send',text:'fazer um registro'},{label:'Lançar recebimento',mode:'fill',text:'Recebi R$ … de … em …'},{label:'Quanto falta?',mode:'send',text:'quanto falta?'},{label:'A receber',mode:'send',text:'o que tenho a receber?'},{label:'Últimos lançamentos',mode:'send',text:'últimos lançamentos'},{label:'Cancelar último',mode:'send',text:'cancela o último lançamento'},{label:'Enviar comandas',mode:'photos',text:'Confira os totais finais destas comandas e prepare os valores para eu confirmar.'}];
 for(const item of shortcutList){const button=centralButton(item.label,()=>{if(item.mode==='send'){sendChat(item.text);return;}const input=$('message-input');input.value=item.text;if(item.mode==='photos'){$('photo-input').click();return;}input.focus();});shortcuts.append(button);}
 panel.querySelector('.chat-composer').before(shortcuts);
 const fab=centralButton('Rei',()=>toggleAssistant(true));fab.id='assistant-fab';fab.setAttribute('aria-label',REI_LABEL);const image=node('img');image.src='/lion-real.png';image.alt='';image.width=28;image.height=28;fab.prepend(image);document.body.append(fab);
 const mobile=node('button','mobile-assistant','Rei');mobile.type='button';mobile.setAttribute('aria-label',REI_LABEL);mobile.addEventListener('click',()=>toggleAssistant(!assistantOpen));document.querySelector('.view-nav').append(mobile);
 const quick=$('quick-add-dialog').querySelector('.quick-actions');quick.append(node('span','eyebrow','EXPLORAR'));for(const [view,label]of[['analysis','Análises e projeções'],['settings','Empresas e ajustes']])quick.append(centralButton(label,()=>{$('quick-add-dialog').close();showView(view);}));
 renderMessages=renderStructuredMessages;renderProposal=renderStructuredProposal;if(state){renderMessages();renderAssistantDataNotice();}
}
/* Aviso dos dados enviados à IA (#46): bloco discreto em Ajustes, só com a IA configurada (state.ai_available). Sem IA, nada
 * aparece, e um bloco que existia (a IA foi desligada) sai na próxima renderização. O chat não mostra faixa nem diálogo. */
function renderAssistantDataNotice(){
 const old=$('assistant-data');
 if(!state||!state.ai_available){if(old)old.remove();return;}
 if(old)return;
 const block=node('section','panel assistant-data');block.id='assistant-data';block.dataset.view='settings';
 block.hidden=(document.body.dataset.view||'home')!=='settings';block.setAttribute('aria-labelledby','assistant-data-title');
 const title=node('h2','','Dados enviados à IA');title.id='assistant-data-title';
 const more=node('details','composition');  // mesmo padrão de "Ver composição": fechado, ＋/−, toque de 44 px
 more.append(node('summary','','Quando o assistente usa a IA'),
  node('p','muted-note','Ela só é chamada quando as regras não entendem o pedido ou quando há fotos. Nessa chamada vão para a OpenAI a mensagem, as fotos, a conversa recente (incluindo mensagens já respondidas por regras e cartões em aberto) e o contexto das metas.'),
  node('p','muted-note','O assistente só propõe: você confere e confirma no cartão antes de qualquer valor entrar nas metas.'));
 block.append(title,more);
 const anchor=$('cloud-device');if(anchor)anchor.before(block);else{const dashboard=document.querySelector('.dashboard');if(dashboard)dashboard.append(block);}
}
// Data de um cartão: com o ano sempre que ele não for o ano de hoje, para "05/01" não esconder 2027.
function cardDate(iso){return dateLabel(iso)+(iso&&state.date&&iso.slice(0,4)!==state.date.slice(0,4)?'/'+iso.slice(0,4):'');}
const incomeTypes=[['salary','Salário'],['project','Projeto'],['freelance','Freelance']];
function miniNumber(label,value,status='estimated'){const card=node('div','mini-number status-'+status);card.append(node('span','',label),node('strong','',value));return card;}
function renderStructuredMessages(){
 const root=$('messages'),nearBottom=root.scrollHeight-root.scrollTop-root.clientHeight<120;root.replaceChildren();
 if(!state.messages.length){const welcome=node('div','message assistant');welcome.append(node('span','message-title','Seu próximo passo'),node('p','','Escreva valor, empresa e data, por exemplo “recebi 180 de uma empresa ontem”. Eu monto e você confirma. Ou toque em “Fazer um registro” e eu pergunto passo a passo.'));root.append(welcome);}
 const lastAssistant=[...state.messages].reverse().find(m=>m.role==='assistant');
 for(const m of state.messages){const card=node('article','message '+m.role);card.append(node('span','message-title',m.role==='user'?'Você':'Rei'));
  const raw=m.role==='assistant'?m.text.replace(/[🔴🟥🚨❌]/gu,'').replace(/^\s*[-*]\s+/gm,'').trim():m.text;
  if(m.role==='assistant'&&m.id===lastAssistant?.id){const numbers=node('div','assistant-numbers');numbers.setAttribute('aria-label','Visão atual dos registros');numbers.append(miniNumber('No bolso',cash(state.received_cents),'received'),miniNumber('A receber',cash(state.pending_cents),'confirmed'),miniNumber('Próximo passo · mês',state.monthly_gap_cents===null?'A definir':cash(state.monthly_gap_cents)));card.append(node('small','muted-note','Visão atual dos registros'),numbers);}
  if(raw.length>420&&m.role==='assistant'){const detail=node('details','message-details');detail.append(node('summary','',raw.slice(0,170).replace(/\s+\S*$/,'')+'… · ler análise'),node('p','',raw));card.append(detail);}else card.append(node('p','',raw));
  if(m.created_at)card.append(node('small','message-date',new Date(m.created_at).toLocaleString('pt-BR',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',timeZone:'America/Sao_Paulo'})));
  for(const id of m.photo_ids){const image=node('img');image.src='/api/photos/'+encodeURIComponent(id);image.alt='Foto anexada à conversa';image.loading='lazy';card.append(image);}if(m.proposal)card.append(renderStructuredProposal(m.proposal,true));
  if(m.id===lastAssistant?.id){const replies=MetaPresentation.quickReplies(state);if(replies.length)card.append(renderQuickReplies(replies));}
  root.append(card);
 }
 if(nearBottom||busy)root.scrollTop=root.scrollHeight;
}
// Botões de resposta rápida, abaixo da última mensagem do assistente: tocar envia o valor como se a pessoa tivesse digitado.
// Rótulos e valores vêm do servidor e entram só por textContent.
function renderQuickReplies(options){const box=node('div','quick-replies');box.setAttribute('role','group');box.setAttribute('aria-label','Respostas rápidas');for(const option of options)box.append(centralButton(option.label,()=>sendChat(option.value)));return box;}
// Celular, primeiro acesso do dia: pré-mensagem pequena perto do botão do chat. Some sozinha; tocar nela (ou no botão) abre a conversa.
let openingTeaserTimer;
function hideOpeningTeaser(){clearTimeout(openingTeaserTimer);const bubble=$('opening-teaser');if(bubble)bubble.remove();}
function showOpeningTeaser(greeting,ms){
 hideOpeningTeaser();const anchor=$('open-assistant');if(!anchor||!greeting)return;
 const bubble=node('button','opening-teaser',greeting);bubble.type='button';bubble.id='opening-teaser';bubble.setAttribute('aria-label',greeting+' Abrir a conversa de hoje.');
 bubble.addEventListener('click',()=>{hideOpeningTeaser();toggleAssistant(true);});
 // A bolha é medida já na página (largura final) e só então posicionada: sai da esquerda do botão quando cabe; senão (botão
 // "Chat" à direita do cabeçalho de uma linha) encosta pela direita do botão. Nos dois casos fica dentro da tela.
 const rect=anchor.getBoundingClientRect();bubble.style.top=(rect.bottom+window.scrollY+8)+'px';bubble.style.left='0px';bubble.style.visibility='hidden';
 document.body.append(bubble);
 const width=bubble.getBoundingClientRect().width,room=document.documentElement.clientWidth,fromLeft=rect.left+width<=room-8;
 bubble.dataset.side=fromLeft?'start':'end';bubble.style.left=(Math.max(8,fromLeft?rect.left:Math.min(rect.right,room-8)-width)+window.scrollX)+'px';bubble.style.visibility='';
 openingTeaserTimer=setTimeout(hideOpeningTeaser,ms);
}
// inChat: o cartão está dentro da mensagem do chat que o trouxe. Fora dela (lista "Esperando você") ele mostra os próprios dados.
// "R$ 150,00 recebidos, R$ 50,00 continuam a receber" (menor: parcial), "R$ 250,00 recebidos (eram R$ 200,00 previstos)" (maior) ou o valor.
function receiveResult(row,amount){
 const paid=amount===undefined||amount===''?row.amount_cents:centralMoney(String(amount));
 if(!Number.isFinite(paid)||paid<=0)return '';
 // Menor: parcial da linha; com outros a receber no trabalho, diz também o total que o trabalho fica devendo.
 const rest=row.job?(state.ledger||[]).filter(r=>r.job===row.job&&r.id!==row.id&&['pending','scheduled'].includes(r.status)):[];
 if(paid<row.amount_cents)return cash(paid)+' recebidos, '+cash(row.amount_cents-paid)+' continuam a receber'+(rest.length?' nesta linha; o trabalho fica com '+cash(row.amount_cents-paid+rest.reduce((n,r)=>n+r.amount_cents,0))+' a receber':'');
 // Maior: a linha é quitada e o que passa vai para os outros a receber do mesmo trabalho (a mesma regra e o mesmo texto da central).
 const others=row.job?(state.ledger||[]).filter(r=>r.job===row.job&&r.id!==row.id&&['pending','scheduled'].includes(r.status)):[];
 if(paid>row.amount_cents&&others.length)return cash(paid)+' recebidos: '+cash(row.amount_cents)+' quitam esta linha e '+cash(paid-row.amount_cents)+' vão para os outros a receber do mesmo trabalho';
 if(paid>row.amount_cents)return cash(paid)+' recebidos (eram '+cash(row.amount_cents)+' previstos)';
 return cash(paid)+' recebidos';
}
function renderStructuredProposal(p,inChat=false){
 const root=node('div','proposal structured-proposal');root.dataset.proposalId=p.id;
 if(p.kind==='cancel_entry')return renderCancelProposal(root,p);
 if(p.status!=='pending'){const row=state.ledger.find(r=>r.request_key===p.id||r.id===p.entry_id);root.append(statusBadge(row?.status==='cancelled'?{key:'estimated',label:'Desfeito / cancelado no histórico',icon:'−'}:{key:p.status==='applied'&&row?.status==='received'?'received':p.status==='applied'&&['pending','scheduled'].includes(row?.status)?'confirmed':'estimated',label:p.status==='applied'?(row?.status==='received'?'Recebimento registrado':['pending','scheduled'].includes(row?.status)?'Registrado a receber':'Registrado no histórico'):'Descartado',icon:p.status==='applied'?'✓':'−'}));return root;}
 if(p.guided)return renderGuidedProposal(root,p,inChat);
 const row=p.entry_id?state.ledger.find(r=>r.id===p.entry_id):null,titles={receive:'Recebimento a confirmar',payment:'Novo recebimento',pending:'Trabalho a receber',scheduled:'Valor programado',tickets:'Comandas do turno',start:'Iniciar turno',close:'Encerrar turno',not_received:'Pagamento ainda não entrou'};
 root.append(node('strong','',titles[p.kind]||'Confira a proposta'),node('small','muted-note','Sugestão · só entra ao confirmar'));
 const values=node('div','proposal-values'),amounts=p.amounts?.length?p.amounts:row?[(row.amount_cents/100).toFixed(2)]:[];
 if(p.kind==='tickets'){const cents=amounts.map(centralMoney),sum=cents.reduce((n,c)=>n+(Number.isFinite(c)?c:0),0);const shift=state.active_shift&&(!p.shift_id||state.active_shift.id===p.shift_id)?state.active_shift:state.ledger.find(r=>r.shift_id&&r.shift_id===p.shift_id)?.shift_detail,divisor=shift?.commission_divisor||null;values.append(miniNumber('Comandas fechadas',cash(sum)),divisor?miniNumber('Comissão · total '+MetaPresentation.commissionFormula(divisor),cash(Math.round(sum/divisor))):miniNumber('Comissão','calculada ao confirmar'));root.append(node('small','',amounts.length+' comanda(s) para conferir'));}
 else if(amounts.length)values.append(miniNumber(row?.source||p.source||'Valor',cash(centralMoney(amounts[0]))));
 // Recebimento com outro valor (decisões 7 e 8): o cartão diz o resultado e acompanha a edição do valor.
 const result=p.kind==='receive'&&row?node('small','proposal-result',receiveResult(row,amounts[0])):null;
 if(p.source&&!amounts.length)root.append(node('p','',p.source));if(p.label)root.append(node('small','',p.label));if(values.childElementCount)root.append(values);if(result)root.append(result);
 // O tipo de renda decide se o valor conta na meta do mês (só freelances): fica à vista antes de confirmar.
 if(['payment','pending','scheduled'].includes(p.kind))root.append(node('small','proposal-category','Tipo de renda: '+MetaPresentation.categoryLabel(p)));
 const detail=node('div','proposal-dates');if(p.work_date)detail.append(node('span','','Trabalho '+cardDate(p.work_date)));if(p.date)detail.append(node('span','',(p.kind==='pending'||p.kind==='scheduled'?'Pagamento previsto ':'Data ')+cardDate(p.date)));if(p.start_time||p.end_time)detail.append(node('span','',p.start_time||p.end_time));if(p.fixed_amount)detail.append(node('span','','Valor fechado: '+cash(centralMoney(p.fixed_amount))));root.append(detail);
 const actions=node('div','proposal-actions');actions.append(centralButton('Confirmar',()=>applyCentralProposal(p),true),centralButton('Editar',()=>editProposalInline(root,p,amounts)),centralButton('Cancelar',async()=>{try{await api('/api/discard',{id:p.id});await refresh();}catch(error){toast(error.message,true);}}));root.append(actions);return root;
}
// Cartão do passo a passo: no chat, o resumo de uma linha é a própria mensagem e aqui ficam só os três botões, sem limite de tempo.
// Fora do chat (lista "Esperando você") a mensagem não está à vista: o cartão traz o resumo, para ninguém confirmar sem ver os dados.
function renderGuidedProposal(root,p,inChat){
 const row=p.entry_id?state.ledger.find(r=>r.id===p.entry_id):null,amounts=p.amounts?.length?p.amounts:row?[(row.amount_cents/100).toFixed(2)]:[];
 if(!inChat)root.append(node('strong','','Registro do passo a passo'),node('p','guided-summary',MetaPresentation.guidedSummary(p,state)));
 const actions=node('div','proposal-actions');
 actions.append(centralButton('Confirmar lançamento',()=>applyCentralProposal(p),true),centralButton('Editar',()=>editProposalInline(root,p,amounts)),centralButton('Desfazer',async()=>{try{await api('/api/discard',{id:p.id});await refresh();}catch(error){toast(error.message,true);}}));
 root.append(actions);return root;
}
// Cartão de cancelamento pedido pelo chat: mostra o lançamento atual e só cancela na confirmação. Não tem edição.
function renderCancelProposal(root,p){
 const row=state.ledger.find(r=>r.id===p.entry_id),view=MetaPresentation.cancelProposalView(p,row);
 if(['cancelled','undone','kept'].includes(view.mode)){root.append(statusBadge({key:'estimated',label:view.label,icon:view.mode==='kept'?'−':'✓'}));return root;}
 const discard=label=>centralButton(label,async()=>{try{await api('/api/discard',{id:p.id});await refresh();}catch(error){toast(error.message,true);}});
 const values=node('div','proposal-values'),actions=node('div','proposal-actions');
 if(view.mode==='stale'){root.append(node('strong','',view.label));values.append(miniNumber(row?.source||p.source||'Lançamento',cash(row?.amount_cents??p.amount_cents??0)));actions.append(discard('Descartar'));root.append(values,actions);return root;}
 root.append(node('strong','','Cancelar lançamento'),node('small','muted-note','Nada muda até você confirmar. O histórico é preservado.'));
 values.append(miniNumber(row.source,cash(row.amount_cents)));root.append(values);if(row.label)root.append(node('small','',row.label));
 const detail=node('div','proposal-dates');
 if(row.status==='received')detail.append(node('span','','Recebido em '+(row.received_date_exact===false?new Date(row.received_on+'T12:00:00').toLocaleDateString('pt-BR',{month:'2-digit',year:'numeric'}):cardDate(row.received_on))));
 else detail.append(node('span','','Pagamento previsto '+cardDate(row.due_on)));
 if(row.work_on)detail.append(node('span','','Trabalho '+cardDate(row.work_on)));
 root.append(detail,statusBadge(MetaPresentation.status(row,state.date)));
 const confirm=centralButton('Cancelar lançamento',()=>applyCentralProposal(p));confirm.classList.add('danger');
 actions.append(confirm,discard('Manter'));root.append(actions);return root;
}
function editProposalInline(root,p,amounts){
 if(p.kind==='cancel_entry')return;
 if(root.querySelector('.proposal-editor'))return;const form=node('form','proposal-editor'),fields={};
 // Valores do cartão no formato brasileiro (issue #89). "original" compara com o texto mostrado: campo não mexido não vai no envio.
 const asField=value=>{const cents=MetaPresentation.moneyCents(String(value??''));return value!==undefined&&value!==null&&String(value).trim()&&cents!==null?MetaPresentation.moneyField(cents):String(value??'');},shown={amounts:amounts.map(asField).join('\n'),fixed_amount:asField(p.fixed_amount)};
 if(amounts.length||['tickets','payment','pending','scheduled','receive'].includes(p.kind)){const label=node('label','field',p.kind==='tickets'?'Comandas, uma por linha (R$)':'Valor (R$)'),input=node('textarea');input.rows=p.kind==='tickets'?Math.min(5,Math.max(2,amounts.length)):1;input.value=shown.amounts;if(p.kind==='tickets'){input.inputMode='decimal';if(input.dataset)input.dataset.moneyLines='';}else MetaPresentation.moneyInput(input);input.required=true;label.append(input);form.append(label);fields.amounts=input;
  // Cartão de recebimento: a linha do resultado acompanha o valor digitado.
  const live=root.querySelector('.proposal-result'),entry=p.kind==='receive'&&p.entry_id?state.ledger.find(r=>r.id===p.entry_id):null;
  if(live&&entry)input.addEventListener('input',()=>{live.textContent=receiveResult(entry,input.value.split(/\n/)[0].trim());});}
 if(['payment','pending','scheduled'].includes(p.kind)){fields.source=centralField(form,'Empresa / origem','text',p.source||'');fields.source.required=true;fields.label=centralField(form,'Descrição','text',p.label||'Trabalho informado');
  fields.income_category=centralField(form,'Tipo de renda','select','');for(const [value,label]of incomeTypes){const option=node('option','',label);option.value=value;fields.income_category.append(option);}fields.income_category.value=MetaPresentation.incomeCategory(p);}
 if(p.hours&&['payment','pending','scheduled'].includes(p.kind)){fields.hours=centralField(form,'Horas trabalhadas','text',p.hours);fields.hours.inputMode='decimal';fields.hours.required=true;}  // lançamento por horas: o valor acompanha as horas
 if(p.kind!=='tickets'){fields.date=centralField(form,['pending','scheduled'].includes(p.kind)?'Previsão de recebimento':'Data','date',p.date||state.date);fields.date.required=true;if(['receive','payment','start','close'].includes(p.kind))fields.date.max=state.date;}
 // Data do trabalho: a que o cartão já tem, ou a do freelance agendado. Salário e projeto não têm dia de trabalho: sem
 // data no cartão, o campo só aparece (e só vai no envio) quando o tipo escolhido for Freelance.
 if(p.work_date||p.kind==='scheduled')fields.work_date=centralField(form,'Data do trabalho','date',p.work_date||state.date);
 const syncWorkDate=()=>{if(!fields.work_date)return;const needed=!!p.work_date||fields.income_category?.value==='freelance';fields.work_date.required=needed;fields.work_date.disabled=!needed;if(fields.work_date.parentNode)fields.work_date.parentNode.hidden=!needed;};
 // O tipo adivinhado pela origem acompanha a origem corrigida, enquanto a pessoa não escolhe o tipo: trocar a empresa do salário por
 // um bar não pode deixar o freelance gravado como salário. Tipo escolhido de propósito (diferente do da origem) fica.
 if(fields.income_category){let chosen=MetaPresentation.sourceCategory(p.source,state)!==fields.income_category.value;
  fields.income_category.addEventListener('change',()=>{chosen=true;syncWorkDate();});
  fields.source.addEventListener('input',()=>{if(chosen)return;fields.income_category.value=MetaPresentation.sourceCategory(fields.source.value,state);syncWorkDate();});}
 syncWorkDate();
 for(const [key,label]of[['start_time','Chegada'],['end_time','Saída'],['expected_end','Saída prevista']])if(p[key])fields[key]=centralField(form,label,'time',p[key]);
 if(p.kind==='start'){fields.workplace_id=centralField(form,'Trabalho do contador','select','');for(const place of state.workplaces.filter(MetaPresentation.usesCounter)){const option=node('option','',place.name);option.value=place.id;fields.workplace_id.append(option);}fields.workplace_id.value=p.workplace_id||'';fields.fixed_amount=MetaPresentation.moneyInput(centralField(form,'Valor fechado (R$), se pagar por trabalho','text',shown.fixed_amount));}
 // Só vai no envio o que difere do cartão: um campo que a pessoa não mexeu não sobrescreve o que o servidor guardou.
 const original=key=>key in shown?shown[key]:key==='income_category'?MetaPresentation.incomeCategory(p):String(p[key]??'');
 const save=node('button','button primary','Salvar revisão');save.type='submit';const cancel=centralButton('Voltar sem editar',()=>form.remove());form.append(save,cancel);form.addEventListener('submit',async event=>{event.preventDefault();save.disabled=true;try{const changes={};for(const [key,input]of Object.entries(fields)){if(input.disabled||input.value===original(key))continue;if(key==='amounts')changes[key]=input.value.split(/\n/).map(s=>s.trim()).filter(Boolean);else if(input.value)changes[key]=input.value;}await api('/api/proposal-edit',{id:p.id,revision:p.revision||0,changes});await refresh();toast('Revisão salva. Confirme para registrar.');}catch(error){toast(error.message,true);save.disabled=false;}});root.append(form);form.querySelector('input,textarea,select')?.focus();
}
document.addEventListener('DOMContentLoaded',initializeAssistant);
/* #88: selo "1" do Rei. Aparece só quando POST /api/day-open devolve first:true e o chat está fechado, num único botão de abrir o
 * chat: o visível no tamanho atual (.mobile-assistant, #assistant-fab ou, se nenhum deles aparece, #open-assistant). Fica só no
 * cliente (nada é gravado) e some ao abrir o chat. O número é aria-hidden; o nome do botão ganha ", 1 mensagem nova". */
let reiBadgeOn=false;
function reiBadgeHost(){
 const shown=element=>!!element&&element.getClientRects().length>0&&getComputedStyle(element).visibility!=='hidden';
 return ['.view-nav .mobile-assistant','#assistant-fab','#open-assistant'].map(s=>document.querySelector(s)).find(shown)||null;
}
function clearReiBadge(){
 for(const badge of document.querySelectorAll('.rei-badge')){const host=badge.parentElement;badge.remove();
  if(host){host.classList.remove('has-rei-badge');if(host.dataset.reiLabel!==undefined){host.setAttribute('aria-label',host.dataset.reiLabel);delete host.dataset.reiLabel;}}}
}
function placeReiBadge(animate){
 clearReiBadge();if(!reiBadgeOn||assistantOpen)return;const host=reiBadgeHost();if(!host)return;
 const badge=node('span','rei-badge'+(animate?' rei-badge-pop':''),'1');badge.setAttribute('aria-hidden','true');
 const label=host.getAttribute('aria-label')||host.textContent.trim();host.dataset.reiLabel=label;host.setAttribute('aria-label',label+', 1 mensagem nova');
 host.classList.add('has-rei-badge');host.append(badge);
}
function showReiBadge(){if(assistantOpen){reiBadgeOn=false;return;}reiBadgeOn=true;placeReiBadge(true);}  // chat aberto: o bom dia já foi lido, o selo não volta
function hideReiBadge(){reiBadgeOn=false;clearReiBadge();}
// Mudou o tamanho ou o modo de exibição: o selo passa para o botão que ficou visível (sem repetir a animação).
if(typeof window!=='undefined'&&typeof window.addEventListener==='function')window.addEventListener('resize',()=>{if(reiBadgeOn)requestAnimationFrame(()=>placeReiBadge(false));});
if(typeof MutationObserver==='function'&&typeof document!=='undefined'&&document.documentElement)new MutationObserver(()=>{if(reiBadgeOn)requestAnimationFrame(()=>placeReiBadge(false));}).observe(document.documentElement,{attributes:true,attributeFilter:['data-display-mode']});
