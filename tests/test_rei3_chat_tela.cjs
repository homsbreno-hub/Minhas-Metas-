/* Rei 3 (3.16.0), fatia S6: o chat na tela (static/assistant.js, static/app.js, static/index.html, static/presentation.js).
 * Contrato em docs/rei3/contratos.md, seções 3, 8 e 9. Página de mentira (como em test_rei2_conversa.cjs), sem rede; só dados
 * fictícios. Confere:
 *  - Visão atual só na mensagem de state.rei.overview (D4): nunca na última mensagem por ser a última, nunca durante as perguntas;
 *  - "✓ Lançado. Meta de <mês>" com o mês da meta do lançamento (C7), anel e linhas [Caiu!] (C12), frase extra (rei_extra);
 *  - cartão "Lançamento" com [Confirmar] [Corrigir] e o link "Descartar" (B5), cartão de cadastro kind 'workplace' (P5);
 *  - botão que é link de painel (seção 9.3), rascunho pela metade (C3), bom dia em bolhas (B4), divisor "Nova", alt das fotos;
 *  - Enter envia, Shift+Enter quebra, composição e vazio não enviam (P4, D8); openReiWith (gancho da S7).
 */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const p=require('../static/presentation.js');
const STATIC=path.join(__dirname,'..','static');
const SOURCE=fs.readFileSync(path.join(STATIC,'assistant.js'),'utf8');

class El{
 constructor(tag,cls,text){this.tag=tag;this.tagName=String(tag).toUpperCase();this.className=cls||'';this.own=text===undefined?'':String(text);this.children=[];this.parentElement=null;
  this.dataset={};this.attributes={};this.style={props:{},setProperty(k,v){this.props[k]=v;}};this.hidden=false;this.value='';const self=this;
  this.classList={add(...n){for(const c of n)if(!self.classes().includes(c))self.className=(self.className+' '+c).trim();},remove(...n){self.className=self.classes().filter(c=>!n.includes(c)).join(' ');},contains:c=>self.classes().includes(c)};}
 classes(){return this.className.split(/\s+/).filter(Boolean);}
 get textContent(){return this.children.length?this.children.map(c=>c.textContent).join(''):this.own;}
 set textContent(value){this.own=String(value);this.children=[];}
 get childElementCount(){return this.children.length;}
 get parentNode(){return this.parentElement;}
 insertBefore(item,ref){if(item.parentElement)item.remove();const at=ref?this.children.indexOf(ref):-1;if(at<0)this.children.push(item);else this.children.splice(at,0,item);item.parentElement=this;return item;}
 append(...items){for(const item of items)if(item)this.insertBefore(item,null);}
 replaceChildren(...items){this.children=[];this.append(...items);}
 remove(){if(this.parentElement){const list=this.parentElement.children;list.splice(list.indexOf(this),1);this.parentElement=null;}}
 setAttribute(k,v){this.attributes[k]=String(v);}getAttribute(k){return k in this.attributes?this.attributes[k]:null;}
 addEventListener(type,fn){(this.listeners||(this.listeners={}))[type]=fn;}dispatchEvent(){}
 focus(){El.focused=this;}
 contains(other){for(let n=other;n;n=n.parentElement)if(n===this)return true;return false;}
 all(){return this.children.flatMap(c=>[c,...c.all()]);}
 matches(sel){return sel.split(',').some(one=>{one=one.trim();if(one.startsWith('.'))return one.slice(1).split('.').every(c=>this.classes().includes(c));return one.toUpperCase()===this.tagName;});}
 querySelector(sel){if(sel.startsWith(':scope>'))return this.children.find(c=>c.matches(sel.slice(7)))||null;return this.all().find(c=>c.matches(sel))||null;}
 querySelectorAll(sel){return this.all().filter(c=>c.matches(sel));}
 getClientRects(){return [{}];}
}

const msg=(id,role,text,extra={})=>({id,role,text,photo_ids:[],proposal:null,created_at:'2026-12-30T09:0'+(id%10)+':00-03:00',...extra});
const base=(extra={})=>({date:'2026-12-30',month:'2026-12',ledger:[],workplaces:[],active_shift:null,chat_options:[],messages:[],
 monthly_target_cents:300000,monthly_received_cents:234000,monthly_pending_cents:40000,received_cents:900000,
 monthly_cycles:[{month:'2026-11',target_cents:250000,received_cents:260000,pending_cents:0},{month:'2026-12',target_cents:300000,received_cents:234000,pending_cents:40000}],rei:{},...extra});

