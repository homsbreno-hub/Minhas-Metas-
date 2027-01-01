/* Rei 3 (3.16.0), revisão 3: salário guardado em Empresas e ajustes (static/app.js, renderSalarySources; display-mode.css).
 * Servidor de verdade (fixed_clock.py, relógio em 05/01/2027, base temporária fictícia); o salário fictício é guardado pelo
 * cartão do Rei (POST /api/propose kind workplace + /api/apply), como a pessoa faria.
 *
 * Confere (tela-salario-celular-coluna-zero):
 *  - no celular (320 e 390 px) e no computador (1440 px), com a linha fechada, com [Editar] aberto e com [Remover] aberto: o nome
 *    tem largura de verdade (mais de 60 px) e a linha não passa de 600 px de altura (antes, mais de 1.100 px); nenhuma rolagem lateral.
 * Confere (tela-salario-foco-vai-para-body), pelo teclado:
 *  - [Editar] › valor novo › Enter: o salário é salvo e o foco volta ao [Editar] da mesma linha (antes ia para o corpo da página);
 *  - [Remover] › [Remover salário]: a linha sai e o foco vai para o título da seção de clientes (sem outro salário na lista).
 * Confere (tela-salario-form-some-no-redesenho e dados-r4-04, revisão 4), a 390 px:
 *  - [Editar] aberto logo depois de carregar, valor digitado e outro aparelho grava um local fictício: o estado novo é aplicado
 *    (a lista é redesenhada com o local novo) e o formulário continua aberto, com o valor digitado e o foco no campo;
 *  - o mesmo com a confirmação de [Remover] aberta: continua aberta, com o foco em [Manter].
 * Confere (tempo-r2-01 e tela-r2-01, revisão 5), a 390 px, com dois salários fictícios (A e B):
 *  - [Remover] de A aberto e [Editar] de B com 4.555,00 digitado: depois do estado novo, os dois continuam abertos, o valor
 *    digitado fica e o foco continua no campo de B; na ordem inversa, o foco continua em [Manter] de B;
 *  - [Editar] de A e de B abertos, 3.999,00 digitado em B: os dois formulários continuam abertos e o foco continua em B.
 * Confere (tela-r2-02, revisão 5), a 390 px: com o foco do teclado em [Remover] de A, em [Remover] de A com o [Editar] de A aberto
 *  (Shift+Tab no Chrome) e em "Alterar forma de pagamento" de um local, o foco continua no mesmo botão depois do estado novo.
 * WebKit e Chrome; tema claro e, a 320 px, também o escuro.
 * Capturas em REI3_SALARIO_CAPTURAS (pasta), se definida.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei3-salario.cjs
 */
const {ENGINES,launch,context,loaded,startRealServer,checker}=require('./rei-common.cjs');
const fs=require('node:fs'),path=require('node:path');
const CLOCK='2027-01-05T10:00';
const SHOTS=process.env.REI3_SALARIO_CAPTURAS||null;
const NAME='Empresa Fictícia de Serviços Gerais Ltda';
const SIZES=[{width:320,height:700,mobile:true,themes:['claro','escuro']},{width:390,height:844,mobile:true,themes:['claro']},
             {width:1440,height:900,mobile:false,themes:['claro']}];

