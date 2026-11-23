# FOSTERS — Henley + Polo por WhatsApp

## Backend

Dos productos activos, M/L/XL: Henley a 300 Bs y Polo a 280 Bs por unidad.

| product | Material | Colores |
| --- | --- | --- |
| henley | 55% lino / 45% algodón | Negro, Blanco, Azul, Celeste, Beige |
| polo | Algodón texturizado | Negro, Blanco, Azul, Celeste, Beige, Gris |

Polo reconoce Plomo/Gris claro como Gris; Beige claro como Beige. /products incluye Henley (15 variantes) y Polo (18). El stock sigue sin verificar. AguaMILANO, la tabla de descuentos y la fórmula de recomendación de talla permanecen sin cambios. Se actualizó exclusivamente el precio individual de Polo a 280 Bs; las variantes del feed Pancake usan ese valor.

## Aperturas y herramientas existentes

No hace falta una nueva habilidad de descuentos ni tallas. Actualizar únicamente el esquema y las instrucciones de las herramientas Fosters existentes:

| Herramienta | Endpoint | Ajuste |
| --- | --- | --- |
| Catálogo Fosters | GET /fosters/products | Ahora devuelve ambos productos |
| Ficha Fosters | GET /fosters/product | product=henley o polo; color opcional |
| Apertura/campaña Fosters | GET /fosters/campaign-reply | product vacío → general; henley → cinco fotos; polo → seis |
| decide_fosters_next_action | POST /decide-next-action | Conservar parámetros; exponer product, message opcional, web_order, is_opening y opening_sent |
| prepare_fosters_order | POST /prepare-order | Pasar product explícito; Polo ya no se convierte en Henley; web_order bloquea pedidos web |
| Resumen de pago | POST /fosters/payment-summary | Conserva Polo en el texto; web_order bloquea pedidos web |
| prepare_fosters_shipping | POST /prepare-shipping | Sin cambios |
| recommend_fosters_size | GET /recommend-size | Sin cambios |
| get_fosters_discount | GET /discount | Sin cambios |
| classify_fosters_lead | POST /classify-lead | Sin cambios |

Mantener autenticación y asignaciones reales existentes. El esquema exacto está en /openapi.json. Ejemplos de decide_fosters_next_action:

```json
{"is_opening": true}
```
→ ask_product, campaign_key=general, sin fotos.

```json
{"product": "henley", "is_opening": true}
```
→ send_catalog, cinco fotos Henley, send_size_chart=true.

```json
{"message": "Hola, estoy interesado en las polos", "is_opening": true}
```
→ send_catalog, product=polo, seis fotos, send_size_chart=true.

```json
{"product": "polo", "color": "plomo", "asks_for_photos": true, "opening_sent": true}
```
→ una foto Polo Gris; puede reenviarse por solicitud expresa.

La presentación general no cuenta como apertura del producto; tras elegirlo, ejecutar la apertura correspondiente. Mantener el estado por producto en el contexto de Botcake. Cambiar de producto no debe heredar el estado de apertura del anterior.

## Acciones multimedia reales de Botcake

Henley conserva negra.png, blanca.png, navy.png, celeste.png y crema.png. Polo requiere vincular las seis imágenes provistas por el responsable:

| Clave lógica | Color | Identificación visual de la foto |
| --- | --- | --- |
| polo_negro | Negro | Polo negra, rótulo Negro |
| polo_blanco | Blanco | Polo blanca, rótulo Blanco |
| polo_azul | Azul | Polo azul, rótulo Azul |
| polo_celeste | Celeste | Polo celeste, rótulo Celeste |
| polo_beige | Beige | Rótulo Beige claro |
| polo_gris | Gris | Rótulo Gris claro |

Las claves no son nombres de archivo ni IDs reales. filename=null y binding_required=true señalan que el backend desconoce el vínculo en Botcake. No sustituirlo por fotos Henley. La tabla usa clave fosters_size_chart y debe vincularse a la tabla original existente. La API no ejecuta el envío. media_sent=false no confirma entrega.

## Pedidos web desactivados y conservados

