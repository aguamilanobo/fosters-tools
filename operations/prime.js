(() => {
  'use strict';
  const box=document.getElementById('prime-dispatch');
  if(!box || !window.FosterPrimeDispatch)return;
  const bridge=window.FosterPrimeDispatch, status=document.getElementById('prime-status'),
      refresh=document.getElementById('prime-refresh'), print=document.getElementById('prime-print'),
      cards=document.getElementById('prime-cards');
  const labels={nombre:'Nombre',departamento:'Departamento',sucursal:'Sucursal, zona o dirección',
      pedido:'Pedido',telefono:'Teléfono (opcional)',ci:'CI (opcional)'};
  const bounds={nombre:100,departamento:35,sucursal:125,pedido:250,telefono:25,ci:25};
  const required=['nombre','departamento','sucursal','pedido'];
  const chosen=new Set(), edits=new Map();
  let working=false, syncing=false, rows=[];
  function isReady(id){
    const data=edits.get(id)||{};
    return required.every(k=>typeof data[k]==='string' && data[k].trim());
  }
  function validate(){
    print.disabled=working||syncing||!chosen.size||chosen.size>12||[...chosen].some(id=>!isReady(id));
  }
  function append(parent, type, text){
    const node=document.createElement(type);if(text!==undefined)node.textContent=text;
    parent.append(node);return node;
  }
  function draw(){
    cards.replaceChildren();
    for(const row of rows){
      const a=append(cards,'article');a.style.cssText='border-top:1px solid #ccc;padding-block:10px;margin-top:8px';
      if(row.status==='reserved'){
        append(a,'strong','Impresión ya solicitada. Verificá la cola de Windows antes de reimprimir.');
        continue;
      }
      const toggle=append(a,'label','Incluir en el lote '), check=append(toggle,'input');
      check.type='checkbox';check.checked=chosen.has(row.id);
      check.addEventListener('change',()=>{if(check.checked)chosen.add(row.id);else chosen.delete(row.id);validate();});
      const grid=append(a,'div');grid.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px';
      for(const [k,name] of Object.entries(labels)){
        const label=append(grid,'label',name), inp=append(label,'input');
        inp.maxLength=bounds[k];inp.value=edits.get(row.id)[k];
        inp.addEventListener('input',()=>{edits.get(row.id)[k]=inp.value;validate();});
      }
    }
  }
  async function sync(manual=false){
    if(working||syncing||(!manual&&(document.hidden||box.contains(document.activeElement))))return;
    syncing=true;refresh.disabled=true;validate();
    try{
      const feed=await bridge.pending();
      if(!Array.isArray(feed.items)||feed.items.length>50||
          feed.items.some(x=>!x||!/^[a-f0-9]{32}$/.test(x.id)||!['review','reserved'].includes(x.status)||
            !x.fields||Object.keys(labels).some(k=>typeof x.fields[k]!=='string'||x.fields[k].length>bounds[k])))
        throw Error('La cola devolvió datos no válidos.');
      rows=feed.items;
      const active=new Set(rows.filter(r=>r.status==='review').map(r=>r.id));
      for(const k of edits.keys())if(!active.has(k)){edits.delete(k);chosen.delete(k);}
      for(const r of rows)if(r.status==='review'&&!edits.has(r.id))edits.set(r.id,{...r.fields});
      draw();status.textContent=active.size+' pedido(s) para revisar'+(feed.more?' · Se siguen buscando pedidos.':'');
    }catch(e){
      rows=[];chosen.clear();draw();status.textContent=e.message;
    }finally{syncing=false;refresh.disabled=false;validate();}
  }
  print.addEventListener('click',async()=>{
    if(print.disabled)return;
    const batch=rows.filter(r=>chosen.has(r.id)).map(r=>({id:r.id,fields:{...edits.get(r.id)}}));
    if(!batch.length||!window.confirm('¿Enviar '+batch.length+' etiqueta(s) revisadas a la impresora?'))return;
    working=true;refresh.disabled=true;validate();
    let success=0, failure='';
    try{success=await bridge.print(batch);}
    catch(e){success=e.completed||0; failure=e.message;}
    finally{
      working=false;refresh.disabled=false;
      for(const item of batch.slice(0,success))chosen.delete(item.id);
      await sync(true);
      status.textContent=success+' etiqueta(s) enviadas a Windows.'+(failure?' '+failure:'');
      validate();
    }
  });
  refresh.addEventListener('click',()=>sync(true));
  sync(true);setInterval(()=>sync(),25000);
})();