async function post(origin,path,body){
 const response=await fetch(origin+path,{method:'POST',headers:{'Content-Type':'application/json','X-Meta-Request':'1'},body:JSON.stringify(body)});
 const json=await response.json();if(!response.ok)throw Error(path+': '+JSON.stringify(json));return json;
}
async function ensureSalary(origin){
 const state=await (await fetch(origin+'/api/state')).json();
 if((state.salary_sources||[]).some(s=>s.name===NAME))return;
 const made=await post(origin,'/api/propose',{kind:'workplace',category:'salary',name:NAME,mode:null,amount:'4200.00',payment_days:null,pay_day:10,
  request_key:'salario-'+Math.random().toString(16).slice(2)});
 await post(origin,'/api/apply',{id:made.id,revision:0});
}
// Dois salários fictícios (revisão 5): guardados pelo cartão do Rei e removidos no fim pela rota de [Remover].
const TWO=['Empresa Fictícia A','Empresa Fictícia B'];
async function twoSalaries(browser,engine,origin,check){
 const keys={};
 for(const name of TWO){
  const made=await post(origin,'/api/propose',{kind:'workplace',category:'salary',name,mode:null,amount:'4200.00',payment_days:null,pay_day:10,
   request_key:'dois-'+Math.random().toString(16).slice(2)});
  await post(origin,'/api/apply',{id:made.id,revision:0});
 }
 const state=await (await fetch(origin+'/api/state')).json();
 for(const item of state.salary_sources||[])if(TWO.includes(item.name))keys[item.name]=item.key;
 const made=await context(browser,{width:390,height:844,mobile:true},'claro');
 try{
  const page=await made.newPage();
  await page.goto(origin+'/');await loaded(page);
  await page.evaluate(()=>{document.querySelector('#opening-teaser')?.remove();if(typeof assistantOpen!=='undefined'&&assistantOpen)toggleAssistant(false,false);showView('settings');});
  const rowOf=name=>page.locator(`#places .salary-row[data-salary-key="${keys[name]}"]`);
  const [a,b]=TWO.map(rowOf);await a.scrollIntoViewIfNeeded();
  const other=async()=>{const name='Local Fictício '+Math.random().toString(16).slice(2,8);
   await post(origin,'/api/workplaces',{name,mode:'fixed',amount:'0',category:'freelance'});
   await page.waitForFunction(n=>(document.querySelector('#places')?.textContent||'').includes(n),name,{timeout:30000});};
  const look=()=>page.evaluate(keys=>{const row=k=>document.querySelector(`#places .salary-row[data-salary-key="${k}"]`),active=document.activeElement;
   const one=k=>({edit:row(k)?.querySelector('.salary-edit input')?.value??null,confirm:!!row(k)?.querySelector('.inline-confirm'),focus:!!row(k)?.contains(active)});
   return {a:one(keys[0]),b:one(keys[1]),tag:active?.tagName,text:(active?.textContent||'').trim()};},TWO.map(n=>keys[n]));
  const label=engine+' 390 dois salários';
  // [Remover] de A e [Editar] de B, com o foco no valor de B.
  await a.getByRole('button',{name:'Remover salário de '+TWO[0]}).click();
  await b.getByRole('button',{name:'Editar salário de '+TWO[1]}).click();
  await b.locator('.salary-edit input').first().fill('4.555,00');
  await other();
  let seen=await look();
  check(seen.a.confirm&&seen.b.edit==='4.555,00'&&seen.b.focus&&seen.tag==='INPUT',`${label}: [Remover] de A e [Editar] de B ${JSON.stringify(seen)}`);
  await a.getByRole('button',{name:'Manter'}).click();await b.getByRole('button',{name:'Voltar'}).click();
  // Ordem inversa: [Editar] de A com valor e [Remover] de B, com o foco em [Manter].
  await a.getByRole('button',{name:'Editar salário de '+TWO[0]}).click();
  await a.locator('.salary-edit input').first().fill('4.555,00');
  await b.getByRole('button',{name:'Remover salário de '+TWO[1]}).click();
  await other();
  seen=await look();
  check(seen.a.edit==='4.555,00'&&seen.b.confirm&&seen.b.focus&&seen.text==='Manter',`${label}: [Editar] de A e [Remover] de B ${JSON.stringify(seen)}`);
  await b.getByRole('button',{name:'Manter'}).click();await a.getByRole('button',{name:'Voltar'}).click();
  // Dois [Editar] abertos, digitando em B (tela-r2-01).
  await a.getByRole('button',{name:'Editar salário de '+TWO[0]}).click();
  await b.getByRole('button',{name:'Editar salário de '+TWO[1]}).click();
  await b.locator('.salary-edit input').first().fill('3.999,00');
  await other();
  seen=await look();
  check(seen.a.edit==='4.200,00'&&seen.b.edit==='3.999,00'&&seen.b.focus&&seen.tag==='INPUT',`${label}: dois [Editar] abertos ${JSON.stringify(seen)}`);
  await b.getByRole('button',{name:'Voltar'}).click();await a.getByRole('button',{name:'Voltar'}).click();
  // Foco num botão da linha (tela-r2-02): continua no mesmo botão depois do estado novo.
  const focusAfter=async(locator,what)=>{await locator.focus();await other();
   const now=await page.evaluate(()=>({tag:document.activeElement?.tagName,label:document.activeElement?.getAttribute('aria-label')||''}));
   check(now.label===what,`${label}: foco em "${what}" depois do estado novo ${JSON.stringify(now)}`);};
  await focusAfter(a.getByRole('button',{name:'Remover salário de '+TWO[0]}),'Remover salário de '+TWO[0]);
  await a.getByRole('button',{name:'Editar salário de '+TWO[0]}).click();
  // O foco sai do valor para o [Remover] da mesma linha (no Chrome, um Shift+Tab; o WebKit do macOS não leva o Tab aos botões).
  if(engine==='chromium')await page.keyboard.press('Shift+Tab');else await a.getByRole('button',{name:'Remover salário de '+TWO[0]}).focus();
  const shifted=await page.evaluate(()=>document.activeElement?.getAttribute('aria-label')||'');
  check(shifted==='Remover salário de '+TWO[0],`${label}: do valor para ${shifted}`);
  await other();
  const kept=await page.evaluate(()=>({label:document.activeElement?.getAttribute('aria-label')||'',form:!!document.querySelector('#places .salary-edit')}));
  check(kept.form&&kept.label==='Remover salário de '+TWO[0],`${label}: [Editar] aberto e foco em [Remover] ${JSON.stringify(kept)}`);
  await a.getByRole('button',{name:'Voltar'}).click();
  const client=page.locator('#places .client-row:not(.salary-row) button.client-edit').first();
  await focusAfter(client,await client.getAttribute('aria-label'));
 }finally{
  await made.close();
  for(const name of TWO)if(keys[name])await post(origin,'/api/salary-source',{action:'remove',key:keys[name],request_key:'fim-'+Math.random().toString(16).slice(2)});
 }
}
const measure=page=>page.evaluate(()=>{
 const row=document.querySelector('#places .salary-row'),name=row?.querySelector(':scope>span');
 const r=name?.getBoundingClientRect(),box=row?.getBoundingClientRect();
 return {found:!!row,nameW:r?Math.round(r.width):0,rowH:box?Math.round(box.height):0,scroll:document.documentElement.scrollWidth-window.innerWidth,
  mode:document.documentElement.dataset.displayMode||''};
});

