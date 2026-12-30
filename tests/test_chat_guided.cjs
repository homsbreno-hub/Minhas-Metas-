// Passo a passo, botões de resposta rápida e abertura do dia (issue #24). Dados fictícios; sem navegador e sem rede.
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const p=require('../static/presentation.js');

const OPENING=[{label:'Fazer um registro',value:'fazer um registro'},{label:'Só vim conferir',value:'só vim conferir'},{label:'Quanto falta?',value:'quanto falta?'}];
const message=(id,role,text,extra={})=>({id,role,text,photo_ids:[],proposal:null,created_at:'2026-12-23T08:00:00-03:00',...extra});

test('abertura do dia: no computador o chat abre; no celular fica fechado e so aparece a pre-mensagem por 8 segundos',()=>{
 const first={ok:true,first:true,greeting:'Bom dia, Pessoa fictícia!',text:'Bom dia, Pessoa fictícia!\nVamos fazer algum registro hoje ou veio só conferir?',options:OPENING};
 assert.deepEqual(p.dayOpeningPlan(first,'desktop'),{show:true,openChat:true,teaser:null,teaserMs:0});
 assert.deepEqual(p.dayOpeningPlan(first,'mobile'),{show:true,openChat:false,teaser:'Bom dia, Pessoa fictícia!',teaserMs:8000});
 assert.deepEqual(p.dayOpeningPlan(first,undefined),{show:true,openChat:true,teaser:null,teaserMs:0});
 // Segundo acesso do dia (outro aparelho, outra aba) ou resposta estranha: nada acontece.
 for(const repeated of [{ok:true,first:false},{},null,undefined,{first:'true'},{first:1}])for(const mode of ['desktop','mobile'])
  assert.deepEqual(p.dayOpeningPlan(repeated,mode),{show:false,openChat:false,teaser:null,teaserMs:0});
 assert.equal(p.dayOpeningPlan({first:true,greeting:'  '},'mobile').teaser,'Olá!');
 const before=JSON.stringify(first);p.dayOpeningPlan(first,'mobile');assert.equal(JSON.stringify(first),before);
});
test('botoes de resposta: so valem enquanto a ultima mensagem da conversa for a do assistente',()=>{
 const state={messages:[message(1,'user','oi'),message(2,'assistant','Olá!')],chat_options:OPENING};
 assert.deepEqual(p.quickReplies(state),OPENING);
 assert.notEqual(p.quickReplies(state)[0],OPENING[0],'devolve cópias');
 assert.deepEqual(p.quickReplies({...state,messages:[...state.messages,message(3,'user','quanto falta?')]}),[]);
 assert.deepEqual(p.quickReplies({...state,messages:[]}),[]);
 for(const broken of [undefined,null,'texto',{},{0:'x'}])assert.deepEqual(p.quickReplies({...state,chat_options:broken}),[]);
 assert.deepEqual(p.quickReplies(null),[]);
 const mixed=[{label:'Hoje',value:'Hoje'},{label:'',value:'x'},{label:'Sem valor'},{label:7,value:'7'},null,{label:'Ontem',value:'Ontem',extra:'ignorado'}];
 assert.deepEqual(p.quickReplies({...state,chat_options:mixed}),[{label:'Hoje',value:'Hoje'},{label:'Ontem',value:'Ontem'}]);
 const many=Array.from({length:12},(_,i)=>({label:'Opção '+i,value:String(i)}));
 assert.equal(p.quickReplies({...state,chat_options:many}).length,8);
});

