import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

import dispatch_prime as prime
from dispatch_chat_draft import prepare_draft
from dispatch_extraction import customer_shipping_block, latest_customer_delivery
from test_dispatch_old_chat import CID, FRESH, NOW, OLD, PAGE, TAG, OldChatDispatch

SHIP="Mateo Ríos\n60000000\nTrinidad Beni\nCi 99999999\n\nEnvíeme por AGUAS NORTE SRL\nDiagonal (al frente) terminal bimodal hay 2 bodegas\n(Lo envía por la bodega más grande)"

def msg(n, role, dt, text):
    sender=PAGE if role=="staff" else "buyer-demo"
    return dict(id=f"m{n}",conversation_id=CID,page_id=PAGE,type="INBOX",original_message=text,inserted_at=dt.isoformat(),**{"from":{"id":sender}})

def payload(*rows):
    return dict(success=True,conversation_id=CID,conv_from={"id":"buyer-demo"},messages=list(rows))

class TestDeliveryBlock(unittest.TestCase):
    def test_precise_customer_shipping_without_item(self):
        f=customer_shipping_block(SHIP)
        self.assertEqual(f["nombre"],"Mateo Ríos")
        self.assertEqual(f["departamento"],"Beni")
        self.assertEqual(f["telefono"],"60000000")
        self.assertEqual(f["ci"],"99999999")
        self.assertIn("AGUAS NORTE SRL",f["sucursal"])
        self.assertIn("bodega más grande",f["sucursal"])
        self.assertNotIn("pedido",f)
    def test_partial_old_shipping_survives_voice_notes_without_guessing_prendas(self):
        d=prepare_draft(PAGE,CID,FRESH,payload(msg(1,"customer",OLD,SHIP),
             msg(2,"customer",OLD+timedelta(minutes=1),"")),allow_older_recap=True)
        self.assertEqual(d["fields"]["nombre"],"Mateo Ríos")
        self.assertEqual(d["fields"]["pedido"],"")
    def test_item_may_be_confirmed_separately(self):
        d=prepare_draft(PAGE,CID,FRESH,payload(msg(1,"customer",OLD,"Quiero 1 polo negro talle L"),
             msg(2,"customer",OLD+timedelta(minutes=2),SHIP)),allow_older_recap=True)
        self.assertIn("Polo negro L",d["fields"]["pedido"])
    def test_ambiguous_items_not_assigned(self):
        d=prepare_draft(PAGE,CID,FRESH,payload(msg(1,"customer",OLD,"Quiero 1 polo negro talle L"),
             msg(2,"customer",OLD+timedelta(minutes=1),"Quiero 1 short verde talle XL"),
             msg(3,"customer",OLD+timedelta(minutes=2),SHIP)),allow_older_recap=True)
        self.assertEqual(d["fields"]["pedido"],"")
    def test_cancel_and_staff_copy_not_treated_as_buyer_input(self):
        a=prepare_draft(PAGE,CID,FRESH,payload(msg(1,"staff",OLD,SHIP)),allow_older_recap=True)
        b=prepare_draft(PAGE,CID,FRESH,payload(msg(1,"customer",OLD,SHIP),
             msg(2,"customer",OLD+timedelta(minutes=1),"Cancelo el pedido")),allow_older_recap=True)
        self.assertFalse(any(a["fields"].values()))
        self.assertFalse(any(b["fields"].values()))
    def test_full_shipping_two_days_before_last_activity_stays_available(self):
        older=OLD-timedelta(days=2)
        p=payload(msg(1,"customer",older,SHIP),msg(2,"customer",OLD,"¿Cuánto es el total?"))
        f=prepare_draft(PAGE,CID,FRESH,p,allow_older_recap=True)["fields"]
        self.assertEqual(f["nombre"],"Mateo Ríos")
        self.assertEqual(f["pedido"],"")

    def test_preceding_address_not_reused_for_a_new_order(self):
        older=OLD-timedelta(days=2)
        p=payload(msg(1,"customer",older,SHIP),msg(2,"customer",OLD,"Quiero 1 polo negro talle L"))
        f=prepare_draft(PAGE,CID,FRESH,p,allow_older_recap=True)["fields"]
        self.assertFalse(any(f.values()))

    def test_pending_v3_review_backfills_same_id_but_never_reopens_printed(self):
        old=OldChatDispatch()
        provider=old.provider()
        meta=old.meta()
        already=old.meta(CID+"printed",FRESH)
        with TemporaryDirectory() as folder:
            f=str(Path(folder)/"isolated.sqlite")
            thread=prime._hash(PAGE,CID); event=prime._hash(PAGE,CID,FRESH.isoformat())
            printed_event=prime._hash(PAGE,CID+"printed",FRESH.isoformat())
            with prime._db(f) as db:
                db.execute("CREATE TABLE IF NOT EXISTS prime_projection_v3(event TEXT PRIMARY KEY)")
                db.execute("INSERT INTO prime VALUES(?,?,?,?,?,?)",("3"*32,thread,event,FRESH.isoformat(),json.dumps({"nombre":"","ci":"","departamento":"","sucursal":"","telefono":"","pedido":""}),"review"))
                db.execute("INSERT INTO prime VALUES(?,?,?,?,?,?)",("4"*32,prime._hash(PAGE,CID+"printed"),printed_event,FRESH.isoformat(),"{}","printed"))
                db.execute("INSERT INTO prime_projection_v3 VALUES(?)",(event,))
                db.commit()
            with patch.object(provider,"resolve_tag",return_value=TAG),patch.object(provider,"_get",return_value={"conversations":[meta,already]}),patch.object(provider,"read_recent_messages",return_value=payload(msg(1,"customer",OLD,SHIP))) as read,patch.object(prime,"_utc",return_value=NOW),patch.object(prime,"_last",None),patch.object(prime,"sleep"):
                rows=prime._feed(f,PAGE,NOW-timedelta(hours=10),provider)["items"]
                self.assertEqual([(r["id"],r["fields"]["nombre"],r["status"]) for r in rows],[("3"*32,"Mateo Ríos","review")])
                read.assert_called_once()
                self.assertEqual(read.call_args.args, (CID,))
                self.assertIn("floor", read.call_args.kwargs)
