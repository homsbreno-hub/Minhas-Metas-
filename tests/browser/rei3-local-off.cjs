/* Rei 3 (3.16.0), D13 do dono: [Não sugerir mais esse local] no lembrete do local sem trabalho recente e a lista "Locais que o Rei
 * não sugere mais" nos Ajustes (static/rei-messages via servidor, static/rei-screens.js). Contrato em docs/rei3/contratos.md, 5.1.
 * Servidor de verdade (fixed_clock.py, relógio em 12/01/2027 às 8h, base temporária fictícia). Antes de abrir a página, o teste
 * cadastra "Café Exemplo" (freela) e três trabalhos fictícios a cada 3 dias, o último em 16/12/2026: o bom dia sugere o local.
 *
 * Confere, em WebKit e Chrome, celular de 390 px e computador de 1440 px, temas claro e escuro:
 *  - o bom dia traz [Ver mensagem pronta], [Agora não] e [Não sugerir mais esse local], com alvo de toque e contraste;
 *  - o toque envia "não sugerir mais Café Exemplo", o Rei responde curto com o lugar de desfazer, os botões somem, e a tabela meta
 *    ganha só a chave rei_place_off:base:cafe exemplo (nenhuma outra chave fora das temporárias do chat);
 *  - o botão velho num segundo aparelho não duplica: o Rei diz que o local já está fora e a meta não muda;
 *  - nos Ajustes, "Locais que o Rei não sugere mais" logo depois de "Nomes que o Rei conhece", com o local e [Voltar a sugerir]
 *    (contraste de 4,5:1, alvo de 44 px, 48 no celular, sem rolagem lateral); também no segundo aparelho;
 *  - [Voltar a sugerir]: POST /api/rei-place-off {key, request_key}; a linha sai, o aviso diz que o local volta, o foco vai para o
 *    título; a marca ganha removed_at (nunca é apagada); no reload, a seção some (lista vazia).
 * Capturas em REI3_LOCAL_OFF_CAPTURAS (pasta), se definida.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei3-local-off.cjs
 */
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {spawn,spawnSync}=require('node:child_process');
const {root,ENGINES,SIZES,THEMES,launch,context,until,loaded,checker}=require('./rei-common.cjs');
const CLOCK='2027-01-12T08:00';
const SHOTS=process.env.REI3_LOCAL_OFF_CAPTURAS||null;
const KEY='rei_place_off:base:cafe exemplo';
const TAP='não sugerir mais Café Exemplo';
const REPLY='Certo, não vou mais sugerir Café Exemplo. Para desfazer, vá em Empresas e ajustes, em “Locais que o Rei não sugere mais”.';
const AGAIN='Café Exemplo já está fora das sugestões. Para desfazer, vá em Empresas e ajustes, em “Locais que o Rei não sugere mais”.';

function startServer(data){
 const env={...process.env,META_AI_BACKEND:'rules'};delete env.OPENAI_API_KEY;delete env.OPENAI_MODEL;
 const child=spawn('python3',['tests/browser/fixed_clock.py',CLOCK,'--port','0','--data',data,'--agent','rules'],{cwd:root,env,stdio:['ignore','pipe','pipe']});
 return new Promise((resolve,reject)=>{
  let out='',err='';const timer=setTimeout(()=>reject(Error('servidor não subiu: '+err)),20000);
  child.stdout.on('data',chunk=>{out+=chunk;const found=/http:\/\/127\.0\.0\.1:(\d+)/.exec(out);if(found){clearTimeout(timer);resolve({origin:found[0],close:()=>new Promise(done=>{child.once('exit',done);child.kill();})});}});
  child.stderr.on('data',chunk=>{err+=chunk;});child.on('exit',code=>{clearTimeout(timer);reject(Error('servidor saiu ('+code+'): '+err));});
 });
}
async function post(origin,pathname,body){
 const response=await fetch(origin+pathname,{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify(body)});
 const json=await response.json();if(!response.ok)throw Error(pathname+': '+JSON.stringify(json));return json;
}
/* Café Exemplo: freela de valor fixo, três trabalhos fictícios a cada 3 dias (o último em 16/12/2026, 27 dias antes). */
async function seed(origin){
 await post(origin,'/api/workplaces',{name:'Café Exemplo',mode:'fixed',amount:'0',category:'freelance'});
 for(const day of ['2026-12-10','2026-12-13','2026-12-16']){
  const made=await post(origin,'/api/propose',{kind:'payment',source:'Café Exemplo',amounts:['150'],date:day,work_date:day,label:'Trabalho fictício',income_category:'freelance',request_key:'seed-'+day});
  await post(origin,'/api/apply',{id:made.id,revision:0});
 }
}
const meta=data=>{
 const done=spawnSync('python3',['-c',`import json,sqlite3,sys
db=sqlite3.connect(sys.argv[1]);print(json.dumps({k:v for k,v in db.execute("SELECT key,value FROM meta")}))`,path.join(data,'metas.sqlite3')],{encoding:'utf8'});
 return JSON.parse(done.stdout||'{}');
};
/* Chaves novas ou mudadas, fora das temporárias do chat (chat_options, chat_request:*...). */
const changed=(before,after)=>[...new Set([...Object.keys(before),...Object.keys(after)])].filter(k=>before[k]!==after[k]&&!k.startsWith('chat_')).sort();

