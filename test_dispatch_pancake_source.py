from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import Mock
from dispatch_pancake_source import PancakeInbox, SourceUnavailable

class SourceTest(TestCase):
    def setUp(self):
        self.src = PancakeInbox("waba_test", "z"*40)
        self.range = dict(tag_id=10, since=datetime(2026,12,9,18,tzinfo=timezone.utc),
                          until=datetime(2026,12,9,19,tzinfo=timezone.utc))

    @staticmethod
    def row(*events, cid="thread-1", page="waba_test"):
        return dict(id=cid,page_id=page,type="INBOX",tags=[dict(id=10)],tag_histories=[
            dict(conversation_id=cid,inserted_at=f"2026-12-09T{at}:00Z",
                 payload=dict(action=action,tag=dict(id=10))) for at,action in events])

    def test_resolves_exact_tag_only(self):
        self.src._get = Mock(return_value={"tags":[{"id":7,"text":"Ticket"},
                         {"id":10,"text":"Prep. despacho"}]})
        self.assertEqual(self.src.resolve_tag(),10)
        self.src._get.return_value["tags"].append({"id":11,"text":"Prep. despacho"})
        with self.assertRaises(SourceUnavailable):
            self.src.resolve_tag()

    def test_resolves_preparar_despacho_alias(self):
        self.src._get = Mock(return_value={"tags":[{"id":12,"text":"  Preparar despacho  "}]})
        self.assertEqual(self.src.resolve_tag(), 12)
        self.src._get.return_value["tags"].append({"id":13,"text":"Prep. despacho"})
        with self.assertRaises(SourceUnavailable):
            self.src.resolve_tag()

    def test_read_recent_messages_paginates_past_30(self):
        from datetime import timedelta
        base = datetime(2026, 12, 9, 18, 30, tzinfo=timezone.utc)
        def mk_msg(idx):
            return {
                "id": f"m-{idx}",
                "page_id": "waba_test",
                "conversation_id": "thread-1",
                "type": "INBOX",
                "inserted_at": (base - timedelta(minutes=idx)).isoformat(),
                "original_message": f"msg {idx}",
            }
        offsets = []
        def fake_get(version, path, **query):
            off = int(query.get("current_count", "0"))
            offsets.append(off)
            count = 30 if off == 0 else 10
            return {
                "success": True,
                "conversation_id": "thread-1",
                "conv_from": {"id": "wa_59170001234"},
                "messages": [mk_msg(off + i) for i in range(count)],
            }
        self.src._get = Mock(side_effect=fake_get)
        res = self.src.read_recent_messages("thread-1", floor=base - timedelta(hours=2))
        self.assertEqual(offsets, [0, 30])
        self.assertEqual(len(res["messages"]), 40)
        self.assertEqual(res["messages"][39]["id"], "m-39")

    def test_read_recent_messages_sorts_mixed_ascending_pages_descending(self):
        from datetime import timedelta
        from dispatch_chat_draft import prepare_draft
        base = datetime(2026, 12, 9, 18, 30, tzinfo=timezone.utc)
        def mk_msg(idx, text=None):
            return {
                "id": f"m-{idx}",
                "page_id": "waba_test",
                "conversation_id": "thread-1",
                "type": "INBOX",
                "from": {"id": "waba_test"},
                "inserted_at": (base - timedelta(minutes=idx)).isoformat(),
                "original_message": text or f"msg {idx}",
            }
        # First page is indices 29..0 (ascending), second page is 39..30 (ascending).
        p1 = [mk_msg(i) for i in range(29, -1, -1)]
        p2 = [mk_msg(i) for i in range(39, 29, -1)]
        p2[2] = mk_msg(37, "RESUMEN DE PEDIDO\nNombre completo: Carlos Prueba\nDepartamento: Santa Cruz\nSucursal: Yango\nPedido:\n- 1 × Polo | Negro | L")
        def fake_get(version, path, **query):
            off = int(query.get("current_count", "0"))
            return {
                "success": True,
                "conversation_id": "thread-1",
                "conv_from": {"id": "wa_59170001234"},
                "messages": p1 if off == 0 else p2,
            }
        self.src._get = Mock(side_effect=fake_get)
        res = self.src.read_recent_messages("thread-1", floor=base - timedelta(hours=2))
        self.assertEqual(res["messages"][0]["id"], "m-0")
        self.assertEqual(res["messages"][-1]["id"], "m-39")
        draft = prepare_draft("waba_test", "thread-1", base + timedelta(minutes=1), res)
        self.assertEqual(draft["fields"]["nombre"], "Carlos Prueba")
        self.assertEqual(draft["fields"]["pedido"], "1 × Polo negro L")

    def test_no_historical_removed_conflicted_or_unrelated(self):
        self.src._get = Mock(return_value={"conversations":[
            self.row(("17:45","add"),cid="old"), self.row(("18:01","add"),("18:02","remove"),cid="removed"),
            self.row(("18:09","add"),("18:09","remove"),cid="collision"),
            self.row(("18:10","add"),page="wrong",cid="other"),
            self.row(("18:03","add"),("18:04","remove"),("18:10","add"))]})
        self.assertEqual([c for c,_ in self.src.find_active_additions(**self.range)],["thread-1"])
        self.assertNotIn("messages",self.src._get.call_args.kwargs["fields"])
        self.assertNotIn("customer",self.src._get.call_args.kwargs["fields"])

    def test_provider_receives_both_time_bounds(self):
        self.src._get = Mock(return_value={"conversations":[]})
        self.assertEqual(self.src.find_active_additions(**self.range), [])
        args = self.src._get.call_args.kwargs
        self.assertEqual(args["since"], int(self.range["since"].timestamp()))
        self.assertEqual(args["until"], int(self.range["until"].timestamp()))

    def test_incomplete_scan_never_reports_partial_success(self):
        self.src._get = Mock(return_value={"conversations":[self.row(("18:10","add"),cid=str(i))
                                                              for i in range(60)]})
        with self.assertRaises(SourceUnavailable):
            self.src.find_active_additions(max_pages=1, **self.range)

    def test_unverified_tag_does_not_read_chat(self):
        self.src._get = Mock(return_value={"conversations":[self.row(("18:10","add"))]})
        from dispatch_pancake_source import _date
        with self.assertRaises(SourceUnavailable):
            self.src.draft_for_active_tag("unrelated-chat",tag_id=10,added_at=_date("2026-12-09T18:10:00Z"),
              scan_start=self.range["since"],scan_end=self.range["until"])
        self.assertEqual(self.src._get.call_count,1)
        self.assertEqual(self.src._get.call_args.args,(2,"conversations"))
