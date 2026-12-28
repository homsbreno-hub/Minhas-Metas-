// Issue #89: campos de valor em reais formatados no padrão brasileiro enquanto a pessoa digita.
// Só a forma de mostrar e digitar muda: os centavos lidos pela tela e pelo servidor são os mesmos de antes.
const test=require('node:test'),assert=require('node:assert/strict'),path=require('node:path');
const {spawnSync}=require('node:child_process');
const p=require('../static/presentation.js');

// Digita o texto tecla a tecla no fim do campo, como o navegador faria, passando cada estado por moneyTyping.
function typeKeys(start,keys,caret=start.length){
 let value=start;
 for(const key of keys){
  const next=value.slice(0,caret)+key+value.slice(caret),r=p.moneyTyping(next,caret+1,{inputType:'insertText',data:key,previous:value});
  value=r.value;caret=r.caret;
 }
 return {value,caret};
}
function backspace(value,caret){const next=value.slice(0,caret-1)+value.slice(caret);return p.moneyTyping(next,caret-1,{inputType:'deleteContentBackward',previous:value});}
function del(value,caret){const next=value.slice(0,caret)+value.slice(caret+1);return p.moneyTyping(next,caret,{inputType:'deleteContentForward',previous:value});}

test('moneyField: formato brasileiro com milhar e centavos',()=>{
 for(const [cents,text] of [[0,'0,00'],[5,'0,05'],[50,'0,50'],[100,'1,00'],[99999,'999,99'],[100000,'1.000,00'],[2000000,'20.000,00'],[2000050,'20.000,50'],[123456789,'1.234.567,89'],[1000000000,'10.000.000,00']])assert.equal(p.moneyField(cents),text,String(cents));
 assert.equal(p.moneyField(null),'');assert.equal(p.moneyField(undefined),'');assert.equal(p.moneyField(''),'');assert.equal(p.moneyField(1.5),'');
});

test('digitar 20000 mostra 20.000 e sair do campo completa 20.000,00',()=>{
 const steps=[];let value='',caret=0;
 for(const key of '20000'){const r=typeKeys(value,[key],caret);value=r.value;caret=r.caret;steps.push(value);}
 assert.deepEqual(steps,['2','20','200','2.000','20.000']);assert.equal(caret,value.length);
 assert.equal(p.moneyBlur(value),'20.000,00');
});

test('vírgula começa os centavos, no máximo dois; ponto digitado vira vírgula',()=>{
 assert.deepEqual(typeKeys('',[...'1500,5']),{value:'1.500,5',caret:7});
 assert.deepEqual(typeKeys('',[...'1500,555']),{value:'1.500,55',caret:8});
 assert.deepEqual(typeKeys('',[...'1500.25']),{value:'1.500,25',caret:8});
 assert.equal(typeKeys('',[...'1500,2,5']).value,'1.500,25','segunda vírgula é ignorada');
 assert.equal(typeKeys('',[...'1500,2.5']).value,'1.500,25','ponto depois da vírgula é ignorado');
 assert.deepEqual(typeKeys('',[',']),{value:'0,',caret:2});
 assert.equal(p.moneyBlur(typeKeys('',[...',5']).value),'0,50');
 assert.equal(p.moneyBlur('20,'),'20,00');assert.equal(p.moneyBlur(''),'');assert.equal(p.moneyBlur('  '),'');
 assert.equal(typeKeys('',[...'0005']).value,'5','zeros à esquerda saem');
 assert.equal(typeKeys('',[...'0,05']).value,'0,05');
 assert.equal(typeKeys('',[...'R$ 1a2b3']).value,'123','letras e símbolos saem');
 // Campo com "0,00" (simulação): o primeiro dígito substitui o zero, em qualquer posição do cursor.
 for(const at of [0,1,2,4,5])assert.deepEqual(typeKeys('0,00',['5'],at),{value:'5',caret:1},'cursor em '+at);
 assert.equal(p.moneyBlur(typeKeys('0,00',[...'1500'],4).value),'1.500,00');
});

test('editar no meio: o cursor fica depois do dígito digitado',()=>{
 // "1.500,00" com o cursor depois do 1: digitar 2 dá "12.500,00" com o cursor depois do 2.
 let r=typeKeys('1.500,00',['2'],1);assert.deepEqual(r,{value:'12.500,00',caret:2});
 // "12.500,00" com o cursor antes da vírgula: digitar 7 dá "125.007,00", cursor antes da vírgula.
 r=typeKeys('12.500,00',['7'],6);assert.deepEqual(r,{value:'125.007,00',caret:7});
 // Cursor nos centavos: o dígito novo entra e o excedente sai.
 r=typeKeys('1.500,00',['9'],7);assert.deepEqual(r,{value:'1.500,09',caret:8});
 // Vírgula digitada no meio quando já existe uma: ignorada, o cursor não pula.
 r=typeKeys('1.500,00',[','],1);assert.deepEqual(r,{value:'1.500,00',caret:1});
});

