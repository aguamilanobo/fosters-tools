const fs=require('node:fs'),vm=require('node:vm'),a=require('node:assert/strict');
const now=Math.floor(Date.now()/1000), ref='FST-'+'A'.repeat(32), ref2='FST-'+'B'.repeat(32);
const id='V-00f7bfe4-997b-46b9-a70f-01b0bab3dcc3';
const q={ventaId:id,qrVerificado:true,horaCobroUnix:now};
const row=(notes,total=500)=>[id,'',total,'','','',notes];
const props=new Map();
let sent=null;
const ctx={PropertiesService:{getScriptProperties:()=>({getProperty:k=>props.get(k)})},
  book_:()=>({getSheetByName:()=>0}),rows_:()=>[row('Texto privado. Ref: '+ref)],
  UrlFetchApp:{fetch:(_u,o)=>{sent=JSON.parse(o.payload);return {getResponseCode:()=>200,
    getContentText:()=>JSON.stringify({status:'linked', meta_sent:false})};}}};
vm.runInNewContext(fs.readFileSync('control-pilot/ConsultasWA.gs','utf8'),ctx);
const read=ctx.fostersWAFromSale_;
a.equal(read([row(ref)],{...q,qrVerificado:false},now).status,'verificar_cobro');
a.equal(read([],q,now).status,'venta_no_confirmada');
a.equal(read([row(ref),row(ref)],q,now).status,'venta_no_confirmada');
a.equal(read([row(ref+' '+ref2)],q,now).status,'sin_referencia_unica');
a.equal(read([row('Pedido #8400 '+ref)],q,now).status,'revisar_solapamiento');
a.equal(read([row(ref,0)],q,now).status,'revisar_datos_del_cobro');
a.equal(read([row(ref)],{...q,horaCobroUnix:now+5000},now).status,'revisar_datos_del_cobro');
a.equal(ctx.fostersWAReconcile_(q).status,'piloto_apagado');
a.equal(sent,null);
props.set('FOSTERS_WA_CONSULT_DRY_RUN','1');
props.set('FOSTERS_WA_CONSULT_ENDPOINT','https://pilot.example/fosters/attribution/reconcile');
props.set('FOSTERS_WA_CONSULT_SECRET','T'.repeat(32));
a.equal(ctx.fostersWAReconcile_(q).status,'vinculado');
a.deepEqual(sent,{order_id:'control:'+id,message:ref,amount_centavos:50000,paid_at:now,source:'verified_payment_ledger'});
console.log('10 checks + payload: autorización, cobro, deduplicación del ID de entrada y datos mínimos.');
