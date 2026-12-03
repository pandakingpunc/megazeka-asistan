"""Mikrofon ses kaydı (16 kHz mono float32)."""
import time

import numpy as np
import sounddevice as sd


ORNEKLEME_HIZI = 16000


def mikrofonlar():
    return [
        (sira, aygit["name"], sd.query_hostapis(aygit["hostapi"])["name"])
        for sira, aygit in enumerate(sd.query_devices())
        if aygit["max_input_channels"] > 0
    ]


class Kayit:
    def __init__(self):
        self.akis = None
        self.bloklar = []
        self.seviye = 0.0
        self.baslangic = 0.0
        self.uyari = ""

    def _blok_al(self, girdi, kare, zaman, durum):
        if durum:
            self.uyari = "Mikrofon akışında bazı örnekler kaybolmuş olabilir."
        mono = girdi[:, 0].copy()
        self.bloklar.append(mono)
        self.seviye = float(np.sqrt(np.mean(mono * mono)))

    @property
    def sure(self):
        return time.monotonic() - self.baslangic if self.akis is not None else 0

    def baslat(self, aygit):
        self.bloklar = []
        self.seviye = 0.0
        self.uyari = ""
        self.baslangic = time.monotonic()
        akis = sd.InputStream(
            device=aygit, samplerate=ORNEKLEME_HIZI, channels=1,
            dtype="float32", callback=self._blok_al,
        )
        try:
            akis.start()
        except Exception:
            akis.close()
            raise
        self.akis = akis

    def kapat(self):
        akis, self.akis = self.akis, None
        if akis is not None:
            try:
                akis.stop()
            finally:
                akis.close()

    def durdur(self):
        self.kapat()
        bloklar, self.bloklar = self.bloklar, []
        return np.concatenate(bloklar) if bloklar else np.empty(0, dtype=np.float32)
