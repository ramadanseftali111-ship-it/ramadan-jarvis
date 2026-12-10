"""Connection engine: API connector (httpx), platform connectors, OAuth 2.0 manager, browser automation worker.

Each live connector exposes test(cfg, sec) and op functions returning data in the same normalised shape as
the other connectors. Secrets arrive decrypted only for the duration of the call and are scrubbed from errors.
LIVE_OPS[platform] is the single source of truth for "real implementation exists".
"""

import asyncio
import base64
import logging
import re
import time
from urllib.parse import urlencode, urljoin, urlparse

import httpx

from lib.hub import netguard as ng
from lib.secrets_box import scrub

logger = logging.getLogger(__name__)
GRAPH = "https://graph.facebook.com/v21.0"
TIMEOUT = httpx.Timeout(20.0, connect=8.0)


class ConnectorError(Exception):
    pass


class NeedsUser(ConnectorError):
    """CAPTCHA / MFA / login wall detected — never bypassed, the user is asked for help."""


# ---------- API connector (SSRF-guarded: vetted + pinned IP, re-validated redirects) ----------
MAX_REDIRECTS = 5


async def _hop(method: str, url: str, headers: dict, secrets=(), **kw) -> httpx.Response:
    """One request, no redirect following, connected to the vetted (pinned) public IP."""
    try:
        t = await ng.resolve_public(url)
    except ng.BlockedURL as exc:
        raise ConnectorError(str(exc)) from exc
    ext = {"sni_hostname": t.host} if t.scheme == "https" else {}
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, trust_env=False) as c:
            return await c.request(method, ng.pinned_url(t), headers={**headers, "Host": ng.host_header(t)}, extensions=ext, **kw)
    except httpx.TimeoutException as exc:
        raise ConnectorError("Zaman aşımı: platform yanıt vermedi") from exc
    except httpx.RequestError as exc:
        raise ConnectorError(scrub(f"Platforma ulaşılamadı ({type(exc).__name__})", *secrets)) from exc


async def call(method: str, url: str, *, secrets: list[str | None] = (), **kw) -> httpx.Response:
    kw.pop("follow_redirects", None)
    headers = dict(kw.pop("headers", None) or {})
    for _n in range(MAX_REDIRECTS + 1):
        res = await _hop(method, url, headers, secrets, **kw)
        if res.is_redirect and res.headers.get("location"):
            url = urljoin(url, res.headers["location"])
            if res.status_code in (301, 302, 303) and method not in ("GET", "HEAD"):
                method = "GET"
                for k in ("json", "data", "content", "files"):
                    kw.pop(k, None)
            continue
        break
    else:
        raise ConnectorError("Çok fazla yönlendirme")
    if res.status_code >= 400:
        known = {401: "Kimlik bilgisi geçersiz veya süresi dolmuş (401)", 403: "Bu işlem için izin yok (403)", 404: "Adres / kaynak bulunamadı (404)", 429: "İstek sınırı aşıldı (429)"}
        body = res.text[:200]
        raise ConnectorError(scrub(known.get(res.status_code, f"Platform hata döndürdü ({res.status_code})") + (f": {body}" if body else ""), *secrets))
    return res


async def guard_browser(page) -> None:
    """Playwright layer 1: requests page.route sees (initial + sub-resources) must target a public address, else aborted.
    page.route does NOT see redirect hops Chromium follows itself nor WebSockets — layer 2 (netguard.GuardProxy, every
    browser launch goes through it) vets and pins every connection Chromium makes."""
    cache: dict[str, bool] = {}

    async def handler(route):
        u = route.request.url
        if not u.startswith(("http://", "https://")):
            return await (route.continue_() if u.startswith(("data:", "blob:")) else route.abort())
        key = urlparse(u).netloc
        if key not in cache:
            try:
                await ng.resolve_public(u)
                cache[key] = True
            except ng.BlockedURL:
                cache[key] = False
        await (route.continue_() if cache[key] else route.abort("blockedbyclient"))

    await page.route("**/*", handler)


def _domain(value: str) -> str:
    v = value.strip().removeprefix("https://").removeprefix("http://").strip("/")
    if not re.fullmatch(r"[a-z0-9][a-z0-9\-]*\.myshopify\.com", v):
        raise ConnectorError("Mağaza adresi 'magazam.myshopify.com' biçiminde olmalı")
    return v


def _https(value: str, label: str = "Adres") -> str:
    v = value.strip().rstrip("/")
    u = urlparse(v)
    if u.scheme not in ("https", "http") or not u.netloc:
        raise ConnectorError(f"{label} http(s):// ile başlayan geçerli bir adres olmalı")
    return v


