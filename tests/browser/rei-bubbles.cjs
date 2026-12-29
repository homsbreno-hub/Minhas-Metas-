/* #88, A2 e A4: bolhas do chat. Quem usa à direita, em verde (#187a50 no claro, #1f6b47 no escuro) com texto branco, até 80% da
 * largura e canto inferior direito de 4 px; o Rei à esquerda, com borda de 1 px e canto superior esquerdo de 4 px. Texto de 15 px
 * no celular e 16 px no computador, hora de 12 px, contraste de 4,5:1 ou mais no texto e na hora das duas bolhas, botões de resposta
 * de 15 px com 44 px de altura que quebram linha, nenhuma rolagem horizontal. A bolha "digitando" fica à esquerda com três pontos,
 * animados só sem a preferência de movimento reduzido. Rei 2: a hora só na última bolha de cada grupo. WebKit e Chrome, 390 px e 1440 px, temas claro e escuro.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei-bubbles.cjs
 * Servidor só de leitura (fixture.cjs): qualquer escrita reprova.
 */
const {buildState,startServer,FIXTURE_DATE}=require('./fixture.cjs');
const {ENGINES,SIZES,THEMES,launch,context,loaded,checker}=require('./rei-common.cjs');
const GREEN={claro:'rgb(24, 122, 80)',escuro:'rgb(31, 107, 71)'};
// Respostas rápidas longas na última mensagem do Rei, para conferir a quebra de linha (as da abertura do dia vêm do servidor).
const OPTIONS=[{label:'Fazer um registro',value:'fazer um registro'},{label:'Quanto falta para a meta do mês, contando só o que já recebi?',value:'quanto falta?'}];

