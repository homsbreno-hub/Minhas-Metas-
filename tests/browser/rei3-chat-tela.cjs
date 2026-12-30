/* Rei 3 (3.16.0), fatia S6: o chat na tela, no navegador. Contrato em docs/rei3/contratos.md, seções 3, 8 e 9.
 * WebKit e Chrome, celular de 390 px e computador de 1440 px, temas claro e escuro; movimento reduzido e sem preferência.
 * Servidor só de leitura (fixture.cjs, dados fictícios): o envio do chat é interceptado pelo teste e nunca chega ao servidor;
 * qualquer outra escrita reprova. Confere:
 *  - Visão atual ausente durante as perguntas (D4) e presente só na mensagem de state.rei.overview, com anel, "✓ Lançado. Meta
 *    de <mês>" e [Caiu!] de 44 px, contraste de 4,5:1 e nenhuma rolagem horizontal;
 *  - Enter envia (enterkeyhint "send"), Shift+Enter quebra a linha, composição (IME) e campo vazio não enviam, foto sem texto
 *    envia; o campo começa com 1 linha, cresce até 5 e o foco volta a ele depois do envio;
 *  - cartão "Lançamento" com [Confirmar] [Corrigir] e o link "Descartar" de 44 px;
 *  - bom dia em 3 bolhas: com movimento reduzido, todas de uma vez, sem "digitando"; sem preferência, "digitando" e depois as bolhas;
 *  - opção que é link de painel abre "Esperando você" sem enviar nada ao chat.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei3-chat-tela.cjs
 */
const {buildState,startServer,FIXTURE_DATE}=require('./fixture.cjs');
const {ENGINES,SIZES,THEMES,launch,context,loaded,checker}=require('./rei-common.cjs');

const GREETING='Bom dia, Pessoa de teste!\nEstá perto: 82% da meta do mês.\nVamos fazer algum registro hoje?';
function scenario(base){
 const state=structuredClone(base),messages=state.messages,last=messages[messages.length-1];
 const at=FIXTURE_DATE+'T10:00:00-03:00',next=Math.max(...messages.map(m=>m.id))+1;
 // Pergunta do passo a passo como última mensagem: botões e nenhuma Visão atual.
 messages.push({id:next,role:'user',text:'lança 200 do bar hoje',photo_ids:[],proposal:null,created_at:at},
  {id:next+1,role:'assistant',text:'Recebido ou a receber?',photo_ids:[],proposal:null,created_at:at});
 state.chat_options=[{label:'Já recebi',value:'já recebi'},{label:'Ver na lista',value:'#esperando-voce'}];
 state.rei={...(state.rei||{}),overview:null,initiative:null};
 return {state,proposalMessage:last,questionId:next+1};
}

