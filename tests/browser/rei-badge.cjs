/* #88, A3: selo "1" do Rei. Com o servidor de verdade (relógio fixo, base temporária vazia, dados fictícios):
 *  - celular (390 px): a abertura do dia devolve first:true, o chat fica fechado e aparece um único "1" no botão visível de abrir
 *    o chat, com 18 px, fundo #e9b44c, texto escuro de 11 px em negrito, aria-hidden, contraste de 4,5:1 ou mais, sem ser cortado;
 *    o nome do botão ganha ", 1 mensagem nova"; a animação "pop" só sem movimento reduzido; abrir o chat tira o selo e devolve o
 *    nome; recarregar no mesmo dia (first:false) não traz o selo de volta;
 *  - computador (1440 px): first:true abre o chat sozinho, então não há selo; com o chat fechado, o selo vai para o botão visível;
 *  - first:false (resposta trocada no navegador) nunca mostra o selo, no celular e no computador.
 * Temas claro e escuro, WebKit e Chrome. Nada é gravado pelo selo: ele fica só na página.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei-badge.cjs
 */
const {ENGINES,SIZES,THEMES,launch,context,until,loaded,startRealServer,checker}=require('./rei-common.cjs');
const CLOCK=process.env.BROWSER_CLOCK||'2026-12-24T09:00';

// Mede depois do "pop" (240 ms): no meio da animação o selo ainda está em escala.
const badgeInfo=async page=>{await page.waitForTimeout(400);return page.evaluate(()=>{
 const badges=[...document.querySelectorAll('.rei-badge')];
 if(badges.length!==1)return {count:badges.length};
 const b=badges[0],host=b.parentElement,r=b.getBoundingClientRect(),s=getComputedStyle(b);
 b.style.pointerEvents='auto';const cx=r.left+r.width/2,cy=r.top+r.height/2,corners=[[cx,cy],[cx-6,cy],[cx+6,cy],[cx,cy-6],[cx,cy+6]].map(([x,y])=>document.elementFromPoint(x,y));b.style.pointerEvents='';
 const covered=corners.filter(e=>e!==b&&!b.contains(e)).map(e=>e?(e.id||e.className||e.tagName):'nada');
 return {count:1,host:host.id||host.className,hostShown:__rei.visible(host),aria:host.getAttribute('aria-label'),hidden:b.getAttribute('aria-hidden'),text:b.textContent,
  width:Math.round(r.width),height:Math.round(r.height),bg:s.backgroundColor,color:s.color,font:s.fontSize,weight:s.fontWeight,animation:s.animationName,
  ratio:__rei.ratio(__rei.parse(s.color),__rei.parse(s.backgroundColor)),inView:r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight,
  onTop:!covered.length,covered};
});};
const opened=page=>until(page,()=>typeof dayOpeningDate!=='undefined'&&dayOpeningDate!==null&&!dayOpeningBusy);

