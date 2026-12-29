import unittest
from datetime import datetime, timezone
from dispatch_chat_draft import prepare_draft

class TestChatDraft(unittest.TestCase):
    page="waba_demo"
    cid="owned-test-chat"
    stamp=datetime(2026,12,9,18,30,tzinfo=timezone.utc)

    def payload(self, messages):
        return dict(success=True,conversation_id=self.cid,conv_from={"id":"customer"},messages=[
            dict(id=f"msg-{i}",inserted_at=f"2026-12-09T18:{minute:02}:00Z",type="INBOX",
                 page_id=self.page,conversation_id=self.cid,original_message=text,
                 **{"from":{"id":"customer"} if author=="customer" else {"id":"store","uid":"staff"} })
            for i,(minute,author,text) in reversed(list(enumerate(messages)))])

    def test_split_and_correction_always_review(self):
        messages=[(2,"staff","¿Qué talle y color querés de la Henley?"),(3,"customer","Quiero negra en L"),
                  (4,"customer","Cochabamba"),(5,"staff","¿Nombre completo?"),
                  (6,"customer","Ana Persona Ficticia"),(7,"customer","Sucursal: Agencia Centro"),
                  (8,"customer","Mejor XL"),(31,"customer","Mejor M")]
        first=prepare_draft(self.page,self.cid,self.stamp,self.payload(messages))
        second=prepare_draft(self.page,self.cid,self.stamp,self.payload(messages))
        self.assertEqual(first,second)
        self.assertEqual(first["status"],"review")
        self.assertEqual(first["fields"]["pedido"],"1 × Henley negro XL")
        self.assertEqual(first["fields"]["nombre"],"Ana Persona Ficticia")
        self.assertEqual(first["fields"]["departamento"],"Cochabamba")
        self.assertEqual(first["fields"]["sucursal"],"Agencia Centro")

    def test_does_not_pull_previous_dispatch_into_new_card(self):
        previous=self.stamp.replace(minute=9)
        p=self.payload([(3,"customer","Quiero una Henley negra en L"),(4,"customer","Cochabamba"),
                        (6,"customer","Me llamo Ana Persona Ficticia"),
                        (10,"customer","Quiero un polo negro en XL"),(11,"customer","La Paz")])
        d=prepare_draft(self.page,self.cid,self.stamp,p,previous_dispatch=previous)
        self.assertIn("Polo",d["fields"]["pedido"])
        self.assertEqual(d["fields"]["nombre"],"")

    def test_split_explicit_variant_city_and_unlabeled_name(self):
        p=self.payload([(3,"customer","Polo negro talla L"),(4,"customer","Cochabamba"),
                        (6,"customer","Mateo prueba")])
        fields=prepare_draft(self.page,self.cid,self.stamp,p)["fields"]
        self.assertEqual(fields["pedido"],"1 × Polo negro L")
        self.assertEqual(fields["nombre"],"Mateo prueba")
        self.assertEqual(fields["departamento"],"Cochabamba")
        p["messages"].reverse() # live WhatsApp API delivered oldest first
        self.assertEqual(prepare_draft(self.page,self.cid,self.stamp,p)["fields"], fields)
        p["messages"][2]["original_message"]="La Paz"
        self.assertEqual(prepare_draft(self.page,self.cid,self.stamp,p)["fields"]["nombre"],"")
        p["messages"][0], p["messages"][1] = p["messages"][1], p["messages"][0]
        self.assertFalse(any(prepare_draft(self.page,self.cid,self.stamp,p)["fields"].values()))

    def test_ambiguous_admission_is_blank_review(self):
        p=self.payload([(3,"customer","Quiero una Henley negra en L"),(4,"staff","Perfecto"),
                        (6,"customer","Quiero un polo negro en XL")])
        d=prepare_draft(self.page,self.cid,self.stamp,p)
        self.assertEqual(d["status"],"review")
        self.assertFalse(any(d["fields"].values()))

    def test_shopify_checkout_multiple_variants_and_split_carrier(self):
        content = ("Hola Fosters, quiero hacer mi pedido. Pedido #777:\n"
                   "1 Henley - celeste talle L\n1 Henley - beige talle L\n1 Henley - azul marino talle L\n"
                   "Subtotal: 900 Bs\nEnvío Beni: 30 Bs\nNombre: Ana Persona Ficticia\n"
                   "Celular: +591 70000000\nDepartamento: Beni\nRetirar en:")
        fields=prepare_draft(self.page,self.cid,self.stamp,self.payload([
            (3,"customer",content),(8,"staff","Por transporte Copacabana")]))["fields"]
        self.assertEqual(fields["nombre"],"Ana Persona Ficticia")
        self.assertEqual(fields["departamento"],"Beni")
        self.assertEqual(fields["sucursal"],"Copacabana")
        self.assertEqual(fields["telefono"],"+59170000000")
        self.assertEqual(fields["pedido"],"1 × Henley celeste L / 1 × Henley beige L / 1 × Henley azul marino L")

    def test_manual_recap_two_shorts_and_names_on_separate_lines(self):
        p=self.payload([(3,"customer","Me interesa el short en beige, XL"),
                        (4,"staff","Perfecto, 1 Short beige XL y 1 Short negro XL, ¿de qué ciudad sos?"),
                        (5,"customer","Soy de Cochabamba. El precio es por los dos"),
                        (6,"customer","Por los dos"),
                        (7,"staff","Pasame tu nombre completo"),
                        (8,"customer","Nombre\nAna Persona Ficticia\nCI: 1234567"),
                        (9,"staff","Va por El Dorado")])
        f=prepare_draft(self.page,self.cid,self.stamp,p)["fields"]
        self.assertEqual(f["pedido"],"1 × Short beige XL / 1 × Short negro XL")
        self.assertEqual(f["nombre"],"Ana Persona Ficticia")
        self.assertEqual(f["departamento"],"Cochabamba")
        self.assertEqual(f["sucursal"],"El Dorado")
        self.assertEqual(f["ci"],"1234567")

    def test_never_autofills_canceled_checkout(self):
        p=self.payload([(3,"customer","Quiero hacer mi pedido:\n1 Polo - negro talle L\nNombre: Ana Persona Ficticia\nDepartamento: La Paz"),
                        (5,"customer","Por favor, no me lo mandes")])
        self.assertFalse(any(prepare_draft(self.page,self.cid,self.stamp,p)["fields"].values()))


    def test_staff_summary_multiline_and_whatsapp_profile(self):
        self.page="waba_12345"
        payload=self.payload([
            (3,"customer","Quiero un polo negro en L"),
            (7,"staff","Resumen de despacho\nNombre completo: Ana Persona Ficticia\nPedido: Polo negro\nTalla: M\nEnvío: Cochabamba - Copacabana"),
        ])
        payload["conv_from"]={"id":"wa_59170000000"}
        payload["conv_customers"]=[{"fb_id":"wa_59170000000"}]
        for row in payload["messages"]:
            # Simulate the Business App echo: identical page sender, no operator UID.
            row["from"]={"id":"wa_59170000000"} if row["from"]["id"]=="customer" else {"id":"12345"}
        fields=prepare_draft(self.page,self.cid,self.stamp,payload)["fields"]
        self.assertEqual(fields["nombre"],"Ana Persona Ficticia")
        self.assertEqual(fields["pedido"],"1 × Polo negro M")
        self.assertEqual(fields["departamento"],"Cochabamba")
        self.assertEqual(fields["sucursal"],"Copacabana")
        self.assertEqual(fields["telefono"],"+59170000000")

    def test_pancake_recap_on_one_line_and_explicit_delivery_phone_wins(self):
        self.page="waba_12345"
        payload=self.payload([
            (5,"staff","Nombre: Ana Persona Ficticia, Pedido: 2 Polo azul marino XL, Ciudad: La Paz, Sucursal: Agencia Centro, Teléfono: 71000000")
        ])
        payload["conv_from"]={"id":"wa_59170000000"}
        payload["conv_customers"]=[{"fb_id":"wa_59170000000"}]
        fields=prepare_draft(self.page,self.cid,self.stamp,payload)["fields"]
        self.assertEqual(fields["pedido"],"2 × Polo azul marino XL")
        self.assertEqual(fields["telefono"],"71000000")
        self.assertEqual(fields["sucursal"],"Agencia Centro")

    def test_staff_summary_is_not_used_after_customer_change(self):
        p=self.payload([
            (5,"staff","Nombre: Ana Persona Ficticia\nPedido: Polo negro talle L\nDepartamento: Beni"),
            (7,"customer","Mejor quiero una Henley azul en XL")
        ])
        f=prepare_draft(self.page,self.cid,self.stamp,p)["fields"]
        self.assertNotIn("Polo",f["pedido"])
        self.assertEqual(f["nombre"],"")

    def test_camisa_manga_larga_extracted_and_paginated_messages_allowed(self):
        filler = [(1, "customer", f"consulta {i}") for i in range(36)]
        recap = [(25, "staff", "Nombre: Carlos Prueba\nPedido: 1 Camisa manga larga azul marino L\nDepartamento: Santa Cruz\nSucursal: Yango")]
        p = self.payload(filler + recap)
        # Assign distinct descending timestamps to satisfy strict monotonic ordering check
        for idx, m in enumerate(p["messages"]):
            m["inserted_at"] = f"2026-12-09T18:{59-idx:02}:00Z" if idx < 30 else f"2026-12-09T17:{89-idx:02}:00Z"
        p["messages"][0]["original_message"] = "Nombre: Carlos Prueba\nPedido: 1 Camisa manga larga azul marino L\nDepartamento: Santa Cruz\nSucursal: Yango"
        # Wait: ensure recap is at minute 18:20 before stamp 18:30
        base_stamp = datetime(2026, 12, 9, 19, 30, tzinfo=timezone.utc)
        d = prepare_draft(self.page, self.cid, base_stamp, p)
        self.assertEqual(d["fields"]["nombre"], "Carlos Prueba")
        self.assertEqual(d["fields"]["pedido"], "1 × Camisa manga larga azul marino L")
        self.assertEqual(d["fields"]["departamento"], "Santa Cruz de la Sierra")

    def test_do_not_derive_phone_from_unlinked_or_hidden_identifier(self):
        from dispatch_extraction import whatsapp_profile_phone
        for p in (
            {"conv_from":{"id":"wa_59170000000"},"conv_customers":[],"conv_phone_numbers":["71000000"]},
            {"conv_from":{"id":"wa_lid_123456789"},"conv_customers":[{"fb_id":"wa_lid_123456789"}]},
            {"conv_from":{"id":"59170000000"},"conv_customers":[{"fb_id":"59170000000"}]},
        ):
            self.assertEqual(whatsapp_profile_phone("waba_12345",p),"")


    def test_short_three_line_shipping_message(self):
        p=self.payload([(3,"customer","Ana Persona Ficticia\n70001234\nCochabamba")])
        f=prepare_draft(self.page,self.cid,self.stamp,p)["fields"]
        self.assertEqual((f["nombre"],f["telefono"],f["departamento"]),("Ana Persona Ficticia","70001234","Cochabamba"))
        self.assertEqual((f["pedido"],f["sucursal"]),("",""))

    def test_inline_labeled_shipping_message(self):
        p=self.payload([(3,"customer","Nombre: Ana Persona Ficticia Teléfono: 70001234 Departamento: Sucre")])
        f=prepare_draft(self.page,self.cid,self.stamp,p)["fields"]
        self.assertEqual((f["nombre"],f["telefono"],f["departamento"]),("Ana Persona Ficticia","70001234","Chuquisaca"))

    def test_checkout_customer_correction_and_reply_to_carrier_proposal(self):
        base="Hola Fosters, quiero hacer este pedido (pedido #1000):\n3 Henley Fosters Celeste · talle XL\nSubtotal: 900 Bs\nNombre: Ana Persona Ficticia\nCelular: +591 70001234\nDepartamento: La Paz\nRetira en: La Paz"
        p=self.payload([(3,"customer",base),(5,"customer","No hubo un error la talla es L"),
                        (6,"staff","Perfecto serían 3 Henleys L celeste entonces?"),
                        (7,"customer","Te juro que no se que pasó eran tres L uno celeste uno blanco y uno azul"),
                        (9,"staff","Te parece si te enviamos por El Dorado?"),(10,"staff","A La Paz"),
                        (11,"customer","Si perfecto a la zona sur por favor 🙏🏻")])
        f=prepare_draft(self.page,self.cid,self.stamp,p)["fields"]
        self.assertEqual(f["pedido"],"1 × Henley celeste L / 1 × Henley blanco L / 1 × Henley azul L")
        self.assertEqual(f["sucursal"],"Zona Sur · Transporte: El Dorado")
        self.assertEqual(f["departamento"],"La Paz")

    def test_checkout_correction_never_falls_back_to_stale_order(self):
        p=self.payload([(3,"customer","Quiero hacer mi pedido:\n3 Henley celeste talle XL\nNombre: Ana Persona Ficticia\nDepartamento: La Paz"),
                        (5,"customer","No hubo un error la talla es L"),(6,"staff","Podemos enviar por El Dorado?")])
        f=prepare_draft(self.page,self.cid,self.stamp,p)["fields"]
        self.assertEqual(f["pedido"],"")
        self.assertEqual(f["sucursal"],"")

    def test_staff_can_provide_another_carrier_with_separate_branch(self):
        p=self.payload([(3,"staff","Nombre: Ana Persona Ficticia\nPedido: 1 Polo negro talle L\nDepartamento: Potosí\nSucursal: Terminal Sur\nTransporte: Trans Tupiza")])
        f=prepare_draft(self.page,self.cid,self.stamp,p)["fields"]
        self.assertEqual(f["sucursal"],"Terminal Sur · Transporte: Trans Tupiza")

    def test_henley_vs_camisa_manga_larga_and_shorts_de_bano(self):
        p = self.payload([
            (3, "staff", "Nombre: Valeria Paredes\nDepartamento: Santa Cruz\nTeléfono: 70012345\nPedido: 1 henley blanco M / 1 camisa manga larga crema L / 1 short de baño verde oliva M / 1 malla roja XL / 1 short arena L"),
        ])
        f = prepare_draft(self.page, self.cid, self.stamp, p)["fields"]
        self.assertIn("1 × Henley blanco M", f["pedido"])
        self.assertIn("1 × Camisa manga larga crema L", f["pedido"])
        self.assertIn("1 × Shorts de baño verde oliva M", f["pedido"])
        self.assertIn("1 × Shorts de baño rojo XL", f["pedido"])
        self.assertIn("1 × Short arena L", f["pedido"])

    def test_botcake_v20_pipe_recap_and_transport_branch_combined(self):
        v20 = (
            "RESUMEN DE PEDIDO\n"
            "Nombre completo: Mateo Ramírez\n"
            "Departamento: Cochabamba\n"
            "Ciudad: Cochabamba\n"
            "Transporte: Flota Bolívar\n"
            "Sucursal: Terminal central\n"
            "Pedido:\n"
            "- 1 × Polo | Negro | L — Bs 280\n"
            "- 1 × Shorts de baño | Verde Oliva | M — Bs 280\n"
            "Total: Bs 560\n"
            "Pago: pendiente de verificación"
        )
        p = self.payload([(3, "staff", v20)])
        p["messages"][0]["from"] = {"id": self.page, "is_automated": True, "ai_generated": True}
        f = prepare_draft(self.page, self.cid, self.stamp, p)["fields"]
        self.assertEqual(f["nombre"], "Mateo Ramírez")
        self.assertEqual(f["departamento"], "Cochabamba")
        self.assertEqual(f["sucursal"], "Terminal central · Transporte: Flota Bolívar")
        self.assertEqual(f["pedido"], "1 × Polo negro L / 1 × Shorts de baño verde oliva M")

    def test_summarize_window_supports_swim_shorts_and_active_colors(self):
        from dispatch_summary import summarize_window
        res = summarize_window(
            [
                {"role": "customer", "text": "Quiero 1 short de baño marfil L"},
                {"role": "customer", "text": "Cochabamba"},
                {"role": "staff", "text": "¿Nombre completo?"},
                {"role": "customer", "text": "Lucas Mendoza"},
                {"role": "customer", "text": "Sucursal: Terminal central"},
            ],
            verified_window=True,
            verified_phone="+59170012345",
        )
        self.assertEqual(res["status"], "ready")
        self.assertEqual(res["fields"]["pedido"], "1 × Shorts de baño marfil L")
        res2 = summarize_window(
            [
                {"role": "customer", "text": "Quiero 1 polo azul L"},
                {"role": "customer", "text": "La Paz"},
                {"role": "staff", "text": "¿Nombre completo?"},
                {"role": "customer", "text": "Andrea Rojas"},
                {"role": "customer", "text": "Sucursal: Zona Sur"},
            ],
            verified_window=True,
            verified_phone="+59170012345",
        )
        self.assertEqual(res2["status"], "ready")
        self.assertEqual(res2["fields"]["pedido"], "1 × Polo azul L")
