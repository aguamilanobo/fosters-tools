# Integración FOSTERS V19 — Henley, Polo y shorts

## Cambios de esta versión

- Cuatro productos activos: Henley 300 Bs (5 colores × M/L/XL), Polo 280 Bs
  (4 colores × M/L/XL) y shorts 250 Bs (7 colores × S/M/L/XL), y pantalón 300 Bs (6 colores × M/L/XL).
- Feed GET /products: cuatro productos, shorts con 28 variantes. No verifica stock.
- Identificador canónico nuevo: shorts. Alias short, bermuda(s), pantalón corto,
  shorts_lino y shorts-lino se normalizan a shorts. No recuperar variantes/precios
  antiguos al usar esos alias. Venta directa; el upsell antiguo sigue desactivado.
- Crema y Beige son colores distintos para shorts. En camisas crema conserva
  su alias anterior Beige. Shorts Blanco no se convierte a Perla.
- La fórmula de tallas de camisas, Agua Milano y el calculador compartido /discount
  conservan sus reglas. La guía de shorts se maneja separadamente.

## Aplicación en Botcake/Pancake

1. Reemplazar texto maestro con BOTCAKE-INSTRUCCIONES.md V19, preservando los
   bloques de Henley/shorts; en Polo dejar únicamente Negro, Beige, Blanco y Azul marino. Máximo 15.000 caracteres de texto.
2. Reemplazar las seis fuentes anteriores por docs/knowledge V12 o una única base
   consolidada V12, sin duplicar formatos. Desconectar versiones viejas y refrescar.
3. Agregar el valor shorts en campos/opciones que antes permitían solo henley/polo:
   fosters_producto y campos de propuesta del detector, condiciones del flujo,
   selectores/enums de product y asignaciones del resultado. Mapear propuesta a
   campo final solo con resolved=true y should_set_product=true. No sobrescribir
   una elección explícita ni guardar null ante un fallo.
4. Vincular las SIETE fotos nuevas de shorts a su acción/flujo real y apertura.
   No reutilizar fotos antiguas. Conservar estado de apertura por cada producto.
5. Actualizar esquemas/descripciones de habilidades con los cambios siguientes.
   Mantener autenticación actual, sin pegar tokens en instrucciones o archivos.

Los archivos de Git y el despliegue no editan el panel ni los documentos originales
remotos de Drive. La recepción de fotos requiere comprobar la acción real de Botcake.

## Apertura de shorts y adjuntos

Texto confirmado por el negocio:
> Hola querido, estos son los Shorts de lino y algodón. Tenemos en 7 colores en S M L XL, y cuestan 250bs cada uno.

Ejecutar en ese mismo turno las siete fotos nuevas:

| Color de la foto | Clave lógica devuelta por API |
|---|---|
| Crema | shorts_crema |
| Ocre | shorts_ocre |
| Beige | shorts_beige |
| Verde claro | shorts_verde_claro |
| Blanco | shorts_blanco |
| Negro | shorts_negro |
| Celeste | shorts_celeste |

Después de las siete fotos: “Que talla y colores buscas?”. Adaptar al dato que falte.
Las claves son referencias para vincular adjuntos, no URLs/IDs ni nombres de archivos
reales; filename=null y binding_required=true lo señalan. La API no almacena las fotos
adjuntas en el chat ni realiza por sí sola su envío en Botcake.

GET /fosters/campaign-reply?product=shorts y POST /decide-next-action devuelven
photo_count=7, required_media_count=7, send_size_chart=false, size_chart=null y pasos
text → product_photos → text. No usar tabla de camisas para shorts, ni inventar una
imagen de tabla nueva. Las aperturas Henley/Polo conservan 5/4 fotos más su tabla.

No mapear media_sent=false del plan a un estado permanente: el backend no observa
la entrega. opening_sent=true solo tras la ejecución de los medios reales de ese
producto. Reintentar medios fallidos y permitir reenvío pedido. Si un flujo pausa IA,
reactivarla al terminar salvo que se transfirió a humano. Evitar doble texto IA/flujo.

## Habilidades