La lógica histórica y sus instrucciones completas se conservan en docs/archive/BOTCAKE-V8-DESACTIVADO.md; no cargar ese archivo. El catálogo declara sales_channel=whatsapp y web_orders_enabled=false. Los endpoints Fosters de decisión, preparación y resumen bloquean web_order=true. Decisión y preparación también detectan el texto típico “Hola Fosters, quiero hacer este pedido” o referencias a Shopify/fostersbolivia.shop. Derivan a revisión sin crear, modificar, cobrar ni cancelar pedidos web.

Las herramientas reales de Shopify viven fuera del repositorio: el despliegue en Render NO las desactiva en Botcake. Allí hay que desactivar (no borrar) sus habilidades, disparadores y reglas web. Mantener los webhooks de aguaMILANO intactos; no son pedidos web Fosters.

Las rutas históricas /fosters/upsell/* continúan HTTP 410. Mantener desactivadas sus habilidades y los productos retirados.

## Instrucciones activas y comprobación

Usar BOTCAKE-INSTRUCCIONES.md como nuevo texto maestro exclusivo de Fosters. Antes de declarar listo el bot real, verificar en Botcake: elección general, Henley con cinco fotos, Polo con seis, Polo Gris/Plomo con una foto, tabla original, continuidad sin repetir apertura, descuento solo bajo consulta y derivación al cerrar. Las pruebas del backend no comprueban envío en WhatsApp ni cambios en Botcake.

## Base de conocimiento vigente

Usar los seis documentos V8 de docs/knowledge y BOTCAKE-INSTRUCCIONES.md (V15). Los seis documentos V3 del Drive aún requieren sustitución manual en los originales y actualización de la fuente de Botcake; este repositorio no los modifica remotamente. Ver docs/knowledge/REVISION-Y-PUBLICACION.md. Dos Polo a 560 Bs equivalen a dos unidades de 280 Bs: no anunciar ahorro para esa cantidad.

## Venta directa y estilo V13

Fosters vende por dropshipping sin consulta previa de inventario. La ficha indica stock_check_required=false. El orquestador avanza con variante completa aunque wants_to_buy=false, reconoce varios colores y devuelve mensajes breves. No afirmar stock comprobado ni reservas. Transferir con datos de envío completos y detener IA, sin un resumen largo. Instalar instrucciones V15 y base V8 en Botcake; el despliegue no cambia esas fuentes remotas.

## Apertura completa V13 — corrección de clasificación y prioridad

Se reprodujeron dos fallos: message="Hola, precio?", is_opening=false retornaba
continue_sales sin fotos; wants_to_buy=true sin variante completa retornaba
ask_color sin presentación. Ahora las entradas de precio/info/saludo e interés
inicial, con opening_sent=false y sin variante completa, retornan send_catalog,
reason=opening, opening_required=true y el paquete completo. No depende de una
petición explícita de fotografías. Mantener precedencia de pago/humano/reclamo,
ubicación comercial, descuentos solicitados y variante completa hacia envío.

El paquete contiene opening_intro, opening_question, delivery_steps ordenados,
cinco/seis photo_attachments, size_chart y required_media_count=6/7. La apertura
usa response_style=complete_product_opening y max_response_words=null; los
mensajes posteriores mantienen el máximo de 25 palabras. text_only_allowed=false
expresa que el texto no sustituye la ejecución de los medios.

Estas propiedades no ejecutan una acción en Botcake. Conectar send_catalog y
reason=opening a la acción/flujo multimedia real del producto, antes de responder
solo precio. No mapear la apertura a una respuesta de texto que ignore los medios.
Usar opening_sent según el estado real de envío de ese producto; no true por
anuncio detectado o texto enviado. Se eliminó el antiguo manual_botcake_flow_setup_required=true constante: el backend
no observa la configuración del panel y no debe declarar una intervención manual
como requisito permanente. media_configuration_status=not_observed_by_backend
expresa esa limitación sin afirmar que los medios ya estén vinculados. Usar la
acción multimedia existente que sí funciona al solicitar colores.

Preservar los adjuntos al editar las instrucciones en Botcake. El parche prioritario
puede pegarse al inicio sin borrar las fotos ya cargadas. Comprobar el registro de
acciones del primer mensaje y la recepción de imágenes en WhatsApp: solo se
verificó el contrato y clasificación del backend, no la ejecución de Botcake.

No mapear $.media_sent a opening_sent: este backend devuelve un plan y no observa la entrega de Botcake. El estado de apertura se completa en la secuencia real de envío. Para clientes antiguos que mandan solo product sin contexto ni estado completado, se devuelve la apertura pendiente; la integración debe conservar el estado real para no repetirla.

## Pregunta final comercial V14

El orquestador devuelve next_question, follow_up_action y must_end_with_question
según los datos conocidos del pedido. Las respuestas de color/material/precio
reconocidas se combinan con la pregunta pendiente en message/message_hint.
Ejemplo: color Beige sin talle → “Es beige. ¿Qué talle buscás?”; con talle ya
conocido → ciudad; ciudad Santa Cruz → ubicación; otro departamento → solo el
nombre completo faltante; CI opcional. En derivación must_end_with_question=false y next_question=null.
Si una respuesta a fotos/consulta tiene entrega completa, handoff_after_response=true
indica derivar después de resolverla, sin inventar otra pregunta.

No se cambiaron los parámetros obligatorios de las habilidades ni los cálculos
compartidos de talla/descuento. Los efectos llegan por los endpoints existentes;
no se necesita crear una habilidad para usarlos. La consulta de producto incluye
una pregunta orientativa y la regla de reconciliarla con el historial completo.

Límite: este backend no intercepta el texto que Botcake redacta sin llamar a la
API ni puede reemplazar el prompt remoto desde Git. Las instrucciones V15 y la
base V8 quedan preparadas en el repositorio; no se afirmó haberlas instalado en
el panel de Botcake. No hay herramientas de edición de Botcake en esta sesión.

## Nombre principal y descuentos V15

Nacional: full_name debe contener nombre y apellido, no solo nombre de pila.
ci es opcional y no bloquea prepare-shipping, el orquestador ni payment-summary.
El next_action ask_name_ci conserva su nombre por compatibilidad, pero solicita
solo missing_fields=[full_name]. prepare-shipping usa next_step=ask_full_name.
Santa Cruz mantiene su cierre por ubicación. No inferir el nombre completo desde
un perfil: describir full_name en las habilidades como el dato real de envío.

El orquestador valida la solicitud explícita en message; asks_for_discount=true
sin una petición real no activa ofertas. Se retiró el tarifario completo del
prompt y la base activa. Los precios normales y el cálculo compartido no cambian.

Actualizar SOLO get_fosters_discount en Botcake:
- GET https://fosters-tools.onrender.com/fosters/discount
- quantity: Number, requerido, cantidad real.
- message: String, requerido, sin predeterminado; texto literal de la petición
  del cliente. Si responde la cantidad en otro turno, conservar su petición
  explícita del historial. No inventar el mensaje ni usar un ejemplo fijo.
- product: String opcional, henley o polo si se conoce.
- Conservar autenticación actual y sin cuerpo JSON: son parámetros de consulta.
- Descripción: consultar únicamente ante petición explícita de descuento, rebaja,
  promoción o precio especial/por cantidad. Enviar mensaje real y cotizar una sola
  cantidad; nunca desplegar el tarifario. Si promotion_allowed=false, mantener
  precio normal y continuar al próximo dato sin inventar otra oferta.

La ruta /discount anterior conserva compatibilidad para herramientas compartidas
con aguaMILANO; no tiene la nueva validación de texto y no se debe seguir usando
como URL de la habilidad Fosters si se busca este control estricto.

En prepare_fosters_shipping y decide_fosters_next_action: full_name = nombre y
apellido proporcionados para envío, no un apodo de perfil. ci = opcional, guardar
si ya fue enviado, sin solicitarlo. Desmarcar Requerido en ci si una habilidad
anterior lo exige, incluido fosters_payment_summary.
