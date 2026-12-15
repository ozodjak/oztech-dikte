# Dikte — Çapraz Platform (macOS + Windows çekirdeği)

Oztech Software tarafından geliştirilen sistem geneli Türkçe sesli dikte uygulamasının
çapraz platform sürümü (v2.1.1). Windows'taki mevcut Dikte uygulaması ve setup'ı bu projeden etkilenmez.

## Bu sürümde ne var?

- **Yerel dikte:** Whisper `large-v3-turbo` (ilk açılışta internetten indirilir, ~1,6 GB; CPU/GPU).
- **API ile dikte (bulut) — isteğe bağlı:** DeepSeek ASR, Groq Whisper, OpenAI (`gpt-transcribe`),
  OpenRouter (tarayıcıdan **OAuth PKCE** girişi veya API anahtarı) ve OpenAI uyumlu özel sunucu.
- **Dikte modu:**
  - `Otomatik (yerel öncelikli, gerekirse API)` — önce yerel model; yoksa/hazır değilse veya
    başarısız olursa (ayar açıksa) API'ye geçer.
  - `Yalnızca yerel (çevrimdışı)` — ses hiçbir zaman cihazdan çıkmaz; API yedekleme/temizleme kullanılmaz.
  - `Yalnızca API (bulut)` — yerel model hiç kullanılmaz (RAM'de yüklenmez).
- **Temizleme:** hızlı Türkçe yazım kuralları + (Apple Silicon'da indirildiyse) yerel Qwen3 4B
  (MPS/float16, ~8 GB, 16 GB+ RAM önerilir). Yerel model yoksa/kullanılamıyorsa ve mod "Yalnızca yerel"
  değilse, ayar açıksa sağlayıcının sohbet modeliyle **API ile temizleme** yapılır.
- **Güvenli anahtar saklama:** API anahtarları işletim sisteminin kasasında tutulur
  (macOS Anahtar Zinciri / Windows Kimlik Bilgileri / Linux Secret Service; `keyring`).
  Ayar dosyasına yazılmaz. Ayarlar'da "Bağlantıyı test et" düğmesi vardır.
- **İlk kurulum seçimi:** Model indirme penceresinde "Yerel modeli indir ve başla" veya
  "Sadece API ile başla" seçilebilir. Intel macOS'ta PyTorch wheel'i olmadığı için yerel Qwen
  seçeneği gösterilmez; hızlı kurallar/API kullanılır.
- Küresel kısayol (varsayılan macOS `Ctrl+Alt+Space`, Windows `Ctrl+Space`), otomatik yapıştırma,
  dikte geçmişi, ayarlar, sistem tepsisi/menü çubuğu, tek kopya çalışma.
- Setup içinde model yoktur; modeller ilk açılışta indirilir (kurulum paketi küçük kalır).

## GitHub Actions ile derleme

`.github/workflows/build-macos.yml` — `main` dalına push veya **Actions → Build macOS (Intel + Apple Silicon) → Run workflow**:

- `macos-latest` → Apple Silicon (arm64), Python 3.12, torch/transformers + Qwen3 desteği paketli
- `macos-15-intel` → Intel (x86_64), Python 3.11, yerel Qwen paketlenmez

Çıktılar (artifact): `Dikte-macOS-arm64.dmg/.zip` ve `Dikte-macOS-x64.dmg/.zip`.
Derleme imzasız/notarize edilmemiştir; ilk açılışta macOS'a göre **Sağ tık → Aç** veya
**Sistem Ayarları → Gizlilik ve Güvenlik → Yine de Aç** gerekir. "Hasarlı" derse:
`xattr -dr com.apple.quarantine /Applications/Dikte.app`

## Arkadaşınız için ilk açılış notları (macOS)

1. `.dmg` içindeki `Dikte.app`'i `Applications` klasörüne sürükleyin (DMG içinden çalıştırmayın).
2. Terminal'e sürüklemeyin; Finder'da `Applications` içinden açın.
3. İlk açılışta model indirme penceresi çıkar:
   - Yerel kullanım: **Yerel modeli indir ve başla** (Whisper ~1,6 GB; 16 GB+ RAM'de Qwen3 ~8 GB isteğe bağlı).
   - Sadece API: **Sadece API ile başla** → uygulama açılınca **Ayarlar → API** bölümünden sağlayıcı/anahtar girin.
4. macOS izinleri:
   - **Mikrofon:** ilk kayıtta izin istenir.
   - **Erişilebilirlik:** Sistem Ayarları → Gizlilik ve Güvenlik → Erişilebilirlik → Dikte'yi açın.
5. `Ctrl+Alt+Space` ile kaydı başlatın, konuşun, tekrar basın (veya susun); metin imlecin olduğu yere yapıştırılır.
6. Güncellemede eski sürümün üzerine kurmak yeterli; indirilmiş modeller aynı klasörde kalır.

## macOS 26 (Tahoe) notu

macOS 26.2'de pynput'un klavye dinleyicisi kendi arka plan iş parçacığında HIToolbox/TSM çağırınca
uygulama `SIGTRAP / dispatch_assert_queue_fail` ile çöküyordu. Bu nedenle macOS'ta küresel kısayollar
pynput yerine ana iş parçacığındaki AppKit `NSEvent` izleyicileriyle, Cmd+V yapıştırma ise doğrudan
Quartz `CGEvent` ile yapılır. Kısayol için **Erişilebilirlik** izni zorunludur; izin verildikten sonra
uygulamayı yeniden başlatmak gerekebilir.

## Yerel testler

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
```

- `tests/test_api_stt.py`: DeepSeek/Groq/OpenAI/OpenRouter istekleri, hata çevirisi, maliyet, OAuth PKCE (sahte sunucular).
- `tests/test_model_manager.py`: model kataloğu, indirme, Range ile devam, boyut doğrulama, disk kontrolü.
- `tests/test_router.py`: yerel/API mod yönlendirmesi, API yapılandırma kuralları, temizleme seçimi, API metin düzeltme.

## API notları (15 Aralık 2026 araştırması, ayrıntı: `docs/API_RESEARCH.md`)

- DeepSeek ASR: `POST https://api.deepseek.com/v1/tools/asr`, WAV/Ogg, ≤120 sn / ≤8 MiB, API anahtarı.
- Groq: `whisper-large-v3-turbo` ~0,04 $/saat (her istek en az 10 sn ücretli).
- OpenAI: önerilen güncel model `gpt-transcribe` (~0,27 $/saat); eski `whisper-1` / `gpt-4o-mini-transcribe` 26 Şubat 2027'de kapanıyor.
- OpenRouter: `/api/v1/audio/transcriptions`, OAuth PKCE + çoklu STT modeli.
- API anahtarı yalnızca sağlayıcıda OAuth destekliyor; diğerleri API anahtarıyla çalışır.

## Yol haritası

1. Düzeltme modu: seçili/yazılı metni yerel veya API ile düzeltme ekranı.
2. Linux (AppImage/.deb) ve Windows hafif setup (modelleri ilk açılışta indiren).
3. macOS imzalama/notarizasyon (Apple Developer hesabıyla) ve otomatik güncelleme.