function page(state,{open=true,reduced=false,storage={}}={}){
 const messages=new El('div','messages');messages.id='messages';const input=new El('textarea','');input.id='message-input';const title=new El('h2','');title.id='central-title';
 const calls={sent:[],posted:[],applied:[],views:[],refreshed:0,toasts:[],toggles:[]};
 const sandbox={state,calls,console,busy:false,assistantOpen:open,MetaPresentation:p,
  node:(tag,cls,text)=>new El(tag,cls,text),$:id=>({messages,'message-input':input,'central-title':title})[id]||null,
  document:{body:new El('body'),documentElement:{dataset:{displayMode:'desktop'}},visibilityState:'visible',addEventListener(){},querySelector:()=>null,querySelectorAll:()=>[]},
  window:{},localStorage:{getItem:k=>k in storage?storage[k]:null,setItem:(k,v)=>{storage[k]=String(v);}},Event:class{constructor(type){this.type=type;}},
  prefersReducedMotion:()=>reduced,setTimeout:fn=>{calls.timeouts=(calls.timeouts||0)+1;return 0;},getComputedStyle:()=>({visibility:'visible'}),requestAnimationFrame:fn=>fn(),
  cash:cents=>'R$ '+(cents/100).toFixed(2).replace('.',','),dateLabel:iso=>iso?iso.slice(8,10)+'/'+iso.slice(5,7):'A definir',
  statusBadge:s=>new El('span','pill status-'+s.key,s.icon+' '+s.label),
  centralButton:(label,fn,primary=false)=>{const b=new El('button','button'+(primary?' primary':''),label);b.click=fn;return b;},
  centralMoney:value=>Math.round(Number(String(value).replace(',','.'))*100),
  centralField:(root,label,type,value='')=>{const wrap=new El('label','field',label),field=new El(type==='select'?'select':'input');field.label=label;field.value=value;wrap.append(field);root.append(wrap);return field;},
  applyCentralProposal:proposal=>calls.applied.push(proposal.id),sendChat:value=>calls.sent.push(value),showView:view=>calls.views.push(view),
  toggleAssistant:(value)=>{calls.toggles.push(value);sandbox.assistantOpen=value;},
  api:async(route,data)=>{calls.posted.push([route,JSON.parse(JSON.stringify(data))]);return {ok:true};},
  refresh:async()=>{calls.refreshed++;},toast:m=>calls.toasts.push(m)};
 vm.createContext(sandbox);vm.runInContext(SOURCE,sandbox);vm.runInContext('var renderMessages=renderStructuredMessages;',sandbox);
 return Object.assign(sandbox,{messages,input,storage});
}
const card=(s,id)=>s.messages.children.find(c=>c.dataset.reiKey==='m'+id);
const buttons=root=>root.all().filter(n=>n.tag==='button');
const texts=root=>[root,...root.all()].filter(n=>!n.children.length).map(n=>n.textContent).filter(Boolean);

test('Visão atual só na mensagem de state.rei.overview: nunca por ser a última, nunca durante as perguntas (D4)',()=>{
 const state=base({chat_options:[{label:'Já recebi',value:'já recebi'}],messages:[msg(1,'user','lança 200 da central hoje'),msg(2,'assistant','Recebido ou a receber?')]});
 const s=page(state);s.renderStructuredMessages();
 assert.equal(s.messages.querySelector('.assistant-overview'),null,'a pergunta do lançamento não mostra a Visão atual');
 assert.equal(buttons(card(s,2)).map(b=>b.textContent).join(),'Já recebi','os botões da pergunta continuam');
 // A resposta a "quanto falta?" (reason question) mostra; a mensagem anterior, não.
 state.messages.push(msg(3,'user','quanto falta?'),msg(4,'assistant','Faltam R$ 660,00 para a meta de dezembro.'));state.chat_options=[];
 state.rei={overview:{message_id:4,month:'2026-12',reason:'question',receivables:[]}};s.renderStructuredMessages();
 assert.equal(s.messages.querySelectorAll('.assistant-overview').length,1);
 assert.ok(card(s,4).querySelector('.assistant-overview'));assert.equal(card(s,2).querySelector('.assistant-overview'),null);
 assert.equal(card(s,4).querySelector('.overview-line'),null,'pergunta não diz "✓ Lançado"');
 // Outra mensagem depois (sem overview apontando para ela): a Visão some da última e não pula para ela.
 state.messages.push(msg(5,'assistant','Mais alguma coisa?'));state.rei={overview:null};s.renderStructuredMessages();
 assert.equal(s.messages.querySelectorAll('.assistant-overview').length,0);
});

