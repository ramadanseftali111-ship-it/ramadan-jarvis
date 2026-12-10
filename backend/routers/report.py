from fastapi import APIRouter, HTTPException

from models.report import (
    ArchitectureEdge,
    ArchitectureNode,
    MockService,
    ReportEnvelope,
    ReportSection,
    RiskItem,
    RoadmapPhase,
)

router = APIRouter(prefix="/report", tags=["report"])


SECTIONS = [
    ReportSection(
        slug="ai-memory", number=1, title="Yapay Zekâ & Hafıza", eyebrow="KOGNİTİF ÇEKİRDEK", score=94,
        feasibility="Seviye 1 · Doğrudan API", summary="Birden fazla modeli tek orkestrasyon katmanında birleştirip kalıcı, aranabilir hafıza oluşturabiliriz.",
        direct="LLM API'leri, konuşma geçmişi, kullanıcı profili ve görev bağlamı doğrudan kurulabilir.",
        integration="Vektör arama için Qdrant / pgvector; olay hafızası için MongoDB veya PostgreSQL eklenir.",
        external="Model kullanımında seçilen sağlayıcıya göre token, depolama ve embedding maliyeti oluşur.",
        custom="Model yönlendirme, hafıza yazma politikası ve geri çağırma skoru özel yazılım ister.",
        limits="Model halüsinasyonu ve sınırlı bağlam penceresi tamamen ortadan kaldırılamaz; kaynak gösterimi gerekir.",
        bullets=["Kısa dönem sohbet bağlamı", "Tercih ve profil hafızası", "Görev / olay günlüğü", "Birden fazla model için yönlendirici"],
        recommendation="İlk sürümde tek bir ana model + açık rıza ile hafıza yazma politikası önerilir.", cost="Başlangıç: düşük · Kullanım: token + vektör depolama"),
    ReportSection(
        slug="plugins", number=2, title="Eklentiler & Uygulamalar", eyebrow="YETENEK KATMANI", score=88,
        feasibility="Seviye 2 · Entegrasyon gerekli", summary="Her yeteneği versioned manifest ile tanımlayan güvenli bir eklenti kataloğu tasarlanabilir.",
        direct="REST API, webhook, OAuth ve görev şemaları için ortak bir adapter arayüzü kurulabilir.",
        integration="Google, Firebase, kargo, CRM ve reklam kanalları kendi kimlik doğrulama akışlarıyla bağlanır.",
        external="Bazı servisler ücretli plan, rate limit ve uygulama incelemesi gerektirir.",
        custom="Jarvis'in eklentiyi keşfetmesi, yetki kapsamını anlaması ve hata toleransı özel yazılımdır.",
        limits="Her servis aynı veri kalitesini veya webhook garantisini sunmaz; değişen API'ler izlenmelidir.",
        bullets=["Manifest tabanlı yetenek kaydı", "OAuth kapsamı ve secret vault", "Webhook + polling fallback", "Versiyonlama ve kapatma anahtarı"],
        recommendation="Eklentileri önce salt-okunur izinlerle başlatıp yazma izinlerini ayrı onaya bağlayın.", cost="Orta · Servis başına bakım yükü"),
    ReportSection(
        slug="windows-control", number=3, title="Windows Kontrolü", eyebrow="YEREL AJAN", score=76,
        feasibility="Seviye 3 · Özel script & agent", summary="Windows companion agent, kontrol düzlemi ile bilgisayar arasında güvenli ve onaylı bir köprü olabilir.",
        direct="Dosya okuma, izinli program başlatma ve tarayıcı otomasyonu yerel ajanla yapılabilir.",
        integration="UI Automation, Playwright, PowerShell ve güvenli IPC katmanları eklenir.",
        external="Kod imzalama sertifikası, Windows politikaları ve isteğe bağlı uzaktan erişim altyapısı gerekir.",
        custom="Aksiyon allow-list'i, risk puanı, geri alma ve denetim günlüğü özel geliştirilmelidir.",
        limits="Kapalı bilgisayarda yerel ekran işlemleri sürdürülemez; bulut yalnızca kuyruk ve planlama yapabilir.",
        bullets=["Loopback / outbound bağlantı", "Dosya kökü kısıtlaması", "Semantik UI Automation", "Görünür onay ve kill switch"],
        recommendation="İlk milestone sadece okuma + önizleme olsun; yazma ve process kontrolü sonradan açılmalı.", cost="Orta-yüksek · Windows güvenlik testi şart"),
    ReportSection(
        slug="self-improvement", number=4, title="Kendini Geliştirme", eyebrow="GÜVENLİ EVRİM", score=61,
        feasibility="Seviye 4 · Sandbox gerekli", summary="Jarvis kod önerip test çalıştırabilir; üretime alma kararı her zaman insan kontrollü kalmalıdır.",
        direct="Dosya inceleme, issue planlama, patch önerisi ve test raporu üretimi yapılabilir.",
        integration="Sandbox container, branch/PR akışı ve CI testleri geliştirme döngüsüne eklenir.",
        external="CI dakika limitleri, sandbox çalıştırma ve model kullanım maliyetleri oluşabilir.",
        custom="Kod değişikliği onay akışı, diff inceleme, rollback ve policy engine özel yazılımdır.",
        limits="Tam otonom self-rewriting güvenli değildir; bilinmeyen yan etki ve credential sızıntısı riski vardır.",
        bullets=["Plan → patch → test döngüsü", "İzole çalışma alanı", "İnsan onaylı merge", "Otomatik rollback"],
        recommendation="Jarvis kodu kendi başına deploy etmesin; PR açsın, kanıt üretsin ve onay beklesin.", cost="Yüksek · Sandbox + CI + gözden geçirme"),
    ReportSection(
        slug="ecommerce", number=5, title="E-Ticaret Otomasyonu", eyebrow="OPERASYON MERKEZİ", score=83,
        feasibility="Seviye 2 · Entegrasyon gerekli", summary="Sipariş, müşteri teyidi, kargo ve reklam araştırması tek bir olay omurgasında birleştirilebilir.",
        direct="Firebase sipariş dinleme, durum paneli, görev kuyruğu ve rapor özetleri kurulabilir.",
        integration="CRM, çağrı sağlayıcıları, kargo API'leri, reklam platformları ve iki site adapter'ları eklenir.",
        external="Telefon, kargo, reklam ve Firebase kullanımının ayrı fiyatlandırma ve kota sınırları vardır.",
        custom="İdempotent sipariş akışı, müşteri eşleştirme ve insan onaylı durum geçişleri gerekir.",
        limits="Ödeme, iptal ve iade gibi geri döndürülemez işlerde tam otomasyon yerine onay zorunludur.",
        bullets=["Gerçek zamanlı sipariş olayları", "Müşteri arama kuyruğu", "Kargo / iade takipçisi", "Ürün ve reklam araştırma notları"],
        recommendation="Önce durum senkronizasyonu ve raporlama; finansal aksiyonlar son aşamada.", cost="Orta-yüksek · İşlem hacmine bağlı"),
    ReportSection(
        slug="visual-interface", number=6, title="Görsel Arayüz", eyebrow="KOMUTA KÖPRÜSÜ", score=97,
        feasibility="Seviye 1 · Doğrudan geliştirilebilir", summary="Paylaşılan neon HUD referansındaki sinematik kontrol paneli, modüler widget sistemiyle oluşturulabilir.",
        direct="Dashboard, canlı kartlar, görev ekranı, ses görselleştirici ve responsive navigasyon doğrudan yapılabilir.",
        integration="WebSocket / SSE, kamera akışı ve bildirim servisleri veri katmanına bağlanır.",
        external="Kamera ve ses için tarayıcı izinleri; gerçek zamanlı veriler için backend bağlantısı gerekir.",
        custom="Yeni yetenekleri manifestten panel üreten registry yaklaşımı özel geliştirmedir.",
        limits="Tarayıcı izinleri ve mobil performans, masaüstü HUD deneyimini kısıtlayabilir.",
        bullets=["Sinematik durum merkezi", "Widget registry", "Canlı ses dalga formu", "Masaüstü + mobil düzen"],
        recommendation="Arayüzü yetenek registry'sine bağlayın; her yeni eklenti kendi panel tanımını taşısın.", cost="Düşük-orta · UI kapsamına bağlı"),
    ReportSection(
        slug="architecture", number=7, title="Teknik Altyapı & Sınırlar", eyebrow="SİSTEM TASARIMI", score=89,
        feasibility="Seviye 2 · Sağlam temel gerekli", summary="FastAPI kontrol düzlemi, React HUD, MongoDB ve yerel Windows agent birlikte taşınabilir bir çekirdek sağlar.",
        direct="Vercel frontend, ayrı API worker ve MongoDB/Atlas ile ölçeklenebilir bir başlangıç kurulabilir.",
        integration="Redis queue, WebSocket gateway, secret manager ve gözlemleme araçları zamanla eklenir.",
        external="Bulut, model ve üçüncü taraf servisler seçildikçe aylık kullanım maliyeti doğar.",
        custom="Yetki, olay omurgası, tenant/site izolasyonu ve gözlemleme politikası projeye özgüdür.",
        limits="Ücretsiz katmanlar prototip için yeterli; sürekli ses, yüksek token ve yoğun webhook trafiği için değildir.",
        bullets=["FastAPI + MongoDB", "React + TypeScript HUD", "Windows companion", "Vercel + worker ayrımı"],
        recommendation="API anahtarlarını frontend'e koymayın; tüm dış çağrıları kontrol düzleminden geçirin.", cost="Başlangıç: düşük · Büyüdükçe kullanım bazlı"),
    ReportSection(
        slug="project-management", number=8, title="Proje Yönetimi", eyebrow="KONTROLLÜ İLERLEME", score=95,
        feasibility="Seviye 1 · Aşamalı geliştirilebilir", summary="Her faz ölçülebilir kabul kriterleri, test kanıtı ve taşınabilir konfigürasyonla ilerletilebilir.",
        direct="Roadmap, görev günlüğü, test raporları, changelog ve taşınabilir export yapısı kurulabilir.",
        integration="GitHub, CI/CD, issue tracker ve hata gözlemleme servisleri bağlanabilir.",
        external="CI dakika, hata izleme ve ekip araçlarının ücretsiz plan sınırları vardır.",
        custom="Yetenek bazlı kabul kriterleri ve risk matrisi projenin kendi işletim sistemidir.",
        limits="Hiçbir otomasyon gerçek kullanıcı kabul testinin yerini tutmaz; canlıya geçişte manuel kapı gerekir.",
        bullets=["Faz bazlı teslim", "Test kanıtı", "Versioned config", "Taşınabilir agent bundle"],
        recommendation="Her faz sonunda demo + güvenlik kontrolü + rollback provası olmadan yeni yetenek açmayın.", cost="Düşük · Disiplin ve süreç maliyeti"),
]

