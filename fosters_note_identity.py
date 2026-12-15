"""Read-only identity gate for the Fosters note pilot; not mounted as an API.

Expected page is configured on the server. The expected conversation must come
from server-authenticated platform metadata or an explicit operator test
allowlist. Do not pass LLM-extracted IDs as trusted input. Rows must come from
Pancake's authenticated page-scoped Conversations API.
"""
import re

_PAGE = re.compile(r"waba_[0-9]{5,30}\Z")
_CONVERSATION = re.compile(r"[A-Za-z0-9_.:-]{1,192}\Z")
_PROFILE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z",
    re.I,
)


class UnverifiedNoteIdentity(ValueError):
    """Identity cannot be uniquely bound; do not create a note."""


def resolve_profile(*, page, conversation_id, provider_rows):
    """Return the one corroborated page-customer ID, never a global ID or PSID."""
    if not isinstance(page, str) or not _PAGE.fullmatch(page):
        raise UnverifiedNoteIdentity("Expected a configured WhatsApp page")
    if not isinstance(conversation_id, str) or not _CONVERSATION.fullmatch(conversation_id):
        raise UnverifiedNoteIdentity("Expected a server-verified conversation")
    if not isinstance(provider_rows, list) or len(provider_rows) > 60:
        raise UnverifiedNoteIdentity("Unexpected Pancake page shape")
    matches = [row for row in provider_rows if isinstance(row, dict) and row.get("id") == conversation_id]
    if len(matches) != 1:
        raise UnverifiedNoteIdentity("No unique conversation in the scoped result")
    row = matches[0]
    if row.get("page_id") != page or row.get("type") != "INBOX":
        raise UnverifiedNoteIdentity("Expected an inbox conversation on the configured page")
    profile = row.get("page_customer")
    participants = row.get("customers")
    if not isinstance(profile, dict) or not isinstance(participants, list) or len(participants) != 1:
        raise UnverifiedNoteIdentity("Expected one corroborated page customer")
    candidate = profile.get("id")
    participant = participants[0]
    if (not isinstance(candidate, str) or not _PROFILE.fullmatch(candidate)
            or not isinstance(participant, dict) or participant.get("id") != candidate):
        raise UnverifiedNoteIdentity("Profile identities disagree")
    return candidate


# Minimal provider query projection; don't collect messages, names or all fields.
IDENTITY_FIELDS = "id,type,page_id,page_customer{id},customers{id}"