(async()=>{
 const {check,finish}=checker();
 const base=buildState(),{state,proposalMessage,questionId}=scenario(base);
 const server=await startServer(state);
 const summary={};
 try{
  for(const engine of ENGINES){
   const browser=await launch(engine);
   try{
    for(const size of SIZES)for(const theme of THEMES)for(const motion of ['reduce','no-preference']){
     if(motion==='no-preference'&&theme==='escuro')continue;
     const label=`${engine} ${size.width} ${theme} ${motion}`;
     // Cada rodada parte do mesmo cenário (o servidor serve o objeto state, que o teste muda entre os passos).
     Object.assign(state,structuredClone(scenario(base).state));
     const made=await context(browser,size,theme,{reducedMotion:motion});
     const page=await made.newPage(),errors=[],sent=[];page.on('pageerror',e=>errors.push(e.message));
     await page.route('**/api/chat',async route=>{sent.push(route.request().postDataJSON());await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({ok:true})});});
     await page.clock.setFixedTime(new Date(FIXTURE_DATE+'T15:00:00-03:00'));
     await page.goto(server.origin+'/index.html');await loaded(page);
     if(!(await page.locator('#message-input').isVisible()))await page.locator('#open-assistant').click();
     await page.waitForTimeout(200);
     // D4: durante as perguntas, nenhuma Visão atual.
     check(await page.locator('#messages .assistant-overview').count()===0,`${label}: sem Visão atual durante as perguntas`);
     check(await page.locator('#messages .quick-replies button',{hasText:'Já recebi'}).count()===1,`${label}: botões da pergunta à vista`);
     // Visão atual apontada pelo servidor (resposta a "quanto falta?").
     state.rei={...state.rei,overview:{message_id:questionId,month:'2026-12',reason:'question',receivables:[{entry_id:'x',label:'R$ 275,00 · Bar Exemplo · 11/12',value:'recebi R$ 275,00 de Bar Exemplo previsto para 11/12',aria:'Caiu R$ 275,00 de Bar Exemplo'}]}};
     state.chat_options=[];
     await page.evaluate(()=>refresh());await page.waitForTimeout(200);
     const overview=await page.evaluate(id=>{
      const boxes=[...document.querySelectorAll('#messages .assistant-overview')],box=boxes[0];if(!box)return {count:0};
      const ring=box.querySelector('.overview-ring'),value=box.querySelector('.overview-ring-value'),caiu=box.querySelector('.overview-receivable .button');
      const host=box.closest('[data-rei-key]');
      return {count:boxes.length,host:host&&host.dataset.reiKey,ring:__rei.visible(ring)&&ring.getAttribute('role')==='img'&&!!ring.getAttribute('aria-label'),
       valueRatio:__rei.textContrast(value),labelRatio:__rei.textContrast(box.querySelector('.mini-number span')),caiu:caiu?{h:caiu.getBoundingClientRect().height,aria:caiu.getAttribute('aria-label')}:null,
       scroll:document.documentElement.scrollWidth-document.documentElement.clientWidth,list:document.querySelector('#messages').scrollWidth-document.querySelector('#messages').clientWidth};
     },questionId);
     check(overview.count===1&&overview.host==='m'+questionId,`${label}: Visão atual só na mensagem apontada ${JSON.stringify(overview)}`);
     check(overview.ring,`${label}: anel com papel de imagem e nome`);
     check(overview.valueRatio>=4.5&&overview.labelRatio>=4.5,`${label}: contraste do anel ${overview.valueRatio} e dos números ${overview.labelRatio}`);
     check(overview.caiu&&overview.caiu.h>=44&&overview.caiu.aria==='Caiu R$ 275,00 de Bar Exemplo',`${label}: [Caiu!] ${JSON.stringify(overview.caiu)}`);
     check(overview.scroll<=0&&overview.list<=0,`${label}: sem rolagem horizontal (${overview.scroll}/${overview.list})`);
     summary[label]={anel:overview.valueRatio};
     // Cartão de lançamento: [Confirmar] [Corrigir] e o link "Descartar".
     const cardButtons=await page.evaluate(id=>[...document.querySelectorAll(`[data-rei-key="m${id}"] .proposal-actions button`)].map(b=>({t:b.textContent,h:b.getBoundingClientRect().height,cls:b.className,ratio:__rei.textContrast(b),line:getComputedStyle(b).textDecorationLine})),proposalMessage.id);
     check(cardButtons.map(b=>b.t).join()==='Confirmar,Corrigir,Descartar'&&cardButtons.every(b=>b.h>=44)&&cardButtons[2].cls==='button link-button'&&cardButtons[2].ratio>=4.5&&cardButtons[2].line==='underline',`${label}: botões do cartão ${JSON.stringify(cardButtons)}`);
     // Campo: 1 linha, "Enviar" no teclado.
     const field=page.locator('#message-input');
     const start=await field.evaluate(e=>({hint:e.enterKeyHint||e.getAttribute('enterkeyhint'),rows:e.rows,h:e.getBoundingClientRect().height,line:parseFloat(getComputedStyle(e).lineHeight)}));
     check(start.hint==='send'&&start.rows===1,`${label}: campo de 1 linha com "Enviar" ${JSON.stringify(start)}`);
     // Shift+Enter quebra a linha e o campo cresce até 5 linhas.
     await field.click();await field.fill('');
     for(let i=0;i<7;i++){await field.type('linha '+i);await field.press('Shift+Enter');}
     const grown=await field.evaluate(e=>({value:e.value,h:e.getBoundingClientRect().height,line:parseFloat(getComputedStyle(e).lineHeight)}));
     check(sent.length===0&&grown.value.split('\n').length===8,`${label}: Shift+Enter quebra a linha sem enviar (${sent.length})`);
     check(grown.h>start.h&&grown.h<=grown.line*5+30,`${label}: o campo cresce até 5 linhas (${start.h} → ${grown.h}, linha ${grown.line})`);
     // Composição (IME): Enter com isComposing não envia nem é impedido.
     await field.fill('acentuaç');
     const composing=await field.evaluate(e=>{const event=new KeyboardEvent('keydown',{key:'Enter',isComposing:true,bubbles:true,cancelable:true});e.dispatchEvent(event);return event.defaultPrevented;});
     const legacy=await field.evaluate(e=>{const event=new KeyboardEvent('keydown',{key:'Enter',keyCode:229,bubbles:true,cancelable:true});e.dispatchEvent(event);return event.defaultPrevented;});
     await page.waitForTimeout(150);
     check(sent.length===0&&!composing&&!legacy,`${label}: Enter durante a composição não envia (${sent.length}, ${composing}, ${legacy})`);
     // Vazio não envia.
     await field.fill('   ');await field.press('Enter');await page.waitForTimeout(150);
     check(sent.length===0,`${label}: campo vazio não envia (${sent.length})`);
     // Enter envia; o foco volta ao campo.
     await field.fill('recebi 200 do bar hoje');await field.press('Enter');
     await page.waitForFunction(n=>!busy,null);await page.waitForTimeout(150);
     check(sent.length===1&&sent[0].text==='recebi 200 do bar hoje',`${label}: Enter envia ${JSON.stringify(sent)}`);
     check(await field.evaluate(e=>document.activeElement===e&&e.value===''),`${label}: o foco volta ao campo vazio depois do envio`);
     // Foto sem texto envia (o anexo é posto direto; o envio de fotos tem teste próprio).
     await page.evaluate(()=>{attached=[{id:'foto-ficticia',name:'comanda.jpg'}];renderAttachments();});
     await field.fill('');await field.press('Enter');await page.waitForFunction(()=>!busy,null);await page.waitForTimeout(150);
     check(sent.length===2&&sent[1].text===''&&JSON.stringify(sent[1].photo_ids)==='["foto-ficticia"]',`${label}: foto sem texto envia ${JSON.stringify(sent[1])}`);
     // Link de painel: abre "Esperando você" e não envia nada.
     state.chat_options=[{label:'Ver na lista',value:'#esperando-voce'}];await page.evaluate(()=>refresh());await page.waitForTimeout(150);
     await page.locator('#messages .quick-replies button',{hasText:'Ver na lista'}).click();await page.waitForTimeout(200);
     check(sent.length===2&&await page.evaluate(()=>document.body.dataset.view)==='confirmations',`${label}: link de painel abre Esperando você (${await page.evaluate(()=>document.body.dataset.view)}, envios ${sent.length})`);
     // Bom dia em 3 bolhas.
     if(!(await page.locator('#message-input').isVisible()))await page.evaluate(()=>toggleAssistant(true));
     const gid=Math.max(...state.messages.map(m=>m.id))+1;
     state.messages.push({id:gid,role:'assistant',text:GREETING,photo_ids:[],proposal:null,created_at:FIXTURE_DATE+'T15:00:00-03:00'});state.rei={...state.rei,overview:null,initiative:{date:FIXTURE_DATE,kind:'opening',message_id:gid,seen:true,visible:true}};state.chat_options=[];
     await page.evaluate(()=>{try{localStorage.removeItem('meta-ui:rei-bubbles');}catch{}return refresh();});await page.waitForTimeout(100);
     const bubbles=await page.evaluate(id=>{const card=document.querySelector(`[data-rei-key="m${id}"]`);return {typing:!!card.querySelector('.bubble-typing'),shown:[...card.querySelectorAll('.message-line:not(.bubble-typing)')].filter(l=>!l.hidden).length,total:card.querySelectorAll('.message-line:not(.bubble-typing)').length};},gid);
     if(motion==='reduce')check(!bubbles.typing&&bubbles.shown===3,`${label}: movimento reduzido mostra as 3 bolhas de uma vez ${JSON.stringify(bubbles)}`);
     else{
      check(bubbles.typing&&bubbles.shown===1&&bubbles.total===3,`${label}: "digitando" antes das bolhas ${JSON.stringify(bubbles)}`);
      await page.clock.runFor(1600).catch(()=>{});await page.waitForTimeout(1600);
      const after=await page.evaluate(id=>{const card=document.querySelector(`[data-rei-key="m${id}"]`);return {typing:!!card.querySelector('.bubble-typing'),shown:[...card.querySelectorAll('.message-line:not(.bubble-typing)')].filter(l=>!l.hidden).length};},gid);
      check(!after.typing&&after.shown===3,`${label}: depois de "digitando", as 3 bolhas ${JSON.stringify(after)}`);
     }
     check(errors.length===0,`${label}: erros na página ${errors.join(' | ')}`);
     await made.close();
    }
   }finally{await browser.close();}
  }
  check(server.writes()===0,`escritas no servidor de leitura: ${server.writes()}`);
 }finally{server.close();}
 finish('rei3-chat-tela',{contraste_anel:summary});
})().catch(error=>{console.error(error);process.exit(1);});
