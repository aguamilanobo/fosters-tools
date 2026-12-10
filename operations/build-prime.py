from pathlib import Path
import shutil
import sys

src,out=map(Path,sys.argv[1:])
here=Path(__file__).resolve().parent
def once(s,a,b):
    if s.count(a)!=1:raise ValueError(f'Versión incompatible: {a[:70]}')
    return s.replace(a,b,1)

shutil.copytree(src,out)
a=(out/'app.js').read_text(encoding='utf-8-sig')
for old,new in [
    ('function svgSource(){','function svgSource(dispatchFields){'),
    ('for(const f of fields)values[f]=$(f).value;','for(const f of fields)values[f]=dispatchFields ? dispatchFields[f] : $(f).value;'),
    ('function svgURL(){return','function svgURL(dispatchFields){return'),
    ('encodeURIComponent(svgSource());','encodeURIComponent(svgSource(dispatchFields));'),
    ('async function canvasFor(width,height){','async function canvasFor(width,height,dispatchFields){'),
    ('const img=new Image(),url=svgURL();','const img=new Image(),url=svgURL(dispatchFields);')]:
    a=once(a,old,new)
a=once(a,'\ninit();',"""
async function printFromPancake(batch){
  if(busy||telegramBusy||!ready)throw Error('La impresora está ocupada o todavía se está conectando.');
  let completed=0, uncertain=false;
  busy=true;['print','test'].forEach(id=>$(id).disabled=true);
  try{
    for(const row of batch){
      const data=settings();
      const {width,height}=rasterDimensions(data.dpi),c=await canvasFor(width,height,row.fields);
      const packed=packBitmap(c.getContext('2d').getImageData(0,0,width,height).data,width,height);
      let str='';for(const b of packed)str+=String.fromCharCode(b);
      Object.assign(data,{labelData:row.fields,width,height,bitmap:btoa(str)});
      uncertain=true;
      await api('/dispatch/prime/reserve',[row]);
      await api('/print',data);
      completed++;
      await api('/dispatch/prime/done',{id:row.id});
      uncertain=false;
    }
    return completed;
  }catch(e){
    const err=Error(e.message+(uncertain?' Revisá el historial de Windows antes de repetir.':''));
    err.completed=completed;throw err;
  }finally{busy=false;['print','test'].forEach(id=>$(id).disabled=false);update();}
}
window.FosterPrimeDispatch=Object.freeze({
  pending:()=>api('/dispatch/prime/pending'),print:printFromPancake
});
init();""")
(out/'app.js').write_text(a,encoding='utf-8')

p=out/'Puente.cs'; c=p.read_text(encoding='utf-8-sig')
c=once(c,'  static void Handle(TcpClient client)',(here/'prime-bridge.inc').read_text()+'\n  static void Handle(TcpClient client)')
c=once(c,'if(method=="GET"&&path=="/app.js"){','if(method=="GET"&&path=="/prime.js"){Reply(stream,200,"text/javascript; charset=utf-8",File.ReadAllBytes(Path.Combine(root,"prime.js")));return;}\n      if(method=="GET"&&path=="/app.js"){')
c=once(c,'if(method=="GET"&&path=="/state"){','if(method=="GET"&&path=="/dispatch/prime/pending"){PrimeApi(stream,"pending","");return;}\n      if(method=="GET"&&path=="/state"){')
c=once(c,'path!="/telegram/job-error"))','path!="/telegram/job-error"&&path!="/dispatch/prime/reserve"&&path!="/dispatch/prime/done"))')
c=once(c,'      var data=json.Deserialize<Dictionary<string,object>>(Encoding.UTF8.GetString(body));','''      if(path=="/dispatch/prime/reserve" || path=="/dispatch/prime/done"){
        if(length>12500)throw new ArgumentException("Lote demasiado grande.");
        PrimeApi(stream,path.Substring("/dispatch/prime/".Length),Encoding.UTF8.GetString(body));return;
      }
      var data=json.Deserialize<Dictionary<string,object>>(Encoding.UTF8.GetString(body));''')
p.write_text(c,encoding='utf-8-sig')

p=out/'INICIAR.cmd'
p.write_bytes(p.read_bytes().replace(b'System.Web.Extensions.dll;',b'System.Web.Extensions.dll,System.Security.dll;'))
p=out/'etiquetas-50x25.html';h=p.read_text(encoding='utf-8-sig')
h=once(h,'<main>','<main>\n'+(here/'prime-panel.inc').read_text())
h=once(h,'<script src="app.js"></script>','<script src="app.js"></script><script src="prime.js"></script>')
p.write_text(h,encoding='utf-8')
shutil.copyfile(here/'prime.js',out/'prime.js')
