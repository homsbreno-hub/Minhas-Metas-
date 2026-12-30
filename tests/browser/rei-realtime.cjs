/* Rei 2 (3.15.0), fatia S5: o painel acompanha em tempo real o que acontece em outra aba ou outro aparelho. Com o servidor de
 * verdade (relógio fixo, base temporária, agente por regras, só dados fictícios):
 *  - duas abas no mesmo navegador: "Recebi" na aba A aparece na aba B em menos de 2 s, pelo aviso entre abas (BroadcastChannel);
 *  - outro navegador (sem aviso entre abas): aparece em menos de 10 s, só pela consulta de versão (/api/version a cada 8 s);
 *  - a aba que só acompanha não mostra frase de recebimento, reação nem comemoração (nem confete): a tela da meta do mês abre
 *    só na aba que confirmou;
 *  - um diálogo aberto na aba B continua aberto, com o que foi digitado, e os números da página mudam por trás dele;
 *  - P12: a resposta de /api/chat com state entra pela fila, sem uma releitura a mais (servidor sem state: uma releitura);
 *  - virada do dia com a página aberta: a data muda sem recarregar, a abertura do novo dia é pedida e ReiScreens.check roda.
 * Servidor sem /api/version (antes da integração da S2): a consulta é emulada pelo teste (hash de GET /api/state) e o resultado
 * diz "versao": "emulada"; rei-sync.js e rei-screens.js fora de allowed_files também são servidos pelo teste. Depois da
 * integração, tudo vem do servidor e o resultado diz "versao": "servidor".
 * WebKit e Chrome, computador de 1440 px e celular de 390 px (aviso entre abas), tema claro.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei-realtime.cjs
 */
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {root,ENGINES,SIZES,launch,context,until,loaded,startRealServer,checker}=require('./rei-common.cjs');
const CLOCK='2026-12-20T10:00',MIDNIGHT='2026-12-29T23:59:50';

/* Arquivos do cliente que o servidor ainda não serve (404) vêm do disco; /api/version ausente é emulada a partir de /api/state. */
async function bridge(made,origin,modes){
 for(const name of ['rei-sync.js','rei-screens.js'])await made.route(origin+'/'+name,async route=>{
  const response=await route.fetch();
  if(response.status()!==404)return route.fulfill({response});
  modes.files=true;return route.fulfill({status:200,contentType:'text/javascript; charset=utf-8',body:fs.readFileSync(path.join(root,'static',name),'utf8')});
 });
 await made.route(origin+'/api/version',async route=>{
  const response=await route.fetch();
  if(response.status()!==404){modes.version=modes.version||'servidor';return route.fulfill({response});}
  modes.version='emulada';
  const full=await route.fetch({url:origin+'/api/state',method:'GET'});
  const version='v1:'+crypto.createHash('sha256').update(await full.text()).digest('hex').slice(0,16);
  return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({version,generated_at:new Date().toISOString()})});
 });
}
function watch(page,label,errors){
 page.on('pageerror',e=>errors.push(label+': '+e.message));
 page.on('console',m=>{if(m.type()==='error'&&m.text()!=='Viewport argument key "interactive-widget" not recognized and ignored.')errors.push(label+': '+m.text());});
}
async function seed(page){
 await page.evaluate(async()=>{
  const key=()=>crypto.randomUUID();
  await api('/api/monthly-goal',{action:'create',month:'2026-12',amount:'8.000,00',request_key:key()});
  const add=async(kind,amount,date,source)=>{const {id}=await api('/api/propose',{kind,source,amounts:[amount],date,label:'Plantão fictício',income_category:'freelance',request_key:key()});await api('/api/apply',{id,revision:0});};
  await add('payment','7.000,00','2026-12-05','Clínica Sol');
  await add('pending','1.000,00','2026-12-18','Hospital Exemplo');
  await refresh();
 });
}
const received=page=>page.evaluate(()=>state&&state.monthly_received_cents);
async function quiet(page){await page.evaluate(()=>{document.querySelector('#opening-teaser')?.remove();if(typeof assistantOpen!=='undefined'&&assistantOpen)toggleAssistant(false,false);});}
async function timeUntil(page,predicate,arg,timeout){const start=Date.now();await until(page,predicate,arg,timeout);return Date.now()-start;}