async def _public(value: str, label: str) -> str:
    url = _https(value, label)
    try:
        await ng.resolve_public(url)
    except ng.BlockedURL as exc:
        raise ConnectorError(str(exc)) from exc
    return url


# ---------- Shopify (Admin REST) ----------
SHOPIFY_V = "2024-10"
_SHOP_STATUS = {"paid": "paid", "pending": "pending", "refunded": "refunded", "partially_refunded": "refunded", "voided": "cancelled", "authorized": "pending"}


def _shop(cfg, sec) -> tuple[str, dict]:
    return f"https://{_domain(cfg.get('shop_domain', ''))}/admin/api/{SHOPIFY_V}", {"X-Shopify-Access-Token": sec.get("access_token", "")}


async def shopify_test(cfg, sec):
    base, h = _shop(cfg, sec)
    shop = (await call("GET", f"{base}/shop.json", headers=h, secrets=[sec.get("access_token")])).json().get("shop", {})
    scopes = []
    try:
        scopes = [s["handle"] for s in (await call("GET", f"https://{_domain(cfg['shop_domain'])}/admin/oauth/access_scopes.json", headers=h)).json().get("access_scopes", [])]
    except ConnectorError:
        pass
    return f"Bağlandı: {shop.get('name', '?')} ({shop.get('currency', '')})", scopes


def _shop_order(o: dict) -> dict:
    cust = o.get("customer") or {}
    addr = o.get("shipping_address") or {}
    status = "cancelled" if o.get("cancelled_at") else ("shipped" if o.get("fulfillment_status") == "fulfilled" else _SHOP_STATUS.get(o.get("financial_status", ""), "pending"))
    return {"id": str(o["id"]), "number": o.get("name", ""), "customer": f"{cust.get('first_name', '')} {cust.get('last_name', '')}".strip() or o.get("email", ""),
            "email": o.get("email", ""), "city": addr.get("city", ""), "address": ", ".join(filter(None, [addr.get("address1"), addr.get("city")])),
            "total": float(o.get("total_price") or 0), "currency": o.get("currency", ""), "status": status, "fulfillment": o.get("fulfillment_status") or "unfulfilled",
            "created_at": o.get("created_at", ""), "items": [{"name": li.get("title", ""), "qty": li.get("quantity", 1)} for li in o.get("line_items", [])]}


async def shopify_orders(cfg, sec, inp):
    base, h = _shop(cfg, sec)
    return [_shop_order(o) for o in (await call("GET", f"{base}/orders.json", params={"status": "any", "limit": 50}, headers=h, secrets=[sec.get("access_token")])).json().get("orders", [])]


async def shopify_products(cfg, sec, inp):
    base, h = _shop(cfg, sec)
    out = []
    for p in (await call("GET", f"{base}/products.json", params={"limit": 50}, headers=h)).json().get("products", []):
        v = (p.get("variants") or [{}])[0]
        out.append({"id": str(p["id"]), "name": p.get("title", ""), "stock": sum(x.get("inventory_quantity") or 0 for x in p.get("variants", [])), "price": float(v.get("price") or 0), "currency": ""})
    return out


async def shopify_customers(cfg, sec, inp):
    base, h = _shop(cfg, sec)
    return [{"id": str(c["id"]), "name": f"{c.get('first_name', '')} {c.get('last_name', '')}".strip(), "email": c.get("email", ""), "orders_count": c.get("orders_count", 0),
             "total_spent": float(c.get("total_spent") or 0)} for c in (await call("GET", f"{base}/customers.json", params={"limit": 50}, headers=h)).json().get("customers", [])]


async def shopify_cancel(cfg, sec, inp):
    base, h = _shop(cfg, sec)
    await call("POST", f"{base}/orders/{inp['order_id']}/cancel.json", headers=h, json={}, secrets=[sec.get("access_token")])
    return {"done": True, "message": f"Sipariş {inp.get('number', inp['order_id'])} Shopify'da iptal edildi"}


# ---------- WooCommerce (REST v3) ----------
_WOO_STATUS = {"pending": "pending", "on-hold": "pending", "processing": "paid", "completed": "delivered", "cancelled": "cancelled", "refunded": "refunded", "failed": "pending"}


def _woo(cfg, sec):
    return f"{_https(cfg.get('site_url', ''), 'Site adresi')}/wp-json/wc/v3", httpx.BasicAuth(sec.get("consumer_key", ""), sec.get("consumer_secret", ""))


