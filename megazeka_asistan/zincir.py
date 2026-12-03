"""Tam yerel asistan zinciri: Whisper → Megazeka-Sayı → Megazeka-Dikte → Gemma 4."""
from __future__ import annotations

from dataclasses import dataclass, field
from time import monotonic

from .duzeltici import Duzeltici
from .gemma import GemmaSohbet
from .indirici import sayi_hatasi
from .sayi import SayiDonusturucu
from .yazici import Yazici


@dataclass
class ZincirSonucu:
    ham_metin: str = ""
    sayi_sonrasi: str = ""
    dikte_sonrasi: str = ""
    temiz_metin: str = ""
    cevap: str = ""
    sureler: dict[str, float] = field(default_factory=dict)
    sayi_uyarilari: list[str] = field(default_factory=list)
    whisper_cihaz: str = ""


class AsistanZinciri:
    """Dört aşamalı yerel sesli asistan motorlarını yönetir ve sırayla çalıştırır."""

    def __init__(self, ayarlar):
        self.ayarlar = ayarlar
        self.yazici = Yazici(ayarlar)
        self.sayi: SayiDonusturucu | None = None
        self.duzeltici: Duzeltici | None = None
        self.gemma: GemmaSohbet | None = None

    def _sayi_hazirla(self, durum_bildir):
        if self.sayi is not None:
            return self.sayi
        hata = sayi_hatasi(self.ayarlar)
        if hata:
            raise RuntimeError(hata)
        durum_bildir(f"Megazeka-Sayı yükleniyor ({self.ayarlar.sayi_cihazi.upper()})…")
        self.sayi = SayiDonusturucu(
            self.ayarlar.sayi_dizini,
            cihaz=self.ayarlar.sayi_cihazi,
        )
        return self.sayi

    def _duzeltici_hazirla(self):
        if self.duzeltici is None:
            self.duzeltici = Duzeltici(self.ayarlar)
        return self.duzeltici

    def _gemma_hazirla(self):
        if self.gemma is None:
            self.gemma = GemmaSohbet(self.ayarlar)
        return self.gemma

    def sohbeti_sifirla(self):
        if self.gemma is not None:
            self.gemma.sifirla()

    def kapat(self):
        if self.duzeltici is not None:
            self.duzeltici.kapat()
        if self.gemma is not None:
            self.gemma.kapat()

    def metin_isle(
        self,
        ham: str,
        *,
        notlar: str | None = None,
        durum_bildir=None,
        asama_bildir=None,
        sira: str = "sayi_dikte",
    ) -> ZincirSonucu:
        """Yalnız Sayı ve Dikte aşamalarını çalıştırır (API /v1/audio/transcriptions ve testler için)."""
        bildir = durum_bildir or (lambda _: None)
        asama = asama_bildir or (lambda *_: None)
        sonuc = ZincirSonucu(ham_metin=ham)
        if not ham.strip():
            return sonuc

        mevcut = ham
        kullanilacak_notlar = self.ayarlar.notlar if notlar is None else notlar
        adimlar = ("sayi", "dikte") if sira == "sayi_dikte" else ("dikte", "sayi")

        for adim in adimlar:
            if adim == "sayi":
                if self.ayarlar.sayi_etkin:
                    asama("sayi", "calisiyor", None)
                    t0 = monotonic()
                    motor = self._sayi_hazirla(bildir)
                    bildir("Megazeka-Sayı dönüştürüyor…")
                    mevcut, uyarilar = motor.metni_donustur(mevcut, koruma=True)
                    dt = monotonic() - t0
                    sonuc.sayi_sonrasi = mevcut
                    sonuc.sayi_uyarilari = uyarilar
                    sonuc.sureler["sayi"] = dt
                    asama("sayi", "bitti", dt)
                else:
                    sonuc.sayi_sonrasi = mevcut
                    asama("sayi", "atlandi", None)
            else:
                if self.ayarlar.dikte_etkin:
                    asama("dikte", "calisiyor", None)
                    t0 = monotonic()
                    duzeltici = self._duzeltici_hazirla()
                    mevcut = duzeltici.duzelt(mevcut, kullanilacak_notlar, bildir)
                    dt = monotonic() - t0
                    sonuc.dikte_sonrasi = mevcut
                    sonuc.sureler["dikte"] = dt
                    asama("dikte", "bitti", dt)
                else:
                    sonuc.dikte_sonrasi = mevcut
                    asama("dikte", "atlandi", None)

        sonuc.temiz_metin = mevcut
        return sonuc

    def calistir(
        self,
        *,
        ses=None,
        metin: str | None = None,
        notlar: str | None = None,
        cevap_uret: bool = True,
        parca_al=None,
        durum_bildir=None,
        asama_bildir=None,
    ) -> ZincirSonucu:
        """Tam zinciri çalıştırır: [Whisper →] Sayı → Dikte [→ Gemma 4]."""
        bildir = durum_bildir or (lambda _: None)
        asama = asama_bildir or (lambda *_: None)

        sureler: dict[str, float] = {}
        whisper_cihaz = ""
        if ses is not None:
            asama("whisper", "calisiyor", None)
            t0 = monotonic()
            ham = self.yazici.yaz(ses, lambda mesaj, _: bildir(mesaj))
            dt = monotonic() - t0
            sureler["whisper"] = dt
            whisper_cihaz = self.yazici.cihaz or ""
            asama("whisper", "bitti", dt)
        else:
            ham = (metin or "").strip()
            asama("whisper", "atlandi", None)

        if not ham.strip():
            return ZincirSonucu(ham_metin="", sureler=sureler, whisper_cihaz=whisper_cihaz)

        sonuc = self.metin_isle(
            ham,
            notlar=notlar,
            durum_bildir=bildir,
            asama_bildir=asama,
        )
        sonuc.sureler = {**sureler, **sonuc.sureler}
        sonuc.whisper_cihaz = whisper_cihaz

        if cevap_uret and sonuc.temiz_metin.strip():
            asama("gemma", "calisiyor", None)
            t0 = monotonic()
            gemma = self._gemma_hazirla()
            sonuc.cevap = gemma.sor(
                sonuc.temiz_metin,
                parca_al=parca_al,
                durum_bildir=bildir,
            )
            dt = monotonic() - t0
            sonuc.sureler["gemma"] = dt
            asama("gemma", "bitti", dt)
        else:
            asama("gemma", "atlandi", None)

        return sonuc
