(() => {
  'use strict';
  const keys={nombre:'Nombre',ci:'CI (opcional)',departamento:'Departamento',sucursal:'Sucursal / zona',
    telefono:'Teléfono',pedido:'Pedido'};
  const by=id=>document.getElementById(id);
  const result=by('pilot-status'), refresh=by('pilot-refresh'), list=by('pilot-rows'), image=by('pilot-preview');
  // Ephemeral on purpose: the pilot does not persist personal data locally.
  const values=new Map();
  const drafts=window.FostersDispatchCore.createStore({
    getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v)
  });
  const el=(tag,text)=>{
    const e=document.createElement(tag);
    if(text!==undefined)e.textContent=text;
    return e;
  };
  function render(){
    const cards=[];
    for(const row of drafts.list()){
      const card=el('article');card.className='pilot-card';
      card.append(el('strong',row.status==='ready'?'Revisado · No impreso':'Revisar'));
      const form=el('div');form.className='pilot-fields';
      const inputs={};
      for(const [key,name] of Object.entries(keys)){
        const l=el('label',name), input=el('input');
        input.value=row.fields[key];input.maxLength=key==='pedido'?250:125;
        inputs[key]=input;l.append(input);form.append(l);
      }
      const edit=el('button','Guardar revisión');edit.type='button';
      edit.addEventListener('click',()=>{
        const patch=Object.fromEntries(Object.entries(inputs).map(([k,v])=>[k,v.value]));
        if(!drafts.editDraft(row.id,patch)){result.textContent='Revisá que los campos no superen su longitud máxima.';return;}
        const ready=drafts.setReady(row.id);
        result.textContent=ready?'Borrador revisado. No se imprimió.':'Borrador guardado. Todavía faltan datos.';
        render();
      });
      const preview=el('button','Ver etiqueta 50 × 25');preview.type='button';
      preview.addEventListener('click',async()=>{
        try{
          await window.FostersPilotBridge.ready;
          image.src=window.FostersPilotBridge.preview(drafts.preview(row.id).fields);image.hidden=false;
        }catch{result.textContent='La vista previa no está disponible.';}
      });
      card.append(form,edit,preview);cards.push(card);
    }
    list.replaceChildren(...cards);
  }
  refresh.addEventListener('click',async()=>{
    refresh.disabled=true; result.textContent='Consultando…';
    try{
      const feed=await window.FostersPilotBridge.read();
      if(!Array.isArray(feed.items)||feed.next_after!==null || feed.items.length>20||
         feed.items.some(row=>row?.status!=='review'||!/^pancake:[A-Za-z\d_-]+:chat-[0-9a-f]{32}$/.test(row?.id||'')))
        throw Error('La respuesta no corresponde a la cola de prueba.');
      const tally=drafts.importOrders(feed.items);
      if(tally.invalid||tally.conflicts)throw Error('La cola devolvió un borrador que no se pudo verificar.');
      render();result.textContent=drafts.list().length+' borrador(es) en la vista de prueba. No se imprimió nada.';
    }catch(e){result.textContent='No se actualizó la cola. '+e.message;}
    finally{refresh.disabled=false;}
  });
})();
