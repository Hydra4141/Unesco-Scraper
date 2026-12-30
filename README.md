Burgos Restoran Yorumları:

UNESCO projesi kapsamında Burgos (İspanya) restoranlarının TripAdvisor yorumlarını, tarihlerini ve puanlarını Selenium ile toplar, Pandas ile temizler.

Kurulum ve çalıştırma:

```
pip install -r requirements.txt
python scraper.py
```

Python 3 ve Google Chrome gerekir. Doğrulama ekranı çıkarsa tarayıcıda elle tamamlayın.

Temizleme:

- HTML etiketleri ve gereksiz boşluklar silinir.
- Puan ve tarihler standart biçime çevrilir.
- Puanı veya yorumu boş satırlar ve tekrarlar silinir.

Çıktılar (`data/`):

- `raw_reviews.csv`: ham veri
- `burgos_reviews.csv`, `burgos_reviews.xlsx`: temiz veri

Not:

TripAdvisor kullanım koşulları otomatik veri toplamayı kısıtlar. Bu proje yalnızca ders amaçlı, az sayıda sayfa için hazırlanmıştır ve kullanıcı adı toplamaz.
