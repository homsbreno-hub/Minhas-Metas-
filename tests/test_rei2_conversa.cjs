/* Rei 2 (3.15.0), S6: conversa incremental, agrupamento, bom dia vivo, "valores de HH:MM", cartão que mudou, "Visão atual" (D5,
 * P13) e o selo com número. Página de mentira com insertBefore (como o navegador), sem rede; só dados fictícios. */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const p=require('../static/presentation.js');
const SOURCE=fs.readFileSync(path.join(__dirname,'../static/assistant.js'),'utf8');

class El{
 constructor(tag,cls,text){this.tag=tag;this.tagName=String(tag).toUpperCase();this.className=cls||'';this.own=text===undefined?'':String(text);this.children=[];this.parentElement=null;
  this.dataset={};this.attributes={};this.style={};this.shown=true;const self=this;
  this.classList={add(...n){for(const c of n)if(!self.classes().includes(c))self.className=(self.className+' '+c).trim();},remove(...n){self.className=self.classes().filter(c=>!n.includes(c)).join(' ');},contains:c=>self.classes().includes(c)};}
 classes(){return this.className.split(/\s+/).filter(Boolean);}
 get textContent(){return this.children.length?this.children.map(c=>c.textContent).join(''):this.own;}
 set textContent(value){this.own=String(value);for(const c of this.children)c.parentElement=null;this.children=[];}
 get childElementCount(){return this.children.length;}
 insertBefore(item,ref){if(item.parentElement)item.remove();const at=ref?this.children.indexOf(ref):-1;if(ref&&at<0)throw Error('ref fora do pai');
  if(at<0)this.children.push(item);else this.children.splice(at,0,item);item.parentElement=this;El.moves++;return item;}
 append(...items){for(const item of items)if(item)this.insertBefore(item,null);}
 prepend(...items){for(const item of items.reverse())this.insertBefore(item,this.children[0]||null);}
 replaceChildren(...items){El.replaced++;for(const c of this.children)c.parentElement=null;this.children=[];this.append(...items);}
 remove(){if(this.parentElement){const list=this.parentElement.children;list.splice(list.indexOf(this),1);this.parentElement=null;}}
 setAttribute(k,v){this.attributes[k]=String(v);}getAttribute(k){return k in this.attributes?this.attributes[k]:null;}
 addEventListener(type,fn){this['on'+type]=fn;}focus(){}
 contains(other){for(let n=other;n;n=n.parentElement)if(n===this)return true;return false;}
 all(){return this.children.flatMap(c=>[c,...c.all()]);}
 matches(sel){return sel.split(',').some(one=>{one=one.trim();return one.startsWith('.')&&one.slice(1).split('.').every(c=>this.classes().includes(c));});}
 querySelector(sel){if(sel.startsWith(':scope>'))return this.children.find(c=>c.matches(sel.slice(7)))||null;return this.all().find(c=>c.matches(sel))||null;}
 querySelectorAll(sel){return this.all().filter(c=>c.matches(sel));}
 getClientRects(){return this.shown?[{}]:[];}
}
El.moves=0;El.replaced=0;

const at=(hh,mm,ss=0)=>`2026-12-29T${String(hh).padStart(2,'0')}:${String(mm).padStart(2,'0')}:${String(ss).padStart(2,'0')}-03:00`;
const msg=(id,role,text,created_at,extra={})=>({id,role,text,photo_ids:[],proposal:null,created_at,...extra});
const baseState=(extra={})=>({date:'2026-12-29',ledger:[],workplaces:[],active_shift:null,chat_options:[],received_cents:100000,pending_cents:150000,
 monthly_target_cents:300000,monthly_received_cents:100000,monthly_pending_cents:150000,monthly_gap_cents:50000,messages:[],...extra});

