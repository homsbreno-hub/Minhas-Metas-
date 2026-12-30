/* Rei 2 (S7, 3.15.0): tela de mês não batido e "Lembretes do Rei" nos Ajustes (static/rei-screens.js e rei-screens.css).
 * Base fictícia montada pelo próprio servidor com o relógio em 20/01/2027: meta geral de 2027, meta de janeiro de R$ 3.000,00,
 * R$ 1.200,00 de freelance recebidos, R$ 2.500,00 a receber (previsto: recebido + previsto passaria da meta) e R$ 5.000,00 de
 * salário recebido (nunca entra na meta do mês). Depois, o mesmo banco com o relógio em 03/02/2027.
 *
 * Confere:
 *  - a tela abre sozinha 1x, em tela cheia, com os números primeiro (recebido "até agora" R$ 1.200,00 e a meta R$ 3.000,00),
 *    depois a frase e [Manter meta] e [Ajustar]; nada do previsto nem do salário; nenhuma cor com matiz vermelho; contraste
 *    de 4,5:1; sem rolagem lateral; foco no [Manter meta], Tab preso na tela e foco devolvido à página;
 *  - [Manter meta] e Esc fecham, pedem a marca (POST /api/rei-seen {kind: 'missed_month', month: '2027-01'}) e não gravam meta
 *    (nenhum POST de meta e monthly_goals e monthly_cycles iguais em /api/state); a tela não volta no reload nem num segundo
 *    aparelho (outro contexto do navegador);
 *  - rei-seen com falha (sem rede): a tela não reabre na próxima atualização nem no reload; o envio é repetido no foco;
 *  - [Ajustar]: a mesma marca e o formulário da meta do mês atual (fevereiro), sem gravar nada;
 *  - uma tela cheia por vez: com a meta batida (3.14.0) aberta, esta espera ela fechar;
 *  - movimento reduzido (do sistema e do ajuste "Reduzir animações"): sem animação de entrada;
 *  - Lembretes do Rei: duas opções (Todos e Sem lembretes, decisão do dono de 30/12/2026), gravam por POST /api/rei-reminders, continuam no reload e no segundo aparelho; com falha,
 *    a opção volta para a anterior;
 *  - dois aparelhos abertos ao mesmo tempo: a tela fechada num fecha no outro pela consulta de versão, sem pedir a marca de novo,
 *    e o lembrete trocado num aparece marcado no outro;
 *  - o mês que passa a não batido no meio do uso não abre a tela (foco e texto do chat ficam); ela abre no próximo carregamento.
 * WebKit e Chrome, celular de 390 px e computador de 1440 px, temas claro e escuro.
 *
 * Antes da integração da S2 (servidor sem state.rei e sem as rotas novas), o teste faz o papel do servidor só nessas partes,
 * pelas rotas do Playwright: acrescenta state.rei com o missed_month calculado do ciclo oficial (monthly_cycles) pela regra da
 * S3 e guarda as marcas e os lembretes na memória do teste (compartilhada entre os aparelhos). Antes da integração da S5, injeta
 * os arquivos no index.html e chama ReiScreens.check depois de cada desenho. Com o servidor da Rei 2, nada disso é usado: a
 * saída diz "modo": "servidor".
 * Capturas da tela em REI_MES_CAPTURAS (pasta), se definida, para conferir a olho.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei-mes-nao-batido.cjs
 */
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {spawn}=require('node:child_process');
const {root,ENGINES,SIZES,THEMES,launch,context,until,checker}=require('./rei-common.cjs');
const SEED_CLOCK='2027-01-20T10:00',CLOCK='2027-02-03T10:00',DEPLOY_MONTH='2027-01';

function startServer(clock,data){
 const env={...process.env,META_AI_BACKEND:'rules'};delete env.OPENAI_API_KEY;delete env.OPENAI_MODEL;
 const child=spawn('python3',['tests/browser/fixed_clock.py',clock,'--port','0','--data',data,'--agent','rules'],{cwd:root,env,stdio:['ignore','pipe','pipe']});
 return new Promise((resolve,reject)=>{
  let out='',err='';const timer=setTimeout(()=>reject(Error('servidor não subiu: '+err)),20000);
  child.stdout.on('data',chunk=>{out+=chunk;const found=/http:\/\/127\.0\.0\.1:(\d+)/.exec(out);if(found){clearTimeout(timer);resolve({origin:found[0],close:()=>new Promise(done=>{child.once('exit',done);child.kill();})});}});
  child.stderr.on('data',chunk=>{err+=chunk;});child.on('exit',code=>{clearTimeout(timer);reject(Error('servidor saiu ('+code+'): '+err));});
 });
}
async function post(origin,route,body){
 const r=await fetch(origin+route,{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify(body)});
 const json=await r.json();if(!r.ok)throw Error(route+': '+JSON.stringify(json));return json;
}
const getState=origin=>fetch(origin+'/api/state').then(r=>r.json());
let keyCount=0;const key=()=>'teste-s7-'+(++keyCount);

