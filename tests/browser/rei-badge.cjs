/* Rei 2 (3.15.0): selo do Rei com número (state.rei.waiting, calculado pelo servidor). WebKit e Chrome, celular de 390 px e
 * computador de 1440 px, temas claro e escuro, com e sem movimento reduzido. Só dados fictícios.
 * Parte 1, servidor só de leitura (fixture.cjs) com state.rei acrescentado aqui:
 *  - 0 sem selo; 1 e 2 com o número e o nome do botão no singular e no plural ("Abrir o Rei, parceiro de metas, 2 perguntas do
 *    Rei esperando resposta"); 12 vira "9+". Um selo só, no botão visível, com 18 px de altura, fundo #e9b44c, texto escuro de
 *    11 px em negrito, aria-hidden, contraste de 4,5:1 ou mais, inteiro na tela e por cima;
 *  - o "pop" só quando o número sobe (e nunca com movimento reduzido); descer ou repetir o número não troca o selo;
 *  - abrir o chat com uma pergunta pendente não tira o selo;
 *  - bom dia não visto: abrir o chat chama /api/rei-seen (respondido aqui, como o servidor da S2 responde), o selo some, não volta
 *    ao recarregar nem num segundo aparelho (contexto novo do navegador).
 * Parte 2, servidor de verdade (fixed_clock.py): só quando o estado já traz state.rei (S2 integrada). Antes disso, a parte é
 * registrada como pendente, sem falhar.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei-badge.cjs
 */
const {buildState,startServer}=require('./fixture.cjs');
const {ENGINES,SIZES,THEMES,launch,context,until,loaded,startRealServer,checker}=require('./rei-common.cjs');
const CLOCK=process.env.BROWSER_CLOCK||'2026-12-24T09:00';
const BASE='Abrir o Rei, parceiro de metas';
const label=n=>BASE+', '+(n===1?'1 pergunta do Rei esperando resposta':n+' perguntas do Rei esperando resposta');

// Mede depois do "pop" (240 ms): no meio da animação o selo ainda está em escala.
const badgeInfo=async page=>{await page.waitForTimeout(400);return page.evaluate(()=>{
 const badges=[...document.querySelectorAll('.rei-badge')];
 const labels=[...document.querySelectorAll('#open-assistant,#assistant-fab,.mobile-assistant')].map(e=>e.getAttribute('aria-label'));
 if(badges.length!==1)return {count:badges.length,labels};
 const b=badges[0],host=b.parentElement,r=b.getBoundingClientRect(),s=getComputedStyle(b);
 b.style.pointerEvents='auto';const cx=r.left+r.width/2,cy=r.top+r.height/2,points=[[cx,cy],[cx-5,cy],[cx+5,cy],[cx,cy-5],[cx,cy+5]].map(([x,y])=>document.elementFromPoint(x,y));b.style.pointerEvents='';
 const covered=points.filter(e=>e!==b&&!b.contains(e)).map(e=>e?(e.id||e.className||e.tagName):'nada');
 return {count:1,labels,host:host.id||host.className,hostShown:__rei.visible(host),aria:host.getAttribute('aria-label'),hidden:b.getAttribute('aria-hidden'),text:b.textContent,mark:b.dataset.mark||null,
  width:Math.round(r.width),height:Math.round(r.height),bg:s.backgroundColor,color:s.color,font:s.fontSize,weight:s.fontWeight,animation:s.animationName,pop:b.classList.contains('rei-badge-pop'),
  ratio:__rei.ratio(__rei.parse(s.color),__rei.parse(s.backgroundColor)),inView:r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight,onTop:!covered.length,covered};
});};
const waiting=(count,kind='question')=>({count,items:Array.from({length:count},(_,i)=>({kind,message_id:i+1}))});
const neutralRei=w=>({waiting:w,draft:{active:false,asked_message_id:null,field:null},initiative:null,due:{missed_month:null},live_message:null,as_of:{},cards:{},reminders:'all',next_expiry_at:null});