// Página mínima de mentira: só o necessário para montar mensagens, cartões, botões e a pré-mensagem.
function page(state,{open=false}={}){
 const registry=new Map(),timers=[];
 const make=(tag,cls,text)=>{
  const made={tag,className:cls||'',textContent:text===undefined?'':text,children:[],dataset:{},attributes:{},style:{},disabled:false,scrollHeight:0,scrollTop:0,clientHeight:0,
   classList:{add(name){made.className+=' '+name;}},
   append(...items){made.children.push(...items);for(const item of items)if(item&&item.id)registry.set(item.id,item);},
   replaceChildren(...items){made.children=[...items];},
   setAttribute(name,value){made.attributes[name]=value;},
   addEventListener(type,fn){made['on'+type]=fn;},
   remove(){made.removed=true;if(made.id&&registry.get(made.id)===made)registry.delete(made.id);},
   focus(){},querySelector(){return null;},getBoundingClientRect(){return made.rect||{left:16,right:60,bottom:120,width:0};},
   get childElementCount(){return made.children.length;}};
  return made;
 };
 const calls={applied:[],posted:[],refreshed:0,toasts:[],sent:[],toggled:[],edited:0};
 const messages=make('div','messages'),anchor=make('button','button','Rei');anchor.id='open-assistant';
 registry.set('messages',messages);registry.set('open-assistant',anchor);
 const body=make('body','');
 const sandbox={state,calls,node:make,MetaPresentation:p,console,busy:false,assistantOpen:open,
  document:{addEventListener(){},body,documentElement:{clientWidth:390}},window:{scrollX:0,scrollY:40},
  $:id=>registry.get(id)||null,
  setTimeout:(fn,ms)=>{timers.push({fn,ms,cleared:false});return timers.length;},clearTimeout:id=>{if(id&&timers[id-1])timers[id-1].cleared=true;},
  cash:cents=>'R$ '+(cents/100).toFixed(2).replace('.',','),
  dateLabel:iso=>iso?iso.slice(8,10)+'/'+iso.slice(5,7):'A definir',
  statusBadge:presentation=>make('span','pill status-'+presentation.key,presentation.icon+' '+presentation.label),
  centralButton:(label,fn,primary=false)=>{const button=make('button','button'+(primary?' primary':''),label);button.click=fn;return button;},
  centralMoney:value=>Math.round(Number(String(value).replace(',','.'))*100),
  centralField:(root,label,type,value='')=>{calls.edited++;const input=make(type==='select'?'select':'input');input.label=label;input.value=value;root.append(input);return input;},
  applyCentralProposal:proposal=>calls.applied.push(proposal.id),
  api:async(route,data)=>{calls.posted.push([route,data]);return {};},
  refresh:async()=>{calls.refreshed++;},
  toast:text=>calls.toasts.push(text),
  sendChat:value=>calls.sent.push(value),
  toggleAssistant:(value,remember=true)=>{calls.toggled.push([value,remember]);if(value)sandbox.hideOpeningTeaser();}};
 vm.createContext(sandbox);
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../static/assistant.js'),'utf8'),sandbox);
 return Object.assign(sandbox,{timers,messages,body,registry});
}
const flat=root=>[root,...root.children.flatMap(flat)];
const texts=root=>flat(root).map(n=>n.textContent).filter(Boolean);
const buttons=root=>flat(root).filter(n=>n.tag==='button');
const guidedCard=(extra={})=>({id:'g1',kind:'payment',status:'pending',guided:true,source:'Bar Exemplo',amounts:['180.00'],date:'2026-12-22',income_category:'freelance',label:'Freelance recebido',revision:0,...extra});

