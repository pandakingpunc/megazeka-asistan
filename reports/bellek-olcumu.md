# Bellek, VRAM ve Hız Ölçümü (Gemma 4 Öneri Eşikleri)

Tarih: 2026-12-03  
Ölçüm ortamı: Windows 11, **16 GB RAM**, **NVIDIA GeForce RTX 4060 (8.188 MiB / 8 GB VRAM)**, sürücü 610.88  
Çıkarım motoru: `llama.cpp` **b12844** Windows Vulkan (`-c 4096 -np 1 --jinja --no-webui --reasoning off`, Gemma için `--fit on`)  
Diğer aşamalar: Whisper `large-v3-turbo` (CPU `int8`), Megazeka-Sayı v3.0 (CTranslate2, CPU `int8`), Megazeka-Dikte v1.4 Q4_K_M (`-ngl 99`, Vulkan GPU)

## 1. Dört model aynı anda bellekteyken gerçek ölçümler (E2B ve E4B)

Her senaryoda **Whisper + Megazeka-Sayı + Megazeka-Dikte + Gemma 4** aynı anda bellekte tutulmuş, sistem RAM kullanımı `GlobalMemoryStatusEx`, VRAM kullanımı `nvidia-smi` ile kaydedilmiş; ardından hem Dikte hem Gemma 4 ile gerçek üretim yapılarak hız (`belirteç/sn`) ölçülmüştür.

### Sabit temel yük (Gemma açılmadan önce)

| Aşama | Ek RAM (yaklaşık) | Toplam VRAM (`nvidia-smi`) | Ek VRAM | Not |
|---|---:|---:|---:|---|
| 0. Başlangıç (masaüstü + sistem) | — | 1.419–1.587 MiB | — | Masaüstü/pencere yöneticisi |
| 1. + Whisper `large-v3-turbo` (CPU `int8`) | +720–787 MiB | değişmedi | 0 MiB | CUDA DLL olmadan CPU'da |
| 2. + Megazeka-Sayı v3.0 (CPU `int8`) | +530–564 MiB | değişmedi | 0 MiB | GPU belleği Dikte/Gemma'ya bırakıldı |
| 3. + Megazeka-Dikte v1.4 (Vulkan GPU, `-ngl 99`, `-np 1`) | +3.186–3.348 MiB | 4.291–4.458 MiB | **+2.871 MiB** | Eşzamanlı üretim: 61,2–69,3 tok/sn |

### Gemma 4 E2B ve E4B ölçümleri (Whisper + Sayı + Dikte ile birlikte)