test('"✓ Lançado. Meta de <mês>" usa o mês da meta do lançamento (C7), com anel e números do ciclo oficial',()=>{
 const proposal={id:'p1',kind:'payment',status:'applied',source:'Bar Exemplo',amounts:['200.00'],date:'2026-11-30',income_category:'freelance',revision:0};
 const state=base({date:'2027-01-02',month:'2027-01',monthly_target_cents:0,monthly_received_cents:0,monthly_pending_cents:0,
  messages:[msg(1,'assistant','Confira o lançamento.',{proposal})],rei:{overview:{message_id:1,month:'2026-11',reason:'confirmed',receivables:[]}}});
 const s=page(state);s.renderStructuredMessages();
 const box=card(s,1).querySelector('.assistant-overview');
 assert.equal(box.querySelector('.overview-line').textContent,'✓ Lançado. Meta de novembro: R$ 2600,00 de R$ 2500,00.'.replace('R$ 2600,00','R$ 2.600,00').replace('R$ 2500,00','R$ 2.500,00'));
 const ring=box.querySelector('.overview-ring');assert.equal(ring.getAttribute('role'),'img');assert.equal(ring.getAttribute('aria-label'),'100% da meta de novembro recebidos');assert.equal(ring.style.props['--ring'],'100');
 assert.deepEqual(box.querySelector('.assistant-numbers').children.map(n=>n.children.map(c=>c.textContent)),[['Recebido · novembro','R$ 2600,00'],['A receber · novembro','R$ 0,00'],['Falta para a meta','R$ 0,00']]);
 // Sem ciclo para o mês: "ainda não definida", anel vazio e "A definir".
 state.rei.overview.month='2026-10';s.renderStructuredMessages();
 assert.equal(card(s,1).querySelector('.overview-line').textContent,'✓ Lançado. Meta de outubro ainda não definida.');
 assert.ok(card(s,1).querySelector('.overview-ring-empty'));
});

test('C12: "A receber" com [Caiu!] por linha envia o valor do servidor; rei_extra aparece na bolha, nunca gravado',()=>{
 const proposal={id:'p9',kind:'payment',status:'applied',source:'Bar Exemplo',amounts:['200.00'],date:'2026-12-30',income_category:'freelance',revision:0};
 const receivables=[{entry_id:'e1',label:'R$ 150,00 · Café Exemplo · 31/12',value:'recebi R$ 150,00 de Café Exemplo previsto para 31/12',aria:'Caiu R$ 150,00 de Café Exemplo'},{entry_id:'e2',label:'',value:'x'}];
 const state=base({messages:[msg(1,'assistant','Confira.',{proposal})],rei:{overview:{message_id:1,month:'2026-12',reason:'confirmed',receivables}}});
 const s=page(state);s.rememberReiExtra('p9',{kind:'record',text:'Recorde: R$ 4.200,00 recebidos em freela este mês.'});s.renderStructuredMessages();
 const rows=card(s,1).querySelectorAll('.overview-receivable');assert.equal(rows.length,1,'linha sem rótulo sai');
 const caiu=buttons(rows[0])[0];assert.equal(caiu.textContent,'Caiu!');assert.equal(caiu.getAttribute('aria-label'),'Caiu R$ 150,00 de Café Exemplo');
 caiu.click();assert.deepEqual(s.calls.sent,['recebi R$ 150,00 de Café Exemplo previsto para 31/12']);assert.deepEqual(s.calls.posted,[],'tocar não grava nada sozinho');
 assert.equal(card(s,1).querySelector('.overview-extra').textContent,'Recorde: R$ 4.200,00 recebidos em freela este mês.');
});