async def woo_test(cfg, sec):
    base, auth = _woo(cfg, sec)
    data = (await call("GET", f"{base}/system_status", auth=auth, secrets=[sec.get("consumer_secret")])).json()
    env = data.get("environment", {})
    return f"Bağlandı: WooCommerce {env.get('version', '')} · {env.get('site_url', cfg.get('site_url'))}", ["read_write" if data else "read"]


async def woo_orders(cfg, sec, inp):
    base, auth = _woo(cfg, sec)
    out = []
    for o in (await call("GET", f"{base}/orders", params={"per_page": 50}, auth=auth, secrets=[sec.get("consumer_secret")])).json():
        b, s = o.get("billing", {}), o.get("shipping", {})
        out.append({"id": str(o["id"]), "number": f"#{o.get('number', o['id'])}", "customer": f"{b.get('first_name', '')} {b.get('last_name', '')}".strip(), "email": b.get("email", ""),
                    "city": s.get("city") or b.get("city", ""), "address": ", ".join(filter(None, [s.get("address_1"), s.get("city")])), "total": float(o.get("total") or 0),
                    "currency": o.get("currency", ""), "status": _WOO_STATUS.get(o.get("status", ""), "pending"), "fulfillment": "fulfilled" if o.get("status") == "completed" else "unfulfilled",
                    "created_at": o.get("date_created", ""), "items": [{"name": li.get("name", ""), "qty": li.get("quantity", 1)} for li in o.get("line_items", [])]})
    return out


async def woo_products(cfg, sec, inp):
    base, auth = _woo(cfg, sec)
    return [{"id": str(p["id"]), "name": p.get("name", ""), "stock": p.get("stock_quantity") or 0, "price": float(p.get("price") or 0), "currency": ""}
            for p in (await call("GET", f"{base}/products", params={"per_page": 50}, auth=auth)).json()]


async def woo_customers(cfg, sec, inp):
    base, auth = _woo(cfg, sec)
    return [{"id": str(c["id"]), "name": f"{c.get('first_name', '')} {c.get('last_name', '')}".strip(), "email": c.get("email", ""), "orders_count": c.get("orders_count", 0),
             "total_spent": float(c.get("total_spent") or 0)} for c in (await call("GET", f"{base}/customers", params={"per_page": 50}, auth=auth)).json()]


async def woo_cancel(cfg, sec, inp):
    base, auth = _woo(cfg, sec)
    await call("PUT", f"{base}/orders/{inp['order_id']}", json={"status": "cancelled"}, auth=auth, secrets=[sec.get("consumer_secret")])
    return {"done": True, "message": f"Sipariş {inp.get('number', inp['order_id'])} WooCommerce'te iptal edildi"}


async def woo_refund(cfg, sec, inp):
    base, auth = _woo(cfg, sec)
    await call("POST", f"{base}/orders/{inp['order_id']}/refunds", json={"amount": str(inp["amount"]), "reason": inp.get("reason", "JARVIS onaylı iade")}, auth=auth, secrets=[sec.get("consumer_secret")])
    return {"done": True, "message": f"{inp['amount']} tutarında iade WooCommerce'te oluşturuldu"}


# ---------- Trendyol (seller integration) ----------
def _ty(cfg, sec):
    sid = cfg.get("seller_id", "").strip()
    if not sid.isdigit():
        raise ConnectorError("Satıcı ID sayısal olmalı")
    return f"https://apigw.trendyol.com/integration/order/sellers/{sid}/orders", {"auth": httpx.BasicAuth(sec.get("api_key", ""), sec.get("api_secret", "")), "headers": {"User-Agent": f"{sid} - SelfIntegration"}}


async def trendyol_orders(cfg, sec, inp):
    url, kw = _ty(cfg, sec)
    m = {"Created": "paid", "Picking": "paid", "Invoiced": "paid", "Shipped": "shipped", "Delivered": "delivered", "Cancelled": "cancelled", "Returned": "refunded", "UnDelivered": "shipped"}
    out = []
    for o in (await call("GET", url, params={"size": 50, "orderByField": "PackageLastModifiedDate", "orderByDirection": "DESC"}, secrets=[sec.get("api_secret")], **kw)).json().get("content", []):
        a = o.get("shipmentAddress", {})
        out.append({"id": str(o.get("id")), "number": f"#{o.get('orderNumber', '')}", "customer": f"{o.get('customerFirstName', '')} {o.get('customerLastName', '')}".strip(),
                    "email": o.get("customerEmail", ""), "city": a.get("city", ""), "address": a.get("fullAddress", ""), "total": float(o.get("totalPrice") or 0), "currency": o.get("currencyCode", "TRY"),
                    "status": m.get(o.get("status", ""), "pending"), "fulfillment": "fulfilled" if o.get("status") in ("Shipped", "Delivered") else "unfulfilled",
                    "created_at": str(o.get("orderDate", "")), "items": [{"name": li.get("productName", ""), "qty": li.get("quantity", 1)} for li in o.get("lines", [])]})
    return out