function page(state,{open=false,reiSync=null,api=null}={}){
 const messages=new El('div','messages');messages.id='messages';
 const fab=new El('button','button','Rei');fab.id='assistant-fab';fab.setAttribute('aria-label','Abrir o Rei, parceiro de metas');
 const mobile=new El('button','mobile-assistant','Rei');mobile.setAttribute('aria-label','Abrir o Rei, parceiro de metas');mobile.shown=false;
 const top=new El('button','button','Rei');top.id='open-assistant';top.setAttribute('aria-label','Abrir o Rei, parceiro de metas');
 const body=new El('body','');body.append(messages,fab,mobile,top);
 const calls={posted:[],refreshed:0,applied:[],synced:[]};
 const sandbox={state,calls,console,busy:false,assistantOpen:open,MetaPresentation:p,
  node:(tag,cls,text)=>new El(tag,cls,text),
  $:id=>({messages,'assistant-fab':fab,'open-assistant':top})[id]||null,
  document:{body,activeElement:null,visibilityState:'visible',addEventListener(){},
   querySelector:sel=>sel==='.view-nav .mobile-assistant'?mobile:sel==='#assistant-fab'?fab:sel==='#open-assistant'?top:null,
   querySelectorAll:sel=>body.querySelectorAll(sel)},
  window:{ReiSync:reiSync},getComputedStyle:()=>({visibility:'visible'}),requestAnimationFrame:fn=>fn(),
  cash:cents=>'R$ '+(cents/100).toFixed(2).replace('.',','),dateLabel:iso=>iso?iso.slice(8,10)+'/'+iso.slice(5,7):'A definir',
  statusBadge:s=>new El('span','pill status-'+s.key,s.icon+' '+s.label),
  centralButton:(label,fn,primary=false)=>{const b=new El('button','button'+(primary?' primary':''),label);b.click=fn;return b;},
  centralMoney:value=>Math.round(Number(String(value).replace(',','.'))*100),
  centralField:(root,label,type,value='')=>{const input=new El(type==='select'?'select':'input');input.label=label;input.value=value;root.append(input);return input;},
  applyCentralProposal:proposal=>calls.applied.push(proposal.id),
  api:api||(async(route,data)=>{calls.posted.push([route,data]);return {ok:true};}),
  refresh:async()=>{calls.refreshed++;},toast(){}};
 vm.createContext(sandbox);vm.runInContext(SOURCE,sandbox);vm.runInContext('var renderMessages=renderStructuredMessages;',sandbox);
 return Object.assign(sandbox,{messages,fab,mobile,top});
}
const cards=s=>s.messages.children.filter(c=>c.dataset.reiKey);
const card=(s,id)=>cards(s).find(c=>c.dataset.reiKey==='m'+id);
const buttons=root=>root.all().filter(n=>n.tag==='button');

test('agrupamento: mesmo papel com menos de 3 minutos; 2:59 agrupa, 3:00 separa, troca de papel separa',()=>{
 const s=page(baseState());
 const groups=list=>JSON.parse(JSON.stringify(s.reiGroups(list))).map(g=>(g.first?'F':'-')+(g.last?'L':'-'));
 assert.deepEqual(groups([msg(1,'assistant','a',at(10,0)),msg(2,'assistant','b',at(10,2,59))]),['F-','-L'],'2:59 agrupa');
 assert.deepEqual(groups([msg(1,'assistant','a',at(10,0)),msg(2,'assistant','b',at(10,3,0))]),['FL','FL'],'3:00 separa');
 assert.deepEqual(groups([msg(1,'assistant','a',at(10,0)),msg(2,'user','b',at(10,0,30)),msg(3,'user','c',at(10,1))]),['FL','F-','-L'],'troca de papel separa');
 assert.deepEqual(groups([msg(1,'user','a',at(10,0)),msg(2,'user','b',undefined)]),['FL','FL'],'sem hora não agrupa');
 assert.deepEqual(groups([msg(1,'user','a',at(10,5)),msg(2,'user','b',at(10,4))]),['FL','FL'],'hora fora de ordem não agrupa');
});

