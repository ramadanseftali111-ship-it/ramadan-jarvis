"""Webhook freshness + replay guard. Runs only AFTER the platform's own HMAC signature has been verified.

Per platform:
- event id: Shopify X-Shopify-Webhook-Id · WooCommerce X-WC-Webhook-Delivery-ID · custom/REST X-Jarvis-Event-Id (signed) · Meta: none
- event time: Shopify X-Shopify-Triggered-At · Meta entry.time / message timestamp (signed body)
  · WooCommerce date_modified_gmt of order/product/customer/coupon payloads (signed body) · custom/REST X-Jarvis-Timestamp (signed)
- too old (> MAX_AGE) or in the future (> FUTURE_SKEW) → refused; missing required id / time → refused.
- already seen event id OR identical body within SEEN_FOR → not processed (atomic: unique key, TTL).
SEEN_FOR is longer than every MAX_AGE, so an event is either refused by its age or caught by the replay store — never both missed.
"""

from datetime import datetime, timedelta, timezone

from pymongo.errors import BulkWriteError

from lib.db import db
from models.core import utcnow

H = 3600
MAX_AGE = {"custom_site": 300, "rest_api": 300, "instagram": 36 * H, "facebook": 36 * H, "whatsapp": 36 * H, "shopify": 48 * H, "woocommerce": 72 * H}
FUTURE_SKEW = 300
SEEN_FOR = timedelta(days=7)
REQUIRE_ID = {"shopify", "woocommerce", "custom_site", "rest_api"}
REQUIRE_TS = {"shopify", "custom_site", "rest_api", "instagram", "facebook", "whatsapp"}
META = {"instagram", "facebook", "whatsapp"}
WC_RESOURCE_TOPICS = ("order", "product", "customer", "coupon")


class Rejected(Exception):
    def __init__(self, msg: str, status: int = 401):
        super().__init__(msg)
        self.status = status


def parse_ts(v) -> datetime | None:
    if v is None or v == "":
        return None
    try:
        s = str(v).strip()
        if s.replace(".", "", 1).isdigit():
            n = float(s)
            return datetime.fromtimestamp(n / 1000 if n > 1e12 else n, tz=timezone.utc)
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError) as exc:
        raise Rejected("Zaman damgası çözümlenemedi", 400) from exc


def _meta_time(data) -> datetime | None:
    raw = []
    for e in data.get("entry", []) if isinstance(data, dict) else []:
        raw.append(e.get("time"))
        for ch in e.get("changes", []) or []:
            v = ch.get("value") or {}
            raw += [m.get("timestamp") for m in (v.get("messages") or []) + (v.get("statuses") or [])]
        raw += [m.get("timestamp") for m in e.get("messaging", []) or []]
    times = [t for t in (parse_ts(r) for r in raw if r) if t]
    return max(times) if times else None


def extract(slug: str, headers, data) -> tuple[str, datetime | None]:
    if slug == "shopify":
        return headers.get("x-shopify-webhook-id") or headers.get("x-shopify-event-id", ""), parse_ts(headers.get("x-shopify-triggered-at"))
    if slug == "woocommerce":
        ts = None
        if isinstance(data, dict) and headers.get("x-wc-webhook-topic", "").split(".")[0] in WC_RESOURCE_TOPICS:
            raw = data.get("date_modified_gmt") or data.get("date_created_gmt")
            ts = parse_ts(raw) if raw else None
        return headers.get("x-wc-webhook-delivery-id", ""), ts
    if slug in META:
        return "", _meta_time(data)
    return headers.get("x-jarvis-event-id", ""), parse_ts(headers.get("x-jarvis-timestamp"))


def check(slug: str, headers, data, body_hash: str) -> list[str]:
    """Raises Rejected for missing/old/future events; returns the replay keys to reserve."""
    ev_id, ts = extract(slug, headers, data)
    if slug in REQUIRE_ID and not ev_id:
        raise Rejected("Olay kimliği başlığı eksik", 400)
    if len(ev_id) > 200:
        raise Rejected("Olay kimliği geçersiz", 400)
    if ts is None and slug in REQUIRE_TS:
        raise Rejected("Olay zaman damgası eksik", 400)
    if ts is not None:
        age = (utcnow() - ts).total_seconds()
        limit = MAX_AGE.get(slug, 300)
        if age > limit:
            raise Rejected(f"Olay süresi geçmiş ({int(age)} sn önce; sınır {limit} sn)")
        if age < -FUTURE_SKEW:
            raise Rejected("Olay zaman damgası gelecekte")
    return [f"{slug}:body:{body_hash}"] + ([f"{slug}:id:{ev_id}"] if ev_id else [])


async def first_delivery(keys: list[str]) -> bool:
    """Atomically reserves every key; False when any of them was already seen (replay / provider retry)."""
    now = utcnow()
    try:
        await db.hub_webhook_seen.insert_many([{"key": k, "seen_at": now, "expires_at": now + SEEN_FOR} for k in keys], ordered=False)
        return True
    except BulkWriteError as exc:
        if any(e.get("code") == 11000 for e in exc.details.get("writeErrors", [])):
            return False
        raise