(async()=>{
 const {check,finish}=checker();
 const summary={};
 for(const engine of ENGINES){
  const browser=await launch(engine);
  try{
   for(const size of SIZES){
    const label=`${engine} ${size.width}`,errors=[],modes={};
    const server=await startRealServer(CLOCK);
    try{
     const shared=await context(browser,size,'claro'),other=await context(browser,size,'claro');
     for(const made of [shared,other]){await made.clock.install({time:new Date(CLOCK+':00-03:00')});await made.clock.resume();await bridge(made,server.origin,modes);}
     const a=await shared.newPage(),vendor=[];watch(a,'A',errors);
     await a.goto(server.origin+'/');await loaded(a);
     await until(a,()=>typeof dayOpeningDate!=='undefined'&&dayOpeningDate!==null&&!dayOpeningBusy);
     await seed(a);await quiet(a);
     const b=await shared.newPage();watch(b,'B',errors);b.on('request',r=>{if(r.url().includes('canvas-confetti'))vendor.push(r.url());});
     await b.goto(server.origin+'/');await loaded(b);await until(b,()=>!dayOpeningBusy);await quiet(b);
     const c=size.mobile?null:await other.newPage();
     if(c){watch(c,'C',errors);c.on('request',r=>{if(r.url().includes('canvas-confetti'))vendor.push(r.url());});await c.goto(server.origin+'/');await loaded(c);await until(c,()=>!dayOpeningBusy);await quiet(c);}
     check(await page_ok(a)&&await page_ok(b),`${label}: ReiSync carregado nas abas`);
     check(await received(b)===700000,`${label}: base em B ${await received(b)}`);
     // B: diálogo de lançamento aberto, com algo digitado.
     await b.evaluate(()=>{openJob();document.getElementById('job-label').value='Texto em edição';});
     const phraseBefore=await b.evaluate(()=>document.getElementById('context-phrase').textContent);
     // A: "Recebi" em "Esperando você" bate a meta do mês.
     await a.evaluate(()=>showView('confirmations'));
     const button=a.locator('#due-section button',{hasText:'Recebi R$'}).first();await button.scrollIntoViewIfNeeded();
     await button.click();
     const viaBroadcast=await timeUntil(b,()=>state.monthly_received_cents===800000,null,5000).catch(()=>Infinity);
     check(viaBroadcast<2000,`${label}: B mostrou o recebimento em ${viaBroadcast} ms pelo aviso entre abas`);
     await until(a,()=>document.getElementById('celebration-dialog').open,null,10000).catch(()=>{});
     check(await a.evaluate(()=>document.getElementById('celebration-dialog').open&&celebrationState?.kind==='month'),`${label}: a aba que confirmou comemora`);
     await b.waitForTimeout(800);
     const passive=await b.evaluate(()=>({dialog:document.getElementById('job-dialog').open,typed:document.getElementById('job-label').value,
      celebration:document.getElementById('celebration-dialog').open,canvas:!!document.getElementById('celebration-confetti'),receipt:receiptDay===state.date,
      cash:document.getElementById('month-cash').dataset.cents,phrase:document.getElementById('context-phrase').textContent,toast:document.getElementById('toast').hidden?'':document.getElementById('toast').textContent}));
     check(passive.dialog&&passive.typed==='Texto em edição',`${label}: o diálogo de B continua aberto com o texto ${JSON.stringify(passive)}`);
     check(passive.cash==='800000',`${label}: os números de B mudaram por trás do diálogo (${passive.cash})`);
     check(!passive.celebration&&!passive.canvas,`${label}: B não comemora (tela ${passive.celebration}, confete ${passive.canvas})`);
     check(!passive.receipt,`${label}: B não mostra frase de recebimento (${passive.phrase} / antes: ${phraseBefore})`);
     check(!/confirmado/.test(passive.toast),`${label}: B não mostra o aviso do recebimento (${passive.toast})`);
     if(c){
      const viaPoll=await timeUntil(c,()=>state.monthly_received_cents===800000,null,15000).catch(()=>Infinity);
      check(viaPoll<10000,`${label}: outro navegador mostrou o recebimento em ${viaPoll} ms só pela consulta`);
      const cp=await c.evaluate(()=>({celebration:document.getElementById('celebration-dialog').open,receipt:receiptDay===state.date,live:ReiSync.versionLive()}));
      check(!cp.celebration&&!cp.receipt&&cp.live,`${label}: o outro navegador só acompanha ${JSON.stringify(cp)}`);
      summary[label+' consulta']=viaPoll;
     }
     check(vendor.length===0,`${label}: as abas que acompanham não pedem o confete ${JSON.stringify(vendor)}`);
     summary[label]={aviso_entre_abas_ms:viaBroadcast};
     // P12: resposta do chat.
     await a.evaluate(()=>{if(document.getElementById('celebration-dialog').open)closeCelebration();});
     const requests=[];const onRequest=r=>{if(/\/api\/(state|chat)$/.test(new URL(r.url()).pathname))requests.push(r.method()+' '+new URL(r.url()).pathname);};a.on('request',onRequest);
     let chatAnswer=null;const onResponse=async r=>{if(r.url().endsWith('/api/chat'))chatAnswer=await r.json().catch(()=>null);};a.on('response',onResponse);
     const messagesBefore=await b.evaluate(()=>state.messages.length);
     await a.evaluate(()=>sendChat('oi'));
     a.off('request',onRequest);a.off('response',onResponse);
     const withState=!!(chatAnswer&&chatAnswer.state);
     check(withState?requests.join()==='POST /api/chat':requests.join()==='POST /api/chat,GET /api/state',`${label}: P12 ${withState?'com':'sem'} state: ${requests.join()}`);
     summary[label].p12=withState?'state na resposta':'releitura';
     const chatToB=await timeUntil(b,n=>state.messages.length>n,messagesBefore,5000).catch(()=>Infinity);
     check(chatToB<2000,`${label}: a conversa nova chegou em B em ${chatToB} ms`);
     await shared.close();await other.close();
    }finally{server.close();}
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
    summary[label].versao=modes.version||'sem consulta';summary[label].arquivos=modes.files?'servidos pelo teste':'servidor';
   }
   // Virada do dia com a página aberta (relógio fixo do servidor e do navegador).
   {
    const label=`${engine} meia-noite`,errors=[],modes={};
    const server=await startRealServer(MIDNIGHT);
    try{
     const made=await context(browser,SIZES[1],'claro');await made.clock.install({time:new Date(MIDNIGHT+'-03:00')});await made.clock.resume();await bridge(made,server.origin,modes);
     const page=await made.newPage();watch(page,'meia-noite',errors);
     const opens=[];page.on('request',r=>{if(r.url().endsWith('/api/day-open'))opens.push(Date.now());});
     await page.goto(server.origin+'/');await loaded(page);await until(page,()=>!dayOpeningBusy&&dayOpeningDate==='2026-12-29');
     const wrapped=await page.evaluate(()=>{window.__checks=[];try{const original=ReiScreens.check;ReiScreens.check=s=>{window.__checks.push(s.date);return original(s);};return ReiScreens.check!==original;}catch{return false;}});
     const before=opens.length;
     const turned=await timeUntil(page,()=>state.date==='2026-12-30',null,30000).catch(()=>Infinity);
     check(turned<30000,`${label}: a data virou sem recarregar (${turned} ms)`);
     await until(page,()=>dayOpeningDate==='2026-12-30',null,10000).catch(()=>{});
     check(opens.length>before&&await page.evaluate(()=>dayOpeningDate)==='2026-12-30',`${label}: a abertura do novo dia foi pedida (${opens.length-before})`);
     if(wrapped)check((await page.evaluate(()=>window.__checks)).includes('2026-12-30'),`${label}: ReiScreens.check com o novo dia`);
     await made.close();
     summary[label]={virada_ms:turned,versao:modes.version||'sem consulta',telas:wrapped?'conferidas':'ReiScreens congelado'};
    }finally{server.close();}
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
  }finally{await browser.close();}
 }
 finish('rei-realtime',{resumo:summary});
})().catch(error=>{console.error(error);process.exit(1);});

async function page_ok(page){return page.evaluate(()=>typeof ReiSync!=='undefined'&&typeof ReiSync.apply==='function');}
