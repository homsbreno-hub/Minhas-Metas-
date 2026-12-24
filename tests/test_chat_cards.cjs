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
  append(...items){this.children.push(...items);},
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
  centralField:(root,label,type,value='')=>{calls.edited++;const input=node(type==='select'?'select':'input');input.label=label;input.value=value;root.append(input);return input;},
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
test('cartoes de lancamento continuam com Confirmar, Editar e Descartar',()=>{
 const sandbox=page({date:'2026-12-23',ledger:[],workplaces:[],active_shift:null});
 const root=sandbox.renderStructuredProposal({id:'p2',kind:'payment',status:'pending',source:'Bar Exemplo',amounts:['180.00'],date:'2026-12-22',income_category:'freelance',label:'Recebimento informado no chat',revision:0});
 assert.deepEqual(buttons(root).map(b=>b.textContent),['Confirmar','Editar','Descartar']);
 assert(texts(root).includes('Novo recebimento'));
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
test('aviso de privacidade diz o que vai para a IA quando ela e chamada',()=>{
 const source=fs.readFileSync(path.join(__dirname,'../static/assistant.js'),'utf8');
 assert(source.includes('a conversa recente (incluindo mensagens já respondidas por regras e cartões em aberto)'));
 assert(source.includes('nessa chamada vai também a conversa recente'));
 assert.equal(source.includes('ela só recebe a mensagem quando as regras não entendem'),false);
});
test('atalhos do assistente: nenhum nome de empresa fixo e nenhum envio ao montar',()=>{
 const source=fs.readFileSync(path.join(__dirname,'../static/assistant.js'),'utf8');
 for(const label of ['Lançar recebimento','Quanto falta?','A receber','Últimos lançamentos','Cancelar último','Enviar comandas'])assert(source.includes("label:'"+label+"'"),label);
 assert.equal(/RT166|A\+|Felhen|NetEasy|Codex/.test(source),false);
 assert.equal(/Resumo da semana/.test(source),false);
});
