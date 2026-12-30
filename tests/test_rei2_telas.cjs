/* Rei 2 (S7): lógica da tela de mês não batido sem navegador (static/rei-screens.js). A tela em si é conferida em
 * tests/browser/rei-mes-nao-batido.cjs. Só dados fictícios. */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const screens=require('../static/rei-screens.js');

const MISSED={month:'2027-01',target_cents:300000,received_cents:120000,source:'ciclo'};
const withMissed=(missed=MISSED,extra={})=>({date:'2027-02-03',month:'2027-02',owner:'Alex',rei:{due:{missed_month:missed},reminders:'all'},...extra});
function memoryStorage(initial={}){const data={...initial};return {data,getItem:k=>Object.prototype.hasOwnProperty.call(data,k)?data[k]:null,setItem:(k,v)=>{data[k]=String(v);},removeItem:k=>{delete data[k];}};}
function setup({fail=false,storage=memoryStorage()}={}){
 const box={sent:[],applied:[],fail,storage};let n=0;
 screens.configure({storage:()=>box.storage,key:()=>'chave-'+(++n),now:()=>'2027-02-03T10:00:00-03:00',
  send:async(path,body)=>{box.sent.push({path,body});if(box.fail){const e=Error('falhou');e.status=503;throw e;}return {ok:true,state:{rei:{due:{missed_month:null},reminders:'all'}}};},
  apply:(next,origin)=>box.applied.push(origin),current:()=>null});
 return box;
}

test('números e frase: recebido até agora e meta, sem previsto, com a frase da S3',()=>{
 const v=screens.view({...MISSED,pending_cents:999999},'Alex');
 assert.equal(v.label,'Recebido em janeiro, até agora');
 assert.equal(v.value.replace(/\s/g,' '),'R$ 1.200,00');
 assert.equal(v.target.replace(/\s/g,' '),'Meta de janeiro: R$ 3.000,00.');
 assert.match(v.phrase,/^Alex, até agora você recebeu R\$\s1\.200,00 em janeiro\. Nem todo mês é igual, e tudo bem\. Janeiro não foi tão fácil, mas o Rei acredita muito no seu potencial\. O mês novo pode ser melhor\. Vamos juntos nessa\.$/);
 assert.ok(!/9\.999,99|13\.199,99/.test(JSON.stringify(v)),'o previsto não aparece');
 assert.match(screens.view(MISSED,'').phrase,/^Até agora, você recebeu R\$\s1\.200,00 em janeiro\./);
 assert.equal(screens.view({...MISSED,text:'Frase do servidor.'},'Alex').phrase,'Frase do servidor.');
 assert.deepEqual([v.keep,v.adjust],['Manter meta','Ajustar']);
 for(const s of Object.values(v))assert.ok(!/[~≈]|obrigad|bem-vind|pront[oa]|cansad/i.test(s),s);
});

test('valid recusa o que não dá para mostrar com verdade',()=>{
 assert.ok(screens.valid(MISSED));
 assert.equal(screens.valid({...MISSED,received_cents:300000}),null);
 assert.equal(screens.valid({...MISSED,target_cents:0}),null);
 assert.equal(screens.valid({...MISSED,month:'2027-13'}),null);
 assert.equal(screens.valid({...MISSED,received_cents:-1}),null);
 assert.equal(screens.valid(null),null);
});

test('fechar envia a marca do mês com request_key, suprime e aplica o estado da resposta',async()=>{
 const box=setup();
 assert.equal(screens.check(withMissed()),false);// sem DOM não abre
 const result=await screens._dismiss(MISSED);
 assert.equal(result,'sent');
 assert.deepEqual(box.sent,[{path:'/api/rei-seen',body:{kind:'missed_month',month:'2027-01',request_key:'chave-1'}}]);
 assert.deepEqual(box.applied,['seen']);
 assert.equal(box.storage.getItem(screens.STORAGE_KEY),null,'confirmado: nada pendente');
 assert.ok(screens._suppressed('2027-01'),'nesta página o mês não volta');
 // Só a rota da marca: nada de meta.
 assert.ok(box.sent.every(s=>s.path==='/api/rei-seen'));
});

