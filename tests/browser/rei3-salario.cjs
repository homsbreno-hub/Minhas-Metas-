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
      const row=page.locator('#places .salary-row');await row.scrollIntoViewIfNeeded();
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
   }finally{await browser.close();}
  }
 }finally{server.close();}
 finish('rei3-salario');
})().catch(error=>{console.error(error);process.exitCode=1;});
