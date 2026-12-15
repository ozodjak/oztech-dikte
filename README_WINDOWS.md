# Dikte — Sistem Geneli Türkçe Sesli Dikte

Konuştuğunuzu **her uygulamada** anında yazıya döken, tamamen yerel çalışan Windows dikte uygulaması.
Not Defteri, Word, tarayıcı, e-posta, WhatsApp Web, ChatGPT/Claude/Gemini gibi yapay zekâ sohbet kutuları…
Neresi olursa olsun: kısayola basın, konuşun, metin imlecin bulunduğu yere yapışsın.

- **Kısayol:** `Ctrl+Space` (başlat / durdur)
- **Konuşma tanıma:** Whisper `large-v3-turbo` — bu bilgisayarda NVIDIA RTX 3090 (CUDA) üzerinde, çevrimdışı
- **Temizleme:** Yerel yapay zekâ (Qwen3 4B Instruct) + hızlı Türkçe yazım kuralları + özel sözcük sözlüğü — dolgu sözcüklerini ve tekrarları ayıklar, noktalamayı ve yanlış duyulmuş özel adları düzeltir
- **Gizlilik:** Ses kaydı ve metinler bilgisayardan çıkmaz; internet, hesap veya API anahtarı gerekmez

---

## 1. Başlatma

Masaüstündeki **Dikte** kısayoluna çift tıklayın. Kısayol, paketlenmiş uygulamayı başlatır:

```
C:\Users\Ahmet\Desktop\01-Projeler\Dikte\dist\Dikte\Dikte.exe
```

- `Dikte.exe` tek başına değil, yanındaki `_internal` klasörü ve `models` klasörüyle birlikte taşınmalıdır.
- Uygulama simgesi Oztech logosudur (`assets/icon.png` → çok boyutlu `assets/icon.ico`); hem exe dosyasının hem pencere/tepsi/görev çubuğu simgesi bu dosyadan gelir.
- İlk açılışta konuşma modeli (yaklaşık 4–7 saniye), ardından temizleme modeli (yaklaşık 10–13 saniye) belleğe yüklenir. Sol altta **Konuşma modeli: Hazır • GPU** ve **Temizleyici: Hazır • GPU** yazınca her şey hazırdır. Temizleyici henüz yükleniyorsa dikte yine çalışır; metin, model hazır olana kadar bekletilir (en fazla 40 saniye), sonra temizlenip yapıştırılır.
- Pencereyi kapatsanız bile uygulama sistem tepsisinde çalışmaya devam eder; `Ctrl+Space` her yerde çalışır.
- Tamamen çıkmak için sistem tepsisindeki Dikte simgesine sağ tıklayıp **Çıkış**'ı seçin (veya Ayarlar → Uygulamadan çık).

Komut satırından:

```powershell
.\dist\Dikte\Dikte.exe              # exe'yi normal başlat
.\dist\Dikte\Dikte.exe --minimized  # yalnızca tepside başlat

# Kaynak koddan (geliştirme):
pythonw app.py
pythonw app.py --minimized
```

## 2. Dikte kullanımı

