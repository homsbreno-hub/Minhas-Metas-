const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');

/* Uma var(--nome) sem valor reserva que não existe invalida a declaração inteira: o navegador usa o padrão, sem aviso.
 * Foi assim que --radius-smallall deixou a foto do chat, o chip de anexo, o campo da revisão e o ícone do ritmo com
 * cantos de 0 px (registro de erros, limpeza da #16). */
test('toda var(--nome) sem valor reserva usada em static/ esta definida',()=>{
 const dir=path.join(__dirname,'..','static');
 const files=fs.readdirSync(dir).filter(name=>/\.(css|js|html)$/.test(name));
 const defined=new Set(),missing=[];
 const sources=files.map(name=>[name,fs.readFileSync(path.join(dir,name),'utf8')]);
 for(const [,source] of sources){
  for(const match of source.matchAll(/(--[\w-]+)\s*:/g))defined.add(match[1]);
  for(const match of source.matchAll(/setProperty\(['"](--[\w-]+)['"]/g))defined.add(match[1]);
 }
 for(const [name,source] of sources)for(const match of source.matchAll(/var\((--[\w-]+)\s*(,)?/g))
  if(!match[2]&&!defined.has(match[1]))missing.push(name+': '+match[1]);
 assert.deepEqual(missing,[]);
});