test('botoes de resposta sao desenhados com textContent e tocar envia o valor como se fosse digitado',()=>{
 const sandbox=page({date:'2026-12-23',ledger:[]});
 const box=sandbox.renderQuickReplies([...OPENING,{label:'<img src=x onerror=alert(1)>',value:'<b>valor</b>'}]);
 assert.equal(box.className,'quick-replies');
 assert.deepEqual(buttons(box).map(b=>b.textContent),['Fazer um registro','Só vim conferir','Quanto falta?','<img src=x onerror=alert(1)>']);
 assert.equal(flat(box).some(n=>n.tag==='img'||n.tag==='b'),false,'marcação vira texto');
 assert.deepEqual(sandbox.calls.sent,[],'montar os botões não envia nada');
 buttons(box)[1].click();buttons(box)[3].click();
 assert.deepEqual(sandbox.calls.sent,['só vim conferir','<b>valor</b>']);
 assert.equal(sandbox.calls.posted.length,0,'o envio passa pelo mesmo caminho da mensagem digitada');
});
test('botoes ficam abaixo da ultima mensagem do assistente e somem quando ela deixa de ser a ultima',()=>{
 const state={date:'2026-12-23',ledger:[],received_cents:0,pending_cents:0,monthly_gap_cents:null,chat_options:OPENING,
  messages:[message(1,'assistant','Mensagem antiga'),message(2,'user','oi'),message(3,'assistant','Bom dia, Pessoa fictícia!',{opening:true})]};
 const sandbox=page(state);sandbox.renderStructuredMessages();
 const cards=sandbox.messages.children;
 assert.equal(cards.length,3);
 assert.deepEqual(buttons(cards[2]).map(b=>b.textContent),['Fazer um registro','Só vim conferir','Quanto falta?']);
 assert.equal(cards[2].children[cards[2].children.length-1].className,'quick-replies','depois do texto da mensagem');
 assert.deepEqual(buttons(cards[0]),[]);assert.deepEqual(buttons(cards[1]),[]);
 buttons(cards[2])[0].click();assert.deepEqual(sandbox.calls.sent,['fazer um registro']);
 state.messages.push(message(4,'user','quanto falta?'));sandbox.renderStructuredMessages();
 assert.deepEqual(flat(sandbox.messages).filter(n=>n.className==='quick-replies'),[]);
});
test('cartao do passo a passo: so os tres botoes, sem limite de tempo',async()=>{
 const sandbox=page({date:'2026-12-23',ledger:[],workplaces:[],active_shift:null}),proposal=guidedCard(),root=sandbox.renderStructuredProposal(proposal,true);
 assert.deepEqual(buttons(root).map(b=>b.textContent),['Confirmar lançamento','Corrigir','Descartar']);
 assert(buttons(root)[0].className.includes('primary'));
 assert.deepEqual(texts(root),['Confirmar lançamento','Corrigir','Descartar'],'o resumo de uma linha é a mensagem; o cartão não repete os dados');
 assert.equal(sandbox.calls.applied.length+sandbox.calls.posted.length,0,'montar o cartão não envia nada');
 assert.equal(sandbox.timers.length,0,'nenhum temporizador: o cartão espera a escolha');
 buttons(root)[0].click();assert.deepEqual(sandbox.calls.applied,['g1']);
 await buttons(root)[2].click();
 assert.deepEqual(JSON.parse(JSON.stringify(sandbox.calls.posted)),[['/api/discard',{id:'g1'}]]);assert.equal(sandbox.calls.refreshed,1);
 buttons(root)[1].click();
 const form=flat(root).find(n=>n.tag==='form');assert(form,'Editar abre a revisão no próprio cartão');
 assert(sandbox.calls.edited>=3);
 assert.equal(flat(form).find(n=>n.tag==='textarea').value,'180,00');  // formato brasileiro na edição (issue #89); 18000 centavos como antes
});
test('cartao do passo a passo que quita um valor a receber usa o valor do lancamento na edicao',()=>{
 const row={id:'e1',source:'Bar Exemplo',amount_cents:25000,status:'pending',due_on:'2027-01-05',revision:0};
 const sandbox=page({date:'2026-12-23',ledger:[row],workplaces:[],active_shift:null}),proposal={id:'g2',kind:'receive',status:'pending',guided:true,entry_id:'e1',date:'2026-12-23',revision:0};
 const root=sandbox.renderStructuredProposal(proposal);
 assert.deepEqual(buttons(root).map(b=>b.textContent),['Confirmar lançamento','Corrigir','Descartar']);
 buttons(root)[1].click();
 assert.equal(flat(root).find(n=>n.tag==='textarea').value,'250,00');  // issue #89: mesmo valor, formato brasileiro
});
test('cartao do passo a passo resolvido mostra so o resultado e os demais cartoes nao mudam',()=>{
 const sandbox=page({date:'2026-12-23',ledger:[{id:'e9',request_key:'g1',status:'received'}],workplaces:[],active_shift:null});
 const applied=sandbox.renderStructuredProposal(guidedCard({status:'applied'}));
 assert.deepEqual(buttons(applied),[]);assert(texts(applied).some(t=>t.includes('Recebimento registrado')));
 const discarded=sandbox.renderStructuredProposal(guidedCard({status:'discarded'}));
 assert.deepEqual(buttons(discarded),[]);assert(texts(discarded).some(t=>t.includes('Descartado')));
 const plain=sandbox.renderStructuredProposal(guidedCard({id:'p2',guided:undefined}));
 assert.deepEqual(buttons(plain).map(b=>b.textContent),['Confirmar','Corrigir','Descartar']);  // Rei 3 (B5): Editar vira Corrigir; Cancelar vira o link Descartar
 const cancel=sandbox.renderStructuredProposal({id:'c1',kind:'cancel_entry',status:'pending',entry_id:'e9',entry_revision:0,guided:true});
 assert.equal(buttons(cancel).some(b=>b.textContent==='Confirmar lançamento'),false,'cancelamento continua com o cartão próprio');
});
test('pre-mensagem do celular: fica perto do botao do chat, some sozinha e abre a conversa ao toque',()=>{
 const sandbox=page({date:'2026-12-23',ledger:[]});
 sandbox.showOpeningTeaser('Bom dia, Pessoa fictícia!',8000);
 const bubble=sandbox.$('opening-teaser');
 assert(bubble,'pré-mensagem criada');
 assert.equal(bubble.textContent,'Bom dia, Pessoa fictícia!');assert.equal(bubble.tag,'button');assert.equal(bubble.className,'opening-teaser');
 assert.deepEqual([bubble.style.top,bubble.style.left],['168px','16px'],'logo abaixo do botão do chat');
 assert.equal(sandbox.body.children.includes(bubble),true);
 assert.deepEqual(sandbox.timers.map(t=>t.ms),[8000]);
 assert.deepEqual(sandbox.calls.toggled,[],'o chat continua fechado');
 sandbox.timers[0].fn();
 assert.equal(sandbox.$('opening-teaser'),null,'some sozinha depois do tempo');assert.equal(bubble.removed,true);
 assert.deepEqual(sandbox.calls.toggled,[]);
 // Tocar na pré-mensagem abre o chat e ela some na hora.
 sandbox.showOpeningTeaser('Boa noite, Pessoa fictícia!',8000);
 const second=sandbox.$('opening-teaser');second.onclick();
 assert.deepEqual(sandbox.calls.toggled,[[true,true]]);assert.equal(sandbox.$('opening-teaser'),null);assert.equal(sandbox.timers[1].cleared,true);
 // Abrir o chat pelo botão também tira a pré-mensagem; sem saudação ou sem o botão, nada aparece.
 sandbox.showOpeningTeaser('Boa tarde!',8000);sandbox.toggleAssistant(true);assert.equal(sandbox.$('opening-teaser'),null);
 sandbox.showOpeningTeaser('',8000);assert.equal(sandbox.$('opening-teaser'),null);
 sandbox.registry.delete('open-assistant');sandbox.showOpeningTeaser('Bom dia!',8000);assert.equal(sandbox.$('opening-teaser'),null);
});
test('pre-mensagem com o botao do chat a direita do cabecalho encosta pela direita dele, dentro da tela',()=>{
 const sandbox=page({date:'2026-12-23',ledger:[]}),anchor=sandbox.$('open-assistant'),append=sandbox.document.body.append;
 // Cabeçalho de uma linha do celular (390 px): botão "Chat" entre 262 e 330 px; a bolha tem 220 px e não cabe a partir da esquerda dele.
 anchor.rect={left:262,right:330,bottom:60,width:68};
 sandbox.document.body.append=(...items)=>{for(const item of items)if(item.id==='opening-teaser')item.rect={left:0,right:220,bottom:0,width:220};return append(...items);};
 sandbox.showOpeningTeaser('Bom dia, Pessoa fictícia!',8000);
 const bubble=sandbox.$('opening-teaser');
 assert.deepEqual([bubble.style.top,bubble.style.left,bubble.dataset.side,bubble.style.visibility],['108px','110px','end',''],'termina na borda direita do botão');
 // Botão quase na borda: a bolha não passa da margem de 8 px da tela.
 anchor.rect={left:330,right:388,bottom:60,width:58};sandbox.showOpeningTeaser('Bom dia!',8000);
 assert.equal(sandbox.$('opening-teaser').style.left,'162px');
 // Botão à esquerda (consulta ou cabeçalho antigo): continua saindo da esquerda dele.
 anchor.rect={left:16,right:80,bottom:60,width:64};sandbox.showOpeningTeaser('Bom dia!',8000);
 assert.deepEqual([sandbox.$('opening-teaser').style.left,sandbox.$('opening-teaser').dataset.side],['16px','start']);
});
test('pre-mensagem leva a saudacao como texto, nunca como marcacao',()=>{
 const sandbox=page({date:'2026-12-23',ledger:[]});
 sandbox.showOpeningTeaser('<img src=x onerror=alert(1)>',8000);
 const bubble=sandbox.$('opening-teaser');
 assert.equal(bubble.textContent,'<img src=x onerror=alert(1)>');assert.equal(flat(bubble).some(n=>n.tag==='img'),false);
});
test('atalho Fazer um registro inicia o passo a passo e a abertura do dia e pedida uma vez ao carregar',()=>{
 const assistant=fs.readFileSync(path.join(__dirname,'../static/assistant.js'),'utf8'),app=fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8');
 assert(assistant.includes("{label:'Fazer um registro',mode:'send',text:'fazer um registro'}"));
 assert(assistant.indexOf("label:'Fazer um registro'")<assistant.indexOf("label:'Lançar recebimento'"),'primeiro atalho');
 assert.equal(/innerHTML/.test(assistant.replace(/holder\.innerHTML/g,'')),false,'nada do chat entra por innerHTML');
 assert(app.includes("api('/api/day-open',{})"));assert(app.includes('refresh().then(openDay)'));
 assert(app.includes("MetaPresentation.dayOpeningPlan(opening,document.documentElement.dataset.displayMode,chat)"));
 assert.equal(/Math\.random/.test(assistant+app),false);
});
test('abertura do dia nao muda a preferencia guardada do painel do chat',()=>{
 const experience=fs.readFileSync(path.join(__dirname,'../static/experience.js'),'utf8'),app=fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8');
 assert(experience.includes("function toggleAssistant(open,remember=true){assistantOpen=open;if(remember)preference.set('assistant',open?'open':'closed');"));
 assert(app.includes('toggleAssistant(true,false)'));assert(app.includes('toggleAssistant(false,false)'));
 const css=fs.readFileSync(path.join(__dirname,'../static/display-mode.css'),'utf8')+fs.readFileSync(path.join(__dirname,'../static/experience.css'),'utf8');
 assert(css.includes('.opening-teaser{display:none}'),'no computador a pré-mensagem não aparece');
 assert(css.includes('html[data-display-mode="mobile"] .opening-teaser{display:block'));
});