| Habilidad/ruta | Ajuste |
|---|---|
| GET /fosters/products, /catalog o /fosters/product | Soportan shorts, precio 250 y S/M/L/XL |
| GET /fosters/campaign-reply | product=shorts, siete fotos nuevas; General contempla cuatro productos |
| decide_fosters_next_action: POST /decide-next-action | product admite shorts; pasar message real, variantes y estado de apertura por producto |
| prepare_fosters_order: POST /prepare-order | product=shorts, color real y talla S/M/L/XL; una variante por llamada, sin inventario ni orden externa creada |
| prepare_fosters_shipping: POST /prepare-shipping | Sin cambio: ciudad; Santa Cruz ubicación; otros departamentos nombre completo, CI opcional |
| recommend_fosters_size: GET /recommend-size | Agregar parámetro opcional product: henley, polo, shorts o pantalon. Sin product conserva fórmula de camisas |
| get_fosters_discount: GET /fosters/discount | product, quantity y message real; impedir promociones no solicitadas y no aplicar tabla de camisas a shorts |
| POST /fosters/payment-summary | Incluye shorts en items; CI opcional; resumen interno opcional, sin pedir datos extra para generarlo |

Tallas: no trasladar tamaño elegido de camisa a shorts. Se recuperó la guía histórica
M= 36/38 largo 47 ancho 33cm, L= 40/42 largo 48 ancho 35, XL= 44/46 largo 49 ancho 38. Ancho plano
con punto de medición no confirmado. NO hay rangos históricos por altura/peso ni
medidas S recuperados. product=shorts devuelve height_weight_rule_configured=false:
sin talle habitual/equivalencia, recommended_size=null. Pedir talle habitual y usar
guía como referencia; no usar la fórmula de Henley para inventar recomendación.
Si el cliente ya eligió talle, respetarlo sin pedir altura/peso. Composición de shorts confirmada: lino y algodón, sin porcentajes especificados.
No copiar algodón texturizado de Polo.

Descuentos: SOLO en la habilidad Fosters, URL GET
https://fosters-tools.onrender.com/fosters/discount
Parámetros de consulta, sin Body:
- product: String requerido en Botcake, uno de henley/polo/shorts/pantalon, producto actual.
- quantity: Number requerido, cantidad real.
- message: String requerido SIN predeterminado, petición explícita REAL del cliente;
  conservarla del historial si la cantidad llega después. No inventar texto para
  activar oferta ni usar un ejemplo fijo. La bandera asks_for_discount no basta.
- Mantener autenticación actual. No cambiar /discount en consumidores de Agua Milano.

La ruta Fosters devuelve promotion_allowed=false si no hay petición explícita o
producto conocido. Shorts sin promoción aprobada conservan 250 por unidad incluso
si solicita descuento: jamás usar la tabla de camisas ni subir el total a una
supuestas “oferta” más cara. Para varios productos no aplicar promociones de camisas
como si todas las prendas fueran iguales; aclarar selección y revisar si corresponde.
No enviar nunca un tarifario completo. Precio normal y varias unidades no son permiso
para ofrecer rebaja.

En full_name describir: nombre y apellido reales del envío, no apodo/nombre de perfil.
ci siempre opcional/no requerido, incluso en resumen. El next_action histórico
ask_name_ci pide solo missing_fields=[full_name]; prepare-shipping usa ask_full_name.
Con destino+nombre completo (otros departamentos) o ubicación (Santa Cruz), transferir
y detener IA, sin nuevas preguntas ni resumen largo.

## Detector de anuncios

POST /fosters/ads/resolve conserva credenciales y cuerpo {"ad_id":"ID_REAL"}.
Nombre del anuncio o campaña debe identificar HENLEY, POLO, SHORTS/BERMUDAS o PANTALÓN/PANTALONES.
Resuelve product=shorts sin listas manuales de IDs. Marcadores de distintos productos
son ambiguos: no adivinar. No confundir detección con envío de apertura. Ver
FOSTERS-ADS-DETECTOR.md.

## Verificación de la integración real

- Primer ingreso de precio para cada producto: presentación, todas sus fotos,
  tabla propia cuando corresponde (camisas y pantalón) y pregunta final. No apertura de tres palabras.
- Shorts Crema y Beige deben enviar fotos distintas; S válido; fotos explícitas
  se pueden reenviar sin repetir presentación.
- “S crema y beige” → ciudad; La Paz + solo CI → nombre completo;
  nombre y apellido sin CI → transferir y callarse. Santa Cruz → ubicación.
- Consulta de color/material/precio después de apertura → breve respuesta y pregunta
  del siguiente dato. Sin stock, formulario ni preguntas tras la transferencia.