async def trendyol_test(cfg, sec):
    url, kw = _ty(cfg, sec)
    data = (await call("GET", url, params={"size": 1}, secrets=[sec.get("api_secret")], **kw)).json()
    return f"Bağlandı: Trendyol satıcı {cfg.get('seller_id')} · {data.get('totalElements', 0)} paket", ["orders.read"]


# ---------- Hepsiburada (OMS) ----------
def _hb(cfg, sec):
    mid = cfg.get("merchant_id", "").strip()
    if not mid:
        raise ConnectorError("Merchant ID gerekli")
    return (f"https://oms-external.hepsiburada.com/orders/merchantid/{mid}",
            {"auth": httpx.BasicAuth(cfg.get("username", ""), sec.get("password", "")), "headers": {"User-Agent": cfg.get("user_agent") or cfg.get("username", "jarvis")}})


async def hepsiburada_orders(cfg, sec, inp):
    url, kw = _hb(cfg, sec)
    grouped: dict[str, dict] = {}
    for it in (await call("GET", url, params={"offset": 0, "limit": 50}, secrets=[sec.get("password")], **kw)).json().get("items", []):
        num = str(it.get("orderNumber", it.get("id", "")))
        o = grouped.setdefault(num, {"id": num, "number": f"#{num}", "customer": it.get("customerName", ""), "email": "", "city": (it.get("shippingAddress") or {}).get("city", ""),
                                     "address": (it.get("shippingAddress") or {}).get("address", ""), "total": 0.0, "currency": "TRY", "status": "paid", "fulfillment": "unfulfilled",
                                     "created_at": str(it.get("orderDate", "")), "items": []})
        o["total"] += float((it.get("totalPrice") or {}).get("amount", 0) if isinstance(it.get("totalPrice"), dict) else it.get("totalPrice") or 0)
        o["items"].append({"name": it.get("productName", it.get("sku", "")), "qty": it.get("quantity", 1)})
    return list(grouped.values())


async def hepsiburada_test(cfg, sec):
    url, kw = _hb(cfg, sec)
    d = (await call("GET", url, params={"offset": 0, "limit": 1}, secrets=[sec.get("password")], **kw)).json()
    return f"Bağlandı: Hepsiburada merchant {cfg.get('merchant_id')} · {d.get('totalCount', 0)} açık sipariş kalemi", ["orders.read"]


# ---------- Meta Graph (Instagram / Facebook / Meta Ads / WhatsApp) ----------
async def _graph(path: str, token: str, **params) -> dict:
    return (await call("GET", f"{GRAPH}/{path.lstrip('/')}", params={**params, "access_token": token}, secrets=[token])).json()


async def meta_test(cfg, sec):
    me = await _graph("me", sec.get("access_token", ""), fields="id,name")
    scopes = []
    try:
        scopes = [p["permission"] for p in (await _graph("me/permissions", sec["access_token"])).get("data", []) if p.get("status") == "granted"]
    except ConnectorError:
        pass
    return f"Bağlandı: {me.get('name', me.get('id', '?'))}", scopes


async def ig_posts(cfg, sec, inp):
    data = await _graph(f"{cfg.get('account_id', '').strip()}/media", sec.get("access_token", ""), fields="id,caption,like_count,comments_count,timestamp,permalink", limit=25)
    return [{"id": m["id"], "caption": (m.get("caption") or "")[:140], "likes": m.get("like_count", 0), "comments": m.get("comments_count", 0), "reach": None,
             "created_at": m.get("timestamp", ""), "url": m.get("permalink", "")} for m in data.get("data", [])]


async def ig_comments(cfg, sec, inp):
    out = []
    for p in (await ig_posts(cfg, sec, inp))[:5]:
        for c in (await _graph(f"{p['id']}/comments", sec["access_token"], fields="id,text,username,timestamp", limit=20)).get("data", []):
            out.append({"id": c["id"], "post_id": p["id"], "author": c.get("username", ""), "text": c.get("text", ""), "created_at": c.get("timestamp", "")})
    return out


