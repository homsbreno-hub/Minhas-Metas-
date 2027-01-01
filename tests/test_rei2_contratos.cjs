/* Contratos da Rei 2 no cliente (docs/rei2/contratos.md, seção 1.7): ReiSync e ReiScreens existem com a forma combinada.
 * Só o que vale do stub até a versão final: apply descarta estado mais velho ou igual, guarda o último com centralBusy e
 * mescla o estado como os caminhos de hoje. O resto (selo, broadcast, consulta) é testado pela S5. */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const sync=require('../static/rei-sync.js'),screens=require('../static/rei-screens.js');

function harness(initial,busy=false){
 const box={state:initial,busy,updates:[]};
 sync.configure({getState:()=>box.state,setState:n=>{box.state=n;},isBusy:()=>box.busy,update:(n,o)=>box.updates.push(o),refresh:r=>{box.refreshed=r;}});
 return box;
}

test('ReiSync tem a forma do contrato',()=>{
 for(const name of ['apply','flush','refreshNow','configure'])assert.equal(typeof sync[name],'function',name);
 assert.equal(typeof sync.tabId,'string');assert.ok(sync.tabId.length>0);
 assert.deepEqual(sync.ORIGINS,['action','chat','poll','broadcast','day','seen','expiry','payday']);  // Rei 3 (seção 9.1): 'payday'
 assert.equal(typeof screens.check,'function');
});

test('apply descarta estado com generated_at mais velho ou igual',()=>{
 const box=harness({generated_at:'2026-12-29T10:00:00.000002-03:00',n:1});
 assert.equal(sync.apply({generated_at:'2026-12-29T10:00:00.000002-03:00',n:2},'poll'),'stale');
 assert.equal(sync.apply({generated_at:'2026-12-29T10:00:00.000001-03:00',n:3},'poll'),'stale');
 assert.equal(box.state.n,1);assert.deepEqual(box.updates,[]);
 assert.equal(sync.apply({generated_at:'2026-12-29T10:00:00.000003-03:00',n:4},'action'),'applied');
 assert.equal(box.state.n,4);assert.deepEqual(box.updates,['action']);
});

test('apply mescla o estado novo no atual (campos ai_* de /api/state continuam)',()=>{
 const box=harness({ai_status:'ready',n:1});
 sync.apply({n:2},'action');
 assert.deepEqual(box.state,{ai_status:'ready',n:2});
});

test('com centralBusy, guarda só o último e aplica no flush',()=>{
 const box=harness({n:0},true);
 assert.equal(sync.apply({n:1},'poll'),'queued');assert.equal(sync.apply({n:2},'broadcast'),'queued');
 assert.equal(box.state.n,0);assert.equal(sync.flush(),'idle');
 box.busy=false;assert.equal(sync.flush(),'applied');assert.equal(box.state.n,2);assert.deepEqual(box.updates,['broadcast']);
 assert.equal(sync.flush(),'idle');
});

test('refreshNow chama o refresh do painel com o motivo',async()=>{
 const box=harness({});await sync.refreshNow('expiry');assert.equal(box.refreshed,'expiry');
});
