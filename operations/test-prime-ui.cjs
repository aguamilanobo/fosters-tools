const assert=require('node:assert/strict'), fs=require('node:fs'),vm=require('node:vm');
class E{
 constructor(){this.children=[];this.listeners={};this.style={};this.textContent='';}
 append(x){this.children.push(x);}
 replaceChildren(){this.children=[];}
 addEventListener(n,fn){this.listeners[n]=fn;}
 contains(){return false;}
}
const ids=Object.fromEntries(['prime-dispatch','prime-status','prime-refresh','prime-print','prime-cards'].map(k=>[k,new E()]));
const row={id:'a'.repeat(32),status:'review',fields:{nombre:'Mateo prueba',departamento:'Cochabamba',sucursal:'',pedido:'1 Polo negro L',telefono:'',ci:''}};
let called=0,confirmable=false,last,source=row;
const ctx={document:{getElementById:id=>ids[id],createElement:()=>new E()},setInterval:()=>0,
 window:{confirm:()=>confirmable,FosterPrimeDispatch:{
  pending:async()=>({items:source?[source]:[],more:false}),
  print:async batch=>{++called;last=batch;source=null;return 1;}}}};
const flush=()=>new Promise(r=>setImmediate(r));
(async()=>{
 vm.runInNewContext(fs.readFileSync(__dirname+'/prime.js','utf8'),ctx);
 await flush();
 assert.equal(ids['prime-cards'].children.length,1);
 const form=ids['prime-cards'].children[0], toggle=form.children[0].children[0], fields=form.children[1];
 toggle.checked=true;toggle.listeners.change();assert.equal(ids['prime-print'].disabled,true);
 const address=fields.children[2].children[0];address.value='Agencia Centro';address.listeners.input();
 assert.equal(ids['prime-print'].disabled,false);
 await ids['prime-refresh'].listeners.click();
 assert.equal(ids['prime-cards'].children[0].children[1].children[2].children[0].value,'Agencia Centro');
 await ids['prime-print'].listeners.click();assert.equal(called,0);
 confirmable=true;await ids['prime-print'].listeners.click();assert.equal(called,1);
 assert.equal(last[0].fields.sucursal,'Agencia Centro');
 assert.equal(ids['prime-print'].disabled,true);
 assert.equal(ids['prime-cards'].children.length,0);
 assert.ok(ids['prime-status'].textContent.includes('1 etiqueta(s) enviadas a Windows'));
 console.log('OK: edición y revisión obligatorias; sólo imprime tras confirmación; no reaparece.');
})().catch(e=>{console.error(e);process.exitCode=1;});
