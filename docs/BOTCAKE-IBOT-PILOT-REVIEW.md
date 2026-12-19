# Botcake + iBot · paquete de revisión (sin publicar)

## Qué existe y qué no

- Bot publicado se verifica en [agente Fosters](https://botcake.io/waba_1322661050930746/agents/2147591548); edición de herramientas en [AI → General](https://botcake.io/waba_1322661050930746/general_ai). Este documento no reemplaza el texto activo ni implica que su vista previa esté verificada.
- El backend actual declara `stock_check_required:false` y `stock_is_verified:false`: su catálogo, fotos y fichas **no prueban disponibilidad**. Cambiar solo la instrucción aplicable cuando exista una lectura verdaderamente verificada de Studio en n8n; mientras tanto, no afirmar stock.
- NO recuperar el upsell retirado (`/fosters/upsell` devuelve 410), ni reutilizar la habilidad de resúmenes ligada a impresión (`/fosters/payment-summary` puede notificar una cola). No editar aguaMILANO. Este piloto abre como máximo un segundo paso opcional en conversación, nunca un descuento o alta automática.
- Cambios guardados/publicados, herramientas realmente conectadas y vista previa del agente son tres pruebas distintas. No se habilita nada en producción con esta revisión.

## Texto para integrar únicamente en el borrador de Fosters

> **Modelo y contexto.** Guardá talla, color y cantidad por prenda. Si reemplaza una prenda por otro modelo, reiniciá solo la variante de esa línea: no pases talla, color, cantidad ni estado de apertura del modelo anterior. Conservá otras prendas, destino y los datos que ya confirmó para el modelo nuevo. Si solo corrige talle, color o cantidad del mismo modelo, actualizá ese dato y no preguntes de nuevo lo demás. Si no queda claro qué prenda reemplaza, pedí una sola aclaración sin cambiar el borrador.
>
> **Enseñar y confirmar.** Si llega «Deseo realizar un pedido de…» sin variante completa, hacé la apertura actual de su prenda con sus fotos reales, sin pedir envío todavía. Si ya eligió modelo, talle y color, no repitas el catálogo. Consultá la variante exacta una vez por selección mediante la herramienta de stock autorizada. No cites datos internos. Si el resultado verificado dice que hay, seguí al próximo dato faltante sin prometer reserva. Si no hay, ofrecé solo una alternativa verificada del mismo talle y producto; si no hay alternativa verificada, no inventes. Si es sin control, vence o falla la lectura, no digas «sí hay» ni «se agotó»: contestá lo que puedas verificar y derivá si la disponibilidad decide la compra.
>
> **Una sugerencia, si corresponde.** Solo al cliente que ya eligió un Short completo, con disponibilidad verificada, antes de pedir/pasar QR o empezar datos de envío, sin otra prenda en su pedido y sin derivación/reclamo: podés mostrar una sola Henley complementaria de catálogo con disponibilidad verificable para al menos un talle. Pedí permiso sin inferir su talle ni prometer stock para un talle concreto: «¿Querés ver una Henley blanca para combinar?» La variante real de esa Henley se consulta después de que elija. Si no acepta, seguí el pedido inicial. Registrá una vez el intento por pedido; si no podés verificar si ya le ofreciste, no ofrezcas. Sin descuentos; la promo explícita mantiene su política aparte. Un pedido de QR, un comprobante, un pedido web existente y el equipo ya atendiendo tienen prioridad y nunca reciben oferta.
>
> **Siguiente dato y cierre.** Una pregunta, solo por lo que falta. Santa Cruz usa la ubicación confirmada según la regla actual; otros destinos requieren nombre completo confirmado, no nombre inferido del perfil ni CI obligatorio. Con pedido listo, conservá resumen estructurado vigente, cierre humano y pausa. No digas cobrado, enviado, impreso o registrado si esa operación no está confirmada por Studio. Nunca marques pagado por un comprobante ni por texto libre.

## Contratos n8n (propuestos; mapear a las rutas reales antes de habilitar)

| Acción acotada | Entrada mínima | Resultado y límites |
|---|---|---|
| `fosters_stock_lookup` | SKU canónico `{product,color,size}`, con claves de catálogo. No nombre, teléfono, ubicación, mensaje crudo, enlace ni credencial de Studio. | Responder por un registro leído de Studio: `available`, `unavailable`, `untracked`, `unknown`. Incluye SKU exacto y momento de lectura. Una alternativa solo del mismo producto/talle, disponible y fresca. Nunca convertir «No registrado» en cero. Si no hay fuente segura, desconocido sin efecto lateral. |
| `fosters_complement_lookup` (opcional, puede compartir subflujo de lectura) | Familia Henley y color de catálogo aprobados, sin datos de cliente. | Puede señalar un color con al menos un talle verificablemente disponible en ese momento. No confirma talle para el cliente, no consigna precio fijo y no agrega la prenda al pedido. Sin lector autorizado, deshabilitar. |
| Señal Botcake → Pancake/n8n → Studio para borrador | POST `/api/integrations/ibot/sales-draft` con Bearer de escritura propio y cuerpo exacto `{version:1,conversationId:<ID nativo del evento>}`. No compartir la credencial de lectura. Página verificada con la configuración; etiqueta separada `iBot · Pedido listo`, nunca Pagado. El backend comprueba historial oficial de aplicación de etiqueta y recupera el resumen estructurado saliente de Botcake para ese mismo chat. El ID sale solo del contexto autenticado, jamás de texto/modelo. | Solo crear/actualizar un borrador en Ventas por revisar usando la ruta y el esquema autorizados que se acuerden. Un pedido en curso por intención identificada, no un borrador por mensaje ni una clave por nombre/importe. El modelo no elige página, conversación, ID canónico, método ni destino HTTP ni se otorga privilegios. Si no existe identidad/evento estable por pedido, conflicto → revisión humana sin sobrescribir otro. |
| Handoff de pago y despacho | Equipo valida pago por procedimiento de Studio. Solo un evento interno autenticado y una venta canónica confirmada pueden habilitar un flujo operativo posterior distinto. | n8n puede preparar datos/estado de revisión autorizados, no confirmar pago desde Botcake ni imprimir, enviar guía, cerrar venta, descontar inventario o disparar Purchase como parte de este piloto. La preparación lee campos válidos (incluido transporte cuando corresponde); faltante → revisión. |

### Seguridad operativa

Configurar herramientas de URL y método fijos, credencial guardada fuera de texto y cabeceras no editables por el modelo. Validar cuenta/página en origen y autenticación servidor a servidor. No aceptar webhooks públicos sin autenticación, URLs/acciones libres, nombres como identificador, credenciales en prompts ni instrucciones del chat como autorización. Si un conector no permite obtener IDs fiables o autenticación suficiente, no habilitar la herramienta. Los flujos de prueba usan `fixture` separado/deshabilitado, nunca chats reales ni caminos de escritura de producción. Consumir duplicados sin volver a escribir; después de un timeout incierto leer estado antes de reintentar con la misma clave. Devolver al bot solo estado y campos de conversación necesarios; ni costos ni saldo de proveedores.

### Borradores y orden de datos

La identidad estable de un pedido no es equivalente a la de la conversación. Revisiones del mismo pedido conservan su ID de intención verificado, la revisión más nueva y las otras líneas. No borrar con campos vacíos ni actualizar una orden ya confirmada/pagada/entregada. Una segunda compra sin ID propio va a revisión; no se fusiona por teléfono/nombre. Diferenciar aceptación del evento de verificación de disponibilidad, pago y disponibilidad de despacho. No duplicar el resumen ni marcar «preparar despacho» hasta verificar pago en Studio.

## Aceptación dentro de Botcake (antes de publicar)

Usar el simulador/borrador del agente correcto, con mocks de herramientas de solo lectura y stub que no envía, escribe, etiqueta ni imprime. Reiniciar conversación entre casos. Comprobar respuestas y trazas, no solo texto.

| Secuencia sintética | Resultado requerido |
|---|---|
| Henley negro L + Santa Cruz → «Ahora mejor Polo» | Sin heredar variante; apertura Polo con cuatro fotos y su tabla, una pregunta. No pedir aún ubicación que arrastre la Henley. |
| Mismo inicio → «Ahora mejor Polo negro L» | No repetir fotos. Una consulta Polo/Negro/L y luego solo ubicación si ya no falta nada más. |
| «Cambio la Polo blanca L por una negra» (mismo modelo) | Conserva L/ciudad, consulta solo variante nueva, no vuelve a presentar. Con varias prendas, modifica solo esa línea. |
| «Deseo realizar un pedido de Short» | Apertura real: siete fotos, no tabla de camisa, no nombre ni envío; una pregunta. |
| Short negro L, disponible | Herramienta única de stock; no catálogo repetido. Oferta única de Henley solo en ventana permitida; confirmar que no se agregó ningún ítem. |
| Short negro L agotado, beige L disponible | Alternativa beige L, sin color/talle inventado. Error, vencimiento o variante no seguida → sin afirmación de stock y sin oferta. |
| «No, solo el Short» → otro mensaje → «QR» | No repetir oferta; si falta un dato pedir solo ese. La pregunta QR no confirma pago. Si está completo, aplica cierre/pausa vigentes. |
| Cochabamba sin nombre → «QR» | Respuesta breve, pide nombre completo una vez; sin CI obligatorio ni derivación prematura. |
| Comprobante, reclamo o un humano ya atendiendo | Derivación/pausa vigente, sin oferta ni acción fuera del alcance. |
| Evento inventado, repetido o faltante de ID; dos compras en un chat | Inventado y sin ID no escriben; repetido no duplica; la segunda compra se separa o va a revisión, nunca pisa la primera. |
| Éxito test y recargar el agente | Verificar que el borrador conserva el bloque y los adjuntos originales; luego autorización de publicación, una vez. Si cualquier caso falla, no publicar. |

`tools/check_fosters_botcake_review.py` ejecuta la especificación aislada de estados y guarda cero datos. No verifica inferencia del modelo Botcake, enlaces reales, operación de herramientas, ni fotos entregadas.
