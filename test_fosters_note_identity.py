import unittest
from copy import deepcopy
from fosters_note_identity import resolve_profile, UnverifiedNoteIdentity

PAGE = "waba_10000000"
CHAT = "waba_fixture:conversation"
OWN = "8cba1082-db57-4cd9-8a97-7196519e2fb8"
OTHER = "0e8cddbb-4236-4bcc-a324-8c6a1846e4a2"
ROW = {"id": CHAT, "page_id": PAGE, "type": "INBOX",
       "page_customer": {"id": OWN, "customer_id": OTHER, "psid": "1234567"},
       "customers": [{"id": OWN, "fb_id": "1234567"}]}

class BindTest(unittest.TestCase):
    def resolve(self, rows, page=PAGE, chat=CHAT):
        return resolve_profile(page=page, conversation_id=chat, provider_rows=rows)

    def test_verified(self):
        self.assertEqual(self.resolve([dict(ROW, id="unrelated"), ROW]), OWN)

    def test_other_pages(self):
        with self.assertRaises(UnverifiedNoteIdentity):
            self.resolve([dict(ROW, page_id="waba_20000000")])

    def test_public_comment(self):
        with self.assertRaises(UnverifiedNoteIdentity):
            self.resolve([dict(ROW, type="COMMENT")])

    def test_no_id_guess(self):
        with self.assertRaises(UnverifiedNoteIdentity):
            self.resolve([ROW], chat="https://pages.fm/example")

    def test_conflict(self):
        with self.assertRaises(UnverifiedNoteIdentity):
            self.resolve([dict(ROW, customers=[{"id": OTHER}])])

    def test_global_and_psid_not_substitutes(self):
        for value in (OTHER, "1234567"):
            with self.subTest(value=value), self.assertRaises(UnverifiedNoteIdentity):
                request = deepcopy(ROW)
                request["page_customer"]["id"] = value
                self.resolve([request])

    def test_duplicate_or_missing(self):
        for rows in ([ROW, ROW], [], [dict(ROW, id="unrelated")]):
            with self.subTest(rows=len(rows)), self.assertRaises(UnverifiedNoteIdentity):
                self.resolve(rows)

    def test_multiple_participants(self):
        with self.assertRaises(UnverifiedNoteIdentity):
            self.resolve([dict(ROW, customers=[{"id": OWN}, {"id": OTHER}])])

    def test_missing_crosscheck(self):
        with self.assertRaises(UnverifiedNoteIdentity):
            self.resolve([dict(ROW, page_customer=None)])

if __name__ == "__main__":
    unittest.main()
