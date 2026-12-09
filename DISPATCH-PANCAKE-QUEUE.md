# Preparar despacho: cola Pancake (solo revisión)

No se cambió Pancake, Render, el bot, las impresoras ni los webhooks existentes. Esta rama no incluye un receptor público de notificaciones sin autenticar. La cola no cobra, confirma pedidos, envía mensajes ni marca que se imprimió o se despachó.

## Fuente comprobada

La [especificación de Pancake Inbox](https://developer.pancake.biz/openapi/webhook.yaml) documenta eventos `conversation` cuando cambian las etiquetas, pero también por lectura, asignación y otras actividades. El snapshot tiene `page_id`, `request_id` opcional, y `data.conversation.{id,tags,type,version}`. `tags` contiene IDs numéricos y `version` ordena los estados de la misma conversación. El evento no identifica el pedido ni los campos de entrega. Se verifica el ID exacto de **Preparar despacho** en la página, no el texto de la etiqueta ni el último mensaje. No se inventa un ID de pedido a partir del ID del chat, teléfono o nombre.

Pancake describe una IP fija en su spec, no un esquema documentado de firma ni cabecera secreta para Inbox. Un ingreso confiable aparte debe autenticar al proveedor en el borde (no aceptar `X-Forwarded-For` arbitrario), validar que sea INBOX de la página esperada, eliminar el cuerpo original tras extraer lo necesario y llamar al normalizador con secreto propio. No apuntar Pancake directamente a estas rutas. Si el origen no puede verificarse, evaluar lectura autenticada por tags en la API, con baseline y control de transiciones comprobados. Habilitar un webhook consume un espacio de conexión adicional por página; si faltan espacios, no comprar ni activar nada sin autorización.

## API interna

Para la única página configurada, usar `FOSTERS_DISPATCH_ACCOUNT`, `FOSTERS_DISPATCH_PAGE`, `FOSTERS_DISPATCH_DB` (ruta absoluta a almacenamiento privado **persistente**, con carpeta existente; no filesystem efímero) y dos secretos dedicados al azar de 32 caracteres o más: `FOSTERS_DISPATCH_INGEST_SECRET` y `FOSTERS_DISPATCH_READ_SECRET`. Sin configuración completa las rutas no operan. Usar HTTPS; los secretos viven solo en servicios/backend y nunca en el HTML, URL o logs.

`POST /dispatch/pancake/events`, `Authorization: Bearer <secreto de ingreso>`, JSON normalizado:

```json
{
  "account": "cuenta-prueba",
  "page": "pagina-prueba",
  "request_id": "evento-prueba-2",
  "conversation_id": "wa:conversacion-prueba",
  "version": 2,
  "tag_present": true,
  "order": {
    "order_id": "pedido-prueba-1",
    "aliases": ["shopify:tienda-prueba:123"],
    "status": "ready",
    "fields": {
      "nombre": "Cliente de prueba",
      "departamento": "Cochabamba",
      "sucursal": "Sucursal de prueba",
      "pedido": "1 Henley M blanca",
      "ci": "",
      "telefono": ""
    }
  }
}
```

La etapa anterior debe haber guardado versión 1, `tag_present:false`, sin `order`. Con primer evento ya etiquetado se instala un baseline y no se imprimen pedidos históricos. El adaptador debe obtener un baseline sin la etiqueta antes de la prueba y reconciliar huecos sin reenviar indiscriminadamente. Si la entrega no trae `request_id`, usa un marcador determinista del origen (página, conversación y versión), no uno aleatorio por reintento. Reenvío idéntico: `duplicate`; eventos viejos: `stale`; otros cambios o etiqueta sostenida: `no_transition`; orden ya en cola con igual contenido: `already_queued`. Un conflicto de marcador, identidad/alias o ausencia de pedido verificado produce 409 sin avanzar el estado. Una conversación puede tener sucesivos pedidos, cada uno con identificador independiente. Quitar la etiqueta no cancela un pedido guardado.

No enviar chat, direcciones completas si basta la sucursal, medios ni datos de pago. Solo agregar CI/teléfono si el registro operativo los confirma y el despacho los requiere. Si faltan datos necesarios, usar `review`; `ready` requiere nombre, departamento, sucursal y pedido. Si falta un **ID de pedido** confirmado, no fabricar un identificador: reconciliar manualmente. Solo adjuntar un alias Shopify si el enlace exacto está comprobado en origen.

`GET /dispatch/pancake/pending`, `Authorization: Bearer <secreto de lectura>` → `{items:[{id,aliases,status,fields}],next_after:null}`. El ID es `pancake:<pagina>:<pedido>`. Pagina con `?after=<next_after>` cuando corresponda, hasta 100 por llamada; la lectura no retira nada. Los pendientes son una proyección no confirmada: esta fase no implementa acuse/archivo, cancelación ni un historial global de impresión. La interfaz deberá deduplicar y conservar el estado local por ID o alias verificado; no elegir una lista basada en coincidencias de nombres/teléfono.

## Prueba sombra antes de habilitar

- Confirmar página/cuenta, ID de etiqueta, cupo sin cargo extra y origen verificable; conservar sin cambios las integraciones existentes.
- En cuenta/conversación de prueba propia: baseline sin etiqueta; colocarla con pedido sintético; confirmar que aparece una vez en `pending`, que el retiro y nueva colocación con el mismo pedido no duplican y que un nuevo pedido del mismo chat hace una segunda fila.
- Simular reintentos, eventos fuera de orden, lectura y cambio de asignación, otro origen, conflicto alias Shopify, campos faltantes y snapshot histórico; validar que no se imprime ni contacta a nadie.
- Reiniciar la instancia y corroborar que la cola sigue en el disco persistente. Verificar logs, controles de acceso, backups, política de retención/borrado de datos y salida de fallback manual.
- Pruebas locales con `python -m unittest discover -p test_dispatch_tag_queue.py` (requiere `httpx` para el cliente de pruebas).

## Hallazgos del panel de Fosters

La etiqueta activa se llama **Prep. despacho** (15 caracteres máximo en el panel).
El servicio Render ya tiene un disco montado en `/var/data`; no se cambió su configuración.
El webhook de Inbox estaba apagado, sin URL, y el panel indica que la página
pasará a ocupar dos ranuras de su plan. No activar ni cambiar de plan en esta revisión.

`dispatch_pancake_source.py` incorpora una lectura autenticada, opcional, por el
ID exacto de la etiqueta y con historial de cambios posterior a un corte temporal.
Solo devuelve identificadores y fechas confirmados, sin descargar mensajes ni
guardar clientes. Permite detectar la etiqueta sin consumir una ranura de webhook,
o validar independientemente un aviso de Pancake. No ejecuta una consulta periódica,
no sustituye la comprobación de un pedido actual y no alimenta la cola por sí solo.
Las pruebas son simuladas; falta una prueba controlada en el WhatsApp de Fosters.

### Cierres manuales sin pedido POS

Fosters confirmó que la venta manual queda solo en el chat. La salida apropiada
es un **borrador de despacho**, no un pedido POS inventado. El código de revisión
usa un chat con etiqueta verificada, una ventana acotada antes de la etiqueta
y un comienzo explícito; revisa el remitente, usa correcciones más recientes
y deja campos vacíos si la ventana no es identificable. No guarda el chat.
Nunca convierte esta salida automáticamente en un elemento imprimible.
El núcleo local permite editar la sugerencia, conserva las correcciones al refrescar
y exige marcarla lista antes del envío manual al puente de impresión.
No se modificaron todavía el instalador, la rama printer, Render ni Botcake.
