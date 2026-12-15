# API ile Dikte — Araştırma Notları (15 Aralık 2026)

Amaç: Düşük donanımlı bilgisayarlarda yerel model indirmeden/çalıştırmadan dikte yapabilmek.
API modu isteğe bağlıdır; varsayılan yerel mod olarak kalır. Anahtarlar OS güvenli kasasında saklanır.

## Sağlayıcı karşılaştırması

| Sağlayıcı / model | Dikte API'si | Fiyat (dk başına) | Fiyat (saat başına) | Limitler | Kimlik doğrulama |
|---|---|---|---|---|---|
| **DeepSeek ASR** (`/v1/tools/asr`) | Var (13 Kasım 2026'da eklendi) | ~$0,0019 | **$0,116** (şu an %50 indirimle **$0,058**) | 16-bit PCM WAV / Ogg Opus, en fazla **120 sn**, **8 MiB**, dil otomatik (Türkçe dahil 21 dil), zaman damgası yok | API anahtarı; OAuth yok |
| **Groq Whisper Large v3 Turbo** | Var (OpenAI uyumlu `/audio/transcriptions`) | ~$0,00067 | **$0,04** | 10 sn minimum ücretlendirme; 25 MB (ücretsiz) / 100 MB (geliştirici); 99+ dil; 25 MB dosya | API anahtarı; OAuth yok |
| **Groq Whisper Large v3** | Var | ~$0,00185 | $0,111 | Aynı; çeviri de yapar | API anahtarı |
| **OpenAI `gpt-transcribe`** | Var (`/v1/audio/transcriptions`) | **$0,0045** | **$0,27** | 25 MB; güncel önerilen model | API anahtarı; OAuth yok |
| **OpenRouter** (Whisper, GPT Transcribe, Qwen3-ASR, Voxtral…) | Var (`/api/v1/audio/transcriptions`) | Modele göre değişir | Sağlayıcı fiyatı + platform payı | Modele göre; 25 MB | **API anahtarı veya OAuth PKCE** |
| OpenAI `gpt-4o-mini-transcribe` | Var | ~$0,003 | ~$0,18 | **26 Şubat 2027'de kapanıyor** — yeni entegrasyonda kullanılmamalı | API anahtarı |
| OpenAI `whisper-1` | Var | $0,006 | $0,36 | **26 Şubat 2027'de kapanıyor** | API anahtarı |
| Google Gemini Transcribe 1 | Var (Aralık 2026) | ~$0,0032 | ~$0,19 | Ücretsiz kota var; 8 saate kadar dosya, 93 dil | API anahtarı |

Not: Fiyatlar 15 Aralık 2026'da yayınlanan resmî dokümanlara göre listelenmiştir; değişebilir.
DeepSeek'in %50 indirimi "sınırlı süreli" olup bitiş tarihi açıklanmamıştır; hesaplamalarda liste fiyatı da saklanır.

## Kritik bulgular

1. **DeepSeek API artık konuşma tanıma yapıyor.** `POST https://api.deepseek.com/v1/tools/asr`, `file` alanında 16-bit PCM WAV veya Ogg Opus alır. Türkçe desteklenen 21 dil arasındadır. Dil parametresi yoktur (otomatik algılanır). Cevap: `{request_id, text, duration_ms}`. 120 sn / 8 MiB sınırı nedeniyle 16 kHz mono WAV kullanılmalıdır (120 sn ≈ 3,84 MB). Tek seferlik dikte için fazlasıyla yeterlidir.
2. **En ucuz seçenek Groq Whisper Large v3 Turbo:** saatte $0,04, ancak her istek en az 10 sn ücretlendirilir. Kısa dikte anında yapılacağı için bu koşul sorun değildir.
3. **OpenAI'da doğru model `gpt-transcribe`** ($0,27/saat). Eski `whisper-1`, `gpt-4o-transcribe` ve `gpt-4o-mini-transcribe` 26 Şubat 2027'de kapatılıyor; bu yüzden varsayılan OpenAI modeli `gpt-transcribe` yapılmalıdır.
4. **OAuth:** DeepSeek, OpenAI ve Groq API'lerinde kullanıcı OAuth akışı yoktur; yalnızca API anahtarı kullanılır. **OpenRouter'ın OAuth PKCE akışı vardır:** kullanıcı tarayıcıda OpenRouter hesabıyla giriş yapar, uygulama kullanıcıya ait bir OpenRouter API anahtarı alır; bu anahtarla OpenRouter'ın `/api/v1/audio/transcriptions` uç noktasından Whisper, GPT Transcribe, Qwen3-ASR, Voxtral gibi modeller kullanılabilir. OAuth'ta uygulama kullanıcının parolasını görmez.
5. **Düşük donanım için sihirbaz:** Kullanıcı "API (bulut)" seçerse Whisper modeli hiç indirilmez; yerel temizleme kapalıysa hiç model indirilmez. Yalnızca hızlı kurallar çalışır. Yerel temizleme istenirse Qwen3 4B sonradan indirilebilir.

## Önerilen sağlayıcı ön ayarları (ilk sürüm)

| Ön ayar | Varsayılan model | Kimlik doğrulama |
|---|---|---|
| **DeepSeek** (mevcut kullanıcılar için tanıdık) | `deepseek-asr` | API anahtarı |
| **Groq** (en ucuz) | `whisper-large-v3-turbo` | API anahtarı |
| **OpenAI** | `gpt-transcribe` | API anahtarı |
| **OpenRouter** (OAuth PKCE + çoklu model) | `openai/whisper-large-v3-turbo` | OAuth PKCE veya API anahtarı |
| **Özel (OpenAI uyumlu)** | kullanıcı girer | isteğe bağlı anahtar |

## Kaynaklar

- DeepSeek ASR rehberi: https://api-docs.deepseek.com/guides/asr
- DeepSeek fiyatlandırma: https://api-docs.deepseek.com/quick_start/pricing
- Groq Speech-to-Text: https://console.groq.com/docs/speech-to-text
- Groq Whisper Large v3 Turbo: https://console.groq.com/docs/model/whisper-large-v3-turbo
- OpenAI fiyatlandırma: https://developers.openai.com/api/docs/pricing
- OpenAI transkripsiyon rehberi: https://developers.openai.com/api/docs/guides/transcription
- OpenRouter Speech-to-Text: https://openrouter.ai/docs/guides/overview/multimodal/stt
- OpenRouter OAuth PKCE: https://openrouter.ai/docs/guides/overview/auth/oauth
- Gemini Transcribe: https://ai.google.dev/gemini-api/docs/transcribe
