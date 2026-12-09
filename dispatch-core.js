/* Fosters dispatch queue. No network, printer or order-system access here. */
(function(root,factory){
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;else root.FostersDispatchCore=api;
})(globalThis,function(){
  'use strict';
  const keys=['nombre','ci','departamento','sucursal','telefono','pedido'];
  const caps={nombre:180,ci:40,departamento:130,sucursal:240,telefono:50,pedido:900};
  const required=['nombre','departamento','sucursal','telefono','pedido'];
  const states=new Set(['review','ready','queued','dispatched','sending','uncertain']);
  const pending=new Set(['review','ready']);
  const idPattern=/^(?:local:[A-Za-z0-9_-]{1,72}|(?:pancake|shopify):[A-Za-z0-9_-]{1,60}:[A-Za-z0-9_-]{1,72})$/;
  const copy=x=>JSON.parse(JSON.stringify(x));
  const canon=x=>typeof x==='string'&&idPattern.test(x)?x:null;
  const inputObject=x=>x&&typeof x==='object'&&!Array.isArray(x);
  const missing=f=>required.filter(k=>!f[k]);
  const source=id=>id.split(':')[0];
  function normalized(raw){
    if(!inputObject(raw)||!inputObject(raw.fields)||!canon(raw.id)||!pending.has(raw.status))return null;
    if(raw.aliases!==undefined&&(!Array.isArray(raw.aliases)||raw.aliases.length>8||raw.aliases.some(a=>!canon(a))))return null;
    if(Object.keys(raw.fields).some(k=>!keys.includes(k)))return null;
    const fields={};
    for(const k of keys){
       const value=raw.fields[k]??'';
       if(typeof value!=='string'||value.length>caps[k])return null;
       fields[k]=value.trim();
    }
    return {id:raw.id,aliases:[...new Set((raw.aliases||[]).filter(a=>a!==raw.id))],source:source(raw.id),status:raw.status==='ready'&&!missing(fields).length?'ready':'review',fields};
  }
  function createStore(storage,key='fosters-dispatch:v1'){
    if(!storage||typeof storage.getItem!=='function'||typeof storage.setItem!=='function')throw Error('Almacenamiento local no disponible.');
    let busy=false;
    const read=()=>{
      const raw=storage.getItem(key);
      if(raw===null)return {version:1,rows:[]};
      const s=JSON.parse(raw);
      if(s.version!==1||!Array.isArray(s.rows)||s.rows.some(r=>!states.has(r.status)||!canon(r.id))) throw Error('No se pudo leer la bandeja guardada.');
      return s;
    };
    function write(s){storage.setItem(key,JSON.stringify(s));}
    function item(r){return {...copy(r),missing:missing(r.fields)};}
    function transact(edit){
      if(busy)throw Error('Hay un lote en curso.');
      const s=read(),res=edit(s);write(s);return res;
    }
    return {
      list:()=>read().rows.map(item),
      preview:id=>{const r=read().rows.find(r=>r.id===id);return r?item(r):null;},
      importOrders(rows){
        if(!Array.isArray(rows)||rows.length>250)throw Error('Importá hasta 250 pedidos en formato JSON.');
        return transact(s=>{
          const out={added:0,updated:0,duplicates:0,conflicts:0,invalid:0};
          for(const data of rows){
            const v=normalized(data);if(!v){out.invalid++;continue;}
            const ids=new Set([v.id,...v.aliases]);
            const matches=s.rows.filter(r=>ids.has(r.id)||r.aliases.some(a=>ids.has(a)));
            if(matches.length>1){out.conflicts++;continue;}
            const r=matches[0];
            if(!r){if(s.rows.length>=2000){out.invalid++;continue;} s.rows.push(v);out.added++;continue;}
            const priorSource=r.source,newSource=v.source;
            const aliases=[...new Set([...r.aliases,v.id,...v.aliases])].filter(a=>a!==r.id);
            if(aliases.length>24){out.conflicts++;continue;}
            // An explicit cross-link keeps one order. After queue submission never
            // create a second label from an import. Pancake wins when both providers supply data.
            r.aliases=aliases;
            if(!pending.has(r.status)||(priorSource==='pancake'&&newSource==='shopify')){
              out.duplicates++; continue;
            }
            // For a locally edited chat draft, retain reviewed values on feed refresh.
            if(r.operatorEdited){out.duplicates++;continue;}
            const same=JSON.stringify(r.fields)===JSON.stringify(v.fields)&&r.status===v.status;
            r.fields=v.fields; r.status=v.status;
            if(newSource==='pancake')r.source='pancake';
            out[same?'duplicates':'updated']++;
          }
          return out;
        });
      },
      editDraft(id, fields){
        return transact(s=>{
          const row=s.rows.find(r=>r.id===id);
          if(!row||!pending.has(row.status)||!inputObject(fields))return false;
          if(Object.keys(fields).some(k=>!keys.includes(k)||typeof fields[k]!=='string'||
             fields[k].length>caps[k]||/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(fields[k])))return false;
          row.fields={...row.fields,...Object.fromEntries(Object.entries(fields).map(([k,v])=>[k,v.trim()]))};
          row.status='review';
          row.operatorEdited=true;
          return true;
        });
      },
      setReady(id){
        return transact(s=>{
          const r=s.rows.find(r=>r.id===id);
          if(!r||!pending.has(r.status)||missing(r.fields).length)return false;
          r.status='ready';return true;
        });
      },
      markDispatched(id){
        return transact(s=>{
          const r=s.rows.find(r=>r.id===id);
          if(!r||r.status!=='queued')return false;
          r.status='dispatched';return true;
        });
      },
      async sendBatch(ids,submit){
        if(!Array.isArray(ids)||!ids.length||ids.length>50||typeof submit!=='function')throw Error('Seleccioná de 1 a 50 pedidos.');
        if(busy)throw Error('Ya hay un lote en curso.');
        busy=true;
        async function send(){
          const out={accepted:[],blocked:[],uncertain:[],attempted:[]};
          for(const id of [...new Set(ids)]){
            const next=read(),r=next.rows.find(r=>r.id===id);
            if(!r||r.status!=='ready'||missing(r.fields).length){out.blocked.push(id);continue;}
            r.status='sending';write(next);out.attempted.push(id);
            let response;
            try{response=await submit(item(r));}catch(_){response=null;}
            const fresh=read(),current=fresh.rows.find(x=>x.id===id);
            if(!current||current.status!=='sending')throw Error('El pedido quedó pendiente de revisión.');
            if(response?.accepted===true && ['string','number'].includes(typeof response.jobId)&&String(response.jobId).trim()){
              current.status='queued';current.jobId=String(response.jobId).slice(0,80);
              write(fresh);out.accepted.push(id);
            }else{
              current.status='uncertain';write(fresh);out.uncertain.push(id);break;
            }
          }
          return out;
        }
        try{
          if(globalThis.navigator?.locks)return await globalThis.navigator.locks.request('fosters-dispatch:'+key,send);
          return await send();
        }finally{busy=false;}
      }
    };
  }
  return {createStore};
});