test('cartão "Lançamento": [Confirmar] [Corrigir] e o link "Descartar" (B5); Corrigir abre o editor; Descartar descarta',async()=>{
 const s=page(base());
 const root=s.renderStructuredProposal({id:'p2',kind:'pending',status:'pending',source:'Bar Exemplo',amounts:['200.00'],date:'2026-12-31',work_date:'2026-12-30',income_category:'freelance',revision:0},true);
 assert.equal(root.children[0].textContent,'Lançamento');assert.equal(root.children[1].textContent,'Freelance a receber · só entra ao confirmar');
 const [confirm,fix,discard]=buttons(root);
 assert.deepEqual([confirm.textContent,fix.textContent,discard.textContent],['Confirmar','Corrigir','Descartar']);assert.equal(discard.className,'button link-button');
 assert.equal(texts(root).includes('Editar'),false);assert.equal(texts(root).includes('Cancelar'),false);
 fix.click();assert.ok(root.querySelector('.proposal-editor'));
 await discard.click();assert.deepEqual(s.calls.posted,[['/api/discard',{id:'p2'}]]);
 const guided=s.renderStructuredProposal({id:'p3',kind:'payment',status:'pending',guided:true,source:'Bar Exemplo',amounts:['80.00'],date:'2026-12-30',revision:0},true);
 assert.deepEqual(buttons(guided).map(b=>b.textContent),['Confirmar lançamento','Corrigir','Descartar']);
});

test('cartão de cadastro (kind workplace, P5): resumo, nada gravado sem Confirmar, Corrigir manda só o que mudou',async()=>{
 const proposal={id:'w1',kind:'workplace',status:'pending',category:'freelance',name:'Bar Exemplo Centro',mode:'hourly',amount:'80.00',payment_days:15,pay_day:null,revision:2};
 const s=page(base());const root=s.renderStructuredProposal(proposal,true);
 assert.deepEqual(texts(root).slice(0,3),['Cadastro novo','Freelance · Bar Exemplo Centro · Por hora: R$ 80,00/h · Paga 15 dias depois do trabalho. Nenhum valor é lançado.','Nada é gravado até você confirmar.']);
 assert.equal(texts(root).join(' ').split('Cadastro novo').length-1,1,'"Cadastro novo" só no título, não repetido no resumo (revisão 3)');
 const [confirm,fix,discard]=buttons(root);assert.deepEqual([confirm.textContent,fix.textContent,discard.textContent],['Confirmar','Corrigir','Descartar']);
 assert.deepEqual(s.calls.posted,[]);assert.deepEqual(s.calls.applied,[]);
 confirm.click();assert.deepEqual(s.calls.applied,['w1']);
 fix.click();const form=root.querySelector('.proposal-editor'),fields=form.all().filter(n=>n.tag==='input'||n.tag==='select');
 const byLabel=l=>fields.find(f=>f.label.startsWith(l));
 assert.equal(byLabel('Nome').value,'Bar Exemplo Centro');assert.equal(byLabel('Valor').value,'80,00');assert.equal(byLabel('Prazo').value,'15');
 assert.equal(byLabel('Dia do pagamento').disabled,true,'dia só no salário');
 byLabel('Prazo').value='';byLabel('Nome').value='Bar Exemplo Sul';
 await form.listeners.submit({preventDefault(){}});
 assert.deepEqual(s.calls.posted,[['/api/proposal-edit',{id:'w1',revision:2,changes:{name:'Bar Exemplo Sul',payment_days:null}}]]);
 // Resolvido: só o resultado.
 assert.deepEqual(texts(s.renderStructuredProposal({...proposal,status:'applied'},true)),['✓ Cadastro feito']);
 assert.deepEqual(texts(s.renderStructuredProposal({...proposal,status:'discarded'},true)),['− Descartado']);
});

test('opção que é link de painel (#esperando-voce) abre a tela e não envia ao chat (seção 9.3)',()=>{
 const state=base({chat_options:[{label:'Ver na lista',value:'#esperando-voce'},{label:'Ainda não',value:'ainda não recebi'}],messages:[msg(1,'assistant','Hoje tem 2 × R$ 200,00 de Clínica Sol para receber. Já caíram?')]});
 const s=page(state);s.renderStructuredMessages();
 const [link,notYet]=buttons(card(s,1));
 assert.ok(link.classList.contains('panel-link'));link.click();
 assert.deepEqual(s.calls.views,['confirmations']);assert.deepEqual(s.calls.sent,[]);
 notYet.click();assert.deepEqual(s.calls.sent,['ainda não recebi']);
 assert.equal(p.panelLink('#novo-lancamento'),'new-entry');assert.equal(p.panelLink('#outra-coisa'),null);assert.equal(p.panelLink('recebi'),null);
});