ARCHITECTURE_NODES = [
    ArchitectureNode(id="hud", title="RAMADAN HUD", subtitle="React / TypeScript", kind="surface"),
    ArchitectureNode(id="api", title="ORKESTRASYON", subtitle="FastAPI + Policy Engine", kind="core"),
    ArchitectureNode(id="memory", title="HAFIZA", subtitle="MongoDB + Vektör katmanı", kind="data"),
    ArchitectureNode(id="plugins", title="YETENEK KAYDI", subtitle="Manifest + Adapter", kind="core"),
    ArchitectureNode(id="agent", title="WINDOWS AJAN", subtitle="Loopback / outbound IPC", kind="local"),
    ArchitectureNode(id="services", title="DIŞ SERVİSLER", subtitle="Firebase · AI · Kargo", kind="external"),
]

ARCHITECTURE_EDGES = [
    ArchitectureEdge(from_id="hud", to_id="api", label="HTTPS / SSE"),
    ArchitectureEdge(from_id="api", to_id="memory", label="context"),
    ArchitectureEdge(from_id="api", to_id="plugins", label="capabilities"),
    ArchitectureEdge(from_id="api", to_id="agent", label="approved actions"),
    ArchitectureEdge(from_id="plugins", to_id="services", label="OAuth / webhooks"),
]

