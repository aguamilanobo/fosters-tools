# Shopify → WhatsApp → venta cobrada

Solo burbuja verde y enlaces de consulta de preventa: no conectar ni modificar
el flujo de pedidos armados de Shopify, sus webhooks de Pago ni Klaviyo.

Piloto apagado por defecto. Los dos componentes no modifican pedidos, etiquetas,
inventario, campañas o Meta. Nunca sirven para reconstruir clics perdidos.

1. En una copia no publicada del tema, subir el asset
   `storefront/fosters-wa-reference.js`. Cargarlo con `defer` y
   `data-collector` apuntando a `/fosters/attribution/capture` en el servidor
   HTTPS autorizado y `data-wa-number` con el número comercial autorizado.
   Marcar únicamente los enlaces reales de consulta al WhatsApp de la tienda
   con `data-fosters-wa-ref`. No marcar checkout, packs, cambios, posventa
   ni reseñas. Si un botón usa JS en vez de un enlace,
   integrar la captura en su manejador antes de activar ese botón.
2. Preservar el `fbclid` que llega de Meta. Si la URL dinámica ya incluye el ID
   real del anuncio, pasar ese dato como `fst_ad`; la ausencia de ID no impide
   llevar una referencia, pero no se declara ningún anuncio. La captura exige
   consentimiento de marketing de Shopify. El chat lleva una referencia opaca,
   nunca el identificador publicitario, el teléfono ni el identificador personal.
3. Pilotear en el backend aislado: `FOSTERS_ATTRIBUTION_PILOT=1`,
   `FOSTERS_ATTRIBUTION_ORIGIN` igual al origen exacto autorizado (incluido HTTPS,
   sin barra final); `FOSTERS_ATTRIBUTION_DB` en volumen persistente privado y
   `FOSTERS_ATTRIBUTION_INTERNAL_TOKEN` aleatorio, separado de la clave de Botcake.
   No habilitar rutas públicas contra almacenamiento efímero. Proteger captura
   con cuota de solicitudes y expurgar clics vencidos por un proceso diario
   además de la limpieza oportunista. No guardar cuerpos ni cabeceras en logs.
4. Comprobar en un chat de prueba que la referencia se recibe como **mensaje
   entrante**. Probar separado si la etiqueta Pagado aplicada en WhatsApp Business
   (no Pancake) aparece como evento del proveedor con identificador estable.
   Si no se recibe, usar el registro de pago ya verificado en Control Comercial o
   otro comprobante conciliado de la venta de chat, no copiar una etiqueta ni
   suponer cobro. Si posteriormente se creó un pedido Shopify para ese mismo
   cobro, el piloto no debe emitir otro evento.
   El conector interno debe escoger el resumen de ese pedido y validar que la
   referencia venía del mismo chat antes de llamar a `/reconcile`. No leer
   historial de otros clientes ni usar coincidencia por número/hora solamente.
5. Probar duplicado de webhook, corrección, segunda compra, falta de permiso y sin
   referencia. Usar el mismo ID canónico para Shopify y la conciliación interna.
   El ID opcional existente informa que otra vía ya registró el evento. Antes de
   activar un emisor, confirmar qué vía reporta cada pedido; no basta compartir
   un `event_id` entre datasets o emisores. Definir cómo se verificará la elegibilidad
   del origen real de cierre de WhatsApp y del identificador del clic web. No
   fingir compra en web ni inventar `ctwa_clid` para un clic a la página. El ID de
   anuncio en el reporte interno es un candidato hasta validarlo; Meta toma su
   decisión de atribución independientemente de ese dato.
6. Completar una prueba de proveedor y un cobro real consentido con el envío en
   modo de prueba antes de publicar. Verificar el evento recibido, la atribución
   por separado y conservar un solo emisor por pedido. Si falta enlace histórico
   reportar, como máximo, “viene de la web”, no adjudicarlo a campaña.

Referencias oficiales:
- https://shopify.dev/docs/api/customer-privacy
- https://developers.facebook.com/docs/marketing-api/conversions-api/parameters/v25.0/
- https://docs.pancake.biz/pancake/st-f7/st-p6?lang=en
