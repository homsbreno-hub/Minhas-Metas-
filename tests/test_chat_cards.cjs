// Cartão de cancelamento do chat por regras (issue #24). Dados fictícios; sem navegador e sem rede.
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const p=require('../static/presentation.js');

const entry=(extra={})=>({id:'e1',source:'Bar Exemplo',label:'Registro fictício',amount_cents:18000,status:'received',received_on:'2026-12-18',received_date_exact:true,due_on:null,work_on:'2026-12-18',revision:0,income_category:'freelance',...extra});
const card=(extra={})=>({id:'p1',kind:'cancel_entry',status:'pending',entry_id:'e1',entry_revision:0,source:'Bar Exemplo',amount_cents:18000,entry_date:'2026-12-18',revision:0,...extra});

test('cartao de cancelamento: cinco estados a partir da proposta e do lancamento atual',()=>{
 assert.deepEqual(p.cancelProposalView(card(),entry()),{mode:'confirm',label:'Cancelar lançamento'});
 assert.deepEqual(p.cancelProposalView(card(),entry({revision:1})),{mode:'stale',label:'Este lançamento mudou ou já foi cancelado.'});
 assert.equal(p.cancelProposalView(card(),entry({status:'cancelled'})).mode,'stale');
 assert.equal(p.cancelProposalView(card(),undefined).mode,'stale');
 assert.deepEqual(p.cancelProposalView(card({status:'applied'}),entry({status:'cancelled',revision:1})),{mode:'cancelled',label:'Lançamento cancelado · histórico preservado'});
 assert.deepEqual(p.cancelProposalView(card({status:'applied'}),entry({revision:2})),{mode:'undone',label:'Cancelamento desfeito'});
 assert.deepEqual(p.cancelProposalView(card({status:'discarded'}),entry()),{mode:'kept',label:'Lançamento mantido'});
});
test('cartao de cancelamento nao altera a proposta nem o lancamento',()=>{
 const proposal=card(),row=entry(),before=JSON.stringify([proposal,row]);
 p.cancelProposalView(proposal,row);assert.equal(JSON.stringify([proposal,row]),before);
});

// Página mínima de mentira: só o necessário para montar o cartão e clicar nos botões.
function page(state){
 const element=(tag,cls,text)=>({tag,className:cls||'',textContent:text===undefined?'':text,children:[],dataset:{},disabled:false,
  classList:{add(name){this.owner.className+=' '+name;}},
  append(...items){for(const item of items)if(item&&typeof item==='object')item.parentNode=this;this.children.push(...items);},
  get childElementCount(){return this.children.length;},
  addEventListener(type,fn){this['on'+type]=fn;},remove(){},focus(){},
  querySelector(){return null;}});
 const node=(tag,cls,text)=>{const made=element(tag,cls,text);made.classList.owner=made;return made;};
 const calls={applied:[],posted:[],refreshed:0,toasts:[],edited:0};
 const sandbox={state,calls,node,MetaPresentation:p,document:{addEventListener(){}},console,
  cash:cents=>'R$ '+(cents/100).toFixed(2).replace('.',','),
  dateLabel:iso=>iso?iso.slice(8,10)+'/'+iso.slice(5,7):'A definir',
  statusBadge:presentation=>node('span','pill status-'+presentation.key,presentation.icon+' '+presentation.label),
  centralButton:(label,fn,primary=false)=>{const button=node('button','button'+(primary?' primary':''),label);button.click=fn;return button;},
  centralMoney:value=>Math.round(Number(String(value).replace(',','.'))*100),
  // Como o centralField real: o campo fica dentro de um <label>, que é o que se esconde.
  centralField:(root,label,type,value='')=>{calls.edited++;const wrap=node('label','field',label),input=node(type==='select'?'select':'input');input.label=label;input.value=value;wrap.append(input);root.append(wrap);return input;},
  applyCentralProposal:proposal=>calls.applied.push(proposal.id),
  api:async(route,data)=>{calls.posted.push([route,data]);return {};},
  refresh:async()=>{calls.refreshed++;},
  toast:message=>calls.toasts.push(message)};
 vm.createContext(sandbox);
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/assistant.js'),'utf8'),sandbox);
 return sandbox;
}
const flat=root=>[root,...root.children.flatMap(flat)];
const texts=root=>flat(root).map(n=>n.textContent).filter(Boolean);
const buttons=root=>flat(root).filter(n=>n.tag==='button');

