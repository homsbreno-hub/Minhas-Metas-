/* Achados de tela da issue #59, no navegador (WebKit e Chrome), com a mesma base fictícia de mobile-layout.cjs:
 *  - tema escuro com prefers-color-scheme: dark, no celular (390 px) e no computador (1440 e 1024 px): todo texto do rodapé
 *    ("SEU OBJETIVO", o valor e a frase) e do cabeçalho tem contraste de pelo menos 4,5:1 com o fundo que está atrás dele;
 *    o tema claro continua passando na mesma conta;
 *  - computador: o botão "Versão celular" fica no cabeçalho e não cobre texto em nenhuma tela (o Início inclusive), ao abrir e no
 *    fim da página, em 1440x900, 1366x657, 1280x720, 1024x660 e 1024x900 e com zoom de 125%; o cabeçalho continua alinhado;
 *  - toque na versão computador (tablets de 1024x768, 1180x820 e 1366x1024; com ela escolhida, tablets em pé de 744, 768 e 820 px,
 *    celulares deitados de 844, 915 e 932 px e em pé de 360, 390 e 430 px): o botão tem 44 pt na tela e não cobre texto em nenhuma tela, inclusive no Início;
 *  - versão celular em 320, 340, 360, 390 e 430 px: nenhum texto do cabeçalho encosta em outro e o leão continua quadrado;
 *  - computador com dono de nome longo (35 e 50 letras) em 1024x660, 1280x720, 1366x657 e 1440x900: cabeçalho de 92 px com os
 *    botões numa linha, nome com reticências e a meta geral inteira na primeira tela;
 *  - celular: a pré-mensagem da abertura do dia ("Bom dia, …") tem área de toque de pelo menos 44 px.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/theme-and-toggle.cjs
 * Só leitura: o servidor de mentira responde 405 a qualquer escrita, e uma escrita reprova o teste.
 */
const {webkit,chromium}=require('playwright');
const {buildState,startServer,FIXTURE_DATE}=require('./fixture.cjs');

/* Lado da página: contraste do texto com o fundo realmente pintado atrás dele (cores com transparência são compostas). */
const helpers=()=>{
 const parse=value=>{const m=value.match(/rgba?\(([^)]+)\)/);if(!m)return null;const [r,g,b,a=1]=m[1].split(/[ ,/]+/).filter(Boolean).map(Number);return {r,g,b,a};};
 const over=(top,bottom)=>({r:top.r*top.a+bottom.r*(1-top.a),g:top.g*top.a+bottom.g*(1-top.a),b:top.b*top.a+bottom.b*(1-top.a),a:1});
 const background=element=>{
  const layers=[];
  for(let node=element;node;node=node.parentElement){const color=parse(getComputedStyle(node).backgroundColor);if(color&&color.a>0){layers.push(color);if(color.a>=1)break;}}
  let result=parse(getComputedStyle(document.documentElement).backgroundColor)||{r:255,g:255,b:255,a:1};
  if(result.a<1)result=over(result,{r:255,g:255,b:255,a:1});
  for(const layer of layers.reverse())result=over(layer,result);
  return result;
 };
 const luminance=({r,g,b})=>{const c=[r,g,b].map(v=>{v/=255;return v<=.03928?v/12.92:((v+.055)/1.055)**2.4;});return .2126*c[0]+.7152*c[1]+.0722*c[2];};
 const ratio=(a,b)=>{const [x,y]=[luminance(a),luminance(b)].sort((m,n)=>n-m);return (x+.05)/(y+.05);};
 const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none'&&(typeof e.checkVisibility!=='function'||e.checkVisibility());};
 const contrast=selector=>[...document.querySelectorAll(selector)].flatMap(root=>[root,...root.querySelectorAll('*')]).filter(e=>visible(e)&&[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())).map(e=>{
  const back=background(e),color=over(parse(getComputedStyle(e).color),back);
  return {text:e.textContent.trim().replace(/\s+/g,' ').slice(0,40),ratio:Math.round(ratio(color,back)*100)/100};
 });
 /* Texto visível que o botão "Versão celular" cobre agora, na posição de rolagem atual. */
 const covered=()=>{
  const toggle=document.querySelector('#display-mode-toggle'),t=toggle.getBoundingClientRect(),found=[];
  for(const e of document.querySelectorAll('body *')){
   if(toggle.contains(e)||!visible(e)||![...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))continue;
   const range=document.createRange();range.selectNodeContents(e);
   if([...range.getClientRects()].some(b=>b.width>0&&b.left<t.right-.5&&b.right>t.left+.5&&b.top<t.bottom-.5&&b.bottom>t.top+.5))found.push(e.textContent.trim().replace(/\s+/g,' ').slice(0,30));
  }
  return found;
 };
 window.__theme={contrast,covered,visible};
};

