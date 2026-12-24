const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const g=require('../static/general.js');

function element(){return {textContent:'',children:[],dataset:{},append(...c){this.children.push(...c);},prepend(){},replaceChildren(...c){this.children=c;},replaceWith(){},before(){},addEventListener(){},setAttribute(){}};}

function loadPublic(state){
 const els={},buttons={};
 const ctx={state,console,
  api:async()=>({}),render(){},renderMessages(){},refresh:async()=>{},toast(){},showView(){},preference:{set(){}},
  $:id=>(els[id]||(els[id]=element())),text(){},
  node:(tag,cls,txt)=>Object.assign(element(),{className:cls,textContent:txt||''}),
  miniNumber:()=>element(),
  centralButton:(label,fn)=>{buttons[label]=fn;return element();},
  cash:c=>'R$ '+(c/100).toFixed(2),
  goalName:c=>g.goalLabel(c),
  document:{title:'',addEventListener(){},querySelector:()=>element()}};
 vm.createContext(ctx);
 vm.runInContext(fs.readFileSync(path.join(__dirname,'..','static','public.js'),'utf8'),ctx);
 ctx.renderPublicAssistant();
 return {els,buttons};
}

test('consulta publica: "Quanto falta?" cita a meta vigente, nao um valor fixo',()=>{
 const {els,buttons}=loadPublic({goal_cents:6000000,gap_cents:4000000,cash_gap_cents:5000000,received_cents:1000000,pending_cents:1000000,monthly_gap_cents:null});
 buttons['Quanto falta?']();
 const card=els.messages.children[0],explanation=card.children.find(c=>c.textContent.startsWith('Com o programado'));
 assert.ok(explanation,'a explicacao deve ser atualizada');
 assert.match(explanation.textContent,/R\$ 60 mil/);
 assert.doesNotMatch(explanation.textContent,/30 mil/);
});
