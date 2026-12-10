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