test('grupo: nome na primeira bolha, hora só na última e o leão de 28 px só na última do Rei',()=>{
 const s=page(baseState({messages:[msg(1,'assistant','Bom dia!',at(9,0)),msg(2,'assistant','Tem algo para lançar?',at(9,1)),msg(3,'user','recebi 100',at(9,2)),msg(4,'user','do bar',at(9,3))]}));
 s.renderStructuredMessages();
 const [a,b,c,d]=cards(s);
 assert.equal(a.className,'message assistant');assert.equal(b.className,'message assistant group-cont group-last');
 assert.equal(c.className,'message user');assert.equal(d.className,'message user group-cont group-last');
 assert.equal(a.querySelector('.message-title').className,'message-title');assert.equal(b.querySelector('.message-title').className,'message-title sr-only');
 assert.equal(b.querySelector('.message-title').textContent,'Rei','o nome continua para leitor de tela');
 assert.equal(a.querySelector('.message-date'),null);assert.equal(c.querySelector('.message-date'),null);
 assert.ok(b.querySelector('.message-date'));assert.ok(d.querySelector('.message-date'));
 const avatar=b.querySelector('.message-avatar');assert.ok(avatar);assert.equal(avatar.width,28);assert.equal(avatar.height,28);assert.equal(avatar.alt,'');
 assert.equal(d.querySelector('.message-avatar'),null,'quem usa não ganha avatar');assert.equal(a.querySelector('.message-avatar'),null);
});

test('incremental: a mensagem que já estava é o mesmo elemento depois de um novo desenho e só a nova entra',()=>{
 const state=baseState({messages:[msg(1,'user','recebi 100 do bar',at(9,0)),msg(2,'assistant','Confira o cartão.',at(9,0))]});
 const s=page(state);s.renderStructuredMessages();
 const first=card(s,1),firstText=first.querySelector('p'),second=card(s,2);
 El.replaced=0;El.moves=0;
 s.renderStructuredMessages();
 assert.equal(El.moves,0,'nada mexe quando nada mudou');assert.equal(El.replaced,0);
 state.messages.push(msg(3,'user','ok',at(9,10)));s.renderStructuredMessages();
 assert.equal(card(s,1),first);assert.equal(card(s,1).querySelector('p'),firstText,'o texto da mensagem 1 é o mesmo nó');assert.equal(card(s,2),second);
 assert.deepEqual(cards(s).map(c=>c.dataset.reiKey),['m1','m2','m3']);assert.equal(El.replaced,0,'sem replaceChildren');
 // A bolha "digitando" (fora da conversa) não é tirada por um desenho.
 const typing=new El('div','message assistant typing');typing.id='rei-typing';s.messages.append(typing);
 s.renderStructuredMessages();assert.equal(s.messages.children.at(-1),typing);
 // A janela das 50 últimas tira a mais antiga: as outras não saem do lugar.
 const kept=card(s,2);El.moves=0;state.messages.shift();s.renderStructuredMessages();
 assert.equal(card(s,1),undefined);assert.equal(card(s,2),kept);assert.equal(El.moves,0,'ninguém foi reinserido');
});

test('P10: o cartão com o editor aberto fica como está num novo desenho e volta a acompanhar depois',()=>{
 const proposal={id:'p1',kind:'payment',status:'pending',source:'Bar Exemplo',amounts:['180.00'],date:'2026-12-29',income_category:'freelance',label:'Freelance',revision:0};
 // Rei 3 (D4): a Visão atual só aparece na mensagem apontada por state.rei.overview.
 const state=baseState({month:'2026-12',rei:{overview:{message_id:1,month:'2026-12',reason:'question',receivables:[]}},messages:[msg(1,'assistant','Confira o lançamento.',at(9,0),{proposal})]});
 const s=page(state);s.renderStructuredMessages();
 const slot=card(s,1).querySelector('.structured-proposal');
 s.editProposalInline(slot,proposal,proposal.amounts);
 const editor=slot.querySelector('.proposal-editor');assert.ok(editor);
 state.messages=[msg(1,'assistant','Confira o lançamento.',at(9,0),{proposal:{...proposal,amounts:['200.00'],revision:1}})];
 state.monthly_received_cents=120000;s.renderStructuredMessages();
 assert.equal(card(s,1).querySelector('.structured-proposal'),slot,'o cartão em edição não foi trocado');
 assert.equal(slot.querySelector('.proposal-editor'),editor,'o editor continua aberto');
 assert.match(card(s,1).querySelector('.assistant-numbers').textContent,/R\$ 1200,00/,'o resto da bolha acompanha');
 // Voltar sem editar: o cartão é refeito com o valor novo.
 buttons(editor).find(b=>b.textContent==='Voltar sem editar').click();
 const fresh=card(s,1).querySelector('.structured-proposal');
 assert.notEqual(fresh,slot);assert.equal(fresh.querySelector('.proposal-editor'),null);assert.match(fresh.textContent,/R\$ 200,00/);
});

