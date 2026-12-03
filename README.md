# Megazeka-Asistan masaüstü uygulaması

Mikrofona Türkçe konuşursunuz; dört aşamalı tamamen yerel zincir konuşmanızı temizleyip yanıtlar:

```text
mikrofon → Whisper (yazıya döker) → Megazeka-Sayı ("yüz yirmi üç" → 123)
        → Megazeka-Dikte (dolgu, tekrar, yazım düzeltme) → temiz metin
        → Gemma 4 (cevap verir) → cevap ekranda (+ isteğe bağlı sesli okuma)
```

Her şey bilgisayarınızda çalışır; ses ve metin hiçbir sunucuya gönderilmez. Uygulama, mevcut
[Megazeka-Dikte masaüstü uygulamasının](https://github.com/pandakingpunc/megazeka-dikte-app) devamıdır:
aynı kurulum/indirme mimarisini, kişisel sözlük (kullanıcı notları) biçimini, `llama-server` yönetimini
ve PyInstaller paketlemesini temel alır.

**İndir:** [Sürümler](https://github.com/pandakingpunc/megazeka-asistan/releases) sayfasındaki
`MegazekaAsistan-0.1.0-win64.zip` dosyasını açın, `MegazekaAsistan.exe`'yi çalıştırın. İlk açılışta modeller iner
(önerilen Gemma'ya göre ~7–10 GB). Exe imzasız olduğu için Windows SmartScreen uyarı verebilir: "Ek bilgi → Yine de çalıştır".

![Ana ekran](docs/gorsel/ana-ekran.png)

## İlk açılışta ne iner

İlk açılışta kurulum ekranı açılır; eksik bileşenler kaldığı yerden devam edebilen akışlı indirmeyle
`%LOCALAPPDATA%\MegazekaAsistan\` altına kaydedilir (ortam değişkeniyle değiştirilebilir:
`MEGAZEKA_ASISTAN_EV`):

| Bileşen | Varsayılan kaynak | Boyut |
|---|---|---:|
| **Whisper** (faster-whisper / CTranslate2) | `large-v3-turbo` (RAM < 8 GB ise `small` ~0,5 GB) | ~1,6 GB |
| **Çıkarım motoru** (`llama.cpp`) | `b12844` hazır Windows Vulkan derlemesi (NVIDIA/AMD/Intel; GPU yoksa CPU) | ~39 MB |
| **Megazeka-Sayı v3.0** (ByT5-base + LoRA, CT2 `int8`) | [`pandakingpunc/megazeka-sayi-ct2`](https://huggingface.co/pandakingpunc/megazeka-sayi-ct2) (veya Ayarlar → Yerel klasör) | ~583 MB |
| **Megazeka-Dikte v1.4** (Qwen3.5-4B, Q4_K_M GGUF) | `pandakingpunc/megazeka-dikte-tr-GGUF` | ~2,8 GB |
| **Gemma 4** (resmî Google QAT Q4_0 GGUF, yalnız metin) | Donanıma göre önerilen boyut (ör. `E4B` 5,15 GB veya `E2B` 3,35 GB) | 3,35–17,65 GB |

Yalnız metin GGUF dosyası indirilir; `mmproj` görsel eklentisi indirilmez. Ayarlar ekranından her model
için yerel dosya/klasör seçilebilir; boyut değiştiğinde yalnızca eksik olan dosya iner.

## Bilgisayara göre Gemma 4 önerisi

Uygulama açılışta toplam RAM'i (`GlobalMemoryStatusEx`) ve ayrık ekran kartının ayrılmış video belleğini
(Windows kayıt defteri + varsa `nvidia-smi`; tümleşik GPU paylaşımlı belleği VRAM sayılmaz) tespit eder.
Whisper, Megazeka-Sayı, Megazeka-Dikte ve Gemma 4 **aynı anda** bellekte çalışacak şekilde en büyük akıcı
modeli önerir (ayrıntılı ölçüm ve hesaplar için bkz. [reports/bellek-olcumu.md](reports/bellek-olcumu.md)):

| Model | GGUF boyutu | Öneri eşiği (ayrık VRAM / RAM) | Dayanak |
|---|---:|---|---|
| **Gemma 4 E2B** | 3,35 GB | 0 GB VRAM / 8 GB RAM (tüm düşük sistemler) | **Ölçüldü** (GPU: +1,34 GB VRAM, 69–93 tok/sn; CPU: 16,5 tok/sn) |
| **Gemma 4 E4B** | 5,15 GB | **8 GB+ VRAM / 16 GB+ RAM** | **Ölçüldü** (GPU: +2,91 GB VRAM, toplam 7,24 GB, 62–66 tok/sn; CPU 8,1–8,8 tok/sn → GPU şart) |
| **Gemma 4 12B** | 6,98 GB | **16 GB+ VRAM / 16 GB+ RAM** | *Ölçülmedi, hesaplandı* (dosya + Dikte 2,9 GB + sistem/KV ≈ 11,7 GB) |
| **Gemma 4 26B A4B** | 14,44 GB | **24 GB+ VRAM / 32 GB+ RAM** | *Ölçülmedi, hesaplandı* (dosya + Dikte 2,9 GB + sistem/KV ≈ 19,5 GB) |
| **Gemma 4 31B** | 17,65 GB | **32 GB+ VRAM / 32 GB+ RAM** | *Ölçülmedi, hesaplandı* (dosya + Dikte 2,9 GB + sistem/KV ≈ 23,2 GB) |

Kurulum ekranında ve Ayarlar'da önerilen boyut işaretlenir; kullanıcı isterse farklı bir boyut seçebilir
(donanıma sığmayacak seçeneklerde uyarı gösterilir). Gemma 4 E-modellerinde katman başı gömmeler (PLE)
`llama.cpp` tarafından otomatik olarak `CPU_Mapped` bellek alanında tutulduğu için 8 GB kartta E4B + Dikte
birlikte tam hızda çalışabilir.

## Kullanım ve özellikler

- **Zincir şeridi:** Üstte `Whisper → Sayı → Dikte → Gemma 4` aşamalarının canlı durumu ve süreleri görünür.
- **Ara adımlar:** Her kullanıcı mesajının altında katlanabilir *Ara adımlar* bölümü ham dökümü, Sayı
  sonrasını ve Dikte sonrasını ayrı ayrı gösterir.
- **Sesli ve yazılı giriş:** **Kaydet / Durdur** düğmesi (uygulama odaktayken `Ctrl+Boşluk` kısayolu),
  **Dosyadan aç…** ve metin giriş kutusu (yazılan metin Whisper'ı atlar; açıksa Sayı ve Dikte'den geçer).
- **Aşama anahtarları ve kullanıcı notları:** Sayı ve Dikte aşamaları ayrı ayrı kapatılabilir. Kullanıcı
  notları kişisel sözlük olarak Megazeka-Dikte sistem istemine birebir eklenir (`istem.py`).
- **Çok turlu sohbet ve akış:** Gemma 4 geçmişi tutar, bağlam dolduğunda en eski turları düşer, yanıtı
  akışla (stream) yazar; düşünme kanalı kapalıdır (`chat_template_kwargs: {"enable_thinking": false}`).
- **İsteğe bağlı sesli okuma:** Ek bağımlılık olmadan Windows `System.Speech` (SAPI) motorunu kullanır.
  Türkçe ses yüklü değilse seçenek pasif görünür ve Windows Konuşma ayarlarını tarif eder.

## Geliştirici komutları

Python 3.12 kullanın (3.14 için CTranslate2 tekeri yoktur; `av<17` sınırı `faster-whisper==1.2.1` için gereklidir).

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

.venv\Scripts\python -m megazeka_asistan                         # masaüstü arayüzü
.venv\Scripts\python -m megazeka_asistan --kurulum               # yalnız indirmeler
.venv\Scripts\python -m megazeka_asistan --donanim               # donanım tespiti ve Gemma önerisi
.venv\Scripts\python -m megazeka_asistan --metin "ee yüz yirmi üç lira neydi şey toplam iki yüz elli lira verdim"
.venv\Scripts\python -m megazeka_asistan --dosya ses.wav         # ses dosyasıyla tam zincir
.venv\Scripts\python -m megazeka_asistan --sunucu --port 8765    # yerel OpenAI uyumlu API
.venv\Scripts\python -m pytest -q
```

Yerel model yolları komut satırından verilebilir: `--gguf-dikte`, `--gguf-gemma`, `--sayi-klasoru`, `--notlar`.

### Megazeka-Sayı v3.0 CTranslate2 dönüşümü

Uygulama PyTorch içermez; Megazeka-Sayı v3.0 (ByT5-base + LoRA) `araclar/sayi_ct2.py` ile ayrı bir build
sanal ortamında birleştirilip CTranslate2 `int8` biçimine çevrilir:

```powershell
.build-sayi\cvenv\Scripts\python araclar\sayi_ct2.py `
  --taban <base-byt5-base> --adaptor <v3e-base-9000> `
  --cikti .build-sayi\megazeka-sayi-v3.0-ct2 --niceleme int8
```

## Yerel OpenAI uyumlu API (ajan bağlantısı)

`python -m megazeka_asistan --sunucu [--port 8765]` yalnızca `127.0.0.1` üzerinde standart kütüphane
`http.server` ile şu uç noktaları sunar:

- `POST /v1/audio/transcriptions` — OpenAI uyumlu `multipart/form-data` (`file`, `response_format`: `json` / `text` / `verbose_json`, isteğe bağlı `prompt` kişisel not): **Whisper → Megazeka-Sayı → Megazeka-Dikte** çıktısını döner.
- `POST /v1/chat/completions` — Gemma 4 `llama-server` sürecine vekil (`stream: true` dahil).
- `GET /v1/models` — Gemma 4 model listesi vekili.
- `GET /health` — sunucu sağlık kontrolü.

### `curl` örnekleri

```bash
# Ses dosyasını Whisper → Sayı → Dikte zincirinden geçirme (JSON)
curl -s http://127.0.0.1:8765/v1/audio/transcriptions \
  -F "file=@ses.wav" \
  -F "response_format=json"

# Yalnız düz metin çıktısı
curl -s http://127.0.0.1:8765/v1/audio/transcriptions \
  -F "file=@ses.wav" \
  -F "response_format=text"

# Gemma 4 ile sohbet (akışlı)
curl -N http://127.0.0.1:8765/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gemma-4",
    "stream": true,
    "messages": [
      {"role": "system", "content": "Kısa ve Türkçe cevap ver."},
      {"role": "user", "content": "İstanbul hangi iki kıtayı birbirine bağlar?"}
    ]
  }'
```

### OpenAI uyumlu uç nokta isteyen bir ajana bağlama

Hermes gibi OpenAI uyumlu HTTP uç noktası destekleyen bir yerel ajan veya istemcide:
- **Taban URL (Base URL):** `http://127.0.0.1:8765/v1`
- **API anahtarı:** Yerel sunucu anahtar doğrulaması yapmaz; istemci boş bırakmaya izin vermiyorsa herhangi bir yer tutucu (ör. `yerel`) yazılabilir.
- **Konuşma tanıma (STT):** `/v1/audio/transcriptions` uç noktasına standart OpenAI `file` alanıyla ses gönderildiğinde doğrudan Sayı + Dikte temizliğinden geçmiş Türkçe metin döner.
- **Dil modeli (LLM):** `/v1/chat/completions` ve `/v1/models` uç noktaları doğrudan yerel Gemma 4 sunucusuna yönlendirilir.

## Paketleme

Tek klasör PyInstaller Windows paketi (`paket/MegazekaAsistan.spec`, ayrıntılar [docs/PAKETLEME.md](docs/PAKETLEME.md)):

```powershell
.venv\Scripts\pyinstaller --noconfirm --distpath dist --workpath build paket\MegazekaAsistan.spec
```

## Durum (2026-12-03, v0.1.0)

Bu makinede ölçüldü: **NVIDIA GeForce RTX 4060 (8 GB VRAM), 16 GB RAM, Windows 11**.

- **Megazeka-Sayı v3.0 CTranslate2 (`int8`, 583,3 MB):** PyTorch (CUDA bf16) referansıyla 581 cümlede
  (`gercek3` 198 + `challenge3` 83 + `test-v3` 300) **%99,14 (576/581)** birebir eşleşme; CPU `int8` hızı
  toplu 164,9 ms/cümle, tekil 780,2 ms/cümle. Bkz. [reports/sayi-ct2-esdegerlik.md](reports/sayi-ct2-esdegerlik.md).
- **Bellek ve hız (4 model birlikte yüklüyken):**
  - Whisper (CPU) + Sayı (CPU) + Dikte (GPU, +2,87 GB VRAM) + **Gemma 4 E2B (GPU)**: toplam **5.800 / 8.188 MiB** VRAM, **68,6–92,7 tok/sn** (CPU-yalnız E2B: **16,5 tok/sn**).
  - Whisper (CPU) + Sayı (CPU) + Dikte (GPU) + **Gemma 4 E4B (GPU)**: toplam **7.241 / 8.188 MiB** VRAM (PLE CPU'da 2.730 MiB), **62,1–65,9 tok/sn**; eşzamanlı Dikte **69,3 tok/sn** (CPU-yalnız E4B: **8,1–8,8 tok/sn**). Bkz. [reports/bellek-olcumu.md](reports/bellek-olcumu.md).
- **Zincir sırası deneyi (20 cümle):** Dikte 0/20 vakada rakamları yazıya geri çevirdi; telefon numaralarında
  **Sayı → Dikte** belirgin daha iyi çıktı (Dikte önce çalışınca telefon gruplarını virgülle ayırıyor).
  Bkz. [reports/zincir-sirasi.md](reports/zincir-sirasi.md).
- **Uçtan uca doğrulama:** `--metin` (5 cümle), `--dosya` (40 sn gerçek kayıt: Whisper CPU 25,1 sn · Sayı 3,9 sn · Dikte 5,4 sn · Gemma E4B 6,4 sn), `--sunucu` (tüm uç noktalar + SSE stream) ve PySide6 arayüz akışı doğrulandı.
- **Testler:** 36 birim testi (`pytest -q`, ağ ve model gerektirmez) geçiyor.
- **Paket:** `dist\MegazekaAsistan\` **365,2 MiB**, `dist\MegazekaAsistan-0.1.0-win64.zip` **142,4 MiB** (149,3 MB).

**Bilinen sınırlar:**

- Whisper, sistemde cuBLAS 12 / cuDNN 9 DLL'leri yoksa otomatik olarak CPU (`int8`) yedek yoluna düşer.
- Windows'ta Türkçe SAPI sesi kurulu değilse sesli okuma seçeneği devre dışı görünür (Ayarlar → Zaman ve dil → Konuşma üzerinden Türkçe ses eklenebilir).
- 12B, 26B A4B ve 31B Gemma 4 modelleri bu makinede (8 GB VRAM) indirilip ölçülmedi; öneri eşikleri dosya boyutu ve sabit temel yükten hesaplandı. Büyük kartta ölçüm için hazır defter: [colab/gemma_bellek_olcumu.ipynb](colab/gemma_bellek_olcumu.ipynb) (sonraki sürümde eşikler bununla güncellenecek).
- Canlı mikrofon kaydı bu sürümde ses dosyası ve API ile denendi; Dikte, kendini düzeltmeyi her zaman tam toparlamayabilir (ekran görüntüsündeki "pardon" örneği).
- Paketlenmiş `MegazekaAsistan.exe` imzasız ve konsolsuzdur (Windows SmartScreen uyarısı verebilir).

## Bağlantılar

- [megazeka-dikte-app](https://github.com/pandakingpunc/megazeka-dikte-app) (masaüstü uygulama temeli)
- [megazeka-dikte](https://github.com/pandakingpunc/megazeka-dikte) · [Hugging Face (GGUF)](https://huggingface.co/pandakingpunc/megazeka-dikte-tr-GGUF)
- [megazeka-sayi](https://github.com/pandakingpunc/megazeka-sayi) · [Hugging Face (LoRA)](https://huggingface.co/pandakingpunc/megazeka-sayi-byt5-tr-itn) · [Hugging Face (CTranslate2, uygulamanın kullandığı)](https://huggingface.co/pandakingpunc/megazeka-sayi-ct2)

## Lisans

[MIT](LICENSE). İndirilen bileşenler kendi lisanslarıyla kullanılır: faster-whisper (MIT), llama.cpp (MIT),
Megazeka-Sayı v3.0 (MIT; taban `google/byt5-base` Apache-2.0), Megazeka-Dikte v1.4 (MIT; taban Qwen3.5-4B Apache-2.0),
Gemma 4 QAT Q4_0 GGUF (Apache-2.0).
