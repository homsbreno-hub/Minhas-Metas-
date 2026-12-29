/* Peças comuns dos testes de navegador do Rei (#88): rei-identity, rei-bubbles e rei-badge.
 * Motores WebKit e Chrome, celular de 390 px e computador de 1440 px, temas claro e escuro. Só dados fictícios.
 * O servidor "real" (fixed_clock.py, base temporária, agente por regras) serve para a abertura do dia de verdade; o de
 * fixture.cjs (só leitura) para olhar a tela.
 */
const {webkit,chromium}=require('playwright');
const {spawn}=require('node:child_process');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const root=path.resolve(__dirname,'../..');
const ENGINES=['webkit','chromium'];
const SIZES=[{width:390,height:844,mobile:true},{width:1440,height:900,mobile:false}];
const THEMES=['claro','escuro'];

function launch(engine){return (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{headless:true}:{headless:true,channel:'chrome'});}

/* Contexto com o tamanho e o tema pedidos. O tema escuro é a preferência guardada no navegador, como em theme-and-toggle.cjs. */
async function context(browser,{width,height,mobile},theme,extra={}){
 const made=await browser.newContext({viewport:{width,height},isMobile:mobile,hasTouch:mobile,colorScheme:theme==='escuro'?'dark':'light',...extra});
 if(theme==='escuro')await made.addInitScript(()=>localStorage.setItem('meta-ui:theme','dark'));
 await made.addInitScript(pageHelpers);
 return made;
}

/* Lado da página: contraste WCAG entre duas cores CSS e a cor de fundo realmente pintada atrás de um elemento. */
function pageHelpers(){
 const parse=value=>{const m=String(value).match(/rgba?\(([^)]+)\)/);if(!m)return null;const [r,g,b,a=1]=m[1].split(/[ ,/]+/).filter(Boolean).map(Number);return {r,g,b,a};};
 const over=(top,bottom)=>({r:top.r*top.a+bottom.r*(1-top.a),g:top.g*top.a+bottom.g*(1-top.a),b:top.b*top.a+bottom.b*(1-top.a),a:1});
 const background=element=>{
  const layers=[];
  for(let node=element;node;node=node.parentElement){const color=parse(getComputedStyle(node).backgroundColor);if(color&&color.a>0){layers.push(color);if(color.a>=1)break;}}
  let result=parse(getComputedStyle(document.documentElement).backgroundColor)||{r:255,g:255,b:255,a:1};
  if(result.a<1)result=over(result,{r:255,g:255,b:255,a:1});
  for(const layer of layers.reverse())result=over(layer,result);
  return result;
 };
 const luminance=({r,g,b})=>{const c=[r,g,b].map(v=>{v/=255;return v<=.03928?v/12.92:((v+.055)/1.055)**2.4;});return .2126*c[0]+.7152*c[1]+.0722*c[2];};
 const ratio=(a,b)=>{const [x,y]=[luminance(a),luminance(b)].sort((m,n)=>n-m);return Math.round((x+.05)/(y+.05)*100)/100;};
 const textContrast=element=>{const back=background(element);return ratio(over(parse(getComputedStyle(element).color),back),back);};
 const visible=e=>{if(!e)return false;const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none';};
 window.__rei={parse,background,ratio,textContrast,visible};
}

async function until(page,predicate,arg,timeout=45000){
 const limit=Date.now()+timeout;
 while(!(await page.evaluate(predicate,arg))){if(Date.now()>limit)throw Error('Tempo esgotado esperando: '+predicate);await page.waitForTimeout(100);}
}

/* Painel carregado (e a celebração de marcos fechada, se abrir). */
async function loaded(page){
 await until(page,()=>typeof state!=='undefined'&&!!state&&document.querySelector('#hero-guaranteed')?.dataset.cents!==undefined);
 await page.waitForTimeout(250);
 if(await page.locator('#celebration-dialog').isVisible())await page.locator('#skip-celebration').click();
}

/* Servidor de verdade com relógio fixo e base temporária vazia (agente por regras, sem rede). */
function startRealServer(clock){
 const data=fs.mkdtempSync(path.join(os.tmpdir(),'metas-rei-'));
 const env={...process.env,META_AI_BACKEND:'rules'};delete env.OPENAI_API_KEY;delete env.OPENAI_MODEL;
 const child=spawn('python3',['tests/browser/fixed_clock.py',clock,'--port','0','--data',data,'--agent','rules'],{cwd:root,env,stdio:['ignore','pipe','pipe']});
 return new Promise((resolve,reject)=>{
  let out='',err='';const timer=setTimeout(()=>reject(Error('servidor não subiu: '+err)),20000);
  child.stdout.on('data',chunk=>{out+=chunk;const found=/http:\/\/127\.0\.0\.1:(\d+)/.exec(out);if(found){clearTimeout(timer);resolve({origin:found[0],close:()=>{child.kill();fs.rmSync(data,{recursive:true,force:true});}});}});
  child.stderr.on('data',chunk=>{err+=chunk;});child.on('exit',code=>{clearTimeout(timer);reject(Error('servidor saiu ('+code+'): '+err));});
 });
}

/* Coletor de conferências: cada falha vira uma linha; no fim, sai com erro se houver alguma. */
function checker(){
 const failures=[];let count=0;
 return {check:(ok,message)=>{count++;if(!ok)failures.push(message);},finish:(name,extra={})=>{
  console.log(JSON.stringify({teste:name,conferencias:count,falhas:failures.length,...extra}));
  if(failures.length){console.error(failures.join('\n'));process.exitCode=1;}
 }};
}

module.exports={root,ENGINES,SIZES,THEMES,launch,context,until,loaded,startRealServer,checker};
