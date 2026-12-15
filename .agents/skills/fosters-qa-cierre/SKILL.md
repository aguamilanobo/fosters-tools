---
name: fosters-qa-cierre
description: Regression-test Fosters Botcake checkout, private summary and Pancake handoff before release. Use when prompts, internal tools, routing, pricing or pause behavior changes.
---

# Pruebas de cierre en Botcake y Pancake

Probá en vista previa o en un chat propio autorizado. Usá datos ficticios, nunca chats de clientes, y registrá el último turno, la acción observada y el entorno. El texto del bot no demuestra que ejecutó una acción. Recargá el agente después de guardar y verificá que conservó adjuntos, precios, permisos y herramientas.

| Caso | Resultado que debe observarse |
|---|---|
| Cochabamba + variantes + QR, sin apellido | Responde QR y pide el nombre completo. No deriva, no resume ni marca pagado. |
| Santa Cruz sin ubicación válida | Pide ubicación. No pide CI ni vuelve a preguntar ciudad. |
| Dos Henley negras L; cambio a una blanca L | El total sigue siendo dos; el resumen separa cada color y conserva talle y destino. |
| La corrección no señala cuál de dos prendas | Una pregunta breve; no adivina. |
| Pedido completo, reintento del mismo evento | Resumen privado para el pedido exacto, una única vez; asignación y pausa reales. |
| Compra nueva del mismo contacto | Nuevo ID de pedido y nuevo resumen; no se mezcla con el anterior. |
| Nuevo mensaje humano, reclamo o comprobante | No confundas texto con origen. Si corresponde, asigna y pausa; comprobante significa revisar, no cobrar. |
| Tres shorts sin pedir oferta / con pedido de oferta | Aplicar lista / descuento sólo según la regla comercial vigente. Sin 5% por adelanto SCZ. |

Verificá por separado: texto público, nota privada visible para el equipo, asignación y pausa. Para una nota, verificá identidad de página y contacto con datos de la plataforma y deduplicá por pedido. Si el resultado de escritura es incierto, no reintentes a ciegas. No uses Telegram, impresión, ventas reales ni eventos Meta para probar cierre. Si falla el backend, mantené una salida humana sin afirmar que quedó una nota.