test('cartao pendente mostra o lancamento atual, pede confirmacao e nao oferece edicao',async()=>{
 const sandbox=page({date:'2026-12-23',ledger:[entry()]}),proposal=card(),root=sandbox.renderStructuredProposal(proposal);
 const shown=texts(root);
 for(const piece of ['Cancelar lançamento','Nada muda até você confirmar. O histórico é preservado.','Bar Exemplo','R$ 180,00','Registro fictício','Recebido em 18/12','Trabalho 18/12'])assert(shown.includes(piece),piece);
 assert.deepEqual(buttons(root).map(b=>b.textContent),['Cancelar lançamento','Manter']);
 assert(buttons(root)[0].className.includes('danger'));
 assert.equal(sandbox.calls.applied.length+sandbox.calls.posted.length,0,'montar o cartão não envia nada');
 buttons(root)[0].click();assert.deepEqual(sandbox.calls.applied,['p1']);
 await buttons(root)[1].click();assert.deepEqual(JSON.parse(JSON.stringify(sandbox.calls.posted)),[['/api/discard',{id:'p1'}]]);assert.equal(sandbox.calls.refreshed,1);
 sandbox.editProposalInline(root,proposal,[]);assert.equal(sandbox.calls.edited,0);assert.equal(flat(root).some(n=>n.tag==='form'),false);
});
test('cartao pendente de valor a receber mostra a previsao e data importada mostra so o mes',()=>{
 const planned=page({date:'2026-12-23',ledger:[entry({status:'pending',received_on:null,due_on:'2027-01-05'})]}).renderStructuredProposal(card());
 assert(texts(planned).includes('Pagamento previsto 05/01/2027'),'data de outro ano aparece com o ano');
 const sameYear=page({date:'2026-12-23',ledger:[entry({status:'pending',received_on:null,due_on:'2026-12-30'})]}).renderStructuredProposal(card());
 assert(texts(sameYear).includes('Pagamento previsto 30/12'));
 const imported=page({date:'2026-12-23',ledger:[entry({received_date_exact:false,work_on:null})]}).renderStructuredProposal(card());
 assert(texts(imported).some(t=>/^Recebido em \d{2}\/2026$/.test(t)),texts(imported).join(' | '));
});
test('cartao desatualizado so pode ser descartado',()=>{
 for(const ledger of [[entry({revision:3})],[entry({status:'cancelled'})],[]]){
  const sandbox=page({date:'2026-12-23',ledger}),root=sandbox.renderStructuredProposal(card());
  assert(texts(root).includes('Este lançamento mudou ou já foi cancelado.'));
  assert(texts(root).includes('R$ 180,00'));
  assert.deepEqual(buttons(root).map(b=>b.textContent),['Descartar']);
  assert.equal(sandbox.calls.applied.length,0);
 }
});
test('cartao resolvido mostra so o resultado, sem botoes',()=>{
 const cases=[[card({status:'applied'}),entry({status:'cancelled',revision:1}),'Lançamento cancelado · histórico preservado'],
  [card({status:'applied'}),entry({revision:2}),'Cancelamento desfeito'],[card({status:'discarded'}),entry(),'Lançamento mantido']];
 for(const [proposal,row,label] of cases){
  const root=page({date:'2026-12-23',ledger:[row]}).renderStructuredProposal(proposal);
  assert(texts(root).some(t=>t.includes(label)),label);assert.deepEqual(buttons(root),[]);
 }
});
test('nome da origem entra como texto, nunca como marcacao',()=>{
 const sandbox=page({date:'2026-12-23',ledger:[entry({source:'<img src=x onerror=alert(1)>'})]}),root=sandbox.renderStructuredProposal(card());
 assert(texts(root).includes('<img src=x onerror=alert(1)>'));
 assert.equal(flat(root).some(n=>n.tag==='img'),false);
});
test('cartoes de lancamento: Confirmar, Corrigir e o link Descartar (#88; Rei 3, B5)',()=>{
 const sandbox=page({date:'2026-12-23',ledger:[],workplaces:[],active_shift:null});
 const root=sandbox.renderStructuredProposal({id:'p2',kind:'payment',status:'pending',source:'Bar Exemplo',amounts:['180.00'],date:'2026-12-22',income_category:'freelance',label:'Recebimento informado no chat',revision:0});
 assert.deepEqual(buttons(root).map(b=>b.textContent),['Confirmar','Corrigir','Descartar']);
 assert(texts(root).includes('Lançamento'));assert(texts(root).includes('Freelance recebido · só entra ao confirmar'));
 assert.equal(buttons(root)[2].className,'button link-button','Descartar tem cara de link');
 const tickets=sandbox.renderStructuredProposal({id:'p3',kind:'tickets',status:'pending',amounts:['152.00'],photo_ids:[],ticket_refs:[],revision:0});
 assert(texts(tickets).includes('Comandas do turno'));
});
test('cartao de lancamento mostra o tipo de renda e a data com ano quando nao e o ano de hoje',()=>{
 const sandbox=page({date:'2026-12-23',ledger:[],workplaces:[],active_shift:null});
 const salary=sandbox.renderStructuredProposal({id:'p4',kind:'payment',status:'pending',source:'Empresa Fictícia',amounts:['300.00'],date:'2026-12-22',income_category:'salary',label:'Recebimento informado no chat',revision:0});
 assert(texts(salary).includes('Tipo de renda: Salário'),texts(salary).join(' | '));
 assert(texts(salary).includes('Data 22/12'));
 const pending=sandbox.renderStructuredProposal({id:'p5',kind:'pending',status:'pending',source:'Bar Exemplo',amounts:['250.00'],date:'2027-01-05',work_date:'2026-12-20',income_category:'freelance',label:'Trabalho informado no chat',revision:0});
 for(const piece of ['Tipo de renda: Freelance','Trabalho 20/12','Pagamento previsto 05/01/2027'])assert(texts(pending).includes(piece),piece);
 const project=sandbox.renderStructuredProposal({id:'p6',kind:'scheduled',status:'pending',source:'Empresa Fictícia',amounts:['900.00'],date:'2026-12-28',income_category:'project',label:'Trabalho agendado pelo chat',revision:0});
 assert(texts(project).includes('Tipo de renda: Projeto'));
 const shift=sandbox.renderStructuredProposal({id:'p7',kind:'start',status:'pending',date:'2026-12-23',start_time:'18:10',revision:0});
 assert.equal(texts(shift).some(t=>t.startsWith('Tipo de renda')),false,'turno não tem tipo de renda');
});
test('editar o cartao permite trocar o tipo de renda e envia a mudanca',async()=>{
 const sandbox=page({date:'2026-12-23',ledger:[],workplaces:[],active_shift:null});
 const proposal={id:'p8',kind:'payment',status:'pending',source:'Empresa Fictícia',amounts:['300.00'],date:'2026-12-22',income_category:'salary',label:'Recebimento informado no chat',revision:2};
 const root=sandbox.renderStructuredProposal(proposal);
 sandbox.editProposalInline(root,proposal,['300.00']);
 const form=flat(root).find(n=>n.tag==='form'),select=flat(form).find(n=>n.tag==='select');
 assert.equal(select.label,'Tipo de renda');
 assert.deepEqual(select.children.map(o=>[o.value,o.textContent]),[['salary','Salário'],['project','Projeto'],['freelance','Freelance']]);
 assert.equal(select.value,'salary','começa no tipo da proposta');
 select.value='freelance';
 await form.onsubmit({preventDefault(){}});
 const [route,data]=JSON.parse(JSON.stringify(sandbox.calls.posted))[0];
 assert.equal(route,'/api/proposal-edit');assert.equal(data.id,'p8');assert.equal(data.revision,2);assert.equal(data.changes.income_category,'freelance');
 const receive=sandbox.renderStructuredProposal({id:'p9',kind:'receive',status:'pending',entry_id:'e1',date:'2026-12-22',revision:0});
 sandbox.editProposalInline(receive,{id:'p9',kind:'receive',status:'pending',entry_id:'e1',date:'2026-12-22',revision:0},[]);
 assert.equal(flat(receive).some(n=>n.tag==='select'),false,'confirmar um pagamento existente não muda o tipo');
});
test('editar cartao por horas mostra as horas e so as envia quando mudam',async()=>{
 // Revisão: o editor só tinha o valor; editar a descrição apagava as horas do lançamento.
 const sandbox=page({date:'2026-12-23',ledger:[],workplaces:[],active_shift:null});
 const proposal={id:'p10',kind:'pending',status:'pending',source:'Cliente Exemplo',amounts:['280.00'],hours:'3:30',date:'2026-12-24',income_category:'project',label:'Projeto a receber',revision:1};
 const root=sandbox.renderStructuredProposal(proposal);
 sandbox.editProposalInline(root,proposal,['280.00']);
 const form=flat(root).find(n=>n.tag==='form'),hours=flat(form).find(n=>n.label==='Horas trabalhadas');
 assert.equal(hours.value,'3:30');
 flat(form).find(n=>n.label==='Descrição').value='Etapa 1';
 await form.onsubmit({preventDefault(){}});
 let data=JSON.parse(JSON.stringify(sandbox.calls.posted)).pop()[1];
 assert.equal('hours' in data.changes,false,'horas iguais não vão');assert.equal(data.changes.label,'Etapa 1');
 hours.value='4';await form.onsubmit({preventDefault(){}});
 data=JSON.parse(JSON.stringify(sandbox.calls.posted)).pop()[1];
 assert.equal(data.changes.hours,'4');
 const plain={id:'p11',kind:'pending',status:'pending',source:'Bar Exemplo',amounts:['100.00'],date:'2026-12-24',income_category:'freelance',label:'x',revision:0};
 const other=sandbox.renderStructuredProposal(plain);sandbox.editProposalInline(other,plain,['100.00']);
 assert.equal(flat(other).some(n=>n.label==='Horas trabalhadas'),false,'cartão por valor não mostra horas');
});
test('issue #46: aviso dos dados enviados a IA fica em Ajustes e diz o que vai na chamada',()=>{
 const source=fs.readFileSync(path.join(__dirname,'../static/assistant.js'),'utf8');
 assert(source.includes('a conversa recente (incluindo mensagens já respondidas por regras e cartões em aberto)'));
 assert(source.includes('e o contexto das metas'));
 assert(source.includes('O assistente só propõe: você confere e confirma no cartão antes de qualquer valor entrar nas metas.'));
 assert.equal(source.includes('ela só recebe a mensagem quando as regras não entendem'),false);
});
test('issue #46: o chat nao cita IA no cabecalho, sem faixa, sem "Saiba mais" e sem o dialogo "Sobre seus dados"',()=>{
 const read=name=>fs.readFileSync(path.join(__dirname,'../static',name),'utf8');
 for(const name of ['assistant.js','app.js','index.html','experience.js','style.css','experience.css','display-mode.css','display-mode.js']){
  const source=read(name);
  for(const banned of ['sem IA','Saiba mais','Sobre seus dados','privacy-dialog','chat-note','nada é enviado a serviços de IA','renderAssistantPrivacy'])
   assert.equal(source.includes(banned),false,name+' ainda tem '+banned);
 }
 assert(read('app.js').includes("offline:'Responde na hora'"),'subtítulo só "Responde na hora" (Rei 3, C13; antes "Assistente por regras")');
 assert(read('index.html').includes('<h2 id="chat-title">Rei · parceiro de metas</h2>'),'o nome do chat fica');
});
test('issue #46: bloco de Ajustes so existe com a IA configurada',()=>{
 const source=fs.readFileSync(path.join(__dirname,'../static/assistant.js'),'utf8');
 const start=source.indexOf('function renderAssistantDataNotice(){');assert(start>=0);
 let depth=0,end=start;for(let i=source.indexOf('{',start);i<source.length;i++){if(source[i]==='{')depth++;else if(source[i]==='}'&&--depth===0){end=i+1;break;}}
 const made=[];let dashboard;
 const element=(tag,cls,text)=>{const e={tag,className:cls||'',textContent:text||'',children:[],dataset:{},hidden:false,attributes:{},parent:null,
  append(...items){for(const item of items){item.parent=this;this.children.push(item);}},before(item){item.parent=this.parent;this.parent.children.splice(this.parent.children.indexOf(this),0,item);},
  remove(){if(this.parent)this.parent.children.splice(this.parent.children.indexOf(this),1);this.parent=null;},setAttribute(k,v){this.attributes[k]=v;}};made.push(e);return e;};
 const find=(root,id)=>{if(root.id===id)return root;for(const child of root.children){const hit=find(child,id);if(hit)return hit;}return null;};
 const sandbox={state:null,node:element,document:{body:{dataset:{view:'settings'}},querySelector:sel=>sel==='.dashboard'?dashboard:null},$:id=>find(dashboard,id)};
 vm.createContext(sandbox);vm.runInContext(source.slice(start,end),sandbox);
 const text=e=>[e.textContent,...e.children.map(text)].join(' ');
 dashboard=element('main','dashboard');const cloud=element('section','panel cloud-device');cloud.id='cloud-device';dashboard.append(cloud);
 for(const state of [null,{ai_available:false}]){sandbox.state=state;sandbox.renderAssistantDataNotice();assert.equal(find(dashboard,'assistant-data'),null,'sem IA, nada aparece');}
 sandbox.state={ai_available:true};sandbox.renderAssistantDataNotice();sandbox.renderAssistantDataNotice();
 const block=find(dashboard,'assistant-data');assert(block,'com IA, o bloco existe');
 assert.equal(dashboard.children.filter(c=>c.id==='assistant-data').length,1,'um bloco só, mesmo renderizando duas vezes');
 assert.equal(block.dataset.view,'settings');assert.equal(block.hidden,false);
 assert.equal(dashboard.children.indexOf(block),dashboard.children.indexOf(cloud)-1,'antes de "Computador emprestado?"');
 assert.match(text(block),/Dados enviados à IA/);assert.match(text(block),/vão para a OpenAI a mensagem, as fotos, a conversa recente/);
 assert.doesNotMatch(text(block),/sem IA|Se houver IA configurada/);
 sandbox.document.body.dataset.view='home';sandbox.state={ai_available:false};sandbox.renderAssistantDataNotice();
 assert.equal(find(dashboard,'assistant-data'),null,'IA desligada: o bloco sai');
 sandbox.state={ai_available:true};sandbox.renderAssistantDataNotice();assert.equal(find(dashboard,'assistant-data').hidden,true,'fora de Ajustes, escondido');
});
test('atalhos do assistente: nenhum nome de empresa fixo e nenhum envio ao montar',()=>{
 const source=fs.readFileSync(path.join(__dirname,'../static/assistant.js'),'utf8');
 for(const label of ['Lançar recebimento','Quanto falta?','A receber','Últimos lançamentos','Cancelar último','Enviar comandas'])assert(source.includes("label:'"+label+"'"),label);
 assert.equal(/RT166|A\+|Felhen|NetEasy|Codex/.test(source),false);
 assert.equal(/Resumo da semana/.test(source),false);
});