(async()=>{
 const {check,finish}=checker();
 const state=buildState();state.chat_options=OPTIONS;
 const server=await startServer(state);
 const measured={};
 try{
  for(const engine of ENGINES){
   const browser=await launch(engine);
   try{
    for(const size of SIZES)for(const theme of THEMES)for(const motion of ['reduce','no-preference']){
     if(motion==='no-preference'&&theme==='escuro')continue;  // a animação não depende do tema
     const label=`${engine} ${size.width} ${theme} ${motion}`;
     const made=await context(browser,size,theme,{reducedMotion:motion});
     const page=await made.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
     await page.clock.setFixedTime(new Date(FIXTURE_DATE+'T15:00:00-03:00'));
     await page.goto(server.origin+'/index.html');await loaded(page);
     if(!(await page.locator('#message-input').isVisible()))await page.locator('#open-assistant').click();
     await page.waitForTimeout(200);
     const seen=await page.evaluate(()=>{
      const list=document.querySelector('#messages'),box=list.getBoundingClientRect(),cs=getComputedStyle(list);
      const inner={left:box.left+parseFloat(cs.paddingLeft),right:box.right-parseFloat(cs.paddingRight)};
      const bubble=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e),p=e.querySelector(':scope>p')||e.querySelector('p'),date=e.querySelector('.message-date'),title=e.querySelector('.message-title');
       // Rei 2: a hora fica só na última bolha de cada grupo (mesmo papel, menos de 3 min); a seguinte do grupo tem .group-cont.
       const last=!(e.nextElementSibling&&e.nextElementSibling.classList.contains('group-cont'));
       return {last,left:Math.round(r.left-inner.left),right:Math.round(inner.right-r.right),width:r.width,share:r.width/(inner.right-inner.left),bg:s.backgroundColor,color:s.color,font:parseFloat(getComputedStyle(p||e).fontSize),
        br:s.borderBottomRightRadius,tl:s.borderTopLeftRadius,border:s.borderTopWidth,textRatio:p?__rei.textContrast(p):null,
        date:date?{font:parseFloat(getComputedStyle(date).fontSize),ratio:__rei.textContrast(date),alpha:__rei.parse(getComputedStyle(date).color).a}:null,titleRatio:title?__rei.textContrast(title):null};};
      const replies=[...document.querySelectorAll('#messages .quick-replies .button')].map(b=>{const r=b.getBoundingClientRect();return {font:parseFloat(getComputedStyle(b).fontSize),height:r.height,right:r.right,white:getComputedStyle(b).whiteSpace};});
      return {user:[...document.querySelectorAll('#messages .message.user')].map(bubble),rei:[...document.querySelectorAll('#messages .message.assistant')].map(bubble),replies,inner,
       pageScroll:document.documentElement.scrollWidth-document.documentElement.clientWidth,listScroll:list.scrollWidth-list.clientWidth};
     });
     const font=size.mobile?15:16;
     check(seen.user.length>0&&seen.rei.length>0,`${label}: bolhas das duas pessoas na conversa`);
     check(seen.user.some(b=>b.date)&&seen.rei.some(b=>b.date),`${label}: hora nas duas pessoas`);
     for(const b of seen.user){
      check(b.right<=2&&b.left>8,`${label}: bolha de quem usa à direita (${b.left}/${b.right})`);
      check(b.bg===GREEN[theme]&&b.color==='rgb(255, 255, 255)',`${label}: bolha de quem usa ${b.bg} / ${b.color}`);
      check(b.share<=0.801,`${label}: bolha de quem usa com ${Math.round(b.share*100)}% da largura`);
      check(b.br==='4px',`${label}: canto inferior direito ${b.br}`);
      check(b.font===font,`${label}: texto de quem usa com ${b.font}px`);
      check(b.textRatio>=4.5&&b.titleRatio>=4.5,`${label}: contraste do texto de quem usa ${b.textRatio} / ${b.titleRatio}`);
      check(b.last?b.date&&b.date.font===12&&b.date.alpha===1&&b.date.ratio>=4.5:!b.date,`${label}: hora sobre o verde (última do grupo: ${b.last}) ${JSON.stringify(b.date)}`);
     }
     for(const b of seen.rei){
      check(b.left<=2,`${label}: bolha do Rei à esquerda (${b.left})`);
      check(b.tl==='4px'&&b.border==='1px',`${label}: bolha do Rei com canto ${b.tl} e borda ${b.border}`);
      check(b.font===font,`${label}: texto do Rei com ${b.font}px`);
      check(b.textRatio>=4.5&&b.titleRatio>=4.5,`${label}: contraste do texto do Rei ${b.textRatio} / ${b.titleRatio}`);
      check(b.last?b.date&&b.date.font===12&&b.date.alpha===1&&b.date.ratio>=4.5:!b.date,`${label}: hora na bolha do Rei (última do grupo: ${b.last}) ${JSON.stringify(b.date)}`);
     }
     check(seen.replies.length===OPTIONS.length,`${label}: ${seen.replies.length} botões de resposta`);
     for(const r of seen.replies)check(r.font===15&&r.height>=44&&r.white==='normal'&&r.right<=seen.inner.right+1,`${label}: botão de resposta ${JSON.stringify(r)}`);
     check(seen.pageScroll<=0&&seen.listScroll<=0,`${label}: rolagem horizontal (página ${seen.pageScroll}, conversa ${seen.listScroll})`);
     measured[`${engine} ${size.width} ${theme}`]={quem_usa:{texto:seen.user[0]?.textRatio,hora:seen.user.find(b=>b.date)?.date?.ratio},rei:{texto:seen.rei[0]?.textRatio,hora:seen.rei.find(b=>b.date)?.date?.ratio}};
     // Digitando: a bolha que sendChat mostra, desenhada aqui sem enviar nada.
     const typing=await page.evaluate(()=>{const b=showTyping(),r=b.getBoundingClientRect(),list=document.querySelector('#messages').getBoundingClientRect();
      const dots=[...b.querySelectorAll('.typing-dots i')];const out={left:Math.round(r.left-list.left),dots:dots.length,hidden:b.querySelector('.typing-dots').getAttribute('aria-hidden'),
       sr:b.querySelector('.sr-only')?.textContent,animation:getComputedStyle(dots[0]).animationName,title:b.querySelector('.message-title').textContent};b.remove();return out;});
     check(typing.dots===3&&typing.hidden==='true'&&typing.sr==='Rei está digitando…'&&typing.title==='Rei'&&typing.left<=24,`${label}: bolha digitando ${JSON.stringify(typing)}`);
     check(motion==='reduce'?typing.animation==='none':typing.animation==='rei-typing',`${label}: animação dos pontos ${typing.animation}`);
     check(errors.length===0,`${label}: erros na página ${errors.join(' | ')}`);
     await made.close();
    }
   }finally{await browser.close();}
  }
  check(server.writes()===0,`escritas no servidor de leitura: ${server.writes()}`);
 }finally{server.close();}
 finish('rei-bubbles',{contraste:measured});
})().catch(error=>{console.error(error);process.exit(1);});
