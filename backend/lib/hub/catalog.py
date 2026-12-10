"""Static registry of platforms (cards), their connection fields, and the expert agents with their operations.

live=True on an op means real code exists that calls the platform (API or browser) once a connection is live.
Owner decision: an agent whose platform is not connected stays fully on standby (no task runs, no sample data).
An op without a live implementation is refused with an explicit "bağlayıcı yok" message — never pretended.
Adding a platform/agent = adding an entry here (+ an optional connector/handler); the UI, permissions, scheduler,
orchestrator and capability registry pick it up automatically.
"""

from models.hub import CredField, OpDef

CATEGORIES = [
    ("social", "Sosyal Medya"), ("messaging", "Mesajlaşma"), ("ads", "Reklam Yönetimi"), ("ecommerce", "E-Ticaret"),
    ("websites", "Web Siteleri"), ("logistics", "Kargo ve Lojistik"), ("finance", "Finans ve Faturalandırma"),
    ("office", "Ofis ve Verimlilik"), ("other", "Diğer Uygulamalar"),
]


def F(key: str, label: str, secret: bool = False, required: bool = True, placeholder: str = "") -> CredField:
    return CredField(key=key, label=label, secret=secret, required=required, placeholder=placeholder)


def O(key: str, name: str, kind: str, risk: str = "low", approval: bool = False, live: bool = False, sched: bool = False, desc: str = "") -> OpDef:
    return OpDef(key=key, name=name, kind=kind, risk=risk, approval=approval, live=live, schedulable=sched, desc=desc)


META_OAUTH = {"auth_url": "https://www.facebook.com/v21.0/dialog/oauth", "token_url": "https://graph.facebook.com/v21.0/oauth/access_token"}
GOOGLE_OAUTH = {"auth_url": "https://accounts.google.com/o/oauth2/v2/auth", "token_url": "https://oauth2.googleapis.com/token"}
TIKTOK_OAUTH = {"auth_url": "https://www.tiktok.com/v2/auth/authorize/", "token_url": "https://open.tiktokapis.com/v2/oauth/token/"}
OAUTH_FIELDS = [F("client_id", "Uygulama (Client) ID", required=False), F("client_secret", "Uygulama gizli anahtarı (Client Secret)", secret=True, required=False)]

# reusable op sets
SOCIAL_OPS = [
    O("inbox.check", "Mesajları kontrol et", "read", sched=True, desc="Yeni mesajları okur; sipariş sorularını Müşteri İlişkileri Ajanına aktarır"),
    O("comments.review", "Yorumları incele", "read", live=True, sched=True, desc="Yorumları duyguya göre sınıflar, yanıt gerektirenleri işaretler"),
    O("content.analyze", "İçerik performansını analiz et", "read", live=True, sched=True, desc="Etkileşim oranı, en iyi / en zayıf içerik"),
    O("content.draft", "İçerik taslağı hazırla", "draft", desc="Yapay zekâ ile gönderi metni ve hashtag taslağı"),
    O("content.publish", "İçerik yayınla", "write", "high", approval=True, desc="Onaylanan taslağı hesapta yayınlar"),
    O("messages.reply", "Müşteriye yanıt gönder", "write", "medium", approval=True, desc="Bağlayıcı olabilecek yanıtlar kullanıcı onayıyla gönderilir"),
]
ADS_OPS = [
    O("campaigns.analyze", "Kampanyaları analiz et", "read", sched=True, desc="ROAS, CPA, CTR, dönüşüm oranı; performans düşüşü tespiti"),
    O("budget.recommend", "Bütçe önerisi hazırla", "draft", desc="Kurallar + yapay zekâ ile bütçe / kampanya optimizasyon önerisi"),
    O("budget.change", "Bütçe değiştir", "write", "critical", approval=True, desc="Önerilen bütçe değişikliğini uygular"),
    O("campaign.publish", "Kampanya yayınla", "write", "critical", approval=True, desc="Taslak kampanyayı yayına alır"),
]
SHOP_OPS = [
    O("orders.check", "Siparişleri kontrol et", "read", live=True, sched=True, desc="Yeni / bekleyen / geciken siparişler"),
    O("orders.lookup", "Sipariş sorgula", "read", live=True, desc="Sipariş numarası veya müşteri adına göre durum"),
    O("products.read", "Ürünleri oku", "read", live=True, desc="Ürün, stok ve fiyat bilgileri"),
    O("customers.read", "Müşterileri oku", "read", live=True, desc="Müşteri listesi ve sipariş sayıları"),
    O("order.cancel", "Sipariş iptal et", "write", "high", approval=True, live=True, desc="Siparişi platformda iptal eder"),
    O("order.refund", "İade yap", "write", "critical", approval=True, desc="Para iadesi — kullanıcı onayı zorunlu"),
]

