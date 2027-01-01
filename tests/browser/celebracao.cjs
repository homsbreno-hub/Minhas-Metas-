/* #88, bloco B (3.14.0): tela cheia de meta do mês batida e confetes. Com o servidor de verdade (relógio fixo em 20/12/2026,
 * base temporária, agente por regras, só dados fictícios):
 *  - meta do mês de R$ 8.000,00, R$ 7.000,00 já recebidos e R$ 1.000,00 a receber; "Recebi" em "Esperando você" (ou o cartão
 *    do chat) bate a meta do mês e, no mesmo recebimento, o marco de 25% da meta geral (R$ 30.000,00): abre UMA tela, a do mês;
 *  - a tela mostra primeiro o recebido e a meta (números do servidor), depois a frase e [Manter meta] [Subir meta] (Rei 3, C9; antes [Continuar]); fica aberta sem tempo;
 *  - confete: o canvas-confetti de static/vendor/ só é pedido e pinta sem movimento reduzido; com movimento reduzido (do
 *    sistema ou do ajuste "Reduzir animações"), nem a biblioteca nem o canvas;
 *  - foco no [Manter meta] ao abrir, Tab não sai da tela, Esc ou [Manter meta] fecha e o foco volta para a página (campo do chat
 *    ou título de "Esperando você"), nunca para outro botão de ação; o marco geral não abre depois;
 *  - contraste de 4,5:1 ou mais em todos os textos da tela; sem rolagem lateral; recarregar não comemora de novo;
 *  - previsto (lançar um a receber que passaria a meta somado ao recebido) não abre nada.
 *  - o aviso com "Desfazer" nunca cobre a frase, os números nem os botões; em 320x568 (revisão da 3.14.0), tocar em
 *    [Manter meta] fecha a tela sem desfazer o recebimento. O [Subir meta] é conferido em rei3-meta-batida.cjs.
 * WebKit e Chrome, celular de 390 px e computador de 1440 px, temas claro e escuro, e o celular pequeno de 320x568. Capturas em CELEBRACAO_CAPTURAS (padrão:
 * pasta temporária), para conferir a olho.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/celebracao.cjs
 */
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {ENGINES,SIZES,THEMES,launch,context,until,loaded,startRealServer,checker}=require('./rei-common.cjs');
const CLOCK=process.env.BROWSER_CLOCK||'2026-12-20T10:00';
const SHOTS=process.env.CELEBRACAO_CAPTURAS||fs.mkdtempSync(path.join(os.tmpdir(),'metas-celebracao-'));

async function seed(page,{forecast=false}={}){
 await page.evaluate(async({forecast})=>{
  const key=()=>crypto.randomUUID();
  await api('/api/monthly-goal',{action:'create',month:'2026-12',amount:'8.000,00',request_key:key()});
  const add=async(kind,amount,date,source)=>{const {id}=await api('/api/propose',{kind,source,amounts:[amount],date,label:'Plantão fictício',income_category:'freelance',request_key:key()});await api('/api/apply',{id,revision:0});};
  await add('payment','7.000,00','2026-12-05','Clínica Sol');
  await add(forecast?'scheduled':'pending','1.000,00',forecast?'2026-12-28':'2026-12-18','Hospital Exemplo');
  await refresh();
 },{forecast});
 await page.waitForTimeout(200);
}

const dialogInfo=page=>page.evaluate(()=>{
 const d=document.getElementById('celebration-dialog'),open=[...document.querySelectorAll('dialog[open]')].map(x=>x.id);
 const box=id=>{const e=document.getElementById(id);const r=e.getBoundingClientRect();return {top:Math.round(r.top),bottom:Math.round(r.bottom),shown:__rei.visible(e),text:e.textContent,contrast:__rei.textContrast(e),font:getComputedStyle(e).fontSize};};
 const parts=['celebration-month-eyebrow','celebration-month-label','celebration-month-value','celebration-month-target','celebration-month-phrase','skip-celebration'];
 return {open,kind:typeof celebrationState!=='undefined'&&celebrationState?celebrationState.kind:null,month:d.classList.contains('month-celebration'),
  parts:Object.fromEntries(parts.map(id=>[id,box(id)])),generalHidden:['celebration-title','celebration-value','celebration-description'].every(id=>document.getElementById(id).hidden),
  saveHidden:document.getElementById('save-achievement').hidden,focus:document.activeElement?.id||document.activeElement?.tagName,
  scroll:{width:d.scrollWidth,client:d.clientWidth},label:d.getAttribute('aria-labelledby'),rect:{w:Math.round(d.getBoundingClientRect().width),h:Math.round(d.getBoundingClientRect().height)},
  canvas:!!document.getElementById('celebration-confetti')};
});