- “Quiero tres shorts” → precio normal; no promoción. Descuento solicitado para
  shorts → sin tabla de camisas ni upsell antiguo.
- API devuelve planes y sus pruebas no prueban entrega en WhatsApp. Confirmar
  recepción real y continuidad de IA en contacto propio de prueba.

## V19 compacta

El texto maestro se redujo desde 14.840 caracteres para dejar margen a adjuntos.
Conservar fotos Henley/shorts; en Polo mantener solo las cuatro autorizadas al
reemplazar el texto. No pegar este documento técnico en el prompt. La apertura shorts usa
el mensaje exacto proporcionado, con la pregunta después de sus siete fotos.
Las rutas de habilidades se mantienen; actualizar solo las opciones de color Polo
si el panel conserva listas fijas. No alterar colores de Henley/shorts.

## Polo V19: solo cuatro colores

Colores únicos: Negro, Beige, Blanco, Azul marino. Precio 280 Bs y tallas M/L/XL
sin cambios. Catálogo/feed y preparación de pedido rechazan Celeste, Gris y sus
alias Plomo/Gris claro para Polo. Apertura: cuatro fotos + tabla original = cinco
medios requeridos. Quitar Celeste y Gris de los bloques multimedia, textos fijos,
respuestas rápidas y condiciones de Polo; no quitarlos de otros productos.
En el panel, reemplazar instrucciones y refrescar base V12 sin cargar versiones viejas.

Azul, navy y azul marino se normalizan a Azul marino SOLO en Polo. La misma foto
conserva attachment_key=polo_azul y los IDs de variantes polo-azul-m/l/xl, para no
romper vínculos previos. Los campos de Color pasan a mostrar Azul marino.
El feed publica 12 variantes Polo; Henley conserva 15 y shorts 28. La API no elimina
por sí sola imágenes cargadas en Botcake ni variantes antiguas ya importadas en POS:
si se usa ese catálogo remoto, actualizar la sincronización y desactivar solo las
variantes Polo Celeste/Gris antiguas. No modificar inventario de otros productos.

## Pantalón V19 — instalación nueva

product=pantalon; precio 300 Bs; material lino y algodón. Colores: Beige, Blanco,
Azul marino, Bordó, Celeste, Verde claro. M/L/XL según tabla nueva; 18 variantes
nuevas en /products. No hay talla S ni color Negro/Ocre/Crema propios del pantalón.

Agregar pantalon a fosters_producto, propuestas del detector, filtros del flujo y
listas/enums de product en habilidades. No alterar el producto de una compra ya
iniciada ni sobrescribir una elección explícita. Detector admite nombres de anuncio
PANTALÓN/PANTALONES y conserva el ad_id real, sin listas manuales.

Vincular seis fotos NUEVAS a pantalon_beige, pantalon_blanco, pantalon_azul_marino,
pantalon_bordo, pantalon_celeste, pantalon_verde_claro. Vincular la imagen de guía
adjunta a pantalon_size_chart. Son claves lógicas, no IDs o URLs. La API devuelve
filename=null/binding_required=true hasta que el panel tenga los adjuntos reales.
Primera entrada comercial → texto de apertura, seis fotos, guía propia y pregunta.
Plan: required_media_count=7, send_size_chart=true. Nunca usar tabla de camisas o
shorts ni marcar apertura por enviar texto o detectar anuncio. IA vuelve al terminar
solo si no hay transferencia humana activa.

Medidas en cm, alto/bota/cintura: M100/21/52; L102,5/22/54; XL104/23/56. No hay regla
validada por altura/peso ni equivalencias de short. No doblar cintura ni inferir
contorno corporal; la guía no especifica método/estado del elástico. /recommend-size
con product=pantalon devuelve estas medidas y solo toma usual_size=M/L/XL como
referencia elegida; recommended_size=null si no consta. No pedir altura/peso por
rutina para pantalón ni inventar una recomendación de la fórmula de Henley.

GET /fosters/discount con product=pantalon conserva 300 por unidad; sin promociones
nuevas ni tabla de descuentos de camisas. POST /prepare-order, /decide-next-action,
/fosters/payment-summary y /catalog aceptan pantalon. Mantener parámetros reales,
nombre completo nacional/CI opcional, cierre y privacidad actuales. Web/upsell siguen
inactivos. Estos archivos requieren aplicación manual en Botcake/Drive: Git actualiza
backend y fuentes del repositorio, no los bloques del panel ni la entrega WhatsApp.
