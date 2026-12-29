/* Gera as três imagens da demonstração da landing (static/demo/*.webp) a partir do painel real com dados fictícios.
 *
 * Quando regerar: sempre que o painel mudar (Início, Agenda ou Registros) e antes de publicar a landing.
 *
 * Uso, a partir da raiz do repositório:
 *   NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node scripts/landing_demo/capture.cjs
 * Requer Playwright com WebKit (o mesmo de tests/browser/mobile-layout.cjs) e Python 3 com Pillow (conversão para WebP).
 * Para só conferir sem gravar as imagens: DEMO_DRY_RUN=1. Para guardar também cópias em PNG para olhar: DEMO_PNG_DIR=<pasta>.
 *
 * O que o script faz:
 * 1. scripts/landing_demo/demo_state.py monta a base fictícia (persona Rafa, locais descritivos) em pasta temporária.
 * 2. Um servidor local em 127.0.0.1 entrega o painel (static/) e esse estado; qualquer envio que não seja a
 *    abertura do dia conta como escrita e faz o script falhar.
 * 3. WebKit em 390 px (escala 3, nítido em celular de densidade 3; DEMO_SCALE muda) abre Início, Agenda e Registros, fotografa só o cartão de cada tela, com a etiqueta
 *    "Exemplo com dados fictícios", e converte para WebP.
 * 4. Trava: falha se o texto fotografado, a landing ou a página de entrada tiverem qualquer termo de termos-proibidos.txt
 *    (nomes reais do proprietário e de empresas reais presentes no código e textos de teste) ou de termos-privados.txt
 *    (valores reais do proprietário, fora do Git).
 * 5. Falha se os números da captura não estiverem escritos na landing (cartão do topo e textos alternativos):
 *    o cartão da landing copia a captura, nunca o contrário.
 * Depois de gerar, abra as três imagens e confira a olho antes de publicar.
 */
const {webkit}=require('playwright');
const {spawnSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),http=require('node:http');

const root=path.resolve(__dirname,'../..');
const outputDir=path.join(root,'static','demo');
const DAY=process.env.DEMO_DATE||'2027-01-14';
const DRY=process.env.DEMO_DRY_RUN==='1';
const MAX_TOTAL_BYTES=400*1024;

// Nomes e valores que não podem aparecer nas imagens nem nas páginas públicas. Comparação sem acento e sem maiúsculas.
// A lista pública (termos-proibidos.txt) é a mesma de tests/test_landing.py. Valores reais do proprietário ficam em
// termos-privados.txt, fora do Git (ou no arquivo apontado por LANDING_PRIVATE_TERMS); sem ele, a conferência avisa e segue.
const normalize=text=>String(text).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/\s+/g,' ');
function readTerms(file){
 return fs.readFileSync(file,'utf8').split('\n').map(line=>line.trim()).filter(line=>line&&!line.startsWith('#')).map(normalize);
}
const PRIVATE_FILE=process.env.LANDING_PRIVATE_TERMS||path.join(__dirname,'termos-privados.txt');
const FORBIDDEN=readTerms(path.join(__dirname,'termos-proibidos.txt'));
if(fs.existsSync(PRIVATE_FILE))FORBIDDEN.push(...readTerms(PRIVATE_FILE));
else console.warn(`Aviso: ${PRIVATE_FILE} não existe; valores reais do proprietário não foram conferidos.`);
// Assinatura aprovada pelo dono para a apresentação (#94): a única forma em que "Homs" pode aparecer na página pública.
// Na página, as duas partes ficam em marcações próprias (<span>designed by</span> <strong>Homs AI</strong>).
const SIGNATURE=/designed by(?:\s*<[^>]+>)*\s*homs ai/g;
function assertClean(where,text){
 const clean=normalize(text).replace(SIGNATURE,'');
 const found=FORBIDDEN.filter(term=>clean.includes(term));
 if(found.length)throw Error(`Termo proibido em ${where}: ${found.join(', ')}`);
}

const SHOTS=[
 {file:'inicio.webp',view:'home',selector:'main .hero.command-room'},
 {file:'agenda.webp',view:'agenda',selector:'#upcoming-jobs',panel:true},
 {file:'registros.webp',view:'records',selector:'#ledger',panel:true},
];
// Só o que não faz parte do cartão fotografado: navegação fixa, botão de modo e avisos flutuantes. Em Registros, o formulário de filtros.
const CAPTURE_CSS=`.view-nav,#display-mode-toggle,#opening-teaser,#toast,#assistant-fab{display:none!important}
#income-filter-form,#undated-note,#report-error{display:none!important}
.demo-label{position:absolute!important;z-index:5;right:auto!important;bottom:auto!important;width:auto!important;height:auto!important;margin:0!important;display:block!important;grid-area:auto!important;padding:6px 10px;border-radius:6px;background:#e9b44c;color:#0a2921;font:700 13px/1.2 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;letter-spacing:.2px}`;

