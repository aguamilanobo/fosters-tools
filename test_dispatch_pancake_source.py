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

    def test_no_historical_removed_conflicted_or_unrelated(self):
        self.src._get = Mock(return_value={"conversations":[
            self.row(("17:45","add"),cid="old"), self.row(("18:01","add"),("18:02","remove"),cid="removed"),
            self.row(("18:09","add"),("18:09","remove"),cid="collision"),
            self.row(("18:10","add"),page="wrong",cid="other"),
            self.row(("18:03","add"),("18:04","remove"),("18:10","add"))]})
        self.assertEqual([c for c,_ in self.src.find_active_additions(**self.range)],["thread-1"])
        self.assertNotIn("messages",self.src._get.call_args.kwargs["fields"])
        self.assertNotIn("customer",self.src._get.call_args.kwargs["fields"])

    def test_incomplete_scan_never_reports_partial_success(self):
        self.src._get = Mock(return_value={"conversations":[self.row(("18:10","add"),cid=str(i))
                                                              for i in range(60)]})
        with self.assertRaises(SourceUnavailable):
            self.src.find_active_additions(max_pages=1, **self.range)
