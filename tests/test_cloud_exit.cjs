// Botão "Sair" do painel na hospedagem (static/cloud.js): sessão vencida também sai e leva à senha. Sem navegador e sem rede.
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');

function panel(response){
 const listeners={},toasts=[],visited=[],requests=[];
 const element=()=>({children:[],className:'',textContent:'',disabled:false,hidden:false,dataset:{},id:'',append(...children){this.children.push(...children);},
  setAttribute(){},focus(){},addEventListener(type,fn){this['on'+type]=fn;}});
 const actions=element(),dashboard=element();
 const sandbox={console,api:async()=>({}),toast:(text,error)=>toasts.push([text,!!error]),
  window:{location:{replace:url=>visited.push(url)}},
  document:{body:{dataset:{view:'settings'},classList:{contains:()=>false,add(){}}},querySelector:selector=>({'.top-actions':actions,'.dashboard':dashboard})[selector]||null,
   createElement:()=>element(),addEventListener:(type,fn)=>{listeners[type]=fn;}},
  fetch:async(url,options)=>{requests.push([url,options.method,options.headers['X-Meta-Request']]);if(response==='offline')throw new (vm.runInContext('TypeError',sandbox))('sem rede');return response;}};
 vm.createContext(sandbox);
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/cloud.js'),'utf8'),sandbox);
 listeners.DOMContentLoaded();
 const exit=actions.children.find(child=>child.textContent==='Sair');
 const block=dashboard.children.find(child=>child.id==='cloud-device'),find=id=>{const walk=node=>node.id===id?node:(node.children||[]).map(walk).find(Boolean);return walk(block);};
 return {block,find,requests,visited,exit:async()=>{await exit.onclick();return {visited,toasts,requests,disabled:exit.disabled};}};
}
const reply=(status,body)=>({ok:status<400,status,json:async()=>{if(body instanceof Error)throw body;return body;}});

test('sair: com a sessão válida vai para a apresentação, como antes',async()=>{
 const result=await panel(reply(200,{ok:true})).exit();
 assert.deepEqual(result.visited,['/']);assert.deepEqual(result.toasts,[]);
 assert.deepEqual(result.requests,[['/sair','POST','1']]);
});
test('sair: com a sessão já vencida vai para a tela de senha, sem "Não foi possível sair"',async()=>{
 assert.deepEqual((await panel(reply(200,{ok:true,next:'/entrar'})).exit()).visited,['/entrar']);
 const old=await panel(reply(401,{error:'Entre no seu painel para alterar registros.'})).exit();  // servidor anterior a esta correção
 assert.deepEqual(old.visited,['/entrar']);assert.deepEqual(old.toasts,[]);
});
test('sair: destino desconhecido ou corpo ilegível ficam na apresentação',async()=>{
 assert.deepEqual((await panel(reply(200,{ok:true,next:'https://outro.test/'})).exit()).visited,['/']);
 assert.deepEqual((await panel(reply(200,new SyntaxError('corpo inválido'))).exit()).visited,['/']);
});
test('sair: falha do servidor ou da rede avisa e deixa tentar de novo',async()=>{
 for(const response of [reply(500,{}),reply(503,{error:'ocupado'}),reply(403,{}),'offline']){
  const result=await panel(response).exit();
  assert.deepEqual(result.visited,[]);assert.deepEqual(result.toasts,[['Não foi possível sair. Tente novamente.',true]]);assert.equal(result.disabled,false);
 }
});
test('sair e esquecer: fica em "Empresas e ajustes", pede confirmação no próprio bloco e usa a rota própria',async()=>{
 const page=panel(reply(200,{ok:true}));
 assert.equal(page.block.dataset.view,'settings');assert.equal(page.block.hidden,false);
 const forget=page.find('forget-device'),yes=page.find('forget-device-yes'),no=page.find('forget-device-no'),confirm=yes&&page.block.children.find(child=>child.children.includes(yes));
 assert.equal(forget.textContent,'Sair e esquecer este aparelho');assert.equal(confirm.hidden,true);
 forget.onclick();assert.deepEqual([forget.hidden,confirm.hidden],[true,false]);assert.deepEqual(page.requests,[],'nada é enviado antes de confirmar');
 no.onclick();assert.deepEqual([forget.hidden,confirm.hidden],[false,true]);assert.deepEqual(page.requests,[]);
 forget.onclick();await yes.onclick();
 assert.deepEqual(page.requests,[['/sair-e-esquecer','POST','1']]);assert.deepEqual(page.visited,['/']);
 const expired=panel(reply(200,{ok:true,next:'/entrar'}));expired.find('forget-device').onclick();await expired.find('forget-device-yes').onclick();
 assert.deepEqual(expired.visited,['/entrar']);
});
test('sair (sem esquecer) continua usando /sair',async()=>{
 assert.deepEqual((await panel(reply(200,{ok:true})).exit()).requests,[['/sair','POST','1']]);
});