// Edição do cartão: só vai no envio o que a pessoa mudou, e a data do trabalho só existe para freelance (ou quando o cartão já tem).
const editor=(proposal,state={date:'2026-12-23',ledger:[],workplaces:[],active_shift:null})=>{
 const sandbox=page(state),root=sandbox.renderStructuredProposal(proposal);
 sandbox.editProposalInline(root,proposal,proposal.amounts||[]);
 const form=flat(root).find(n=>n.tag==='form'),field=label=>flat(form).find(n=>n.label===label);
 const submit=async()=>{await form.onsubmit({preventDefault(){}});return JSON.parse(JSON.stringify(sandbox.calls.posted)).pop()[1].changes;};
 return {sandbox,form,field,submit};
};
test('salario agendado sem data do trabalho: corrigir so o valor nao inventa um dia de trabalho',async()=>{
 const {form,field,submit}=editor({id:'s1',kind:'scheduled',status:'pending',source:'Empresa Fictícia',amounts:['2800.00'],date:'2027-01-05',income_category:'salary',label:'Salário programado',revision:0});
 const work=field('Data do trabalho');
 assert.equal(work.required,false);assert.equal(work.disabled,true);assert.equal(work.parentNode.hidden,true,'o campo fica escondido');
 flat(form).find(n=>n.tag==='textarea').value='3000.00';
 assert.deepEqual(await submit(),{amounts:['3000.00']});
});
test('trocar o tipo para Freelance mostra e envia a data do trabalho; voltar para Salario esconde de novo',async()=>{
 const {field,submit}=editor({id:'s2',kind:'scheduled',status:'pending',source:'Empresa Fictícia',amounts:['900.00'],date:'2026-12-28',income_category:'project',label:'Projeto programado',revision:1});
 const select=field('Tipo de renda'),work=field('Data do trabalho');
 select.value='freelance';select.onchange();
 assert.equal(work.required,true);assert.equal(work.disabled,false);assert.equal(work.parentNode.hidden,false);
 work.value='2026-12-27';
 assert.deepEqual(await submit(),{income_category:'freelance',work_date:'2026-12-27'});
 select.value='salary';select.onchange();
 assert.equal(work.disabled,true);assert.equal(work.parentNode.hidden,true);
});
test('cartao que ja tem data do trabalho continua com o campo, e ele so vai no envio se mudar',async()=>{
 const {field,submit}=editor({id:'s3',kind:'scheduled',status:'pending',source:'Bar Exemplo',amounts:['250.00'],date:'2026-12-30',work_date:'2026-12-28',income_category:'freelance',label:'Trabalho agendado pelo chat',revision:0});
 const work=field('Data do trabalho');assert.equal(work.required,true);assert.equal(work.disabled,false);
 assert.deepEqual(await submit(),{});
 work.value='2026-12-29';assert.deepEqual(await submit(),{work_date:'2026-12-29'});
});
test('trocar so a origem nao grava o tipo adivinhado pela origem antiga',async()=>{
 const {field,submit}=editor({id:'s4',kind:'payment',status:'pending',source:'Felhen',amounts:['500.00'],date:'2026-12-22',income_category:'salary',label:'Recebimento informado no chat',revision:0});
 const source=field('Empresa / origem'),select=field('Tipo de renda');
 source.value='Bar Novo Fictício';source.oninput();
 assert.equal(select.value,'freelance','o tipo acompanha a origem corrigida');
 assert.deepEqual(await submit(),{source:'Bar Novo Fictício',income_category:'freelance'});
});
test('tipo escolhido de proposito nao muda quando a origem e corrigida, e nao vai no envio',async()=>{
 const state={date:'2026-12-23',ledger:[{source:'Cliente Fictício',status:'received',income_category:'project'}],workplaces:[],active_shift:null};
 const {field,submit}=editor({id:'s5',kind:'payment',status:'pending',source:'Cliente Ficticio',amounts:['700.00'],date:'2026-12-22',income_category:'project',label:'Recebimento informado no chat',revision:0},state);
 const source=field('Empresa / origem'),select=field('Tipo de renda');
 source.value='Cliente Fictício';source.oninput();
 assert.equal(select.value,'project');
 assert.deepEqual(await submit(),{source:'Cliente Fictício'});
 const other=editor({id:'s6',kind:'payment',status:'pending',source:'Cliente Novo',amounts:['700.00'],date:'2026-12-22',income_category:'project',label:'Recebimento informado no chat',revision:0});
 other.field('Empresa / origem').value='Cliente Novo Ltda';other.field('Empresa / origem').oninput();
 assert.equal(other.field('Tipo de renda').value,'project','projeto escolhido para uma empresa sem histórico continua projeto');
});
test('trocar o tipo na mao e depois a origem mantem o tipo escolhido',async()=>{
 const {field,submit}=editor({id:'s7',kind:'payment',status:'pending',source:'Felhen',amounts:['500.00'],date:'2026-12-22',income_category:'salary',label:'Recebimento informado no chat',revision:0});
 field('Tipo de renda').value='project';field('Tipo de renda').onchange();
 field('Empresa / origem').value='Outra Empresa';field('Empresa / origem').oninput();
 assert.deepEqual(await submit(),{source:'Outra Empresa',income_category:'project'});
});

