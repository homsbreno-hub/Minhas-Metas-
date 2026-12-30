// Aviso com "Desfazer" depois de um recebimento (static/central.js, centralImpact; #88, 3.14.0): com o recebido do mês na meta
// do mês, "Meta de <mês> batida." no lugar de "Faltam R$ 0,00 para fechar <mês>."; previsto não conta. Dados fictícios; sem
// navegador e sem rede (mesmo documento falso de test_clients.cjs).
const test=require('node:test'),assert=require('node:assert/strict');
const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');

function fakeElement(tag='div'){
 const n={tag,className:'',textContent:'',value:'',label:'',hidden:false,required:false,disabled:false,children:[],dataset:{},style:{},listeners:{},attributes:{},open:false,
  append(...items){n.children.push(...items);},replaceChildren(...items){n.children=items;},addEventListener(type,fn){n.listeners[type]=fn;},setAttribute(k,v){n.attributes[k]=v;},removeAttribute(){},
  validationMessage:'',setCustomValidity(text){n.validationMessage=text;},
  closest(){return n.wrapper||(n.wrapper=fakeElement('label'));},showModal(){n.open=true;},close(){n.open=false;},focus(){},select(){},remove(){},after(){},reset(){},contains(){return false;},
  classList:{add(name){n.className+=' '+name;},remove(){},contains(){return false;}},querySelector(){return null;},querySelectorAll(){return [];},
  get options(){return n.children;}};
 return n;
}
function screen(state){
 const elements={};
 const document={getElementById:id=>elements[id]||(elements[id]=fakeElement()),createElement:tag=>fakeElement(tag),addEventListener(){},querySelectorAll:()=>[],querySelector:()=>null,body:fakeElement('body')};
 const context=vm.createContext({document,initialState:state,console,setInterval(){},setTimeout(){},clearTimeout(){},fetch:()=>new Promise(()=>{}),structuredClone,crypto:{randomUUID:()=>'chave'},
  prefersReducedMotion:()=>true,presentToast(){},renderExperience(){},showView(){},showSyncError(){},toggleAssistant(){},addEventListener(){}});
 context.window=context;
 for(const file of ['presentation.js','central.js','work.js','app.js'])vm.runInContext(fs.readFileSync(path.join(__dirname,'..','static',file),'utf8'),context,{filename:file});
 vm.runInContext('state=initialState',context);
 return {run:code=>vm.runInContext(code,context)};
}
const row={id:'e1',source:'Bar Exemplo',label:'Registro fictício',amount_cents:100000,status:'received',received_on:'2026-12-20',income_category:'freelance'};
const base=extra=>({date:'2026-12-20',month:'2026-12',month_end:'2026-12-31',goal_start:'2026-10-08',deadline:'2026-12-31',goal_cents:3000000,owner:'Pessoa fictícia',
 workplaces:[],schedule:[],ledger:[row],due:[],pending_proposals:[],messages:[],active_shift:null,
 monthly_target_cents:800000,monthly_received_cents:0,monthly_pending_cents:0,monthly_gap_cents:800000,...extra});
// cash() usa o espaço fixo do Intl entre "R$" e o número; aqui ele vira espaço comum para comparar o texto.
const notice=state=>screen(state).run("centralImpact({action:'receive',id:'e1'})").replace(/\u00a0/g,' ');

test('recebido do mês igual à meta: "Meta de dezembro batida."',()=>{
 assert.equal(notice(base({monthly_received_cents:800000,monthly_gap_cents:0})),'R$ 1.000,00 confirmado. Meta de dezembro batida.');
});
test('recebido do mês acima da meta: "Meta de dezembro batida."',()=>{
 assert.equal(notice(base({monthly_received_cents:900000,monthly_gap_cents:0})),'R$ 1.000,00 confirmado. Meta de dezembro batida.');
});
test('abaixo da meta: continua dizendo quanto falta',()=>{
 assert.equal(notice(base({monthly_received_cents:700000,monthly_gap_cents:100000})),'R$ 1.000,00 confirmado. Faltam R$ 1.000,00 para fechar dezembro.');
});
// D5 (Rei 2, 3.15.0): falta = meta menos recebido; o a receber do mês vem numa frase à parte e nunca zera a falta.
test('falta zerada só com o previsto: não diz que a meta foi batida e mostra o a receber à parte',()=>{
 const text=notice(base({monthly_received_cents:700000,monthly_pending_cents:100000,monthly_gap_cents:0}));
 assert.equal(text,'R$ 1.000,00 confirmado. Faltam R$ 1.000,00 para fechar dezembro. R$ 1.000,00 a receber.');
 assert.doesNotMatch(text,/batida/);
});
test('D5: falta pela meta menos o recebido, com o a receber à parte e sem frase de a receber quando é zero',()=>{
 assert.equal(notice(base({monthly_received_cents:500000,monthly_pending_cents:200000,monthly_gap_cents:100000})),'R$ 1.000,00 confirmado. Faltam R$ 3.000,00 para fechar dezembro. R$ 2.000,00 a receber.');
 assert.equal(notice(base({monthly_received_cents:500000,monthly_pending_cents:0,monthly_gap_cents:300000})),'R$ 1.000,00 confirmado. Faltam R$ 3.000,00 para fechar dezembro.');
});
test('sem meta do mês: o texto de sempre, sem "batida"',()=>{
 const text=notice(base({monthly_target_cents:0,monthly_received_cents:900000,monthly_gap_cents:null}));
 assert.match(text,/^R\$ 1\.000,00 confirmado\. Mais um passo na sua meta de /);
 assert.doesNotMatch(text,/batida/);
});
