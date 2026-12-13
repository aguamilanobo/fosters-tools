/* Solo conciliación de consultas. La ruta RPC debe validar sesión y rol antes. */
function fostersWAFromSale_(rows, arg, now) {
  if (!arg || arg.qrVerificado !== true || !/^V-[a-z0-9-]{12,80}$/i.test(String(arg.ventaId || '')))
    return {status:'verificar_cobro'};
  const matches = rows.filter(r => r[0] === arg.ventaId);
  if (matches.length !== 1) return {status:'venta_no_confirmada'};
  const r = matches[0], notes = String(r[6] || '');
  const refs = [...new Set(notes.toUpperCase().match(/\bFST-[A-F0-9]{32}\b/g) || [])];
  if (refs.length !== 1) return {status:'sin_referencia_unica'};
  if (/(?:\bpedido\s+#\s*\d|\bshopify\s*#\s*\d|\borders\/paid\b)/i.test(notes))
    return {status:'revisar_solapamiento'};
  const cents = typeof r[2] === 'number' ? Math.round(r[2] * 100) : NaN, paid = arg.horaCobroUnix;
  if (!Number.isSafeInteger(cents) || cents <= 0 || !Number.isSafeInteger(paid) ||
      paid > now + 60 || paid < now - 7 * 86400) return {status:'revisar_datos_del_cobro'};
  return {status:'ready', body:{order_id:'control:'+r[0], message:refs[0],
    amount_centavos:cents, paid_at:paid, source:'verified_payment_ledger'}};
}

function fostersWAReconcile_(arg) {
  const p = PropertiesService.getScriptProperties();
  if (p.getProperty('FOSTERS_WA_CONSULT_DRY_RUN') !== '1') return {status:'piloto_apagado'};
  const url = p.getProperty('FOSTERS_WA_CONSULT_ENDPOINT') || '', key = p.getProperty('FOSTERS_WA_CONSULT_SECRET') || '';
  if (!/^https:\/\/[-a-z0-9.]+\/fosters\/attribution\/reconcile$/.test(url) || key.length < 32)
    return {status:'piloto_no_configurado'};
  const record = fostersWAFromSale_(rows_(book_().getSheetByName('Ventas'), 10), arg, Math.floor(Date.now()/1000));
  if (record.status !== 'ready') return record;
  try {
    const response = UrlFetchApp.fetch(url, {method:'post', contentType:'application/json',
      payload:JSON.stringify(record.body), headers:{Authorization:'Bearer '+key},
      followRedirects:false, validateHttpsCertificates:true, muteHttpExceptions:true, timeoutSeconds:10});
    if (response.getResponseCode() !== 200) return {status:'pendiente_de_reintentar'};
    const d = JSON.parse(response.getContentText());
    if (d.meta_sent !== false) return {status:'fuera_del_piloto'};
    if (['linked','already_reconciled'].includes(d.status)) return {status:'vinculado'};
    if (['unknown_reference','outside_window'].includes(d.status)) return {status:'origen_no_verificable'};
    return {status:'revisar_manualmente'};
  } catch (_) { return {status:'pendiente_de_reintentar'}; }
}
