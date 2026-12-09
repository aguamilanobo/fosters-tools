"""Read-only Fosters complement recommendations for Botcake."""
import hmac
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from fosters_products import PRODUCTS

_COMPLEMENTS = {
    "polo": ("shorts", "¿Querés ver un short para combinar?"),
    "henley": ("pantalon", "¿Querés ver un pantalón de lino para combinar?"),
}


class ComplementRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    product: Optional[str] = Field(default=None, max_length=30)
    order_products: Optional[list[str]] = Field(default=None, max_length=12)
    stage: Optional[str] = Field(default=None, max_length=30)
    explicit_interest: Optional[StrictBool] = None
    already_offered: Optional[StrictBool] = None
    rejected: Optional[StrictBool] = None
    delivery_started: Optional[StrictBool] = None
    asks_for_payment: Optional[StrictBool] = None
    human_takeover_active: Optional[StrictBool] = None
    handed_off: Optional[StrictBool] = None


def _no_offer(reason):
    return {"should_offer": False, "reason": reason, "next_action": "continue_closing",
            "complement_product": None, "message_hint": None}


def _recommend(data: ComplementRequest):
    # Accept only positively identified pre-checkout and explicitly checked negatives.
    # Don't log, save or pass on request content or infer attributes from the customer.
    blockers = (
        ("human_takeover_active", data.human_takeover_active),
        ("handed_off", data.handed_off),
        ("delivery_started", data.delivery_started),
        ("payment", data.asks_for_payment),
        ("already_offered", data.already_offered),
        ("rejected", data.rejected),
    )
    for name, flag in blockers:
        if flag is True:
            return _no_offer(name)
    if data.stage != "choosing" or any(flag is not False for _, flag in blockers):
        return _no_offer("not_pre_checkout_or_unknown")
    if data.explicit_interest is not True:
        return _no_offer("explicit_interest_required")
    if (data.product not in PRODUCTS or data.order_products is None
            or any(product not in PRODUCTS for product in data.order_products)):
        return _no_offer("missing_or_unknown_product_context")
    complement = _COMPLEMENTS.get(data.product)
    if not complement or complement[0] not in PRODUCTS:
        return _no_offer("no_relevant_complement")
    product, question = complement
    if product in data.order_products:
        return _no_offer("complement_already_selected")
    return {"should_offer": True, "reason": "explicit_interest", "next_action": "offer_complement",
            "complement_product": product, "message_hint": question}


def make_router(api_token: str):
    router = APIRouter()
    bearer = HTTPBearer(auto_error=False)

    @router.post("/fosters/recommend-complement")
    def recommend_complement(
        data: ComplementRequest,
        credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    ):
        if (not api_token or not credentials or credentials.scheme.lower() != "bearer"
                or not hmac.compare_digest(credentials.credentials.encode("utf-8"), api_token.encode("utf-8"))):
            raise HTTPException(status_code=401, detail="Unauthorized")
        return _recommend(data)

    return router