const readChat=page=>page.evaluate(()=>{
 const boxes=[...document.querySelectorAll('#messages .quick-replies')],last=boxes[boxes.length-1];
 const buttons=[...(last?.querySelectorAll('button')||[])].map(b=>({text:b.textContent,h:Math.round(b.getBoundingClientRect().height),contrast:__rei.textContrast(b),shown:__rei.visible(b)}));
 const said=[...document.querySelectorAll('#messages .message')].map(m=>m.textContent.replace(/\s+/g,' ').trim());
 return {buttons,said,scroll:document.documentElement.scrollWidth<=innerWidth+1};
});
const readPlaces=page=>page.evaluate(()=>{
 const box=document.getElementById('rei-places-off'),aliases=document.getElementById('rei-aliases');
 const rows=[...(box?.querySelectorAll('#rei-places-off-list li')||[])].map(li=>{
  const b=li.querySelector('button'),name=li.querySelector('.rei-place-off-name');
  return {key:li.dataset.key,name:name?.textContent,nameContrast:name?__rei.textContrast(name):0,
   button:b?{text:b.textContent,aria:b.getAttribute('aria-label'),h:Math.round(b.getBoundingClientRect().height),contrast:__rei.textContrast(b),shown:__rei.visible(b)}:null};
 });
 const a=document.activeElement;
 return {exists:!!box,shown:!!box&&__rei.visible(box),inSettings:!!box?.closest('.experience-settings'),afterAliases:!!aliases&&aliases.nextElementSibling===box,
  title:document.getElementById('rei-places-off-title')?.textContent,intro:box?.querySelector('.rei-aliases-intro')?.textContent,introContrast:box&&__rei.visible(box)?__rei.textContrast(box.querySelector('.rei-aliases-intro')):0,
  empty:{shown:__rei.visible(document.getElementById('rei-places-off-empty')),text:document.getElementById('rei-places-off-empty')?.textContent},
  rows,status:document.getElementById('rei-places-off-status')?.textContent,focus:a?.id||(a?.className?String(a.className):a?.tagName),
  state:Array.isArray(state.places_off)?state.places_off.map(x=>x.key):null,scroll:document.documentElement.scrollWidth<=innerWidth+1};
});

