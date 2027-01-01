/* Rei 3 (S7, 3.16.0): Ajustes e menu rápido (static/rei-screens.js, rei-screens.css e experience.js).
 * Servidor de verdade (fixed_clock.py, relógio em 05/01/2027, base temporária fictícia) com dois apelidos ativos e um removido
 * gravados na tabela meta antes de abrir a página (chaves rei_alias:base:<chave> da D1).
 *
 * Confere:
 *  - "Lembretes do Rei": o texto de "Todos" cita o bom dia, o local sem trabalho recente e os pagamentos de hoje às 9h, 13h e 19h;
 *  - "Nomes que o Rei conhece" logo depois dos Lembretes: só os apelidos ativos (o removido não aparece), em ordem alfabética,
 *    "“centrl” quer dizer Central Freela Exemplo"; contraste de 4,5:1, alvos de 44 px (48 no celular), sem rolagem lateral;
 *  - [Remover] não envia nada: pede confirmação na própria linha, com o foco em [Manter]; [Manter] e Esc voltam sem enviar e
 *    devolvem o foco ao [Remover];
 *  - confirmação com falha (sem rede): a linha continua, aviso de erro, foco no [Remover];
 *  - confirmação: POST /api/rei-alias {key, request_key}; a linha sai, o foco vai para o próximo [Remover]; continua fora no
 *    reload e num segundo aparelho; removido o último, aparece o texto de lista vazia e o foco vai para o título;
 *  - menu rápido: "Cadastrar pelo Rei" fecha o menu, abre o Rei e chama openReiWith('cadastrar empresa') (com o gancho da S6, a
 *    mensagem vai para o chat; sem ele, o pedido fica escrito no campo, sem enviar). Nenhum lançamento é gravado.
 * WebKit e Chrome, celular de 390 px e computador de 1440 px, temas claro e escuro.
 *
 * Antes da integração da S4 (servidor sem state.aliases e sem /api/rei-alias), o teste faz o papel do servidor só nessas partes,
 * pelas rotas do Playwright, com a mesma regra do contrato (removed_at, nunca apagar). Com o servidor da Rei 3, nada disso é usado:
 * a saída diz "modo": "servidor".
 * Capturas em REI3_AJUSTES_CAPTURAS (pasta), se definida.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei3-ajustes.cjs
 */
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {spawn,spawnSync}=require('node:child_process');
const {root,ENGINES,SIZES,THEMES,launch,context,until,loaded,checker}=require('./rei-common.cjs');
const CLOCK='2027-01-05T10:00';
const SHOTS=process.env.REI3_AJUSTES_CAPTURAS||null;

const ALIASES=[
 {key:'centrl',alias:'centrl',target:'Central Freela Exemplo',target_key:'central freela exemplo',workplace_id:null,proposal_id:'p-ficticia-1',created_at:'2027-01-02T10:00:00-03:00',user:null,removed_at:null,history:[]},
 {key:'clinica sel',alias:'clinica sel',target:'Clínica Sol Exemplo',target_key:'clinica sol exemplo',workplace_id:null,proposal_id:'p-ficticia-2',created_at:'2027-01-03T10:00:00-03:00',user:null,removed_at:null,history:[]},
 {key:'barr',alias:'barr',target:'Bar Exemplo',target_key:'bar exemplo',workplace_id:null,proposal_id:'p-ficticia-3',created_at:'2027-01-01T10:00:00-03:00',user:null,removed_at:'2027-01-04T10:00:00-03:00',history:[]},
];

