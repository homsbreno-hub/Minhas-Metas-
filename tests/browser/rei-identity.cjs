/* #88, A1 e A7: o chat se chama Rei. Cabeçalho "Rei · parceiro de metas" com o leão, botões de abrir com o texto "Rei" e o nome
 * completo no aria-label, mensagens do chat assinadas "Rei", nenhum "IA sob consulta" na tela e o cartão de proposta com
 * "Cancelar" (que continua pedindo confirmação antes de descartar). WebKit e Chrome, 390 px e 1440 px, temas claro e escuro.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei-identity.cjs
 * Servidor só de leitura (fixture.cjs): qualquer escrita reprova.
 */
const {buildState,startServer,FIXTURE_DATE}=require('./fixture.cjs');
const {ENGINES,SIZES,THEMES,launch,context,loaded,checker}=require('./rei-common.cjs');
const LABEL='Abrir o Rei, parceiro de metas';

(async()=>{
 const {check,finish}=checker();
 const server=await startServer(buildState());
 try{
  for(const engine of ENGINES){
   const browser=await launch(engine);
   try{
    for(const size of SIZES)for(const theme of THEMES){
     const label=`${engine} ${size.width} ${theme}`;
     const made=await context(browser,size,theme,{reducedMotion:'reduce'});
     const page=await made.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
     await page.clock.setFixedTime(new Date(FIXTURE_DATE+'T15:00:00-03:00'));
     await page.goto(server.origin+'/index.html');await loaded(page);
     const closed=await page.evaluate(()=>{
      const read=e=>e?{text:e.textContent.trim(),aria:e.getAttribute('aria-label')||'',shown:__rei.visible(e)}:null;
      return {open:read(document.querySelector('#open-assistant')),fab:read(document.querySelector('#assistant-fab')),nav:read(document.querySelector('.view-nav .mobile-assistant')),
       body:document.body.innerText,title:document.querySelector('#chat-title').textContent,lion:document.querySelector('.chat-header img')?.getAttribute('src')};
     });
     check(closed.title==='Rei · parceiro de metas',`${label}: título do chat é "${closed.title}"`);
     check(closed.lion==='/lion-real.png',`${label}: o avatar do chat continua o leão (${closed.lion})`);
     for(const [name,button] of Object.entries({open:closed.open,fab:closed.fab,nav:closed.nav}))
      check(button&&button.text==='Rei'&&button.aria===LABEL,`${label}: botão ${name} de abrir o chat: ${JSON.stringify(button)}`);
     check([closed.open,closed.fab,closed.nav].some(b=>b&&b.shown),`${label}: algum botão "Rei" visível`);
     check(!/IA sob consulta/.test(closed.body),`${label}: a tela ainda mostra "IA sob consulta"`);
     // Abre o chat pelo botão visível e confere as mensagens e o cartão de proposta.
     if(!(await page.locator('#message-input').isVisible()))await page.locator('#open-assistant').click();
     await page.waitForTimeout(150);
     const chat=await page.evaluate(()=>({titles:[...document.querySelectorAll('#messages .message.assistant>.message-title')].map(e=>e.textContent),
      user:[...document.querySelectorAll('#messages .message.user>.message-title')].map(e=>e.textContent),
      buttons:[...document.querySelectorAll('#messages .proposal-actions button')].map(e=>e.textContent.trim())}));
     check(chat.titles.length>0&&chat.titles.every(t=>t==='Rei'),`${label}: mensagens do chat assinadas ${JSON.stringify(chat.titles)}`);
     check(chat.user.every(t=>t==='Você'),`${label}: mensagens de quem usa assinadas ${JSON.stringify(chat.user)}`);
     check(chat.buttons.includes('Descartar')&&chat.buttons.includes('Corrigir')&&!chat.buttons.includes('Cancelar')&&!chat.buttons.includes('Editar'),`${label}: botões do cartão ${JSON.stringify(chat.buttons)}`);
     // Rei 3 (B5): o "Cancelar" virou o link "Descartar", com a mesma confirmação. Ele ainda pergunta antes (nada é enviado ao servidor de leitura) e "Manter proposta" deixa o cartão onde está.
     const before=server.writes();
     await page.locator('#messages .proposal-actions button',{hasText:/^Descartar$/}).first().click();
     const dialog=page.locator('dialog[open]');
     check(await dialog.count()===1&&/Descartar esta proposta\?/.test(await dialog.innerText()),`${label}: "Descartar" deve pedir confirmação`);
     if(await dialog.count())await dialog.getByRole('button',{name:'Manter proposta'}).click();
     check(server.writes()===before,`${label}: "Descartar" sem confirmar não grava nada`);
     check(await page.locator('#messages .proposal-actions button',{hasText:/^Descartar$/}).count()>=1,`${label}: o cartão continua no chat`);
     check(errors.length===0,`${label}: erros na página ${errors.join(' | ')}`);
     await made.close();
    }
   }finally{await browser.close();}
  }
  check(server.writes()===0,`escritas no servidor de leitura: ${server.writes()}`);
 }finally{server.close();}
 finish('rei-identity');
})().catch(error=>{console.error(error);process.exit(1);});
