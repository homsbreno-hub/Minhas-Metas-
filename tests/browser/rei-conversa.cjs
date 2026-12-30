/* Rei 2 (3.15.0), S6: a conversa no navegador. WebKit e Chrome, celular de 390 px e computador de 1440 px, temas claro e escuro.
 * Servidor só de leitura (fixture.cjs, dados fictícios) com state.rei acrescentado aqui; qualquer escrita reprova.
 *  - a mensagem 1 é o mesmo elemento depois de uma atualização, e a conversa não rola para o lado;
 *  - o editor de um cartão aberto no chat (com o valor digitado e o foco) sobrevive a uma atualização e aos 60 s da consulta;
 *  - bolhas agrupadas: hora e leão de 28 px só na última do grupo;
 *  - bom dia vivo (live_message): o texto muda no mesmo nó, com aria-live="off";
 *  - "valores de HH:MM · atuais no fim da conversa" com contraste de 4,5:1 ou mais;
 *  - cartão que mudou: "Este lançamento mudou", só Descartar;
 *  - cartão editado fora do passo a passo: a nota "(revisado: R$ X)" na bolha (P9);
 *  - "Próximo passo · mês" = meta − recebido (D5).
 * O selo (0, 1, 2 e 9+, nome do botão, some quando respondido, não volta no reload nem no segundo aparelho) está em rei-badge.cjs.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei-conversa.cjs
 */
const {buildState,startServer,FIXTURE_DATE}=require('./fixture.cjs');
const {ENGINES,SIZES,THEMES,launch,context,until,loaded,checker}=require('./rei-common.cjs');
const neutralRei=()=>({waiting:{count:0,items:[]},draft:{active:false,asked_message_id:null,field:null},initiative:null,due:{missed_month:null},live_message:null,as_of:{},cards:{},reminders:'all',next_expiry_at:null});

