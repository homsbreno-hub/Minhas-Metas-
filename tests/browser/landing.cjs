/* Apresentação pública (/) no navegador, servida pelo cloud_app.py de verdade (CSP, lista de arquivos do visitante e /entrar).
 * Uso, a partir da raiz do repositório (mesmo Playwright de tests/browser/mobile-layout.cjs):
 *   NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/landing.cjs
 * Capturas em LANDING_QA_OUTPUT (padrão /tmp/minhas-metas-landing-qa).
 * Base, senha e pasta temporárias e fictícias; o servidor escuta só em 127.0.0.1. Nenhum dado real.
 * Confere de 320 a 1440 px, incluindo celular deitado (667x375) e tablet em pé (768): sem rolagem lateral, sem erro de script
 * nem bloqueio da CSP, cabeçalho em uma linha sem a marca encostar nos links, primeira dobra no celular em pé, texto e alvos
 * de toque, botão de assinatura (mensagem sem navegar e sem cobrir o botão tocado), imagens da demonstração e "Entrar"
 * levando ao formulário. Em todos os tamanhos, nos dois navegadores, a senha errada mostra a mensagem, marca os dois campos
 * (aria-invalid e aria-describedby), põe o foco na senha e o botão "Acessar meu painel" continua na primeira dobra, com os
 * rótulos e a mensagem visíveis (as tentativas do endereço local são zeradas antes de cada caso, para não chegar ao limite).
 * Em 667x375 e 320x568, também com as mensagens de duas linhas: o bloqueio depois de cinco erros e o servidor indisponível.
 * 3.13.1 (pedido do dono): a primeira dobra é uma tela só. Em 1280x720, 1366x768, 1440x900, 1920x1080, 390x844 e 360x780 (e nos
 * casos acima com altura suficiente), o notebook inteiro (tampa e base) fica antes da rolagem, a primeira dobra ocupa a tela toda e
 * nenhuma seção seguinte passa por cima do aparelho; o notebook tem o entalhe da câmera no centro do topo da tela, com o pontinho
 * da câmera, e a base mais larga que a tampa; o leão da marca (cabeçalho, rodapé e /entrar) fica sem anel nem borda.
 */
const {webkit,chromium}=require('playwright');
const {spawn,spawnSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),readline=require('node:readline');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const output=process.env.LANDING_QA_OUTPUT||'/tmp/minhas-metas-landing-qa';
const acesso={email:'pessoa@exemplo.invalid'};  // o mesmo de tests/acesso_ficticio.py; e-mail fictício
fs.mkdirSync(output,{recursive:true});
const MESSAGE='A assinatura ainda não está aberta. Em breve.';
const BLOCKED='Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.';
const UNAVAILABLE='O servidor está indisponível. Aguarde e tente entrar novamente.';
// Etiquetas curtas (selos e marcadores) podem ter 12 px; o texto de leitura precisa de 14 px.
// A captura de tela do Playwright no WebKit injeta um estilo próprio, que a CSP (corretamente) recusa. Só os avisos
// emitidos durante a captura são descartados; qualquer outro bloqueio da CSP continua reprovando o teste.
const SMALL_LABELS='.soon-tag,.pill,.tag,.signature-pill';
// Tamanhos em que a primeira dobra (até a base do notebook) precisa caber inteira na tela.
const FOLD_SIZES=[[1280,720],[1366,768],[1440,900],[1920,1080],[390,844],[360,780]];
const foldFits=(width,height)=>width<768?height>=640&&height>width:height>=700;

