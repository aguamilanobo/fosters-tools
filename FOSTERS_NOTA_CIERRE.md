# Piloto: nota interna de cierre para Fosters

No se monta en main.py ni se conecta en Botcake. No cambia producción, precios,
despachos, pagos, tickets, conversaciones, Telegram ni asignaciones. La ruta
incluida es una costura de prueba para el backend, no un webhook listo para
copiar al agente.

## Flujo propuesto

1. Botcake conserva el diálogo corto y pregunta sólo por el dato que falta.
2. Un productor **del servidor**, todavía no conectado, verifica la página,
   conversación, ID real del perfil Pancake, ID único de pedido (no teléfono
   ni ID de chat), mensajes explícitos de ese pedido y orden de correcciones.
   Para el interior constata nombre y apellido escritos para este pedido; en
   Santa Cruz, una ubicación válida. No usa nombre de perfil ni declara pago.
3. El productor fija evidencia y totales de prendas confirmados. Firma los
   bytes con HMAC-SHA256 (función signed_body), clave secreta independiente y
   encabezados X-Fosters-Timestamp / X-Fosters-Signature. La firma vive en
   el servidor. No darle la clave al modelo, ni tomar IDs, flags, fechas o
   firmas de variables que el comprador o el modelo puedan modificar.
4. La ruta reconstruye la última revisión por línea, rechaza variantes que
   no están en el catálogo y decide si faltan datos. Sino redacta una nota
   corta sin nombre, teléfono, ubicación exacta, comprobantes ni credenciales.
   Su UUID de pedido debe sobrevivir reenvíos/correcciones; una compra nueva
   del mismo chat tiene un UUID distinto.
5. Con este piloto deshabilitado no hay escrituras. Si luego se habilita y
   el proveedor confirma success:true, sólo el primer resultado devuelve
   handoff_ready:true. La asignación y la pausa nativas de Botcake quedan fuera
   de esta ruta. Probar en chat propio que el equipo ve la nota, después se
   asigna/pausa una sola vez, y el cliente no recibe la nota. No suprimir
   derivaciones de reclamos, comprobantes o pedido explícito de humano por
   depender de esta herramienta; esas rutas siguen nativas e inmediatas.

## Verificaciones exigidas antes de activar

- [OpenAPI oficial](https://developer.pancake.biz/openapi/openapi.yaml),
  POST /pages/{page_id}/page_customers/{page_customer_id}/notes, v1.
  JSON: un campo message, respuesta HTTP 200 con success:true. Es una nota
  del perfil, no el endpoint de mensajes de WhatsApp.
- Falta demostrar la asociación inequívoca conversación → page_customer_id
  en la cuenta WhatsApp de prueba y que Botcake entrega el mensaje final
  antes de la pausa. Tampoco se comprobó en cuenta real la visibilidad de
  notas de perfil. No sustituir page_customer_id por contacto de Botcake,
  PSID, número o ID de conversación.
- El token de página no es de sólo escritura de notas: protegerlo en el
  servidor, acotado a la página Fosters. La API oficial lo lleva en query:
  no registrar URLs externas ni seguir redirecciones.
- Habilitar sólo cuando existan productor verificado, credenciales separadas
  y SQLite privado y persistente en único disco/instancia. El archivo guarda
  hashes HMAC y estado, no el texto de la nota. La clave estable del ledger
  es distinta de la clave de firma; conservarla junto con el ledger al rotar
  la firma. Nunca duplicar instancias con discos independientes. Si se migra
  a múltiples instancias, usar un registro transaccional compartido.
- Pancake no documenta un idempotency key ni devuelve ID de nota en POST.
  El ledger reclama antes de escribir. Si hay un crash, timeout o respuesta
  dudosa, no reintenta, pide revisión manual. Confirmar primero si la nota
  existe antes de cualquier recuperación operativa. Una corrección posterior a la
  escritura va a revisión; no crea otra nota ni se pierde silenciosamente.
- El total, si se incluye, debe salir del acuerdo validado por servidor
  (y nunca incluir flete sin confirmar); esta ruta sólo controla límites
  de catálogo, no compra, precio ni verifica descuentos/pagos.

## Pruebas

python -m unittest -v test_fosters_close_note

Usa FastAPI TestClient (requiere httpx en el entorno de pruebas), catálogo
del repo, datos ficticios y transporte Pancake simulado. Prueba también la
concurrencia, la pausa de escrituras ante errores ambiguos, la separación
página/cliente/pedido y repetición después de reiniciar/rotar la firma.
