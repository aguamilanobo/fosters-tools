# Fosters Ventas V20 — Contrato de API para Botcake (29/12/2026)

Fuente única alineada con `BOTCAKE-INSTRUCCIONES.md` V20. Todas las rutas `/fosters/v2/*` son **read-only** (no crean ventas, no descuentan stock, no envían fotos y no confirman pagos).

## Reglas de catálogo y stock (29/12/2026)
- **Con stock propio (`own_stock_tracked: true`):** `polo` (Bs 280), `shorts` (Bs 250), `shorts_de_bano` (Bs 275), `pantalon` (Bs 300).
- **Disponible SIN stock propio (`own_stock_tracked: false`):** `camisa` (Camisa Fosters manga larga con cuello, Bs 300 — confirmar disponibilidad con proveedor antes de cobrar).
- **Pausadas / inactivas hasta enero (sin stock propio):** `henley` y `camisa de lino` (el proveedor se quedó sin stock hasta enero).

## Rutas activas
1. **`GET /fosters/v2/catalog`** (`?product=polo` opcional)
   - Devuelve catálogo activo, colores, talles, `own_stock_tracked`, reglas de envío y lista de productos pausados hasta enero.
2. **`POST /fosters/v2/quote`** (y **`GET /fosters/v2/quote?product=polo&quantity=3&destination=scz_capital`** para un solo producto)
   - Calcula precios publicados, packs por cantidad y combos verificados (`camisa + pantalon = 580`, `mix 4 = 1027`).
   - SCZ capital: envío `0` desde 3 prendas. Interior: envío `25`.
   - `payable_total_bs` siempre `null` hasta confirmar disponibilidad y cierre humano.
3. **`POST /fosters/v2/recommend-size`**
   - Acepta `product`, `height_cm`, `weight_kg`, `chosen_size`. Devuelve medidas reales de referencia (cuando existen) sin prometer calce automático no validado.
4. **`POST /fosters/v2/decide-next-action`**
   - Prioriza `handoff` ante comprobante de pago, reclamo o solicitud humana. Rechaza `henley`/retirados sugiriendo alternativas disponibles.
5. **`POST /fosters/v2/build-order-summary`**
   - Construye el bloque exacto **`RESUMEN DE PEDIDO`** compatible 100% con **Fosters Studio** (`sales-review.mjs` / `parseSummary`) y **Preparar despacho** (`dispatch_extraction.py`).
   - Rechaza productos pausados (`henley`, `camisa de lino brasilera`).
   - Siempre devuelve `payment_verified: false`, `order_created: false`, y `Pago: pendiente de verificación`.

## Notas
- No enviar datos personales a `/catalog`, `/quote` ni `/recommend-size`.
- Los endpoints legacy (`/decide-next-action`, `/prepare-shipping`, etc.) mantienen compatibilidad con la suite de 127+ tests en verde (`python -m unittest discover -s tests -p "test_*.py"`).