// O aviso (com "Desfazer") não pode cobrir nada da tela do mês: nenhuma interseção com os textos e os botões, e cada ponto
// de [Manter meta] cai nele mesmo (elementFromPoint), não no aviso.
const noticeClear=page=>page.evaluate(()=>{
 const t=document.getElementById('toast'),shown=t&&!t.hidden&&t.getClientRects().length>0,r=shown?t.getBoundingClientRect():null;
 const ids=['celebration-month-eyebrow','celebration-month-label','celebration-month-value','celebration-month-target','celebration-month-phrase','skip-celebration','celebration-raise'];
 const hit=id=>{const b=document.getElementById(id).getBoundingClientRect();return r&&r.left<b.right&&b.left<r.right&&r.top<b.bottom&&b.top<r.bottom;};
 const skip=document.getElementById('skip-celebration'),b=skip.getBoundingClientRect(),points=[];
 for(const fx of [.1,.5,.9])for(const fy of [.25,.75]){const x=b.left+b.width*fx,y=b.top+b.height*fy;if(y>0&&y<innerHeight){const e=document.elementFromPoint(x,y);points.push(e===skip||skip.contains(e)?'ok':(e&&(e.id||e.className))||'nada');}}
 return {shown,inDialog:!!t?.closest('#celebration-dialog'),covered:ids.filter(hit),points};
});

// Pixels pintados no canvas do confete (amostra em grade): o confete aparece de verdade.
const painted=page=>page.evaluate(()=>{const c=document.getElementById('celebration-confetti');if(!c||!c.width)return 0;const ctx=c.getContext('2d'),data=ctx.getImageData(0,0,c.width,c.height).data;let n=0;for(let i=3;i<data.length;i+=4*7)if(data[i])n++;return n;});

