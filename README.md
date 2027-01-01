# Burgos Restoran Yorumları

UNESCO projesi kapsamında Burgos (İspanya) restoranlarının TripAdvisor yorumları, puanları ve tarihleri işlenir.

TripAdvisor, Selenium ile açılan tarayıcıyı engellediği için sayfalar elle indirilir. `html_scraper.py` kaydedilen HTML dosyalarını Selenium ile açar, yorumları çıkarır ve Pandas ile temizler.

## Kurulum

Python 3 ve Google Chrome gerekir.

```
pip install -r requirements.txt
```

## Kullanım

1. tripadvisor.com üzerinde restoran sayfasını açın ve `Ctrl + S` ile kaydedin.
2. Dosyaları `pages/` klasörüne koyun.
3. Kodu çalıştırın:

```
python html_scraper.py
```

## Temizleme

- HTML etiketleri ve gereksiz boşluklar silinir.
- Puanlar 1-5 arası tam sayıya, tarihler standart biçime çevrilir.
- Puanı veya yorumu boş satırlar ve tekrarlar silinir.

## Çıktılar (`data/`)

- `raw_reviews.csv`: ham veri
- `burgos_reviews.csv`, `burgos_reviews.xlsx`: temiz veri

## Dosyalar

- `html_scraper.py`: kaydedilen sayfalardan veri çıkarma ve temizleme
- `scraper.py`: canlı siteden çekme denemesi (bot koruması nedeniyle engellendi)

## Not

TripAdvisor kullanım koşulları otomatik veri toplamayı kısıtlar. Proje ders amaçlıdır ve kullanıcı adı toplamaz.