/* Base de janeiro de 2027, uma vez; cada caso trabalha numa cópia. */
async function seedBase(){
 const data=fs.mkdtempSync(path.join(os.tmpdir(),'metas-s7-base-'));const server=await startServer(SEED_CLOCK,data);
 try{
  await post(server.origin,'/api/general-goal',{action:'create',amount:'36.000,00',start:'2027-01-01',months:12,request_key:key()});
  await post(server.origin,'/api/monthly-goal',{action:'create',month:'2027-01',amount:'3.000,00',request_key:key()});
  const add=async(kind,amount,date,source,category)=>{const {id}=await post(server.origin,'/api/propose',{kind,source,amounts:[amount],date,label:'Plantão fictício',income_category:category,request_key:key()});await post(server.origin,'/api/apply',{id,revision:0});};
  await add('payment','1.200,00','2027-01-10','Clínica Sol','freelance');
  await add('pending','2.500,00','2027-01-30','Hospital Exemplo','freelance');
  await add('payment','5.000,00','2027-01-05','Empresa Fictícia','salary');
 }finally{await server.close();}
 return data;
}

/* ---------- Papel da S2 e da S5 até a integração ---------- */
const previousMonth=m=>{const y=+m.slice(0,4),n=+m.slice(5,7);return n===1?`${y-1}-12`:`${y}-${String(n-1).padStart(2,'0')}`;};
function emulatedRei(st,sim){
 let missed=null;const day=+String(st.date).slice(8,10),prev=previousMonth(st.month);
 if(day>=1&&day<=7&&prev>=DEPLOY_MONTH&&!sim.marks.has(prev)){
  const c=(st.monthly_cycles||[]).find(x=>x.month===prev);
  if(c){const n=c.closed&&typeof c.closed==='object'?c.closed:c;if(n.target_cents>0&&n.received_cents<n.target_cents)missed={month:prev,target_cents:n.target_cents,received_cents:n.received_cents,source:c.closed?'retrato':'ciclo'};}
 }
 return {waiting:{count:0,items:[]},draft:{active:false,asked_message_id:null,field:null},initiative:null,due:{missed_month:missed},live_message:null,as_of:{},cards:{},reminders:sim.reminders,next_expiry_at:null};
}
function shape(st,sim){
 if(!st||typeof st!=='object')return st;
 if(!sim.real)st.rei=emulatedRei(st,sim);
 if(sim.hideMissed&&st.rei&&st.rei.due)st.rei.due={...st.rei.due,missed_month:null};
 return st;
}
const BRIDGE=`(function(){if(typeof render!=='function'||!window.ReiScreens)return;const original=render;window.render=function(){const r=original.apply(this,arguments);try{ReiScreens.check(state);}catch(e){console.error(e);}return r;};if(typeof state!=='undefined'&&state)ReiScreens.check(state);})();`;
async function wire(made,server,sim){
 const file=name=>fs.readFileSync(path.join(root,'static',name));
 await made.route(/\/rei-screens\.(js|css)$/,async route=>{
  const response=await route.fetch();if(response.status()!==404)return route.fulfill({response});
  const css=route.request().url().endsWith('.css');
  return route.fulfill({status:200,contentType:css?'text/css':'text/javascript',body:file(css?'rei-screens.css':'rei-screens.js')});
 });
 await made.route(/\/__rei-test-bridge\.js$/,route=>route.fulfill({status:200,contentType:'text/javascript',body:BRIDGE}));
 await made.route(url=>new URL(url).pathname==='/',async route=>{
  const response=await route.fetch();let html=await response.text();
  if(!html.includes('/rei-screens.js')){
   sim.injected=true;
   html=html.replace('</head>','<link rel="stylesheet" href="/rei-screens.css"></head>').replace('<script src="/app.js" defer></script>','<script src="/rei-screens.js" defer></script><script src="/app.js" defer></script>');
  }
  if(!html.includes('/rei-sync.js'))html=html.replace('<script src="/earnings.js" defer></script>','<script src="/earnings.js" defer></script><script src="/__rei-test-bridge.js" defer></script>');
  return route.fulfill({response,body:html,headers:{...response.headers(),'content-length':String(Buffer.byteLength(html))}});
 });
 await made.route(/\/api\//,async route=>{
  const request=route.request(),pathname=new URL(request.url()).pathname,body=request.method()==='POST'?request.postDataJSON():null;
  if(pathname==='/api/rei-seen'){
   sim.seen.push(body);
   if(sim.failSeen)return route.abort('internetdisconnected');
   if(!sim.real){
    if(!body||!body.request_key||body.kind!=='missed_month'||!/^\d{4}-\d{2}$/.test(body.month||''))return route.fulfill({status:400,json:{error:'Pedido inválido.'}});
    sim.marks.add(body.month);return route.fulfill({json:{ok:true,state:shape(await getState(server.origin),sim)}});
   }
  }
  if(pathname==='/api/rei-reminders'){
   sim.reminderPosts.push(body);
   if(sim.failReminders)return route.abort('internetdisconnected');
   if(!sim.real){
    if(!body||!body.request_key||!['all','off'].includes(body.reminders))return route.fulfill({status:400,json:{error:'Pedido inválido.'}});
    sim.reminders=body.reminders;return route.fulfill({json:{ok:true,state:shape(await getState(server.origin),sim)}});
   }
  }
  if(pathname==='/api/monthly-goal'&&request.method()==='POST')sim.goalPosts.push(body);
  const response=await route.fetch();
  const type=response.headers()['content-type']||'';if(!type.includes('json'))return route.fulfill({response});
  let json;try{json=await response.json();}catch{return route.fulfill({response});}
  if(pathname==='/api/state')shape(json,sim);else if(json&&json.state)shape(json.state,sim);
  return route.fulfill({response,json});
 });
}