(async()=>{
 const state=buildState(),server=await startServer(state),failures=[];let checked=0;
 // Donos de nome longo (35 e 50 caracteres), para o cabeçalho do computador.
 const longNames=['Maria da Conceição Araújo Gonçalves','Maria da Conceição Araújo Gonçalves de Albuquerque'];
 const named=await Promise.all(longNames.map(owner=>startServer({...state,owner})));
 const check=(ok,message)=>{checked++;if(!ok)failures.push(message);};
 const open=async(browser,{width,height,dark,mobile,zoom=1})=>{
  const context=await browser.newContext({viewport:{width,height},deviceScaleFactor:zoom,isMobile:mobile,hasTouch:mobile,reducedMotion:'reduce',colorScheme:dark?'dark':'light'});
  await context.addInitScript(helpers);
  // O tema escuro é a preferência "Tema escuro" de Empresas e ajustes, guardada no navegador.
  if(dark)await context.addInitScript(()=>localStorage.setItem('meta-ui:theme','dark'));
  const page=await context.newPage(),errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.clock.setFixedTime(new Date(FIXTURE_DATE+'T15:00:00-03:00'));
  await page.goto(server.origin+'/index.html');
  await page.waitForFunction(()=>document.querySelector('#hero-guaranteed[data-cents]')?.dataset.cents);
  await page.waitForTimeout(200);
  if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
  return {context,page,errors};
 };
 const view=async(page,name)=>{
  if(name==='confirmations')await page.locator('#pending-badge').click();
  else await page.locator(`.view-nav [data-open-view="${name}"]`).click();
  await page.waitForTimeout(50);
 };
 try{
  for(const engine of ['webkit','chromium']){
   const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});
   try{
    // Contraste do rodapé e do cabeçalho, nos dois temas.
    for(const [width,height] of [[390,844],[1024,900],[1440,900]]){
     for(const dark of [true,false]){
      const mobile=width<=1023,label=`${engine} ${width} ${dark?'escuro':'claro'}`;
      const {context,page,errors}=await open(browser,{width,height,dark,mobile});
      check(await page.evaluate(()=>matchMedia('(prefers-color-scheme: dark)').matches)===dark,`${label}: prefers-color-scheme não foi aplicado`);
      check(await page.locator('html').getAttribute('data-theme')===(dark?'dark':'light'),`${label}: tema da página`);
      const result=await page.evaluate(()=>{scrollTo(0,document.documentElement.scrollHeight);return {footer:__theme.contrast('footer'),header:__theme.contrast('header.topbar')};});
      check(result.footer.some(item=>item.text==='SEU OBJETIVO')&&result.footer.some(item=>/R\$ .* até /.test(item.text)),`${label}: o rodapé precisa mostrar "SEU OBJETIVO" e o valor (${JSON.stringify(result.footer)})`);
      check(result.header.length>=3,`${label}: o cabeçalho precisa ter texto para medir (${JSON.stringify(result.header)})`);
      for(const [where,items] of [['rodapé',result.footer],['cabeçalho',result.header]]){
       const low=items.filter(item=>item.ratio<4.5);
       check(low.length===0,`${label}: texto do ${where} com contraste abaixo de 4,5:1 (${JSON.stringify(low)})`);
      }
      check(errors.length===0,`${label}: erro de script (${errors.join(' | ')})`);
      await context.close();
     }
    }
    // Computador: o botão "Versão celular" não cobre texto ao abrir as telas nem no fim delas, e continua trocando a versão.
    // Janelas de notebook e computador, e o zoom de 125% do navegador (a janela em px CSS encolhe; a tela continua a mesma).
    for(const [width,height,zoom=1,name] of [[1440,900],[1366,657],[1280,720],[1024,660],[1024,900],[1093,526,1.25,'1366x657 com zoom de 125%'],[1024,576,1.25,'1280x720 com zoom de 125%'],[1152,720,1.25,'1440x900 com zoom de 125%']]){
     const label=`${engine} ${name||width+'x'+height}`;
     const {context,page,errors}=await open(browser,{width,height,dark:false,mobile:false,zoom});
     check(await page.locator('html').getAttribute('data-display-mode')==='desktop',`${label}: precisa abrir a versão do computador`);
     for(const name of ['home','agenda','records','analysis','settings','confirmations']){
      await view(page,name);
      const result=await page.evaluate(async()=>{
       const at=async y=>{scrollTo(0,y);await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));return __theme.covered();};
       const top=await at(0),end=await at(document.documentElement.scrollHeight);scrollTo(0,0);
       // No cabeçalho, os botões continuam encostados à direita, logo antes do botão (não pulam para o meio da barra).
       const actions=document.querySelector('.topbar>.top-actions').getBoundingClientRect(),toggle=document.querySelector('#display-mode-toggle').getBoundingClientRect();
       const sameRow=toggle.top<actions.bottom&&toggle.bottom>actions.top;
       // O cabeçalho continua alinhado: nada transborda, o botão termina dentro da janela e nenhum texto dele cobre outro.
       // Linhas de texto de elementos diferentes (nós de texto, não caixas: a caixa de um elemento contém a dos filhos).
       const header=document.querySelector('.topbar'),texts=[];
       for(const e of header.querySelectorAll('*'))if(__theme.visible(e))for(const n of e.childNodes)if(n.nodeType===3&&n.textContent.trim()){const range=document.createRange();range.selectNodeContents(n);for(const r of range.getClientRects())if(r.width>0)texts.push({e,r});}
       const crossed=texts.some((a,index)=>texts.slice(index+1).some(b=>a.e!==b.e&&a.r.left<b.r.right-1&&a.r.right>b.r.left+1&&a.r.top<b.r.bottom-1&&a.r.bottom>b.r.top+1));
       return {top,end,shown:__theme.visible(document.querySelector('#display-mode-toggle')),gap:sameRow?Math.round(toggle.left-actions.right):null,
        header:{overflow:header.scrollWidth>header.clientWidth+1||document.documentElement.scrollWidth>innerWidth+1,inside:toggle.right<=innerWidth+.5&&toggle.left>=0,crossed,position:getComputedStyle(document.querySelector('#display-mode-toggle')).position}};
      });
      check(result.shown,`${label} ${name}: o botão "Versão celular" precisa continuar visível`);
      check(result.top.length===0,`${label} ${name}: o botão "Versão celular" cobre texto ao abrir a tela (${result.top.join(' | ')})`);
      check(result.gap===null||result.gap>=0&&result.gap<=48,`${label} ${name}: os botões do cabeçalho precisam ficar junto do "Versão celular", à direita (distância de ${result.gap} px)`);
      check(!result.header.overflow&&result.header.inside&&!result.header.crossed&&result.header.position==='static',`${label} ${name}: o cabeçalho precisa ficar alinhado, com o botão nele e nada transbordando (${JSON.stringify(result.header)})`);
      check(result.end.length===0,`${label} ${name}: o botão "Versão celular" cobre texto no fim da página (${result.end.join(' | ')})`);
     }
     await view(page,'settings');
     await page.locator('#display-mode-toggle').click();
     check(await page.locator('html').getAttribute('data-display-mode')==='mobile',`${label}: o botão precisa abrir a versão celular`);
     await page.locator('.view-nav [data-open-view="settings"]').click();
     await page.locator('#display-mode-toggle').click();
     check(await page.locator('html').getAttribute('data-display-mode')==='desktop',`${label}: o botão precisa voltar à versão do computador`);
     check(errors.length===0,`${label}: erro de script (${errors.join(' | ')})`);
     await context.close();
    }
    // Aparelhos de toque na versão computador (#59): tablets deitados (abrem nela sozinhos), tablet em pé e celulares com ela
    // escolhida (página de 1024 px reduzida ao zoom). Em todas as telas, inclusive o Início, o botão "Versão celular" tem 44 pt de
    // toque na tela e não cobre texto, ao abrir a tela e no fim da página.
    for(const [width,height,forced] of [[1024,768,false],[1180,820,false],[1366,1024,false],[820,1180,true],[768,1024,true],[744,1133,true],[844,390,true],[915,412,true],[932,430,true],[360,780,true],[390,844,true],[430,932,true]]){
     const label=`${engine} toque ${width}x${height}${forced?' com versão computador escolhida':''}`;
     const context=await browser.newContext({viewport:{width,height},isMobile:true,hasTouch:true,reducedMotion:'reduce'});
     await context.addInitScript(helpers);
     if(forced)await context.addInitScript(()=>localStorage.setItem('meta-ui:display-mode','desktop'));
     const page=await context.newPage(),errors=[];
     page.on('pageerror',error=>errors.push(error.message));
     await page.clock.setFixedTime(new Date(FIXTURE_DATE+'T15:00:00-03:00'));
     await page.goto(server.origin+'/index.html');
     await page.waitForFunction(()=>document.querySelector('#hero-guaranteed[data-cents]')?.dataset.cents);
     await page.waitForTimeout(200);
     if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
     check(await page.locator('html').getAttribute('data-display-mode')==='desktop',`${label}: precisa abrir a versão do computador`);
     for(const name of ['home','agenda','records','analysis','settings','confirmations']){
      await page.evaluate(name=>(name==='confirmations'?document.querySelector('#pending-badge'):document.querySelector(`.view-nav [data-open-view="${name}"]`)).click(),name);
      await page.waitForTimeout(50);
      const result=await page.evaluate(async()=>{
       const at=async y=>{scrollTo(0,y);await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));return __theme.covered();};
       const top=await at(0),end=await at(document.documentElement.scrollHeight);scrollTo(0,0);
       const r=document.querySelector('#display-mode-toggle').getBoundingClientRect(),scale=window.visualViewport?.scale||1;
       return {top,end,width:r.width*scale,height:r.height*scale,shown:__theme.visible(document.querySelector('#display-mode-toggle'))};
      });
      check(result.shown&&result.width>=43.5&&result.height>=43.5,// meio ponto de folga para o arredondamento do zoom
       `${label} ${name}: o botão "Versão celular" tem ${result.width.toFixed(1)}x${result.height.toFixed(1)} pt na tela; o mínimo é 44`);
      check(result.top.length===0,`${label} ${name}: o botão "Versão celular" cobre texto ao abrir a tela (${result.top.join(' | ')})`);
      check(result.end.length===0,`${label} ${name}: o botão "Versão celular" cobre texto no fim da página (${result.end.join(' | ')})`);
     }
     // O botão continua trocando a versão.
     await page.evaluate(()=>document.querySelector('#display-mode-toggle').click());
     check(await page.locator('html').getAttribute('data-display-mode')==='mobile',`${label}: o botão precisa abrir a versão celular`);
     check(errors.length===0,`${label}: erro de script (${errors.join(' | ')})`);
     await context.close();
    }
    // Computador com nome longo do dono (#59): o nome encolhe com reticências, os botões ficam numa linha (cabeçalho de 92 px, como
    // com nome curto) e a meta geral do Início continua inteira na primeira tela.
    for(const [index,owner] of longNames.entries()){
     for(const [width,height] of [[1024,660],[1280,720],[1366,657],[1440,900]]){
      const label=`${engine} ${width}x${height} dono com ${owner.length} letras`;
      const context=await browser.newContext({viewport:{width,height},reducedMotion:'reduce'});
      await context.addInitScript(helpers);
      const page=await context.newPage(),errors=[];
      page.on('pageerror',error=>errors.push(error.message));
      await page.clock.setFixedTime(new Date(FIXTURE_DATE+'T15:00:00-03:00'));
      await page.goto(named[index].origin+'/index.html');
      await page.waitForFunction(()=>document.querySelector('#hero-guaranteed[data-cents]')?.dataset.cents);
      await page.waitForTimeout(200);
      if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
      for(const name of ['home','agenda','records','analysis','settings','confirmations']){
       await view(page,name);
       const result=await page.evaluate(()=>{
        scrollTo(0,0);
        const header=document.querySelector('.topbar'),actions=[...document.querySelectorAll('.topbar>.top-actions>*')].filter(__theme.visible).map(e=>e.getBoundingClientRect());
        const toggle=document.querySelector('#display-mode-toggle').getBoundingClientRect(),owner=document.querySelector('#brand-owner');
        const oneRow=actions.every(r=>r.top<toggle.bottom&&r.bottom>toggle.top);
        const hero=document.querySelector('.command-room');
        const heroBox=hero&&__theme.visible(hero)?hero.getBoundingClientRect():null;
        return {height:Math.round(header.getBoundingClientRect().height),oneRow,ellipsis:getComputedStyle(owner).textOverflow,cut:owner.scrollWidth>owner.clientWidth+1,
         scroll:document.documentElement.scrollWidth>innerWidth+1,hero:heroBox?heroBox.top>=0&&heroBox.bottom<=innerHeight+.5:null};
       });
       check(result.height<=92&&!result.scroll,`${label} ${name}: o cabeçalho precisa ficar com 92 px, sem rolagem lateral (${JSON.stringify(result)})`);
       check(result.oneRow,`${label} ${name}: os botões do cabeçalho precisam ficar numa linha (${JSON.stringify(result)})`);
       check(!result.cut||result.ellipsis==='ellipsis',`${label} ${name}: nome cortado precisa terminar com reticências (${JSON.stringify(result)})`);
       if(name==='home')check(result.hero===true,`${label}: a meta geral precisa caber inteira na primeira tela (${JSON.stringify(result)})`);
      }
      check(errors.length===0,`${label}: erro de script (${errors.join(' | ')})`);
      await context.close();
     }
    }
    // Versão celular (#59): no cabeçalho de uma linha, nenhum texto encosta em outro. A 320 px, "Vamos juntos," era cortado no meio
    // e ficava por baixo do "Chat". Conta a linha inteira de cada texto (sem o recorte do overflow), como a matriz do revisor.
    for(const width of [320,340,360,390,430]){
     const label=`${engine} celular ${width}`;
     const context=await browser.newContext({viewport:{width,height:740},isMobile:true,hasTouch:true,reducedMotion:'reduce'});
     await context.addInitScript(helpers);
     const page=await context.newPage(),errors=[];
     page.on('pageerror',error=>errors.push(error.message));
     await page.clock.setFixedTime(new Date(FIXTURE_DATE+'T15:00:00-03:00'));
     await page.goto(server.origin+'/index.html');
     await page.waitForFunction(()=>document.querySelector('#hero-guaranteed[data-cents]')?.dataset.cents);
     await page.waitForTimeout(200);
     if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
     check(await page.locator('html').getAttribute('data-display-mode')==='mobile',`${label}: precisa abrir a versão celular`);
     for(const name of ['home','agenda','records','analysis','settings','confirmations']){
      await page.evaluate(name=>(name==='confirmations'?document.querySelector('#pending-badge'):document.querySelector(`.view-nav [data-open-view="${name}"]`)).click(),name);
      await page.waitForTimeout(50);
      const header=await page.evaluate(()=>{
       const texts=[];
       for(const e of document.querySelectorAll('.topbar *'))if(__theme.visible(e))for(const n of e.childNodes)if(n.nodeType===3&&n.textContent.trim()){const range=document.createRange();range.selectNodeContents(n);for(const r of range.getClientRects())if(r.width>0&&r.height>0)texts.push({e,r,text:n.textContent.trim().slice(0,20)});}
       const crossed=[];
       texts.forEach((a,index)=>texts.slice(index+1).forEach(b=>{if(a.e!==b.e&&!a.e.contains(b.e)&&!b.e.contains(a.e)&&a.r.left<b.r.right-1&&a.r.right>b.r.left+1&&a.r.top<b.r.bottom-1&&a.r.bottom>b.r.top+1)crossed.push(a.text+' x '+b.text);}));
       const lion=document.querySelector('.topbar .brand>img').getBoundingClientRect();
       return {crossed,owner:!!texts.find(t=>t.e.id==='brand-owner'),lion:[Math.round(lion.width*10)/10,Math.round(lion.height*10)/10]};
      });
      check(header.crossed.length===0,`${label} ${name}: textos do cabeçalho sobrepostos (${header.crossed.join(' | ')})`);
      check(header.owner,`${label} ${name}: o nome precisa continuar no cabeçalho`);
      check(Math.abs(header.lion[0]-header.lion[1])<=.5&&header.lion[0]>=30,`${label} ${name}: o leão do cabeçalho precisa ser quadrado (${header.lion.join('x')} px)`);
     }
     check(errors.length===0,`${label}: erro de script (${errors.join(' | ')})`);
     await context.close();
    }
    // Celular: a pré-mensagem da abertura do dia tem 44 px de área de toque, no tema claro e no escuro.
    for(const width of [360,390,430]){
     for(const dark of [false,true]){
      const label=`${engine} ${width} abertura ${dark?'escuro':'claro'}`;
      server.setOpeningFirst(true);
      try{
       const {context,page,errors}=await open(browser,{width,height:844,dark,mobile:true});
       await page.waitForSelector('#opening-teaser');
       const bubble=await page.locator('#opening-teaser').evaluate(e=>{const r=e.getBoundingClientRect();return {height:r.height,width:r.width,text:e.textContent};});
       check(bubble.height>=44&&bubble.width>=44,`${label}: a pré-mensagem "${bubble.text}" tem ${bubble.width.toFixed(1)}x${bubble.height.toFixed(1)} px; o mínimo é 44`);
       const ratio=await page.evaluate(()=>__theme.contrast('#opening-teaser'));
       check(ratio.length>0&&ratio.every(item=>item.ratio>=4.5),`${label}: contraste da pré-mensagem (${JSON.stringify(ratio)})`);
       check(errors.length===0,`${label}: erro de script (${errors.join(' | ')})`);
       await context.close();
      }finally{server.setOpeningFirst(false);}
     }
    }
   }finally{await browser.close();}
  }
 }finally{server.close();for(const other of named)other.close();}
 const writes=server.writes()+named.reduce((total,other)=>total+other.writes(),0);
 check(writes===0,`${writes} tentativa(s) de escrita`);
 for(const failure of failures)console.log('FALHA '+failure);
 console.log(JSON.stringify({checked,failures:failures.length,writes,result:failures.length?'FALHOU':'OK'}));
 if(failures.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exitCode=1;});