async def fb_posts(cfg, sec, inp):
    data = await _graph(f"{cfg.get('page_id', '').strip()}/posts", sec.get("access_token", ""), fields="id,message,created_time,permalink_url,reactions.summary(true),comments.summary(true)", limit=25)
    return [{"id": p["id"], "caption": (p.get("message") or "")[:140], "likes": p.get("reactions", {}).get("summary", {}).get("total_count", 0),
             "comments": p.get("comments", {}).get("summary", {}).get("total_count", 0), "reach": None, "created_at": p.get("created_time", ""), "url": p.get("permalink_url", "")}
            for p in data.get("data", [])]


async def fb_comments(cfg, sec, inp):
    out = []
    for p in (await fb_posts(cfg, sec, inp))[:5]:
        for c in (await _graph(f"{p['id']}/comments", sec["access_token"], fields="id,message,from,created_time", limit=20)).get("data", []):
            out.append({"id": c["id"], "post_id": p["id"], "author": (c.get("from") or {}).get("name", ""), "text": c.get("message", ""), "created_at": c.get("created_time", "")})
    return out


def _meta_campaign(row: dict) -> dict:
    acts = {a["action_type"]: float(a["value"]) for a in row.get("actions", [])}
    vals = {a["action_type"]: float(a["value"]) for a in row.get("action_values", [])}
    return {"spend": float(row.get("spend") or 0), "impressions": int(row.get("impressions") or 0), "clicks": int(row.get("clicks") or 0),
            "conversions": acts.get("purchase", acts.get("offsite_conversion.fb_pixel_purchase", 0)), "revenue": vals.get("purchase", vals.get("offsite_conversion.fb_pixel_purchase", 0))}


async def meta_campaigns(cfg, sec, inp):
    acct = cfg.get("ad_account_id", "").strip().removeprefix("act_")
    fields = "campaign_id,campaign_name,spend,impressions,clicks,actions,action_values"
    cur = (await _graph(f"act_{acct}/insights", sec.get("access_token", ""), level="campaign", fields=fields, date_preset="last_7d")).get("data", [])
    prev = {r["campaign_id"]: _meta_campaign(r) for r in (await _graph(f"act_{acct}/insights", sec["access_token"], level="campaign", fields=fields, date_preset="last_14d")).get("data", [])}
    out = []
    for r in cur:
        c = _meta_campaign(r)
        p14 = prev.get(r["campaign_id"], c)
        out.append({"id": r["campaign_id"], "name": r.get("campaign_name", ""), "status": "active", **c, "currency": "",
                    "prev": {k: max(p14[k] - c[k], 0) for k in ("spend", "impressions", "clicks", "conversions", "revenue")}})
    return out


async def wa_test(cfg, sec):
    d = await _graph(cfg.get("phone_number_id", "").strip(), sec.get("access_token", ""), fields="display_phone_number,verified_name,quality_rating")
    return f"Bağlandı: {d.get('verified_name', '')} {d.get('display_phone_number', '')} · kalite {d.get('quality_rating', '?')}", ["whatsapp_business_messaging"]


async def _graph_post(path: str, token: str, body: dict) -> dict:
    return (await call("POST", f"{GRAPH}/{path.lstrip('/')}", params={"access_token": token}, json=body, secrets=[token])).json()


async def wa_send(cfg, sec, inp):
    d = await _graph_post(f"{cfg.get('phone_number_id', '').strip()}/messages", sec.get("access_token", ""),
                          {"messaging_product": "whatsapp", "to": str(inp["recipient_id"]), "type": "text", "text": {"body": inp["text"][:4000]}})
    return {"done": True, "message": f"WhatsApp yanıtı gönderildi ({(d.get('messages') or [{}])[0].get('id', '')})"}


async def ig_send(cfg, sec, inp):
    await _graph_post(f"{cfg.get('account_id', '').strip()}/messages", sec.get("access_token", ""), {"recipient": {"id": str(inp["recipient_id"])}, "message": {"text": inp["text"][:1000]}})
    return {"done": True, "message": "Instagram yanıtı gönderildi"}


async def fb_send(cfg, sec, inp):
    await _graph_post(f"{cfg.get('page_id', '').strip()}/messages", sec.get("access_token", ""),
                      {"recipient": {"id": str(inp["recipient_id"])}, "messaging_type": "RESPONSE", "message": {"text": inp["text"][:2000]}})
    return {"done": True, "message": "Messenger yanıtı gönderildi"}


# ---------- YouTube Data API v3 ----------
YT = "https://www.googleapis.com/youtube/v3"


async def yt_test(cfg, sec):
    d = (await call("GET", f"{YT}/channels", params={"part": "snippet,statistics", "id": cfg.get("channel_id", ""), "key": sec.get("api_key", "")}, secrets=[sec.get("api_key")])).json()
    if not d.get("items"):
        raise ConnectorError("Kanal bulunamadı — kanal ID'sini kontrol edin")
    ch = d["items"][0]
    return f"Bağlandı: {ch['snippet']['title']} · {ch['statistics'].get('subscriberCount', '?')} abone", ["youtube.readonly"]


