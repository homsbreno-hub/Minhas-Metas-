/* Meta do mês batida (#88, bloco B; 3.14.0): textos da tela e confete (static/celebration.js), sem navegador.
 * Os números vêm do servidor (`celebrate`); aqui conferimos o catálogo (neutro, com as gírias pedidas pelo dono), a escolha
 * pela evolução da meta, a ordem da tela (números antes da frase) e que o confete só carrega a biblioteca sem movimento
 * reduzido, com duas rajadas nas cores da marca. Só dados fictícios.
 */
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const c=require('../static/celebration.js');
const root=path.resolve(__dirname,'..');
const base={kind:'month',month:'2026-12',target_cents:300000,received_cents:320000,previous_target_cents:300000,again:false};
const all=Object.values(c.PHRASES).flat().flat();

test('catálogo com as gírias do dono e linguagem neutra',()=>{
 const joined=all.join('\n');
 for(const slang of ['Você é fera','Mandou bem demais','Brabo!','Tá on fire','Arrasou','Só pedrada! O Rei tá orgulhoso. 👑','Esse mês foi muito desafiador, e eu sabia que você ia conseguir!'])
  assert.ok(joined.includes(slang),slang);
 // Não flexiona o gênero de quem usa (o Rei pode falar de si no masculino: "o Rei tá orgulhoso").
 for(const phrase of all){
  assert.doesNotMatch(phrase,/obrigad[oa]|bem-vind[oa]|\bpront[oa]\b|cansad[oa]|campe[ãa]o?\b|campeã|guerreir[oa]|\bo melhor\b|\ba melhor\b/i,phrase);
  assert.doesNotMatch(phrase,/[~≈]/,phrase);
  assert.ok(phrase.length<=120,phrase);
 }
 for(const list of Object.values(c.PHRASES))assert.ok(list.length>=2);
 assert.ok(c.PHRASES.normal.length>=4&&c.PHRASES.normal.length<=6);
});

test('situação pela evolução da meta',()=>{
 assert.equal(c.situation(base),'normal');
 assert.equal(c.situation({...base,previous_target_cents:null}),'normal');
 assert.equal(c.situation({...base,previous_target_cents:350000}),'normal');
 assert.equal(c.situation({...base,previous_target_cents:200000}),'desafio');
 assert.equal(c.situation({...base,previous_target_cents:200000,again:true}),'de_novo');
 const hard=c.phrase({...base,previous_target_cents:200000},'Ana');
 assert.equal(hard.kind,'desafio');
 assert.ok(c.PHRASES.desafio.flat().some(t=>t.replace('{nome}','Ana').replace('{mes_anterior}','novembro')===hard.text),hard.text);
});

test('frase com e sem nome, sem marcador sobrando',()=>{
 for(let target=100000;target<100000+40;target++)for(const name of ['Ana','','  ',undefined])for(const extra of [{},{previous_target_cents:1},{again:true}]){
  const {text}=c.phrase({...base,...extra,target_cents:target},name);
  assert.doesNotMatch(text,/\{|\}|undefined|null|, !|,\s*!|  /,text);
  if(!String(name||'').trim())assert.doesNotMatch(text,/Ana/);
 }
 // Variação: metas diferentes mostram frases diferentes; a mesma meta, sempre a mesma.
 const seen=new Set();for(let target=100000;target<100060;target++)seen.add(c.phrase({...base,target_cents:target},'Ana').text);
 assert.ok(seen.size>=4,[...seen].join(' | '));
 assert.equal(c.phrase(base,'Ana').text,c.phrase(base,'Ana').text);
 assert.match(c.phrase({...base,previous_target_cents:200000,target_cents:300001},'Ana').text+'',/./);
});

test('tela: primeiro o que a pessoa fez, depois a frase e [Manter meta] [Subir meta] (Rei 3, C9)',()=>{
 const v=c.view(base,'Ana');
 assert.deepEqual(Object.keys(v),['eyebrow','label','value','target','phrase','keep','raise']);
 assert.equal(v.label,'Recebido em dezembro');
 assert.equal(v.value,c.cash(320000));
 assert.match(v.value,/^R\$\s3\.200,00$/);
 assert.match(v.target,/^Meta de dezembro: R\$\s3\.000,00, batida com dinheiro recebido\.$/);
 assert.equal(v.keep,'Manter meta');
 assert.equal(v.raise,'Subir meta');
 assert.equal(c.monthName('2027-01'),'janeiro');
 // Brabo! usa o recebido oficial, nunca a meta nem o previsto.
 const brabo=c.PHRASES.normal.findIndex(p=>p[0].startsWith('Brabo!'));assert.ok(brabo>=0);
});

