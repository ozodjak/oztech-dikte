# Dikte — Çapraz Platform (macOS test sürümü)

Oztech Software tarafından geliştirilen sistem geneli Türkçe sesli dikte uygulamasının
macOS (Apple Silicon + Intel) test sürümü. Windows'taki mevcut Dikte uygulaması ve setup'ı
bu projeden etkilenmez.

## Bu test sürümünde ne var?

- Yerel dikte: Whisper `large-v3-turbo` (ilk açılışta internetten indirilir, ~1,6 GB).
- Küresel kısayol (varsayılan `Ctrl+Alt+Space`) ve otomatik yapıştırma (Cmd+V) — macOS'ta
  **Sistem Ayarları → Gizlilik ve Güvenlik → Erişilebilirlik** izni gerekir.
- Hızlı Türkçe yazım kuralları (kural motoru).
- **Apple Silicon (M2+)**: isteğe bağlı yerel Qwen3 4B temizleme modeli (ilk açılışta ~8 GB indirilir, MPS/float16; 16 GB+ bellek önerilir). Intel sürümünde PyTorch wheel'i olmadığı için yerel temizleme yoktur; hızlı kurallar/API kullanılır.
- Dikte geçmişi, ayarlar, sistem tepsisi (menü çubuğu), tek kopya çalışma.
- Setup içinde model yoktur; modeller ilk açılışta indirilir (kurulum paketi küçük kalır).
- API dikte katmanı (DeepSeek, Groq, OpenAI, OpenRouter + OAuth PKCE) çekirdekte hazır ve
  test edilmiştir; arayüz entegrasyonu ve düzeltme modu sonraki adımdadır.

## GitHub Actions ile derleme

Depoda `.github/workflows/build-macos.yml` vardır. `main` dalına push veya
**Actions → Build macOS (Intel + Apple Silicon) → Run workflow** ile iki mimari için de derleme başlar:

- `macos-15` → Apple Silicon (arm64), Python 3.12
- `macos-15-intel` → Intel (x86_64), Python 3.11

Çıktılar (artifact): `Dikte-macOS-arm64.dmg/.zip` ve `Dikte-macOS-x64.dmg/.zip`.
Derleme imzasız/notarize edilmemiştir; ilk açılışta **Sağ tık → Aç** gerekir.

## Arkadaşınız için ilk açılış notları (macOS)

1. `.dmg` içindeki `Dikte.app`'i `Applications` klasörüne sürükleyin.
2. Uygulamaya **Sağ tık → Aç** deyin (imzasız olduğu için).
3. İlk açılışta model indirme penceresi çıkar; Whisper (~1,6 GB) indirilir.
   İsteğe bağlı Qwen3 4B (~8 GB) yalnızca 16 GB+ RAM varsa işaretlenmeli.
4. macOS izinleri:
   - **Mikrofon:** ilk kayıtta izin istenir.
   - **Erişilebilirlik:** Sistem Ayarları → Gizlilik ve Güvenlik → Erişilebilirlik → Dikte'yi açın
     (küresel kısayol ve otomatik yapıştırma için).
5. `Ctrl+Alt+Space` ile kaydı başlatın, konuşun, tekrar basın (veya susun); metin imlecin olduğu yere yapışır.

## Yerel testler

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
```

- `tests/test_api_stt.py`: DeepSeek/Groq/OpenAI/OpenRouter istekleri, hata çevirisi, maliyet, OAuth PKCE (sahte sunucular).
- `tests/test_model_manager.py`: model kataloğu, indirme, Range ile devam, boyut doğrulama, disk kontrolü.

## Yol haritası

1. API arayüzü (sağlayıcı seçimi, anahtar kasası, OAuth düğmesi) + yerel öncelikli otomatik API yedeği.
2. Düzeltme modu: seçili/yazılı metni yerel veya API ile düzeltme.
3. Yerel Qwen3 4B temizleme (Apple Silicon'da MPS/float16; 16 GB+ bellek).
4. Linux (AppImage/.deb) ve Windows hafif setup (modelleri ilk açılışta indiren).