async def yt_posts(cfg, sec, inp):
    key = sec.get("api_key", "")
    s = (await call("GET", f"{YT}/search", params={"part": "id", "channelId": cfg.get("channel_id", ""), "order": "date", "type": "video", "maxResults": 15, "key": key}, secrets=[key])).json()
    ids = ",".join(i["id"]["videoId"] for i in s.get("items", []))
    if not ids:
        return []
    v = (await call("GET", f"{YT}/videos", params={"part": "snippet,statistics", "id": ids, "key": key}, secrets=[key])).json()
    return [{"id": x["id"], "caption": x["snippet"]["title"], "likes": int(x["statistics"].get("likeCount", 0)), "comments": int(x["statistics"].get("commentCount", 0)),
             "reach": int(x["statistics"].get("viewCount", 0)), "created_at": x["snippet"]["publishedAt"], "url": f"https://youtu.be/{x['id']}"} for x in v.get("items", [])]


async def yt_comments(cfg, sec, inp):
    key = sec.get("api_key", "")
    d = (await call("GET", f"{YT}/commentThreads", params={"part": "snippet", "allThreadsRelatedToChannelId": cfg.get("channel_id", ""), "maxResults": 30, "key": key}, secrets=[key])).json()
    return [{"id": t["id"], "post_id": t["snippet"].get("videoId", ""), "author": t["snippet"]["topLevelComment"]["snippet"].get("authorDisplayName", ""),
             "text": t["snippet"]["topLevelComment"]["snippet"].get("textOriginal", ""), "created_at": t["snippet"]["topLevelComment"]["snippet"].get("publishedAt", "")} for t in d.get("items", [])]


# ---------- Stripe (read-only) ----------
async def stripe_test(cfg, sec):
    k = sec.get("stripe_secret_key", "")
    b = (await call("GET", "https://api.stripe.com/v1/balance", auth=(k, ""), secrets=[k])).json()
    return f"Bağlandı: Stripe ({'canlı' if b.get('livemode') else 'test'} hesap)", ["balance.read", "charges.read"]


async def stripe_payments(cfg, sec, inp):
    k = sec.get("stripe_secret_key", "")
    b = (await call("GET", "https://api.stripe.com/v1/balance", auth=(k, ""), secrets=[k])).json()
    ch = (await call("GET", "https://api.stripe.com/v1/charges", params={"limit": 30}, auth=(k, ""), secrets=[k])).json()
    cur = (b.get("available") or [{}])[0].get("currency", "").upper()
    return {"balance": {"available": sum(x["amount"] for x in b.get("available", [])) / 100, "pending": sum(x["amount"] for x in b.get("pending", [])) / 100, "currency": cur},
            "charges": [{"id": c["id"], "amount": c["amount"] / 100, "currency": c["currency"].upper(), "status": "refunded" if c.get("refunded") else c["status"],
                         "customer": (c.get("billing_details") or {}).get("name") or "", "created_at": c["created"]} for c in ch.get("data", [])]}


# ---------- custom site / generic REST ----------
async def site_orders(cfg, sec, inp):
    url = _https(cfg.get("orders_endpoint", ""), "Sipariş uç noktası")
    headers = {"Authorization": f"Bearer {sec['api_token']}"} if sec.get("api_token") else {}
    data = (await call("GET", url, headers=headers, secrets=[sec.get("api_token")])).json()
    rows = data if isinstance(data, list) else data.get("orders", data.get("data", []))
    out = []
    for o in rows[:100]:
        if isinstance(o, dict):
            out.append({"id": str(o.get("id", o.get("number", ""))), "number": str(o.get("number", o.get("id", ""))), "customer": str(o.get("customer", o.get("customer_name", ""))),
                        "email": str(o.get("email", "")), "city": str(o.get("city", "")), "address": str(o.get("address", "")), "total": float(o.get("total", 0) or 0),
                        "currency": str(o.get("currency", "TRY")), "status": str(o.get("status", "pending")), "fulfillment": str(o.get("fulfillment", "unfulfilled")),
                        "created_at": str(o.get("created_at", "")), "items": o.get("items", []) if isinstance(o.get("items"), list) else []})
    return out


