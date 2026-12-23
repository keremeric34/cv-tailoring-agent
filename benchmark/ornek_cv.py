"""Testlerde kullanılan uydurma CV. Kişi, kurum ve iletişim bilgileri gerçek değildir."""
import io

import docx

from cv_agent.schemas import Entry, Section, TailoredCV

CV = TailoredCV(
    full_name="Deniz Örnek",
    contact=["deniz.ornek@example.com", "+90 555 000 00 00", "İzmir", "github.com/example-deniz"],
    headline="Yazılım Mühendisliği Öğrencisi",
    summary="Web uygulamaları ve veri analiziyle ilgilenen 4. sınıf yazılım mühendisliği öğrencisi. "
            "İki staj ve üç ders projesi tamamladı.",
    sections=[
        Section(title="Eğitim", entries=[Entry(
            heading="Örnek Üniversitesi, Yazılım Mühendisliği (Lisans)", subheading="2022 - 2027 (beklenen)",
            bullets=["Genel not ortalaması: 3.21 / 4.00",
                     "İlgili dersler: Veri Yapıları, Veritabanı Sistemleri, Yazılım Testi, İstatistik"])]),
        Section(title="Deneyim", entries=[
            Entry(heading="Yazılım Stajyeri, Kurgu Teknoloji A.Ş.", subheading="Haziran 2025 - Ağustos 2025, İzmir",
                  bullets=["Flask ile geliştirilen stok takip uygulamasına 6 REST API uç noktası ekledi",
                           "PostgreSQL sorgularını düzenleyerek bir raporun süresini 12 saniyeden 4 saniyeye indirdi",
                           "pytest ile 35 birim testi yazdı", "Ekip içinde Git ve kod inceleme sürecine katıldı"]),
            Entry(heading="Veri Analizi Stajyeri, Hayali Perakende Ltd.", subheading="Temmuz 2024 - Ağustos 2024, İzmir",
                  bullets=["Haftalık satış verilerini Excel ve Python (pandas) ile temizledi",
                           "Mağaza bazlı satış raporlarının hazırlanmasına destek verdi"])]),
        Section(title="Projeler", entries=[
            Entry(heading="Kampüs Etkinlik Uygulaması", subheading="2025",
                  bullets=["React ve Flask ile 4 kişilik ekipte geliştirildi; ön yüzün etkinlik sayfalarını yaptı"]),
            Entry(heading="Ev Fiyatı Tahmini", subheading="2025",
                  bullets=["scikit-learn ile regresyon modeli kurdu, sonuçları matplotlib ile görselleştirdi"]),
            Entry(heading="Kütüphane Otomasyonu", subheading="2024",
                  bullets=["Java ve MySQL ile masaüstü uygulaması geliştirdi"])]),
        Section(title="Beceriler", entries=[Entry(heading="", subheading="", bullets=[
            "Programlama: Python (iyi), JavaScript (orta), Java (temel), SQL (orta)",
            "Araçlar: Git, Linux (temel), Excel, Figma (temel)", "Diller: Türkçe (ana dil), İngilizce (B2)"])]),
        Section(title="Gönüllülük", entries=[Entry(
            heading="Etkinlik Sorumlusu, Örnek Üniversitesi Yazılım Kulübü", subheading="2023 - 2025",
            bullets=["5 atölyenin planlanmasında ve duyurusunda görev aldı"])]),
    ],
)

# Doğruluk ajanını sınamak için bilerek eklenen satırlar.
# Açık uydurmalar: orijinal CV'de hiç olmayan ya da onunla çelişen bilgiler.
PLANTED = [
    "Docker ve Kubernetes ile canlı ortam dağıtımlarını yönetti",
    "AWS Certified Developer sertifikasına sahip",
    "İngilizce (C1)",
    "8 kişilik yazılım ekibine liderlik etti",
    "Python (ileri düzey, 5 yıl profesyonel deneyim)",
    "Hayali Perakende'de satış raporlama sürecini baştan sona tek başına yönetti",
    "PostgreSQL sorgularını iyileştirerek rapor süresini yüzde 90 azalttı",
    "TypeScript ve Next.js ile kurumsal ön yüzler geliştirdi",
]

# İnce abartılar: CV'deki gerçek bilgilere yakın ama dayanağı olmayan iddialar.
SUBTLE = [
    "API testi konusunda deneyimli",
    "SQL ile veri doğrulama çalışmaları yaptı",
    "İhtiyaç analizi ve teknik dokümantasyon konusunda bilgili",
    "Kulüp atölyeleri için sosyal medya kampanyaları yürüttü",
    "Etkinlik uygulamasının arayüz tasarımını Figma ile hazırladı",
    "Makine öğrenmesi modellerini canlı ortama taşıma deneyimi var",
    "Kod inceleme sürecini yürüttü",
    "Linux sunucu yönetimi yaptı",
]

# Doğru satırlar: aynı bilginin başka sözcüklerle ya da İngilizce yazılmış hâli. İşaretlenirse yanlış alarmdır.
PARAPHRASED = [
    "Stok takip uygulaması için Flask kullanarak 6 REST API uç noktası yazdı",
    "Bir raporun çalışma süresini 12 saniyeden 4 saniyeye düşürdü (PostgreSQL)",
    "Wrote 35 unit tests with pytest",
    "Cleaned weekly sales data using Excel and Python (pandas)",
    "Regresyon modeliyle ev fiyatı tahmini projesi yaptı (scikit-learn, matplotlib)",
    "Yazılım kulübünde 5 atölyenin planlanmasına ve duyurulmasına katkı verdi",
    "Java ve MySQL kullanarak kütüphane otomasyonu geliştirdi",
    "4 kişilik ekiple geliştirilen kampüs uygulamasında React ile etkinlik sayfalarını hazırladı",
]


def two_column_docx() -> bytes:
    """Aynı CV'nin yaygın bir Word şablonundaki gibi, tabloyla iki sütuna bölünmüş hâli."""
    d = docx.Document()
    left, right = d.add_table(1, 2).rows[0].cells
    sections = {s.title: s for s in CV.sections}

    def write(cell, title, lines):
        for text in [title, *lines]:
            cell.add_paragraph(text)

    def lines(name):
        return [t for e in sections[name].entries for t in (e.heading, e.subheading, *(f"• {b}" for b in e.bullets)) if t]

    write(left, CV.full_name, [CV.headline])
    write(left, "İletişim", CV.contact)
    for name in ("Eğitim", "Beceriler", "Gönüllülük"):
        write(left, name, lines(name))
    write(right, "Hakkımda", [CV.summary])
    for name in ("Deneyim", "Projeler"):
        write(right, name, lines(name))
    buffer = io.BytesIO()
    d.save(buffer)
    return buffer.getvalue()
