"""Fosters regression coverage without external customer messages."""
from fastapi.testclient import TestClient
from main import app
def test_fosters_close():
    client = TestClient(app)
    route = "/decide-next-action"
    post = lambda body: client.post(route,json=body).json()
    base = dict(product="shorts",color="beige",size="M",opening_sent=True)
    assert post(dict(base, message="Quiero comprar, ¿cómo pago?", asks_for_payment=True))["next_action"] == "ask_destination"
    x = post(dict(base, city="Santa Cruz", asks_for_payment=True))
    assert x["next_action"] == "ask_location" and not x["should_handoff"], x
    x = post(dict(base, city="La Paz", asks_for_payment=True, full_name="Ana"))
    assert x["next_action"] == "ask_name_ci" and x["missing_fields"] == ["full_name"], x
    x = post(dict(base, city="La Paz", full_name="Ana Pérez", full_name_confirmed=True, message="Decime querida"))
    assert x["should_handoff"] and x["stop_after_handoff"] and "querida" in x["message"] and x["next_question"] is None, x
    x = post(dict(base, city="Santa Cruz", location_shared=True))
    assert x["should_handoff"] and "querido" not in x["message"] and x["next_question"] is None, x
    x = post(dict(base, city="Santa Cruz", location_shared=True, human_takeover_active=True))
    assert x["next_action"] == "stop_ai" and x["suppress_ai_response"] and not x["should_handoff"] and not x.get("message"), x
    x = post(dict(base, message="¿Tienen página en Shopify?"))
    assert x["next_action"] == "ask_destination", x
    for flag, reason in [("asks_for_human","human_request"), ("has_complaint","complaint"), ("payment_proof_received","payment_proof")]:
        x = post(dict(base, **{flag: True}))
        assert x["should_handoff"] and x["reason"] == reason, x
    x = post(dict(base, web_order=True))
    assert x["reason"] == "web_orders_disabled", x
    for product in ["henley","polo","shorts","pantalon"]:
        x = post(dict(product=product, message="Hola, me podés decir querida."))
        assert x["next_action"] == "send_catalog" and "querida" in x["opening_intro"] and "querida" in x["delivery_steps"][0]["text"], x
        assert x["opening_required"] and x["required_media_count"] > 0, x
    x = post(dict(base, city="Santa Cruz", location_shared=True, message="Decime querida, no querido."))
    assert "querida" in x["message"] and "querido" not in x["message"], x
    x = post(dict(base, city="Santa Cruz", location_shared=True, address_preference="querida", message="No me digas querida"))
    assert x["address_preference"] is None and "querid" not in x["message"], x
    x = client.post("/classify-lead", json=dict(asks_for_payment=True)).json()
    assert x["stage"] == "payment_inquiry" and not x["should_handoff"], x
    x = client.post("/prepare-shipping", json=dict(order_confirmed=True,city="Santa Cruz")).json()
    assert x["next_step"] == "ask_location" and not x["handoff_required"], x

def test_cochabamba_second_turn_requires_actual_delivery_name():
    client = TestClient(app)
    context = dict(product="shorts", color="beige", size="M", opening_sent=True, address_preference="querida")
    initial = client.post("/decide-next-action", json=dict(context, message="Quiero el short beige, talle M.")).json()
    assert initial["next_action"] == "ask_destination"

    second = dict(context, city="Cochabamba", message="Soy de Cochabamba.")
    for false_name in ({}, {"full_name": "Ana Pérez"}, {"full_name": "Soy de Cochabamba.", "full_name_confirmed": True}):
        data = {**second, **false_name}
        decision = client.post("/decide-next-action", json=data).json()
        assert decision["next_action"] == "ask_name_ci"
        assert decision["next_question"] == "¿Me pasás tu nombre completo?"
        assert not decision["should_handoff"] and not decision.get("handoff_after_response")
        shipping = client.post("/prepare-shipping", json={**data, "order_confirmed": True}).json()
        assert shipping["next_step"] == "ask_full_name" and not shipping["handoff_required"]

    third = {**second, "message": "Me llamo Ana María Pérez.", "full_name": "Ana María Pérez", "full_name_confirmed": True}
    decision = client.post("/decide-next-action", json=third).json()
    assert decision["should_handoff"] and decision["stop_after_handoff"]
    assert decision["next_question"] is None and "querida" in decision["message"]
    shipping = client.post("/prepare-shipping", json={**third, "order_confirmed": True}).json()
    assert shipping["handoff_required"]