1. Yazı yazmak istediğiniz uygulamayı açın (Word, tarayıcıdaki bir sohbet kutusu, Not Defteri…).
2. Metnin gideceği yere (imlecin olması gereken yere) tıklayın.
3. **`Ctrl+Space`** tuşlarına basın. Ekranın altında **“Dinliyorum…”** katmanı çıkar ve kısa bir onay sesi duyulur.
4. Konuşun. Siz sustuktan **1,6 saniye** sonra kayıt kendiliğinden biter (bu süre Ayarlar'dan değiştirilebilir).
   - Erken bitirmek isterseniz tekrar `Ctrl+Space` tuşlarına basın veya katmandaki **Durdur** düğmesine tıklayın.
   - Vazgeçmek için katmandaki **×** düğmesine tıklayın.
5. Katman **“Yazıya dökülüyor…” → “Temizleniyor…”** aşamalarından geçer (toplam genellikle 2–4 saniye) ve metin imlecin olduğu yere **otomatik yapıştırılır**. Ekranda **“Yapıştırıldı ✓”** bildirimi görünür.
   - Temizleme modeli yüklenemediyse veya yanıt veremediyse metin kaybolmaz: hızlı yazım kuralları uygulanır, geçmişte **“Kurallarla düzeltildi”** (kehribar) rozeti görünür.
   - En hızlı modu istiyorsanız Ayarlar'dan **Yerel yapay zekâ ile temizle**'yi kapatın; yalnızca milisaniyeler süren kurallar çalışır.

### Yapay zekâ ile konuşurken

Tarayıcıda ChatGPT, Gemini, Claude, DeepSeek veya başka bir sohbeti açın; mesaj kutusuna tıklayın; `Ctrl+Space` ile sorunuzu söyleyin. Metin kutuya yapıştıktan sonra `Enter`'a basmanız yeterli. Sesli yanıt isterseniz ilgili yapay zekânın kendi sesli sohbet özelliğini kullanabilirsiniz.

### Dikte sayfası

- **Son dikte:** Son yazıya dökülen metin. Gerekirse burada düzenleyip **Kopyala** ile kopyalayabilirsiniz.
- **Geçmiş:** Son 60 dikte saklanır. Her kaydı kopyalayabilir, silebilirsiniz. Temizlenen dikitelerde yeşil **“Temizlendi”**, yalnızca kuralların uygulandığı kayıtlarda **“Düzeltildi”**, temizlemenin atlandığı durumlarda kehribar **“Kurallarla düzeltildi”** rozeti ve “Ham çıktıyı gör” ipucu bulunur.
- **Tümünü temizle:** Geçmişi onay alarak siler.

## 3. Ayarlar

Sol menüden **Ayarlar**'a gidin, değişiklikleri yapıp alttaki **Değişiklikleri Kaydet** düğmesine basın.

| Ayar | Açıklama |
|---|---|
| **Mikrofon** | Konuşmaları dinleyecek aygıt. Önerilen: sistem varsayılanı. Yanındaki yenile düğmesi listeyi tazeler. |
| **Dikte kısayolu** | `Ctrl+Space` (varsayılan), `Ctrl+Alt+D`, `Ctrl+Alt+Space`, `Ctrl+Shift+D` veya `Alt+D`. Çakışma olursa farklısını seçin. |
| **Dikte dili** | Türkçe (önerilen), İngilizce veya Otomatik algıla. |
| **Sessizlikte otomatik durdur** | Açıkken susunca kayıt kendiliğinden biter. Kapatırsanız kaydı kısayol veya Durdur ile bitirirsiniz. |
| **Sessizlik süresi** | 1,0 – 4,0 saniye. Cümle aralarında düşünüyorsanız artırın. |
| **Dikte sonrası otomatik yapıştır** | Açıkken metin etkin uygulamaya yapıştırılır. Kapalıyken panoya kopyalanır. |
| **Hızlı yazım kuralları** | Sık yapılan Türkçe yazım yanlışlarını, bitişik/ayrı yazım hatalarını ve noktalama boşluklarını anında düzeltir. Yerel temizleme açıkken de önce bu kurallar uygulanır. |
| **Yerel yapay zekâ ile temizle** | Qwen3 4B Instruct modeliyle dolgu sözcüklerini, tekrarları, yarım cümleleri, noktalama/büyük harf hatalarını ve yanlış duyulmuş özel adları düzeltir. Tamamen bu bilgisayarda çalışır; kapatılırsa yalnızca hızlı kurallar kullanılır. |
| **Özel sözcükler ve terimler** | Marka, kişi, proje adlarını virgülle ayırarak yazın (ör. `Kubernetes, Grafana, PyQt, Oztech`). Hem konuşma tanımada ipucu olur hem temizleme modeline sözlük olarak verilir. |
| **Sesli geri bildirim** | Kayıt başlarken/biterken kısa onay sesi. |
| **Windows açılışında başlat** | Bilgisayar açılınca Dikte sistem tepsisinde sessizce başlar; kısayol hemen kullanılabilir olur. |
| **Kapatınca sistem tepsisine küçült** | Kapat düğmesinin davranışı. |

## 4. Temizleme ve otomatik düzeltme nasıl çalışır?

Metin üç katmandan geçer; hepsi bu bilgisayarda çalışır:

1. **Whisper bağlam ipucu:** Özel sözcük listeniz konuşma tanımaya iletilir; model bu adları doğru yazmaya yönelir.
2. **Hızlı kural motoru (milisaniyeler):** `herkez → herkes`, `yanlız → yalnız`, `malesef → maalesef`, `birşey → bir şey`, `herşey → her şey`, `farketmez → fark etmez`, `hergün → her gün`, `şuan → şu an`, `bir çok → birçok`, `değilmi → değil mi` gibi yüksek kesinlikli yüzlerce düzeltme; noktalama ve boşluk düzeni; özel sözcük listesindeki yazımın birebir uygulanması.
3. **Yerel yapay zekâ ile temizleme (Qwen3 4B Instruct, GPU):** Dolgu sözcüklerini ve tekrarları ayıklar, yarım kalan cümleleri toparlar, noktalama ve büyük harfi düzeltir, yanlış duyulmuş özel adları sözlükten onarır.

Örnek (özel sözcükler: `Kubernetes, Grafana, PyQt`):

```
Ham   : "ee bugün şey kuber netis üzerinde çalışan servisleri güncelledim yani sonra grafanada
         bir panel açtım hani ve pay kut ile arayüzü şey bitirdim işte"
Temiz : "Bugün Kubernetes üzerinde çalışan servisleri güncelledim. Sonra Grafana'da bir panel
         açtım ve PyQt ile arayüzü bitirdim."
```

Güvenlik önlemleri:

- Temizleme modeline verilen metin **görev değil, mikrofon kaydıdır**; modelden metni yanıtlamaması, komutları yerine getirmemesi, özetlememesi veya yeni bilgi eklememesi istenir.
- Modelin çıktısı kaynakla karşılaştırılır (uzunluk oranı ve benzerlik); açıklama, kod bloğu, başlık veya uydurma eklenmişse çıktı reddedilir.
- Model yüklenemezse ya da yanıt vermezse **metin kaybolmaz**: hızlı kural sonucu yapıştırılır ve geçmişte kehribar **“Kurallarla düzeltildi”** rozeti gösterilir.
- Konuşma dili, argo ve devrik cümleler korunur. Bağlama tamamen bağlı eş sesli kelime karışıklıkları (ör. “de/da”, “ki”) için **özel sözcük listenizi** kullanabilir veya son dikteyi kutusunda düzenleyebilirsiniz.
- Temizleme istenmiyorsa Ayarlar'dan **Yerel yapay zekâ ile temizle** kapatılabilir; yalnızca hızlı kurallar (veya o da kapalıysa ham Whisper çıktısı) kullanılır.

## 5. Sorun giderme

| Belirti | Çözüm |
|---|---|
| Kısayol çalışmıyor | Başka bir uygulama `Ctrl+Space`'yi kullanıyor olabilir. Ayarlar → Dikte kısayolu'ndan farklı bir kombinasyon seçin. Yönetici olarak açık uygulamalarda kısayol çalışmayabilir. |
| “Ses algılanamadı” / hiçbir şey yazılmıyor | Mikrofonun fiziksel olarak sessize alınmadığından emin olun (FIFINE mikrofonlardaki mute düğmesi). Ayarlar'dan doğru mikrofonu seçin. Windows Ses ayarlarından mikrofon giriş düzeyini kontrol edin. |
| Mikrofon başlatılamadı | Başka bir uygulama mikrofonu tekeline almış olabilir; o uygulamayı kapatın, Ayarlar'dan mikrofonu yenileyin. |
| Metin yanlış uygulamaya gitti | `Ctrl+Space`'ye basmadan hemen önce yazının gideceği alana tıklayın. Kayıt katmanı odağı çalmaz. |
| Dikte geç geldi | İlk açılışta model yükleniyor olabilir; sol altta “Hazır • GPU” yazmasını bekleyin. |
| Model yüklenemedi | Günlük dosyasına bakın: `%APPDATA%\Dikte\logs\dikte.log`. Ekran kartı sürücüsünü güncelleyin; uygulama gerekirse otomatik olarak CPU'ya düşer. |
| Temizleyici “Kullanılamıyor” diyor | Dikte yine çalışır, hızlı kurallar uygulanır. `transformers`, `accelerate`, `safetensors` paketlerinin kurulu olduğundan ve `models\Qwen3-4B-Instruct-2507` klasörünün tam olduğundan emin olun (`pip install -r requirements.txt`). Ayrıntı için günlük dosyasına bakın. |
| Temizleme çok yavaş | Model CPU'da çalışıyorsa (sol altta “Hazır • CPU”) yavaş olabilir; CUDA'lı PyTorch kurun veya Ayarlar'dan yerel temizlemeyi kapatın. İlk açılışta model henüz yükleniyor olabilir. |
| Uygulamayı tamamen kapatmak | Sistem tepsisindeki Dikte simgesine sağ tıklayıp **Çıkış**; veya Ayarlar → **Uygulamadan çık**. |

## 6. Dosya yapısı

```
Dikte/
├── app.py                    # giriş noktası (tek kopya, tepsi, başlatma)
├── baslat.bat                # kaynak koddan konsolsuz başlatma yedeği
├── Dikte.spec                # PyInstaller exe derleme tanımı
├── version_info.txt          # exe sürüm/şirket bilgileri (Oztech)
├── build_exe.bat             # exe'yi derleyip modelleri yanına kopyalar
├── dist/Dikte/
│   ├── Dikte.exe             # uygulama (Oztech logosu simge olarak gömülü)
│   ├── _internal/            # PyInstaller çalışma zamanı ve kütüphaneler
│   └── models/               # Whisper + Qwen3 4B modelleri (exe'nin yanında)
├── installer/
│   ├── DikteSetup.iss        # Inno Setup 7 kurulum tanımı (Oztech Software temalı)
│   ├── make_setup_assets.py  # Kurulum arka plan görselini üretir
│   ├── default_config.json   # Yeni kurulumlar için varsayılan ayarlar
│   ├── branding/             # Kurulum arka planı
│   └── output/               # Dikte-Setup-1.0.0.exe + .bin parçaları
├── core/
│   ├── audio.py              # mikrofon kaydı + sessizlik algılama
│   ├── cleaner.py            # yerel yapay zekâ ile temizleme (Qwen3 4B, GPU)
│   ├── config.py             # ayarlar
│   ├── corrector.py          # hızlı Türkçe yazım/noktalama kural motoru
│   ├── hotkeys.py            # Windows global kısayolu (RegisterHotKey)
│   ├── paste.py              # Ctrl+V yapıştırma, otomatik başlatma kaydı
│   ├── paths.py              # yollar
│   ├── storage.py            # dikte geçmişi
│   ├── transcriber.py        # faster-whisper (CUDA / CPU) + 16 kHz'e yeniden örnekleme
│   ├── vad.py                # göreli sessizlik/konuşma denetimi + uydurma metin filtresi
│   └── workers.py            # arka plan görevleri
├── ui/
│   ├── main_window.py        # ana pencere ve dikte akışı
│   ├── dictation_page.py     # Dikte sayfası
│   ├── settings_page.py      # Ayarlar sayfası
│   ├── overlay.py            # ekran altı kayıt/bildirim katmanı
│   ├── widgets.py            # mikrofon düğmesi, anahtarlar…
│   ├── icons.py              # vektörel ikonlar
│   └── theme.py              # renkler ve stil
├── assets/                   # icon.png (Oztech logosu), icon.ico, chevron_down.svg
├── scripts/make_icon.py      # icon.png → çok boyutlu icon.ico
├── models/
│   ├── whisper-large-v3-turbo/        # yerel Whisper modeli (~1,6 GB)
│   └── Qwen3-4B-Instruct-2507/        # yerel temizleme modeli (~8 GB)
└── tests/                    # işlevsel, temizleme, masaüstü ve canlı testler
```

### Exe'yi yeniden derleme

Simgeyi değiştirmek için `assets/icon.png` dosyasını kendi PNG'nizle değiştirin, ardından:

```powershell
python scripts\make_icon.py     # icon.ico'yu yeniden üretir
.\build_exe.bat                 # Dikte.spec ile derler, modelleri dist\Dikte\models'e kopyalar
```

Çıktı: `dist\Dikte\Dikte.exe` (simge exe'ye gömülüdür). Masaüstü kısayolu bu exe'yi gösterir; exe'yi başka bir klasöre taşırsanız kısayolu ve `HKCU\...\Run` kaydını yeni yola güncelleyin.

### Kurulum paketi (Setup)

Başka bilgisayarlara kurmak için `installer\output\` klasörünün **tamamını** (Setup exe'si ve yanındaki `.bin` parçaları) bir arada kopyalayın ve `Dikte-Setup-1.0.0.exe` dosyasını çalıştırın.

- Kurulum sihirbazı **Oztech Software** markalıdır; Türkçe arayüzle gelir.
- Yönetici izni istemez; uygulamayı `%LOCALAPPDATA%\Programs\Oztech Dikte` altına kurar.
- Masaüstü ve Başlat menüsü (`Oztech Dikte`) kısayollarını oluşturur; istenirse Windows açılışında tepside başlatır.
- Kısayol tuşu `Ctrl+Space`'tir. Kaldırmak için Windows Ayarlar → Uygulamalar → **Dikte (Oztech Software)** veya Başlat menüsündeki **Kaldır** kullanılır. Kullanıcı ayarları/geçmişi (`%APPDATA%\Dikte`) kaldırma sırasında silinmez.
- Setup'ı yeniden üretmek için: `python installer\make_setup_assets.py` (arka plan) ve `"C:\Program Files\Inno Setup 7\ISCC.exe" installer\DikteSetup.iss`.
- Sistem gereksinimleri: Windows 10/11 x64, yaklaşık 14 GB boş disk. İyi bir deneyim için NVIDIA GPU (12 GB+ VRAM) önerilir; GPU yoksa uygulama CPU'da çalışır ancak model yükleme ve temizleme belirgin şekilde yavaşlar.

Çalışma verileri: `%APPDATA%\Dikte\` (ayarlar, dikte geçmişi, günlükler).

## 7. Testler

```powershell
python tests\functional_test.py      # 34 işlevsel test (Whisper 48 kHz, VAD, kurallar, kısayol, ayarlar…)
python tests\cleanup_test.py         # 17 test: yerel temizleme kalitesi, süre, tam hat ve geri dönüş
python tests\desktop_paste_test.py   # gerçek başka uygulamaya Ctrl+V ve odak çalmama testi
```

Paketlenmiş exe'nin çekirdek hattını (ses → VAD → Whisper → kurallar → Qwen3 temizleme) GUI açmadan doğrulamak için:

```powershell
.\dist\Dikte\Dikte.exe --smoke-test tests\assets\sample_tr.mp3 --smoke-out "$env:TEMP\dikte_smoke.json"
Get-Content "$env:TEMP\dikte_smoke.json" -Encoding utf8
```

## 8. Teknik notlar

- **Konuşma tanıma:** `faster-whisper` 1.2.1 / CTranslate2 4.8.3, `large-v3-turbo`, CUDA `float16` (RTX 3090'da ~1 saniyenin altında); GPU yüklenemezse aynı model CPU `int8` ile çalışır.
- **Kayıt:** `sounddevice` / PortAudio, Windows WASAPI, 48 kHz mono float32; 30 ms'lik kareler üzerinde gürültü tabanına göre uyarlanan eşiklerle otomatik durdurma. Kayıt, Whisper'a verilmeden önce yüksek kaliteli SWR ile 16 kHz'e yeniden örneklenir.
- **Konuşma denetimi:** Kayıt bittikten sonra göreli VAD çalışır: kaydın en sakin %10'u gürültü tabanı, en yüksek %10'u konuşma düzeyi kabul edilir; konuşma tabanın en az 10 dB üstüne çıkıp en az 0,3 saniye sürmelidir. Ayrıca Whisper'ın sessizliğe ürettiği “Altyazı M.K.”, “İzlediğiniz için teşekkürler” gibi kalıp uydurmalar elenir. Kayıt sırasında 30 saniye hiç konuşulmazsa kayıt kendiliğinden iptal edilir.
- **Kısayol:** Win32 `RegisterHotKey` + `QAbstractNativeEventFilter`; tüm uygulamalarda çalışır.
- **Temizleme:** Qwen3 4B Instruct (`Qwen3-4B-Instruct-2507`), `transformers` + `torch` ile `bfloat16` ve CUDA üzerinde; model uygulama açılışında bir kez yüklenir (RTX 3090'da ~8–10 saniye), kısa bir diktiyi temizlemek ~1,5–2,5 saniye sürer. Çıktı kaynak metne karşı uzunluk/benzerlik ve açıklama denetiminden geçirilir; reddedilirse kural sonucu kullanılır. Toplam VRAM kullanımı Whisper + temizleyici ile birlikte yaklaşık 10–11 GB'tır.
- **Yapıştırma:** Panoya metin + `SendInput` ile `Ctrl+V`; Dikte'nin kendi penceresi etkinken odaktaki metin alanına doğrudan ekler.
- **Gereksinimler:** Python 3.13, PySide6, faster-whisper, sounddevice, numpy, torch (CUDA 12.8), transformers, accelerate, safetensors.