// Atalhos que enviam: mandam o próprio texto, como os botões de resposta, sem apagar o que a pessoa já tinha digitado.
function assistantPanel(){
 const element=(tag,cls,text)=>{const made={tag,className:cls||'',textContent:text===undefined?'':text,children:[],dataset:{},style:{},value:'',
  append(...items){this.children.push(...items);},prepend(...items){this.children.unshift(...items);},before(...items){this.siblings=(this.siblings||[]).concat(items);},
  setAttribute(){},addEventListener(type,fn){this['on'+type]=fn;},focus(){this.focused=true;},click(){this.clicked=(this.clicked||0)+1;},
  requestSubmit(){this.submitted=(this.submitted||0)+1;},close(){},showModal(){},querySelector(){return element('div');}};return made;};
 const ids={},$=id=>ids[id]||(ids[id]=element('div')),sent=[],buttons=[];
 ids['message-input']=element('textarea');
 const sandbox={$,node:element,template:()=>element('dialog'),state:null,console,MetaPresentation:p,
  document:{addEventListener(){},querySelector:()=>element('nav'),body:element('body')},
  centralButton:(label,fn)=>{const b=element('button','button',label);b.click=fn;buttons.push(b);return b;},
  sendChat:(value,photos)=>{sent.push([value,photos]);},toggleAssistant(){},showView(){}};
 vm.createContext(sandbox);
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/assistant.js'),'utf8'),sandbox);
 sandbox.initializeAssistant();
 return {input:ids['message-input'],form:$('chat-form'),photo:$('photo-input'),sent,button:label=>buttons.find(b=>b.textContent===label)};
}
test('atalho que envia nao troca o rascunho digitado e nao envia as fotos anexadas',()=>{
 const panel=assistantPanel();
 panel.input.value='recebi 180 do bar ex';
 for(const [label,text] of [['Fazer um registro','fazer um registro'],['Quanto falta?','quanto falta?'],['A receber','o que tenho a receber?'],['Cancelar último','cancela o último lançamento']]){
  panel.sent.length=0;panel.button(label).click();
  assert.equal(panel.sent.length,1,label);assert.equal(panel.sent[0][0],text,label);
  assert.equal(panel.sent[0][1],undefined,'sem as fotos anexadas ao rascunho');
  assert.equal(panel.input.value,'recebi 180 do bar ex',label+' preserva o rascunho');
 }
 assert.equal(panel.form.submitted,undefined,'o formulário do rascunho não é enviado');
 panel.button('Lançar recebimento').click();assert.equal(panel.input.value,'Recebi R$ … de … em …','o atalho de preencher continua preenchendo');
 assert.equal(panel.sent.length,1);
});

