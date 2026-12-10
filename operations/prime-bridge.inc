  static string PrimeKey(){
    string key=Environment.GetEnvironmentVariable("FOSTERS_DISPATCH_PRIME_KEY")??"";
    if(Regex.IsMatch(key,@"\A[A-Za-z0-9_-]{43,86}\z"))return key;
    var path=Path.Combine(Path.GetDirectoryName(stateFile),"prime-key.dpapi");
    if(!File.Exists(path))return "";
    byte[] sealedKey=File.ReadAllBytes(path);
    if(sealedKey.Length>4096)return "";
    try{
      return Encoding.UTF8.GetString(System.Security.Cryptography.ProtectedData.Unprotect(
        sealedKey,null,System.Security.Cryptography.DataProtectionScope.CurrentUser));
    }catch{return "";}
  }

  static void PrimeApi(NetworkStream stream,string action,string body){
    string key=PrimeKey();
    if(!Regex.IsMatch(key,@"\A[A-Za-z0-9_-]{43,86}\z")){
      J(stream,503,new{error="La cola de Pancake no está conectada a esta PC."});return;
    }
    if(action!="pending" && action!="reserve" && action!="done"){J(stream,404,new{error="Acción inválida."});return;}
    try{
      var req=(HttpWebRequest)WebRequest.Create(CLOUD_URL+"/dispatch/pancake/prime/"+action);
      req.Method=action=="pending"?"GET":"POST";req.AllowAutoRedirect=false;req.Timeout=8500;req.ReadWriteTimeout=8500;
      req.Headers[HttpRequestHeader.Authorization]="Bearer "+key;req.Accept="application/json";
      if(req.Method=="POST"){
        byte[] content=Encoding.UTF8.GetBytes(body);
        req.ContentType="application/json";req.ContentLength=content.Length;
        using(var w=req.GetRequestStream())w.Write(content,0,content.Length);
      }
      using(var res=(HttpWebResponse)req.GetResponse()){
        if(res.StatusCode!=HttpStatusCode.OK || !res.ContentType.StartsWith("application/json",StringComparison.OrdinalIgnoreCase))
          throw new IOException();
        using(var rs=res.GetResponseStream())using(var buf=new MemoryStream()){
          var bytes=new byte[4096];int n;
          while((n=rs.Read(bytes,0,bytes.Length))>0){
            if(buf.Length+n>131072)throw new IOException();buf.Write(bytes,0,n);
          }
          Reply(stream,200,"application/json; charset=utf-8",buf.ToArray());
        }
      }
    }catch(WebException ex){
      using(var res=ex.Response as HttpWebResponse){
        if(res!=null && res.StatusCode==HttpStatusCode.Conflict){
          J(stream,409,new{error="El pedido perdió la etiqueta o ya fue tomado. Revisá la cola antes de repetir."});
          return;
        }
      }
      J(stream,502,new{error="No se pudo confirmar la cola de despacho. No reintentes sin revisar."});
    }catch{J(stream,502,new{error="No se pudo confirmar la cola de despacho."});}
  }
