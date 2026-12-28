/* Entrar e sair do painel no navegador, com o cloud_app.py de verdade (issue #11).
 * Uso, a partir da raiz do repositório (mesmo Playwright de tests/browser/landing.cjs):
 *   NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/login-saida.cjs
 * Base, senha e pasta temporárias e fictícias; o servidor escuta só em 127.0.0.1. Nenhum dado real.
 * Em WebKit e Chrome, celular (390 px, "Sair" em "Empresas e ajustes") e computador (1440 px, "Sair" no cabeçalho):
 * - o cabeçalho mostra o "como quer ser chamado" do usuário (users.preferred_name, diferente de config.json['owner']) ao
 *   entrar e depois de uma ação que devolve o estado (meta mensal pelo diálogo da tela);
 * - o diálogo "Sair da sua conta?" diz que, para voltar, é preciso entrar com o e-mail e a senha (3.10.0);
 * - com a sessão válida, "Sair" encerra a sessão e leva à apresentação, como antes, e mantém o aparelho conhecido;
 * - com a sessão já vencida no servidor, "Sair" leva à tela de senha, limpa o cookie e não mostra "Não foi possível sair";
 * - depois de sair, e-mail e senha corretos entram de novo;
 * - "Sair e esquecer este aparelho", no fim de "Empresas e ajustes" (também no celular, onde display-mode.css reordena as
 *   seções), pede confirmação, sai e apaga o cookie do aparelho.
 */
const {webkit,chromium}=require('playwright');
const {spawn,execFileSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),readline=require('node:readline');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const PASSWORD='senha-apenas-ficticia-123',EMAIL='pessoa@exemplo.invalid';  // fictícios
// O apelido do usuário 1 é diferente do nome de config.json: o cabeçalho tem de mostrar o do usuário (issue #80).
const CONFIG_OWNER='Pessoa fictícia',NICKNAME='Apelido de teste';
const output=process.env.SAIDA_QA_OUTPUT||'/tmp/minhas-metas-saida-qa';  // capturas do bloco "Este aparelho", para conferir a olho
fs.mkdirSync(output,{recursive:true});

const SERVER=`
import copy,hashlib,json,sys,tempfile
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import make_server,WSGIRequestHandler,WSGIServer
sys.path.insert(0,${JSON.stringify(root)})
from domain import Store
from cloud_app import CloudApplication
class Quiet(WSGIRequestHandler):
    def log_message(self,*args):pass
# O painel pede uns vinte arquivos de uma vez: um servidor de uma linha só, com fila de 5, recusa conexões no Chrome.
class Threaded(ThreadingMixIn,WSGIServer):
    daemon_threads=True
    request_queue_size=64
config=json.loads(Path(${JSON.stringify(path.join(root,'config.example.json'))}).read_text());config.update(owner=${JSON.stringify(CONFIG_OWNER)},seed=[],schedule=[])
folder=Path(tempfile.mkdtemp(prefix='metas-saida-'))
Store(folder,copy.deepcopy(config));(folder/'config.json').write_text(json.dumps(config))
# owner-auth.json e o usuário 1 fictícios (issue #80), pelo mesmo helper dos testes Python.
sys.path.insert(0,${JSON.stringify(path.join(root,'tests'))})
import acesso_ficticio
acesso_ficticio.criar_acesso(folder,${JSON.stringify(EMAIL)},${JSON.stringify(PASSWORD)},${JSON.stringify(NICKNAME)})
holder={}
# O WebKit não guarda cookie Secure (nem com o prefixo __Host-) em http://127.0.0.1. Só neste teste, o nome e o Secure
# são trocados na ida e na volta; os atributos verdadeiros do cookie são conferidos em tests/test_login_limit.py.
def plain_cookies(env,start):
    env=dict(env);env['HTTP_COOKIE']=env.get('HTTP_COOKIE','').replace('metas-local-','__Host-metas-')
    def adapted(status,headers,*rest):
        return start(status,[(k,v.replace('__Host-metas-','metas-local-').replace('; Secure','')) if k=='Set-Cookie' else (k,v) for k,v in headers],*rest)
    return holder['app'](env,adapted)
server=make_server('127.0.0.1',0,plain_cookies,server_class=Threaded,handler_class=Quiet)
holder['app']=CloudApplication(folder,f'http://127.0.0.1:{server.server_port}',allow_insecure_local=True)
print(json.dumps({'port':server.server_port,'folder':str(folder)}),flush=True)
server.serve_forever()
`;