RISKS = [
    RiskItem(id="secrets", title="Kimlik bilgileri", level="YÜKSEK", impact="API anahtarı veya tarayıcı oturumu sızabilir.", mitigation="Secret vault, scope'lu token, redacted audit ve rotasyon."),
    RiskItem(id="autonomy", title="Kontrolsüz otonomi", level="YÜKSEK", impact="Yanlış dosya, sipariş veya kod değişikliği yapılabilir.", mitigation="Allow-list, insan onayı, idempotency ve fail-closed politika."),
    RiskItem(id="model", title="Model yanılgısı", level="ORTA", impact="Yanlış kaynakla güvenilir görünen öneri üretebilir.", mitigation="Kaynak gösterimi, confidence eşiği ve kritik aksiyonlarda onay."),
    RiskItem(id="availability", title="Bağımlılık kesintisi", level="ORTA", impact="Webhook veya model servisi durduğunda akış aksar.", mitigation="Kuyruk, retry sınırı, dead-letter ve manuel operasyon modu."),
]

ROADMAP = [
    RoadmapPhase(id="phase-1", title="Çekirdek Asistan", subtitle="Hafta 1–2 · Okuma ve hafıza", status="ÖNERİLEN İLK FAZ", items=["Tek model gateway + Türkçe sohbet", "Kullanıcı tercihi ve görev hafızası", "Temel HUD + rapor kanıtı", "Auth ve audit iskeleti"]),
    RoadmapPhase(id="phase-2", title="Uygulama & Masaüstü", subtitle="Hafta 3–5 · Kontrollü eylem", status="SONRAKİ", items=["Manifest tabanlı plugin registry", "Windows agent salt-okunur keşif", "Firebase sipariş olayları", "Onay kuyruğu ve kill switch"]),
    RoadmapPhase(id="phase-3", title="Otonom Görevler", subtitle="Hafta 6+ · Kanıtlı otomasyon", status="GÜVENLİK KAPISINDAN SONRA", items=["İnsan onaylı yazma aksiyonları", "Kargo / müşteri operasyon kuyruğu", "Sandbox içinde kod önerisi", "CI kanıtı ve rollback"]),
]

