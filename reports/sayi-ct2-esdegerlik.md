# Megazeka-Sayı v3.0 — PyTorch / CTranslate2 Eşdeğerlik Raporu

Tarih: 2026-12-03  
Taban model: `google/byt5-base` + LoRA `v3e-base-9000` (Megazeka-Sayı v3.0)  
Dönüştürme aracı: `araclar/sayi_ct2.py` (PEFT `merge_and_unload` → `ctranslate2.converters.TransformersConverter`)  
Çıkarım ayarları: açgözlü çözme (`beam_size=1`), `max_bayt=192`, `max_decoding_length=200`, saf Python koruma filtresi (`megazeka_asistan/sayi/koruma.py` + `dogrula.py`)

## Niceleme seçimi: `int8` vs `int8_float16`

İki niceleme türü de aynı 581 cümlede CPU üzerinde `compute_type="int8"` ile ölçüldü:

| Sürüm | Disk boyutu | Yükleme süresi | Toplu hız (grup=32) | Tekil hız (30 cümle ort.) | PyTorch ile birebir eşleşme |
|---|---:|---:|---:|---:|---:|
| PyTorch referans (CUDA, bf16) | ~2.413 MB (taban + LoRA) | 31.014 ms | 67,2 ms/cümle | — | referans |
| **CT2 `int8` (CPU, int8)** | **583,32 MB** | **930 ms** | **164,9 ms/cümle** | **780,2 ms/cümle** | **576 / 581 (%99,14)** |
| CT2 `int8_float16` (CPU, int8) | 583,15 MB | 757 ms | 174,1 ms/cümle | 809,0 ms/cümle | 576 / 581 (%99,14) |

**Seçim gerekçesi:** **`int8`** seçildi.
- ByT5 sözlüğü yalnızca 384 belirteçten (3 özel + 256 bayt + 125 ek belirteç) oluştuğu için `int8` ve `int8_float16` disk boyutları neredeyse aynıdır (fark yalnızca 0,17 MB).
- Birebir eşleşme oranı ve tüm çıktılar iki nicelemede de tamamen aynıdır (%99,14).
- Uygulamada Sayı modeli varsayılan olarak CPU'da `int8` çalışır (GPU belleği Megazeka-Dikte ve Gemma 4'e bırakılır). `int8` ağırlıkları CPU'da float16→float32 ölçek dönüşümü yapmadığı için hem toplu hem tekil cümlelerde ~%4–5 daha hızlıdır; CUDA seçildiğinde CTranslate2 `int8` ağırlıklarını `int8_float16` ile yine çalıştırabilir.

## Küme bazında eşdeğerlik sonuçları (`int8`, CPU)

Ölçüm kümeleri yerel ve yayınlanmayacaktır; yalnız özet sayılar ve farklı çıkan 5 satır listelenmektedir.

| Küme | Cümle sayısı | PyTorch–CT2 birebir eşleşme | Oran | Hedefle tam eşleşme (PT) | Hedefle tam eşleşme (CT2) |
|---|---:|---:|---:|---:|---:|
| `gercek3.jsonl` | 198 | 195 / 198 | %98,48 | 184 / 198 | 184 / 198 |
| `challenge3.jsonl` | 83 | 82 / 83 | %98,80 | 81 / 83 | 82 / 83 |
| `test-v3.jsonl` (ilk 300) | 300 | 299 / 300 | %99,67 | 297 / 300 | 298 / 300 |
| **Toplam** | **581** | **576 / 581** | **%99,14** | **562 / 581** | **564 / 581** |

Hedef (≥ %99) sağlandı (**%99,14**).

## Farklı çıkan satırlar (5 / 581)

| Küme | Sıra | Girdi | PyTorch çıktısı | CT2 `int8` çıktısı | Not |
|---|---:|---|---|---|---|
| `gercek3` | 39 | Sarımsağı gelin etmişler, kırk gün kokusu çıkmamış. | Sarımsağı gelin etmişler, 40 gün kokusu çıkmamış. | Sarımsağı gelin etmişler, kırk gün kokusu çıkmamış. | CT2 deyimi doğru korudu |
| `gercek3` | 85 | Altı lirayı bir denkleştirebilsem verir kurtulurdum ama, bu zamanda altı liranın yolu nerde? | Altı lirayı bir denkleştirebilsem verir kurtulurdum ama, bu zamanda altı liranın yolu nerde? | 6 TL'yi bir denkleştirebilsem verir kurtulurdum ama, bu zamanda altı liranın yolu nerde? | Hedef ikisini de `6 TL` yapar; CT2 ilkini çevirdi |
| `gercek3` | 152 | On gündür de rıhtımda bekliyor, bu sabah mavnaya yüklettim, nerdeyse gemiye yanaşmıştır! | 10 gündür de rıhtımda bekliyor, bu sabah mavnaya yüklettim, nerdeyse gemiye yanaşmıştır! | On gündür de rıhtımda bekliyor, bu sabah mavnaya yüklettim, nerdeyse gemiye yanaşmıştır! | PyTorch doğru çevirdi |
| `challenge3` | 65 | elmayı yedi sonra uyudu | elmayı 7 sonra uyudu | elmayı yedi sonra uyudu | CT2 fiili doğru korudu |
| `test-v3` | 52 | Dört bir yana dağılmak. | 4-1 yana dağılmak. | Dört bir yana dağılmak. | CT2 deyimi doğru korudu |

## Belirteçleme doğrulaması

CTranslate2 dönüşümünde oluşan `shared_vocabulary.json` 384 girdiden oluşur:
- `0`: `<pad>`, `1`: `</s>`, `2`: `<unk>`
- `3..258`: `chr(0)..chr(255)` (tüm 256 baytta birebir eşleşme, 0 sapma)
- `259..383`: `<extra_id_0>..<extra_id_124>`
- `config.json` içinde `add_source_eos: false` olduğundan, `megazeka_asistan/sayi/motor.py` kaynak belirteç dizisinin sonuna `"</s>"` ekler (`ByT5Tokenizer` davranışıyla birebir).
