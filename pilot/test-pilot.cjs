const fs=require('node:fs');
const path=require('node:path');
const {createServer}=require('node:http');
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const root=process.argv[2];
const row={
  id:'pancake:waba_demo:chat-'+'1'.repeat(32), status:'review', aliases:[],
  fields:{nombre:'Cliente de prueba',ci:'',departamento:'Cochabamba',sucursal:'Agencia Centro',telefono:'70000001',pedido:'1 × Henley negro XL'}
};
const counts={};
const protectedRoutes=new Set(['/state','/dispatch/pilot/feed']);
const files={'/':'etiquetas-50x25.html','/pilot.js':'pilot.js','/dispatch-core.js':'dispatch-core.js','/app.js':'app.js'};
const server=createServer((q,r)=>{
  counts[q.url]=(counts[q.url]||0)+1;
  r.setHeader('Cache-Control','no-store');
  if(protectedRoutes.has(q.url)&&q.headers['x-local-token']!=='fixture-secret'){r.writeHead(403).end();return;}
  if(q.method!=='GET'){r.writeHead(403).end();return;}
  if(files[q.url]){
    const val=fs.readFileSync(path.join(root,files[q.url]),'utf8').replace('__SESSION_TOKEN__','fixture-secret');
    r.setHeader('Content-Type',q.url==='/'?'text/html; charset=utf-8':'text/javascript; charset=utf-8');
    r.end(val);return;
  }
  r.setHeader('Content-Type','application/json');
  if(q.url==='/state'){r.end('{}');return;}
  if(q.url==='/dispatch/pilot/feed'){r.end(JSON.stringify({items:[row],next_after:null}));return;}
  r.writeHead(404).end('{}');
});
(async()=>{
 await new Promise(ok=>server.listen(0,'127.0.0.1',ok));
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_BIN||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try{
  const page=await browser.newPage();
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:'+server.address().port);
  const refresh=page.getByRole('button',{name:'Consultar cola de prueba'});
  await refresh.click();await page.locator('.pilot-card').waitFor({timeout:2500}).catch(async e=>{console.error(await page.locator('#pilot-status').textContent(),errors,counts);throw e;});
  assert.equal(await page.locator('.pilot-card').count(),1);
  assert.equal(await page.getByLabel('Pedido',{exact:true}).inputValue(),'1 × Henley negro XL');
  await page.getByLabel('Sucursal / zona').fill('Agencia nueva');
  await page.getByRole('button',{name:'Guardar revisión'}).click();
  await refresh.click(); await page.waitForFunction(()=>window.document.getElementById('pilot-refresh').disabled===false);
  assert.equal(await page.locator('.pilot-card').count(),1);
  assert.equal(await page.getByLabel('Sucursal / zona').inputValue(),'Agencia nueva');
  await page.getByRole('button',{name:'Ver etiqueta 50 × 25'}).click();
  await page.waitForFunction(()=>{const i=document.getElementById('pilot-preview');return !i.hidden&&i.complete&&i.naturalWidth===1000&&i.naturalHeight===500;});
  assert.equal(counts['/dispatch/pilot/feed'],2);
  assert.equal(counts['/print'],undefined);assert.equal(counts['/test'],undefined);
  assert.equal(counts['/telegram/job'],undefined);assert.equal(errors.length,0,JSON.stringify(errors));
  console.log('Chromium: una fila tras refrescar, edición persistente en la sesión, vista 50×25 y cero solicitudes de impresión.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(()=>server.close());
