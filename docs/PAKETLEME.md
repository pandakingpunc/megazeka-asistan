# Paketleme planı (Windows)

## Hedef

Kullanıcı tek bir arşiv (`MegazekaAsistan-0.1.0-win64.zip`) indirir, açar ve `MegazekaAsistan.exe`'yi çalıştırır.
Büyük dosyalar (Whisper ~1,6 GB, Megazeka-Sayı CT2 ~583 MB, Megazeka-Dikte GGUF ~2,8 GB, Gemma 4 GGUF 3,3–17,7 GB,
llama.cpp motoru ~39 MB) pakete girmez; uygulama ilk açılışta bilgisayara göre uygun Gemma 4 boyutunu önerip
eksik dosyaları `%LOCALAPPDATA%\MegazekaAsistan\` altına kendisi indirir.

## Aşama 1 — PyInstaller tek klasör (`onedir`)

```powershell
.venv\Scripts\pyinstaller --noconfirm --distpath dist --workpath build paket\MegazekaAsistan.spec
```

- Çıktı: `dist\MegazekaAsistan\MegazekaAsistan.exe` + `_internal\` (Python 3.12, PySide6, faster-whisper,
  CTranslate2, PyAV, onnxruntime, requests, huggingface_hub). Konsolsuz (`console=False`).
- `paket/MegazekaAsistan.spec`: `faster_whisper` veri dosyaları (Silero VAD) ve `ctranslate2` DLL'leri
  elle toplanır; kullanılmayan ağır Qt modülleri (WebEngine, Qml, Multimedia...) ve PyTorch dışarıda bırakılır.
- Dağıtım: `dist\MegazekaAsistan` klasörü `dist\MegazekaAsistan-0.1.0-win64.zip` olarak sıkıştırılır.
- Tek dosya (`--onefile`) yerine tek klasör (`--onedir`) seçildi: hızlı açılış ve daha az yanlış antivirüs uyarısı.

## Sonraki aşamalar

- **Kurulum sihirbazı (Inno Setup):** `%LOCALAPPDATA%\Programs\MegazekaAsistan` kurulumu, Başlat menüsü kısayolu ve kaldırıcı.
- **Kod imzalama:** İmzalanmamış exe'de Windows SmartScreen uyarısı çıkabilir ("Ek bilgi → Yine de çalıştır").
- **Megazeka-Sayı HF deposu:** `SAYI_DEPO = "pandakingpunc/megazeka-sayi-ct2"` yayımlandığında ilk açılışta otomatik iner;
  yerel geliştirmede Ayarlar → "Yerel Sayı modeli klasörü" veya `--sayi-klasoru` kullanılır.