async function fixturePart(check){
 const state=buildState();state.rei=neutralRei(waiting(0));
 const server=await startServer(state);
 const lastRei=[...state.messages].reverse().find(m=>m.role==='assistant').id;
 try{
  for(const engine of ENGINES){
   const browser=await launch(engine);
   try{
    for(const size of SIZES)for(const theme of THEMES)for(const motion of ['reduce','no-preference']){
     if(motion==='no-preference'&&theme==='escuro')continue;
     const tag=`${engine} ${size.width} ${theme} ${motion}`;
     state.rei=neutralRei(waiting(0));
     const made=await context(browser,size,theme,{reducedMotion:motion});
     await made.addInitScript(()=>{try{localStorage.setItem('meta-ui:assistant','closed');}catch{}});
     const page=await made.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
     await page.goto(server.origin+'/index.html');await loaded(page);
     const show=async(count,kind)=>{state.rei=neutralRei(waiting(count,kind));await page.evaluate(()=>refresh());return badgeInfo(page);};
     let info=await badgeInfo(page);
     check(info.count===0&&info.labels.every(l=>l===BASE),`${tag}: 0 sem selo ${JSON.stringify(info)}`);
     for(const [count,text] of [[1,'1'],[2,'2'],[12,'9+']]){
      info=await show(count);
      check(info.count===1,`${tag}: ${count}: ${info.count} selos (esperado 1)`);
      if(info.count!==1)continue;
      check(info.text===text&&info.hidden==='true',`${tag}: ${count}: selo "${info.text}" aria-hidden=${info.hidden}`);
      check(info.aria===label(count),`${tag}: ${count}: nome do botão "${info.aria}"`);
      check(info.labels.filter(l=>l!==BASE).length===1,`${tag}: ${count}: só um botão com a contagem ${JSON.stringify(info.labels)}`);
      check(info.hostShown&&['assistant-fab','mobile-assistant','open-assistant'].some(n=>String(info.host).includes(n)),`${tag}: ${count}: selo no botão ${info.host}`);
      check(info.height===18&&info.width>=18&&info.width<=28,`${tag}: ${count}: selo de ${info.width}x${info.height}`);
      check(info.bg==='rgb(233, 180, 76)'&&info.color==='rgb(10, 41, 33)'&&info.font==='11px'&&Number(info.weight)>=700,`${tag}: ${count}: visual ${info.bg} ${info.color} ${info.font} ${info.weight}`);
      check(info.ratio>=4.5,`${tag}: ${count}: contraste ${info.ratio}`);
      check(info.inView&&info.onTop,`${tag}: ${count}: selo inteiro na tela e por cima (${info.inView}/${JSON.stringify(info.covered)})`);
      check(info.pop&&(motion==='reduce'?info.animation==='none':info.animation==='rei-badge-pop'),`${tag}: ${count}: subiu, anima ${info.pop}/${info.animation}`);
     }
     // Desce para 2 e repete 2: o mesmo selo (marcado), sem nova animação.
     await page.evaluate(()=>{document.querySelector('.rei-badge').dataset.mark='antes';});
     info=await show(2);check(info.count===1&&info.mark==='antes'&&info.text==='2'&&info.aria===label(2),`${tag}: desceu para 2 sem trocar o selo ${JSON.stringify(info)}`);
     info=await show(2);check(info.count===1&&info.mark==='antes',`${tag}: mesmo número, mesmo selo`);
     // Mudou o tamanho: o selo passa para o botão visível, sem repetir o pop.
     await page.setViewportSize({width:size.mobile?1280:390,height:size.height});await page.waitForTimeout(300);
     info=await badgeInfo(page);check(info.count===1&&info.hostShown&&info.text==='2',`${tag}: depois de redimensionar ${JSON.stringify(info)}`);
     await page.setViewportSize({width:size.width,height:size.height});await page.waitForTimeout(300);
     // Abrir o chat com pergunta pendente: o selo continua.
     await page.evaluate(()=>{document.querySelector('#opening-teaser')?.remove();toggleAssistant(true,false);});await until(page,()=>assistantOpen===true);
     await page.waitForTimeout(300);
     check(await page.locator('.rei-badge').count()===1,`${tag}: abrir o chat com pergunta pendente não tira o selo`);
     await page.evaluate(()=>toggleAssistant(false,false));
     // Respondida (o servidor devolve 0): o selo some e o nome volta.
     info=await show(0);check(info.count===0&&info.labels.every(l=>l===BASE),`${tag}: pergunta respondida, sem selo ${JSON.stringify(info)}`);
     // Bom dia não visto: abrir o chat marca como visto (o servidor da S2 é simulado aqui) e o selo some.
     state.rei={...neutralRei(waiting(1,'initiative')),initiative:{date:state.date,kind:'opening',message_id:lastRei,reminder_kind:null,seen:false,visible:true}};
     state.rei.waiting.items[0].message_id=lastRei;
     const seen=[];
     await page.route('**/api/rei-seen',async route=>{const body=JSON.parse(route.request().postData()||'{}');seen.push(body);
      state.rei={...neutralRei(waiting(0)),initiative:{...state.rei.initiative,seen:true}};
      await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({ok:true,state:server.stamped(state)})});});
     await page.evaluate(()=>refresh());info=await badgeInfo(page);
     check(info.count===1&&info.text==='1',`${tag}: bom dia não visto conta 1 ${JSON.stringify(info)}`);
     await page.evaluate(()=>document.querySelector('#opening-teaser')?.remove());
     await page.locator('.has-rei-badge').first().click();await until(page,()=>assistantOpen===true);
     await until(page,()=>document.querySelectorAll('.rei-badge').length===0,undefined,10000).catch(()=>{});
     info=await badgeInfo(page);
     check(seen.length===1&&seen[0].kind==='initiative'&&seen[0].message_id===lastRei&&typeof seen[0].request_key==='string'&&seen[0].request_key.length<=100,`${tag}: /api/rei-seen ${JSON.stringify(seen)}`);
     check(info.count===0&&info.labels.every(l=>l===BASE),`${tag}: o selo some depois de visto ${JSON.stringify(info)}`);
     await page.reload();await loaded(page);info=await badgeInfo(page);
     check(info.count===0,`${tag}: recarregar não traz o selo de volta`);
     check(seen.length===1,`${tag}: visto não é enviado de novo (${seen.length})`);
     check(errors.length===0,`${tag}: erros na página ${errors.join(' | ')}`);
     await made.close();
     const other=await context(browser,size,theme,{reducedMotion:motion});const second=await other.newPage();
     await second.goto(server.origin+'/index.html');await loaded(second);
     check((await badgeInfo(second)).count===0,`${tag}: segundo aparelho sem selo`);
     await other.close();
    }
   }finally{await browser.close();}
  }
  check(server.writes()===0,`escritas no servidor de leitura: ${server.writes()}`);
 }finally{server.close();}
}