test('confete: nada com movimento reduzido; sem ele, duas rajadas da biblioteca guardada no projeto',async()=>{
 assert.equal(await c.burst({ownerDocument:null},true),null);
 assert.equal(await c.burst(null,false),null);
 const calls=[],created=[];
 const fakeLib={create:(canvas,options)=>{created.push(options);const fire=o=>calls.push(o);fire.reset=()=>{};return fire;}};
 const appended=[];
 const doc={createElement:()=>({set onload(f){this._l=f;},get onload(){return this._l;}}),head:{append:s=>{appended.push(s.src);global.confetti=fakeLib;s.onload();}}};
 const canvas={ownerDocument:doc,isConnected:true};
 // Fora do navegador, o módulo usa o objeto global do Node no lugar de window.
 delete global.confetti;
 const fire=await c.burst(canvas,false);
 await new Promise(r=>setTimeout(r,350));
 assert.deepEqual(appended,['/vendor/canvas-confetti-1.9.4.js']);
 assert.equal(typeof fire,'function');
 assert.deepEqual(created,[{resize:true,useWorker:false,disableForReducedMotion:true}]);
 assert.equal(calls.length,2);
 for(const call of calls){assert.deepEqual(call.colors,['#187a50','#e9b44c','#f5f1e6']);assert.equal(call.ticks,120);assert.equal(call.particleCount,80);assert.equal(call.disableForReducedMotion,true);}
 assert.deepEqual(calls.map(x=>x.origin.x),[0,1]);
 delete global.confetti;
});

test('biblioteca guardada com a licença ISC e entregue só ao painel',()=>{
 const lib=fs.readFileSync(path.join(root,'static/vendor/canvas-confetti-1.9.4.js'),'utf8');
 assert.match(lib,/^\/\/ canvas-confetti v1\.9\.4/);
 const license=fs.readFileSync(path.join(root,'static/vendor/canvas-confetti-LICENSE.txt'),'utf8');
 assert.match(license,/^ISC License/);assert.match(license,/Kiril Vatev/);
 const crypto=require('node:crypto');
 assert.equal(crypto.createHash('sha256').update(fs.readFileSync(path.join(root,'static/vendor/canvas-confetti-1.9.4.js'))).digest('hex'),'49f4bcbc56e7ceb5c3d25d13db1d0da965b6cd1c8a54a707bb055be0685b0a95');
 const server=fs.readFileSync(path.join(root,'server.py'),'utf8');
 assert.match(server,/"\/vendor\/canvas-confetti-1\.9\.4\.js": "vendor\/canvas-confetti-1\.9\.4\.js"/);
 assert.match(server,/"\/celebration\.js": "celebration\.js"/);
 const cloud=fs.readFileSync(path.join(root,'cloud_app.py'),'utf8');
 assert.doesNotMatch(cloud,/confetti|celebration\.js/);  // nada público: o visitante não recebe
 const index=fs.readFileSync(path.join(root,'static/index.html'),'utf8');
 assert.match(index,/<script src="\/celebration\.js" defer><\/script><script src="\/emotion\.js" defer>/);
 assert.doesNotMatch(index,/canvas-confetti/);  // carregada só quando há o que comemorar
});

test('tela da meta do mês: só pelo servidor, sem localStorage e sem fechar sozinha',()=>{
 const emotion=fs.readFileSync(path.join(root,'static/emotion.js'),'utf8');
 assert.doesNotMatch(emotion,/month-won/);
 const month=emotion.slice(emotion.indexOf('function showMonthCelebration'),emotion.indexOf('function stopConfetti'));
 assert.ok(month.length>100);
 assert.doesNotMatch(month,/setTimeout\(closeCelebration/);
 assert.match(month,/if\(!prefersReducedMotion\(\)\)/);
 assert.match(emotion,/if\(celebrate&&celebrate\.month===state\.month\)showMonthCelebration\(celebrate\);\s*else if\(highest&&/);
 const app=fs.readFileSync(path.join(root,'static/app.js'),'utf8');
 assert.match(app,/if\(sending&&result&&result\.celebrate&&typeof queueCelebration==='function'\)queueCelebration\(result\.celebrate\);/);
});