/* ---------- Leitura da tela ---------- */
const PARTS=['rei-missed-eyebrow','rei-missed-label','rei-missed-value','rei-missed-target','rei-missed-phrase','rei-missed-keep','rei-missed-adjust'];
const screenInfo=page=>page.evaluate(parts=>{
 const d=document.getElementById('rei-missed-dialog');
 const box=id=>{const e=document.getElementById(id),r=e.getBoundingClientRect();return {top:Math.round(r.top),bottom:Math.round(r.bottom),shown:__rei.visible(e),text:e.textContent.replace(/\s/g,' '),contrast:__rei.textContrast(e)};};
 const hsl=({r,g,b})=>{r/=255;g/=255;b/=255;const max=Math.max(r,g,b),min=Math.min(r,g,b),l=(max+min)/2;if(max===min)return {h:0,s:0,l};const dd=max-min,s=l>.5?dd/(2-max-min):dd/(max+min);let h=max===r?(g-b)/dd+(g<b?6:0):max===g?(b-r)/dd+2:(r-g)/dd+4;return {h:h*60,s,l};};
 const reds=[];const props=['color','backgroundColor','borderTopColor','borderRightColor','borderBottomColor','borderLeftColor','outlineColor','textDecorationColor','caretColor','fill','stroke'];
 const look=(label,style)=>{for(const p of props){const c=__rei.parse(style[p]);if(!c||c.a===0)continue;const {h,s,l}=hsl(c);if(s>.2&&l>.08&&l<.92&&(h<20||h>=340))reds.push(label+' '+p+' '+style[p]);}};
 for(const e of [d,...d.querySelectorAll('*')])look(e.id||e.className||e.tagName,getComputedStyle(e));
 look('::backdrop',getComputedStyle(d,'::backdrop'));
 const body=d.querySelector('.rei-screen-body'),cs=getComputedStyle(body);
 return {open:[...document.querySelectorAll('dialog[open]')].map(x=>x.id),parts:Object.fromEntries(parts.map(id=>[id,box(id)])),all:d.textContent.replace(/\s/g,' '),
  reds,focus:document.activeElement?.id||document.activeElement?.tagName,label:d.getAttribute('aria-labelledby'),
  scroll:{width:d.scrollWidth,client:d.clientWidth,page:document.documentElement.scrollWidth,view:innerWidth},
  rect:{w:Math.round(d.getBoundingClientRect().width),h:Math.round(d.getBoundingClientRect().height)},
  animation:cs.animationName,running:body.getAnimations().length};
},PARTS);
const isOpen=page=>page.evaluate(()=>!!document.getElementById('rei-missed-dialog')?.open);
const goals=page=>page.evaluate(async()=>{const s=await fetch('/api/state').then(r=>r.json());return JSON.stringify({g:s.monthly_goals,c:s.monthly_cycles});});

async function ready(page){
 await until(page,()=>typeof state!=='undefined'&&!!state&&document.querySelector('#hero-guaranteed')?.dataset.cents!==undefined&&!!window.ReiScreens);
 await until(page,()=>typeof dayOpeningBusy!=='undefined'&&!dayOpeningBusy);
 await page.waitForTimeout(400);
}
async function newPage(browser,size,theme,server,sim,errors,extra={}){
 const made=await context(browser,size,theme,extra.context||{});
 if(extra.motionSetting)await made.addInitScript(()=>localStorage.setItem('meta-ui:motion','reduced'));
 await made.clock.install({time:new Date(CLOCK+':00-03:00')});await made.clock.resume();
 await wire(made,server,sim);
 const page=await made.newPage();
 page.on('pageerror',e=>errors.push(e.message));
 // Avisos que não são da página: o WebKit do Linux não conhece "interactive-widget"; a falta de rede é provocada pelo teste; a
 // captura do Playwright no WebKit injeta um estilo que a CSP do painel recusa (só com REI_MES_CAPTURAS).
 page.on('console',m=>{if(m.type()==='error'&&!/interactive-widget|Failed to load resource|ERR_INTERNET_DISCONNECTED/.test(m.text())&&!(process.env.REI_MES_CAPTURAS&&/^Refused to apply a stylesheet/.test(m.text())))errors.push(m.text());});
 await page.goto(server.origin+'/');await ready(page);
 return {made,page};
}