async def site_test(cfg, sec):
    url = _https(cfg.get("site_url", ""), "Site adresi")
    started = time.perf_counter()
    res = await call("GET", url)
    msg = f"Site erişilebilir: HTTP {res.status_code} · {int((time.perf_counter() - started) * 1000)} ms"
    if cfg.get("orders_endpoint"):
        msg += f" · sipariş uç noktası: {len(await site_orders(cfg, sec, {}))} kayıt"
    return msg, ["site.read"] + (["orders.read"] if cfg.get("orders_endpoint") else [])


async def rest_test(cfg, sec):
    url = _https(cfg.get("base_url", ""), "Temel adres")
    headers = {"Authorization": f"Bearer {sec['api_token']}"} if sec.get("api_token") else {}
    res = await call("GET", url, headers=headers, secrets=[sec.get("api_token")])
    return f"Yanıt alındı: HTTP {res.status_code} · {res.headers.get('content-type', '?').split(';')[0]} · {len(res.content)} bayt", ["rest.get"]


# ---------- browser automation worker (Playwright) ----------
_CAPTCHA = re.compile(r"(recaptcha|hcaptcha|g-recaptcha|cf-turnstile|captcha|robot olmadığınızı|i'm not a robot|cloudflare.*challenge)", re.I)
_LOGIN = re.compile(r"(type=[\"']password[\"']|two-factor|2fa|doğrulama kodu|verification code|tek kullanımlık)", re.I)
_browser_ok: bool | None = None
_browser_lock = asyncio.Semaphore(2)


async def browser_ready() -> bool:
    global _browser_ok
    if _browser_ok is None:
        try:
            from playwright.async_api import async_playwright
            async with async_playwright() as p:
                b = await p.chromium.launch()
                await b.close()
            _browser_ok = True
        except Exception as exc:
            logger.warning("browser engine unavailable: %s", exc)
            _browser_ok = False
    return _browser_ok


async def browser_inspect(url: str) -> dict:
    """Opens the page in headless Chromium (HTTP fallback when the engine is missing). Never solves CAPTCHA/MFA."""
    url = await _public(url, "Site adresi")
    if not await browser_ready():
        started = time.perf_counter()
        res = await call("GET", url)
        html = res.text
        info = {"engine": "http", "http_status": res.status_code, "load_ms": int((time.perf_counter() - started) * 1000)}
    else:
        from playwright.async_api import async_playwright
        async with _browser_lock, async_playwright() as p, ng.GuardProxy() as gp:
            b = await p.chromium.launch(**gp.launch_args())
            try:
                page = await b.new_page(user_agent="RAMADAN-JARVIS-SiteInspector/1.0")
                await guard_browser(page)
                started = time.perf_counter()
                resp = await page.goto(url, wait_until="domcontentloaded", timeout=25000)
                load_ms = int((time.perf_counter() - started) * 1000)
                html = await page.content()
                links = await page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
                info = {"engine": "browser", "http_status": resp.status if resp else 0, "load_ms": load_ms, "links": links[:300]}
            finally:
                await b.close()
    title = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    desc = re.search(r"<meta[^>]+name=[\"']description[\"'][^>]+content=[\"']([^\"']*)", html, re.I)
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.I | re.S)
    links = info.pop("links", None) or re.findall(r"href=[\"'](https?://[^\"']+)", html)
    same = [l for l in dict.fromkeys(links) if urlparse(l).netloc == urlparse(url).netloc][:12]
    broken = []
    results = await asyncio.gather(*[call("HEAD", l) for l in same], return_exceptions=True)
    for l, r in zip(same, results):
        if isinstance(r, Exception):
            broken.append(l)
    out = {**info, "url": url, "title": re.sub(r"\s+", " ", title.group(1)).strip()[:160] if title else "", "description": desc.group(1)[:200] if desc else "",
           "h1": re.sub(r"<[^>]+>|\s+", " ", h1.group(1)).strip()[:120] if h1 else "", "links_total": len(links), "links_checked": len(same), "broken": broken,
           "captcha": bool(_CAPTCHA.search(html)), "login_wall": bool(_LOGIN.search(html))}
    if out["captcha"] or out["login_wall"]:
        raise NeedsUser(f"{url} sayfasında {'CAPTCHA' if out['captcha'] else 'giriş / MFA'} doğrulaması var. Atlatmıyorum; lütfen kendiniz doğrulayın veya API bağlantısı kullanın.")
    return out


