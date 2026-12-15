"""One-time, isolated Pancake provider smoke test. Disabled by default."""
import json
import os
import threading
import time
from pathlib import Path
from urllib import parse, request

from dispatch_pancake_source import PancakeInbox, SourceUnavailable, _NoRedirect
from fosters_note_identity import resolve_profile, UnverifiedNoteIdentity

PAGE = "waba_59175253561"
TAG = "QA Nota FST"
PREVIOUS = "PRUEBA INTERNA NOTA FOSTERS — NO REGISTRAR. 1 Henley negra L + 1 Henley blanca L; Bs 600 de prueba; Cochabamba. No es una venta."
NOTE = "PRUEBA INTERNA API FOSTERS - NO REGISTRAR. Ensayo automático de nota privada. 1 Henley negra L + 1 Henley blanca L; Bs 600 de prueba. No es una venta."
FIELDS = "id,type,page_id,page_customer{id,notes{message}},customers{id},tags{id,is_deactive}"


class QaProbeStatus(Exception):
    pass


def _note_count(row, text):
    profile = row.get("page_customer")
    if not isinstance(profile, dict) or not isinstance(profile.get("notes"), list):
        raise QaProbeStatus("profile_notes_not_returned")
    return sum(isinstance(entry, dict) and entry.get("message") == text
               for entry in profile["notes"])


def _fetch_target(inbox, tag_id):
    try:
        result = inbox._get(2, "conversations", tags=str(tag_id), type="INBOX",
                            order_by="updated_at", fields=FIELDS)
    except SourceUnavailable:
        raise QaProbeStatus("conversation_projection_rejected") from None
    rows = result.get("conversations")
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        return None, None
    row = rows[0]
    tags = row.get("tags")
    if not isinstance(tags, list) or not any(
        isinstance(t, dict) and t.get("id") == tag_id and t.get("is_deactive") is not True
        for t in tags
    ):
        return None, None
    if _note_count(row, PREVIOUS) != 1:
        return None, None
    try:
        profile = resolve_profile(page=PAGE, conversation_id=row.get("id"), provider_rows=rows)
    except UnverifiedNoteIdentity:
        if row.get("type") != "INBOX" or row.get("page_id") != PAGE:
            raise QaProbeStatus("conversation_scope_mismatch") from None
        if not isinstance(row.get("customers"), list) or not row["customers"]:
            raise QaProbeStatus("participant_not_returned") from None
        raise QaProbeStatus("participant_profile_mismatch") from None
    return row, profile


def _write_note(profile, token):
    # A validated UUID only; credentials never appear in logs or returned errors.
    address = ("https://pages.fm/api/public_api/v1/pages/" + PAGE
               + "/page_customers/" + parse.quote(profile, safe="") + "/notes?"
               + parse.urlencode({"page_access_token": token}))
    req = request.Request(address, method="POST",
                          data=json.dumps({"message": NOTE}).encode("utf-8"),
                          headers={"Accept": "application/json", "Content-Type": "application/json"})
    try:
        opener = request.build_opener(_NoRedirect())
        with opener.open(req, timeout=5) as response:
            raw = response.read(4097)
            return response.status == 200 and len(raw) <= 4096 and json.loads(raw).get("success") is True
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def run(inbox, write, claim, verified_tag_id=None):
    try:
        if verified_tag_id is not None:
            if type(verified_tag_id) is not int or verified_tag_id < 0:
                return "tag_unavailable"
            ids = [verified_tag_id]
        else:
            try:
                definitions = inbox._get(1, "tags").get("tags")
            except SourceUnavailable:
                return "page_tags_read_rejected"
            if not isinstance(definitions, list):
                return "tag_unavailable"
            ids = [t["id"] for t in definitions if isinstance(t, dict) and t.get("text") == TAG
                   and type(t.get("id")) is int and t["id"] >= 0 and t.get("is_deactive") is not True]
            if len(ids) != 1:
                return "tag_unavailable"
        row, profile = _fetch_target(inbox, ids[0])
        if profile is None:
            return "target_unverified"
        count = _note_count(row, NOTE)
        if count == 1:
            return "note_already_verified"
        if count > 1:
            return "duplicate_requires_review"
        if not claim():
            return "already_attempted_no_retry"
        if not write(profile):
            return "write_uncertain_no_retry"
        after, confirmed = _fetch_target(inbox, ids[0])
        if confirmed != profile or _note_count(after, NOTE) != 1:
            return "readback_unverified_no_retry"
        return "note_written_and_verified"
    except QaProbeStatus as reason:
        return str(reason)
    except (SourceUnavailable, UnverifiedNoteIdentity, AttributeError, OSError, TypeError, ValueError):
        return "provider_or_identity_unverified"


def start_provider_qa():
    """Optional startup background probe. No API endpoint; expires automatically."""
    try:
        deadline = int(os.environ.get("FOSTERS_NOTE_QA_UNTIL", "0"))
    except ValueError:
        return
    if not 0 < deadline - time.time() <= 45 * 60:
        return

    def worker():
        status = "setup_unverified"
        try:
            configured = {os.environ.get("DISPATCH_PANCAKE_PAGE_ID", ""),
                          os.environ.get("FOSTERS_DISPATCH_PAGE", "")}
            if PAGE not in configured:
                print("FOSTERS_NOTE_QA status=wrong_page_configuration", flush=True)
                return
            secret = (os.environ.get("FOSTERS_DISPATCH_PANCAKE_PAGE_TOKEN")
                      or os.environ.get("PANCAKE_API_TOKEN", ""))
            path = Path("/var/data")
            if not path.is_mount():
                print("FOSTERS_NOTE_QA status=persistent_ledger_unavailable", flush=True)
                return
            client = PancakeInbox(PAGE, secret)

            def claim():
                if time.time() >= deadline:
                    return False
                try:
                    fd = os.open(path / ".fosters-note-qa-20261215-v1", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                except FileExistsError:
                    return False
                else:
                    os.close(fd)
                    return True

            # Set only from the operator-verified tool UI. The provider row still
            # needs this exact active tag and the independent manual test note.
            tag_id = int(os.environ["FOSTERS_NOTE_QA_TAG_ID"])
            status = run(client, lambda profile: _write_note(profile, secret), claim, tag_id)
        except Exception:
            status = "setup_unverified"  # Never expose upstream credentials or customer data.
        print("FOSTERS_NOTE_QA status=" + status, flush=True)

    threading.Thread(target=worker, name="fosters-note-provider-qa", daemon=True).start()