// Notebook da primeira dobra: aparelho inteiro, sem seção por cima, entalhe e base; com fits, tudo antes da rolagem.
async function laptopFold(page,label,fits){
 await page.evaluate(()=>window.scrollTo(0,0));
 const r=await page.evaluate(()=>{
  const box=selector=>{const b=document.querySelector(selector).getBoundingClientRect();return {top:b.top,bottom:b.bottom,left:b.left,right:b.right,width:b.width,height:b.height};};
  const lid=box('.laptop-lid'),base=box('.laptop-base'),hero=box('.hero'),notch=box('.laptop-notch'),camera=box('.laptop-camera'),screen=box('.laptop .screen');
  const after=[...document.querySelectorAll('main>section:not(.hero),.site-footer')].map(e=>e.getBoundingClientRect().top);
  const points=[];
  for(const fx of [.08,.5,.92])for(const y of [lid.top+3,(lid.top+lid.bottom)/2,lid.bottom-3,(base.top+base.bottom)/2])points.push([lid.left+lid.width*fx,y]);
  const covered=points.filter(([x,y])=>y>=0&&y<innerHeight&&!document.elementFromPoint(x,y)?.closest('.laptop')).map(point=>point.map(Math.round).join(','));
  const content=[...document.querySelectorAll('.laptop .screen>:not(.laptop-notch)')].filter(e=>e.getClientRects().length).map(e=>e.getBoundingClientRect().bottom);
  const element=document.querySelector('.laptop .screen'),cameraStyle=getComputedStyle(document.querySelector('.laptop-camera'));
  return {lid,base,hero,notch,camera,screen,firstAfter:Math.min(...after),covered,innerHeight,cameraRadius:cameraStyle.borderRadius,
   lidPadBottom:parseFloat(getComputedStyle(document.querySelector('.laptop-lid')).paddingBottom),
   texts:[...element.querySelectorAll('*')].filter(e=>e.getClientRects().length&&[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))
    .map(e=>{const range=document.createRange();range.selectNodeContents(e);const style=getComputedStyle(e);
     return {text:e.textContent.trim().slice(0,30),size:parseFloat(style.fontSize),
      overflow:style.textOverflow!=='ellipsis'&&range.getBoundingClientRect().width>e.getBoundingClientRect().width+.5};}),
   clipped:element.scrollHeight>element.clientHeight+1,contentBottom:Math.max(...content),role:document.querySelector('.laptop').getAttribute('role'),label:document.querySelector('.laptop').getAttribute('aria-label')};
 });
 const where=`${label}: notebook ${JSON.stringify({lid:[Math.round(r.lid.top),Math.round(r.lid.bottom)],base:Math.round(r.base.bottom),hero:Math.round(r.hero.bottom),after:Math.round(r.firstAfter),tela:r.innerHeight})}`;
 assert(r.firstAfter>=r.base.bottom-.5,`${where}: uma seção seguinte começa antes do fim do aparelho`);
 assert(r.base.bottom<=r.hero.bottom+.5,`${where}: o aparelho passa do fim da primeira dobra`);
 assert.deepEqual(r.covered,[],`${where}: há algo por cima do aparelho`);
 if(fits){
  assert(r.base.bottom<=r.innerHeight+.5,`${where}: o notebook não cabe inteiro na primeira tela`);
  assert(r.lid.top>=r.hero.top,`${where}: o notebook começa antes da primeira dobra`);
  assert(Math.abs(r.hero.bottom-r.innerHeight)<=1,`${where}: a primeira dobra deveria ocupar a tela toda (uma tela só)`);
 }
 // Proporção de notebook (tela 16:10 com bordas finas) e base mais larga que a tampa, centrada.
 const aspect=r.lid.width/r.lid.height;
 assert(aspect>1.5&&aspect<1.6,`${where}: proporção da tampa ${aspect.toFixed(3)}`);
 assert(r.base.width>r.lid.width&&Math.abs((r.base.left+r.base.right)/2-(r.lid.left+r.lid.right)/2)<=1,`${where}: base mais larga que a tampa e centrada`);
 assert(r.screen.left-r.lid.left<=r.lid.width*.03,`${where}: borda lateral da tela fina`);
 // Entalhe da câmera: no centro do topo da tela, com a câmera redonda dentro dele.
 assert(r.notch.width>0&&r.notch.height>0,`${where}: entalhe da câmera ausente`);
 assert(Math.abs((r.notch.left+r.notch.right)/2-(r.lid.left+r.lid.right)/2)<=1,`${where}: entalhe fora do centro`);
 assert(Math.abs(r.notch.top-r.screen.top)<=1,`${where}: entalhe fora do topo da tela`);
 assert(r.camera.width>=3&&r.camera.left>=r.notch.left&&r.camera.right<=r.notch.right&&r.camera.top>=r.notch.top&&r.camera.bottom<=r.notch.bottom,`${where}: câmera fora do entalhe`);
 assert.equal(r.cameraRadius,'50%',`${where}: câmera redonda`);
 // A tela fica dentro da tampa, com a moldura preta de baixo inteira (no WebKit, height:100% com aspect-ratio vazava pela borda).
 assert(r.screen.bottom<=r.lid.bottom-r.lidPadBottom+.5,`${where}: a tela passa da moldura de baixo da tampa (${r.screen.bottom.toFixed(1)} e ${(r.lid.bottom-r.lidPadBottom).toFixed(1)})`);
 // Textos do desenho com pelo menos 12 px, como as etiquetas curtas da página.
 const small=r.texts.filter(t=>t.size<12-.05);
 assert.deepEqual(small,[],`${where}: texto da tela do notebook abaixo de 12 px`);
 assert.deepEqual(r.texts.filter(t=>t.overflow).map(t=>t.text),[],`${where}: texto da tela do notebook passa da própria caixa`);
 assert.equal(r.clipped,false,`${where}: o conteúdo da tela do notebook foi cortado`);
 assert(r.contentBottom<=r.screen.bottom-4,`${where}: o conteúdo da tela encosta na borda de baixo (${Math.round(r.contentBottom)} e ${Math.round(r.screen.bottom)})`);
 assert.equal(r.role,'img');assert.match(r.label,/dados fictícios/);
}