(async()=>{
 const {check,finish}=checker();
 const shots={};
 for(const engine of ENGINES){
  const browser=await launch(engine);
  try{
   for(const size of SIZES)for(const theme of THEMES)for(const motion of ['reduce','no-preference']){
    if(motion==='no-preference'&&theme==='escuro')continue;
    const label=`${engine} ${size.width} ${theme} ${motion}`;
    const server=await startRealServer(CLOCK);
    try{
     const made=await context(browser,size,theme,{reducedMotion:motion});
     await made.clock.install({time:new Date(CLOCK+':00-03:00')});await made.clock.resume();
     const page=await made.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
     const openings=[];page.on('response',async r=>{if(r.url().endsWith('/api/day-open'))openings.push(await r.json().catch(()=>null));});
     await page.goto(server.origin+'/');await loaded(page);await opened(page);
     check(openings[0]&&openings[0].first===true,`${label}: primeira abertura do dia ${JSON.stringify(openings[0])}`);
     const chatOpen=await page.evaluate(()=>assistantOpen);
     if(size.mobile){
      check(!chatOpen,`${label}: no celular o chat fica fechado na abertura`);
      const info=await badgeInfo(page);shots[label]=info;
      check(info.count===1,`${label}: ${info.count} selos (esperado 1)`);
      if(info.count===1){
       check(info.hostShown&&['assistant-fab','mobile-assistant','open-assistant'].some(n=>String(info.host).includes(n)),`${label}: selo no botão ${info.host}`);
       check(info.text==='1'&&info.hidden==='true',`${label}: selo "${info.text}" aria-hidden=${info.hidden}`);
       check(info.width===18&&info.height===18,`${label}: selo de ${info.width}x${info.height}`);
       check(info.bg==='rgb(233, 180, 76)'&&info.color==='rgb(10, 41, 33)'&&info.font==='11px'&&Number(info.weight)>=700,`${label}: visual do selo ${info.bg} ${info.color} ${info.font} ${info.weight}`);
       check(info.ratio>=4.5,`${label}: contraste do "1" ${info.ratio}`);
       check(info.inView&&info.onTop,`${label}: selo inteiro na tela e por cima (${info.inView}/${JSON.stringify(info.covered)})`);
       check(/, 1 mensagem nova$/.test(info.aria||''),`${label}: nome do botão "${info.aria}"`);
       check(motion==='reduce'?info.animation==='none':info.animation==='rei-badge-pop',`${label}: animação do selo ${info.animation}`);
       // Abrir o chat (a pré-mensagem pode estar por cima do botão: tirada antes, como em chat-focus.cjs).
       await page.evaluate(()=>document.querySelector('#opening-teaser')?.remove());
       await page.locator('.has-rei-badge').first().click();
       await until(page,()=>assistantOpen===true);
       const after=await page.evaluate(()=>({count:document.querySelectorAll('.rei-badge').length,labels:[...document.querySelectorAll('#open-assistant,#assistant-fab,.mobile-assistant')].map(e=>e.getAttribute('aria-label'))}));
       check(after.count===0,`${label}: o selo some ao abrir o chat (${after.count})`);
       check(after.labels.every(l=>l==='Abrir o Rei, parceiro de metas'),`${label}: nomes dos botões depois de abrir ${JSON.stringify(after.labels)}`);
      }
     }else{
      check(chatOpen,`${label}: no computador o chat abre sozinho na abertura`);
      check(await page.locator('.rei-badge').count()===0,`${label}: com o chat aberto não há selo`);
      // A pessoa já leu o bom dia: fechar o chat e mudar o tamanho da janela não traz o "1" de volta (achado na revisão da #88).
      await page.evaluate(()=>toggleAssistant(false,false));
      await page.setViewportSize({width:1280,height:size.height});await page.waitForTimeout(300);
      const reread=await page.evaluate(()=>({count:document.querySelectorAll('.rei-badge').length,on:reiBadgeOn,labels:[...document.querySelectorAll('#open-assistant,#assistant-fab,.mobile-assistant')].map(e=>e.getAttribute('aria-label'))}));
      check(reread.count===0&&!reread.on&&reread.labels.every(l=>!/mensagem nova/.test(l||'')),`${label}: depois de lido, fechar e redimensionar não traz o selo ${JSON.stringify(reread)}`);
      await page.setViewportSize({width:size.width,height:size.height});await page.waitForTimeout(100);
      // Com o chat fechado, o selo (pedido de novo pela página) vai para um único botão visível.
      await page.evaluate(()=>{toggleAssistant(false,false);showReiBadge();});
      const info=await badgeInfo(page);
      check(info.count===1&&info.hostShown&&info.inView&&info.onTop,`${label}: selo no computador com o chat fechado ${JSON.stringify(info)}`);
      await page.evaluate(()=>toggleAssistant(true,false));
      check(await page.locator('.rei-badge').count()===0,`${label}: o selo some ao abrir o chat no computador`);
     }
     // Recarregar no mesmo dia: first:false, sem selo.
     await page.evaluate(()=>{try{localStorage.removeItem('meta-ui:assistant');}catch{}});
     await page.reload();await loaded(page);await opened(page);
     check(openings.at(-1)&&openings.at(-1).first===false,`${label}: abertura repetida no mesmo dia ${JSON.stringify(openings.at(-1))}`);
     await page.waitForTimeout(300);
     check(await page.locator('.rei-badge').count()===0,`${label}: recarregar no mesmo dia não traz o selo`);
     check(errors.length===0,`${label}: erros na página ${errors.join(' | ')}`);
     await made.close();
     // first:false desde o começo (servidor novo, resposta trocada no navegador): nunca há selo.
     const other=await context(browser,size,theme,{reducedMotion:motion});
     await other.clock.install({time:new Date(CLOCK+':00-03:00')});await other.clock.resume();
     const second=await other.newPage();
     await second.route('**/api/day-open',route=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({ok:true,first:false})}));
     await second.goto(server.origin+'/');await loaded(second);await opened(second);await second.waitForTimeout(300);
     check(await second.locator('.rei-badge').count()===0,`${label}: first:false nunca mostra o selo`);
     await other.close();
    }finally{server.close();}
   }
  }finally{await browser.close();}
 }
 finish('rei-badge',{selo_celular:Object.fromEntries(Object.entries(shots).map(([k,v])=>[k,{botao:v.host,contraste:v.ratio}]))});
})().catch(error=>{console.error(error);process.exit(1);});