function startServer(data){
 const env={...process.env,META_AI_BACKEND:'rules'};delete env.OPENAI_API_KEY;delete env.OPENAI_MODEL;
 const child=spawn('python3',['tests/browser/fixed_clock.py',CLOCK,'--port','0','--data',data,'--agent','rules'],{cwd:root,env,stdio:['ignore','pipe','pipe']});
 return new Promise((resolve,reject)=>{
  let out='',err='';const timer=setTimeout(()=>reject(Error('servidor não subiu: '+err)),20000);
  child.stdout.on('data',chunk=>{out+=chunk;const found=/http:\/\/127\.0\.0\.1:(\d+)/.exec(out);if(found){clearTimeout(timer);resolve({origin:found[0],close:()=>new Promise(done=>{child.once('exit',done);child.kill();})});}});
  child.stderr.on('data',chunk=>{err+=chunk;});child.on('exit',code=>{clearTimeout(timer);reject(Error('servidor saiu ('+code+'): '+err));});
 });
}
const getState=origin=>fetch(origin+'/api/state').then(r=>r.json());
/* Apelidos fictícios gravados direto na tabela meta (por acréscimo), como o apply do cartão gravaria. */
function seedAliases(data){
 const script=`import json,sqlite3,sys
db=sqlite3.connect(sys.argv[1])
for a in json.loads(sys.argv[2]):
    db.execute('INSERT OR IGNORE INTO meta(key,value) VALUES(?,?)',('rei_alias:base:'+a['key'],json.dumps({k:v for k,v in a.items() if k!='key'},ensure_ascii=False)))
db.commit()`;
 const done=spawnSync('python3',['-c',script,path.join(data,'metas.sqlite3'),JSON.stringify(ALIASES)],{encoding:'utf8'});
 if(done.status!==0)throw Error('semente: '+done.stderr);
}
const metaRows=data=>{
 const done=spawnSync('python3',['-c',`import json,sqlite3,sys
db=sqlite3.connect(sys.argv[1]);print(json.dumps({k:json.loads(v) for k,v in db.execute("SELECT key,value FROM meta WHERE key LIKE 'rei_alias:%'")}))`,path.join(data,'metas.sqlite3')],{encoding:'utf8'});
 return JSON.parse(done.stdout||'{}');
};

/* ---------- Papel da S4 até a integração ---------- */
function shape(st,sim){
 if(!st||typeof st!=='object'||sim.real||!st.rei)return st;
 st.aliases=sim.aliases.filter(a=>!a.removed_at).map(({key,alias,target,target_key,workplace_id,created_at})=>({key,alias,target,target_key,workplace_id,created_at}));
 // Emulação: um item removido também vem, para provar que a tela ignora removed_at (o servidor real nunca manda).
 const gone=sim.aliases.find(a=>a.removed_at);if(gone)st.aliases.push({...gone});
 return st;
}
async function wire(made,server,sim){
 await made.route(/\/api\//,async route=>{
  const request=route.request(),pathname=new URL(request.url()).pathname,body=request.method()==='POST'?request.postDataJSON():null;
  if(request.method()==='POST')sim.posts.push({path:pathname,body});
  if(pathname==='/api/rei-alias'){
   sim.aliasPosts.push(body);
   if(sim.failAlias)return route.abort('internetdisconnected');
   if(!sim.real){
    if(!body||typeof body.key!=='string'||!body.request_key)return route.fulfill({status:400,json:{error:'Pedido inválido.'}});
    const found=sim.aliases.find(a=>a.key===body.key&&!a.removed_at);if(found)found.removed_at='2027-01-05T10:00:00-03:00';
    return route.fulfill({json:{ok:true,state:shape(await getState(server.origin),sim)}});
   }
  }
  const response=await route.fetch();
  const type=response.headers()['content-type']||'';if(!type.includes('json'))return route.fulfill({response});
  let json;try{json=await response.json();}catch{return route.fulfill({response});}
  if(pathname==='/api/state')shape(json,sim);else if(json&&json.state)shape(json.state,sim);
  return route.fulfill({response,json});
 });
}