(async()=>{
 const {check,finish}=checker();const summary={};let mode=null;
 const base=await seedBase();
 async function withServer(fn){
  const data=fs.mkdtempSync(path.join(os.tmpdir(),'metas-s7-'));fs.cpSync(base,data,{recursive:true});
  const server=await startServer(CLOCK,data);
  try{const probe=await getState(server.origin);const sim={real:!!probe.rei,marks:new Set(),reminders:'all',seen:[],reminderPosts:[],goalPosts:[],failSeen:false,failReminders:false,hideMissed:false};
   mode=mode||(sim.real?'servidor':'emulado');check(mode===(sim.real?'servidor':'emulado'),'modo misturado');
   const st=probe.monthly_cycles.find(c=>c.month==='2027-01');
   check(st&&st.target_cents===300000&&st.received_cents===120000&&st.pending_cents===250000,'base fictícia '+JSON.stringify(st));
   await fn(server,sim);
  }finally{await server.close();fs.rmSync(data,{recursive:true,force:true});}
 }
 for(const engine of ENGINES){
  const browser=await launch(engine);
  try{
   /* 1. Caso principal: celular e computador, claro e escuro. Manter no claro, Esc no escuro. */
   for(const size of SIZES)for(const theme of THEMES){
    const label=`${engine} ${size.width} ${theme}`,errors=[];
    await withServer(async(server,sim)=>{
     const {made,page}=await newPage(browser,size,theme,server,sim,errors);
     await until(page,()=>!!document.getElementById('rei-missed-dialog')?.open,null,15000).catch(()=>{});
     if(process.env.REI_MES_CAPTURAS){fs.mkdirSync(process.env.REI_MES_CAPTURAS,{recursive:true});await page.waitForTimeout(400);await page.screenshot({path:path.join(process.env.REI_MES_CAPTURAS,`${engine}-${size.width}-${theme}.png`)});}
     const info=await screenInfo(page);const p=info.parts;
     check(info.open.length===1&&info.open[0]==='rei-missed-dialog',`${label}: uma tela aberta, a do mês ${JSON.stringify(info.open)}`);
     check(p['rei-missed-value'].text==='R$ 1.200,00',`${label}: recebido ${p['rei-missed-value'].text}`);
     check(p['rei-missed-target'].text==='Meta de janeiro: R$ 3.000,00.',`${label}: meta ${p['rei-missed-target'].text}`);
     check(p['rei-missed-label'].text==='Recebido em janeiro, até agora'&&p['rei-missed-eyebrow'].text==='COMO FOI JANEIRO',`${label}: rótulos ${p['rei-missed-label'].text} / ${p['rei-missed-eyebrow'].text}`);
     check(/até agora/.test(p['rei-missed-phrase'].text)&&/R\$ 1\.200,00 em janeiro/.test(p['rei-missed-phrase'].text),`${label}: frase ${p['rei-missed-phrase'].text}`);
     check(!/3\.700|2\.500|6\.200|5\.000|8\.700|undefined|\{|~|≈/.test(info.all),`${label}: nada de previsto, salário ou texto quebrado: ${info.all}`);
     check(p['rei-missed-keep'].text==='Manter meta'&&p['rei-missed-adjust'].text==='Ajustar',`${label}: botões`);
     const order=['rei-missed-label','rei-missed-value','rei-missed-target','rei-missed-phrase','rei-missed-keep'];
     check(order.every((id,i)=>i===0||p[order[i-1]].bottom<=p[id].top+2)&&p['rei-missed-eyebrow'].bottom<=p['rei-missed-label'].top+2,`${label}: números antes da frase ${JSON.stringify(Object.fromEntries(Object.entries(p).map(([k,v])=>[k,v.top])))}`);
     for(const [id,part]of Object.entries(p))check(part.shown&&part.contrast>=4.5,`${label}: ${id} visível com contraste ${part.contrast}`);
     check(info.reds.length===0,`${label}: cor com matiz vermelho ${JSON.stringify(info.reds)}`);
     check(info.rect.w>=size.width-2&&info.rect.h>=size.height-2,`${label}: tela cheia ${JSON.stringify(info.rect)}`);
     check(info.scroll.width<=info.scroll.client+1&&info.scroll.page<=info.scroll.view+1,`${label}: sem rolagem lateral ${JSON.stringify(info.scroll)}`);
     check(info.focus==='rei-missed-keep',`${label}: foco ao abrir em ${info.focus}`);
     check(info.label==='rei-missed-eyebrow rei-missed-phrase',`${label}: nome da tela ${info.label}`);
     check(info.animation==='rei-screen-in',`${label}: entrada suave sem movimento reduzido (${info.animation})`);
     const inside=[];for(let i=0;i<4;i++){await page.keyboard.press(i%2?'Shift+Tab':'Tab');inside.push(await page.evaluate(()=>!!document.activeElement?.closest('#rei-missed-dialog')));}
     check(inside.every(Boolean),`${label}: Tab preso na tela ${JSON.stringify(inside)}`);
     const before=await goals(page);
     if(theme==='claro')await page.locator('#rei-missed-keep').click();else await page.keyboard.press('Escape');
     await until(page,()=>!document.getElementById('rei-missed-dialog').open);
     await page.waitForTimeout(500);
     check(sim.seen.length===1&&sim.seen[0].kind==='missed_month'&&sim.seen[0].month==='2027-01'&&typeof sim.seen[0].request_key==='string'&&sim.seen[0].request_key.length>0&&sim.seen[0].request_key.length<=100,`${label}: marca pedida ${JSON.stringify(sim.seen)}`);
     check(sim.goalPosts.length===0,`${label}: ${theme==='claro'?'Manter':'Esc'} não grava meta ${JSON.stringify(sim.goalPosts)}`);
     check(await goals(page)===before,`${label}: metas iguais em /api/state`);
     const focus=await page.evaluate(()=>({id:document.activeElement?.id||document.activeElement?.tagName,inside:!!document.activeElement?.closest('dialog')}));
     check(focus.id!=='BODY'&&!focus.inside,`${label}: foco devolvido à página (${focus.id})`);
     check(await page.evaluate(()=>{try{return localStorage.getItem('meta-ui:rei-missed-pending');}catch{return 'erro';}})===null,`${label}: nada pendente no localStorage`);
     await page.reload();await ready(page);await page.waitForTimeout(600);
     check(!(await isOpen(page)),`${label}: não volta no reload`);
     const second=await newPage(browser,size,theme,server,sim,errors);await second.page.waitForTimeout(600);
     check(!(await isOpen(second.page)),`${label}: não volta no segundo aparelho`);
     await second.made.close();
     summary[label]={frase:p['rei-missed-phrase'].text,fechou:theme==='claro'?'Manter meta':'Esc'};
     await made.close();
    });
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
   /* 2. rei-seen com falha: não reabre na atualização nem no reload; repete no foco. */
   {
    const label=`${engine} falha`,errors=[];
    await withServer(async(server,sim)=>{
     sim.failSeen=true;
     const {made,page}=await newPage(browser,SIZES[0],'claro',server,sim,errors);
     await until(page,()=>!!document.getElementById('rei-missed-dialog')?.open,null,15000);
     await page.locator('#rei-missed-keep').click();await page.waitForTimeout(400);
     check(sim.seen.length===1,`${label}: tentou enviar ${sim.seen.length}`);
     await page.evaluate(async()=>{await refresh();if(window.ReiScreens)ReiScreens.check(state);});await page.waitForTimeout(300);
     check(!(await isOpen(page)),`${label}: não reabre na próxima atualização`);
     const stored=await page.evaluate(()=>localStorage.getItem('meta-ui:rei-missed-pending'));
     check(stored&&JSON.parse(stored)['2027-01'],`${label}: pendente no localStorage ${stored}`);
     await page.reload();await ready(page);await page.waitForTimeout(600);
     check(!(await isOpen(page)),`${label}: não reabre no reload`);
     sim.failSeen=false;const sent=sim.seen.length;
     await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
     await until(page,()=>localStorage.getItem('meta-ui:rei-missed-pending')===null,null,10000).catch(()=>{});
     check(sim.seen.length===sent+1&&sim.seen.at(-1).request_key===sim.seen[0].request_key,`${label}: repetiu no foco com a mesma chave ${JSON.stringify(sim.seen)}`);
     check(await page.evaluate(()=>localStorage.getItem('meta-ui:rei-missed-pending'))===null,`${label}: confirmado, sai do localStorage`);
     const second=await newPage(browser,SIZES[1],'claro',server,sim,errors);await second.page.waitForTimeout(600);
     check(!(await isOpen(second.page)),`${label}: marca gravada, não abre no segundo aparelho`);
     await second.made.close();await made.close();
    });
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
   /* 3. [Ajustar]: a marca e o formulário da meta do mês atual, sem gravar nada. O formulário fecha com Esc e com o "×" (segunda
    * revisão: no WebKit, o "×" deixava o foco no corpo da página). */
   for(const how of ['Esc','×']){
    const label=`${engine} ajustar ${how}`,errors=[];
    await withServer(async(server,sim)=>{
     const {made,page}=await newPage(browser,SIZES[0],'escuro',server,sim,errors);
     await until(page,()=>!!document.getElementById('rei-missed-dialog')?.open,null,15000);
     const before=await goals(page);
     // Pelo teclado (a tela abriu sozinha no carregamento): Tab até [Ajustar] e Enter.
     await page.keyboard.press('Tab');
     check(await page.evaluate(()=>document.activeElement?.id)==='rei-missed-adjust',`${label}: Tab leva a [Ajustar]`);
     await page.keyboard.press('Enter');
     await until(page,()=>!!document.getElementById('monthly-goal-dialog')?.open,null,5000).catch(()=>{});
     const form=await page.evaluate(()=>({open:[...document.querySelectorAll('dialog[open]')].map(d=>d.id),month:document.getElementById('monthly-goal-month')?.value,heading:document.getElementById('monthly-goal-heading')?.textContent}));
     check(form.open.length===1&&form.open[0]==='monthly-goal-dialog'&&form.month==='2027-02',`${label}: formulário da meta de fevereiro ${JSON.stringify(form)}`);
     await page.waitForTimeout(300);
     check(sim.seen.length===1&&sim.seen[0].month==='2027-01',`${label}: marca pedida ${JSON.stringify(sim.seen)}`);
     check(sim.goalPosts.length===0&&await goals(page)===before,`${label}: nada gravado na meta`);
     if(how==='Esc')await page.keyboard.press('Escape');else await page.locator('#monthly-goal-dialog .close-dialog').click();
     await until(page,()=>!document.getElementById('monthly-goal-dialog').open,null,5000).catch(()=>{});await page.waitForTimeout(300);
     check(!(await isOpen(page)),`${label}: não volta depois do formulário`);
     // Revisão da integração: fechado o formulário, o foco volta à página (título de "Esperando você" ou marca do topo), nunca
     // ao corpo da página.
     const focus=await page.evaluate(()=>({id:document.activeElement?.id||document.activeElement?.tagName,inside:!!document.activeElement?.closest('dialog')}));
     check(focus.id!=='BODY'&&!focus.inside,`${label}: foco depois do formulário em ${JSON.stringify(focus)}`);
     await made.close();
    });
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
   /* 4. Uma tela cheia por vez: a meta batida aberta primeiro; esta espera. */
   {
    const label=`${engine} ordem`,errors=[];
    await withServer(async(server,sim)=>{
     sim.hideMissed=true;
     const {made,page}=await newPage(browser,SIZES[1],'claro',server,sim,errors);
     check(!(await isOpen(page)),`${label}: nada antes`);
     await page.evaluate(()=>showMonthCelebration({kind:'month',month:state.month,target_cents:100000,received_cents:100000,previous_target_cents:null,again:false}));
     sim.hideMissed=false;
     // Sem redesenhar o painel (o desenho fecharia a meta batida de mentira, que não bate com os números de fevereiro).
     await page.evaluate(async()=>{const next=await fetch('/api/state').then(r=>r.json());state={...state,...next};ReiScreens.check(state);});await page.waitForTimeout(300);
     const during=await page.evaluate(()=>({open:[...document.querySelectorAll('dialog[open]')].map(d=>d.id),showing:ReiScreens.isShowing()}));
     check(during.open.length===1&&during.open[0]==='celebration-dialog'&&during.showing===true,`${label}: só a meta batida, a do mês espera ${JSON.stringify(during)}`);
     await page.locator('#skip-celebration').click();
     await until(page,()=>!!document.getElementById('rei-missed-dialog')?.open,null,5000).catch(()=>{});
     const after=await page.evaluate(()=>[...document.querySelectorAll('dialog[open]')].map(d=>d.id));
     check(after.length===1&&after[0]==='rei-missed-dialog',`${label}: depois, a do mês ${JSON.stringify(after)}`);
     await page.locator('#rei-missed-keep').click();await page.waitForTimeout(300);
     check(!(await page.evaluate(()=>ReiScreens.isShowing())),`${label}: nada mais esperando`);
     await made.close();
    });
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
   /* 5. Movimento reduzido: do sistema (computador) e do ajuste (celular). */
   for(const [how,size,extra]of [['sistema',SIZES[1],{context:{reducedMotion:'reduce'}}],['ajuste',SIZES[0],{motionSetting:true}]]){
    const label=`${engine} movimento reduzido ${how}`,errors=[];
    await withServer(async(server,sim)=>{
     const {made,page}=await newPage(browser,size,'claro',server,sim,errors,extra);
     await until(page,()=>!!document.getElementById('rei-missed-dialog')?.open,null,15000);
     const info=await screenInfo(page);
     check(info.animation==='none'&&info.running===0,`${label}: sem animação (${info.animation}, ${info.running})`);
     check(info.reds.length===0&&info.parts['rei-missed-value'].text==='R$ 1.200,00',`${label}: mesma tela`);
     await made.close();
    });
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
   /* 6. Lembretes do Rei nos Ajustes. */
   for(const size of SIZES){
    const label=`${engine} ${size.width} lembretes`,errors=[];
    await withServer(async(server,sim)=>{
     const {made,page}=await newPage(browser,size,size.mobile?'escuro':'claro',server,sim,errors);
     await until(page,()=>!!document.getElementById('rei-missed-dialog')?.open,null,15000);await page.locator('#rei-missed-keep').click();
     await page.evaluate(()=>showView('settings'));await page.waitForTimeout(200);
     const read=()=>page.evaluate(()=>{const box=document.getElementById('rei-reminders');return {shown:!!box&&__rei.visible(box),inSettings:!!box?.closest('.experience-settings'),legend:box?.querySelector('legend')?.textContent,
      options:[...(box?.querySelectorAll('.rei-reminder-option')||[])].map(o=>({value:o.querySelector('input').value,label:o.querySelector('.rei-reminder-label').textContent,checked:o.querySelector('input').checked,h:Math.round(o.getBoundingClientRect().height),contrast:__rei.textContrast(o.querySelector('.rei-reminder-label'))})),
      status:document.getElementById('rei-reminders-status')?.textContent,value:state.rei&&state.rei.reminders,scroll:document.documentElement.scrollWidth<=innerWidth+1};});
     let r=await read();
     if(process.env.REI_MES_CAPTURAS){await page.locator('.experience-settings').scrollIntoViewIfNeeded();await page.locator('.experience-settings').screenshot({path:path.join(process.env.REI_MES_CAPTURAS,`${engine}-${size.width}-lembretes.png`)});}
     check(r.shown&&r.inSettings&&r.legend==='Lembretes do Rei',`${label}: seção nos Ajustes ${JSON.stringify(r)}`);
     check(JSON.stringify(r.options.map(o=>[o.value,o.label]))===JSON.stringify([['all','Todos'],['off','Sem lembretes']])&&r.options[0].checked,`${label}: opções ${JSON.stringify(r.options)}`);
     check(r.options.every(o=>o.h>=44&&o.contrast>=4.5)&&r.scroll,`${label}: alvos de 44 px, contraste e sem rolagem lateral`);
     await page.locator('#rei-reminders-off').check();
     await until(page,()=>state.rei&&state.rei.reminders==='off',null,5000).catch(()=>{});
     r=await read();
     check(sim.reminderPosts.length===1&&sim.reminderPosts[0].reminders==='off'&&!!sim.reminderPosts[0].request_key,`${label}: gravou ${JSON.stringify(sim.reminderPosts)}`);
     check(r.value==='off'&&r.options[1].checked&&r.status==='Lembretes do Rei atualizados.',`${label}: estado e tela ${JSON.stringify(r)}`);
     sim.failReminders=true;
     await page.locator('#rei-reminders-all').click();// a falha volta a opção na hora: click, não check
     await until(page,()=>document.getElementById('rei-reminders-status').textContent.startsWith('Não foi possível'),null,5000).catch(()=>{});
     r=await read();
     check(r.options[1].checked&&!r.options[0].checked&&r.value==='off'&&/^Não foi possível salvar/.test(r.status),`${label}: falha volta para a anterior ${JSON.stringify(r)}`);
     sim.failReminders=false;
     await page.reload();await ready(page);await page.evaluate(()=>showView('settings'));
     r=await read();check(r.options[1].checked,`${label}: continua no reload`);
     const second=await newPage(browser,size,'claro',server,sim,errors);await second.page.evaluate(()=>showView('settings'));
     const other=await second.page.evaluate(()=>document.getElementById('rei-reminders-off')?.checked);
     check(other===true,`${label}: continua no segundo aparelho`);
     await second.made.close();
     // Teclado (revisão da integração): a seta muda e salva, e o foco continua no grupo, no rádio marcado.
     await page.locator('#rei-reminders-off').focus();
     const keys=[];
     for(const [key,want]of [['ArrowUp','all'],['ArrowDown','off']]){
      await page.keyboard.press(key);
      await until(page,w=>state.rei&&state.rei.reminders===w&&!document.querySelector('#rei-reminders input:disabled'),want,5000).catch(()=>{});
      await page.waitForTimeout(100);
      keys.push(await page.evaluate(()=>({focus:document.activeElement?.id||document.activeElement?.tagName,checked:document.querySelector('#rei-reminders input:checked')?.value,saved:state.rei&&state.rei.reminders})));
     }
     check(keys[0].focus==='rei-reminders-all'&&keys[0].saved==='all'&&keys[1].focus==='rei-reminders-off'&&keys[1].saved==='off',`${label}: foco no rádio marcado depois de salvar pelo teclado ${JSON.stringify(keys)}`);
     await made.close();
    });
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
   /* 7. Tempo real entre aparelhos (revisão da integração): a tela fechada num aparelho fecha no outro pela consulta, sem pedir
    * a marca de novo; o lembrete trocado num aparelho aparece marcado no outro. */
   {
    const label=`${engine} dois aparelhos`,errors=[];
    await withServer(async(server,sim)=>{
     const a=await newPage(browser,SIZES[0],'claro',server,sim,errors),b=await newPage(browser,SIZES[1],'claro',server,sim,errors);
     for(const x of [a,b])await until(x.page,()=>!!document.getElementById('rei-missed-dialog')?.open,null,15000);
     await a.page.locator('#rei-missed-keep').click();
     await until(a.page,()=>localStorage.getItem('meta-ui:rei-missed-pending')===null,null,5000).catch(()=>{});
     await b.page.evaluate(()=>ReiSync.poll());
     await until(b.page,()=>!document.getElementById('rei-missed-dialog').open,null,5000).catch(()=>{});
     const closed=await b.page.evaluate(()=>({open:!!document.getElementById('rei-missed-dialog')?.open,missed:state.rei&&state.rei.due&&state.rei.due.missed_month}));
     check(!closed.open&&closed.missed===null,`${label}: a tela fecha no outro aparelho ${JSON.stringify(closed)}`);
     check(sim.seen.length===1,`${label}: a marca foi pedida uma vez só ${JSON.stringify(sim.seen)}`);
     for(const x of [a,b])await x.page.evaluate(()=>showView('settings'));
     await a.page.locator('#rei-reminders-off').check();
     await until(a.page,()=>state.rei&&state.rei.reminders==='off',null,5000).catch(()=>{});
     await b.page.evaluate(()=>ReiSync.poll());
     await until(b.page,()=>state.rei&&state.rei.reminders==='off',null,5000).catch(()=>{});
     await b.page.waitForTimeout(200);
     const radio=await b.page.evaluate(()=>({state:state.rei&&state.rei.reminders,checked:document.querySelector('#rei-reminders input:checked')?.value}));
     check(radio.state==='off'&&radio.checked==='off',`${label}: o lembrete acompanha o outro aparelho ${JSON.stringify(radio)}`);
     await a.made.close();await b.made.close();
    });
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
   /* 8. Segunda revisão: o mês passa a não batido no meio do uso (outro aparelho cancelou um recebido, ou um cancelamento pelo
    * chat). Com o chat aberto e alguém digitando, a tela não abre: o foco e o texto ficam e nenhuma marca é pedida. Ela abre uma
    * vez no próximo carregamento. */
   {
    const label=`${engine} meio do uso`,errors=[];
    await withServer(async(server,sim)=>{
     sim.hideMissed=true;// no carregamento, janeiro ainda aparece como batido
     const {made,page}=await newPage(browser,SIZES[1],'claro',server,sim,errors);
     check(!(await isOpen(page)),`${label}: nada no carregamento`);
     await page.evaluate(()=>{if(!assistantOpen)toggleAssistant(true);});await page.waitForTimeout(300);
     await page.locator('#message-input').click();await page.keyboard.type('recebi 50 da Clín');
     sim.hideMissed=false;
     await page.evaluate(()=>refresh('poll'));await page.waitForTimeout(600);
     const mid=await page.evaluate(()=>({missed:state.rei&&state.rei.due&&state.rei.due.missed_month&&state.rei.due.missed_month.month,open:!!document.getElementById('rei-missed-dialog')?.open,focus:document.activeElement?.id}));
     check(mid.missed==='2027-01'&&!mid.open&&mid.focus==='message-input',`${label}: a tela não abre no meio do uso ${JSON.stringify(mid)}`);
     await page.keyboard.type('ica Sol');
     const typed=await page.evaluate(()=>document.getElementById('message-input').value);
     check(typed==='recebi 50 da Clínica Sol',`${label}: o texto continua inteiro (${typed})`);
     const marks=()=>sim.seen.filter(x=>x.kind==='missed_month');// a abertura do chat pede a marca do bom dia, que não conta aqui
     check(marks().length===0,`${label}: nenhuma marca do mês pedida ${JSON.stringify(sim.seen)}`);
     await page.evaluate(()=>{document.getElementById('message-input').value='';});
     await page.reload();await ready(page);
     await until(page,()=>!!document.getElementById('rei-missed-dialog')?.open,null,15000).catch(()=>{});
     const reopened=await isOpen(page);
     check(reopened,`${label}: abre no próximo carregamento`);
     if(reopened){await page.locator('#rei-missed-keep').click();await page.waitForTimeout(300);}
     check(marks().length===1,`${label}: marca do mês pedida uma vez ${JSON.stringify(sim.seen)}`);
     await made.close();
    });
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
  }finally{await browser.close();}
 }
 fs.rmSync(base,{recursive:true,force:true});
 finish('rei-mes-nao-batido',{modo:mode,casos:summary});
})().catch(error=>{console.error(error);process.exit(1);});