test('salvar a revisão fecha o editor antes de atualizar',async()=>{
 const proposal={id:'p1',kind:'payment',status:'pending',source:'Bar Exemplo',amounts:['180.00'],date:'2026-12-29',income_category:'freelance',label:'Freelance',revision:0};
 const s=page(baseState({messages:[msg(1,'assistant','Confira.',at(9,0),{proposal})]}));s.renderStructuredMessages();
 const slot=card(s,1).querySelector('.structured-proposal');s.editProposalInline(slot,proposal,proposal.amounts);
 const form=slot.querySelector('.proposal-editor');form.all().find(n=>n.tag==='textarea').value='190,00';
 await form.onsubmit({preventDefault(){}});
 assert.equal(s.calls.posted[0][0],'/api/proposal-edit');assert.equal(slot.querySelector('.proposal-editor'),null);assert.equal(s.calls.refreshed,1);
});

test('bom dia vivo: o texto é trocado no mesmo span (aria-live off) e messages.text não muda',()=>{
 const opening=msg(5,'assistant','Bom dia! Faltam R$ 2.000,00 para a meta.',at(8,0),{opening:true});
 const state=baseState({messages:[opening],rei:{live_message:{message_id:5,text:'Bom dia! Faltam R$ 1.500,00 para a meta.'}}});
 const s=page(state);s.renderStructuredMessages();
 const span=card(s,5).querySelector('.message-live');assert.ok(span);assert.equal(span.getAttribute('aria-live'),'off');
 assert.equal(span.textContent,'Bom dia! Faltam R$ 1.500,00 para a meta.');
 state.rei={live_message:{message_id:5,text:'Bom dia! Faltam R$ 1.000,00 para a meta.'}};s.renderStructuredMessages();
 assert.equal(card(s,5).querySelector('.message-live'),span,'mesmo nó');assert.equal(span.textContent,'Bom dia! Faltam R$ 1.000,00 para a meta.');
 assert.equal(state.messages[0].text,'Bom dia! Faltam R$ 2.000,00 para a meta.','o texto gravado continua o do retrato');
 // Deixou de ser a última: volta ao retrato, com a nota do horário vinda do servidor.
 state.messages.push(msg(6,'user','quanto falta?',at(8,30)));state.rei={live_message:null,as_of:{'5':'08:00'}};s.renderStructuredMessages();
 assert.equal(span.textContent,'Bom dia! Faltam R$ 2.000,00 para a meta.');
 assert.equal(card(s,5).querySelector('.message-as-of').textContent,'valores de 08:00 · atuais no fim da conversa');
 assert.equal(card(s,6).querySelector('.message-as-of'),null,'nota só nas mensagens do Rei');
 state.rei={as_of:{'5':'8h'}};s.renderStructuredMessages();assert.equal(card(s,5).querySelector('.message-as-of'),null,'hora fora do formato não vira nota');
});

