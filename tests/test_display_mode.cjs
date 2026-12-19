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