// ---- Correções da revisão: resumo do cartão fora do chat, reenvio, abertura em aba que fica aberta e fechamento automático.
test('fora do chat (Esperando voce) o cartao do passo a passo mostra empresa, valor, data e tipo antes dos botoes',()=>{
 const state={date:'2026-12-23',ledger:[{id:'e1',source:'Bar Exemplo',amount_cents:25000,status:'pending',due_on:'2027-01-05',revision:0}],workplaces:[{id:'w1',name:'Bar Exemplo'}],active_shift:null};
 const sandbox=page(state),central=sandbox.renderStructuredProposal(guidedCard());
 assert.deepEqual(texts(central),['Registro do passo a passo','Freelance recebido · Bar Exemplo · R$ 180,00 · em 22/12.','Confirmar lançamento','Corrigir','Descartar']);
 assert.equal(flat(central).find(n=>n.className==='guided-summary').tag,'p');
 assert.equal(sandbox.calls.applied.length+sandbox.calls.posted.length,0);
 // Dentro da mensagem do chat, o resumo é a própria mensagem: o cartão não repete os dados.
 assert.deepEqual(texts(sandbox.renderStructuredProposal(guidedCard(),true)),['Confirmar lançamento','Corrigir','Descartar']);
 sandbox.state.messages=[message(1,'assistant','Resumo: Freelance recebido · Bar Exemplo · R$ 180,00 · em 22/12.',{proposal:guidedCard()})];
 sandbox.state.received_cents=0;sandbox.state.pending_cents=0;sandbox.state.monthly_gap_cents=null;sandbox.renderStructuredMessages();
 assert.equal(flat(sandbox.messages).some(n=>n.className==='guided-summary'),false);
 const settle=sandbox.renderStructuredProposal({id:'g2',kind:'receive',status:'pending',guided:true,entry_id:'e1',date:'2026-12-23',notes:'pix do gerente',revision:0});
 assert(texts(settle).includes('Recebimento de R$ 250,00 de Bar Exemplo em 23/12, quitando o que já estava a receber. Observação: “pix do gerente”.'));
 const hostile=sandbox.renderStructuredProposal(guidedCard({source:'<img src=x onerror=alert(1)>'}));
 assert.equal(flat(hostile).some(n=>n.tag==='img'),false,'o resumo entra por textContent');
});
test('resumo do cartao acompanha a proposta: datas com ano, local novo so quando vai ser cadastrado e descricao digitada',()=>{
 const state={date:'2026-12-23',ledger:[],workplaces:[{id:'w1',name:'Bar Exemplo'}]};
 const pending={kind:'pending',guided:true,source:'Cantina Fictícia',amounts:['1250,50'],income_category:'freelance',date:'2027-01-05',work_date:'2026-12-22',label:'Freelance a receber',new_workplace:{mode:'hourly',amount:'25.00'}};
 assert.equal(p.guidedSummary(pending,state),'Freelance a receber · Cantina Fictícia · R$ 1.250,50 · trabalho em 22/12 · pagamento previsto para 05/01/2027 · local novo: R$ 25,00 por hora.');
 assert.equal(p.guidedSummary({...pending,source:'bar exemplo'},state),'Freelance a receber · bar exemplo · R$ 1.250,50 · trabalho em 22/12 · pagamento previsto para 05/01/2027.');
 assert.equal(p.guidedSummary({...pending,income_category:'project',label:'parcela final',work_date:null},state),'Projeto a receber · Cantina Fictícia · R$ 1.250,50 · pagamento previsto para 05/01/2027 · cliente novo: R$ 25,00 por hora · “parcela final”.');
 // Projeto também cadastra o cliente junto (issue #34); o valor fixo de projeto é por entrega. Salário não tem cadastro.
 assert.equal(p.guidedSummary({...pending,income_category:'project',work_date:null,new_workplace:{mode:'fixed',amount:'1500.00'}},state).endsWith(' · cliente novo: valor fixo de R$ 1.500,00 por entrega · “Freelance a receber”.'),true);
 assert.equal(p.guidedSummary({...pending,income_category:'salary',label:'Salário a receber'},state),'Salário a receber · Cantina Fictícia · R$ 1.250,50 · trabalho em 22/12 · pagamento previsto para 05/01/2027.');
 assert.equal(p.guidedSummary({...pending,new_workplace:{mode:'fixed',amount:'0.00'}},state).endsWith(' · local novo: valor a combinar.'),true);
 assert.equal(p.guidedSummary({...pending,new_workplace:{mode:'fixed',amount:'200.00'}},state).endsWith(' · local novo: valor fixo de R$ 200,00.'),true);
 assert.equal(p.guidedSummary({kind:'scheduled',guided:true,source:'Empresa Beta',amounts:['2800.00'],income_category:'salary',date:'2027-01-05',label:'Salário programado'},state),'Salário programado · Empresa Beta · R$ 2.800,00 · pagamento previsto para 05/01/2027.');
 assert.equal(p.guidedSummary({kind:'payment',guided:true},null),'Freelance recebido · empresa a conferir · valor a conferir · em sem data.');
 assert.equal(p.guidedSummary({kind:'receive',guided:true,entry_id:'sumiu',date:'2026-12-23'},state),'Recebimento em 23/12, quitando o que já estava a receber.');
 // Local cadastrado escrito sem acento ou com espaços a mais é o mesmo local: o resumo não promete cadastrar de novo (mesma chave do servidor).
 const accented={...state,workplaces:[...(state.workplaces||[]),{id:'w-cafe',name:'Café Central'}]};
 for(const written of ['Cafe Central','café  central',' CAFÉ CENTRAL '])
  assert.equal(p.guidedSummary({...pending,source:written},accented).includes('local novo'),false,written);
 assert.equal(p.placeKey(' Café  Central '),'cafe central');
 const before=JSON.stringify(pending);p.guidedSummary(pending,state);assert.equal(JSON.stringify(pending),before);
});
test('reenvio do chat: a chave so e reaproveitada enquanto a conversa nao avanca',()=>{
 const before=[message(1,'user','250'),message(2,'assistant','Em que dia foi o trabalho?')];
 const first=p.chatSignature('Hoje',[],before);
 assert.equal(p.chatSignature('Hoje',[],before),first,'falha sem resposta do servidor: mesmo envio, mesma chave');
 const after=[...before,message(3,'user','Hoje'),message(4,'assistant','Qual a previsão de pagamento?')];
 assert.notEqual(p.chatSignature('Hoje',[],after),first,'a resposta chegou: o mesmo botão na etapa seguinte é outra resposta');
 assert.notEqual(p.chatSignature('Ontem',[],before),first);
 assert.notEqual(p.chatSignature('Hoje',['foto1'],before),first);
 assert.equal(p.chatSignature('Hoje',['a','b'],before),'Hoje|a,b|2');
 for(const empty of [undefined,null,[],'texto'])assert.equal(p.chatSignature('oi',[],empty),'oi||0');
 assert.equal(p.chatSignature(undefined,undefined,undefined),'||0');
 const app=fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8');
 assert(app.includes('const sig=MetaPresentation.chatSignature(value,photos.map(a=>a.id),state?.messages);if(chatRetry?.sig!==sig)chatRetry={sig,key:crypto.randomUUID()};'));
 assert.equal(app.includes("const sig=value+'|'"),false);
});
test('abertura do dia e pedida de novo quando a data do painel muda, sem repetir no mesmo dia',()=>{
 assert.equal(p.dayOpeningDue(null,{date:'2026-12-24'}),true);
 assert.equal(p.dayOpeningDue('2026-12-24',{date:'2026-12-24'}),false);
 assert.equal(p.dayOpeningDue('2026-12-24',{date:'2026-12-25'}),true,'aba que ficou aberta de um dia para o outro');
 for(const missing of [null,undefined,{},{date:''},{date:20261224}])assert.equal(p.dayOpeningDue(null,missing),false);
 const app=fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8');
 assert(app.includes('MetaPresentation.dayOpeningDue(dayOpeningDate,state)'));
 assert.equal(/dayOpeningAsked/.test(app),false,'o controle é por data, não um booleano por carregamento');
 assert(app.includes("api('/api/day-open',{});dayOpeningDate=day;"),'a data só é marcada depois da resposta: uma falha é tentada de novo');
 // Rei 2 (3.15.0): a atualização periódica completa fica para o servidor sem /api/version; a consulta de versão e a volta para a
 // aba são do ReiSync, que chama openDay quando a data ou o mês mudam (tests/test_rei2_sync.cjs).
 assert(app.includes("setInterval(()=>{if(state&&!busy&&!versionLive())refresh('poll').then(openDay).then(paydayFallback).catch(()=>{});},60000);"),'a atualização periódica também pede a abertura (e, na Rei 3, confere os pagamentos do dia)');
 assert(app.includes("document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible'&&state&&!busy)refresh('poll').then(openDay)"),'sem o rei-sync.js, a volta para a aba atualiza');
 assert(app.includes('ReiSync.start()'));
});
test('abertura do dia no celular nao fecha o chat que a propria pessoa abriu',()=>{
 const first={ok:true,first:true,greeting:'Bom dia, Pessoa fictícia!'};
 assert.deepEqual(p.dayOpeningPlan(first,'mobile','user'),{show:true,openChat:true,teaser:null,teaserMs:0});
 assert.deepEqual(p.dayOpeningPlan(first,'mobile','restored'),{show:true,openChat:false,teaser:'Bom dia, Pessoa fictícia!',teaserMs:8000});
 assert.deepEqual(p.dayOpeningPlan(first,'mobile','closed'),p.dayOpeningPlan(first,'mobile'));
 for(const chat of ['closed','restored','user'])assert.deepEqual(p.dayOpeningPlan(first,'desktop',chat),{show:true,openChat:true,teaser:null,teaserMs:0});
 assert.deepEqual(p.dayOpeningPlan({first:false},'mobile','user'),{show:false,openChat:false,teaser:null,teaserMs:0});
 const app=fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8'),experience=fs.readFileSync(path.join(__dirname,'../static/experience.js'),'utf8');
 assert(app.includes("const chat=!assistantOpen?'closed':assistantRestored?'restored':'user'"));
 assert(app.indexOf("api('/api/day-open',{})")<app.indexOf("const chat=!assistantOpen"),'o estado do painel é lido depois da resposta do servidor');
 assert(experience.includes("if(preference.get('assistant')==='open'){toggleAssistant(true);assistantRestored=true;}"));
 assert(experience.includes("$('assistant-panel').addEventListener(type,()=>{assistantRestored=false;});"));
});
test('fechamento automatico depois de So vim conferir e cancelado por qualquer outra acao no chat',()=>{
 const app=fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8'),experience=fs.readFileSync(path.join(__dirname,'../static/experience.js'),'utf8');
 assert(app.includes("if(busy||(!value&&!photos.length))return;busy=true;clearTimeout(assistantCloseTimer);"),'um novo envio cancela o fechamento');
 assert(app.includes('if(assistantOpen&&!busy&&chatMark()===mark)toggleAssistant(false);'),'só fecha se a conversa ainda termina no agradecimento');
 assert(experience.includes("assistantRestored=false;clearTimeout(assistantCloseTimer);"),'abrir ou fechar o painel à mão também cancela');
 assert.equal((app.match(/let [^;]*assistantCloseTimer/g)||[]).length+(experience.match(/let [^;]*assistantCloseTimer/g)||[]).length,1,'declarado uma única vez');
});
test('botoes de resposta quebram linha e o chat nao tem mais a faixa de nota (#46)',()=>{
 const experience=fs.readFileSync(path.join(__dirname,'../static/experience.css'),'utf8'),mode=fs.readFileSync(path.join(__dirname,'../static/display-mode.css'),'utf8');
 const rule=experience.match(/\.quick-replies \.button\{([^}]*)\}/)[1];
 for(const declaration of ['white-space:normal','max-width:100%','overflow-wrap:anywhere'])assert(rule.includes(declaration),declaration);
 const index=fs.readFileSync(path.join(__dirname,'../static/index.html'),'utf8');
 assert.equal(index.includes('id="chat-note"'),false,'sem a faixa, ela não empurra o campo com o teclado aberto');
 assert.equal(mode.includes('.chat-note'),false);
 const central=fs.readFileSync(path.join(__dirname,'../static/central.js'),'utf8');
 assert(central.includes('saved.removed_workplace'),'o aviso do desfazer diz quando o local cadastrado junto saiu');
 assert(central.includes('saved.kept_workplace'),'e quando o cliente cadastrado junto ficou porque já está em uso');
});
test('issue #45: cartao do passo a passo que troca a forma do cliente diz isso antes dos botoes',()=>{
 const state={date:'2026-12-23',ledger:[],workplaces:[{id:'bar-exemplo',name:'Bar Exemplo',mode:'fixed',amount_cents:0}],active_shift:null};
 const change={id:'bar-exemplo',mode:'hourly',amount:'30.00',expected:{mode:'fixed',amount_cents:0}};
 const card=guidedCard({kind:'pending',amounts:['90.00'],hours:'3:00',date:'2026-12-24',work_date:'2026-12-22',label:'Freelance a receber',workplace_id:'bar-exemplo',workplace_change:change});
 const summary='Freelance a receber · Bar Exemplo · R$ 90,00 (3h00) · trabalho em 22/12 · pagamento previsto para 24/12 · muda a forma de pagamento de Bar Exemplo para por hora (R$ 30,00/h) daqui em diante.';
 assert.equal(p.guidedSummary(card,state),summary);
 const sandbox=page(state),central=sandbox.renderStructuredProposal(card);
 assert.deepEqual(texts(central),['Registro do passo a passo',summary,'Confirmar lançamento','Corrigir','Descartar']);
 assert.equal(p.guidedSummary({...card,workplace_change:{...change,mode:'fixed',amount:'0.00'}},state).endsWith(' · muda a forma de pagamento de Bar Exemplo para valor fixo (a combinar) daqui em diante.'),true);
});
