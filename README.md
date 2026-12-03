# J.A.R.V.I.S. Mark V — Holografik Masaüstü Yapay Zeka Asistanı `v0.1.0-beta`

![Status](https://img.shields.io/badge/release-v0.1.0--beta-00f0ff?style=flat-square)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-blue?style=flat-square)
![Python](https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-green?style=flat-square)

**J.A.R.V.I.S. Mark V**, Iron Man'deki J.A.R.V.I.S. deneyimini Windows masaüstüne taşıyan; 7/24 sesli uyandırma (`Hey Jarvis`), Mark VII Holografik HUD arayüzü, gerçek zamanlı ses DSP zinciri, ekran/kamera görsel analizi, STEM/akademik çözüm araçları, çoklu yapay zeka konseyi ve 3 seviyeli kod-düzeyi güvenlik duvarı (Guardrails) sunan Türkçe yapay zeka asistanıdır.

> **Beta Notu:** Bu sürüm `v0.1.0-beta` önizleme sürümüdür. Çekirdek sesli kontrol, HUD ve güvenlik mimarisi kararlıdır; API kotaları ve bazı opsiyonel donanım özellikleri (kamera/mikrofon izinleri, BtcTurk/Gmail/Telegram bağlantıları) kullanıcının yerel ortamına bağlıdır.
>
> **Ticari Olmayan Proje Bildirimi:** Bu yazılım, Iron Man evrenindeki J.A.R.V.I.S. konseptinden esinlenilerek geliştirilmiş tamamen ücretsiz, ticari olmayan, kişisel ve eğitim amaçlı açık kaynaklı bir projedir. Marvel / Disney ile herhangi bir resmi bağı yoktur.

---

## Öne Çıkan Özellikler

* **Sesli Kontrol & Mark VII İnterkom DSP:**
  * Eller serbest `"Hey Jarvis"` / `"Hey Friday"` uyandırma, konuşma sonrası kısa devam penceresi, yan konuşma/Discord çakışma koruması ve konuşurken söz kesme (Barge-In).
  * **Google Gemini Stüdyo TTS** (`Charon` / `Kore`) + **Edge Neural TTS** otomatik yedek + holografik interkom DSP (`voice/dsp_chain.py`).
  * Kısa sorularda tek cümlelik net yanıtlar, makale/ödev/belge özetlerinde ise detaylı anlatım sağlayan **Adaptif Konuşma** motoru.
* **Gömülü Mark VII Holografik HUD (`pywebview`):**
  * 4 modlu 3D çekirdek görselleştirici (3D Yüz, Nöral Küre, Ark Reaktörü, Taktik Radar), canlı CPU/RAM/GPU telemetrisi, sistem tepsisi (Tray) arka plan modu ve Always-on-Top Mini-Widget.
* **Çoklu Ajan Konseyi (J.A.R.V.I.S. + F.R.I.D.A.Y. + ULTRON):**
  * Bir karar veya fikri üç farklı yapay zeka perspektifiyle tartışıp ortak sonuca bağlar.
* **Ekran, Kamera & El Jestleri (Vision):**
  * Ekran görüntüsü ve kamera analizi, QR/nesne/devre tarayıcı, MediaPipe el hareketi kontrolü ve Face Guard yüz biyometrisi.
* **Akademik, STEM & Üretkenlik:**
  * SymPy sembolik matematik ve 2B/3B grafik çizimi, PDF/DOCX/TXT özetleyici, sınav geri sayım & çalışma planı, Pomodoro, takvim, ders/toplantı yazmanı, zihin haritası ve çalışma alanı profilleri (`Kodlama`, `Ders`, `Film`, `Oyun`).
* **3 Seviyeli Güvenlik Politikası (`config/policy.yaml` + `core/guardrails.py`):**
  * **ALLOWED:** Saat, hava durumu, haberler, sistem telemetrisi gibi zararsız eylemler doğrudan çalışır.
  * **CONFIRM_REQUIRED:** PC kilitleme/kapatma, e-posta/WhatsApp gönderimi, dosya yazma gibi işlemler açık onay gerektirir.
  * **FORBIDDEN:** Kalıcı dosya silme, kayıt defteri müdahalesi, güvenlik kapatma ve şifre sızdırma kod düzeyinde kesin olarak engellenir.

---

## Sistem Gereksinimleri

* **İşletim Sistemi:** Windows 10 / 11 (64-bit)
* **Python:** Python 3.10 veya üzeri (`PATH`'e ekli)
* **API Anahtarı:** Ücretsiz [Google Gemini API Anahtarı](https://aistudio.google.com/apikey)
* **Donanım:** Mikrofon (sesli komut için); kamera opsiyoneldir.

---

## Hızlı Kurulum (3 Adım)

1. **Depoyu indirin:**
   ```bash
   git clone https://github.com/AliMertAkyurek/J.A.R.V.I.S.-Mark-V---Holografik-Masa-st--Yapay-Zeka-Asistan---Beta-.git
   cd J.A.R.V.I.S.-Mark-V---Holografik-Masa-st--Yapay-Zeka-Asistan---Beta-
   ```

2. **Tek tıkla kurun:**
   `setup.bat` dosyasına çift tıklayın (veya terminalde `setup.bat` çalıştırın).
   Bu işlem otomatik olarak `.venv` sanal ortamını oluşturur, `requirements.txt` paketlerini kurar, `.env` şablonunu hazırlar ve yerel `Jarvis.exe` başlatıcısını derler.

3. **API Anahtarınızı girin ve başlatın:**
   * Oluşan `.env` dosyasına `GEMINI_API_KEY=...` değerini yapıştırın (veya uygulamayı açtıktan sonra sağ üstteki **⚙ Ayarlar** menüsünden girin).
   * **`Jarvis.exe`** veya **`run.bat`** ile başlatın.

---

## Örnek Sesli Komutlar

| Kategori | Örnek Komut |
| :--- | :--- |
| **Günlük** | `"Hey Jarvis saat kaç?"`, `"Hava durumu nasıl?"`, `"Haberleri oku"`, `"Günaydın modu"` |
| **Sistem** | `"Sesi yüzde 50 yap"`, `"Parlaklığı 70 yap"`, `"Kodlama moduna geç"`, `"Bilgisayarı en çok ne yoruyor?"` |
| **Yapay Zeka Konseyi** | `"Yapay zeka konseyini topla: Python mı Rust mı?"` |
| **Akademik & Belge** | `"x^3 - 6*x^2 + 11*x - 6 = 0 denklemini çöz"`, `"Ekrandaki soruyu çöz"`, `"Bu makaleyi özetle"` |
| **Üretkenlik** | `"25 dakikalık pomodoro başlat"`, `"10 dakika sonra hatırlat"`, `"Rahatsız etme modunu aç"` |

---

## Opsiyonel: Çevrimdışı (Offline) Piper Ses Modeli

Uygulama varsayılan olarak **Google Gemini Stüdyo** ve **Edge Neural TTS** kullandığı için ek ses modeli indirmeden doğrudan çalışır. İnternet kesintisinde tamamen çevrimdışı Türkçe ses desteği isterseniz, Piper `tr_TR-fahrettin-medium.onnx` ve `.onnx.json` dosyalarını [HuggingFace Rhasspy Piper Voices](https://huggingface.co/rhasspy/piper-voices) deposundan indirip `voice/models/` klasörüne bırakabilirsiniz.

---

## Testleri Çalıştırma

Tüm güvenlik, yönlendirme, ses/DSP ve özellik regresyon testlerini yerel olarak doğrulamak için:

```bash
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
```

---

## Mimari & Katkı

Proje mimarisi için [ARCHITECTURE.md](ARCHITECTURE.md) dosyasına göz atabilirsiniz. Hata bildirimleri ve öneriler için GitHub Issues açabilirsiniz.

## Lisans

Bu proje [MIT Lisansı](LICENSE) altında sunulmaktadır.