// Leão da marca sem anel nem borda (pedido do dono, 3.13.1).
async function lionWithoutRing(page,label){
 const rings=await page.evaluate(()=>[...document.querySelectorAll('.identity img')].map(img=>{const style=getComputedStyle(img);return style.boxShadow+'|'+style.borderStyle+'|'+style.outlineStyle;}));
 assert(rings.length>=1,`${label}: leão da marca ausente`);
 for(const ring of rings)assert.equal(ring,'none|none|none',`${label}: o leão da marca fica sem anel nem borda`);
}

const SERVER=`
import copy,hashlib,json,sys,tempfile,threading
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import make_server,WSGIRequestHandler,WSGIServer
sys.path.insert(0,${JSON.stringify(root)})
from domain import Store
from cloud_app import CloudApplication
# Um pedido por linha de execução: uma conexão aberta e ociosa do navegador (pré-conexão) não trava a navegação seguinte,
# como acontecia com o servidor de uma linha só (Entrar esperando 30 s no runner Linux).
class Threaded(ThreadingMixIn,WSGIServer):
    daemon_threads=True
class Quiet(WSGIRequestHandler):
    def log_message(self,*args):pass
config=json.loads(Path(${JSON.stringify(path.join(root,'config.example.json'))}).read_text());config.update(owner='Pessoa fictícia',seed=[],schedule=[])
folder=Path(tempfile.mkdtemp(prefix='metas-landing-'))
Store(folder,copy.deepcopy(config));(folder/'config.json').write_text(json.dumps(config))
# owner-auth.json e o usuário 1 fictícios (issue #80), pelo mesmo helper dos testes Python.
sys.path.insert(0,${JSON.stringify(path.join(root,'tests'))})
import acesso_ficticio
acesso_ficticio.criar_acesso(folder)
holder={}
server=make_server('127.0.0.1',0,lambda env,start:holder['app'](env,start),server_class=Threaded,handler_class=Quiet)
holder['app']=CloudApplication(folder,f'http://127.0.0.1:{server.server_port}',allow_insecure_local=True)
print(server.server_port,folder,flush=True)
server.serve_forever()
`;