test('rascunho pela metade (C3): aviso no fim com [Terminar] e [Descartar], sem gravar mensagem',()=>{
 const state=base({messages:[msg(1,'assistant','Qual a data?')],rei:{half_draft:{text:'Aquele lançamento de R$ 200,00 da Central Freela Exemplo ficou pela metade. Quer terminar?',since:'2026-12-30T10:00:00-03:00'}}});
 const s=page(state);s.renderStructuredMessages();
 const notice=s.messages.children.at(-1);assert.equal(notice.dataset.reiKey,'half');
 const [finish,drop]=buttons(notice);assert.deepEqual([finish.textContent,drop.textContent],['Terminar','Descartar']);
 finish.click();drop.click();assert.deepEqual(s.calls.sent,['terminar o lançamento','descartar o lançamento']);assert.deepEqual(s.calls.posted,[]);
 state.rei={half_draft:null};s.renderStructuredMessages();assert.equal(s.messages.children.some(c=>c.dataset.reiKey==='half'),false);
});

test('bom dia em até 3 bolhas (B4): "digitando" só na primeira exibição e nunca com movimento reduzido',()=>{
 const text='Bom dia, Pessoa de teste!\nEstá perto: 82% da meta do mês.\nVamos registrar algo hoje?\nSó isso.';
 const state=()=>base({messages:[msg(7,'assistant',text)],rei:{initiative:{message_id:7,date:'2026-12-30',seen:false}}});
 const s=page(state());s.renderStructuredMessages();
 const lines=card(s,7).querySelectorAll('.message-line');
 assert.deepEqual(lines.filter(l=>!l.classes().includes('bubble-typing')).map(l=>l.textContent),['Bom dia, Pessoa de teste!','Está perto: 82% da meta do mês.','Vamos registrar algo hoje? Só isso.']);
 assert.ok(card(s,7).querySelector('.bubble-typing'),'primeira exibição: digitando');assert.equal(lines[1].hidden,true);
 assert.equal(JSON.parse(s.storage['meta-ui:rei-bubbles']).includes(7),true);
 const again=page(state(),{storage:s.storage});again.renderStructuredMessages();assert.equal(card(again,7).querySelector('.bubble-typing'),null,'segunda exibição: tudo de uma vez');
 const reduced=page(state(),{reduced:true});reduced.renderStructuredMessages();
 assert.equal(card(reduced,7).querySelector('.bubble-typing'),null,'movimento reduzido: sem digitando');assert.equal(card(reduced,7).querySelectorAll('.message-line').some(l=>l.hidden),false);
 // Outra mensagem com quebra de linha não vira bolhas.
 const other=page(base({messages:[msg(8,'assistant','a\nb')],rei:{initiative:{message_id:7}}}));other.renderStructuredMessages();assert.equal(card(other,8).querySelector('.message-line'),null);
});

test('divisor "Nova" antes da primeira mensagem do Rei desde a última vista; alt das fotos com data',()=>{
 const state=base({messages:[msg(1,'assistant','antiga'),msg(2,'user','oi'),msg(3,'assistant','nova',{photo_ids:['f1','f2']})]});
 const s=page(state,{storage:{'meta-ui:rei-last-seen':'2'}});s.renderStructuredMessages();
 const keys=s.messages.children.map(c=>c.dataset.reiKey);assert.deepEqual(keys,['m1','m2','new','m3']);
 assert.equal(s.storage['meta-ui:rei-last-seen'],'3');
 const alts=card(s,3).all().filter(n=>n.tag==='img'&&n.src&&n.src.includes('/api/photos/')).map(n=>n.alt);
 assert.deepEqual(alts,['Foto 1 de 2 anexada à conversa em 30/12/2026','Foto 2 de 2 anexada à conversa em 30/12/2026']);
 const closed=page(base({messages:state.messages}),{open:false,storage:{'meta-ui:rei-last-seen':'1'}});closed.renderStructuredMessages();
 assert.equal(closed.messages.children.some(c=>c.dataset.reiKey==='new'),false,'chat fechado: sem divisor e sem marcar como visto');assert.equal(closed.storage['meta-ui:rei-last-seen'],'1');
});