test('apagar: dígito antes e depois do cursor, e o ponto do milhar apaga o dígito ao lado',()=>{
 assert.deepEqual(backspace('20.000',6),{value:'2.000',caret:5});
 assert.deepEqual(backspace('1.500,00',1),{value:'500,00',caret:0});
 // Cursor logo depois do ponto: Backspace apagaria só o ponto; apaga o 0 antes dele.
 assert.deepEqual(backspace('20.000',3),{value:'2.000',caret:1});
 // Cursor logo antes do ponto: Delete apaga o dígito depois dele ("20|.000" vira "2.0|00": o cursor segue depois de "20").
 assert.deepEqual(del('20.000',2),{value:'2.000',caret:3});
 assert.deepEqual(del('12.345,67',1),{value:'1.345,67',caret:1});
 assert.deepEqual(backspace('1.500,00',6),{value:'150.000',caret:5},'apagar a vírgula junta os centavos à parte inteira');
 assert.deepEqual(backspace('5',1),{value:'',caret:0});
});

test('colar: os cinco formatos da issue dão o valor certo; ambíguos seguem a regra do servidor',()=>{
 for(const [text,shown] of [['20.000,00','20.000,00'],['20000','20.000,00'],['R$ 20.000','20.000,00'],['20000.50','20.000,50'],['20.000','20.000,00'],['R$ 1.234,5','1.234,50'],[' 180 ','180,00'],['0,5','0,50'],['1.5','1,50']])assert.equal(p.moneyPaste(text),shown,text);
 // Ponto seguido de 3 dígitos sem vírgula é milhar só em grupos; outros formatos ficam como colados, para a validação acusar.
 for(const text of ['20000.500','1,234','abc','-10','','1.2.3'])assert.equal(p.moneyPaste(text),null,text);
 assert.equal(p.moneyBlur('20000.500'),'20000.500','inválido fica como está ao sair do campo');
});

test('moneyCentsLoose aceita o valor no meio da digitação',()=>{
 for(const [text,cents] of [['20.000,',2000000],[',5',50],['20.000,5',2000050],['1.500',150000],['0,',0]])assert.equal(p.moneyCentsLoose(text),cents,text);
 for(const text of ['',',','abc','1,234'])assert.equal(p.moneyCentsLoose(text),null,text);
});

// Valores do teste de ida e volta: bordas, milhar, centavos e uma amostra fixa (sem aleatoriedade).
const sample=[0,1,9,10,99,100,101,999,1000,99999,100000,100001,123456,999999,1000000,2000000,2000050,9999999,10000000,99999999,123456789,999999999,1000000000];
for(let c=7;c<1000000000;c=c*3+17)sample.push(c);

test('ida e volta: o texto mostrado dá os mesmos centavos na tela (moneyCents e a leitura do central.js)',()=>{
 // Mesma função de static/central.js (centralMoney), que é global no navegador.
 const centralMoney=value=>{let s=String(value).replace(/R\$|\s/g,'');if(s.includes(','))s=s.replace(/\./g,'').replace(',','.');else if(/^\d{1,3}(?:\.\d{3})+$/.test(s))s=s.replace(/\./g,'');return Math.round(Number(s)*100);};
 const source=require('node:fs').readFileSync(path.join(__dirname,'..','static','central.js'),'utf8');
 assert.ok(source.includes("function centralMoney(value){let s=String(value).replace(/R\\$|\\s/g,'');if(s.includes(','))s=s.replace(/\\./g,'').replace(',','.');else if(/^\\d{1,3}(?:\\.\\d{3})+$/.test(s))s=s.replace(/\\./g,'');return Math.round(Number(s)*100);}"),'a cópia de centralMoney deste teste é a do central.js');
 for(const cents of sample){
  const shown=p.moneyField(cents);
  assert.equal(p.moneyCents(shown),cents,shown);assert.equal(centralMoney(shown),cents,shown);
  assert.equal(p.moneyBlur(shown),shown,'formatado continua igual ao sair do campo');
  assert.equal(p.moneyTyping(shown,shown.length,{inputType:'insertText',data:shown.slice(-1)}).value,shown,'formatado continua igual ao digitar');
  // Digitar os dígitos do valor tecla a tecla e sair do campo dá o mesmo texto e os mesmos centavos.
  const typed=typeKeys('',[...String(Math.floor(cents/100)),',',...String(cents%100).padStart(2,'0')]).value;
  assert.equal(p.moneyBlur(typed),shown,String(cents));
 }
});

test('valor enviado: o servidor (domain.money) lê o texto formatado com os mesmos centavos de hoje',()=>{
 const positive=sample.filter(c=>c>0);
 const today=positive.map(c=>Math.floor(c/100)+','+String(c%100).padStart(2,'0'));  // o que a tela preenchia antes: "20000,00"
 const formatted=positive.map(p.moneyField),pasted=['20.000,00','20000','R$ 20.000','20000.50','20.000'].map(p.moneyPaste);
 const code='import json,sys\nsys.path.insert(0,".")\nimport domain\ndata=json.load(sys.stdin)\nprint(json.dumps({k:[domain.money(v) for v in vs] for k,vs in data.items()}))';
 const run=spawnSync('python3',['-c',code],{cwd:path.resolve(__dirname,'..'),encoding:'utf8',input:JSON.stringify({today,formatted,pasted})});
 assert.equal(run.status,0,run.stderr);const out=JSON.parse(run.stdout);
 assert.deepEqual(out.formatted,out.today);assert.deepEqual(out.formatted,positive);
 assert.deepEqual(out.pasted,[2000000,2000000,2000000,2000050,2000000]);
});