function startServer(){
 const child=spawn('python3',['-c',SERVER],{cwd:root,stdio:['ignore','pipe','inherit']});
 return new Promise((resolve,reject)=>{
  child.once('exit',code=>reject(Error('servidor local terminou: '+code)));
  readline.createInterface({input:child.stdout}).once('line',line=>{const [port,...folder]=line.split(' ');resolve({child,port:Number(port),folder:folder.join(' ')});});
 });
}

const cases=[['webkit',320,568],['webkit',360,640],['webkit',390,664],['webkit',667,375],['webkit',768,1024],['webkit',1440,900],
 ['chromium',320,568],['chromium',360,640],['chromium',390,844],['chromium',667,375],['chromium',768,1024],['chromium',1440,900]];

// Zera as tentativas de entrada do acesso fictício do servidor de teste: todo caso erra a senha uma vez pelo mesmo endereço
// (127.0.0.1), e o limite por endereço é de 5 tentativas.
function resetAttempts(folder){
 const done=spawnSync('python3',['-c','import sqlite3,sys\ndb=sqlite3.connect(sys.argv[1])\ndb.execute("DELETE FROM attempts")\ndb.commit()',path.join(folder,'access.sqlite3')],{encoding:'utf8'});
 assert.equal(done.status,0,done.stderr);
}

// Na primeira dobra (com a página no topo): o botão de entrar e, depois do erro, os rótulos e a mensagem, todos visíveis.
async function loginFold(page,label,withError){
 await page.evaluate(()=>window.scrollTo(0,0));
 const fold=await page.evaluate(selectors=>Object.fromEntries(selectors.map(s=>{const e=document.querySelector(s),box=e.getBoundingClientRect();
  return [s,{bottom:Math.round(box.bottom*100)/100,visible:box.height>0&&box.width>0&&getComputedStyle(e).visibility!=='hidden',height:innerHeight}];})),
  ['label[for=owner-email]','label[for=owner-password]','#owner-email','#owner-password',...(withError?['#login-error']:[]),'.login-submit']);
 for(const [selector,box] of Object.entries(fold)){
  assert(box.visible,`${label}: ${selector} escondido${withError?' depois do erro':''}`);
  assert(box.bottom<=box.height,`${label}: ${selector} fora da primeira dobra${withError?' depois do erro':''} (${box.bottom} > ${box.height})`);
 }
}