async def browser_read(url: str) -> dict:
    """Reads a panel page (title + visible text) in the cloud browser. Login/MFA/CAPTCHA → NeedsUser (never bypassed)."""
    url = await _public(url, "Panel adresi")
    if not await browser_ready():
        raise ConnectorError("Bulut tarayıcı motoru bu sunucuda kurulu değil")
    from playwright.async_api import async_playwright
    async with _browser_lock, async_playwright() as p, ng.GuardProxy() as gp:
        b = await p.chromium.launch(**gp.launch_args())
        try:
            page = await b.new_page()
            await guard_browser(page)
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            html = await page.content()
            text = await page.inner_text("body")
            title = await page.title()
        finally:
            await b.close()
    if _CAPTCHA.search(html):
        raise NeedsUser(f"{url} CAPTCHA doğrulaması istiyor. Atlatmıyorum; Windows ajanındaki açık oturumunuzla deneyin veya kendiniz doğrulayın.")
    if _LOGIN.search(html):
        raise NeedsUser(f"{url} giriş / MFA istiyor. Bulutta oturumunuz yok; Windows ajanınız açıkken oturumunuzla okunabilir.")
    return {"engine": "cloud-browser", "url": url, "http_status": resp.status if resp else 0, "title": title[:160], "text": re.sub(r"\s+", " ", text)[:6000]}


# ---------- OAuth 2.0 manager ----------
def oauth_authorize_url(conf: dict, client_id: str, redirect_uri: str, state: str) -> str:
    params = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "state": state}
    if conf.get("scopes"):
        params["scope"] = conf["scopes"].replace(",", " ") if "googleapis" in conf["scopes"] else conf["scopes"]
    if "google" in conf["auth_url"]:
        params.update(access_type="offline", prompt="consent")
    if "tiktok.com/v2" in conf["auth_url"]:
        params["client_key"] = params.pop("client_id")
    return f"{conf['auth_url']}?{urlencode(params)}"


async def oauth_exchange(conf: dict, client_id: str, client_secret: str, code: str, redirect_uri: str) -> dict:
    data = {"client_id": client_id, "client_secret": client_secret, "code": code, "redirect_uri": redirect_uri, "grant_type": "authorization_code"}
    if "tiktok.com" in conf["token_url"]:
        data["client_key"] = data.pop("client_id")
    res = await call("POST", conf["token_url"], data=data, secrets=[client_secret, code])
    tok = res.json()
    if not tok.get("access_token"):
        raise ConnectorError("Platform erişim belirteci döndürmedi")
    return tok


# ---------- registry ----------
TESTS = {"shopify": shopify_test, "woocommerce": woo_test, "trendyol": trendyol_test, "hepsiburada": hepsiburada_test, "instagram": meta_test, "facebook": meta_test, "meta_ads": meta_test,
         "whatsapp": wa_test, "youtube": yt_test, "payments": stripe_test, "custom_site": site_test, "rest_api": rest_test}
LIVE: dict[str, dict] = {
    "shopify": {"orders": shopify_orders, "products": shopify_products, "customers": shopify_customers, "order.cancel": shopify_cancel},
    "woocommerce": {"orders": woo_orders, "products": woo_products, "customers": woo_customers, "order.cancel": woo_cancel, "order.refund": woo_refund},
    "trendyol": {"orders": trendyol_orders},
    "hepsiburada": {"orders": hepsiburada_orders},
    "instagram": {"posts": ig_posts, "comments": ig_comments, "messages.reply": ig_send},
    "facebook": {"posts": fb_posts, "comments": fb_comments, "messages.reply": fb_send},
    "whatsapp": {"messages.reply": wa_send},
    "youtube": {"posts": yt_posts, "comments": yt_comments},
    "meta_ads": {"campaigns": meta_campaigns},
    "payments": {"payments": stripe_payments},
    "custom_site": {"orders": site_orders},
}
# op → data source it needs (so one connector function serves several ops)
OP_SOURCE = {"orders.check": "orders", "orders.lookup": "orders", "products.read": "products", "customers.read": "customers", "content.analyze": "posts",
             "comments.review": "comments", "campaigns.analyze": "campaigns", "budget.recommend": "campaigns", "payments.reconcile": "payments",
             "order.cancel": "order.cancel", "order.refund": "order.refund", "messages.reply": "messages.reply"}


def live_ops(platform: str) -> set[str]:
    fns = LIVE.get(platform, {})
    ops = {op for op, src in OP_SOURCE.items() if src in fns}
    if platform == "custom_site":
        ops.add("site.inspect")
    if platform in ("trendyol", "hepsiburada", "cargo", "einvoice"):
        ops.add("panel.read")
    if platform == "windows_pc":
        ops.update({"files.list", "files.read", "browser.open", "app.open"})
    return ops


def redirect_join(origin: str) -> str:
    return urljoin(origin.rstrip("/") + "/", "api/hub/oauth/callback")


def basic(user: str, pw: str) -> str:
    return base64.b64encode(f"{user}:{pw}".encode()).decode()