test('revisão 3 (tela-divisor-nova-com-chat-aberto): o que chega com o chat aberto nunca ganha o divisor "Nova"',()=>{
 // Abre sem nada novo; a pessoa manda "quanto falta?" e a resposta chega com o chat aberto: sem divisor.
 const state=base({messages:[msg(1,'assistant','antiga'),msg(2,'user','oi'),msg(3,'assistant','vista')]});
 const s=page(state,{storage:{'meta-ui:rei-last-seen':'3'}});s.renderStructuredMessages();
 assert.equal(s.messages.children.some(c=>c.dataset.reiKey==='new'),false);
 state.messages.push(msg(4,'user','quanto falta?'),msg(5,'assistant','resposta'));s.renderStructuredMessages();
 assert.deepEqual(s.messages.children.map(c=>c.dataset.reiKey),['m1','m2','m3','m4','m5'],'a resposta que chegou com o chat aberto não é "Nova"');
 // Abre com uma mensagem nova: o divisor fica antes dela e não muda com o que chega depois.
 const other=base({messages:[msg(1,'assistant','antiga'),msg(2,'user','oi'),msg(3,'assistant','nova')]});
 const t=page(other,{storage:{'meta-ui:rei-last-seen':'2'}});t.renderStructuredMessages();
 other.messages.push(msg(4,'user','quanto falta?'),msg(5,'assistant','resposta'));t.renderStructuredMessages();
 assert.deepEqual(t.messages.children.map(c=>c.dataset.reiKey),['m1','m2','new','m3','m4','m5']);
});

test('abertura sem conversa: 3 exemplos clicáveis (C2)',()=>{
 const s=page(base());s.renderStructuredMessages();
 const welcome=s.messages.children[0];assert.deepEqual(buttons(welcome).map(b=>b.textContent),['Fazer um registro','Quanto falta?','Cadastrar empresa']);
 buttons(welcome)[2].click();assert.deepEqual(s.calls.sent,['cadastrar empresa']);
});

test('pagamentos do dia vistos ao abrir o chat (rei-seen, kind payday), uma vez por mensagem',async()=>{
 const state=base({messages:[msg(5,'assistant','Hoje tem R$ 200,00 de Bar Exemplo para receber. Já caiu?')],rei:{payday:{date:'2026-12-30',slot:'13',due:false,message_id:5,seen:false,items:['e1']}}});
 const s=page(state);s.renderStructuredMessages();await new Promise(r=>setImmediate(r));s.renderStructuredMessages();await new Promise(r=>setImmediate(r));
 assert.deepEqual(s.calls.posted.filter(c=>c[1].kind==='payday'),[['/api/rei-seen',{kind:'payday',message_id:5,request_key:'rei-seen:payday:2026-12-30:13:5'}]]);
 const seen=page(base({rei:{payday:{date:'2026-12-30',slot:'13',message_id:5,seen:true}}}));seen.renderStructuredMessages();await new Promise(r=>setImmediate(r));
 assert.deepEqual(seen.calls.posted,[]);
});

test('openReiWith (gancho da S7): abre o Rei e envia; com send:false só preenche o campo',()=>{
 const s=page(base(),{open:false});
 assert.equal(s.openReiWith('cadastrar empresa'),true);assert.deepEqual(s.calls.toggles,[true]);assert.deepEqual(s.calls.sent,['cadastrar empresa']);
 s.openReiWith('nova empresa',{send:false});assert.equal(s.input.value,'nova empresa');assert.equal(s.calls.sent.length,1);
 assert.equal(s.openReiWith('   '),false);
});

