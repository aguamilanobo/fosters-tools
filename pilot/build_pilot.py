"""Assemble an isolated, no-print overlay on a caller-provided Foster Prime V3.3 source copy."""
from pathlib import Path
import sys
import re
import shutil

def once(s, a, b):
    if s.count(a) != 1:
        raise SystemExit("Unsupported V3.3 source; exact patch did not match.")
    return s.replace(a,b,1)

here=Path(__file__).parent
src, out = map(Path,sys.argv[1:3])
out.mkdir(exist_ok=False)
cs=(src/"Puente.cs").read_text(encoding="utf-8-sig")
block=(here/"pilot_bridge.cs.inc").read_text()
cs=once(cs, '  static void Handle(TcpClient client)', block+'\n  static void Handle(TcpClient client)')
cs=once(cs,'      if(method=="GET"&&path=="/app.js"){', '''      if(method=="GET"&&(path=="/pilot.js"||path=="/dispatch-core.js")){
        Reply(stream,200,"text/javascript; charset=utf-8",File.ReadAllBytes(Path.Combine(root,path.Substring(1))));return;
      }
      if(method=="GET"&&path=="/app.js"){''')
cs=once(cs,'      if(method=="GET"&&path=="/state"){', '''      if(method=="GET"&&path=="/dispatch/pilot/feed"){PilotFeed(stream);return;}
      if(method!="GET" || (path!="/state" && path!="/printers" && path!="/telegram/config")){
        J(stream,403,new{error="El piloto no envía mensajes ni imprime."});return;
      }
      if(method=="GET"&&path=="/state"){''')
# Copy ONLY the owner's printer calibration/design from existing settings, never write back.
cs=once(cs,'Directory.CreateDirectory(stateFolder);','')
cs=once(cs,'LoadProcessed();LoadQueue();LoadHistory();token=', 'token=')
cs=re.sub(r'^    var tgThread=.*\n','',cs,flags=re.M)
cs=re.sub(r'^    Console.WriteLine\("FOSTERS PRINTER V3\.3.*','    Console.WriteLine("FOSTERS · PILOTO SIN IMPRESIÓN: "+origin+"/");',cs,flags=re.M)
(out/"Puente.cs").write_text(cs,encoding="utf-8-sig")
a=(src/"app.js").read_text(encoding="utf-8-sig")
a=once(a,'function svgSource(){','function svgSource(pilotFields){')
a=once(a,'for(const f of fields)values[f]=$(f).value;', 'for(const f of fields)values[f]=pilotFields ? (pilotFields[f] || "") : $(f).value;')
a=once(a,'function svgURL(){return','function svgURL(pilotFields){return')
a=once(a,'encodeURIComponent(svgSource());','encodeURIComponent(svgSource(pilotFields));')
a=once(a,"  await printers();await loadTelegramStatus();ready=true;\n  setInterval(loadTelegramStatus,5000);setInterval(pollTelegramJob,1800);","  update();")
a=once(a,'init();','window.FostersPilotBridge=Object.freeze({ready:init(),read:()=>api("/dispatch/pilot/feed"),preview:values=>svgURL(values)});')
(out/"app.js").write_text(a,encoding="utf-8")
h=(src/"etiquetas-50x25.html").read_text(encoding="utf-8-sig")
for key in ("nombre","ci","departamento","sucursal","telefono","pedido"):
    h=re.sub(r'(<input\b[^>]*\bid="'+key+r'"[^>]*\bvalue=)"[^"]*"',r'\1""',h)
h=once(h,'</style>', """main > :not(#pilot-queue){display:none!important}#pilot-queue button{width:auto}#pilot-preview{width:min(100%,500px);height:auto;display:block;border:1px solid #bbb}#pilot-preview[hidden]{display:none}.pilot-card{border:1px solid #ccc;border-radius:10px;margin:12px 0;padding:14px;background:white}.pilot-fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:8px}.pilot-fields input{width:100%;box-sizing:border-box}#pilot-queue{margin:20px 0}</style>""")
h=once(h,'<main>','<main>'+ (here/"pilot_panel.html.inc").read_text())
h=once(h,'<script src="app.js"></script>','<script src="app.js"></script><script src="dispatch-core.js"></script><script src="pilot.js"></script>')
h=re.sub(r'<title>.*?</title>','<title>Foster Prime · Piloto de despacho</title>',h,count=1)
(out/"etiquetas-50x25.html").write_text(h,encoding="utf-8")
for name in ('pilot.js','dispatch-core.js'):
    shutil.copyfile(here/name,out/name)
shutil.copyfile(src/"INICIAR.cmd",out/"INICIAR-PILOTO.cmd")