(async()=>{
 const {check,finish}=checker();
 const server=await startRealServer(CLOCK);
 try{
  for(const engine of ENGINES){
   const browser=await launch(engine);
   try{
    for(const size of SIZES)for(const theme of size.themes){
     const label=`${engine} ${size.width} ${theme}`;
     await ensureSalary(server.origin);
     const made=await context(browser,size,theme);
     try{
      const page=await made.newPage();
      await page.goto(server.origin+'/');await loaded(page);
      await page.evaluate(()=>{document.querySelector('#opening-teaser')?.remove();if(typeof assistantOpen!=='undefined'&&assistantOpen)toggleAssistant(false,false);showView('settings');});
      const row=page.locator('#places .salary-row');
      // A lista de Ajustes pode ser redesenhada pelo primeiro estado que chega logo depois de abrir: tenta de novo se a linha foi trocada.
      for(let i=0;;i++){try{await row.scrollIntoViewIfNeeded({timeout:5000});break;}catch(e){if(i>=4||!/not attached|detached/i.test(String(e&&e.message)))throw e;await page.waitForTimeout(300);}}
      if(size.width===390){
       // Estado novo aplicado com o formulário aberto: nada do que a pessoa digitou se perde (revisão 4).
       const other=async()=>{const name='Local Fictício '+Math.random().toString(16).slice(2,8);
        await post(server.origin,'/api/workplaces',{name,mode:'fixed',amount:'0',category:'freelance'});
        await page.waitForFunction(n=>(document.querySelector('#places')?.textContent||'').includes(n),name,{timeout:30000});};
       await row.getByRole('button',{name:'Editar salário de '+NAME}).click();
       await row.locator('.salary-edit input').first().fill('4.555,00');
       await other();
       const kept=await page.evaluate(()=>{const form=document.querySelector('#places .salary-row .salary-edit');
        return {form:!!form,value:form?.querySelector('input')?.value??null,focus:document.activeElement?.tagName,inForm:!!document.activeElement?.closest('.salary-edit')};});
       check(kept.form&&kept.value==='4.555,00'&&kept.focus==='INPUT'&&kept.inForm,`${label}: [Editar] depois do estado novo ${JSON.stringify(kept)}`);
       await row.getByRole('button',{name:'Voltar'}).click();
       await row.getByRole('button',{name:'Remover salário de '+NAME}).click();
       await other();
       const confirmKept=await page.evaluate(()=>({confirm:!!document.querySelector('#places .salary-row .inline-confirm'),focus:(document.activeElement?.textContent||'').trim()}));
       check(confirmKept.confirm&&confirmKept.focus==='Manter',`${label}: [Remover] depois do estado novo ${JSON.stringify(confirmKept)}`);
       await row.getByRole('button',{name:'Manter'}).click();
      }
      const shapes={fechada:await measure(page)};
      await row.getByRole('button',{name:'Editar salário de '+NAME}).click();shapes.editando=await measure(page);
      if(SHOTS){fs.mkdirSync(SHOTS,{recursive:true});await row.screenshot({path:path.join(SHOTS,label.replace(/ /g,'-')+'-editando.png')});}
      await row.getByRole('button',{name:'Voltar'}).click();
      await row.getByRole('button',{name:'Remover salário de '+NAME}).click();shapes.removendo=await measure(page);
      await row.getByRole('button',{name:'Manter'}).click();
      for(const [moment,shape] of Object.entries(shapes)){
       check(shape.found,`${label} ${moment}: linha do salário não apareceu`);
       check(shape.nameW>60,`${label} ${moment}: nome com ${shape.nameW} px de largura`);
       check(shape.rowH<=600,`${label} ${moment}: linha com ${shape.rowH} px de altura`);
       check(shape.scroll<=0,`${label} ${moment}: rolagem lateral de ${shape.scroll} px`);
      }
      if(size.mobile)check(shapes.fechada.mode==='mobile',`${label}: modo ${shapes.fechada.mode}, esperado mobile`);
      // Foco depois de salvar e de remover, pelo teclado.
      await row.getByRole('button',{name:'Editar salário de '+NAME}).focus();await page.keyboard.press('Enter');
      const amount=row.locator('.salary-edit input').first();await amount.fill('4.300,00');await amount.press('Enter');
      await page.waitForFunction(()=>/4\.300,00/.test(document.querySelector('#places .salary-row')?.textContent||''));
      const saved=await page.evaluate(()=>({tag:document.activeElement?.tagName,label:document.activeElement?.getAttribute('aria-label')||'',
       inRow:!!document.activeElement?.closest('.salary-row')}));
      check(saved.inRow&&saved.label.startsWith('Editar salário de'),`${label}: depois de salvar, foco em ${saved.tag} ${saved.label}`);
      await row.getByRole('button',{name:'Remover salário de '+NAME}).focus();await page.keyboard.press('Enter');
      await row.getByRole('button',{name:'Remover salário',exact:true}).focus();await page.keyboard.press('Enter');
      await page.waitForFunction(()=>!document.querySelector('#places .salary-row'));
      const removed=await page.evaluate(()=>({tag:document.activeElement?.tagName,text:(document.activeElement?.textContent||'').trim().slice(0,60)}));
      check(removed.tag!=='BODY'&&removed.text==='Clientes e formas de pagamento',`${label}: depois de remover, foco em ${removed.tag} ${removed.text}`);
     }finally{await made.close();}
    }
    await twoSalaries(browser,engine,server.origin,check);
   }finally{await browser.close();}
  }
 }finally{server.close();}
 finish('rei3-salario');
})().catch(error=>{console.error(error);process.exitCode=1;});
