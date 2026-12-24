const test=require('node:test');
const assert=require('node:assert/strict');
const {readMode,writeMode}=require('../static/display-mode.js');
test('sem preferência ou valor inválido abre computador',()=>{for(const v of [null,'','financeiro','true'])assert.equal(readMode({getItem:()=>v}),'desktop');});
test('preferência celular é reconhecida',()=>assert.equal(readMode({getItem:()=> 'mobile'}),'mobile'));
test('leitura bloqueada retorna computador',()=>assert.equal(readMode({getItem(){throw new Error('bloqueado');}}),'desktop'));
test('grava somente a escolha de interface',()=>{let captured;assert.equal(writeMode({setItem:(...args)=>captured=args},'mobile'),true);assert.deepEqual(captured,['meta-ui:display-mode','mobile']);});
test('escrita bloqueada não interrompe interface',()=>assert.equal(writeMode({setItem(){throw new Error('bloqueado');}},'mobile'),false));

test('primeiro acesso em tela estreita abre celular sem mudar preferência salva',()=>{
 assert.equal(readMode({getItem:()=>null},true),'mobile');
 assert.equal(readMode({getItem:()=>null},false),'desktop');
 assert.equal(readMode({getItem:()=> 'desktop'},true),'desktop');
 assert.equal(readMode({getItem:()=> 'mobile'},false),'mobile');
});
test('armazenamento bloqueado mantém layout adequado à tela',()=>{
 const blocked={getItem(){throw new Error('bloqueado');}};
 assert.equal(readMode(blocked,true),'mobile');
 assert.equal(readMode(blocked,false),'desktop');
});

/* Issue #30: "A receber agora" e "Próximos agendados" são os mesmos no celular e no computador. Dados fictícios; só leitura. */
const {dueSummary,upcomingLines}=require('../static/display-mode.js');
const brl=text=>text.replace(/ /g,' ');
test('a receber agora soma os pagamentos vencidos e cita as empresas',()=>{
 const one=dueSummary([{id:'e1',source:'Bar Exemplo',amount_cents:27500}]);
 assert.deepEqual({...one,total:brl(one.total)},{count:'1 pagamento',total:'R$ 275,00',note:'Bar Exemplo · esperando sua confirmação'});
 const two=dueSummary([{source:'Bar Exemplo',amount_cents:27500},{source:'Evento Exemplo',amount_cents:38000},{source:'Bar Exemplo',amount_cents:100}]);
 assert.deepEqual({...two,total:brl(two.total)},{count:'3 pagamentos',total:'R$ 656,00',note:'Bar Exemplo e Evento Exemplo · esperando sua confirmação'});
 const many=dueSummary(['A','B','C','D'].map(source=>({source,amount_cents:1000})));
 assert.equal(many.note,'A, B e mais 2 · esperando sua confirmação');
});
test('próximos agendados: agenda e lançamentos futuros, em ordem, no máximo três',()=>{
 const data={date:'2026-12-12',workplaces:[{id:'w1',amount_cents:2500,mode:'hourly'},{id:'w2',amount_cents:30000,mode:'fixed'}],
  schedule:[
   {id:'a0',date:'2026-12-11',state:'confirmed',workplace_id:'w1',place:'Passado'},
   {id:'a1',date:'2026-12-13',start_time:'18:00',state:'confirmed',workplace_id:'w1',place:'Bar Exemplo'},
   {id:'a2',date:'2026-12-20',state:'possible',place:null},
   {id:'a3',date:'2026-12-27',state:'confirmed',workplace_id:'w2',place:'Evento Exemplo',agreed_cents:30000,entry_id:'e9'},
   {id:'a4',date:'2026-12-14',state:'cancelled',workplace_id:'w1',place:'Cancelado'}],
  ledger:[
   {id:'e1',status:'scheduled',work_on:'2026-12-19',source:'Evento Exemplo',amount_cents:45000},
   {id:'e9',status:'scheduled',work_on:'2026-12-27',source:'Evento Exemplo',amount_cents:30000},
   {id:'e2',status:'received',work_on:'2026-12-15',source:'Recebido',amount_cents:100}]};
 const lines=upcomingLines(data).map(line=>({...line,value:brl(line.value)}));
 assert.deepEqual(lines.map(line=>[line.place,line.value,line.possible]),[['Bar Exemplo','R$ 25,00/h',false],['Evento Exemplo','R$ 450,00',false],['Local a definir','Valor a combinar',true]]);
 assert.match(lines[0].when,/13\/12 · 18:00$/);
 assert.deepEqual(upcomingLines(null),[]);
 assert.deepEqual(upcomingLines({date:'2026-12-12'}),[]);
});
test('próximos agendados: cliente de valor fixo sem valor combinado mostra o valor fixo, sem falar em turno (issue #45)',()=>{
 const data={date:'2026-12-12',workplaces:[{id:'w1',amount_cents:2500,mode:'hourly'},{id:'w2',amount_cents:15000,mode:'fixed'},{id:'w3',amount_cents:0,mode:'fixed'}],
  schedule:[
   {id:'a1',date:'2026-12-13',state:'confirmed',workplace_id:'w2',place:'Buffet Exemplo'},
   {id:'a2',date:'2026-12-14',state:'confirmed',workplace_id:'w1',place:'Bar Exemplo'},
   {id:'a3',date:'2026-12-15',state:'confirmed',workplace_id:'w3',place:'Varia Exemplo'}],ledger:[]};
 const lines=upcomingLines(data).map(line=>[line.place,brl(line.value)]);
 assert.deepEqual(lines,[['Buffet Exemplo','R$ 150,00 · valor fixo'],['Bar Exemplo','R$ 25,00/h'],['Varia Exemplo','Valor a combinar']]);
 assert.ok(!lines.some(([,value])=>/turno/.test(value)));
});
test('os resumos do Início não alteram os dados da página',()=>{
 const rows=[{source:'Bar Exemplo',amount_cents:100}],data={date:'2026-12-12',schedule:[{id:'a1',date:'2026-12-13',state:'confirmed'}],ledger:[],workplaces:[]};
 const before=JSON.stringify([rows,data]);dueSummary(rows);upcomingLines(data);assert.equal(JSON.stringify([rows,data]),before);
});
