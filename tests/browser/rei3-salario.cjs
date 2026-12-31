/* Rei 3 (3.16.0), revisão 3: salário guardado em Empresas e ajustes (static/app.js, renderSalarySources; display-mode.css).
 * Servidor de verdade (fixed_clock.py, relógio em 05/01/2027, base temporária fictícia); o salário fictício é guardado pelo
 * cartão do Rei (POST /api/propose kind workplace + /api/apply), como a pessoa faria.
 *
 * Confere (tela-salario-celular-coluna-zero):
 *  - no celular (320 e 390 px) e no computador (1440 px), com a linha fechada, com [Editar] aberto e com [Remover] aberto: o nome
 *    tem largura de verdade (mais de 60 px) e a linha não passa de 600 px de altura (antes, mais de 1.100 px); nenhuma rolagem lateral.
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
     }finally{await made.close();}
    }
   }finally{await browser.close();}
  }
 }finally{server.close();}
 finish('rei3-salario');
})().catch(error=>{console.error(error);process.exitCode=1;});