PANEL_OP = O("panel.read", "Paneli tarayıcıyla oku", "read", live=True, desc="API'nin vermediği bilgiyi platform panelinden okur (açık oturum için Windows ajanı tercih edilir)")

PLATFORMS: list[dict] = [
    # ---- Sosyal medya ----
    {"slug": "instagram", "name": "Instagram", "category": "social", "icon": "instagram", "color": "#E4405F", "auth": "Meta erişim belirteci / OAuth",
     "methods": ["api", "oauth", "webhook"], "live_support": "partial", "oauth": {**META_OAUTH, "scopes": "instagram_basic,instagram_manage_comments,instagram_manage_insights,pages_show_list"},
     "live_note": "Canlı: içerik analizi ve yorumlar (Graph API). Mesajlar yalnızca webhook ile gelir; mesaj gönderme ve yayınlama bağlayıcısı henüz yok.",
     "limits": "İşletme / içerik üreticisi hesabı ve Facebook sayfasına bağlı olmalı. Mesaj erişimi Meta uygulama incelemesi (instagram_manage_messages) ister.",
     "docs": "https://developers.facebook.com/docs/instagram-platform",
     "fields": [F("access_token", "Erişim belirteci (Access Token)", True), F("account_id", "Instagram işletme hesabı ID", placeholder="1784…"), *OAUTH_FIELDS],
     "agent": {"name": "Instagram Ajanı", "expertise": "Instagram mesajları, yorumlar, içerik performansı ve içerik taslakları", "ops": SOCIAL_OPS, "handoff": ["crm"]}},
    {"slug": "facebook", "name": "Facebook", "category": "social", "icon": "facebook", "color": "#1877F2", "auth": "Sayfa erişim belirteci / OAuth",
     "methods": ["api", "oauth", "webhook"], "live_support": "partial", "oauth": {**META_OAUTH, "scopes": "pages_show_list,pages_read_engagement,pages_read_user_content"},
     "live_note": "Canlı: sayfa gönderileri ve yorumları (Graph API). Messenger mesajları webhook ile gelir; yayınlama bağlayıcısı henüz yok.",
     "limits": "Sayfa yöneticisi olmanız ve sayfa erişim belirteci gerekir.", "docs": "https://developers.facebook.com/docs/pages-api",
     "fields": [F("access_token", "Sayfa erişim belirteci", True), F("page_id", "Sayfa ID"), *OAUTH_FIELDS],
     "agent": {"name": "Facebook Ajanı", "expertise": "Facebook sayfası gönderileri, yorumlar ve Messenger mesajları", "ops": SOCIAL_OPS, "handoff": ["crm"]}},
    {"slug": "tiktok", "name": "TikTok", "category": "social", "icon": "tiktok", "color": "#25F4EE", "auth": "TikTok OAuth",
     "methods": ["oauth", "api"], "live_support": "none", "oauth": {**TIKTOK_OAUTH, "scopes": "user.info.basic,video.list"},
     "live_note": "OAuth yetkilendirme akışı hazır; canlı veri okuma bağlayıcısı henüz yazılmadı (ajan beklemede kalır).",
     "limits": "TikTok for Developers uygulaması ve Display API onayı gerekir.", "docs": "https://developers.tiktok.com/doc/display-api-overview",
     "fields": [F("access_token", "Erişim belirteci", True, required=False), *OAUTH_FIELDS],
     "agent": {"name": "TikTok Ajanı", "expertise": "TikTok video performansı, yorumlar ve içerik fikirleri", "ops": [o for o in SOCIAL_OPS if o.key != "inbox.check"], "handoff": ["crm"]}},
    {"slug": "youtube", "name": "YouTube", "category": "social", "icon": "youtube", "color": "#FF0000", "auth": "Google API anahtarı / OAuth",
     "methods": ["api", "oauth"], "live_support": "partial", "oauth": {**GOOGLE_OAUTH, "scopes": "https://www.googleapis.com/auth/youtube.readonly"},
     "live_note": "Canlı: kanal istatistikleri ve video performansı (YouTube Data API v3, API anahtarı ile).",
     "limits": "Günlük 10.000 birim kota. Yorum yanıtlama ve yükleme OAuth + ek izin ister.", "docs": "https://developers.google.com/youtube/v3",
     "fields": [F("api_key", "YouTube Data API anahtarı", True), F("channel_id", "Kanal ID", placeholder="UC…"), *OAUTH_FIELDS],
     "agent": {"name": "YouTube Ajanı", "expertise": "YouTube kanal ve video performansı, yorumlar, başlık/açıklama taslakları", "ops": [o for o in SOCIAL_OPS if o.key != "inbox.check"], "handoff": ["crm"]}},
    # ---- Mesajlaşma ----
    {"slug": "whatsapp", "name": "WhatsApp Business", "category": "messaging", "icon": "whatsapp", "color": "#25D366", "auth": "Cloud API belirteci + webhook",
     "methods": ["api", "webhook"], "live_support": "partial",
     "live_note": "Canlı: numara doğrulama (Cloud API). Gelen mesajlar webhook ile alınır ve işlenir; mesaj gönderme bağlayıcısı henüz yok.",
     "limits": "Meta Business doğrulaması gerekir. 24 saat dışındaki mesajlar yalnızca onaylı şablonla gönderilebilir.", "docs": "https://developers.facebook.com/docs/whatsapp/cloud-api",
     "fields": [F("access_token", "Kalıcı erişim belirteci", True), F("phone_number_id", "Telefon numarası ID"), F("verify_token", "Webhook doğrulama belirteci", True, required=False),
                F("app_secret", "Meta uygulama gizli anahtarı (webhook imzası)", True, required=False)],
     "agent": {"name": "WhatsApp Business Ajanı", "expertise": "WhatsApp müşteri mesajları, sipariş soruları ve yanıt taslakları",
               "ops": [SOCIAL_OPS[0], SOCIAL_OPS[5], O("content.draft", "Mesaj şablonu taslağı hazırla", "draft")], "handoff": ["crm"]}},
    # ---- Reklam ----
    {"slug": "meta_ads", "name": "Meta Ads", "category": "ads", "icon": "meta", "color": "#0467DF", "auth": "Marketing API belirteci / OAuth",
     "methods": ["api", "oauth"], "live_support": "partial", "oauth": {**META_OAUTH, "scopes": "ads_read,ads_management"},
     "live_note": "Canlı: kampanya metrikleri (Marketing API insights). Bütçe değiştirme / yayınlama bağlayıcısı henüz yok — onaylansa bile canlı uygulanmaz.",
     "limits": "Reklam hesabında en az analist yetkisi ve ads_read izni gerekir.", "docs": "https://developers.facebook.com/docs/marketing-api/insights",
     "fields": [F("access_token", "Erişim belirteci", True), F("ad_account_id", "Reklam hesabı ID", placeholder="act_… olmadan"), *OAUTH_FIELDS],
     "agent": {"name": "Meta Ads Ajanı", "expertise": "Meta (Facebook/Instagram) reklam kampanyası analizi ve optimizasyonu",
               "ops": [O("campaigns.analyze", "Kampanyaları analiz et", "read", live=True, sched=True, desc=ADS_OPS[0].desc), *ADS_OPS[1:]], "handoff": []}},
    {"slug": "tiktok_ads", "name": "TikTok Ads", "category": "ads", "icon": "tiktok", "color": "#FE2C55", "auth": "TikTok Business OAuth",
     "methods": ["oauth", "api"], "live_support": "none", "oauth": {"auth_url": "https://business-api.tiktok.com/portal/auth", "token_url": "https://business-api.tiktok.com/open_api/v1.3/oauth2/access_token/", "scopes": ""},
     "live_note": "Canlı bağlayıcı henüz yazılmadı (ajan beklemede kalır).", "limits": "TikTok for Business geliştirici onayı gerekir.",
     "docs": "https://business-api.tiktok.com/portal/docs", "fields": [F("access_token", "Erişim belirteci", True, required=False), F("advertiser_id", "Reklamveren ID", required=False), *OAUTH_FIELDS],
     "agent": {"name": "TikTok Ads Ajanı", "expertise": "TikTok reklam kampanyası analizi ve optimizasyonu", "ops": ADS_OPS, "handoff": []}},
    {"slug": "google_ads", "name": "Google Ads", "category": "ads", "icon": "googleads", "color": "#4285F4", "auth": "Google OAuth + geliştirici belirteci",
     "methods": ["oauth", "api"], "live_support": "none", "oauth": {**GOOGLE_OAUTH, "scopes": "https://www.googleapis.com/auth/adwords"},
     "live_note": "OAuth akışı hazır; Google Ads API (GAQL) bağlayıcısı henüz yazılmadı (ajan beklemede kalır).",
     "limits": "Onaylı geliştirici belirteci (developer token) ve MCC hesabı gerekir.", "docs": "https://developers.google.com/google-ads/api/docs/start",
     "fields": [F("developer_token", "Geliştirici belirteci", True, required=False), F("customer_id", "Müşteri ID", required=False), *OAUTH_FIELDS],
     "agent": {"name": "Google Ads Ajanı", "expertise": "Google Ads arama/alışveriş kampanyası analizi ve optimizasyonu", "ops": ADS_OPS, "handoff": []}},
    # ---- E-ticaret ----
    {"slug": "shopify", "name": "Shopify", "category": "ecommerce", "icon": "shopify", "color": "#7AB55C", "auth": "Admin API erişim belirteci",
     "methods": ["api", "webhook"], "live_support": "real",
     "live_note": "Canlı: siparişler, ürünler, müşteriler, sipariş iptali (Admin REST API) + sipariş webhook'u.",
     "limits": "Özel uygulama (custom app) ile read_orders, read_products, read_customers, write_orders izinleri verilmeli.", "docs": "https://shopify.dev/docs/api/admin-rest",
     "fields": [F("shop_domain", "Mağaza adresi", placeholder="magazam.myshopify.com"), F("access_token", "Admin API erişim belirteci", True, placeholder="shpat_…"),
                F("webhook_secret", "Webhook imza anahtarı", True, required=False)],
     "agent": {"name": "Shopify Ajanı", "expertise": "Shopify sipariş, ürün ve müşteri yönetimi", "ops": SHOP_OPS, "handoff": ["cargo", "crm"]}},
    {"slug": "woocommerce", "name": "WooCommerce", "category": "ecommerce", "icon": "woocommerce", "color": "#96588A", "auth": "REST API anahtarları",
     "methods": ["api", "webhook"], "live_support": "real",
     "live_note": "Canlı: siparişler, ürünler, müşteriler, iptal ve iade (WC REST API v3) + webhook imza doğrulaması.",
     "limits": "WooCommerce › Ayarlar › Gelişmiş › REST API'den okuma/yazma anahtarı oluşturun. Site HTTPS olmalı.", "docs": "https://woocommerce.github.io/woocommerce-rest-api-docs/",
     "fields": [F("site_url", "Site adresi", placeholder="https://magazam.com"), F("consumer_key", "Consumer key", True, placeholder="ck_…"),
                F("consumer_secret", "Consumer secret", True, placeholder="cs_…"), F("webhook_secret", "Webhook gizli anahtarı", True, required=False)],
     "agent": {"name": "WooCommerce Ajanı", "expertise": "WooCommerce sipariş, ürün ve müşteri yönetimi",
               "ops": [*SHOP_OPS[:5], O("order.refund", "İade yap", "write", "critical", approval=True, live=True, desc="Para iadesi — kullanıcı onayı zorunlu")], "handoff": ["cargo", "crm"]}},
    {"slug": "trendyol", "name": "Trendyol", "category": "ecommerce", "icon": "trendyol", "color": "#F27A1A", "auth": "Satıcı API anahtarı",
     "methods": ["api", "browser"], "live_support": "partial",
     "live_note": "Canlı: sipariş paketleri (Satıcı Entegrasyon API). Ürün, iptal ve iade bağlayıcıları henüz yok; panel okuma tarayıcıyla yapılabilir.",
     "limits": "Satıcı panelinden Entegrasyon Bilgileri (Satıcı ID, API Key, API Secret) gerekir. Dakikada istek sınırı vardır.", "docs": "https://developers.trendyol.com",
     "fields": [F("seller_id", "Satıcı ID"), F("api_key", "API Key", True), F("api_secret", "API Secret", True),
                F("panel_url", "Satıcı paneli adresi", required=False, placeholder="https://partner.trendyol.com")],
     "agent": {"name": "Trendyol Ajanı", "expertise": "Trendyol sipariş paketleri ve müşteri soruları",
               "ops": [SHOP_OPS[0], SHOP_OPS[1], PANEL_OP, *[o.model_copy(update={"live": False}) for o in SHOP_OPS[2:]]], "handoff": ["cargo", "crm"]}},
    {"slug": "hepsiburada", "name": "Hepsiburada", "category": "ecommerce", "icon": "hepsiburada", "color": "#FF6000", "auth": "Merchant API (Basic Auth)",
     "methods": ["api", "browser"], "live_support": "partial",
     "live_note": "Canlı: ödemesi alınmış açık siparişler (OMS API). Ürün, iptal ve iade bağlayıcıları henüz yok; panel okuma tarayıcıyla yapılabilir.",
     "limits": "Hepsiburada entegrasyon başvurusu onaylanmış olmalı. Liste uç noktası yalnızca Open/Unpacked siparişleri döndürür.", "docs": "https://developers.hepsiburada.com",
     "fields": [F("merchant_id", "Merchant ID"), F("username", "API kullanıcı adı"), F("password", "API şifresi", True), F("user_agent", "Geliştirici kullanıcı adı (User-Agent)", required=False),
                F("panel_url", "Satıcı paneli adresi", required=False, placeholder="https://merchant.hepsiburada.com")],
     "agent": {"name": "Hepsiburada Ajanı", "expertise": "Hepsiburada sipariş ve ürün yönetimi",
               "ops": [SHOP_OPS[0], SHOP_OPS[1], PANEL_OP, *[o.model_copy(update={"live": False}) for o in SHOP_OPS[2:]]], "handoff": ["cargo", "crm"]}},
    # ---- Web siteleri ----
    {"slug": "custom_site", "name": "Özel Web Sitesi", "category": "websites", "icon": "globe", "color": "#38BDF8", "auth": "URL + isteğe bağlı API belirteci",
     "methods": ["url", "rest", "webhook", "browser"], "live_support": "real",
     "live_note": "Canlı: site erişilebilirlik/SEO denetimi (tarayıcı motoru), JSON sipariş uç noktası (REST) ve sipariş webhook'u.",
     "limits": "Tarayıcı otomasyonu yalnızca sitenin izin verdiği sayfalarda; CAPTCHA/MFA atlatılmaz, sizden yardım istenir. Webhook imzası: X-Jarvis-Timestamp (unix sn), X-Jarvis-Event-Id (benzersiz) ve X-Jarvis-Signature = HMAC-SHA256(gizli anahtar, '<zaman>.<olay kimliği>.<gövde>') hex; 5 dakikadan eski veya tekrar eden olaylar reddedilir.", "docs": "",
     "fields": [F("site_url", "Site adresi", placeholder="https://sitem.com"), F("orders_endpoint", "Sipariş JSON uç noktası", required=False, placeholder="https://sitem.com/api/orders"),
                F("api_token", "API belirteci (Bearer)", True, required=False), F("webhook_secret", "Webhook gizli anahtarı", True, required=False)],
     "agent": {"name": "Özel Web Sitesi Ajanı", "expertise": "Kendi web sitenizin sağlığı, SEO özeti ve site siparişleri",
               "ops": [O("site.inspect", "Siteyi denetle", "read", live=True, sched=True, desc="Tarayıcıyla açar: başlık, açıklama, hız, kırık bağlantı, CAPTCHA tespiti"),
                       O("orders.check", "Site siparişlerini kontrol et", "read", live=True, sched=True), O("orders.lookup", "Sipariş sorgula", "read", live=True)], "handoff": ["cargo", "crm"]}},
    # ---- Kargo ----
    {"slug": "cargo", "name": "Kargo Entegrasyonu", "category": "logistics", "icon": "truck", "color": "#FACC15", "auth": "Kargo firması API bilgileri",
     "methods": ["api", "browser"], "live_support": "none",
     "live_note": "Kargo firması (Yurtiçi, Aras, MNG, PTT…) API bağlayıcısı henüz yazılmadı. Gönderi hazırlama siparişlerden gerçek veriyle yapılır; gönderi açma/barkod canlı uygulanamaz. Panel okuma tarayıcıyla yapılabilir.",
     "limits": "Her kargo firmasının kurumsal müşteri sözleşmesi ve kendi API'si (çoğu SOAP) vardır.", "docs": "",
     "fields": [F("carrier", "Kargo firması", required=False, placeholder="Yurtiçi / Aras / MNG"), F("customer_code", "Müşteri kodu", required=False),
                F("username", "API kullanıcı adı", required=False), F("password", "API şifresi", True, required=False),
                F("panel_url", "Kargo firması kurumsal panel adresi", required=False)],
     "agent": {"name": "Kargo Ajanı", "expertise": "Yeni siparişlerden gönderi hazırlama, barkod ve kargo takibi",
               "ops": [O("shipments.prepare", "Gönderileri hazırla", "draft", sched=True, desc="E-ticaret ajanlarından yeni siparişleri alır, kargo bilgilerini hazırlar"),
                       O("shipment.create", "Gönderi oluştur + barkod al", "write", "high", approval=True, desc="Kargo firmasında gönderi açar (ücretli işlem)"),
                       O("tracking.check", "Kargo durumlarını kontrol et", "read", sched=True), PANEL_OP], "handoff": ["crm"]}},
    # ---- Finans ----
    {"slug": "einvoice", "name": "E-Fatura / E-Arşiv", "category": "finance", "icon": "receipt", "color": "#A78BFA", "auth": "Entegratör API bilgileri",
     "methods": ["api", "browser"], "live_support": "none",
     "live_note": "Özel entegratör (Paraşüt, Logo, Uyumsoft…) API bağlayıcısı henüz yazılmadı; fatura kontrolü bağlı e-ticaret siparişlerinden yapılır, fatura kesme canlı uygulanamaz. Panel okuma tarayıcıyla yapılabilir.",
     "limits": "GİB onaylı özel entegratör hesabı gerekir. Fatura kesme ve iptal her zaman kullanıcı onayı ister.", "docs": "",
     "fields": [F("provider", "Entegratör", required=False, placeholder="Paraşüt / Logo / Uyumsoft"), F("username", "Kullanıcı adı", required=False), F("password", "Şifre / API anahtarı", True, required=False),
                F("panel_url", "Entegratör paneli adresi", required=False)],
     "agent": {"name": "E-Fatura Ajanı", "expertise": "Siparişlerden e-fatura/e-arşiv taslağı, fatura kontrolü",
               "ops": [O("invoices.check", "Faturaları kontrol et", "read", sched=True, desc="Faturası kesilmemiş siparişleri bulur"),
                       O("invoice.issue", "Fatura kes", "write", "critical", approval=True), O("invoice.cancel", "Fatura iptal et", "write", "critical", approval=True), PANEL_OP], "handoff": []}},
    {"slug": "payments", "name": "Ödeme Sistemleri", "category": "finance", "icon": "stripe", "color": "#635BFF", "auth": "Stripe gizli anahtarı",
     "methods": ["api"], "live_support": "partial",
     "live_note": "Canlı: Stripe bakiye ve son ödemeler (salt okunur). iyzico / PayTR bağlayıcısı henüz yok. Para hareketleri her zaman onay ister.",
     "limits": "Önce kısıtlı (restricted) Stripe anahtarı kullanın: yalnızca okuma izni yeterli.", "docs": "https://docs.stripe.com/api",
     "fields": [F("stripe_secret_key", "Stripe gizli / kısıtlı anahtar", True, placeholder="rk_live_… / sk_test_…")],
     "agent": {"name": "Ödeme Sistemleri Ajanı", "expertise": "Ödeme mutabakatı, başarısız ödemeler, iade talepleri",
               "ops": [O("payments.reconcile", "Ödemeleri kontrol et", "read", live=True, sched=True, desc="Bakiye, son ödemeler, başarısız işlemler"),
                       O("refund.issue", "Para iadesi yap", "write", "critical", approval=True)], "handoff": ["crm"]}},
    # ---- Ofis / diğer (bağlantı kartı; uzman ajanı yok) ----
    {"slug": "google_sheets", "name": "Google Sheets", "category": "office", "icon": "googlesheets", "color": "#34A853", "auth": "Google OAuth",
     "methods": ["oauth", "api"], "live_support": "none", "oauth": {**GOOGLE_OAUTH, "scopes": "https://www.googleapis.com/auth/spreadsheets"},
     "live_note": "OAuth akışı hazır; rapor dışa aktarma bağlayıcısı henüz yazılmadı.", "limits": "Google Cloud projesinde OAuth istemcisi gerekir.", "docs": "",
     "fields": OAUTH_FIELDS, "agent": None},
    {"slug": "notion", "name": "Notion", "category": "office", "icon": "notion", "color": "#FFFFFF", "auth": "Internal integration token",
     "methods": ["api"], "live_support": "none", "live_note": "Bağlantı bilgisi saklanabilir; Notion bağlayıcısı henüz yazılmadı.", "limits": "", "docs": "",
     "fields": [F("token", "Integration token", True, required=False)], "agent": None},
    {"slug": "crm", "name": "Müşteri İlişkileri", "category": "other", "icon": "users", "color": "#22D3EE", "auth": "Dahili (JARVIS veritabanı)",
     "methods": ["internal"], "live_support": "internal",
     "live_note": "Dahili ajan: platform bağlantısı gerekmez; diğer ajanların verileriyle çalışır.", "limits": "", "docs": "", "fields": [],
     "agent": {"name": "Müşteri İlişkileri Ajanı", "expertise": "Müşteri sorularını sipariş verileriyle eşleştirip yanıt taslağı hazırlama",
               "ops": [O("customer.answer_order_question", "Sipariş sorusunu yanıtla", "draft", desc="E-ticaret ajanından sipariş durumunu ister, yanıt taslağı hazırlar, gönderimi onaya sunar"),
                       O("customers.summary", "Müşteri özetini çıkar", "read", sched=True, desc="Açık müşteri konuları ve bekleyen yanıtlar")], "handoff": ["shopify", "woocommerce", "trendyol", "hepsiburada", "custom_site"]}},
    {"slug": "windows_pc", "name": "Windows Bilgisayarım", "category": "other", "icon": "monitor", "color": "#60A5FA", "auth": "Tek kullanımlık kayıt kodu + ajan belirteci",
     "methods": ["desktop", "browser"], "live_support": "real",
     "live_note": "Canlı: bilgisayarınızda çalışan JARVIS Windows ajanı (desktop/agent/jarvis_agent.py) görevleri sırayla alır — izinli klasörlerde dosya listeleme/okuma, URL açma, uygulama başlatma ve açık tarayıcı oturumunuzla panel okuma.",
     "limits": "Bilgisayar açık ve ajan çalışıyor olmalı. Dosya erişimi yalnızca ajana verdiğiniz klasörlerle sınırlı. Uygulama başlatma her zaman onay ister.", "docs": "",
     "fields": [],
     "agent": {"name": "Windows Masaüstü Ajanı", "expertise": "Bilgisayarınızdaki dosyalar, tarayıcı oturumları ve masaüstü uygulamaları",
               "ops": [O("files.list", "Klasördeki dosyaları listele", "read", live=True, desc="İzinli klasörlerden birinde dosya listesi"),
                       O("files.read", "Metin dosyası oku", "read", live=True, desc="İzinli klasördeki küçük metin dosyası (≤200 KB)"),
                       O("browser.open", "Tarayıcıda adres aç", "write", "medium", approval=True, live=True, desc="Onaydan sonra, yalnızca Windows ajanında izin verilen sitelerden birini JARVIS'in NetGuard korumalı penceresinde açar (DNS, yönlendirme ve sayfa içi istekler denetlenir)"),
                       O("app.open", "Uygulama başlat", "write", "high", approval=True, live=True, desc="İzin listesindeki bir masaüstü uygulamasını başlatır")], "handoff": []}},
    {"slug": "rest_api", "name": "Özel REST API", "category": "other", "icon": "plug", "color": "#94A3B8", "auth": "URL + Bearer belirteci",
     "methods": ["rest", "webhook"], "live_support": "real", "live_note": "Canlı: herhangi bir JSON API'ye bağlantı testi (GET). Ajanı yok; ileride eklentilerle kullanılır.",
     "limits": "Webhook imzası: X-Jarvis-Timestamp (unix sn), X-Jarvis-Event-Id (benzersiz) ve X-Jarvis-Signature = HMAC-SHA256(gizli anahtar, '<zaman>.<olay kimliği>.<gövde>') hex; 5 dakikadan eski veya tekrar eden olaylar reddedilir.", "docs": "", "fields": [F("base_url", "Temel adres", placeholder="https://api.ornek.com/v1/health"), F("api_token", "Bearer belirteci", True, required=False),
                F("webhook_secret", "Webhook gizli anahtarı", True, required=False)], "agent": None},
]

