/* Rei 3 (S7): "Nomes que o Rei conhece", texto de "Lembretes do Rei" e os botões do fim da meta batida, sem navegador
 * (static/rei-screens.js e static/celebration.js). As telas são conferidas em tests/browser/rei3-ajustes.cjs. Só dados fictícios.
 */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const screens=require('../static/rei-screens.js');
const celebration=require('../static/celebration.js');

const ALIASES=[
 {key:'clinica sel',alias:'clinica sel',target:'Clínica Sol Exemplo',target_key:'clinica sol exemplo',workplace_id:'w1',created_at:'2027-01-02T10:00:00-03:00'},
 {key:'centrl',alias:'centrl',target:'Central Freela Exemplo',target_key:'central freela exemplo',workplace_id:'w2',created_at:'2027-01-03T10:00:00-03:00'},
 {key:'bar',alias:'Bar',target:'Bar Exemplo',removed_at:'2027-01-04T10:00:00-03:00'},
];

test('lista: só ativos, em ordem alfabética, sem item quebrado',()=>{
 const rows=screens.aliasRows({aliases:ALIASES});
 assert.deepEqual(rows.map(r=>r.key),['centrl','clinica sel']);
 assert.deepEqual(rows[0],{key:'centrl',alias:'centrl',target:'Central Freela Exemplo'});
 assert.deepEqual(screens.aliasRows({aliases:[null,{key:'',alias:'x',target:'y'},{key:'k',alias:'  ',target:'y'},{key:'k',alias:'a',target:5}]}),[]);
 assert.deepEqual(screens.aliasRows({}),[]);
 assert.deepEqual(screens.aliasRows(null),[]);
 const long=screens.aliasRows({aliases:[{key:'k',alias:'a'.repeat(80),target:'B'.repeat(140)}]})[0];
 assert.ok(long.alias.length<=60&&long.target.length<=100,JSON.stringify(long));
});

test('textos da lista: neutros, sem sinal de aproximação, dizem que nenhum lançamento muda',()=>{
 const t=screens.ALIAS_TEXT;
 assert.equal(t.title,'Nomes que o Rei conhece');
 assert.match(t.intro,/\[Sim, sempre\]/);
 assert.match(t.intro,/não muda nenhum lançamento/);
 const all=[t.title,t.intro,t.empty,t.ask('centrl'),t.saving,t.done('centrl'),t.failed];
 assert.match(t.ask('centrl'),/^Remover “centrl”\?/);
 for(const s of all)assert.doesNotMatch(s,/[~≈]|obrigad|bem-vind|pront[oa]\b|cansad|removid[oa]/i,s);
});

test('D13: locais que o Rei não sugere mais, só ativos, em ordem alfabética, sem item quebrado',()=>{
 const rows=screens.placeRows({places_off:[
  {key:'cafe exemplo',place:'Café Exemplo',created_at:'2027-01-12T08:00:00-03:00'},
  {key:'bar exemplo',place:'Bar Exemplo',created_at:'2027-01-12T08:00:00-03:00'},
  {key:'clinica sol',place:'Clínica Sol',removed_at:'2027-01-12T09:00:00-03:00'},
 ]});
 assert.deepEqual(rows,[{key:'bar exemplo',place:'Bar Exemplo'},{key:'cafe exemplo',place:'Café Exemplo'}]);
 assert.deepEqual(screens.placeRows({places_off:[null,{key:'',place:'x'},{key:'k',place:'  '},{key:'k',place:5}]}),[]);
 assert.deepEqual(screens.placeRows({}),[]);
 assert.deepEqual(screens.placeRows(null),[]);
 assert.ok(screens.placeRows({places_off:[{key:'k',place:'B'.repeat(140)}]})[0].place.length<=100);
 const t=screens.PLACE_TEXT;
 assert.equal(t.title,'Locais que o Rei não sugere mais');
 assert.equal(t.action,'Voltar a sugerir');
 assert.match(t.intro,/não muda nenhum lançamento/);
 assert.equal(t.done('Café Exemplo'),'Café Exemplo volta a aparecer nas sugestões do Rei.');
 for(const s of [t.title,t.intro,t.empty,t.action,t.saving,t.done('Café Exemplo'),t.failed])assert.doesNotMatch(s,/[~≈]|obrigad|bem-vind|pront[oa]\b|cansad|removid[oa]/i,s);
});

test('Lembretes do Rei: o texto cita o bom dia, os pagamentos do dia às 9h, 13h e 19h e o local sem trabalho recente',()=>{
 const [all,off]=screens.REMINDERS;
 assert.deepEqual([all[0],all[1],off[0],off[1]],['all','Todos','off','Sem lembretes']);
 assert.match(all[2],/bom dia/i);
 assert.match(all[2],/9h, às 13h e às 19h/);
 assert.match(all[2],/data de hoje/);
 assert.match(all[2],/local sem trabalho recente/);
 assert.match(all[2],/no máximo, um lembrete/);
 assert.match(off[2],/bom dia/i);
 assert.match(off[2],/pagamentos do dia/);
 for(const r of screens.REMINDERS)assert.doesNotMatch(r[2],/[~≈]/);
});

test('meta batida: [Manter meta] e [Subir meta], nenhum dos dois grava',()=>{
 assert.equal(celebration.KEEP,'Manter meta');
 assert.equal(celebration.RAISE,'Subir meta');
 const v=celebration.view({kind:'month',month:'2026-12',target_cents:300000,received_cents:320000},'Alex');
 assert.equal(v.keep,'Manter meta');assert.equal(v.raise,'Subir meta');
 assert.equal(v.button,undefined,'o [Continuar] saiu');
 // Sem documento (Node), montar não faz nada.
 assert.equal(celebration.mountEndButtons(null),null);
});
