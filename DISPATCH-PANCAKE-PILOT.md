# Piloto de Pancake → Foster Prime (apagado por defecto)

El piloto no imprime, no envía mensajes, no modifica Pancake y no toca la cola operativa. Produce hasta un borrador de **revisión** de una conversación de prueba propia y se cierra a las 24 h de su marcador. La API oficial de Inbox documenta el filtro por etiqueta y los metadatos de historial, pero no filtro exacto por ID de conversación. Para verificar la etiqueta solo se solicita un máximo de una página (hasta 60 filas) con ID/tipo/página/tags/historia, sin texto ni cliente. Se descartan otras filas sin procesar; con una página completa, falla cerrado en vez de paginar. Nunca se lee otra conversación. La API v1 de mensajes trae hasta una página (sin paginar y solo para la conversación configurada). No persiste el payload, notas, historial ni IDs crudos de chat; CI/teléfono quedan en blanco. Las marcas de fecha de Pancake sin sufijo se interpretan como UTC según su [especificación oficial](https://developer.pancake.biz/openapi/openapi.yaml).

## Configuración privada en Render

Usar una instancia o entorno de prueba (un solo worker para el límite de solicitudes), base SQLite en disco **persistente** y no usar claves de otro bot. Variables ya necesarias: `FOSTERS_DISPATCH_DB` (ruta absoluta), `FOSTERS_DISPATCH_ACCOUNT`, `FOSTERS_DISPATCH_PAGE`, `FOSTERS_DISPATCH_READ_SECRET`, `FOSTERS_DISPATCH_INGEST_SECRET`. No publicar sus valores; no entregar la clave de ingreso al cliente local.

Variables nuevas:
- `FOSTERS_DISPATCH_PILOT_ENABLED=1`, solo durante el piloto.
- `FOSTERS_DISPATCH_PILOT_CONVERSATION`: ID real devuelto por la API para el hilo de prueba propio, no el teléfono.
- `FOSTERS_DISPATCH_PILOT_TAG_ID`: número correspondiente al rótulo exacto documentado por la configuración local, `Prep. despacho`. El servidor valida ID y texto contra la API.
- `FOSTERS_DISPATCH_PILOT_START`: instante UTC ISO 8601 con `Z`, previo a la nueva aplicación de la etiqueta y no mayor a 24 h de antigüedad. Elegirlo con la etiqueta inicialmente ausente.
- `FOSTERS_DISPATCH_PANCAKE_PAGE_TOKEN`: credencial de página del servicio, nunca en equipo cliente ni logs. Si no se define un token dedicado, `FOSTERS_DISPATCH_REUSE_PANCAKE_API_TOKEN=1` autoriza reutilizar la variable de servidor `PANCAKE_API_TOKEN`. No se copia el valor al cliente. Regenerar un token invalidaría el anterior.
- `FOSTERS_DISPATCH_PILOT_SECRET`: bearer dedicado para sincronizar, al menos 32 caracteres ASCII y distinto de lectura, ingreso y token de proveedor. Generar aleatoriamente. El cliente local usa solo el bearer de lectura.

## Prueba controlada

1. Confirmar cuenta/página, ID de conversación propia, ID de etiqueta y token de página, sin tocar conversaciones reales. Confirmar que el entorno se reinicia conservando SQLite; no comprar disco ni cambiar producción sin autorización.
2. Enviar datos ficticios en el chat propio y aplicar por primera vez el tag después del marcador. Ejecutar `POST /dispatch/pancake/pilot/sync` con bearer de piloto y cuerpo vacío. Esperar `{result:"queued",id:"pancake:<page>:chat-<hex>"}`. Antes del tag debe dar `no_verified_tag`. La verificación reconsulta la marca antes de guardar y falla si cambió durante la lectura.
3. Foster Prime solicita `GET /dispatch/pancake/pilot/pending` con bearer de lectura. Esperar `{items:[{id,aliases:[],status:"review",fields:{nombre,ci,departamento,sucursal,telefono,pedido}}],next_after:null}`. El endpoint normal no devuelve borradores de piloto; el feed piloto no devuelve pedidos operativos. No usar el piloto para imprimir pedidos reales.
4. Volver a sincronizar tras un segundo y tras reiniciar: `duplicate` con el mismo ID, nunca vuelve a leer el chat en ese caso. Terminar apagando el flag y retirar credenciales de prueba según el plan de retención.

Un borrador de este piloto no es un ID real de pedido ni se debe usar para enviar automáticamente. Una futura salida operacional necesita resolver un verdadero ID de pedido, validar el origen y agregar controles de revisión, confirmación y retención.