test('bateria 3 (decisao 8): o cartao de recebimento usado de verdade mostra o parcial e acompanha a edicao do valor',()=>{
 // A+ Gastronomia com R$ 200 a receber; "recebi 150" → cartão "receive" com 150: R$ 150 recebidos, R$ 50 continuam a receber. Editado
 // para 180: R$ 20 continuam. Maior (250): o que entrou e o previsto.
 const pending=entry({id:'a1',source:'A+ Gastronomia',amount_cents:20000,status:'pending',received_on:null,due_on:'2026-12-23'});
 const sandbox=page({date:'2026-12-24',ledger:[pending]});
 const receive=amount=>({id:'r1',kind:'receive',status:'pending',entry_id:'a1',amounts:[amount],date:'2026-12-24',revision:0});
 assert(texts(sandbox.renderStructuredProposal(receive('150.00'),true)).includes('R$ 150,00 recebidos, R$ 50,00 continuam a receber'));
 assert(texts(sandbox.renderStructuredProposal(receive('180.00'))).includes('R$ 180,00 recebidos, R$ 20,00 continuam a receber'));
 assert(texts(sandbox.renderStructuredProposal(receive('250.00'))).includes('R$ 250,00 recebidos (eram R$ 200,00 previstos)'));
 // Valor igual ao previsto: o cliente e o valor inteiro recebido, sem restante nem "eram" (caso que estava em test_clients.cjs
 // sobre a versão antiga do cartão, em app.js, removida na limpeza da #16).
 const same=texts(sandbox.renderStructuredProposal(receive('200.00')));
 assert(same.includes('A+ Gastronomia')&&same.includes('R$ 200,00 recebidos'),same.join(' | '));
 assert(!same.some(t=>/continuam|eram/.test(t)),same.join(' | '));
 assert.equal(sandbox.receiveResult(pending,'170'),'R$ 170,00 recebidos, R$ 30,00 continuam a receber','a linha acompanha o valor digitado');
});