test('P9: cartão editado fora do passo a passo mostra a nota "(revisado: R$ X)" na bolha; o texto gravado não muda',()=>{
 const proposal={id:'p9',kind:'receive',status:'pending',entry_id:'e1',date:'2026-12-29',amounts:['150.00'],revision:1};
 const text='Parcial do trabalho de 27/12 (Clínica Exemplo): R$ 100,00 recebidos, R$ 100,00 continuam a receber.';
 const state=baseState({ledger:[{id:'e1',source:'Clínica Exemplo',amount_cents:20000,status:'pending',due_on:'2026-12-27',revision:0}],
  messages:[msg(1,'assistant',text,at(9,0),{proposal,revised_note:'(revisado: R$ 150,00)'}),msg(2,'user','ok',at(9,1)),msg(3,'assistant','Certo.',at(9,2))]});
 const s=page(state);s.renderStructuredMessages();
 const note=card(s,1).querySelector('.message-revised');assert.ok(note,'a nota aparece');assert.equal(note.textContent,'(revisado: R$ 150,00)');
 assert.equal(state.messages[0].text,text);
 assert.equal(card(s,3).querySelector('.message-revised'),null,'sem nota, nada');
 state.messages[0].revised_note='(revisado: R$ 180,00)';s.renderStructuredMessages();
 assert.equal(card(s,1).querySelector('.message-revised').textContent,'(revisado: R$ 180,00)','a nota acompanha a revisão');
});

test('cartão que mudou (P7/P8): "Este lançamento mudou", só Descartar, e Descartar chama /api/discard',async()=>{
 const ledger=[{id:'e1',source:'Clínica Exemplo',amount_cents:25000,status:'received',received_on:'2026-12-28',due_on:'2026-12-27',revision:2}];
 const proposal={id:'p7',kind:'receive',status:'pending',entry_id:'e1',date:'2026-12-29',revision:0};
 const state=baseState({ledger,messages:[msg(1,'assistant','Confirma o recebimento?',at(9,0),{proposal})],rei:{cards:{p7:{stale:true,reason:'entry_closed'}}}});
 const s=page(state);s.renderStructuredMessages();
 const slot=card(s,1).querySelector('.structured-proposal');
 assert.ok(slot.classList.contains('proposal-stale'));assert.match(slot.textContent,/Este lançamento mudou/);assert.match(slot.textContent,/já foi resolvido em outra ação/);
 assert.match(slot.textContent,/R\$ 250,00/);
 assert.deepEqual(buttons(slot).map(b=>b.textContent),['Descartar']);
 await buttons(slot)[0].click();assert.equal(JSON.stringify(s.calls.posted),JSON.stringify([['/api/discard',{id:'p7'}]]));assert.equal(s.calls.applied.length,0);
 // Sem a marca, o cartão de sempre.
 state.rei={};s.renderStructuredMessages();
 assert.ok(buttons(card(s,1)).some(b=>b.textContent==='Confirmar'));
 // Cartão já aplicado não vira "mudou" mesmo com a marca.
 assert.equal(s.renderStructuredProposal({...proposal,status:'applied'},true).classList.contains('proposal-stale'),false);
});

test('Visão atual (D5, Rei 3 D4): só na mensagem de state.rei.overview; falta = meta − recebido; sem meta "A definir"; otimista mantém o oficial (P13)',()=>{
 // "A receber" é o do mês (monthly_pending_cents, decisão do dono de 30/12/2026), não o da meta geral (pending_cents).
 const state=baseState({month:'2026-12',messages:[msg(1,'assistant','Oi',at(9,0))],pending_cents:150000,monthly_pending_cents:40000});
 const s=page(state);const numbers=()=>card(s,1).querySelector('.assistant-numbers').children.map(n=>n.children.map(c=>c.textContent));
 s.renderStructuredMessages();
 assert.equal(card(s,1).querySelector('.assistant-numbers'),null,'sem state.rei.overview, a última mensagem não mostra a Visão atual');
 state.rei={overview:{message_id:1,month:'2026-12',reason:'question',receivables:[]}};s.renderStructuredMessages();
 assert.deepEqual(numbers(),[['Recebido · dezembro','R$ 1000,00'],['A receber · dezembro','R$ 400,00'],['Falta para a meta','R$ 2000,00']]);
 assert.equal(s.reiMonthGap({monthly_target_cents:300000,monthly_received_cents:350000,monthly_pending_cents:10}),0,'nunca abaixo de zero');
 assert.equal(s.reiMonthGap({monthly_target_cents:0,monthly_received_cents:0}),null);assert.equal(s.reiMonthGap({monthly_target_cents:null}),null);
 Object.assign(state,{__optimistic:true,received_cents:999900,monthly_received_cents:299900,monthly_pending_cents:0});s.renderStructuredMessages();
 assert.deepEqual(numbers()[0],['Recebido · dezembro','R$ 1000,00'],'otimista: último oficial');assert.deepEqual(numbers()[1],['A receber · dezembro','R$ 400,00']);assert.deepEqual(numbers()[2],['Falta para a meta','R$ 2000,00']);
 delete state.__optimistic;Object.assign(state,{received_cents:130000,monthly_received_cents:130000,monthly_pending_cents:25000,monthly_target_cents:null});s.renderStructuredMessages();
 assert.deepEqual(numbers(),[['Recebido · dezembro','R$ 1300,00'],['A receber · dezembro','R$ 250,00'],['Falta para a meta','A definir']]);
});