test('Enter (P4, D8): envia em todo aparelho; Shift+Enter quebra; composição e vazio sem foto não enviam',()=>{
 const k=(o)=>p.composerKey({key:'Enter',text:'recebi 200',photos:0,...o});
 assert.equal(k({}),'send');assert.equal(k({shiftKey:true}),'newline');
 assert.equal(k({isComposing:true}),'compose');assert.equal(k({keyCode:229}),'compose','composição: o Enter fica com o teclado');
 assert.equal(k({text:'   '}),'none');assert.equal(k({text:'',photos:1}),'send','foto sem texto envia');
 assert.equal(p.composerKey({key:'a',text:'x'}),'none');
 const app=fs.readFileSync(path.join(STATIC,'app.js'),'utf8'),html=fs.readFileSync(path.join(STATIC,'index.html'),'utf8');
 assert.ok(app.includes("$('message-input').addEventListener('keydown',"));
 assert.ok(app.includes("if(event.key!=='Enter'||action==='newline'||action==='compose')return;"),'Shift+Enter e composição seguem o padrão do navegador');
 assert.ok(app.includes('MetaPresentation.composerKey({key:event.key,shiftKey:event.shiftKey,isComposing:event.isComposing,keyCode:event.keyCode,text:event.target.value,photos:attached.length})'));
 assert.ok(app.includes("if(typeof form.requestSubmit==='function')form.requestSubmit();else form.dispatchEvent(new Event('submit',{cancelable:true}));"),'requestSubmit com a alternativa');
 assert.ok(/<textarea id="message-input" rows="1" enterkeyhint="send"/.test(html),'campo de 1 linha com a tecla "Enviar"');
 assert.equal(html.includes('online-dot'),false,'status sem a bolinha (C13)');
 assert.ok(app.includes("offline:'Responde na hora'"));
});

test('textos de "Editar" no cartão do chat viraram "Corrigir" (seção 8); landing com os chips novos',()=>{
 const assistant=fs.readFileSync(path.join(STATIC,'assistant.js'),'utf8'),landing=fs.readFileSync(path.join(STATIC,'landing.html'),'utf8');
 assert.equal(/centralButton\('Editar'/.test(assistant),false);assert.equal(assistant.includes("'Novo recebimento'"),false);
 assert.ok(landing.includes('<span class="chip chip-ghost">Corrigir</span>'));assert.equal(/chip-ghost">Editar</.test(landing),false);
 const html=fs.readFileSync(path.join(STATIC,'index.html'),'utf8');
 assert.equal(html.includes('O contador e o chat ainda não usam o prazo.'),false,'Acordos diz que o chat sugere o prazo');
 for(const file of ['assistant.js','app.js','presentation.js','rei-sync.js','emotion.js'])assert.equal(/[≈]|R\$\s*~|~\s*R\$/.test(fs.readFileSync(path.join(STATIC,file),'utf8')),false,file);
});

test('som curto ao Confirmar (B6): só com "Som" ligado; desligado (padrão), nenhum som e nenhum áudio criado',()=>{
 const run=sound=>{
  const made=[],store=sound?{'meta-ui:sound':sound}:{};
  class Audio{constructor(){made.push(this);this.state='running';this.currentTime=0;this.destination={};this.tones=0;}resume(){return Promise.resolve();}
   createGain(){return {gain:{setValueAtTime(){},exponentialRampToValueAtTime(){}},connect(){}};}createOscillator(){const ctx=this;return {type:'',frequency:{},connect(){},start(){ctx.tones++;},stop(){}};}}
  const sandbox={window:{AudioContext:Audio},document:{addEventListener(){}},matchMedia:()=>({matches:false}),localStorage:{getItem:k=>k in store?store[k]:null,setItem:(k,v)=>{store[k]=v;}}};
  vm.createContext(sandbox);
  vm.runInContext("const preference={get(key,fallback=null){try{return localStorage.getItem('meta-ui:'+key)??fallback;}catch{return fallback;}},set(){}};",sandbox);
  vm.runInContext(fs.readFileSync(path.join(STATIC,'emotion.js'),'utf8'),sandbox);
  return {played:vm.runInContext('playConfirmSound()',sandbox),made};
 };
 const off=run(null);assert.equal(off.played,false);assert.equal(off.made.length,0,'padrão desligado: nenhum áudio');
 assert.equal(run('off').made.length,0);
 const on=run('on');assert.equal(on.played,true);assert.equal(on.made[0].tones,1,'um toque curto');
 const app=fs.readFileSync(path.join(STATIC,'app.js'),'utf8');
 assert.ok(app.includes("if(path==='/api/apply'&&typeof playConfirmSound==='function')playConfirmSound();"),'toca no Confirmar (/api/apply)');
});