const brl=cents=>'R$ '+(cents/100).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2});

function demoState(){
 const run=spawnSync('python3',[path.join(__dirname,'demo_state.py')],{cwd:root,encoding:'utf8',env:{...process.env,DEMO_DATE:DAY}});
 if(run.status!==0)throw Error('Base fictícia não foi gerada:\n'+run.stderr);
 return JSON.parse(run.stdout);
}

function toWebp(png,target){
 const code=`import sys,io\nfrom PIL import Image\nim=Image.open(io.BytesIO(sys.stdin.buffer.read())).convert('RGB')\nim.save(sys.argv[1],'WEBP',quality=80,method=6)\nprint(im.size[0],im.size[1])`;
 const run=spawnSync('python3',['-c',code,target],{input:png});
 if(run.status!==0)throw Error('Conversão para WebP falhou (Pillow instalado?):\n'+run.stderr);
 const [width,height]=String(run.stdout).trim().split(' ').map(Number);return {width,height};
}

(async()=>{
 const state=demoState();
 let writes=0;
 const server=http.createServer((req,res)=>{
  const url=req.url.split('?')[0];
  if(req.method==='POST'&&url==='/api/day-open'){res.setHeader('Content-Type','application/json');res.end('{"ok":true,"first":false}');return;}
  if(req.method!=='GET'){writes++;res.writeHead(405);res.end();return;}
  if(url.startsWith('/api/')){res.setHeader('Content-Type','application/json');res.end(JSON.stringify(state));return;}
  const name=decodeURIComponent(url).replace(/^\//,'')||'index.html';
  const file=path.join(root,'static',name);
  if(!file.startsWith(path.join(root,'static')+path.sep)||!fs.existsSync(file)){res.writeHead(404);res.end();return;}
  res.setHeader('Content-Type',({'.html':'text/html','.js':'text/javascript','.css':'text/css','.png':'image/png','.webp':'image/webp'})[path.extname(name)]||'application/octet-stream');
  res.end(fs.readFileSync(file));
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const origin=`http://127.0.0.1:${server.address().port}`;
 const browser=await webkit.launch();
 try{
  const context=await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:Number(process.env.DEMO_SCALE||3),isMobile:true,hasTouch:true,
   reducedMotion:'reduce',locale:'pt-BR',timezoneId:'America/Sao_Paulo'});
  await context.clock.setFixedTime(new Date(DAY+'T10:00:00-03:00'));
  const page=await context.newPage(),errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.goto(origin+'/index.html');
  await page.waitForFunction(cents=>document.querySelector('#hero-guaranteed')?.dataset.cents===String(cents),state.mapped_cents);
  await page.waitForTimeout(300);
  if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
  await page.addStyleTag({content:CAPTURE_CSS});
  const texts={},sizes={},pngs={};
  for(const shot of SHOTS){
   // A navegação fica escondida na foto; o clique é o mesmo do botão.
   await page.evaluate(view=>document.querySelector(`.view-nav [data-open-view="${view}"]`).click(),shot.view);
   await page.waitForTimeout(250);
   // Agenda: o cartão "Próximos freelances" inteiro, sem o cartão "Seu turno" (que tem a regra do local do proprietário).
   const target=shot.panel?page.locator(shot.selector).locator('xpath=ancestor::section[contains(@class,"panel")][1]'):page.locator(shot.selector);
   await target.evaluate(element=>{
    // A etiqueta entra numa faixa própria no alto do cartão (mais espaço no topo), sem mexer na grade interna da tela.
    if(element.querySelector(':scope > .demo-label'))return;
    const style=getComputedStyle(element),top=parseFloat(style.paddingTop)||0,left=Math.max(parseFloat(style.paddingLeft)||0,12);
    if(style.position==='static')element.style.position='relative';
    element.style.paddingTop=(Math.max(top,12)+40)+'px';
    const label=document.createElement('span');label.className='demo-label';label.textContent='Exemplo com dados fictícios';
    label.style.top=Math.max(top,12)+'px';label.style.left=left+'px';element.append(label);
   });
   await page.evaluate(()=>{for(const el of document.querySelectorAll('body *')){const s=getComputedStyle(el);if((s.position==='fixed'||s.position==='sticky')&&!el.closest('.demo-label'))el.style.setProperty('display','none','important');}});
   await target.scrollIntoViewIfNeeded();
   const text=(await target.innerText()).replace(/[\u00a0\u202f]/g,' ');
   assertClean(`captura ${shot.file}`,text);
   texts[shot.file]=text;
   pngs[shot.file]=await target.screenshot({type:'png'});
   // Cópia em PNG para conferência a olho, fora do repositório (opcional).
   if(process.env.DEMO_PNG_DIR){fs.mkdirSync(process.env.DEMO_PNG_DIR,{recursive:true});fs.writeFileSync(path.join(process.env.DEMO_PNG_DIR,shot.file.replace('.webp','.png')),pngs[shot.file]);}
  }
  if(errors.length)throw Error('Erros de script no painel: '+errors.join(' | '));
  if(writes)throw Error(`O painel tentou gravar ${writes} vez(es) durante a captura.`);

  // Os números que o painel calculou e que a landing precisa repetir sem alteração.
  const percent=(Math.round(state.mapped_cents*1000/state.goal_cents)/10).toLocaleString('pt-BR',{minimumFractionDigits:1})+'%';
  const numbers=[brl(state.mapped_cents),brl(state.goal_cents),brl(state.received_cents),brl(state.pending_cents),percent];
  // O Início (#49) mostra recebido + programado, a meta, o percentual e o que falta; recebido e programado separados ficam
  // em "Detalhes da meta", fechado na foto. O recebido separado é conferido na captura de Registros.
  for(const value of [brl(state.mapped_cents),brl(state.goal_cents),percent,brl(state.gap_cents)])if(!texts['inicio.webp'].includes(value))throw Error(`A captura do Início não mostra ${value}; confira a base fictícia.`);
  // Registros (#ledger) mostra o que aguarda e o recebido mês a mês: a soma dos meses tem de dar o recebido da meta geral.
  if(!texts['registros.webp'].includes('Aguardando · '+brl(state.pending_cents)))throw Error('A captura de Registros não mostra o valor aguardando.');
  const months=[...texts['registros.webp'].matchAll(/\d{4} · R\$ ([\d.]+,\d{2}) ·/g)].reduce((sum,m)=>sum+Number(m[1].replace(/\./g,'').replace(',','')),0);
  if(months!==state.received_cents)throw Error(`Os meses de Registros somam ${brl(months)}; o recebido é ${brl(state.received_cents)}.`);
  for(const page of ['landing.html','entrar.html']){
   const html=fs.readFileSync(path.join(root,'static',page),'utf8');
   assertClean(`static/${page}`,html);
   if(page==='landing.html')for(const value of [...numbers,brl(state.gap_cents)])if(!html.includes(value))throw Error(`static/landing.html não traz ${value}, que a captura mostra. Atualize o cartão do topo e os textos alternativos.`);
  }
  // Só grava depois de todas as conferências: uma geração recusada não deixa imagem nova para trás.
  const staging=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'metas-demo-'));
  try{
   const html=fs.readFileSync(path.join(root,'static','landing.html'),'utf8');
   for(const [file,png] of Object.entries(pngs)){
    const {width,height}=toWebp(png,path.join(staging,file));sizes[file]=fs.statSync(path.join(staging,file)).size;
    // width e height no HTML evitam que a página pule enquanto a imagem carrega; precisam acompanhar a captura.
    if(!html.includes(`src="/demo/${file}" width="${width}" height="${height}"`))throw Error(`Atualize em static/landing.html: src="/demo/${file}" width="${width}" height="${height}".`);
   }
   const total=Object.values(sizes).reduce((a,b)=>a+b,0);
   if(total>MAX_TOTAL_BYTES)throw Error(`As imagens somam ${total} bytes; o limite é ${MAX_TOTAL_BYTES}.`);
   if(!DRY){fs.mkdirSync(outputDir,{recursive:true});for(const file of Object.keys(pngs))fs.copyFileSync(path.join(staging,file),path.join(outputDir,file));}
  }finally{fs.rmSync(staging,{recursive:true,force:true});}
  const total=Object.values(sizes).reduce((a,b)=>a+b,0);
  console.log(JSON.stringify({date:DAY,written:!DRY,sizes,total,numbers:{mapped:brl(state.mapped_cents),goal:brl(state.goal_cents),received:brl(state.received_cents),pending:brl(state.pending_cents),gap:brl(state.gap_cents),percent},writes},null,1));
 }finally{await browser.close();server.close();}
})().catch(error=>{console.error(error.message||error);process.exitCode=1;});