BY_SLUG = {p["slug"]: p for p in PLATFORMS}
AGENTS = {p["slug"]: p["agent"] for p in PLATFORMS if p.get("agent")}
ECOMMERCE = ["shopify", "woocommerce", "trendyol", "hepsiburada", "custom_site"]
DESKTOP_ONLY = {"windows_pc"}
# least privilege: ops that expose customer PII, private messages, panel pages or PC files run for admins only
ADMIN_ONLY_OPS = {"customers.read", "orders.lookup", "inbox.check", "customer.answer_order_question", "panel.read",
                  "files.list", "files.read", "browser.open", "app.open"}
URL_FIELDS = {"site_url", "orders_endpoint", "base_url", "panel_url"}
# which stored secret signs each platform's webhooks (Meta signs with the app secret)
WEBHOOK_SECRET_KEYS = {"instagram": ("app_secret", "client_secret"), "facebook": ("app_secret", "client_secret"), "whatsapp": ("app_secret",),
                       "shopify": ("webhook_secret",), "woocommerce": ("webhook_secret",), "custom_site": ("webhook_secret",), "rest_api": ("webhook_secret",)}


def admin_only(op: OpDef) -> bool:
    return op.kind == "write" or op.key in ADMIN_ONLY_OPS
CATEGORY_NAME = dict(CATEGORIES)


def op_def(agent_slug: str, op: str) -> OpDef | None:
    agent = AGENTS.get(agent_slug)
    return next((o for o in agent["ops"] if o.key == op), None) if agent else None


def default_instructions(slug: str) -> str:
    a = AGENTS[slug]
    return (f"Sen RAMADAN J.A.R.V.I.S.'in {a['name']}sın. Uzmanlığın: {a['expertise']}. Yalnızca kendi platformundaki verilerle ve sana verilen "
            "görevlerle çalış. Türkçe, kısa ve net raporla. Bilmediğin veriyi uydurma. Para, bütçe, iade, iptal, fatura veya müşteriye bağlayıcı "
            "taahhüt içeren hiçbir işlemi kendin yapma; yalnızca öneri hazırla, karar kullanıcıya aittir.")