/* ---------- Leitura da tela ---------- */
const readAliases=page=>page.evaluate(()=>{
 const box=document.getElementById('rei-aliases'),reminders=document.getElementById('rei-reminders');
 const rows=[...(box?.querySelectorAll('#rei-aliases-list li')||[])].map(li=>{
  const buttons=[...li.querySelectorAll('button')].map(b=>({text:b.textContent,aria:b.getAttribute('aria-label'),h:Math.round(b.getBoundingClientRect().height),w:Math.round(b.getBoundingClientRect().width),contrast:__rei.textContrast(b),shown:__rei.visible(b),disabled:b.disabled}));
  const text=li.querySelector('.rei-alias-text,.rei-alias-question');
  return {key:li.dataset.key,asking:li.classList.contains('asking'),text:text?.textContent.replace(/\s+/g,' '),contrast:text?__rei.textContrast(text):0,buttons};
 });
 const a=document.activeElement;
 return {shown:!!box&&__rei.visible(box),inSettings:!!box?.closest('.experience-settings'),afterReminders:!!reminders&&reminders.nextElementSibling===box,
  title:document.getElementById('rei-aliases-title')?.textContent,intro:box?.querySelector('.rei-aliases-intro')?.textContent,introContrast:box?__rei.textContrast(box.querySelector('.rei-aliases-intro')):0,
  empty:{shown:__rei.visible(document.getElementById('rei-aliases-empty')),text:document.getElementById('rei-aliases-empty')?.textContent},
  rows,status:document.getElementById('rei-aliases-status')?.textContent,
  focus:a?.id||(a?.className?String(a.className):a?.tagName),focusKey:a?.closest?.('li')?.dataset.key||null,focusText:a?.textContent,
  state:Array.isArray(state.aliases)?state.aliases.filter(x=>!x.removed_at).map(x=>x.key).sort():null,
  scroll:document.documentElement.scrollWidth<=innerWidth+1,
  reminderHint:reminders?.querySelector('#rei-reminders-all')?.closest('label')?.querySelector('.rei-reminder-hint')?.textContent||'',
  offHint:reminders?.querySelector('#rei-reminders-off')?.closest('label')?.querySelector('.rei-reminder-hint')?.textContent||''};
});

