# Piloto: conciliación de consultas WhatsApp

Agregar el archivo al borrador actual del Control Comercial, no a una versión
antigua. Mantener el guardado de ventas y el stock sin cambios. Después de un
cobro real, pegar o vincular la referencia exacta del mismo chat en Notas y
confirmar QR y hora. La ruta existente de Control debe validar sesión y rol
antes de llamar al helper fostersWAReconcile_. No exponerlo via doPost público.

La operación de conciliación es independiente de guardar la venta. Si falla se
reintenta con el mismo ID. Solo transmite un ID interno, referencia, importe y
hora; no transmite chats, nombres o teléfonos. No duplica pedidos, stock ni
Meta; tampoco toca Shopify Pago o Klaviyo. Configurar el collector persistente
privado antes de habilitar el piloto. La prueba con Meta requiere confirmar
que no exista señal nativa para esa compra y que el origen sea elegible.
