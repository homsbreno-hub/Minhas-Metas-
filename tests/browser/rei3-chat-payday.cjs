/* Rei 3 (3.16.0), fatia S6: os pagamentos do dia chegam no horário com o ReiSync ativo (relógio fictício). Contrato em
 * docs/rei3/contratos.md, seções 4 e 9.1. WebKit e Chrome, celular de 390 px e computador de 1440 px, tema claro.
 * Servidor só de leitura (fixture.cjs, dados fictícios); o teste faz o papel do servidor nas duas respostas que mudam com a hora:
 *  - às 12:59:50 o estado diz que o próximo horário é 13:00 (rei.next_expiry_at) e nada venceu: nenhum pedido;
 *  - às 13:00 o ReiSync relê o painel, o estado diz rei.payday.due e o cliente faz UM POST /api/rei-payday;
 *  - a mensagem dos pagamentos aparece na conversa e o selo conta; novas consultas não repetem o pedido;
 *  - com created:false e retry_at (o servidor não interrompe o passo a passo), a nova tentativa vem no instante dado.
 * Uso: NODE_PATH="$HOME/Library/Caches/metas-browser/node_modules" node tests/browser/rei3-chat-payday.cjs
 */
const {buildState,startServer,FIXTURE_DATE}=require('./fixture.cjs');
const {ENGINES,SIZES,launch,context,until,loaded,checker}=require('./rei-common.cjs');
const SLOT=FIXTURE_DATE+'T13:00:00-03:00';
const TEXT='Hoje tem R$ 275,00 de Bar Exemplo para receber. Já caiu?';

(async()=>{
 const {check,finish}=checker();
 const base=buildState(),summary={};
 for(const engine of ENGINES){
  const browser=await launch(engine);
  try{
   for(const size of SIZES)for(const mode of ['cria','espera']){
    const label=`${engine} ${size.width} ${mode}`,state=structuredClone(base);
    const idle={date:FIXTURE_DATE,slot:null,due:false,next_slot:'13',next_at:SLOT,items:['e-ficticio'],message_id:null,seen:true};
    state.rei={...(state.rei||{}),reminders:'all',payday:idle,next_expiry_at:SLOT};
    const server=await startServer(state);
    try{
     const made=await context(browser,size,'claro'),errors=[];
     await made.clock.install({time:new Date(FIXTURE_DATE+'T12:59:50-03:00')});
     const page=await made.newPage();page.on('pageerror',e=>errors.push(e.message));
     // GET /api/state: depois das 13:00 (no relógio da página), o horário venceu.
     let due=false,created=false,stamp=0;const gen=()=>FIXTURE_DATE+'T13:00:00.'+String(++stamp).padStart(6,'0')+'-03:00';  // sempre mais novo
     await page.route('**/api/state',async route=>{
      const now=await page.evaluate(()=>Date.now()).catch(()=>0);
      if(!created&&now>=Date.parse(SLOT))due=true;
      const body={...state,generated_at:gen(),
       rei:{...state.rei,payday:due&&!created?{...idle,slot:'13',due:true,next_slot:'19',next_at:FIXTURE_DATE+'T19:00:00-03:00'}:state.rei.payday,next_expiry_at:due?FIXTURE_DATE+'T19:00:00-03:00':SLOT}};
      await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)});
     });
     let attempts=0;
     server.setPayday(()=>{
      attempts++;
      if(mode==='espera'&&attempts===1)return {created:false,retry_at:FIXTURE_DATE+'T13:02:00-03:00',state:{...state,generated_at:gen()}};
      created=true;const id=Math.max(...state.messages.map(m=>m.id))+1;
      state.messages=[...state.messages,{id,role:'assistant',text:TEXT,photo_ids:[],proposal:null,created_at:SLOT}];
      state.chat_options=[{label:'Já recebi',value:'recebi R$ 275,00 de Bar Exemplo previsto para '+FIXTURE_DATE.slice(8,10)+'/'+FIXTURE_DATE.slice(5,7)},{label:'Ainda não',value:'ainda não recebi'}];
      state.rei={...state.rei,payday:{...idle,slot:'13',due:false,next_slot:'19',message_id:id,seen:false},waiting:{count:1,items:[{kind:'payday',message_id:id}]},next_expiry_at:FIXTURE_DATE+'T19:00:00-03:00'};
      return {created:true,message_id:id,state:{...state,generated_at:gen()}};
     });
     await page.goto(server.origin+'/index.html');await loaded(page);
     await page.waitForTimeout(300);
     check(server.paydayRequests().length===0,`${label}: antes das 13:00, nenhum pedido (${server.paydayRequests().length})`);
     check(await page.evaluate(()=>typeof ReiSync!=='undefined'&&typeof ReiSync.payday==='function'),`${label}: ReiSync com o pagamento do dia`);
     // 13:00: o vencimento agendado pelo ReiSync relê o painel e pede os pagamentos do dia.
     await page.clock.fastForward(12000);
     await until(page,()=>true);await page.waitForTimeout(500);
     if(mode==='espera'){
      await page.waitForTimeout(300);
      check(server.paydayRequests().length===1,`${label}: primeira tentativa às 13:00 (${server.paydayRequests().length})`);
      check(!(await page.evaluate(t=>document.querySelector('#messages').textContent.includes(t),TEXT)),`${label}: com retry_at nada entra na conversa`);
      await page.clock.fastForward(60000);await page.waitForTimeout(300);
      check(server.paydayRequests().length===1,`${label}: antes de retry_at, nenhuma tentativa nova (${server.paydayRequests().length})`);
      await page.clock.fastForward(70000);await page.waitForTimeout(800);
     }
     const expected=mode==='espera'?2:1;
     await until(page,t=>document.querySelector('#messages').textContent.includes(t),TEXT,15000).catch(()=>{});
     const requests=server.paydayRequests();
     check(requests.length===expected&&requests.every(r=>r&&typeof r.request_key==='string'&&/^[\w-]{1,100}$/.test(r.request_key)),`${label}: ${expected} pedido(s) com request_key ${JSON.stringify(requests)}`);
     const shown=await page.evaluate(t=>({text:document.querySelector('#messages').textContent.includes(t),buttons:[...document.querySelectorAll('#messages .quick-replies button')].map(b=>b.textContent),
      badge:[...document.querySelectorAll('.rei-badge')].map(b=>b.textContent)}),TEXT);
     check(shown.text&&shown.buttons.join()==='Já recebi,Ainda não',`${label}: a mensagem dos pagamentos chegou com os botões ${JSON.stringify(shown)}`);
     if(!size.mobile||await page.locator('.view-nav .mobile-assistant').isVisible())check(shown.badge.length<=1,`${label}: um selo só ${JSON.stringify(shown.badge)}`);
     // Novas consultas e vencimentos não repetem o pedido do mesmo horário.
     await page.clock.fastForward(40000);await page.waitForTimeout(500);
     check(server.paydayRequests().length===expected,`${label}: sem pedido repetido (${server.paydayRequests().length})`);
     check(server.writes()===0,`${label}: escritas no servidor de leitura: ${server.writes()}`);
     check(errors.length===0,`${label}: erros na página ${errors.join(' | ')}`);
     summary[label]={pedidos:server.paydayRequests().length};
     await made.close();
    }finally{server.close();}
   }
  }finally{await browser.close();}
 }
 finish('rei3-chat-payday',{resumo:summary});
})().catch(error=>{console.error(error);process.exit(1);});