// Servidor de verdade: abertura do dia de verdade. Só com state.rei (S2); antes, fica registrado como pendente.
async function realPart(check){
 const server=await startRealServer(CLOCK);let result='pendente: o servidor ainda não devolve state.rei (S2 não integrada)';
 try{
  const browser=await launch('chromium');
  try{
   const made=await context(browser,SIZES[0],'claro',{reducedMotion:'reduce'});
   await made.clock.install({time:new Date(CLOCK+':00-03:00')});await made.clock.resume();
   const page=await made.newPage();await page.goto(server.origin+'/');await loaded(page);
   await until(page,()=>typeof dayOpeningDate!=='undefined'&&dayOpeningDate!==null&&!dayOpeningBusy);await page.waitForTimeout(300);
   if(await page.evaluate(()=>!!(state&&state.rei&&state.rei.waiting))){
    result='executada';
    const first=await badgeInfo(page);
    check(first.count===1&&/esperando resposta$/.test(first.aria||''),`real: celular, bom dia do dia conta no selo ${JSON.stringify(first)}`);
    await page.evaluate(()=>document.querySelector('#opening-teaser')?.remove());
    await page.locator('.has-rei-badge').first().click();await until(page,()=>assistantOpen===true);
    await until(page,()=>document.querySelectorAll('.rei-badge').length===0,undefined,10000).catch(()=>{});
    check((await badgeInfo(page)).count===0,'real: abrir o chat marca o bom dia como visto e o selo some');
    await page.reload();await loaded(page);await page.waitForTimeout(500);
    check((await badgeInfo(page)).count===0,'real: recarregar não traz o selo');
    const other=await context(browser,SIZES[0],'claro',{reducedMotion:'reduce'});
    await other.clock.install({time:new Date(CLOCK+':00-03:00')});await other.clock.resume();
    const second=await other.newPage();await second.goto(server.origin+'/');await loaded(second);await second.waitForTimeout(500);
    check((await badgeInfo(second)).count===0,'real: segundo aparelho sem selo');
    await other.close();
   }
   await made.close();
  }finally{await browser.close();}
 }finally{server.close();}
 return result;
}

(async()=>{
 const {check,finish}=checker();
 await fixturePart(check);
 const real=await realPart(check);
 finish('rei-badge',{servidor_de_verdade:real});
})().catch(error=>{console.error(error);process.exit(1);});