(async()=>{
 const {check,finish}=checker();let mode=null;
 for(const engine of ENGINES){
  const browser=await launch(engine);
  try{
   for(const size of SIZES)for(const theme of THEMES){
    const label=`${engine} ${size.width} ${theme}`,errors=[];
    const data=fs.mkdtempSync(path.join(os.tmpdir(),'metas-rei3-s7-'));
    let server=await startServer(data);
    try{
     await getState(server.origin);seedAliases(data);
     const first=await getState(server.origin),sim={real:Array.isArray(first.aliases),aliases:ALIASES.map(a=>({...a})),posts:[],aliasPosts:[],failAlias:false};
     mode=sim.real?'servidor':'emulado';
     const open=async()=>{
      const made=await context(browser,size,theme);await made.clock.install({time:new Date(CLOCK+':00-03:00')});await made.clock.resume();
      await wire(made,server,sim);
      const page=await made.newPage();
      page.on('pageerror',e=>errors.push(e.message));
      // Avisos que não são da página: a captura do Playwright no WebKit injeta um estilo que a CSP recusa; o viewport publicado tem
      // "interactive-widget", que o WebKit ignora; e a falha de rede simulada de propósito no passo 3.
      page.on('console',m=>{const t=m.text();if(m.type()!=='error')return;if(engine==='webkit'&&(t==='Viewport argument key "interactive-widget" not recognized and ignored.'||(sim.shooting&&/^Refused to apply a stylesheet/.test(t))))return;
       if(sim.failAlias&&/ERR_INTERNET_DISCONNECTED|Failed to load resource|network connection was lost|internet connection appears to be offline/i.test(t))return;errors.push(t);});
      await page.goto(server.origin+'/');await loaded(page);
      await page.evaluate(()=>{document.querySelector('#opening-teaser')?.remove();if(typeof assistantOpen!=='undefined'&&assistantOpen)toggleAssistant(false,false);showView('settings');});
      await until(page,()=>!!document.getElementById('rei-aliases')&&!document.getElementById('rei-aliases').hidden,null,10000).catch(()=>{});
      return {made,page};
     };
     const {made,page}=await open();
     /* 1. Lembretes do Rei e a lista. */
     let r=await readAliases(page);
     check(/bom dia/i.test(r.reminderHint)&&/às 9h, às 13h e às 19h/.test(r.reminderHint)&&/local sem trabalho recente/.test(r.reminderHint)&&/data de hoje/.test(r.reminderHint),`${label}: texto de "Todos" ${r.reminderHint}`);
     check(/pagamentos do dia/.test(r.offHint),`${label}: texto de "Sem lembretes" ${r.offHint}`);
     check(r.shown&&r.inSettings&&r.afterReminders&&r.title==='Nomes que o Rei conhece',`${label}: seção logo depois dos Lembretes ${JSON.stringify({shown:r.shown,inSettings:r.inSettings,after:r.afterReminders,title:r.title})}`);
     check(JSON.stringify(r.rows.map(x=>x.key))===JSON.stringify(['centrl','clinica sel']),`${label}: só os ativos, em ordem ${JSON.stringify(r.rows.map(x=>x.key))}`);
     check(r.rows[0]?.text==='“centrl” quer dizer Central Freela Exemplo'&&r.rows[1]?.text==='“clinica sel” quer dizer Clínica Sol Exemplo',`${label}: textos ${JSON.stringify(r.rows.map(x=>x.text))}`);
     check(!r.empty.shown,`${label}: sem o texto de lista vazia`);
     const min=size.mobile?48:44;
     check(r.rows.every(x=>x.contrast>=4.5&&x.buttons.length===1&&x.buttons[0].text==='Remover'&&x.buttons[0].h>=min&&x.buttons[0].contrast>=4.5)&&r.introContrast>=4.5,`${label}: contraste e alvos ${JSON.stringify(r.rows)} ${r.introContrast}`);
     check(r.rows[0]?.buttons[0]?.aria==='Remover “centrl”',`${label}: nome do botão ${r.rows[0]?.buttons[0]?.aria}`);
     check(r.scroll,`${label}: sem rolagem lateral`);
     if(SHOTS){fs.mkdirSync(SHOTS,{recursive:true});sim.shooting=true;await page.locator('#rei-aliases').scrollIntoViewIfNeeded();await page.locator('.experience-settings').screenshot({path:path.join(SHOTS,label.replace(/ /g,'-')+'-lista.png')});await page.waitForTimeout(100);sim.shooting=false;}
     /* 2. [Remover] pede confirmação; [Manter] e Esc voltam sem enviar. */
     const removeOf=key=>page.locator(`#rei-aliases-list li[data-key="${key}"] .rei-alias-remove`);
     await removeOf('centrl').click();
     r=await readAliases(page);
     const asking=r.rows.find(x=>x.key==='centrl');
     check(asking?.asking&&/^Remover “centrl”\? Depois disso, o Rei volta a perguntar/.test(asking.text)&&JSON.stringify(asking.buttons.map(b=>b.text))==='["Remover","Manter"]',`${label}: confirmação na linha ${JSON.stringify(asking)}`);
     check(r.focus.includes('rei-alias-keep'),`${label}: foco em [Manter] ${r.focus}`);
     check(asking?.buttons.every(b=>b.h>=min&&b.contrast>=4.5),`${label}: botões da confirmação ${JSON.stringify(asking?.buttons)}`);
     check(sim.aliasPosts.length===0,`${label}: [Remover] sozinho não envia nada ${JSON.stringify(sim.aliasPosts)}`);
     if(SHOTS){sim.shooting=true;await page.locator('#rei-aliases').screenshot({path:path.join(SHOTS,label.replace(/ /g,'-')+'-confirmar.png')});await page.waitForTimeout(100);sim.shooting=false;}
     await page.keyboard.press('Escape');
     r=await readAliases(page);
     check(!r.rows.some(x=>x.asking)&&r.focus.includes('rei-alias-remove')&&r.focusKey==='centrl',`${label}: Esc volta, foco no [Remover] ${r.focus} ${r.focusKey}`);
     await removeOf('centrl').click();await page.locator('#rei-aliases-list .rei-alias-keep').click();
     r=await readAliases(page);
     check(!r.rows.some(x=>x.asking)&&r.focusKey==='centrl'&&r.rows.length===2,`${label}: [Manter] volta ${JSON.stringify(r.rows.map(x=>x.key))}`);
     check(sim.aliasPosts.length===0,`${label}: [Manter] e Esc não enviam nada`);
     /* 3. Falha de rede: a linha fica. */
     sim.failAlias=true;
     await removeOf('centrl').click();await page.locator('#rei-aliases-list .rei-alias-confirm').click();
     await until(page,()=>/^Não foi possível remover/.test(document.getElementById('rei-aliases-status').textContent),null,5000).catch(()=>{});
     r=await readAliases(page);
     check(sim.aliasPosts.length===1&&r.rows.length===2&&!r.rows.some(x=>x.asking)&&r.focusKey==='centrl'&&r.focus.includes('rei-alias-remove')&&r.status==='Não foi possível remover. Confira a conexão e tente de novo.',`${label}: falha ${JSON.stringify({posts:sim.aliasPosts.length,rows:r.rows.length,focus:r.focus,status:r.status})}`);
     sim.failAlias=false;
     /* 4. Confirmar: envia, a linha sai, o foco vai para o próximo. */
     const before=sim.real?metaRows(data):null;
     await removeOf('centrl').click();await page.locator('#rei-aliases-list .rei-alias-confirm').click();
     await until(page,()=>!document.querySelector('#rei-aliases-list li[data-key="centrl"]'),null,5000).catch(()=>{});
     await page.waitForTimeout(150);
     r=await readAliases(page);
     const sent=sim.aliasPosts[1];
     check(sim.aliasPosts.length===2&&sent&&sent.key==='centrl'&&typeof sent.request_key==='string'&&sent.request_key.length>=8&&sent.request_key!==sim.aliasPosts[0].request_key&&Object.keys(sent).sort().join()==='key,request_key',`${label}: pedido ${JSON.stringify(sim.aliasPosts)}`);
     check(JSON.stringify(r.rows.map(x=>x.key))==='["clinica sel"]'&&JSON.stringify(r.state)==='["clinica sel"]',`${label}: a linha saiu ${JSON.stringify(r.rows.map(x=>x.key))} estado ${JSON.stringify(r.state)}`);
     check(r.focusKey==='clinica sel'&&r.focus.includes('rei-alias-remove'),`${label}: foco no próximo [Remover] ${r.focus} ${r.focusKey}`);
     check(r.status==='“centrl” saiu da lista. O Rei volta a perguntar quando você escrever esse nome.',`${label}: aviso ${r.status}`);
     check(sim.posts.every(p=>['/api/rei-alias','/api/day-open','/api/rei-seen'].includes(p.path)),`${label}: nenhuma outra escrita ${JSON.stringify(sim.posts.map(p=>p.path))}`);
     if(sim.real){
      // Servidor da Rei 3: removed_at gravado, nada apagado; o removido de antes continua como estava.
      const after=metaRows(data),k='rei_alias:base:centrl';
      check(Object.keys(after).length===Object.keys(before).length&&after[k]&&after[k].removed_at&&after[k].alias==='centrl'&&JSON.stringify(after['rei_alias:base:barr'])===JSON.stringify(before['rei_alias:base:barr']),`${label}: meta depois ${JSON.stringify(after)}`);
     }
     /* 5. Reload e segundo aparelho. */
     await page.reload();await loaded(page);await page.evaluate(()=>{document.querySelector('#opening-teaser')?.remove();if(typeof assistantOpen!=='undefined'&&assistantOpen)toggleAssistant(false,false);showView('settings');});
     await until(page,()=>!!document.querySelector('#rei-aliases-list li'),null,10000).catch(()=>{});
     r=await readAliases(page);
     check(JSON.stringify(r.rows.map(x=>x.key))==='["clinica sel"]',`${label}: no reload ${JSON.stringify(r.rows.map(x=>x.key))}`);
     const other=await open();
     const r2=await readAliases(other.page);
     check(JSON.stringify(r2.rows.map(x=>x.key))==='["clinica sel"]',`${label}: segundo aparelho ${JSON.stringify(r2.rows.map(x=>x.key))}`);
     await other.made.close();
     /* 6. O último: lista vazia, foco no título. */
     await removeOf('clinica sel').click();await page.locator('#rei-aliases-list .rei-alias-confirm').click();
     await until(page,()=>!document.querySelector('#rei-aliases-list li'),null,5000).catch(()=>{});
     await page.waitForTimeout(150);
     r=await readAliases(page);
     check(r.rows.length===0&&r.empty.shown&&r.empty.text==='Nenhum nome guardado ainda.'&&r.focus==='rei-aliases-title',`${label}: lista vazia ${JSON.stringify({rows:r.rows.length,empty:r.empty,focus:r.focus})}`);
     /* 7. Menu rápido: "Cadastrar pelo Rei". */
     await page.evaluate(()=>showView('home'));
     const hook=await page.evaluate(()=>typeof window.openReiWith==='function');
     const chats=[];page.on('request',q=>{if(q.method()==='POST'&&new URL(q.url()).pathname==='/api/chat')chats.push(q.postDataJSON());});
     await page.locator('#quick-add').click();
     const item=page.locator('#quick-rei-register');
     const look=await item.evaluate(b=>({text:b.textContent,shown:__rei.visible(b),h:Math.round(b.getBoundingClientRect().height),contrast:__rei.textContrast(b),inMenu:!!b.closest('#quick-add-dialog .quick-actions')}));
     check(look.text==='Cadastrar pelo Rei'&&look.shown&&look.inMenu&&look.h>=44&&look.contrast>=4.5,`${label}: item do menu ${JSON.stringify(look)}`);
     if(SHOTS){sim.shooting=true;await page.locator('#quick-add-dialog').screenshot({path:path.join(SHOTS,label.replace(/ /g,'-')+'-menu.png')});await page.waitForTimeout(100);sim.shooting=false;}
     await item.click();
     await page.waitForTimeout(hook?1200:300);
     const after=await page.evaluate(()=>({menu:document.getElementById('quick-add-dialog').open,assistant:assistantOpen,input:document.getElementById('message-input').value,focus:document.activeElement?.id,
      user:[...document.querySelectorAll('#messages .message.user, #messages [data-role="user"]')].map(e=>e.textContent.trim()).filter(Boolean)}));
     check(!after.menu&&after.assistant,`${label}: menu fecha e o Rei abre ${JSON.stringify(after)}`);
     if(hook)check(chats.length===1&&/cadastrar empresa/i.test(JSON.stringify(chats[0]))&&after.input==='',`${label}: com o gancho, o pedido vai ao chat ${JSON.stringify(chats)} ${JSON.stringify(after)}`);
     else check(chats.length===0&&after.input==='cadastrar empresa'&&after.focus==='message-input',`${label}: sem o gancho, o pedido fica escrito, sem enviar ${JSON.stringify(chats)} ${JSON.stringify(after)}`);
     // O item chama o gancho com o texto do contrato (espião no lugar do gancho, nos dois modos).
     const spied=await page.evaluate(()=>{toggleAssistant(false,false);const calls=[];const original=window.openReiWith;window.openReiWith=(...args)=>{calls.push(args);};
      document.getElementById('quick-add').click();document.getElementById('quick-rei-register').click();window.openReiWith=original;return {calls,menu:document.getElementById('quick-add-dialog').open};});
     check(JSON.stringify(spied.calls)==='[["cadastrar empresa"]]'&&!spied.menu,`${label}: openReiWith('cadastrar empresa') ${JSON.stringify(spied)}`);
     check(!sim.posts.some(p=>/^\/api\/(apply|propose|command|workplace|monthly-goal)/.test(p.path)),`${label}: nada lançado ${JSON.stringify(sim.posts.map(p=>p.path))}`);
     await made.close();
    }finally{await server.close();fs.rmSync(data,{recursive:true,force:true});}
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
  }finally{await browser.close();}
 }
 finish('rei3-ajustes',{modo:mode});
})().catch(error=>{console.error(error);process.exit(1);});