function startServer(){
 const child=spawn('python3',['-c',SERVER],{cwd:root,stdio:['ignore','pipe','inherit']});
 return new Promise((resolve,reject)=>{
  child.once('exit',code=>reject(Error('servidor local terminou: '+code)));
  readline.createInterface({input:child.stdout}).once('line',line=>resolve({child,...JSON.parse(line)}));
 });
}
// Vence todas as sessões no banco de acesso, como se as 12 horas tivessem passado.
const expireSessions=folder=>execFileSync('python3',['-c','import sqlite3,sys\nwith sqlite3.connect(sys.argv[1]) as db:db.execute("UPDATE sessions SET expires=0")',path.join(folder,'access.sqlite3')]);

const cases=[['webkit',390,844],['webkit',1440,900],['chromium',360,780],['chromium',390,844],['chromium',1440,900]];

(async()=>{
 const {child,port,folder}=await startServer();
 const origin=`http://127.0.0.1:${port}`,results=[];
 try{
  for(const [engine,width,height] of cases){
   const mobile=width<1024,label=`${engine} ${width}`;
   const browser=await (engine==='webkit'?webkit:chromium).launch(engine==='webkit'?{}:{channel:'chrome'});
   try{
    const context=await browser.newContext({viewport:{width,height},isMobile:mobile,hasTouch:mobile,reducedMotion:'reduce',locale:'pt-BR'});
    const page=await context.newPage(),errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    // No Chrome, o corpo da resposta de POST /entrar (e de /sair) é abandonado quando a página já navega: esperado, como em landing.cjs.
    page.on('requestfailed',request=>{const text=request.method()+' '+request.url()+' '+(request.failure()?.errorText||'');if(!/^POST \S+\/(entrar|sair) net::ERR_ABORTED$/.test(text))errors.push('falhou: '+text);});
    const toasts=[];
    await page.exposeFunction('__saidaToast',text=>toasts.push(text));
    const session=async()=>(await context.cookies(origin)).find(cookie=>cookie.name==='metas-local-session');
    const deviceCookie=async()=>(await context.cookies(origin)).find(cookie=>cookie.name==='metas-local-device');
    const enter=async()=>{
     await page.goto(origin+'/entrar');
     await page.locator('#owner-email').fill(EMAIL);
     await page.locator('#owner-password').fill(PASSWORD);
     await page.locator('.login-submit').click();
     await page.waitForURL(origin+'/');
     await page.waitForSelector('body.cloud-owner',{state:'attached'});
     assert(await session(),`${label}: a entrada deveria criar a sessão`);
     // Registra qualquer aviso que aparecer (o texto de "Não foi possível sair" vem por toast).
     await page.evaluate(()=>{const original=window.toast;window.toast=(text,error)=>{window.__saidaToast(String(text));return original(text,error);};});
    };
    const exit=async()=>{
     if(mobile&&await page.locator('.view-nav [data-open-view="settings"]').isVisible())await page.locator('.view-nav [data-open-view="settings"]').click();
     const button=mobile?page.locator('#mobile-account button:not([id])',{hasText:'Sair'}):page.locator('.top-actions>button:not([id])',{hasText:'Sair'});
     await button.click();
     // Desde a 3.10.0 a entrada pede e-mail e senha: o diálogo de sair diz isso, como os outros textos novos.
     assert.equal(await page.locator('#mobile-confirm-dialog p').textContent(),'Para voltar ao painel será preciso entrar de novo com seu e-mail e sua senha.',`${label}: texto do diálogo "Sair da sua conta?"`);
     await page.locator('#mobile-confirm-dialog .mobile-confirm-yes').click();
    };

    // 0. Cabeçalho com o apelido de users.preferred_name, ao entrar e depois de uma ação que devolve o estado inteiro (a meta
    // mensal, pelo diálogo da tela: a resposta traz 'state' e a tela o troca).
    await enter();
    const greeting=()=>page.evaluate(()=>({brand:document.getElementById('brand-owner').textContent,greeting:document.getElementById('greeting')?.textContent||''}));
    assert.deepEqual(await greeting(),{brand:NICKNAME+'!',greeting:'Vamos juntos, '+NICKNAME+'.'},`${label}: cabeçalho ao entrar`);
    const month=await page.evaluate(()=>(state.monthly_available_months||[])[0]);
    assert(month,`${label}: nenhum mês disponível para a meta mensal`);
    await page.evaluate(month=>openMonthlyGoal(month),month);
    await page.locator('#monthly-goal-amount').fill(String(1000+width)+',00');
    const answered=page.waitForResponse(response=>response.url()===origin+'/api/monthly-goal');
    await page.locator('#monthly-goal-form [type=submit]').click();
    const body=await (await answered).json();
    assert.equal(body.state?.owner,NICKNAME,`${label}: o estado devolvido pela ação traz o apelido`);
    await page.waitForFunction(()=>!document.getElementById('monthly-goal-dialog').open);
    assert.deepEqual(await greeting(),{brand:NICKNAME+'!',greeting:'Vamos juntos, '+NICKNAME+'.'},`${label}: cabeçalho depois da ação`);
    assert(!(await page.locator('.topbar').innerText()).includes(CONFIG_OWNER),`${label}: o nome de config.json não aparece no cabeçalho`);

    // 1. Sessão válida: sai e vai para a apresentação.
    await exit();
    await page.waitForURL(origin+'/');
    await page.waitForSelector('.site-header');
    assert.equal(await session(),undefined,`${label}: o cookie da sessão deveria sair`);
    const device=(await deviceCookie())?.value;
    assert(device,`${label}: "Sair" deveria manter o aparelho conhecido`);

    // 2. Sessão vencida no servidor: sair leva à senha, sem aviso de falha.
    await enter();
    expireSessions(folder);
    await exit();
    await page.waitForURL(origin+'/entrar',{timeout:5000});
    assert(await page.locator('#owner-email').isVisible()&&await page.locator('#owner-password').isVisible(),`${label}: a tela de e-mail e senha deveria aparecer`);
    assert.equal(await session(),undefined,`${label}: o cookie vencido deveria ser limpo`);
    assert.deepEqual(toasts.filter(text=>/sair/i.test(text)),[],`${label}: não deveria aparecer "Não foi possível sair"`);

    // 3. E-mail e senha corretos entram de novo.
    await page.locator('#owner-email').fill(EMAIL);
    await page.locator('#owner-password').fill(PASSWORD);
    await page.locator('.login-submit').click();
    await page.waitForURL(origin+'/');
    await page.waitForSelector('body.cloud-owner',{state:'attached'});
    assert.equal((await deviceCookie())?.value,device,`${label}: entrar de novo no mesmo aparelho mantém o cookie dele`);

    // 4. Sair e esquecer este aparelho: em "Empresas e ajustes", com confirmação no próprio bloco.
    await page.locator('.view-nav [data-open-view="settings"]').click();
    // O bloco é o último de Ajustes na ordem em que aparece na tela, no celular e no computador.
    const order=await page.evaluate(()=>[...document.querySelectorAll('.dashboard>*')].filter(e=>!e.hidden&&e.getClientRects().length&&getComputedStyle(e).display!=='none')
     .sort((a,b)=>a.getBoundingClientRect().top-b.getBoundingClientRect().top).map(e=>e.id||e.className));
    assert.equal(order[order.length-1],'cloud-device',`${label}: "Computador emprestado?" deveria ser o último bloco de Ajustes (${order.join(' | ')})`);
    const forget=page.locator('#forget-device');
    await forget.scrollIntoViewIfNeeded();
    const size=await forget.evaluate(button=>{const box=button.getBoundingClientRect();return {height:box.height,font:parseFloat(getComputedStyle(button).fontSize),overflow:document.documentElement.scrollWidth>innerWidth+1};});
    assert(size.height>=44&&size.font>=14&&!size.overflow,`${label}: botão de esquecer confortável e sem rolagem lateral (${JSON.stringify(size)})`);
    if(engine==='webkit')await page.locator('#cloud-device').screenshot({path:path.join(output,`aparelho-${width}.png`)});
    await forget.click();
    if(engine==='webkit')await page.locator('#cloud-device').screenshot({path:path.join(output,`aparelho-${width}-confirmar.png`)});
    assert(await page.locator('#forget-device-yes').isVisible(),`${label}: a confirmação deveria aparecer`);
    await page.locator('#forget-device-no').click();
    assert(await forget.isVisible(),`${label}: "Cancelar" volta ao botão`);
    assert(await session(),`${label}: cancelar não sai`);
    await forget.click();await page.locator('#forget-device-yes').click();
    await page.waitForURL(origin+'/');
    await page.waitForSelector('.site-header');
    assert.equal(await session(),undefined,`${label}: esquecer também encerra a sessão`);
    assert.equal(await deviceCookie(),undefined,`${label}: o cookie do aparelho deveria sair`);
    assert.deepEqual(errors,[],`${label}: erros de script`);
    results.push({engine,width,botaoEsquecer:{altura:Math.round(size.height),fonte:size.font},checks:['apelido no cabeçalho','sair com sessão válida','sair com sessão vencida','entrar de novo','sair e esquecer']});
   }finally{await browser.close();}
  }
  console.log(JSON.stringify({cases:results.length,results}));
 }finally{child.kill();}
})().catch(error=>{console.error(error);process.exitCode=1;});
