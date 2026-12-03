"""faster-whisper tabanlı yerel Türkçe konuşma tanıma."""
from .indirici import whisper_hazir


class Yazici:
    def __init__(self, ayarlar):
        self.ayarlar = ayarlar
        self.model = None
        self.cihaz = None

    def _yukle(self, cihaz, bildir):
        from faster_whisper import WhisperModel

        bildir(f"Whisper yükleniyor ({cihaz.upper()})…", None)
        self.model = WhisperModel(
            str(self.ayarlar.whisper_dizini),
            device=cihaz,
            compute_type="float16" if cihaz == "cuda" else "int8",
            local_files_only=True,
        )
        self.cihaz = cihaz

    def _ilk_cihaz(self, bildir):
        if self.ayarlar.whisper_cihazi != "otomatik":
            return self.ayarlar.whisper_cihazi
        try:
            import ctranslate2

            if ctranslate2.get_cuda_device_count() > 0:
                return "cuda"
        except Exception:
            bildir("Whisper CUDA denetimi başarısız. CPU kullanılıyor.", None)
        else:
            bildir("Whisper için CUDA aygıtı bulunamadı. CPU kullanılıyor.", None)
        return "cpu"

    def _yaziya_dok(self, ses, cihaz, bildir):
        if self.model is None:
            self._yukle(cihaz, bildir)
        durum = f"Whisper yazıya döküyor ({cihaz.upper()})"
        bildir(f"{durum}…", None)
        segmentler, bilgi = self.model.transcribe(
            ses, language="tr", vad_filter=True, beam_size=5
        )
        metinler = []
        for segment in segmentler:
            metin = segment.text.strip()
            if metin:
                metinler.append(metin)
            oran = min(1.0, segment.end / bilgi.duration) if bilgi.duration > 0 else None
            if oran is not None:
                bildir(f"{durum} · %{oran * 100:.0f}", oran)
        bildir(f"Whisper tamamlandı ({cihaz.upper()}).", 1.0)
        return " ".join(metinler)

    def yaz(self, ses, bildir):
        if not whisper_hazir(self.ayarlar):
            raise RuntimeError("Whisper dosyaları eksik. Kurulumu çalıştırın.")
        cihaz = self.cihaz or self._ilk_cihaz(bildir)
        try:
            return self._yaziya_dok(ses, cihaz, bildir)
        except InterruptedError:
            raise
        except Exception as hata:
            if cihaz != "cuda" or self.ayarlar.whisper_cihazi != "otomatik":
                raise RuntimeError(f"Whisper çalıştırılamadı ({cihaz.upper()}): {hata}") from hata
            self.model = None
            self.cihaz = None
            bildir("Whisper CUDA ile çalıştırılamadı. CPU ile yeniden deneniyor.", None)
        try:
            return self._yaziya_dok(ses, "cpu", bildir)
        except InterruptedError:
            raise
        except Exception as hata:
            raise RuntimeError(f"Whisper çalıştırılamadı (CPU): {hata}") from hata