(async()=>{
 const {check,finish}=checker();
 const summary={};
 for(const engine of ENGINES){
  const browser=await launch(engine);
  try{
   for(const size of SIZES)for(const theme of THEMES)for(const motion of ['no-preference','reduce','ajuste']){
    if(motion!=='no-preference'&&theme==='escuro')continue;
    if(motion==='ajuste'&&size.mobile)continue;
    const label=`${engine} ${size.width} ${theme} ${motion}`;
    const viaChat=(size.mobile&&theme==='escuro')||(!size.mobile&&motion==='reduce');
    const server=await startRealServer(CLOCK);
    try{
     const made=await context(browser,size,theme,{reducedMotion:motion==='reduce'?'reduce':'no-preference'});
     if(motion==='ajuste')await made.addInitScript(()=>localStorage.setItem('meta-ui:motion','reduced'));
     await made.clock.install({time:new Date(CLOCK+':00-03:00')});await made.clock.resume();
     const page=await made.newPage(),errors=[],vendor=[];let shooting=false;
     page.on('pageerror',e=>errors.push(e.message));// A captura do Playwright no WebKit injeta um estilo e a CSP do painel o recusa: esse aviso é da ferramenta, não da página.
     // O WebKit do Linux (CI) avisa no console que não conhece "interactive-widget" do viewport publicado desde antes da 3.10 e o ignora: aviso do motor, não erro da página.
     page.on('console',m=>{if(m.type()==='error'&&!(engine==='webkit'&&shooting&&/^Refused to apply a stylesheet/.test(m.text()))&&!(engine==='webkit'&&m.text()==='Viewport argument key "interactive-widget" not recognized and ignored.'))errors.push(m.text());});
     page.on('request',r=>{if(r.url().includes('canvas-confetti'))vendor.push(r.url());});
     const answers=[];page.on('response',async r=>{if(/\/api\/(apply|action)$/.test(r.url()))answers.push(await r.json().catch(()=>null));});
     await page.goto(server.origin+'/');await loaded(page);
     await until(page,()=>typeof dayOpeningDate!=='undefined'&&dayOpeningDate!==null&&!dayOpeningBusy);
     await seed(page);
     check(!(await page.locator('#celebration-dialog').isVisible()),`${label}: nada abre antes do recebimento`);
     const st=await page.evaluate(()=>({r:state.monthly_received_cents,t:state.monthly_target_cents,p:state.monthly_pending_cents,g:state.received_cents,goal:state.goal_cents}));
     check(st.r===700000&&st.t===800000&&st.p===100000&&st.goal===3000000,`${label}: base ${JSON.stringify(st)}`);
     if(viaChat){
      // Cartão do chat: a proposta aparece na conversa com "Confirmar".
      await page.evaluate(async()=>{await api('/api/propose',{kind:'receive',entry_id:state.ledger.find(r=>r.source==='Hospital Exemplo').id,date:'2026-12-20',request_key:crypto.randomUUID()});await refresh();});
      await page.evaluate(()=>{document.querySelector('#opening-teaser')?.remove();toggleAssistant(true,false);});
      await until(page,()=>assistantOpen===true);
      const confirm=page.locator('#messages button',{hasText:/^Confirmar/}).last();
      await confirm.scrollIntoViewIfNeeded();await confirm.click();
     }else{
      await page.evaluate(()=>{if(typeof assistantOpen!=='undefined'&&assistantOpen)toggleAssistant(false,false);document.querySelector('#opening-teaser')?.remove();showView('confirmations');});
      const receive=page.locator('#due-section button',{hasText:'Recebi R$'}).first();
      await receive.scrollIntoViewIfNeeded();await receive.click();
     }
     await until(page,()=>document.getElementById('celebration-dialog').open,null,20000);
     const reduced=motion!=='no-preference';
     if(!reduced)await page.waitForTimeout(700);
     const pixels=reduced?0:await painted(page);
     const info=await dialogInfo(page);
     const notice=await noticeClear(page);
     check((!notice.shown||notice.inDialog)&&notice.covered.length===0&&notice.points.every(x=>x==='ok'),`${label}: o aviso não cobre a tela ${JSON.stringify(notice)}`);
     if(!viaChat){
      // Aviso do "Recebi" com o recebido do mês na meta: "Meta de dezembro batida.", não "Faltam R$ 0,00 para fechar dezembro.".
      const toast=(await page.evaluate(()=>document.querySelector('#toast span')?.textContent||'')).replace(/\s/g,' ');
      check(toast==='R$ 1.000,00 confirmado. Meta de dezembro batida.',`${label}: aviso "${toast}"`);
     }
     summary[label]={via:viaChat?'chat':'Esperando você',frase:info.parts['celebration-month-phrase'].text,pixels};
     const celebrate=answers.find(a=>a&&a.celebrate)?.celebrate;
     check(celebrate&&celebrate.received_cents===800000&&celebrate.target_cents===800000,`${label}: resposta do servidor ${JSON.stringify(celebrate)}`);
     check(info.open.length===1&&info.open[0]==='celebration-dialog'&&info.kind==='month'&&info.month,`${label}: uma única tela, a do mês ${JSON.stringify(info.open)} ${info.kind}`);
     check(info.generalHidden&&info.saveHidden,`${label}: só a parte da meta do mês aparece`);
     const p=info.parts;
     check(p['celebration-month-value'].text.replace(/\s/g,' ')==='R$ 8.000,00',`${label}: recebido ${p['celebration-month-value'].text}`);
     check(/^Meta de dezembro: R\$\s8\.000,00, batida com dinheiro recebido\.$/.test(p['celebration-month-target'].text),`${label}: meta ${p['celebration-month-target'].text}`);
     check(p['celebration-month-label'].text==='Recebido em dezembro'&&p['celebration-month-eyebrow'].text==='META DO MÊS BATIDA',`${label}: rótulos`);
     check(p['skip-celebration'].text==='Manter meta',`${label}: botão ${p['skip-celebration'].text}`);
     check(p['celebration-month-phrase'].text.length>5&&!/undefined|\{/.test(p['celebration-month-phrase'].text),`${label}: frase ${p['celebration-month-phrase'].text}`);
     // Ordem: o que a pessoa fez (recebido e meta) antes da frase, e a frase antes do botão.
     check(p['celebration-month-label'].top<p['celebration-month-value'].top&&p['celebration-month-value'].bottom<=p['celebration-month-target'].top+2&&p['celebration-month-target'].bottom<=p['celebration-month-phrase'].top+2&&p['celebration-month-phrase'].bottom<=p['skip-celebration'].top+2,`${label}: ordem ${JSON.stringify(Object.fromEntries(Object.entries(p).map(([k,v])=>[k,v.top])))}`);
     for(const [id,part]of Object.entries(p))check(part.shown&&part.contrast>=4.5,`${label}: ${id} visível com contraste ${part.contrast}`);
     check(parseFloat(p['celebration-month-phrase'].font)>=24&&parseFloat(p['celebration-month-value'].font)>=40,`${label}: tamanhos ${p['celebration-month-phrase'].font} ${p['celebration-month-value'].font}`);
     check(info.scroll.width<=info.scroll.client+1,`${label}: sem rolagem lateral ${JSON.stringify(info.scroll)}`);
     check(info.rect.w>=size.width-2&&info.rect.h>=size.height-2,`${label}: tela cheia ${JSON.stringify(info.rect)}`);
     check(info.focus==='skip-celebration',`${label}: foco ao abrir em ${info.focus}`);
     check(info.label==='celebration-month-eyebrow celebration-month-phrase',`${label}: nome da tela ${info.label}`);
     if(reduced){
      check(!info.canvas&&vendor.length===0,`${label}: movimento reduzido sem confete (canvas ${info.canvas}, pedidos ${vendor.length})`);
     }else{
      check(info.canvas&&vendor.length===1&&vendor[0].endsWith('/vendor/canvas-confetti-1.9.4.js'),`${label}: confete carregado ${JSON.stringify(vendor)}`);
      check(pixels>50,`${label}: confete pintado (${pixels} pontos)`);
     }
     const shot=path.join(SHOTS,label.replace(/ /g,'-')+'.png');shooting=true;await page.screenshot({path:shot});await page.waitForTimeout(200);shooting=false;summary[label].captura=shot;
     // Fica aberta sem tempo (o marco geral fechava em 2,6 s).
     await page.waitForTimeout(3200);
     check(await page.evaluate(()=>document.getElementById('celebration-dialog').open),`${label}: a tela continua aberta depois de 3 s`);
     // Tab não sai da tela.
     for(let i=0;i<3;i++){await page.keyboard.press('Tab');const where=await page.evaluate(()=>{const a=document.activeElement;return !a||a===document.body||!!a.closest('#celebration-dialog');});check(where,`${label}: Tab ${i+1} saiu da tela`);}
     const undo=motion==='ajuste';
     if(undo){
      // "Desfazer" do aviso, com a tela aberta: o recebido volta para baixo da meta e a tela fecha sozinha.
      await page.locator('#toast .undo-button').click();
     }else if(viaChat)await page.keyboard.press('Escape');else await page.locator('#skip-celebration').click();
     await until(page,()=>!document.getElementById('celebration-dialog').open,null,5000);
     await page.waitForTimeout(300);
     const after=await page.evaluate(()=>({open:[...document.querySelectorAll('dialog[open]')].map(x=>x.id),focus:document.activeElement?.id||document.activeElement?.tagName,
      button:document.activeElement?.tagName==='BUTTON',canvas:!!document.getElementById('celebration-confetti'),month:document.getElementById('celebration-month').hidden,skip:document.getElementById('skip-celebration').textContent,
      seen:localStorage.getItem('meta-ui:milestone:'+state.goal_start+':'+state.deadline+':25')}));
     check(after.open.length===0,`${label}: nada abre depois (marco geral suprimido) ${JSON.stringify(after.open)}`);
     check(['message-input','central-title'].includes(after.focus)&&!after.button,`${label}: foco depois de fechar em ${after.focus}`);
     check(!after.canvas&&after.month&&after.skip==='Voltar às metas',`${label}: tela volta ao normal ${JSON.stringify(after)}`);
     // Desfeito, o marco de 25% da meta geral deixa de valer (regra de sempre de emotion.js) e volta a "não visto".
     check(after.seen===(undo?'unseen':'seen'),`${label}: marco de 25% da meta geral ${after.seen}`);
     if(undo){
      const back=await page.evaluate(()=>state.monthly_received_cents);
      check(back===700000,`${label}: depois de desfazer, o recebido do mês volta a ${back}`);
      // Receber de novo a mesma meta no mesmo mês: o servidor já comemorou (a marca fica), nada abre.
      await page.evaluate(()=>{showView('confirmations');});
      await page.locator('#due-section button',{hasText:'Recebi R$'}).first().click();
      await page.waitForTimeout(800);
      // A tela do mês não abre de novo. O marco de 25% da meta geral, que voltou a valer, abre como sempre abriu (e fecha sozinho).
      const again=await page.evaluate(()=>({r:state.monthly_received_cents,kind:celebrationState?.kind||null,month:!document.getElementById('celebration-month').hidden,answer:null}));
      const lastAnswer=answers.at(-1);
      check(again.r===800000&&again.kind!=='month'&&!again.month&&lastAnswer&&!lastAnswer.celebrate,`${label}: receber de novo depois de desfazer não comemora o mês ${JSON.stringify(again)}`);
      await until(page,()=>!document.getElementById('celebration-dialog').open,null,8000);
     }
     // Outro recebimento no mesmo mês: nada.
     await page.evaluate(async()=>{const {id}=await api('/api/propose',{kind:'payment',source:'Clínica Sol',amounts:['50,00'],date:'2026-12-20',label:'Extra fictício',income_category:'freelance',request_key:crypto.randomUUID()});const r=await api('/api/apply',{id,revision:0});state={...state,...r.state};updateEverywhere();});
     await page.waitForTimeout(500);
     check(!(await page.locator('#celebration-dialog').isVisible()),`${label}: segundo recebimento do mês não comemora`);
     // Recarregar: nada (o servidor só comemora na escrita; nada fica no navegador).
     await page.reload();await until(page,()=>typeof state!=='undefined'&&!!state&&!!document.querySelector('#hero-guaranteed')?.dataset.cents);await page.waitForTimeout(600);
     check(!(await page.evaluate(()=>document.getElementById('celebration-dialog').open)),`${label}: recarregar não comemora de novo`);
     check(errors.length===0,`${label}: erros na página ${errors.join(' | ')}`);
     await made.close();
    }finally{server.close();}
   }
   // Previsto nunca comemora: a meta somada ao a receber, sem recebimento novo.
   const server=await startRealServer(CLOCK);
   try{
    const made=await context(browser,SIZES[0],'claro');await made.clock.install({time:new Date(CLOCK+':00-03:00')});await made.clock.resume();
    const page=await made.newPage();await page.goto(server.origin+'/');await loaded(page);
    await seed(page,{forecast:true});
    await page.evaluate(async()=>{const {id}=await api('/api/propose',{kind:'pending',source:'Clínica Sol',amounts:['2.000,00'],date:'2026-12-21',label:'Previsto fictício',income_category:'freelance',request_key:crypto.randomUUID()});const r=await api('/api/apply',{id,revision:0});state={...state,...r.state};updateEverywhere();});
    await page.waitForTimeout(600);
    const st=await page.evaluate(()=>({r:state.monthly_received_cents,p:state.monthly_pending_cents,open:document.getElementById('celebration-dialog').open}));
    check(st.r===700000&&st.p===300000&&!st.open,`${engine}: previsto não comemora ${JSON.stringify(st)}`);
    await made.close();
   }finally{server.close();}
   // Celular pequeno (320x568), claro e escuro: tocar em [Manter meta] com o aviso visível fecha a tela e não desfaz o recebimento.
   for(const theme of THEMES){
    const label=`${engine} 320 ${theme}`,small=await startRealServer(CLOCK);
    try{
     const made=await context(browser,{width:320,height:568,mobile:true},theme,{reducedMotion:'reduce'});
     await made.clock.install({time:new Date(CLOCK+':00-03:00')});await made.clock.resume();
     const page=await made.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
     await page.goto(small.origin+'/');await loaded(page);
     await until(page,()=>typeof dayOpeningDate!=='undefined'&&dayOpeningDate!==null&&!dayOpeningBusy);
     await seed(page);
     await page.evaluate(()=>{if(typeof assistantOpen!=='undefined'&&assistantOpen)toggleAssistant(false,false);document.querySelector('#opening-teaser')?.remove();showView('confirmations');});
     const receive=page.locator('#due-section button',{hasText:'Recebi R$'}).first();await receive.scrollIntoViewIfNeeded();await receive.tap();
     await until(page,()=>document.getElementById('celebration-dialog').open,null,20000);await page.waitForTimeout(400);
     const notice=await noticeClear(page);
     check(notice.shown&&notice.inDialog&&notice.covered.length===0&&notice.points.length>0&&notice.points.every(x=>x==='ok'),`${label}: o aviso não cobre a tela ${JSON.stringify(notice)}`);
     const shot=path.join(SHOTS,label.replace(/ /g,'-')+'.png');await page.screenshot({path:shot});summary[label]={captura:shot};
     const box=await page.locator('#skip-celebration').boundingBox();
     await page.touchscreen.tap(box.x+20,box.y+box.height/2);
     await until(page,()=>!document.getElementById('celebration-dialog').open,null,5000);await page.waitForTimeout(600);
     const after=await page.evaluate(()=>({r:state.monthly_received_cents,toast:document.getElementById('toast').parentElement===document.body}));
     check(after.r===800000,`${label}: tocar em [Manter meta] não desfaz o recebimento (${after.r})`);
     check(after.toast,`${label}: o aviso volta para a página ao fechar`);
     check(errors.length===0,`${label}: erros na página ${errors.join(' | ')}`);
     await made.close();
    }finally{small.close();}
   }
  }finally{await browser.close();}
 }
 finish('celebracao',{capturas:SHOTS,telas:summary});
})().catch(error=>{console.error(error);process.exit(1);});