test('selo: 0 sem selo; 1 e 2 com o nome no singular e no plural; "9+" acima de 9; pop só quando sobe',()=>{
 const s=page(baseState());const base='Abrir o Rei, parceiro de metas';
 const badges=()=>s.document.querySelectorAll('.rei-badge');
 s.placeReiBadge({count:0,items:[]});assert.equal(badges().length,0);assert.equal(s.fab.getAttribute('aria-label'),base);
 s.placeReiBadge({count:1,items:[{kind:'question',message_id:3}]});
 let b=badges();assert.equal(b.length,1);assert.equal(b[0].parentElement,s.fab);assert.equal(b[0].textContent,'1');assert.equal(b[0].getAttribute('aria-hidden'),'true');
 assert.ok(b[0].classList.contains('rei-badge-pop'));assert.equal(s.fab.getAttribute('aria-label'),base+', 1 pergunta do Rei esperando resposta');
 s.placeReiBadge({count:2,items:[]});b=badges();assert.equal(b.length,1);assert.equal(b[0].textContent,'2');assert.ok(b[0].classList.contains('rei-badge-pop'),'subiu: anima');
 assert.equal(s.fab.getAttribute('aria-label'),base+', 2 perguntas do Rei esperando resposta');
 const same=b[0];same.classList.remove('rei-badge-pop');s.placeReiBadge({count:2,items:[]});
 assert.equal(badges()[0],same,'mesmo número: o mesmo selo, sem pulsar');assert.equal(same.classList.contains('rei-badge-pop'),false);
 s.placeReiBadge({count:12,items:[]});assert.equal(badges()[0].textContent,'9+');assert.equal(s.fab.getAttribute('aria-label'),base+', 12 perguntas do Rei esperando resposta');
 badges()[0].classList.remove('rei-badge-pop');s.placeReiBadge({count:10,items:[]},{animate:true});assert.equal(badges()[0].classList.contains('rei-badge-pop'),false,'desceu: não anima');
 s.placeReiBadge({count:11,items:[]},{animate:false});assert.equal(badges()[0].classList.contains('rei-badge-pop'),false,'animate:false nunca anima');
 for(const broken of [null,undefined,{},{count:-1},{count:'3'},{count:1.5}]){s.placeReiBadge(broken);assert.equal(badges().length,0,JSON.stringify(broken));}
 assert.equal(s.fab.getAttribute('aria-label'),base,'o nome volta ao original');assert.equal(s.fab.classList.contains('has-rei-badge'),false);
 // Muda de botão (o do celular ficou visível): um selo só, no botão visível.
 s.placeReiBadge({count:3,items:[]});s.mobile.shown=true;s.placeReiBadge({count:3,items:[]});
 assert.equal(badges().length,1);assert.equal(badges()[0].parentElement,s.mobile);assert.equal(s.fab.getAttribute('aria-label'),base);
});