SERVICES = [
    MockService(name="Firebase Firestore & Auth", status="MOCKED / DEMO MODU", detail="Kullanıcı tercihleri ve sipariş olayları için bağlantı noktası hazır; canlı credential bağlı değil.", kind="data"),
    MockService(name="AI API Gateway", status="MOCKED / DEMO MODU", detail="OpenAI / Claude / Gemini yönlendirme katmanı raporda tanımlı; bu önizlemede çağrı yapılmıyor.", kind="ai"),
    MockService(name="Windows OS Agent", status="MOCKED / DEMO MODU", detail="Yerel Python companion için güvenlik sözleşmesi hazır; bu sunucuda cihaz kontrolü çalışmıyor.", kind="local"),
    MockService(name="Ses & Görüntü", status="MOCKED / DEMO MODU", detail="Web Speech ve medya izinleri için UI yüzeyi; mikrofon/kamera akışı aktif değil.", kind="media"),
]

REPORT = ReportEnvelope(
    title="RAMADAN J.A.R.V.I.S.",
    subtitle="Kişisel yapay zekâ sistemi · teknik fizibilite komuta merkezi",
    generated_at="2026-04-16T21:45:00Z",
    overall_score=88,
    readiness="Kademeli olarak uygulanabilir",
    sections=SECTIONS,
    architecture_nodes=ARCHITECTURE_NODES,
    architecture_edges=ARCHITECTURE_EDGES,
    risks=RISKS,
    roadmap=ROADMAP,
    services=SERVICES,
)


@router.get("", response_model=ReportEnvelope)
async def get_report() -> ReportEnvelope:
    return REPORT


@router.get("/sections/{slug}", response_model=ReportSection)
async def get_report_section(slug: str) -> ReportSection:
    for section in SECTIONS:
        if section.slug == slug:
            return section
    raise HTTPException(status_code=404, detail="Rapor bölümü bulunamadı")