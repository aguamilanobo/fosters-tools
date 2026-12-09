  static void PilotFeed(NetworkStream stream){
    string readKey=Environment.GetEnvironmentVariable("FOSTERS_DISPATCH_READ_SECRET") ?? "";
    if(!Regex.IsMatch(readKey,@"\A[A-Za-z0-9_-]{32,128}\z")){
      J(stream,503,new{error="Todavía falta conectar el piloto con Render."});return;
    }
    try{
      var req=(HttpWebRequest)WebRequest.Create(CLOUD_URL+"/dispatch/pancake/pilot/pending");
      req.Method="GET"; req.AllowAutoRedirect=false; req.Timeout=5000; req.ReadWriteTimeout=5000;
      req.Headers[HttpRequestHeader.Authorization]="Bearer "+readKey;
      req.Accept="application/json";
      using(var res=(HttpWebResponse)req.GetResponse()){
        if(res.StatusCode!=HttpStatusCode.OK || !res.ContentType.StartsWith("application/json",StringComparison.OrdinalIgnoreCase))
          throw new IOException();
        using(var rs=res.GetResponseStream())using(var data=new MemoryStream()){
          byte[] chunk=new byte[4096];int n;
          while((n=rs.Read(chunk,0,chunk.Length))>0){
            if(data.Length+n>131072)throw new IOException();data.Write(chunk,0,n);
          }
          Reply(stream,200,"application/json; charset=utf-8",data.ToArray());
        }
      }
    }catch{J(stream,502,new{error="No se pudo leer la cola de prueba de Render. No se envió nada."});}
  }
