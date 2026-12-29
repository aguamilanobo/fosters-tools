"""Read-only discovery of dispatch tag additions from Pancake's documented Inbox API.

Returns identifiers and timestamps only. Does not fetch transcripts, mutate a
conversation, approve an order, or enqueue anything from a provider snapshot.
"""
from datetime import datetime, timezone, timedelta
import json
import math
import re
import ssl
from threading import Lock, local
from time import sleep
import urllib.error
import urllib.parse
import urllib.request

LABEL = "Prep. despacho"
LABELS = ("prep. despacho", "preparar despacho")
FIELDS = "id,type,page_id,updated_at,tags{id,is_deactive},tag_histories{inserted_at,conversation_id,payload{action,tag{id}}}"
PAGE = re.compile(r"[a-zA-Z0-9_-]{1,96}\Z")
CONVERSATION = re.compile(r"[a-zA-Z0-9_.:-]{1,192}\Z")
MAX_BYTES = 1024 * 1024


class SourceUnavailable(Exception):
    """No upstream payload, URL or secret in this error."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Polling creates many short-lived inbox objects, including empty print claims.
# urllib's default opener owns a full TLS trust store and contains reference
# cycles. Create neither on an empty claim; share the immutable TLS context
# and keep one opener per worker thread for actual requests.
_context_lock = Lock()
_tls_context = None
_http_worker = local()


def _worker_opener():
    global _tls_context
    opener = getattr(_http_worker, "opener", None)
    if opener is None:
        with _context_lock:
            if _tls_context is None:
                ctx = ssl.create_default_context()
                ctx.set_alpn_protocols(["http/1.1"])
                if ctx.post_handshake_auth is not None:
                    ctx.post_handshake_auth = True
                _tls_context = ctx
        opener = urllib.request.build_opener(
            _NoRedirect(), urllib.request.HTTPSHandler(context=_tls_context)
        )
        _http_worker.opener = opener
    return opener


def _object(x):
    return x if isinstance(x, dict) else {}


def _list(x):
    if not isinstance(x, list):
        raise SourceUnavailable("Unexpected Pancake response")
    return x


def _date(value):
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        # Pancake REST documents timezone-less ISO datetimes as UTC.
        if "T" not in value:
            raise ValueError("Missing time")
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except (AttributeError, ValueError, OverflowError):
        pass
    raise SourceUnavailable("Unverified Pancake timestamp")


class PancakeInbox:
    def __init__(self, page, token):
        if not isinstance(page, str) or not PAGE.fullmatch(page):
            raise ValueError("Invalid page identifier")
        if not isinstance(token, str) or not 20 <= len(token) <= 4096 or not token.isascii():
            raise ValueError("Missing page credential")
        self.page = page
        self._token = token

    def _get(self, version, path, **query):
        q = urllib.parse.urlencode(dict(query, page_access_token=self._token))
        url = f"https://pages.fm/api/public_api/v{version}/pages/{self.page}/{path}?{q}"
        try:
            with _worker_opener().open(urllib.request.Request(url, headers={"Accept":"application/json"}), timeout=6) as res:
                b = res.read(MAX_BYTES + 1)
            if len(b) > MAX_BYTES:
                raise SourceUnavailable("Pancake response too large")
            data = _object(json.loads(b))
        except (OSError, ValueError, UnicodeError):
            raise SourceUnavailable("Could not read Pancake") from None
        if data.get("success") is False:
            raise SourceUnavailable("Pancake rejected the read")
        return data

    def resolve_tag(self):
        rows = _list(self._get(1, "tags").get("tags"))
        matches = [r["id"] for r in map(_object, rows)
                   if isinstance(r.get("text"), str) and r["text"].strip().lower() in LABELS
                   and type(r.get("id")) is int and r["id"] >= 0 and r.get("is_deactive") is not True]
        if len(matches) != 1:
            raise SourceUnavailable("Could not resolve a unique dispatch tag")
        return matches[0]

    def find_active_additions(self, *, tag_id, since, until, max_pages=4, only_cid=None, by_label=False):
        if type(tag_id) is not int or tag_id < 0 or not 1 <= max_pages <= 10:
            raise ValueError("Invalid scan configuration")
        if since.tzinfo is None or until.tzinfo is None or not timedelta(0) < until - since <= timedelta(hours=24):
            raise ValueError("A bounded, timezone-aware scan is required")
        marker = None
        out = {}
        for _ in range(max_pages):
            args = dict(tags=str(tag_id), type="INBOX", order_by="updated_at", fields=FIELDS)
            # Dates on this API filter by conversation activity, not tag additions.
            if not by_label:
                args.update(since=math.floor(since.timestamp()), until=math.ceil(until.timestamp()))
            if marker is not None:
                args["last_conversation_id"] = marker
            rows = _list(self._get(2, "conversations", **args).get("conversations"))
            if len(rows) > 60:
                raise SourceUnavailable("Unexpected page size")
            for row in map(_object, rows):
                cid = row.get("id")
                if only_cid is not None and cid != only_cid:
                    continue
                if row.get("page_id") != self.page or row.get("type") != "INBOX":
                    continue
                if not isinstance(cid, str) or not CONVERSATION.fullmatch(cid):
                    raise SourceUnavailable("Unexpected conversation identifier")
                if not any(type(t.get("id")) is int and t["id"] == tag_id and t.get("is_deactive") is not True
                           for t in map(_object, _list(row.get("tags")))):
                    continue
                changes = {}
                for event in map(_object, _list(row.get("tag_histories"))):
                    payload = _object(event.get("payload"))
                    tid = _object(payload.get("tag")).get("id")
                    if type(tid) is not int or tid != tag_id:
                        continue
                    if event.get("conversation_id") != cid:
                        raise SourceUnavailable("Tag history did not match conversation")
                    changes.setdefault(_date(event.get("inserted_at")), set()).add(payload.get("action"))
                if changes:
                    last = max(changes)
                    if since < last <= until and changes[last] == {"add"}:
                        out[cid] = last
            if len(rows) < 60:
                return sorted(out.items())
            nxt = _object(rows[-1]).get("id")
            if not isinstance(nxt, str) or not CONVERSATION.fullmatch(nxt) or nxt == marker:
                raise SourceUnavailable("Pancake pagination did not advance")
            marker = nxt
            if by_label:
                sleep(.25)
        raise SourceUnavailable("Pancake scan incomplete; no checkpoint advanced")

    def draft_for_active_tag(self, cid, *, tag_id, added_at, scan_start, scan_end, previous_dispatch=None):
        """Verify exact current tag evidence before reading the single tagged chat."""
        from dispatch_chat_draft import prepare_draft
        if not isinstance(cid, str) or not CONVERSATION.fullmatch(cid):
            raise ValueError("Invalid conversation identifier")
        if (cid, added_at) not in self.find_active_additions(tag_id=tag_id,since=scan_start,until=scan_end):
            raise SourceUnavailable("No current verified dispatch tag for that conversation")
        floor = max(added_at - timedelta(hours=24), previous_dispatch or added_at - timedelta(hours=24))
        provider_response = self.read_recent_messages(cid, floor=floor)
        return prepare_draft(self.page,cid,added_at,provider_response,previous_dispatch=previous_dispatch)

    def read_recent_messages(self, cid, *, floor=None, max_pages=6):
        """Get the explicitly selected conversation, paginating via current_count when floor is set."""
        if not isinstance(cid, str) or not CONVERSATION.fullmatch(cid):
            raise ValueError("Invalid conversation identifier")
        path = "conversations/" + urllib.parse.quote(cid, safe="") + "/messages"
        first = _object(self._get(1, path))
        if floor is None:
            return first
        who = _object(first.get("conv_from")).get("id")
        first_msgs = first.get("messages")
        if (first.get("success") is not True or first.get("conversation_id") != cid
                or not isinstance(who, str) or not isinstance(first_msgs, list) or len(first_msgs) < 30):
            return first
        if floor.tzinfo is None:
            return first
        combined = []
        seen = set()
        offset = 0
        oldest = None
        batch = first
        for page_idx in range(max(1, min(max_pages, 6))):
            msgs = batch.get("messages")
            if (batch.get("success") is not True or batch.get("conversation_id") != cid
                    or _object(batch.get("conv_from")).get("id") != who
                    or not isinstance(msgs, list) or len(msgs) > 30):
                break
            times = []
            fresh = 0
            for m in msgs:
                row = _object(m)
                if row.get("page_id") != self.page or row.get("conversation_id") != cid:
                    continue
                mid = row.get("id")
                if not isinstance(mid, str) or not mid or mid in seen:
                    continue
                try:
                    times.append(_date(row.get("inserted_at")))
                except SourceUnavailable:
                    pass
                seen.add(mid)
                combined.append(m)
                fresh += 1
            offset += len(msgs)
            if len(msgs) < 30:
                break
            next_oldest = min(times) if times else None
            if next_oldest is not None and next_oldest <= floor:
                break
            if not fresh or (oldest is not None and next_oldest is not None and next_oldest >= oldest):
                break
            oldest = next_oldest
            if page_idx == max(1, min(max_pages, 6)) - 1:
                break
            try:
                batch = _object(self._get(1, path, current_count=str(offset)))
            except SourceUnavailable:
                break
        # Sort newest-first so prepare_draft's monotonicity check holds even when
        # individual paginated slices arrive in ascending order.
        if len(combined) > 1:
            keyed = []
            all_dated = True
            for idx, m in enumerate(combined):
                try:
                    ts = _date(_object(m).get("inserted_at")).timestamp()
                except SourceUnavailable:
                    all_dated = False
                    break
                keyed.append((ts, -idx, m))
            if all_dated:
                keyed.sort(key=lambda item: (item[0], item[1]), reverse=True)
                combined = [item[2] for item in keyed]
        return dict(first, messages=combined)
