// Página /entrar: o motivo dado pelo servidor chega à tela. Sem navegador e sem rede; senha fictícia.
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');

function loginPage(response){
 const element=()=>({hidden:true,disabled:false,value:'',textContent:'',attributes:{},focus(){},
  setAttribute(name,value){this.attributes[name]=value;},removeAttribute(name){delete this.attributes[name];},
  addEventListener(type,fn){this['on'+type]=fn;}});
 const form=element(),input=element(),error=element(),button=element(),visited=[];
 form.querySelector=()=>button;
 const nodes={'#owner-login':form,'#owner-password':input,'#login-error':error};
 const sandbox={console,document:{querySelector:selector=>nodes[selector]},window:{location:{hash:'',replace:url=>visited.push(url)}},
  fetch:async()=>{if(response==='offline')throw new (vm.runInContext('TypeError',sandbox))('sem rede');return response;}};  // erro de rede do próprio navegador da página
 vm.createContext(sandbox);
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/login.js'),'utf8'),sandbox);
 return {submit:async()=>{input.value='senha-ficticia-123';await form.onsubmit({preventDefault(){},submitter:button});return {error,input,visited};}};
}
const reply=(status,body)=>({ok:status<400,status,json:async()=>{if(body instanceof Error)throw body;return body;}});

test('entrar: o motivo do servidor (muitas tentativas ao mesmo tempo, bloqueio) aparece em vez de "confira sua senha"',async()=>{
 for(const reason of ['Há muitas tentativas de entrada ao mesmo tempo. Aguarde alguns segundos e tente novamente.','Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.']){
  const {error,input,visited}=await loginPage(reply(400,{error:reason})).submit();
  assert.equal(error.textContent,reason);assert.equal(error.hidden,false);assert.equal(input.value,'','a senha sai do campo');
  assert.equal(input.attributes['aria-invalid'],'true');assert.deepEqual(visited,[]);
 }
});
test('entrar: sem motivo legivel fica o texto geral; erro do servidor e falta de conexao tem os proprios textos',async()=>{
 const general='Não foi possível entrar. Confira sua senha; após várias tentativas, aguarde 15 minutos.';
 assert.equal((await loginPage(reply(400,new SyntaxError('corpo inválido'))).submit()).error.textContent,general);
 assert.equal((await loginPage(reply(400,{error:''})).submit()).error.textContent,general);
 assert.equal((await loginPage(reply(400,{})).submit()).error.textContent,general);
 assert.equal((await loginPage(reply(500,{error:'detalhe interno'})).submit()).error.textContent,'O servidor está indisponível. Aguarde e tente entrar novamente.');
 assert.equal((await loginPage('offline').submit()).error.textContent,'Não foi possível conectar ao servidor. Confira sua conexão e tente entrar novamente.');
 assert.deepEqual((await loginPage(reply(200,{ok:true})).submit()).visited,['/']);
});