| Model ve mod | GGUF boyutu | Katman yerleşimi | PLE (`CPU_Mapped`) | Gemma ek VRAM | Toplam VRAM (8.188 MiB'ten) | Toplam RAM kullanımı | Cevap hızı (Tur 1 / Tur 2) | ≥10 tok/sn akıcı mı? |
|---|---:|---|---:|---:|---:|---:|---:|---|
| **Gemma 4 E2B (GPU, `--fit on`)** | 3,35 GB | 36/36 GPU | 2.152,5 MiB | **+1.342 MiB** (`1342` ağırlık + `36` KV + `90` compute) | **5.800 MiB** (2.158 MiB boş) | 15.318 MiB (989 MiB boş) | **68,6 / 92,7 tok/sn** | **Evet** |
| **Gemma 4 E2B (CPU, `-ngl 0`)** | 3,35 GB | 0/36 GPU | tamamı CPU mmap | +70 MiB (compute) | 4.381 MiB (3.577 MiB boş) | 15.905 MiB (402 MiB boş) | **16,4 / 16,5 tok/sn** | **Evet** |
| **Gemma 4 E4B (GPU, `--fit on`)** | 5,15 GB | 43/43 GPU | 2.730,0 MiB | **+2.912 MiB** (`2696` ağırlık + `104` KV + `128` compute) | **7.241 MiB** (717 MiB boş) | 15.937 MiB (371 MiB boş) | **62,1 / 65,9 tok/sn** | **Evet** |
| **Gemma 4 E4B (CPU, `-ngl 0`)** | 5,15 GB | 0/43 GPU | tamamı CPU mmap | +134 MiB (compute) | 4.425 MiB (3.533 MiB boş) | 16.025 MiB (283 MiB boş) | **8,1 / 8,8 tok/sn** | **Hayır** |

## 2. Önemli teknik gözlemler (`llama.cpp` b12844 Vulkan)

1. **Gemma 4 E-modellerinde PLE (katman başı gömmeler) otomatik olarak CPU'da kalıyor:** `llama.cpp` b12844, `gemma4.embedding_length_per_layer_input = 256` tensörlerini doğrudan `CPU_Mapped` (bellek eşlemeli sistem RAM'i) üzerinde tutuyor (`E2B` için 2.152 MiB, `E4B` için 2.730 MiB). Bu sayede 5,15 GB'lık E4B modeli GPU'da yalnızca **~2,91 GB VRAM** kaplıyor ve 8 GB RTX 4060'ta Megazeka-Dikte (2,87 GB VRAM) ile yan yana tam hızda (65,9 tok/sn) sığabiliyor.
2. **Ortak KV katmanları sayesinde çok düşük KV önbelleği:** `-c 4096 -np 1` ayarında E2B yalnızca 36 MiB, E4B yalnızca 104 MiB KV arabelleği kullandı (`-np 1` verilmezse varsayılan `n_slots = 4` gereksiz yere 4 kat KV ayırıyor).
3. **`llama.cpp` b12844 uyumluluğu:** Dikte uygulamasının kullandığı `b12844` Vulkan derlemesi Gemma 4 mimarisini (`gemma4`), kanonik Jinja sohbet şablonunu (`chat_template_kwargs: {"enable_thinking": false}`), `--fit on` ve `--reasoning off` bayraklarını sorunsuz destekledi; motor sürümü yükseltilmesine gerek kalmadı.
4. **CPU-yalnız akıcılık sınırı:** E2B tamamen CPU'da (`-ngl 0`) **16,5 tok/sn** ile 10 tok/sn hedefini rahatça geçerken, E4B CPU'da **8,1–8,8 tok/sn** hızında kalarak eşiğin altında kaldı. Dolayısıyla ayrık GPU olmayan (veya 8 GB altı VRAM'li) bilgisayarlarda yalnız **E2B** önerilmelidir.

## 3. Büyük modeller için eşikler (12B, 26B A4B, 31B — **ölçülmedi, hesaplandı**)

> **Not:** Gemma 4 **12B**, **26B A4B** ve **31B** bu makinede (RTX 4060 8 GB, 16 GB RAM) **indirilmedi ve ölçülmedi**; 8 GB VRAM'li kartta Megazeka-Dikte (~2,87 GB VRAM) ve masaüstü (~1,5 GB VRAM) yanında tam hızda sığmazlar. Aşağıdaki eşikler, dosya boyutları + yukarıdaki gerçek ölçümden çıkan sabit temel yük (**Dikte 2,87 GB + sistem/masaüstü ~1,5 GB + KV/compute payı**) üzerinden muhafazakâr biçimde **hesaplandı** ve bu modeller yalnız ihtiyacı açıkça karşılayan büyük ekran kartlı bilgisayarlarda önerilecek şekilde ayarlandı.

| Model | GGUF boyutu | Durum | Hesaplanan toplam VRAM (sistem + Dikte + Gemma + KV) | Önerilen min. ayrık VRAM | Önerilen min. RAM |
|---|---:|---|---:|---:|---:|
| **Gemma 4 E2B** | 3,35 GB | **Ölçüldü** | ~5,8 GB (GPU) / 0 GB (CPU: 16,5 tok/sn) | 0 GB (CPU'da da akıcı) | 8 GB |
| **Gemma 4 E4B** | 5,15 GB | **Ölçüldü** | **7,24 GB** (PLE CPU'da, 65,9 tok/sn) | **8 GB** (`≥ 7,5 GB`) | **16 GB** (`≥ 15 GB`) |
| **Gemma 4 12B** | 6,98 GB | *Ölçülmedi, hesaplandı* | ~7,0 + 2,9 Dikte + ~1,8 sistem/KV ≈ **~11,7 GB** | **16 GB** (`≥ 15,0 GB`) | **16 GB** (`≥ 15 GB`) |
| **Gemma 4 26B A4B** | 14,44 GB | *Ölçülmedi, hesaplandı* | ~14,4 + 2,9 Dikte + ~2,2 sistem/KV ≈ **~19,5 GB** | **24 GB** (`≥ 22,0 GB`) | **32 GB** (`≥ 30 GB`) |
| **Gemma 4 31B** | 17,65 GB | *Ölçülmedi, hesaplandı* | ~17,7 + 2,9 Dikte + ~2,6 sistem/KV ≈ **~23,2 GB** | **32 GB** (`≥ 28,0 GB`) | **32 GB** (`≥ 30 GB`) |

### Neden 12B için 12 GB yerine 16 GB, 31B için 24 GB yerine 32 GB VRAM eşiği seçildi?
- 12B'nin hesaplanan ~11,7 GB toplam VRAM ihtiyacı 12 GB'lık bir kartın tam sınırındadır; tarayıcı veya masaüstü pencereleri açıkken VRAM taşması ve yavaş CPU katman düşüşü riski vardır. 16 GB+ VRAM eşiği, 12B'nin gerçekten akıcı çalışmasını garanti eder; 12 GB kartlarda güvenli seçenek olarak E4B önerilir (kullanıcı isterse açılır listeden 12B'yi uyarı görerek seçebilir).
- Aynı gerekçeyle 26B A4B (~19,5 GB) için **24 GB+ VRAM**, 31B (~23,2 GB) için **32 GB+ VRAM** eşiği konulmuştur.
