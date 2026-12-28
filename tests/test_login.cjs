// Página /entrar: e-mail e senha (issue #80) e o motivo dado pelo servidor chegam à tela. Sem navegador e sem rede;
// e-mail e senha fictícios.
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');

const EMAIL='pessoa@exemplo.invalid',PASSWORD='senha-ficticia-123';
function loginPage(response,{email=EMAIL,prefilled=''}={}){
 const focused=[];
 const element=name=>({name,hidden:true,disabled:false,value:'',textContent:'',attributes:{},focus(){focused.push(name);},
  setAttribute(key,value){this.attributes[key]=value;},removeAttribute(key){delete this.attributes[key];},
  addEventListener(type,fn){this['on'+type]=fn;}});
 const form=element('form'),emailInput=element('email'),input=element('password'),error=element('error'),button=element('button'),visited=[],sent=[];
 emailInput.value=prefilled;
 form.querySelector=()=>button;
 const nodes={'#owner-login':form,'#owner-email':emailInput,'#owner-password':input,'#login-error':error};
 const sandbox={console,document:{querySelector:selector=>nodes[selector]},window:{location:{hash:'',replace:url=>visited.push(url)}},
  // ``response``: uma resposta para todo envio ou uma lista, uma por envio. ``sent`` guarda também as marcas de erro dos
  // campos no momento do envio.
  fetch:async(url,options)=>{sent.push({url,body:JSON.parse(options.body),marks:[emailInput,input].map(field=>({...field.attributes})),errorHidden:error.hidden});
   const current=Array.isArray(response)?response.shift():response;
   if(current==='offline')throw new (vm.runInContext('TypeError',sandbox))('sem rede');return current;}};  // erro de rede do próprio navegador da página
 vm.createContext(sandbox);
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/login.js'),'utf8'),sandbox);
 const opening=[...focused];
 return {opening,submit:async()=>{emailInput.value=email;input.value=PASSWORD;focused.length=0;await form.onsubmit({preventDefault(){},submitter:button});
  return {error,input,emailInput,visited,sent:sent.map(({url,body})=>({url,body})),sentWithMarks:sent,focused:[...focused]};}};
}
const reply=(status,body)=>({ok:status<400,status,json:async()=>{if(body instanceof Error)throw body;return body;}});

test('entrar: envia e-mail e senha; no erro, a senha sai do campo e o e-mail fica',async()=>{
 const {error,input,emailInput,sent,visited,focused}=await loginPage(reply(400,{error:'E-mail ou senha não conferem.'})).submit();
 assert.deepEqual(sent,[{url:'/entrar',body:{email:EMAIL,password:PASSWORD}}]);
 assert.equal(error.textContent,'E-mail ou senha não conferem.');assert.equal(error.hidden,false);
 assert.equal(input.value,'','a senha sai do campo');assert.equal(emailInput.value,EMAIL,'o e-mail fica para corrigir');
 for(const field of [emailInput,input]){
  assert.equal(field.attributes['aria-invalid'],'true',field.name);assert.equal(field.attributes['aria-describedby'],'login-error',field.name);
 }
 assert.deepEqual(focused,['password'],'com o e-mail preenchido, o foco volta para a senha');assert.deepEqual(visited,[]);
});
test('entrar: foco no primeiro campo vazio ao abrir e, no erro sem e-mail, no e-mail',async()=>{
 assert.deepEqual(loginPage(reply(200,{ok:true})).opening,['email']);
 assert.deepEqual(loginPage(reply(200,{ok:true}),{prefilled:EMAIL}).opening,['password'],'gerenciador de senhas já preencheu o e-mail');
 const {focused}=await loginPage(reply(400,{error:'E-mail ou senha não conferem.'}),{email:'  '}).submit();
 assert.deepEqual(focused,['email']);
});
test('entrar: nova tentativa limpa a marca de erro dos dois campos',async()=>{
 // Primeiro envio erra e marca os dois campos; o segundo, que entra, tem de chegar ao servidor já sem a marca e sem a
 // mensagem, e a página fica sem marca nenhuma.
 const page=loginPage([reply(400,{error:'E-mail ou senha não conferem.'}),reply(200,{ok:true})]);
 const first=await page.submit();
 for(const field of [first.emailInput,first.input]){
  assert.equal(field.attributes['aria-invalid'],'true',field.name+': o primeiro envio marca o erro');
  assert.equal(field.attributes['aria-describedby'],'login-error',field.name);
 }
 assert.equal(first.error.hidden,false);
 const second=await page.submit();
 const [,during]=second.sentWithMarks;
 assert.deepEqual(during.marks,[{},{}],'no segundo envio, os dois campos já saíram sem aria-invalid e aria-describedby');
 assert.equal(during.errorHidden,true,'a mensagem do erro anterior some ao tentar de novo');
 for(const field of [second.emailInput,second.input]){
  assert.equal(field.attributes['aria-invalid'],undefined,field.name);assert.equal(field.attributes['aria-describedby'],undefined,field.name);
 }
 assert.deepEqual(second.visited,['/']);
});
test('entrar: o motivo do servidor (muitas tentativas ao mesmo tempo, bloqueio) aparece em vez do texto geral',async()=>{
 for(const reason of ['Há muitas tentativas de entrada ao mesmo tempo. Aguarde alguns segundos e tente novamente.','Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.']){
  const {error,input,visited}=await loginPage(reply(400,{error:reason})).submit();
  assert.equal(error.textContent,reason);assert.equal(error.hidden,false);assert.equal(input.value,'','a senha sai do campo');
  assert.equal(input.attributes['aria-invalid'],'true');assert.deepEqual(visited,[]);
 }
});
test('entrar: sem motivo legivel fica o texto geral; erro do servidor e falta de conexao tem os proprios textos',async()=>{
 const general='E-mail ou senha não conferem. Após várias tentativas, aguarde 15 minutos.';
 assert.equal((await loginPage(reply(400,new SyntaxError('corpo inválido'))).submit()).error.textContent,general);
 assert.equal((await loginPage(reply(400,{error:''})).submit()).error.textContent,general);
 assert.equal((await loginPage(reply(400,{})).submit()).error.textContent,general);
 assert.equal((await loginPage(reply(500,{error:'detalhe interno'})).submit()).error.textContent,'O servidor está indisponível. Aguarde e tente entrar novamente.');
 assert.equal((await loginPage('offline').submit()).error.textContent,'Não foi possível conectar ao servidor. Confira sua conexão e tente entrar novamente.');
 assert.deepEqual((await loginPage(reply(200,{ok:true})).submit()).visited,['/']);
});
