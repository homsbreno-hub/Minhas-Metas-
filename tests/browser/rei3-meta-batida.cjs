/* Rei 3 (S7, C9, 3.16.0): botões do fim da tela da meta do mês batida (static/celebration.js e rei-screens.css).
 * Servidor de verdade (fixed_clock.py, relógio em 20/12/2026, base temporária fictícia): meta de dezembro de R$ 8.000,00,
 * R$ 7.000,00 recebidos e R$ 1.000,00 a receber; o [Recebi] de "Esperando você" bate a meta e a tela abre.
 *
 * Confere:
 *  - a tela traz [Manter meta] (com o foco) e, logo depois, [Subir meta]; o [Continuar] saiu; contraste de 4,5:1, alvos de 48 px,
 *    sem rolagem lateral, Tab não sai da tela e (no Chrome) passa pelos dois;
 *  - [Subir meta]: a tela fecha e o formulário da meta de dezembro abre ("Ajustar meta de dezembro", com o valor atual); nada é
 *    gravado (nenhum POST de meta; monthly_goals igual); Esc fecha o formulário e o foco volta para a página;
 *  - [Manter meta] (clique) e Esc: a tela fecha e nada mais abre;
 *  - depois de fechar, a tela volta ao normal: "Voltar às metas" e [Subir meta] escondido; na tela dos marcos gerais, nunca
 *    aparece [Subir meta].
 * WebKit e Chrome, celular de 390 px e computador de 1440 px, temas claro e escuro.
 * Capturas em REI3_META_CAPTURAS (pasta), se definida.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei3-meta-batida.cjs
 */
const fs=require('node:fs'),path=require('node:path');
const {ENGINES,SIZES,THEMES,launch,context,until,loaded,startRealServer,checker}=require('./rei-common.cjs');
const CLOCK='2026-12-20T10:00';
const SHOTS=process.env.REI3_META_CAPTURAS||null;

async function seed(page){
 await page.evaluate(async()=>{
  const key=()=>crypto.randomUUID();
  await api('/api/monthly-goal',{action:'create',month:'2026-12',amount:'8.000,00',request_key:key()});
  const add=async(kind,amount,date,source)=>{const {id}=await api('/api/propose',{kind,source,amounts:[amount],date,label:'Plantão fictício',income_category:'freelance',request_key:key()});await api('/api/apply',{id,revision:0});};
  await add('payment','7.000,00','2026-12-05','Clínica Sol');
  await add('pending','1.000,00','2026-12-18','Hospital Exemplo');
  await refresh();
 });
 await page.waitForTimeout(200);
}
const info=page=>page.evaluate(()=>{
 const d=document.getElementById('celebration-dialog'),keep=document.getElementById('skip-celebration'),raise=document.getElementById('celebration-raise');
 const box=e=>{if(!e)return null;const r=e.getBoundingClientRect();return {text:e.textContent,shown:__rei.visible(e),hidden:e.hidden,h:Math.round(r.height),top:Math.round(r.top),left:Math.round(r.left),contrast:__rei.textContrast(e)};};
 return {open:[...document.querySelectorAll('dialog[open]')].map(x=>x.id),month:d.classList.contains('month-celebration'),keep:box(keep),raise:box(raise),
  order:!!raise&&keep.nextElementSibling===raise,focus:document.activeElement?.id||document.activeElement?.tagName,scroll:d.scrollWidth<=d.clientWidth+1,
  goals:JSON.stringify(state.monthly_goals),heading:document.getElementById('monthly-goal-heading')?.textContent,amount:document.getElementById('monthly-goal-amount')?.value,
  formMonth:document.getElementById('monthly-goal-month')?.value};
});