test('bateria 4: o cartao com valor maior numa linha de trabalho com outros a receber diz que o que passa vai para eles',()=>{
 // Base de 80 e diferença de 30 do mesmo trabalho (job); cartão "receive" na diferença com 50: 30 quitam a linha e 20 vão para a base.
 const diff=entry({id:'d1',source:'RT166',amount_cents:3000,status:'pending',received_on:null,due_on:'2026-12-20',job:'b1'});
 const base=entry({id:'b1',source:'RT166',amount_cents:8000,status:'pending',received_on:null,due_on:'2026-12-20',job:'b1'});
 const sandbox=page({date:'2026-12-24',ledger:[base,diff]});
 // A leitura do valor é a da tela de verdade (central.js), também para "2.000".
 const source=fs.readFileSync(path.join(__dirname,'../static/central.js'),'utf8');
 vm.runInContext(source.match(/function centralMoney\(value\)\{[^\n]*\}/)[0],sandbox);
 assert.equal(sandbox.receiveResult(diff,'50'),'R$ 50,00 recebidos: R$ 30,00 quitam esta linha e R$ 20,00 vão para os outros a receber do mesmo trabalho');
 assert.equal(sandbox.receiveResult(diff,'20'),'R$ 20,00 recebidos, R$ 10,00 continuam a receber nesta linha; o trabalho fica com R$ 90,00 a receber');
 const big=entry({id:'g1',source:'A+',amount_cents:250000,status:'pending',received_on:null});
 assert.equal(sandbox.receiveResult(big,'2.000'),'R$ 2000,00 recebidos, R$ 500,00 continuam a receber');
});

