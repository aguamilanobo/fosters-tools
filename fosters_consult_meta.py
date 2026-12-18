"""Manual Shopify-consultation Purchase sender. Never called by the web service."""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.request

WINDOW = 7 * 86400
CONTROL_ID = re.compile(r"control:V-[a-zA-Z0-9-]{12,80}")
FBC = re.compile(r"fb\.1\.([0-9]{13})\.[A-Za-z0-9_-]{8,512}")


def prepare(db, order_id, now):
    if not CONTROL_ID.fullmatch(order_id):
        raise ValueError("not_a_control_sale")
    row = db.execute(
        """SELECT o.amount, o.paid_at, o.source, o.meta_event, r.fbc, r.clicked, r.captured
        FROM attribution_order o JOIN attribution_ref r ON r.ref=o.ref WHERE o.order_id=?""",
        (order_id,),
    ).fetchone()
    if not row:
        raise ValueError("no_matched_consultation")
    cents, paid, source, existing_meta, fbc, clicked, captured = row
    if source != "verified_payment_ledger" or existing_meta is not None:
        raise ValueError("purchase_overlap")
    fbc_match = FBC.fullmatch(fbc)
    if not (fbc_match and int(fbc_match[1]) // 1000 == clicked and
            now - WINDOW <= clicked <= paid <= now and paid >= captured - 60 and 0 < cents <= 100000000):
        raise ValueError("invalid_click_or_payment")
    event_id = "fosters-consult-" + hashlib.sha256(order_id.encode()).hexdigest()
    return {
        "event_name": "Purchase",
        "event_time": paid,
        "event_id": event_id,
        "action_source": "chat",
        "user_data": {"fbc": fbc},
        "custom_data": {"currency": "BOB", "value": round(cents / 100, 2)},
    }


def submit(db, order_id, dataset, version, access, verified_no_duplicate, transport=None, now=None):
    if (os.environ.get("FOSTERS_ATTRIBUTION_META_MODE") != "manual" or
            verified_no_duplicate is not True or
            not re.fullmatch(r"[0-9]{10,25}", dataset) or
            not re.fullmatch(r"v[0-9]{1,2}\.0", version) or
            not re.fullmatch(r"[A-Za-z0-9_-]{45,512}", access)):
        raise ValueError("manual_send_not_authorized_or_configured")
    event = prepare(db, order_id, int(time.time()) if now is None else now)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS attribution_meta_send(
          order_id TEXT PRIMARY KEY, event_id TEXT NOT NULL UNIQUE,
          status TEXT NOT NULL
        )""")
        insert = db.execute("INSERT OR IGNORE INTO attribution_meta_send VALUES (?, ?, 'in_flight')",
                            (order_id, event["event_id"]))
        if insert.rowcount == 0:
            return "already_attempted"
    transport = transport or send_to_meta
    status = "uncertain"
    try:
        status = transport(dataset, version, access, event)
        if status not in {"accepted", "rejected", "uncertain"}:
            status = "uncertain"
    except Exception:
        # No raw provider bodies or credentials in logs. An ambiguous attempt is never auto-replayed.
        pass
    with db:
        db.execute("UPDATE attribution_meta_send SET status=? WHERE order_id=?", (status, order_id))
    return status


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def send_to_meta(dataset, version, access, event):
    request = urllib.request.Request(
        f"https://graph.facebook.com/{version}/{dataset}/events",
        data=json.dumps({"data": [event]}).encode(),
        headers={"Authorization": "Bearer " + access, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=8) as response:
            body = json.loads(response.read(32768))
    except urllib.error.HTTPError as exc:
        return "rejected" if exc.code in {400, 401, 403, 404} else "uncertain"
    except (OSError, ValueError):
        return "uncertain"
    return "accepted" if isinstance(body, dict) and body.get("events_received") == 1 else "uncertain"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sale_id")
    p.add_argument("--send", action="store_true")
    p.add_argument("--confirmed-not-sent-via-shopify-or-whatsapp", action="store_true")
    args = p.parse_args()
    db_path = os.getenv("FOSTERS_ATTRIBUTION_DB", "")
    if not os.path.isabs(db_path) or not os.path.isfile(db_path):
        print("ledger_unavailable")
        return 2
    try:
        with sqlite3.connect(db_path, timeout=5) as db:
            if args.send:
                status = submit(db, args.sale_id, os.getenv("FOSTERS_ATTRIBUTION_META_DATASET", ""),
                                os.getenv("META_GRAPH_API_VERSION", ""),
                                os.getenv("FOSTERS_ATTRIBUTION_META_TOKEN", ""),
                                args.confirmed_not_sent_via_shopify_or_whatsapp)
            else:
                prepare(db, args.sale_id, int(time.time()))
                status = "valid_payment_link_no_event_sent"
    except ValueError as exc:
        print(str(exc))
        return 2
    except sqlite3.Error:
        print("ledger_unavailable")
        return 2
    print(status)
    return 0 if status in {"accepted", "valid_payment_link_no_event_sent"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