(async()=>{
 const {child,port,folder}=await startServer();
 const origin=`http://127.0.0.1:${port}`;
 const results=[],heights={};
 try{
  for(const [engine,width,height] of cases){
   const mobile=width<1024;
   const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{}:{channel:'chrome'});
   try{
    const context=await browser.newContext({viewport:{width,height},isMobile:mobile,hasTouch:mobile,reducedMotion:'reduce',locale:'pt-BR'});
    const page=await context.newPage(),errors=[],failed=[];
    const label=`${engine} ${width}`;
    const shoot=async options=>{
     const start=errors.length;await page.screenshot({...options,caret:'initial'});await page.waitForTimeout(50);
     const during=errors.splice(start);errors.push(...during.filter(text=>!/^Refused to apply a stylesheet/.test(text)));
    };
    page.on('pageerror',error=>errors.push(error.message));
    page.on('console',message=>{if(message.type()==='error')errors.push(message.text());});
    page.on('requestfailed',request=>failed.push(request.method()+' '+request.url()+' '+(request.failure()?.errorText||'')));
    page.on('response',response=>{if(response.status()>=400)failed.push(response.status()+' '+response.url());});
    const response=await page.goto(origin+'/');
    assert.equal(response.status(),200);
    assert.match(response.headers()['x-robots-tag'],/noindex/);
    await page.waitForLoadState('load');

    // Sem rolagem lateral da página.
    const overflow=await page.evaluate(()=>({doc:document.documentElement.scrollWidth,body:document.body.scrollWidth,width:innerWidth}));
    assert(overflow.doc<=overflow.width+1&&overflow.body<=overflow.width+1,`${label}: rolagem lateral ${JSON.stringify(overflow)}`);

    // Cabeçalho: uma linha só, nenhum texto da marca sobre os links ou o botão, e o botão de assinatura com 44 a 48 px.
    const header=await page.evaluate(()=>{
     const words=[],walker=document.createTreeWalker(document.querySelector('.site-header'),NodeFilter.SHOW_TEXT);
     while(walker.nextNode()){
      const node=walker.currentNode;if(!node.textContent.trim())continue;
      const range=document.createRange();range.selectNodeContents(node);
      for(const box of range.getClientRects())if(box.width>0)words.push({text:node.textContent.trim(),box,brand:!!node.parentElement.closest('.identity')});
     }
     const overlaps=[];
     for(const a of words)for(const b of words){
      if(!a.brand||b.brand)continue;
      const x=Math.min(a.box.right,b.box.right)-Math.max(a.box.left,b.box.left),y=Math.min(a.box.bottom,b.box.bottom)-Math.max(a.box.top,b.box.top);
      if(x>0.5&&y>0.5)overlaps.push(`${a.text} x ${b.text}`);
     }
     const identity=document.querySelector('.identity').getBoundingClientRect(),nav=document.querySelector('.site-header nav').getBoundingClientRect();
     const links=[...document.querySelectorAll('.site-header .nav-link')].filter(link=>link.getClientRects().length).map(link=>link.getClientRects().length);
     return {overlaps,gap:Math.round(nav.left-identity.right),button:Math.round(document.querySelector('.subscribe-small').getBoundingClientRect().height),links};
    });
    assert.deepEqual(header.overlaps,[],`${label}: marca sobre os links do cabeçalho`);
    assert(header.gap>=4,`${label}: marca encostada no menu (${header.gap} px)`);
    assert(header.button>=44&&header.button<=48,`${label}: botão de assinatura do cabeçalho com ${header.button} px de altura`);
    assert(header.links.every(lines=>lines===1),`${label}: link do cabeçalho quebrado em mais de uma linha`);

    // Primeira dobra no celular em pé: chamada, subtítulo e botão principal; a partir de 640 px de altura, também o topo do
    // cartão de números (em 320x568 ele começa logo abaixo da dobra).
    if(mobile&&height>width&&width<=430){
     const selectors=['#hero-title','.hero-description','.hero-actions .primary-button',...(height>=640?['.goal-card-value','.goal-card-percent']:[])];
     const fold=await page.evaluate(list=>Object.fromEntries(list.map(s=>[s,Math.round(document.querySelector(s).getBoundingClientRect().bottom)])),selectors);
     for(const [selector,bottom] of Object.entries(fold))assert(bottom<=height,`${label}: ${selector} fora da primeira dobra (${bottom} > ${height})`);
    }

    // Primeira dobra em uma tela só, com o notebook inteiro, e o leão da marca sem anel.
    await laptopFold(page,label,foldFits(width,height));
    await lionWithoutRing(page,label);
    assert.equal(await page.locator('.identity img').count(),2,`${label}: leão no cabeçalho e no rodapé`);

    // Texto de leitura com 14 px ou mais (etiquetas curtas com 12 px ou mais); alvos de toque com 44 px ou mais.
    const sizes=await page.evaluate(small=>{
     const tooSmall=[],targets=[];
     for(const element of document.querySelectorAll('body *')){
      if(!element.getClientRects().length||getComputedStyle(element).visibility==='hidden'||element.closest('[aria-hidden="true"]:not(.demo-hint)'))continue;
      const own=[...element.childNodes].some(node=>node.nodeType===3&&node.textContent.trim());
      if(!own||element.closest('#subscribe-status:empty'))continue;
      const size=parseFloat(getComputedStyle(element).fontSize),min=element.closest(small)?12:14;
      if(size<min)tooSmall.push(`${element.tagName}.${element.className} ${size}px`);
     }
     for(const element of document.querySelectorAll('a,button,summary')){
      if(!element.getClientRects().length||element.classList.contains('skip-link')||element.closest('p'))continue;
      const box=element.getBoundingClientRect();if(box.height<44||box.width<44)targets.push(`${element.tagName} "${element.textContent.trim().slice(0,30)}" ${Math.round(box.width)}x${Math.round(box.height)}`);
     }
     return {tooSmall,targets};
    },SMALL_LABELS);
    assert.deepEqual(sizes.tooSmall,[],`${label}: texto pequeno`);
    assert.deepEqual(sizes.targets,[],`${label}: alvo de toque pequeno`);

    if(engine==='webkit'&&(width===390||width===1440))await shoot({path:path.join(output,`landing-${width}-dobra.png`)});

    // Demonstração: as três imagens carregam; celular com rolagem lateral e encaixe, computador lado a lado.
    const images=page.locator('.demo-track img');
    assert.equal(await images.count(),3);
    for(let i=0;i<3;i++){
     await images.nth(i).evaluate(img=>img.scrollIntoView({block:'center',inline:'start'}));
     await page.waitForFunction(index=>{const img=document.querySelectorAll('.demo-track img')[index];return img.complete&&img.naturalWidth>0;},i,{timeout:10000});
    }
    const track=await page.evaluate(()=>{
     const track=document.querySelector('.demo-track'),style=getComputedStyle(track),tops=[...track.querySelectorAll('img')].map(img=>Math.round(img.getBoundingClientRect().top));
     return {snap:style.scrollSnapType,overflow:style.overflowX,scrolls:track.scrollWidth>track.clientWidth,tops,alts:[...track.querySelectorAll('img')].map(img=>img.alt)};
    });
    if(mobile){assert.match(track.snap,/x/);assert.equal(track.overflow,'auto');assert(track.scrolls,`${label}: a demonstração deveria rolar para o lado`);}
    else{assert.equal(track.scrolls,false);assert.equal(new Set(track.tops).size,1,`${label}: imagens lado a lado`);}
    for(const alt of track.alts){assert.match(alt,/dados fictícios/);assert.match(alt,/R\$|\d{2}\/\d{2}/);}
    await page.evaluate(()=>document.querySelector('.demo-track').scrollTo({left:0}));
    await page.evaluate(()=>window.scrollTo(0,0));
    const pageHeight=await page.evaluate(()=>document.documentElement.scrollHeight);
    heights[label]=pageHeight;
    if(engine==='webkit'&&(width===390||width===1440))await shoot({path:path.join(output,`landing-${width}-inteira.png`),fullPage:true});

    // Assinar o plano mensal: mostra a mensagem, não navega e não envia nada.
    const before=page.url();let navigations=0,requests=0;
    page.on('framenavigated',frame=>{if(frame===page.mainFrame())navigations++;});
    page.on('request',()=>requests++);
    const buttons=page.locator('[data-subscribe]');
    assert.equal(await buttons.count(),2);
    for(let i=0;i<2;i++){
     const button=buttons.nth(i);
     assert.equal(await button.evaluate(element=>element.tagName),'BUTTON');
     assert.match(await button.evaluate(element=>element.textContent.replace(/\s+/g,' ')),/Assinar o plano mensal/);
     assert.match(await button.innerText(),/Em breve/i);
     await page.evaluate(()=>{document.querySelector('#subscribe-status').textContent='';});
     await button.scrollIntoViewIfNeeded();await button.click();
     await page.waitForFunction(text=>document.querySelector('#subscribe-status').textContent===text,MESSAGE);
     await page.waitForFunction(()=>getComputedStyle(document.querySelector('#subscribe-status')).opacity==='1');
     const status=await button.evaluate(tapped=>{
      const element=document.querySelector('#subscribe-status'),box=element.getBoundingClientRect(),own=tapped.getBoundingClientRect();
      const covers=box.left<own.right&&own.left<box.right&&box.top<own.bottom&&own.top<box.bottom;
      return {role:element.getAttribute('role'),live:element.getAttribute('aria-live'),inside:box.left>=0&&box.right<=innerWidth&&box.top>=0&&box.bottom<=innerHeight,covers,background:getComputedStyle(element).backgroundColor};
     });
     assert.deepEqual(status,{role:'status',live:'polite',inside:true,covers:false,background:'rgb(255, 255, 255)'},`${label}: aviso do botão ${i}`);
    }
    // Teclado: o botão recebe foco e responde ao Enter.
    await page.evaluate(()=>{document.querySelector('#subscribe-status').textContent='';});
    await buttons.first().focus();await page.keyboard.press('Enter');
    await page.waitForFunction(text=>document.querySelector('#subscribe-status').textContent===text,MESSAGE);
    assert.equal(page.url(),before);assert.equal(navigations,0,`${label}: o botão de assinatura não pode navegar`);assert.equal(requests,0,`${label}: o botão de assinatura não pode enviar nada`);

    // Entrar leva ao formulário de e-mail e senha (página /entrar), e o link de volta leva à apresentação.
    await page.evaluate(()=>window.scrollTo(0,0));
    await page.locator('header a[href="/entrar"]').click();
    await page.waitForURL(origin+'/entrar');
    assert(await page.locator('#owner-email').isVisible(),`${label}: campo de e-mail visível`);
    assert.equal(await page.locator('#owner-email').getAttribute('type'),'email');
    assert.equal(await page.locator('#owner-email').getAttribute('autocomplete'),'username');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'owner-email',`${label}: foco no e-mail, o primeiro campo vazio`);
    assert(await page.locator('#owner-password').isVisible(),`${label}: campo de senha visível`);
    assert.equal(await page.locator('#owner-password').getAttribute('type'),'password');
    // Fonte de 16 px nos dois campos (o iOS não dá zoom) e altura de toque de 48 px.
    for(const id of ['owner-email','owner-password']){
     const box=await page.evaluate(id=>{const e=document.getElementById(id);return {font:getComputedStyle(e).fontSize,height:e.getBoundingClientRect().height};},id);
     assert.equal(box.font,'16px',`${label}: fonte de #${id}`);assert(box.height>=48,`${label}: altura de #${id} ${box.height}`);
    }
    await loginFold(page,label,false);
    await lionWithoutRing(page,label+' /entrar');
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`${label}: /entrar sem rolagem lateral`);
    {
     // Senha errada (fictícia): mensagem genérica, o e-mail fica, a senha sai e o foco volta para a senha, em todo tamanho.
     resetAttempts(folder);
     await page.locator('#owner-email').fill(acesso.email);
     await page.locator('#owner-password').fill('senha-ficticia-errada');
     await page.locator('.login-submit').click();
     await page.waitForSelector('#login-error:not([hidden])');
     assert.equal(await page.locator('#login-error').textContent(),'E-mail ou senha não conferem.');
     assert.equal(await page.evaluate(()=>document.activeElement.id),'owner-password');
     assert.equal(await page.locator('#owner-email').inputValue(),acesso.email,`${label}: o e-mail fica no campo`);
     assert.equal(await page.locator('#owner-password').inputValue(),'',`${label}: a senha sai do campo`);
     for(const id of ['owner-email','owner-password']){
      assert.equal(await page.locator('#'+id).getAttribute('aria-describedby'),'login-error');
      assert.equal(await page.locator('#'+id).getAttribute('aria-invalid'),'true');
     }
     // Depois do erro, a mensagem ocupa uma linha a mais: o botão continua na primeira dobra (celular deitado e 320x568).
     await loginFold(page,label,true);
     assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`${label}: /entrar sem rolagem lateral depois do erro`);
     if(engine==='webkit'&&(width===667||width===320))await shoot({path:path.join(output,`entrar-${width}x${height}-erro.png`)});
     if((width===667&&height===375)||(width===320&&height===568)){
      // Mensagens de duas linhas: o bloqueio depois de cinco erros e o servidor indisponível (503). O botão continua na
      // primeira dobra, com os rótulos e a mensagem visíveis.
      const submitWrong=async()=>{
       await page.locator('#owner-password').fill('senha-ficticia-errada');
       const answered=page.waitForResponse(r=>r.url()===origin+'/entrar'&&r.request().method()==='POST');
       await page.locator('.login-submit').click();await answered;
       await page.waitForFunction(()=>!document.querySelector('.login-submit').disabled);
      };
      for(let i=0;i<5;i++)await submitWrong();
      assert.equal(await page.locator('#login-error').textContent(),BLOCKED,`${label}: mensagem do bloqueio`);
      await loginFold(page,label+' (bloqueio)',true);
      resetAttempts(folder);
      await page.route(origin+'/entrar',route=>route.request().method()==='POST'?route.fulfill({status:503,contentType:'application/json',body:'{}'}):route.continue());
      await submitWrong();
      assert.equal(await page.locator('#login-error').textContent(),UNAVAILABLE,`${label}: mensagem do servidor indisponível`);
      await loginFold(page,label+' (503)',true);
      await page.unroute(origin+'/entrar');
      if(engine==='webkit')await shoot({path:path.join(output,`entrar-${width}x${height}-503.png`)});
     }
    }
    await page.locator('a.login-back').click();
    await page.waitForURL(origin+'/');
    {
     // A recusa da senha errada é esperada: o 400 e, no Chrome, o corpo dessa resposta abandonado ao sair da página.
     // Nos casos de duas linhas, também o 503 simulado do servidor indisponível.
     errors.splice(0,errors.length,...errors.filter(text=>!/400|503|Bad Request|Service Unavailable/.test(text)));
     failed.splice(0,failed.length,...failed.filter(text=>!/^(400 |503 |POST ).*\/entrar( net::ERR_ABORTED)?$/.test(text)));
    }
    assert.deepEqual(errors,[],`${label}: erros de script ou da CSP`);
    assert.deepEqual(failed,[],`${label}: requisições com falha`);
    results.push({engine,width,height,pageHeight,checks:['sem rolagem lateral','primeira dobra','texto e alvos','demonstração','assinatura','entrar']});
   }finally{await browser.close();}
  }
  // Primeira dobra nos tamanhos do pedido do dono, nos dois navegadores (captura da dobra no WebKit).
  for(const engine of ['webkit','chromium']){
   const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{}:{channel:'chrome'});
   try{
    for(const [width,height] of FOLD_SIZES){
     const mobile=width<1024,label=`${engine} ${width}x${height} (dobra)`;
     const context=await browser.newContext({viewport:{width,height},isMobile:mobile,hasTouch:mobile,reducedMotion:'reduce',locale:'pt-BR'});
     const page=await context.newPage(),errors=[];
     page.on('pageerror',error=>errors.push(error.message));
     assert.equal((await page.goto(origin+'/')).status(),200);
     await page.waitForLoadState('load');
     assert(foldFits(width,height),`${label}: tamanho do pedido fora da regra`);
     await laptopFold(page,label,true);
     await lionWithoutRing(page,label);
     assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`${label}: rolagem lateral`);
     if(engine==='webkit'){
      const start=errors.length;await page.screenshot({path:path.join(output,`landing-dobra-${width}x${height}.png`),caret:'initial'});errors.splice(start);
     }
     assert.deepEqual(errors,[],`${label}: erros de script`);
     results.push({engine,width,height,checks:['dobra em uma tela','notebook inteiro','entalhe','leão sem anel']});
     await context.close();
    }
   }finally{await browser.close();}
  }
  // Celular sem ficar muito mais comprido que o computador.
  const ratio=heights['webkit 390']/heights['webkit 1440'];
  assert(ratio<=1.5,`altura no celular ${heights['webkit 390']} px contra ${heights['webkit 1440']} px no computador (${ratio.toFixed(2)}x)`);
  fs.writeFileSync(path.join(output,'results.json'),JSON.stringify({cases:results,heights,ratio},null,2));
  console.log(JSON.stringify({cases:results.length,heights,ratio:Number(ratio.toFixed(2)),output}));
 }finally{child.kill();}
})().catch(error=>{console.error(error);process.exitCode=1;});