test('bateria 5: cartao com valor menor numa linha de trabalho com outros a receber diz o total do trabalho',()=>{
 const diff=entry({id:'d1',source:'RT166',amount_cents:4000,status:'pending',received_on:null,due_on:'2026-12-20',job:'b1'});
 const base=entry({id:'b1',source:'RT166',amount_cents:8000,status:'pending',received_on:null,due_on:'2026-12-20',job:'b1'});
 const sandbox=page({date:'2026-12-24',ledger:[base,diff]});
 assert.equal(sandbox.receiveResult(diff,'20'),'R$ 20,00 recebidos, R$ 20,00 continuam a receber nesta linha; o trabalho fica com R$ 100,00 a receber');
});
test('editar o cartao mostra o valor no formato brasileiro e so envia o valor quando muda (issue #89)',async()=>{
 const sandbox=page({date:'2026-12-23',ledger:[],workplaces:[],active_shift:null});
 const proposal={id:'p20',kind:'payment',status:'pending',source:'Empresa Fictícia',amounts:['1250.50'],date:'2026-12-22',income_category:'freelance',label:'Recebimento informado no chat',revision:0};
 const root=sandbox.renderStructuredProposal(proposal);
 sandbox.editProposalInline(root,proposal,['1250.50']);
 let form=flat(root).find(n=>n.tag==='form');const area=flat(form).find(n=>n.tag==='textarea');
 assert.equal(area.value,'1.250,50');assert.equal(area.dataset.money,'','campo ligado à formatação');assert.equal(area.inputMode,'decimal');
 // Sem mexer no valor: "Salvar revisão" não manda amounts (o rascunho do servidor fica com o texto dele).
 await form.onsubmit({preventDefault(){}});
 let [,data]=JSON.parse(JSON.stringify(sandbox.calls.posted))[0];assert.equal('amounts' in data.changes,false);
 // Valor trocado: vai o texto do campo, que o servidor lê com os centavos certos.
 area.value='2.000,05';await form.onsubmit({preventDefault(){}});
 [,data]=JSON.parse(JSON.stringify(sandbox.calls.posted))[1];assert.deepEqual(data.changes.amounts,['2.000,05']);
 assert.equal(p.moneyCents(data.changes.amounts[0]),200005);
 // Comandas: uma por linha, formatadas ao sair do campo (sem formatação tecla a tecla).
 const tickets={id:'p21',kind:'tickets',status:'pending',amounts:['1500.00','12.50'],revision:0};
 const troot=sandbox.renderStructuredProposal(tickets);sandbox.editProposalInline(troot,tickets,['1500.00','12.50']);
 const tarea=flat(troot).find(n=>n.tag==='textarea');assert.equal(tarea.value,'1.500,00\n12,50');assert.equal(tarea.dataset.moneyLines,'');assert.equal('money' in tarea.dataset,false);
 // Turno com valor fechado: aparece formatado e, sem mudança, não vai no envio.
 const start={id:'p22',kind:'start',status:'pending',date:'2026-12-23',start_time:'18:10',fixed_amount:'1800.00',workplace_id:'',revision:0};
 const sroot=sandbox.renderStructuredProposal(start);sandbox.editProposalInline(sroot,start,[]);
 form=flat(sroot).find(n=>n.tag==='form');const fixed=flat(form).find(n=>n.label==='Valor fechado (R$), se pagar por trabalho');
 assert.equal(fixed.value,'1.800,00');const before=sandbox.calls.posted.length;await form.onsubmit({preventDefault(){}});
 [,data]=JSON.parse(JSON.stringify(sandbox.calls.posted))[before];assert.equal('fixed_amount' in data.changes,false);
});
