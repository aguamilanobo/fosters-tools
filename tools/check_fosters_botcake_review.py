#!/usr/bin/env python3
"""Offline acceptance fixtures for the proposed Botcake package, not runtime code.

No provider, networking, secrets, customer data, writes, or inference service is used.
The fixtures assume variant intent was recognized; real Botcake preview remains required.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
from typing import Optional
import unittest


@dataclass(frozen=True)
class Line:
    product: str
    color: Optional[str] = None
    size: Optional[str] = None
    count: Optional[int] = None

    def sku(self):
        return self.product, self.color, self.size


@dataclass(frozen=True)
class Turn:
    lines: tuple
    destination: str
    opened: frozenset = frozenset()

    def correction(self, index, *, product=None, color=None, size=None, count=None):
        # A recognized edit applies to a single explicit line. Unknown target is non-mutating.
        if index is None or index not in range(len(self.lines)):
            return self
        old = self.lines[index]
        new_product = product or old.product
        same = old.product == new_product
        new = Line(new_product,
                   color if color is not None or not same else old.color,
                   size if size is not None or not same else old.size,
                   count if count is not None or not same else old.count)
        return replace(self, lines=self.lines[:index] + (new,) + self.lines[index + 1:])

    def stage(self, index):
        item = self.lines[index]
        if item.color and item.size:
            return "lookup_variant"
        if item.product not in self.opened:
            return {"polo":("opening", 4, True), "shorts":("opening", 7, False),
                    "henley":("opening", 5, True)}.get(item.product, ("opening", None, True))
        return "ask_one_missing_field"


@dataclass(frozen=True)
class StockView:
    sku: tuple
    status: str
    age_seconds: Optional[int]
    verified: bool
    alternatives: tuple = ()


def view_state(line, view):
    if (not view or not view.verified or view.sku != line.sku()
            or not isinstance(view.age_seconds, int) or isinstance(view.age_seconds, bool)
            or not 0 <= view.age_seconds <= 120):
        return "unknown"
    return view.status if view.status in ("available", "unavailable", "untracked") else "unknown"


def next_stock_step(line, view):
    status = view_state(line, view)
    if status == "available":
        return "advance_without_reservation", None
    if status != "unavailable":
        return "no_availability_claim", None
    for candidate in view.alternatives:
        other_product, color, other_size = candidate.sku
        if (other_product == line.product and other_size == line.size and color
                and color != line.color
                and view_state(Line(other_product, color, other_size), candidate) == "available"):
            return "offer_one_checked_alternative", color
    return "report_unavailable_without_inventing_options", None


def complement_allowed(lines, short_view, *, tracked_attempt, qr=False, payment_proof=False,
                       human=False, complaint=False, delivery_started=False, web_order=False,
                       eligible_checked_color=False):
    # tracked_attempt=None means state is uncertain. True means this purchase already saw an offer.
    return (tracked_attempt is False
            and not any((qr, payment_proof, human, complaint, delivery_started, web_order))
            and eligible_checked_color is True
            and len(lines) == 1 and lines[0].product == "shorts"
            and bool(lines[0].color and lines[0].size)
            and view_state(lines[0], short_view) == "available")


def close_fixture(department, *, variant_complete, qr=False, has_location=False,
                  confirmed_full_name=False, proof=False, human=False, complaint=False):
    if proof or human or complaint:
        return "handoff_without_offer_or_side_effects"
    if not variant_complete:
        return "ask_one_missing_variant_field"
    if not department:
        return "ask_destination"
    question = None
    if department == "Santa Cruz" and not has_location:
        question = "¿Me pasás tu ubicación?"
    elif department != "Santa Cruz" and not confirmed_full_name:
        question = "¿Me pasás tu nombre completo?"
    if question:
        return ("Sí, aceptamos QR. " if qr else "") + question
    return "handoff_without_payment_claim"


def draft_signal_fixture(body, *, authenticated, enabled, provider_page_ok, checked_tag_history,
                         recap_matches_same_cid, exact_provider_intent, prior_intent_keys):
    """Checks the boundary; this fixture never calls a server or persists anything."""
    if not (authenticated and enabled and provider_page_ok and checked_tag_history
            and recap_matches_same_cid and exact_provider_intent):
        return "no_write", None
    if (set(body) != {"version", "conversationId"} or type(body["version"]) is not int
            or body["version"] != 1 or not isinstance(body["conversationId"], str)
            or not body["conversationId"].strip()):
        return "no_write", None
    key = sha256(f'{body["conversationId"]}\0{exact_provider_intent}'.encode()).hexdigest()
    return ("existing_intent" if key in prior_intent_keys else "propose_draft_only", key)


class BotcakeReview(unittest.TestCase):
    def setUp(self):
        self.short = Line("shorts", "Negro", "L", 1)
        self.stock = StockView(self.short.sku(), "available", 4, True)

    def test_switch_does_not_carry_stale_size_color_count(self):
        old = Turn((Line("henley", "Negro", "L", 2), self.short), "Santa Cruz", frozenset({"henley"}))
        new = old.correction(0, product="polo")
        self.assertEqual(new.lines, (Line("polo"), self.short))
        self.assertEqual(new.destination, "Santa Cruz")
        self.assertEqual(new.stage(0), ("opening", 4, True))

    def test_explicit_replacement_variant_goes_to_exact_lookup(self):
        old = Turn((Line("henley", "Negro", "L", 2),), "Santa Cruz")
        new = old.correction(0, product="polo", color="Negro", size="L")
        self.assertEqual(new.stage(0), "lookup_variant")
        self.assertEqual(new.lines[0].count, None)

    def test_same_model_color_edit_retains_other_fields(self):
        old = Turn((Line("polo", "Blanco", "L", 2), self.short), "Cochabamba")
        new = old.correction(0, color="Negro")
        self.assertEqual(new.lines, (Line("polo", "Negro", "L", 2), self.short))
        self.assertEqual(old.correction(None, product="polo"), old)

    def test_short_opening_keeps_seven_photos_no_shirt_table(self):
        self.assertEqual(Turn((Line("shorts"),), "").stage(0), ("opening", 7, False))

    def test_stock_distinguishes_unknown_untracked_unavailable(self):
        for other in (
            StockView(self.short.sku(),"available",121,True),
            StockView(self.short.sku(),"unavailable",2,False),
            StockView(self.short.sku(),"untracked",2,True),
            StockView(("shorts","Negro","M"),"available",2,True), None,
        ):
            self.assertEqual(next_stock_step(self.short, other), ("no_availability_claim", None))
        self.assertEqual(next_stock_step(self.short,self.stock), ("advance_without_reservation", None))

    def test_alternative_only_if_recent_verified_same_product_and_size(self):
        bad=(StockView(("henley","Blanco","L"),"available",1,True),
             StockView(("shorts","Blanco","M"),"available",1,True),
             StockView(("shorts","Celeste","L"),"available",160,True))
        out=StockView(self.short.sku(),"unavailable",1,True,bad)
        self.assertEqual(next_stock_step(self.short,out), ("report_unavailable_without_inventing_options",None))
        alt=StockView(("shorts","Beige","L"),"available",5,True)
        self.assertEqual(next_stock_step(self.short,replace(out,alternatives=bad+(alt,))), ("offer_one_checked_alternative","Beige"))

    def test_complement_once_before_checkout_without_adding_line(self):
        lines=(self.short,)
        self.assertTrue(complement_allowed(lines,self.stock,tracked_attempt=False,eligible_checked_color=True))
        self.assertEqual(lines,(self.short,))
        for reason in ("qr","payment_proof","human","complaint","delivery_started","web_order"):
            self.assertFalse(complement_allowed(lines,self.stock,tracked_attempt=False,
                                                eligible_checked_color=True,**{reason:True}))
        for state in (None, True):
            self.assertFalse(complement_allowed(lines,self.stock,tracked_attempt=state,eligible_checked_color=True))
        self.assertFalse(complement_allowed(lines,self.stock,tracked_attempt=False))
        self.assertFalse(complement_allowed((self.short, Line("henley")),self.stock,tracked_attempt=False,eligible_checked_color=True))

    def test_qr_shipping_and_handoff_unchanged(self):
        self.assertEqual(close_fixture("Santa Cruz",variant_complete=True,qr=True),"Sí, aceptamos QR. ¿Me pasás tu ubicación?")
        self.assertEqual(close_fixture("Cochabamba",variant_complete=True,qr=True),"Sí, aceptamos QR. ¿Me pasás tu nombre completo?")
        self.assertEqual(close_fixture("Cochabamba",variant_complete=True,qr=True,confirmed_full_name=True),"handoff_without_payment_claim")
        self.assertEqual(close_fixture(None,variant_complete=False,proof=True),"handoff_without_offer_or_side_effects")

    def test_only_verified_first_party_signal_can_propose_a_draft(self):
        body={"version":1,"conversationId":"synthetic-a"}
        req=dict(authenticated=True,enabled=True,provider_page_ok=True,checked_tag_history=True,
                 recap_matches_same_cid=True,exact_provider_intent="synthetic-order-001",prior_intent_keys=set())
        for k in ("authenticated","enabled","provider_page_ok","checked_tag_history","recap_matches_same_cid","exact_provider_intent"):
            self.assertEqual(draft_signal_fixture(body,**{**req,k:False}),("no_write",None))
        self.assertEqual(draft_signal_fixture({**body,"paid":True},**req),("no_write",None))
        propose,key=draft_signal_fixture(body,**req)
        self.assertEqual(propose,"propose_draft_only")
        self.assertEqual(draft_signal_fixture(body, **{**req,"prior_intent_keys":{key}}),("existing_intent",key))
        second,key2=draft_signal_fixture(body,**{**req,"exact_provider_intent":"synthetic-order-002"})
        self.assertEqual(second,"propose_draft_only")
        self.assertNotEqual(key,key2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
