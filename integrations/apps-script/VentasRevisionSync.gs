/** Optional on-demand import from the single-chat pilot; disabled by default. */
function vReviewSync_(){
  const cfg=PropertiesService.getScriptProperties();
  if(cfg.getProperty('FOSTERS_SALES_REVIEW_AUTO')!=='1')return {status:'disabled',imported:0};
  const key=cfg.getProperty('FOSTERS_SALES_REVIEW_APP_KEY')||'';
  if(!/^[A-Za-z0-9_-]{32,128}$/.test(key))return {status:'disabled',imported:0};
  let data;
  try{
    const response=UrlFetchApp.fetch('https://fosters-tools.onrender.com/fosters/sales-review/recent',{
      method:'get',headers:{Authorization:'Bearer '+key},followRedirects:false,
      muteHttpExceptions:true,validateHttpsCertificates:true
    });
    if(response.getResponseCode()!==200)return {status:'unavailable',imported:0};
    data=JSON.parse(response.getContentText());
    if(!data||!Array.isArray(data.items)||data.items.length>24)return {status:'unavailable',imported:0};
  }catch(_){return {status:'unavailable',imported:0};}
  const counts={status:'ok',imported:0,existing:0,conflicts:Number(data.conflicts)||0,more:data.more===true};
  for(const row of data.items){
    try{
      const d=vReviewParse_(row.summary);
      if(!d.paid){counts.conflicts++;continue;}
      const r=vReviewPut_(d,'','pancake');
      if(r.status==='saved')counts.imported++;
      else if(r.status==='existing'||r.status==='registered')counts.existing++;
      else counts.conflicts++;
    }catch(_){counts.conflicts++;}
  }
  return counts;
}