(async()=>{
 const {check,finish}=checker();
 const state=buildState();
 // Mensagens antigas com 10 minutos entre si (cada uma é um grupo); as duas últimas do Rei, com 1 minuto entre elas, formam um grupo.
 const n=state.messages.length;
 state.messages.forEach((m,i)=>{const minutes=i<n-2?i*10:(n-3)*10+5+(i-(n-2));m.created_at=new Date(Date.parse(FIXTURE_DATE+'T08:00:00-03:00')+minutes*60000).toISOString();});
 if(state.messages[n-1].role!=='assistant'||state.messages[n-2].role!=='assistant')throw Error('fixture: as duas últimas deveriam ser do Rei');
 const withCard=state.messages.find(m=>m.proposal&&m.proposal.status==='pending');
 if(!withCard)throw Error('fixture sem cartão pendente no chat');
 const server=await startServer(state);
 try{
  for(const engine of ENGINES){
   const browser=await launch(engine);
   try{
    for(const size of SIZES)for(const theme of THEMES){
     const tag=`${engine} ${size.width} ${theme}`;
     state.rei=neutralRei();
     const made=await context(browser,size,theme,{reducedMotion:'reduce'});
     await made.clock.install({time:new Date(FIXTURE_DATE+'T15:00:00-03:00')});await made.clock.resume();
     const page=await made.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
     await page.goto(server.origin+'/index.html');await loaded(page);
     await page.evaluate(()=>{document.querySelector('#opening-teaser')?.remove();if(!assistantOpen)toggleAssistant(true,false);});await until(page,()=>assistantOpen===true);
     await page.waitForTimeout(300);
     const firstId=state.messages[0].id,lastId=state.messages.at(-1).id;
     // Mesmo elemento depois de uma atualização.
     await page.evaluate(id=>{window.__first=document.querySelector(`#messages [data-rei-key="m${id}"]`);},firstId);
     await page.evaluate(()=>refresh());
     check(await page.evaluate(id=>!!window.__first&&window.__first===document.querySelector(`#messages [data-rei-key="m${id}"]`)&&window.__first.isConnected,firstId),`${tag}: a mensagem 1 é o mesmo elemento depois da atualização`);
     check(await page.evaluate(()=>document.querySelector('#messages').getAttribute('aria-relevant'))==='additions',`${tag}: #messages com aria-relevant="additions"`);
     // Agrupamento: só as duas últimas do Rei formam um grupo.
     const groups=await page.evaluate(()=>[...document.querySelectorAll('#messages [data-rei-key]')].map(e=>({cls:e.className,date:!!e.querySelector('.message-date'),avatar:(()=>{const a=e.querySelector('.message-avatar');if(!a)return null;const r=a.getBoundingClientRect();return {w:Math.round(r.width),h:Math.round(r.height),alt:a.alt,shown:__rei.visible(a)};})()})));
     const rei=groups.slice(-2);
     check(groups.slice(0,-2).every(g=>!/group-cont/.test(g.cls)&&g.date)&&!/group-cont/.test(rei[0].cls)&&/group-cont/.test(rei[1].cls)&&!rei[0].date&&!rei[0].avatar&&rei[1].date&&rei[1].avatar&&rei[1].avatar.w===28&&rei[1].avatar.h===28&&rei[1].avatar.alt===''&&rei[1].avatar.shown,`${tag}: grupo do Rei ${JSON.stringify(groups)}`);
     // Visão atual (D5): meta − recebido, sem o previsto. Rei 3 (D4): só na mensagem que o servidor aponta em state.rei.overview.
     check(await page.locator('#messages .assistant-overview').count()===0,`${tag}: sem state.rei.overview, nenhuma Visão atual`);
     state.rei={...neutralRei(),overview:{message_id:lastId,month:state.month,reason:'question',receivables:[]}};await page.evaluate(()=>refresh());await page.waitForTimeout(150);
     const overview=await page.evaluate(()=>{const n=[...document.querySelectorAll('#messages .assistant-numbers .mini-number')].map(e=>e.querySelector('strong').textContent);
      return {shown:n,expected:state.monthly_target_cents?cash(Math.max(0,state.monthly_target_cents-state.monthly_received_cents)):'A definir',pending:cash(state.monthly_pending_cents||0)};});
     check(overview.shown[2]===overview.expected,`${tag}: Próximo passo · mês ${JSON.stringify(overview)}`);
     // "A receber" é o do mês (decisão do dono de 30/12/2026), o mesmo do painel do mês.
     check(overview.shown[1]===overview.pending,`${tag}: A receber do mês ${JSON.stringify(overview)}`);
     // Editor aberto: sobrevive à atualização e aos 60 s, com o valor digitado e o foco.
     const card=page.locator(`#messages [data-rei-key="m${withCard.id}"] .structured-proposal`);
     await card.locator('.proposal-actions button',{hasText:/^Corrigir$/}).click();
     const field=card.locator('.proposal-editor textarea').first();await field.fill('333,33');await field.focus();
     await page.evaluate(()=>refresh());
     await page.clock.fastForward(61000);await page.waitForTimeout(500);
     const kept=await page.evaluate(id=>{const f=document.querySelector(`#messages [data-rei-key="m${id}"] .proposal-editor textarea`);return {exists:!!f,value:f?.value,focus:document.activeElement===f};},withCard.id);
     check(kept.exists&&kept.value==='333,33'&&kept.focus,`${tag}: o editor sobrevive à atualização e aos 60 s ${JSON.stringify(kept)}`);
     await card.locator('.proposal-editor button',{hasText:/^Voltar sem editar$/}).click();
     check(await card.locator('.proposal-editor').count()===0,`${tag}: Voltar sem editar fecha o editor`);
     // Bom dia vivo: o texto muda no mesmo nó.
     state.rei={...neutralRei(),live_message:{message_id:lastId,text:'Bom dia! Texto vivo 1.'}};await page.evaluate(()=>refresh());
     await page.evaluate(id=>{window.__live=document.querySelector(`#messages [data-rei-key="m${id}"] .message-live`);},lastId);
     state.rei={...neutralRei(),live_message:{message_id:lastId,text:'Bom dia! Texto vivo 2.'}};await page.evaluate(()=>refresh());
     const live=await page.evaluate(id=>{const s=document.querySelector(`#messages [data-rei-key="m${id}"] .message-live`);return {same:!!s&&s===window.__live,text:s?.textContent,live:s?.getAttribute('aria-live')};},lastId);
     check(live.same&&live.text==='Bom dia! Texto vivo 2.'&&live.live==='off',`${tag}: bom dia vivo no mesmo nó ${JSON.stringify(live)}`);
     // Valores de HH:MM e cartão que mudou.
     state.rei={...neutralRei(),as_of:{[String(lastId)]:'09:11'},cards:{[withCard.proposal.id]:{stale:true,reason:'entry_changed'}}};await page.evaluate(()=>refresh());
     const note=await page.evaluate(id=>{const n=document.querySelector(`#messages [data-rei-key="m${id}"] .message-as-of`);return n?{text:n.textContent,ratio:__rei.textContrast(n),font:parseFloat(getComputedStyle(n).fontSize)}:null;},lastId);
     check(note&&note.text==='valores de 09:11 · atuais no fim da conversa'&&note.ratio>=4.5&&note.font>=12,`${tag}: nota do horário ${JSON.stringify(note)}`);
     const stale=await card.evaluate(e=>({text:e.textContent,buttons:[...e.querySelectorAll('button')].map(b=>b.textContent.trim())}));
     check(/Este lançamento mudou/.test(stale.text)&&JSON.stringify(stale.buttons)==='["Descartar"]',`${tag}: cartão que mudou ${JSON.stringify(stale)}`);
     // P9: a nota "(revisado: R$ X)" do cartão editado aparece na bolha, legível (revisão da integração).
     withCard.revised_note='(revisado: R$ 150,00)';await page.evaluate(()=>refresh());
     const revised=await page.evaluate(id=>{const n=document.querySelector(`#messages [data-rei-key="m${id}"] .message-revised`);return n?{text:n.textContent,ratio:__rei.textContrast(n),font:parseFloat(getComputedStyle(n).fontSize)}:null;},withCard.id);
     delete withCard.revised_note;
     check(revised&&revised.text==='(revisado: R$ 150,00)'&&revised.ratio>=4.5&&revised.font>=12,`${tag}: nota de revisado na bolha ${JSON.stringify(revised)}`);
     const scroll=await page.evaluate(()=>{const l=document.querySelector('#messages');return {page:document.documentElement.scrollWidth-document.documentElement.clientWidth,list:l.scrollWidth-l.clientWidth};});
     check(scroll.page<=0&&scroll.list<=0,`${tag}: sem rolagem horizontal ${JSON.stringify(scroll)}`);
     check(errors.length===0,`${tag}: erros na página ${errors.join(' | ')}`);
     await made.close();
    }
   }finally{await browser.close();}
  }
  check(server.writes()===0,`escritas no servidor de leitura: ${server.writes()}`);
 }finally{server.close();}
 finish('rei-conversa');
})().catch(error=>{console.error(error);process.exit(1);});