(async()=>{
 const {check,finish}=checker();
 for(const engine of ENGINES){
  const browser=await launch(engine);
  try{
   for(const size of SIZES)for(const theme of THEMES){
    // Claro: [Subir meta]. Escuro: [Manter meta] no celular e Esc no computador.
    const how=theme==='claro'?'subir':size.mobile?'manter':'esc';
    const label=`${engine} ${size.width} ${theme} ${how}`,errors=[];let shooting=false;
    const server=await startRealServer(CLOCK);
    try{
     const made=await context(browser,size,theme,{reducedMotion:'reduce'});
     await made.clock.install({time:new Date(CLOCK+':00-03:00')});await made.clock.resume();
     const page=await made.newPage(),posts=[];
     page.on('pageerror',e=>errors.push(e.message));
     page.on('console',m=>{const t=m.text();if(m.type()==='error'&&!(engine==='webkit'&&(t==='Viewport argument key "interactive-widget" not recognized and ignored.'||(shooting&&/^Refused to apply a stylesheet/.test(t)))))errors.push(t);});
     page.on('request',q=>{if(q.method()==='POST')posts.push(new URL(q.url()).pathname);});
     await page.goto(server.origin+'/');await loaded(page);
     await until(page,()=>typeof dayOpeningDate!=='undefined'&&dayOpeningDate!==null&&!dayOpeningBusy);
     await seed(page);
     // Tela dos marcos gerais (sem a classe da meta do mês): nunca [Subir meta].
     const general=await page.evaluate(async()=>{const d=document.getElementById('celebration-dialog');d.showModal();await new Promise(r=>setTimeout(r,50));
      const raise=document.getElementById('celebration-raise'),out={exists:!!raise,hidden:raise?.hidden,shown:raise?__rei.visible(raise):false,keep:document.getElementById('skip-celebration').textContent};d.close();await new Promise(r=>setTimeout(r,50));return out;});
     check(general.exists&&general.hidden&&!general.shown&&general.keep==='Voltar às metas',`${label}: marcos gerais sem [Subir meta] ${JSON.stringify(general)}`);
     await page.evaluate(()=>{if(typeof assistantOpen!=='undefined'&&assistantOpen)toggleAssistant(false,false);document.querySelector('#opening-teaser')?.remove();showView('confirmations');});
     const receive=page.locator('#due-section button',{hasText:'Recebi R$'}).first();
     await receive.scrollIntoViewIfNeeded();await receive.click();
     await until(page,()=>document.getElementById('celebration-dialog').open&&document.getElementById('celebration-dialog').classList.contains('month-celebration'),null,20000);
     await page.waitForTimeout(150);
     let i=await info(page);
     const goalsBefore=i.goals,postsBefore=posts.length;
     check(i.open.length===1&&i.month,`${label}: tela da meta do mês ${JSON.stringify(i.open)}`);
     check(i.keep.text==='Manter meta'&&i.keep.shown&&i.raise?.text==='Subir meta'&&i.raise.shown&&i.order,`${label}: botões ${JSON.stringify({keep:i.keep,raise:i.raise,order:i.order})}`);
     check(i.focus==='skip-celebration',`${label}: foco em [Manter meta] ${i.focus}`);
     check(i.keep.h>=48&&i.raise.h>=48&&i.keep.contrast>=4.5&&i.raise.contrast>=4.5,`${label}: alvos e contraste ${JSON.stringify([i.keep,i.raise])}`);
     check(size.mobile?i.raise.top>=i.keep.top+i.keep.h-1:i.raise.top===i.keep.top&&i.raise.left>i.keep.left,`${label}: [Subir meta] depois de [Manter meta] ${JSON.stringify([i.keep,i.raise])}`);
     check(i.scroll,`${label}: sem rolagem lateral`);
     // Tela modal nativa (como em celebracao.cjs): o resto da página fica inerte; o foco no corpo da página é o navegador passando
     // pela barra dele, não um elemento atrás da tela. No Chrome, o Tab passa por [Subir meta]; o WebKit do Mac não leva o Tab a
     // botões por padrão.
     const tabs=[];for(let n=0;n<3;n++){await page.keyboard.press('Tab');tabs.push(await page.evaluate(()=>{const a=document.activeElement;return !a||a===document.body?'corpo':a.closest('#celebration-dialog')?(a.id||a.tagName):'fora';}));}
     check(!tabs.includes('fora')&&(engine==='webkit'||tabs.includes('celebration-raise')),`${label}: Tab fica na tela e passa por [Subir meta] ${JSON.stringify(tabs)}`);
     if(SHOTS){fs.mkdirSync(SHOTS,{recursive:true});shooting=true;await page.screenshot({path:path.join(SHOTS,label.replace(/ /g,'-')+'.png')});await page.waitForTimeout(100);shooting=false;}
     if(how==='subir'){
      await page.locator('#celebration-raise').click();
      await until(page,()=>document.getElementById('monthly-goal-dialog').open,null,5000).catch(()=>{});
      await page.waitForTimeout(150);
      i=await info(page);
      check(JSON.stringify(i.open)==='["monthly-goal-dialog"]',`${label}: a tela fecha e o formulário abre ${JSON.stringify(i.open)}`);
      check(i.heading==='Ajustar meta de dezembro'&&i.formMonth==='2026-12'&&/^8\.000,00$/.test(i.amount),`${label}: formulário da meta de dezembro ${JSON.stringify({h:i.heading,m:i.formMonth,a:i.amount})}`);
      check(posts.length===postsBefore,`${label}: [Subir meta] não grava nada ${JSON.stringify(posts.slice(postsBefore))}`);
      await page.keyboard.press('Escape');
      await until(page,()=>!document.querySelector('dialog[open]'),null,5000).catch(()=>{});
      await page.waitForTimeout(300);
     }else if(how==='manter')await page.locator('#skip-celebration').click();
     else await page.keyboard.press('Escape');
     await until(page,()=>!document.getElementById('celebration-dialog').open,null,5000).catch(()=>{});
     await page.waitForTimeout(300);
     await page.evaluate(()=>refresh());await page.waitForTimeout(200);
     i=await info(page);
     check(i.open.length===0,`${label}: nada fica aberto ${JSON.stringify(i.open)}`);
     check(i.focus!=='BODY'&&i.focus!=='skip-celebration'&&i.focus!=='celebration-raise',`${label}: foco volta para a página ${i.focus}`);
     check(i.keep.text==='Voltar às metas'&&i.raise.hidden&&!i.month,`${label}: tela volta ao normal ${JSON.stringify({keep:i.keep.text,raise:i.raise.hidden})}`);
     check(i.goals===goalsBefore&&!posts.slice(postsBefore).some(p=>/monthly-goal|general-goal/.test(p)),`${label}: meta igual ${i.goals} ${JSON.stringify(posts.slice(postsBefore))}`);
     await made.close();
    }finally{server.close();}
    check(errors.length===0,`${label}: erros na página ${JSON.stringify(errors)}`);
   }
  }finally{await browser.close();}
 }
 finish('rei3-meta-batida');
})().catch(error=>{console.error(error);process.exit(1);});