(async()=>{
 const {check,finish}=checker();
 for(const engine of ENGINES){
  const browser=await launch(engine);
  try{
   for(const size of SIZES)for(const theme of THEMES){
    const label=`${engine} ${size.width} ${theme}`,errors=[],posts=[];
    const data=fs.mkdtempSync(path.join(os.tmpdir(),'metas-rei3-d13-'));
    const server=await startServer(data);
    const pages=[];
    try{
     await seed(server.origin);
     const open=async()=>{
      const made=await context(browser,size,theme);await made.clock.install({time:new Date(CLOCK+':00-03:00')});await made.clock.resume();
      const page=await made.newPage();
      page.on('pageerror',e=>errors.push(e.message));
      page.on('console',m=>{const t=m.text();if(m.type()!=='error')return;if(engine==='webkit'&&(t==='Viewport argument key "interactive-widget" not recognized and ignored.'||/^Refused to apply a stylesheet/.test(t)))return;errors.push(t);});
      page.on('request',q=>{if(q.method()==='POST')posts.push({path:new URL(q.url()).pathname,body:q.postDataJSON()});});
      await page.goto(server.origin+'/');await loaded(page);
      pages.push(made);return {made,page};
     };
     const chatOpen=async page=>{
      await page.evaluate(()=>{document.querySelector('#opening-teaser')?.remove();showView('home');if(!assistantOpen)toggleAssistant(true,false);});
      await until(page,()=>assistantOpen===true&&!!document.querySelector('#messages .quick-replies'),null,10000).catch(()=>{});
     };
     const settings=async page=>{
      await page.evaluate(()=>{document.querySelector('#opening-teaser')?.remove();if(typeof assistantOpen!=='undefined'&&assistantOpen)toggleAssistant(false,false);showView('settings');});
      await page.waitForTimeout(200);
     };
     const {page}=await open();
     /* 1. Bom dia com o botão novo. */
     await chatOpen(page);
     let c=await readChat(page);
     check(c.said.some(t=>t.includes('Faz 27 dias sem trabalho em Café Exemplo; você costuma ir a cada 3 dias.')),`${label}: lembrete no bom dia ${JSON.stringify(c.said.slice(-2))}`);
     check(JSON.stringify(c.buttons.map(b=>b.text))==='["Ver mensagem pronta","Agora não","Não sugerir mais esse local"]',`${label}: botões ${JSON.stringify(c.buttons.map(b=>b.text))}`);
     const min=size.mobile?44:32;  // a régua dos botões de resposta rápida do chat (rei3-chat-tela.cjs)
     check(c.buttons.every(b=>b.shown&&b.h>=min&&b.contrast>=4.5)&&c.scroll,`${label}: alvos e contraste dos botões ${JSON.stringify(c.buttons)}`);
     /* Segundo aparelho aberto antes do toque: o botão dele fica velho. */
     const other=await open();await chatOpen(other.page);
     const otherButtons=(await readChat(other.page)).buttons.map(b=>b.text);
     check(otherButtons.includes('Não sugerir mais esse local'),`${label}: segundo aparelho com o botão ${JSON.stringify(otherButtons)}`);
     if(SHOTS){fs.mkdirSync(SHOTS,{recursive:true});await page.locator('#messages .quick-replies').last().screenshot({path:path.join(SHOTS,label.replace(/ /g,'-')+'-botao.png')});}
     /* 2. O toque: grava só a chave nova e responde. */
     const before=meta(data);
     await page.locator('#messages .quick-replies button',{hasText:'Não sugerir mais esse local'}).last().click();
     await until(page,t=>document.querySelector('#messages').textContent.includes(t),REPLY,10000).catch(()=>{});
     await page.waitForTimeout(200);
     c=await readChat(page);
     const after=meta(data);
     check(c.said.some(t=>t.includes(REPLY)),`${label}: resposta ${JSON.stringify(c.said.slice(-2))}`);
     check(c.said.some(t=>t.includes(TAP)),`${label}: a mensagem da pessoa é o valor do botão ${JSON.stringify(c.said.slice(-3))}`);
     check(JSON.stringify(changed(before,after))===JSON.stringify([KEY]),`${label}: só a chave nova ${JSON.stringify(changed(before,after))}`);
     const mark=after[KEY]?JSON.parse(after[KEY]):null;
     check(mark&&mark.place==='Café Exemplo'&&mark.removed_at===null&&mark.user===null&&Array.isArray(mark.history)&&!mark.history.length,`${label}: marca ${after[KEY]}`);
     const chats=posts.filter(p=>p.path==='/api/chat');
     check(chats.length===1&&chats[0].body.text===TAP,`${label}: um envio ao chat ${JSON.stringify(chats)}`);
     check(!(await page.evaluate(()=>[...document.querySelectorAll('#messages .quick-replies button')].some(b=>b.textContent==='Não sugerir mais esse local'&&b.closest('.quick-replies')===[...document.querySelectorAll('#messages .quick-replies')].pop()))),`${label}: os botões do bom dia saem`);
     /* 3. O botão velho no segundo aparelho não duplica. */
     const stale=other.page.locator('#messages .quick-replies button',{hasText:'Não sugerir mais esse local'});
     if(await stale.count())await stale.last().click();else await other.page.evaluate(v=>sendChat(v),TAP);
     await until(other.page,t=>document.querySelector('#messages').textContent.includes(t),AGAIN,10000).catch(()=>{});
     const later=meta(data);
     check((await readChat(other.page)).said.some(t=>t.includes(AGAIN)),`${label}: segundo aparelho ouve que o local já está fora`);
     check(JSON.stringify(changed(after,later))==='[]'&&Object.keys(later).filter(k=>k.startsWith('rei_place_off:')).length===1,`${label}: botão velho não muda a meta ${JSON.stringify(changed(after,later))}`);
     /* 4. Ajustes: a lista, nos dois aparelhos. */
     await settings(page);
     await until(page,()=>!!document.querySelector('#rei-places-off-list li'),null,10000).catch(()=>{});
     let r=await readPlaces(page);
     const big=size.mobile?48:44;
     check(r.shown&&r.inSettings&&r.afterAliases&&r.title==='Locais que o Rei não sugere mais',`${label}: seção depois dos Nomes ${JSON.stringify({shown:r.shown,inSettings:r.inSettings,after:r.afterAliases,title:r.title})}`);
     check(r.rows.length===1&&r.rows[0].key==='cafe exemplo'&&r.rows[0].name==='Café Exemplo'&&r.rows[0].button?.text==='Voltar a sugerir'&&r.rows[0].button.aria==='Voltar a sugerir Café Exemplo',`${label}: linha ${JSON.stringify(r.rows)}`);
     check(r.rows.every(x=>x.nameContrast>=4.5&&x.button.contrast>=4.5&&x.button.h>=big)&&r.introContrast>=4.5&&!r.empty.shown,`${label}: contraste e alvo ${JSON.stringify(r.rows)} ${r.introContrast}`);
     check(r.scroll,`${label}: sem rolagem lateral`);
     if(SHOTS){await page.locator('#rei-places-off').scrollIntoViewIfNeeded();await page.locator('#rei-places-off').screenshot({path:path.join(SHOTS,label.replace(/ /g,'-')+'-lista.png')});}
     await settings(other.page);
     await until(other.page,()=>!!document.querySelector('#rei-places-off-list li'),null,10000).catch(()=>{});
     check(JSON.stringify((await readPlaces(other.page)).rows.map(x=>x.key))==='["cafe exemplo"]',`${label}: lista no segundo aparelho`);
     /* 5. [Voltar a sugerir]: removed_at, a linha sai, foco no título. */
     const restoring=meta(data);
     await page.locator('#rei-places-off-list .rei-place-off-restore').click();
     await until(page,()=>!document.querySelector('#rei-places-off-list li'),null,5000).catch(()=>{});
     await page.waitForTimeout(150);
     r=await readPlaces(page);
     const sent=posts.filter(p=>p.path==='/api/rei-place-off');
     check(sent.length===1&&sent[0].body.key==='cafe exemplo'&&typeof sent[0].body.request_key==='string'&&sent[0].body.request_key.length>=8&&Object.keys(sent[0].body).sort().join()==='key,request_key',`${label}: pedido ${JSON.stringify(sent)}`);
     check(r.rows.length===0&&r.shown&&r.empty.shown&&r.empty.text==='Nenhum local fora das sugestões.'&&r.status==='Café Exemplo volta a aparecer nas sugestões do Rei.'&&r.focus==='rei-places-off-title'&&JSON.stringify(r.state)==='[]',`${label}: depois de voltar ${JSON.stringify({rows:r.rows,shown:r.shown,empty:r.empty,status:r.status,focus:r.focus,state:r.state})}`);
     const restored=meta(data),value=restored[KEY]?JSON.parse(restored[KEY]):null;
     check(JSON.stringify(changed(restoring,restored))===JSON.stringify([KEY])&&value&&value.removed_at&&value.place==='Café Exemplo',`${label}: removed_at, nada apagado ${restored[KEY]}`);
     check(posts.every(p=>['/api/chat','/api/rei-place-off','/api/day-open','/api/rei-seen'].includes(p.path)),`${label}: nenhuma outra escrita ${JSON.stringify(posts.map(p=>p.path))}`);
     /* 6. Reload: lista vazia, a seção some. */
     await page.reload();await loaded(page);await settings(page);
     r=await readPlaces(page);
     check(r.exists&&!r.shown,`${label}: sem locais, a seção não aparece ${JSON.stringify({exists:r.exists,shown:r.shown})}`);
    }finally{for(const made of pages)await made.close().catch(()=>{});await server.close();fs.rmSync(data,{recursive:true,force:true});}
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
  }finally{await browser.close();}
 }
 finish('rei3-local-off');
})().catch(error=>{console.error(error);process.exit(1);});