test('o desenho da conversa põe o selo do estado; o selo não some ao abrir o chat com pergunta pendente',async()=>{
 const synced=[];const state=baseState({messages:[msg(1,'assistant','Qual o valor?',at(9,0))],
  rei:{waiting:{count:2,items:[{kind:'question',message_id:1},{kind:'initiative',message_id:1}]},initiative:{date:'2026-12-29',kind:'opening',message_id:1,reminder_kind:null,seen:false,visible:true}}});
 const s=page(state,{reiSync:{apply:(next,origin)=>{synced.push(origin);Object.assign(state,next);}},api:async(route,data)=>{s.calls.posted.push([route,data]);return {ok:true,state:{rei:{...state.rei,waiting:{count:1,items:[{kind:'question',message_id:1}]},initiative:{...state.rei.initiative,seen:true}}}};}});
 s.renderStructuredMessages();
 assert.equal(s.document.querySelectorAll('.rei-badge')[0].textContent,'2');
 s.hideReiBadge();  // toggleAssistant(true) chama isto ao abrir o chat
 assert.equal(s.document.querySelectorAll('.rei-badge').length,1,'abrir o chat não tira o selo');
 await new Promise(r=>setImmediate(r));
 assert.equal(s.calls.posted.length,1);const [route,data]=s.calls.posted[0];
 assert.equal(route,'/api/rei-seen');assert.equal(data.kind,'initiative');assert.equal(data.message_id,1);assert.ok(typeof data.request_key==='string'&&data.request_key.length<=100);
 assert.deepEqual(synced,['seen']);
 s.renderStructuredMessages();assert.equal(s.document.querySelectorAll('.rei-badge')[0].textContent,'1','a pergunta continua contando');
 s.hideReiBadge();await new Promise(r=>setImmediate(r));assert.equal(s.calls.posted.length,1,'já visto: não envia de novo');
});

test('marcar como visto: só com o bom dia não visto e visível; falha não quebra e tenta de novo; chat aberto marca sozinho',async()=>{
 const initiative=(extra={})=>({date:'2026-12-29',kind:'opening',message_id:4,reminder_kind:null,seen:false,visible:true,...extra});
 for(const [label,init] of [['visto',initiative({seen:true})],['fora do horário',initiative({visible:false})],['sem iniciativa',null]]){
  const s=page(baseState({rei:{initiative:init}}));s.hideReiBadge();await new Promise(r=>setImmediate(r));assert.equal(s.calls.posted.length,0,label);
 }
 let fail=true;const posted=[];
 const s=page(baseState({rei:{initiative:initiative()}}),{api:async(route,data)=>{posted.push(route);if(fail)throw Error('Não encontrado');return {ok:true};}});
 s.hideReiBadge();await new Promise(r=>setImmediate(r));assert.deepEqual(posted,['/api/rei-seen']);
 fail=false;s.hideReiBadge();await new Promise(r=>setImmediate(r));assert.deepEqual(posted,['/api/rei-seen','/api/rei-seen'],'tenta de novo na próxima abertura');
 assert.equal(s.calls.refreshed,1,'sem ReiSync, atualiza pelo refresh de sempre');
 // Chat já aberto quando o bom dia chega: o desenho marca como visto.
 const open=page(baseState({messages:[msg(4,'assistant','Bom dia!',at(8,0))],rei:{initiative:initiative()}}),{open:true});
 open.renderStructuredMessages();await new Promise(r=>setImmediate(r));assert.equal(open.calls.posted[0][0],'/api/rei-seen');
 const closed=page(baseState({messages:[msg(4,'assistant','Bom dia!',at(8,0))],rei:{initiative:initiative()}}));
 closed.renderStructuredMessages();await new Promise(r=>setImmediate(r));assert.equal(closed.calls.posted.length,0,'chat fechado: não marca');
});

test('nada do chat entra por innerHTML; #messages anuncia só acréscimos; showReiBadge continua como alias',()=>{
 assert.equal(/innerHTML/.test(SOURCE),false);
 const html=fs.readFileSync(path.join(__dirname,'../static/index.html'),'utf8');
 assert.ok(html.includes('<div id="messages" class="messages" role="log" aria-live="polite" aria-relevant="additions">'));
 const state=baseState({rei:{waiting:{count:1,items:[]}}});const s=page(state);
 s.showReiBadge();assert.equal(s.document.querySelectorAll('.rei-badge').length,1);assert.equal(typeof s.window.showReiBadge,'function');
 assert.equal(/[~≈]/.test(SOURCE.replace(/\/\*[\s\S]*?\*\//g,'').replace(/\/\/.*$/gm,'')),false,'sem til nem duplo til nos textos');
});
