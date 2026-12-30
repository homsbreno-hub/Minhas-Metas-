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
/* Rei 2 (3.15.0): a conversa é desenhada aos poucos, com chave pelo id da mensagem. Uma mensagem que já está na tela continua
 * sendo o mesmo elemento: só a parte que mudou é trocada, e um cartão com o editor aberto (ou um campo em edição) fica como está
 * até a pessoa salvar ou voltar (P10). Assim o #messages (role="log", aria-relevant="additions") anuncia só a mensagem nova.
 * Agrupamento: o mesmo papel com menos de 3 minutos entre uma mensagem e a seguinte forma um grupo; o nome aparece na primeira
 * bolha e a hora (com o leão de 28 px nas do Rei) só na última. */
const REI_GROUP_MS=3*60*1000;
function reiMessageTime(m){const t=m&&m.created_at?Date.parse(m.created_at):NaN;return Number.isFinite(t)?t:null;}
function reiGroups(messages){
 const list=Array.isArray(messages)?messages:[];
 const joined=i=>{if(i<=0||i>=list.length)return false;const a=list[i-1],b=list[i],ta=reiMessageTime(a),tb=reiMessageTime(b);return !!a&&!!b&&a.role===b.role&&ta!==null&&tb!==null&&tb>=ta&&tb-ta<REI_GROUP_MS;};
 return list.map((m,i)=>({first:!joined(i),last:!joined(i+1)}));
}
// D5: falta no mês = meta − recebido (nunca abaixo de zero); o a receber fica à parte. Sem meta do mês: null ("A definir").
function reiMonthGap(s){if(!s||!s.monthly_target_cents)return null;return Math.max(0,s.monthly_target_cents-(Number(s.monthly_received_cents)||0));}
// P13: durante a atualização otimista (state.__optimistic) a "Visão atual" mantém os últimos números oficiais.
// "A receber" é o a receber do mês (monthly_pending_cents, decisão do dono de 30/12/2026), ao lado de "Próximo passo · mês":
// a mesma definição do mês do resto do app (programado pela data prevista no mês; o que vence no mês seguinte não entra).
let reiOfficialNumbers=null;
function reiOverviewNumbers(s){
 const fresh={received:s.received_cents,pending:Number(s.monthly_pending_cents)||0,gap:reiMonthGap(s)};
 if(s.__optimistic&&reiOfficialNumbers)return reiOfficialNumbers;
 if(!s.__optimistic)reiOfficialNumbers=fresh;
 return fresh;
}
// Coloca os filhos de parent na ordem de desired, mexendo só no necessário: um elemento que já está no lugar não sai da página
// (não perde o foco nem é anunciado de novo). managed diz quais filhos são desta conversa (a bolha "digitando" não é).
function reiReconcile(parent,desired,managed=()=>true){
 if(typeof parent.insertBefore!=='function'){parent.replaceChildren(...desired);return;}  // página de mentira dos testes antigos
 const wanted=new Set(desired);
 for(const child of Array.from(parent.children))if(!wanted.has(child)&&managed(child))child.remove();
 desired.forEach((item,i)=>{const at=parent.children[i];if(at!==item)parent.insertBefore(item,at||null);});
}
// Uma parte da bolha: refeita só quando a assinatura muda; keep() segura a parte antiga (editor aberto).
function reiSlot(card,name,sig,build,keep){
 const parts=card._reiParts||(card._reiParts={}),old=parts[name];
 if(sig===null){delete parts[name];return null;}
 if(old&&(old._reiSig===sig||(keep&&keep(old))))return old;
 const made=build();if(made)made._reiSig=sig;parts[name]=made;return made;
}
function reiEditing(part){
 if(!part||typeof part.querySelector!=='function')return false;
 if(part.querySelector('.proposal-editor,.inline-confirm'))return true;
 const active=typeof document!=='undefined'?document.activeElement:null;
 return !!active&&typeof part.contains==='function'&&part.contains(active)&&/^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName||'');
}
// O que o cartão usa para se desenhar: se nada disso mudou, o cartão fica como está.
function reiProposalSig(p){
 const ledger=state.ledger||[],rows=ledger.filter(r=>(p.entry_id&&r.id===p.entry_id)||r.request_key===p.id),jobs=new Set(rows.map(r=>r.job).filter(Boolean));
 return JSON.stringify([p,rows,ledger.filter(r=>r.job&&jobs.has(r.job)),state.date,state.workplaces||null,p.kind==='tickets'?[state.active_shift||null,ledger.filter(r=>r.shift_id&&r.shift_id===p.shift_id).map(r=>r.shift_detail||null)]:0,
  (state.rei&&state.rei.cards&&state.rei.cards[p.id])||null,typeof centralBusy!=='undefined'&&!!centralBusy]);
}
function reiDisplayText(m,live){
 const text=live?live.text:m.text;
 return m.role==='assistant'?String(text).replace(/[🔴🟥🚨❌]/gu,'').replace(/^\s*[-*]\s+/gm,'').trim():text;
}
// Texto da bolha. O bom dia vivo (state.rei.live_message, D6) fica num span com aria-live="off" e é trocado no lugar, sem novo
// anúncio. O texto gravado (messages.text) nunca muda: o vivo é só exibição.
function reiTextPart(card,m,live){
 const raw=reiDisplayText(m,live),parts=card._reiParts||(card._reiParts={}),old=parts.text;
 if(old&&old._reiLive&&raw.length<=420){if(old._reiSpan.textContent!==raw)old._reiSpan.textContent=raw;old._reiSig='L'+raw;return old;}
 return reiSlot(card,'text',(live?'L':'T')+raw,()=>{
  if(live&&raw.length<=420){const p=node('p','message-text'),span=node('span','message-live',raw);span.setAttribute('aria-live','off');p.append(span);p._reiLive=true;p._reiSpan=span;return p;}
  if(raw.length>420&&m.role==='assistant'){const detail=node('details','message-details');detail.append(node('summary','',raw.slice(0,170).replace(/\s+\S*$/,'')+'… · ler análise'),node('p','',raw));return detail;}
  return node('p','',raw);
 });
}
function reiMessageCard(old,m,group,lastAssistantId){
 const card=old||node('article','');card.dataset.reiKey='m'+m.id;
 const className='message '+m.role+(group.first?'':' group-cont')+(group.last?' group-last':'');if(card.className!==className)card.className=className;
 const rei=state.rei||{},isLast=m.role==='assistant'&&m.id===lastAssistantId,live=m.role==='assistant'&&rei.live_message&&rei.live_message.message_id===m.id&&typeof rei.live_message.text==='string'?rei.live_message:null;
 const asOf=m.role==='assistant'&&rei.as_of?rei.as_of[String(m.id)]:null,numbers=isLast?reiOverviewNumbers(state):null,replies=isLast?MetaPresentation.quickReplies(state):[];
 const stamp=group.last&&m.created_at?new Date(m.created_at).toLocaleString('pt-BR',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',timeZone:'America/Sao_Paulo'}):'';
 const parts=[
  reiSlot(card,'title',m.role+(group.first?'1':'0'),()=>node('span','message-title'+(group.first?'':' sr-only'),m.role==='user'?'Você':'Rei')),
  reiSlot(card,'numbers',numbers?JSON.stringify(numbers):null,()=>{const box=node('div','assistant-overview'),list=node('div','assistant-numbers');list.setAttribute('aria-label','Visão atual dos registros');
   list.append(miniNumber('No bolso',cash(numbers.received),'received'),miniNumber('A receber',cash(numbers.pending),'confirmed'),miniNumber('Próximo passo · mês',numbers.gap===null?'A definir':cash(numbers.gap)));
   box.append(node('small','muted-note','Visão atual dos registros'),list);return box;}),
  reiTextPart(card,m,live),
  // P9: cartão fora do passo a passo editado depois de escrito. O texto gravado fica como estava; a nota traz o valor atual.
  reiSlot(card,'revised',m.role==='assistant'&&typeof m.revised_note==='string'&&m.revised_note.trim()?m.revised_note:null,()=>node('small','message-revised',m.revised_note)),
  reiSlot(card,'asof',typeof asOf==='string'&&/^\d{2}:\d{2}$/.test(asOf)?asOf:null,()=>node('small','message-as-of','valores de '+asOf+' · atuais no fim da conversa')),
  reiSlot(card,'meta',stamp||(group.last&&m.role==='assistant')?m.role+stamp:null,()=>{const meta=node('div','message-meta');
   if(m.role==='assistant'){const image=node('img','message-avatar');image.src='/lion-real.png';image.alt='';image.width=28;image.height=28;meta.append(image);}
   if(stamp)meta.append(node('small','message-date',stamp));return meta;}),
  ...(Array.isArray(m.photo_ids)?m.photo_ids:[]).map(id=>reiSlot(card,'photo:'+id,'1',()=>{const image=node('img');image.src='/api/photos/'+encodeURIComponent(id);image.alt='Foto anexada à conversa';image.loading='lazy';return image;})),
  reiSlot(card,'proposal',m.proposal?reiProposalSig(m.proposal):null,()=>renderStructuredProposal(m.proposal,true),reiEditing),
  reiSlot(card,'replies',replies.length?JSON.stringify(replies):null,()=>renderQuickReplies(replies))
 ].filter(Boolean);
 reiReconcile(card,parts);
 return card;
}
function renderStructuredMessages(){
 const root=$('messages'),nearBottom=root.scrollHeight-root.scrollTop-root.clientHeight<120,messages=state.messages||[];
 const current=new Map();for(const child of Array.from(root.children||[]))if(child.dataset&&child.dataset.reiKey)current.set(child.dataset.reiKey,child);
 const desired=[];
 if(!messages.length){let welcome=current.get('welcome');if(!welcome){welcome=node('div','message assistant');welcome.dataset.reiKey='welcome';welcome.append(node('span','message-title','Seu próximo passo'),node('p','','Escreva valor, empresa e data, por exemplo “recebi 180 de uma empresa ontem”. Eu monto e você confirma. Ou toque em “Fazer um registro” e eu pergunto passo a passo.'));}desired.push(welcome);}
 const lastAssistant=[...messages].reverse().find(m=>m.role==='assistant'),groups=reiGroups(messages);
 messages.forEach((m,i)=>{const old=current.get('m'+m.id);desired.push(reiMessageCard(old,m,groups[i],lastAssistant?.id));});
 reiReconcile(root,desired,child=>!!(child.dataset&&child.dataset.reiKey));
 // Rola para o fim só quando a pessoa já estava lá (ou enviando): quem rolou para ler o começo não é puxado por uma atualização.
 if(nearBottom||busy)root.scrollTop=root.scrollHeight;
 placeReiBadge(state.rei?state.rei.waiting:null);
 if(typeof assistantOpen!=='undefined'&&assistantOpen&&(typeof document==='undefined'||document.visibilityState!=='hidden'))reiMarkInitiativeSeen();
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
 const staleMark=p.status==='pending'&&state&&state.rei&&state.rei.cards?state.rei.cards[p.id]:null;
 if(staleMark&&staleMark.stale)return renderStaleProposal(root,p,staleMark.reason);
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
/* P7/P8: o registro do cartão mudou ou já foi resolvido em outra ação (state.rei.cards, calculado pelo servidor). O cartão não
 * confirma mais nada: mostra o valor atual do registro e só oferece Descartar. Ele nunca é descartado sozinho. */
function renderStaleProposal(root,p,reason){
 root.classList.add('proposal-stale');
 const row=p.entry_id?(state.ledger||[]).find(r=>r.id===p.entry_id):null,amounts=Array.isArray(p.amounts)&&p.amounts.length?p.amounts:null;
 root.append(node('strong','','Este lançamento mudou'),node('small','muted-note',(reason==='entry_closed'?'Este registro já foi resolvido em outra ação.':'Este registro mudou em outra ação depois desta sugestão.')+' Nada foi lançado por este cartão. Se ainda precisar, peça de novo ao Rei.'));
 const cents=row?row.amount_cents:amounts?centralMoney(amounts[0]):null;
 if(Number.isFinite(cents)){const values=node('div','proposal-values');values.append(miniNumber(row?.source||p.source||'Lançamento',cash(cents)));root.append(values);}
 if(row)root.append(statusBadge(MetaPresentation.status(row,state.date)));
 const actions=node('div','proposal-actions');actions.append(centralButton('Descartar',async()=>{try{await api('/api/discard',{id:p.id});await refresh();}catch(error){toast(error.message,true);}}));root.append(actions);return root;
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
 const save=node('button','button primary','Salvar revisão');save.type='submit';const cancel=centralButton('Voltar sem editar',()=>{form.remove();if(typeof renderMessages==='function'&&state)renderMessages();});form.append(save,cancel);form.addEventListener('submit',async event=>{event.preventDefault();save.disabled=true;try{const changes={};for(const [key,input]of Object.entries(fields)){if(input.disabled||input.value===original(key))continue;if(key==='amounts')changes[key]=input.value.split(/\n/).map(s=>s.trim()).filter(Boolean);else if(input.value)changes[key]=input.value;}await api('/api/proposal-edit',{id:p.id,revision:p.revision||0,changes});form.remove();await refresh();toast('Revisão salva. Confirme para registrar.');}catch(error){toast(error.message,true);save.disabled=false;}});root.append(form);form.querySelector('input,textarea,select')?.focus();
}
document.addEventListener('DOMContentLoaded',initializeAssistant);
/* Rei 2 (3.15.0): selo com o número do que o Rei pergunta e espera resposta (state.rei.waiting, calculado pelo servidor: a pergunta
 * do passo a passo, os cartões de Confirmar válidos de hoje e o da última mensagem do Rei, e o bom dia ainda não visto). Fica num
 * único botão de abrir o chat, o visível no tamanho atual (.mobile-assistant, #assistant-fab ou, se nenhum deles aparece,
 * #open-assistant). "9+" acima de 9. O número é aria-hidden e não pulsa; o nome do botão diz quantas perguntas esperam
 * ("Abrir o Rei, parceiro de metas, 2 perguntas do Rei esperando resposta"). O "pop" de 240 ms roda só quando o número sobe.
 * O selo some quando o número chega a 0, não quando o chat abre: abrir o chat só marca o bom dia como visto (/api/rei-seen). */
let reiBadgeCount=0;
function reiWaitingCount(waiting){const n=waiting&&typeof waiting==='object'?waiting.count:0;return typeof n==='number'&&Number.isInteger(n)&&n>0?n:0;}
function reiBadgeText(count){return count>9?'9+':String(count);}
function reiBadgeLabel(count){return count===1?'1 pergunta do Rei esperando resposta':count+' perguntas do Rei esperando resposta';}
function reiBadgeHost(){
 const shown=element=>!!element&&element.getClientRects().length>0&&getComputedStyle(element).visibility!=='hidden';
 return ['.view-nav .mobile-assistant','#assistant-fab','#open-assistant'].map(s=>document.querySelector(s)).find(shown)||null;
}
function clearReiBadge(keep){
 for(const badge of document.querySelectorAll('.rei-badge')){if(badge===keep)continue;const host=badge.parentElement;badge.remove();
  if(host){host.classList.remove('has-rei-badge');if(host.dataset.reiLabel!==undefined){host.setAttribute('aria-label',host.dataset.reiLabel);delete host.dataset.reiLabel;}}}
}
// waiting: state.rei.waiting ({count, items}); null ou undefined = sem selo. animate:false nunca anima; sem ele, anima se o número subiu.
function placeReiBadge(waiting,{animate}={}){
 const count=reiWaitingCount(waiting),rose=count>reiBadgeCount;reiBadgeCount=count;
 if(typeof document==='undefined'||typeof document.querySelectorAll!=='function')return;
 const host=count?reiBadgeHost():null,existing=host?host.querySelector(':scope>.rei-badge'):null,pop=rose&&animate!==false;
 clearReiBadge(pop?null:existing);if(!host)return;
 const badge=pop||!existing?node('span','rei-badge'+(pop?' rei-badge-pop':'')):existing;
 badge.textContent=reiBadgeText(count);badge.setAttribute('aria-hidden','true');
 if(host.dataset.reiLabel===undefined)host.dataset.reiLabel=host.getAttribute('aria-label')||host.textContent.trim();
 host.setAttribute('aria-label',host.dataset.reiLabel+', '+reiBadgeLabel(count));
 host.classList.add('has-rei-badge');if(badge!==existing)host.append(badge);
}
// Abrir o chat (toggleAssistant chama hideReiBadge, nome mantido): marca o bom dia de hoje como visto no servidor (D2), para
// todos os aparelhos. A pergunta e os cartões continuam no selo até serem respondidos. Falhou (sem rede, rota ausente): o selo
// fica e a próxima abertura tenta de novo.
let reiSeenSent=null;
function reiUnseenInitiative(s){const i=s&&s.rei?s.rei.initiative:null;return i&&i.seen===false&&i.visible!==false&&Number.isInteger(i.message_id)?i:null;}
async function reiMarkInitiativeSeen(){
 const initiative=reiUnseenInitiative(state);if(!initiative||typeof api!=='function')return;
 const key='rei-seen:initiative:'+initiative.date+':'+initiative.message_id;if(reiSeenSent===key)return;reiSeenSent=key;
 try{
  const result=await api('/api/rei-seen',{kind:'initiative',message_id:initiative.message_id,request_key:key});
  const sync=typeof window!=='undefined'&&window.ReiSync&&typeof window.ReiSync.apply==='function'?window.ReiSync:null;
  if(result&&result.state&&sync)sync.apply(result.state,'seen');else if(typeof refresh==='function')await refresh();
 }catch{reiSeenSent=null;}
}
function hideReiBadge(){reiMarkInitiativeSeen();}
// Alias temporário: app.js (abertura do dia) ainda chama showReiBadge(); a S5 tira a chamada e o selo passa a vir do ReiSync.apply.
function showReiBadge(){placeReiBadge(state&&state.rei?state.rei.waiting:null);}
if(typeof window!=='undefined')window.showReiBadge=showReiBadge;
// Mudou o tamanho ou o modo de exibição: o selo passa para o botão que ficou visível (sem repetir a animação).
if(typeof window!=='undefined'&&typeof window.addEventListener==='function')window.addEventListener('resize',()=>{if(reiBadgeCount)requestAnimationFrame(()=>placeReiBadge(state&&state.rei?state.rei.waiting:null,{animate:false}));});
if(typeof MutationObserver==='function'&&typeof document!=='undefined'&&document.documentElement)new MutationObserver(()=>{if(reiBadgeCount)requestAnimationFrame(()=>placeReiBadge(state&&state.rei?state.rei.waiting:null,{animate:false}));}).observe(document.documentElement,{attributes:true,attributeFilter:['data-display-mode']});