test('fechar com falha guarda o pendente no localStorage antes de enviar',async()=>{
 const box=setup({fail:true});
 assert.equal(await screens._dismiss(MISSED),'failed');
 assert.deepEqual(JSON.parse(box.storage.getItem(screens.STORAGE_KEY)),{'2027-01':{key:'chave-1',at:'2027-02-03T10:00:00-03:00'}});
 setup({storage:box.storage});// reload: outro carregamento lê o pendente
 assert.ok(screens._suppressed('2027-01'));
});

test('envio que falha deixa o mês suprimido (memória e localStorage) e repete no próximo foco',async()=>{
 const storage=memoryStorage({[screens.STORAGE_KEY]:JSON.stringify({'2027-01':{key:'k-1',at:'2027-02-03'}})});
 const box=setup({fail:true,storage});
 assert.ok(screens._suppressed('2027-01'),'pendente do reload continua suprimido');
 assert.equal(screens.check(withMissed()),false,'não reabre');
 await screens.retry();
 assert.equal(box.sent.length,1);assert.deepEqual(box.sent[0],{path:'/api/rei-seen',body:{kind:'missed_month',month:'2027-01',request_key:'k-1'}});
 assert.ok(screens._suppressed('2027-01'),'continua suprimido depois da falha');
 assert.ok(storage.getItem(screens.STORAGE_KEY),'continua no localStorage');
 // Estado que ainda traz o mês não confirma: continua pendente.
 screens.check(withMissed());assert.ok(storage.getItem(screens.STORAGE_KEY));
 box.fail=false;await screens.retry();
 assert.equal(box.sent.length,2);assert.equal(box.sent[1].body.request_key,'k-1','mesma chave na repetição');
 assert.equal(storage.getItem(screens.STORAGE_KEY),null,'confirmado pelo servidor, sai do localStorage');
 assert.deepEqual(box.applied,['seen']);
});

test('estado sem o mês confirma a marca; estado sem rei não confirma nada',()=>{
 const storage=memoryStorage({[screens.STORAGE_KEY]:JSON.stringify({'2027-01':{key:'k-1',at:'x'}})});
 setup({storage});
 screens.check({date:'2027-02-03',month:'2027-02'});
 assert.ok(storage.getItem(screens.STORAGE_KEY),'sem rei, nada muda');
 screens.check(withMissed(null));
 assert.equal(storage.getItem(screens.STORAGE_KEY),null);
});

test('localStorage indisponível ou corrompido não quebra',async()=>{
 const broken={getItem(){throw Error('bloqueado');},setItem(){throw Error('bloqueado');},removeItem(){throw Error('bloqueado');}};
 setup({storage:broken});assert.equal(screens.check(withMissed()),false);await screens.retry();
 setup({storage:memoryStorage({[screens.STORAGE_KEY]:'{quebrado'})});assert.equal(screens._suppressed('2027-01'),false);
 setup({storage:memoryStorage({[screens.STORAGE_KEY]:JSON.stringify([1,2])})});assert.equal(screens._suppressed('2027-01'),false);
});

test('lembretes: duas opções com os valores do contrato (decisão do dono de 30/12/2026)',()=>{
 assert.deepEqual(screens.REMINDERS.map(r=>r[0]),['all','off']);
 assert.deepEqual(screens.REMINDERS.map(r=>r[1]),['Todos','Sem lembretes']);
 assert.match(screens.REMINDERS[1][2],/bom dia/i,'o bom dia sempre aparece');
 // valor antigo gravado: lido como "Sem lembretes", nunca quebra
 assert.deepEqual(['all','off','opening_only',undefined,'x'].map(screens.reminderValue),['all','off','off','all','all']);
});
