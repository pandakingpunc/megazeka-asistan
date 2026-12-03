"""Gemma 4 çok turlu sohbet istemcisi (akışlı üretim, bağlam kırpma ve düşünce kanalı gizleme)."""
from __future__ import annotations

import json
import re

import requests

from .indirici import gemma_gguf_hatasi, motor_yolu
from .istem import VARSAYILAN_ASISTAN_ISTEMI
from .llama_sunucu import LlamaSunucu

# Hem <think>...</think> hem Gemma 4'ün yerel <|channel>thought...<channel|> düşünce kanalı.
DUSUNCE_BLOKLARI = re.compile(
    r"<think>.*?</think>|<\|channel>thought\b.*?<channel\|>",
    re.DOTALL | re.IGNORECASE,
)
_ACILIS_ETIKETLERI = ("<think>", "<|channel>thought")
_KAPANIS_ETIKETLERI = {
    "<think>": "</think>",
    "<|channel>thought": "<channel|>",
}


def dusunce_temizle(metin: str) -> str:
    """Tamamlanmış metinden tüm düşünce bloklarını temizler."""
    return DUSUNCE_BLOKLARI.sub("", metin).strip()


class DusunceSuzgeci:
    """Akış (stream) parçaları gelirken düşünce kanalı etiketlerini ekrana sızdırmadan ayıklar."""

    def __init__(self):
        self._tampon = ""
        self._kapanis_beklenen: str | None = None

    def besle(self, parca: str) -> str:
        if not parca:
            return ""
        self._tampon += parca
        cikti = []
        while self._tampon:
            if self._kapanis_beklenen is not None:
                kapanis = self._kapanis_beklenen
                konum = self._tampon.lower().find(kapanis.lower())
                if konum >= 0:
                    self._tampon = self._tampon[konum + len(kapanis):]
                    self._kapanis_beklenen = None
                    continue
                # Kapanış etiketi sınırda bölünmüş olabilir; son kısmı tut.
                sakla = len(kapanis) - 1
                if len(self._tampon) > sakla:
                    self._tampon = self._tampon[-sakla:]
                break

            # Açılış etiketi ara
            en_erken = None
            eslesen_etiket = None
            kucuk = self._tampon.lower()
            for etiket in _ACILIS_ETIKETLERI:
                idx = kucuk.find(etiket.lower())
                if idx >= 0 and (en_erken is None or idx < en_erken):
                    en_erken = idx
                    eslesen_etiket = etiket

            if en_erken is not None and eslesen_etiket is not None:
                if en_erken > 0:
                    cikti.append(self._tampon[:en_erken])
                self._tampon = self._tampon[en_erken + len(eslesen_etiket):]
                self._kapanis_beklenen = _KAPANIS_ETIKETLERI[eslesen_etiket]
                continue

            # Kısmi açılış etiketi tamponun sonunda kalmış olabilir mi?
            beklet = 0
            for etiket in _ACILIS_ETIKETLERI:
                ek = etiket.lower()
                ust = min(len(ek) - 1, len(kucuk))
                for uzunluk in range(ust, 0, -1):
                    if kucuk.endswith(ek[:uzunluk]):
                        beklet = max(beklet, uzunluk)
                        break
            if beklet:
                if len(self._tampon) > beklet:
                    cikti.append(self._tampon[:-beklet])
                    self._tampon = self._tampon[-beklet:]
                break
            cikti.append(self._tampon)
            self._tampon = ""
        return "".join(cikti)

    def bitir(self) -> str:
        if self._kapanis_beklenen is not None:
            self._tampon = ""
            return ""
        kalan, self._tampon = self._tampon, ""
        return kalan


def gecmisi_kirp(
    sistem: str,
    gecmis: list[dict[str, str]],
    yeni_mesaj: str,
    max_karakter: int,
) -> list[dict[str, str]]:
    """Sistem istemini ve son kullanıcı mesajını koruyarak en eski turları bağlam sınırına göre düşer."""
    sistem = (sistem or "").strip()
    butce = max(256, max_karakter)
    temel_uzunluk = len(sistem) + len(yeni_mesaj)

    # Geçmişi (user, assistant) çiftleri olarak sondan başa ekle.
    turlar: list[list[dict[str, str]]] = []
    i = 0
    while i < len(gecmis):
        if (
            i + 1 < len(gecmis)
            and gecmis[i].get("role") == "user"
            and gecmis[i + 1].get("role") == "assistant"
        ):
            turlar.append([gecmis[i], gecmis[i + 1]])
            i += 2
        else:
            turlar.append([gecmis[i]])
            i += 1

    secilen: list[list[dict[str, str]]] = []
    toplam = temel_uzunluk
    for tur in reversed(turlar):
        tur_uzunluk = sum(len(m.get("content", "")) for m in tur)
        if toplam + tur_uzunluk > butce:
            break
        secilen.append(tur)
        toplam += tur_uzunluk
    secilen.reverse()

    mesaj_listesi: list[dict[str, str]] = []
    if sistem:
        mesaj_listesi.append({"role": "system", "content": sistem})
    for tur in secilen:
        mesaj_listesi.extend(tur)
    mesaj_listesi.append({"role": "user", "content": yeni_mesaj})
    return mesaj_listesi


class GemmaSohbet:
    """Gemma 4 GGUF modelini ayrı bir llama-server sürecinde çok turlu ve akışlı çalıştırır."""

    def __init__(self, ayarlar):
        self.ayarlar = ayarlar
        self.gecmis: list[dict[str, str]] = []
        self.sunucu = LlamaSunucu(
            ad=ayarlar.gemma_modeli.ad,
            log_adi="llama-gemma.log",
            baglam=ayarlar.gemma_baglam,
            gpu_katman=ayarlar.gpu_katman_gemma,
            fit_kullan=True,
            kademeli_gpu=True,
            ek_bayraklar=("-np", "1", "--reasoning", "off"),
            baslatma_zaman_asimi=180,
        )

    @property
    def adres(self) -> str | None:
        return self.sunucu.adres

    def sifirla(self):
        self.gecmis.clear()

    def kapat(self):
        self.sunucu.kapat()

    def hazirla(self, durum_bildir=None) -> str:
        bildir = durum_bildir or (lambda _: None)
        hata = gemma_gguf_hatasi(self.ayarlar)
        if hata:
            raise RuntimeError(hata)
        exe = motor_yolu(self.ayarlar)
        if exe is None:
            raise RuntimeError("llama-server.exe bulunamadı. Kurulumu çalıştırın.")
        with requests.Session() as oturum:
            oturum.trust_env = False
            self.sunucu.hazirla(oturum, exe, self.ayarlar.gemma_gguf_yolu, bildir)
        return self.sunucu.adres

    def _max_girdi_karakter(self) -> int:
        # Türkçe metinde ~3 karakter ≈ 1 belirteç; yanıt için ~1024 belirteç pay bırak.
        girdi_belirtec = max(512, self.ayarlar.gemma_baglam - 1024)
        return girdi_belirtec * 3

    def sor(
        self,
        kullanici_metni: str,
        *,
        parca_al=None,
        durum_bildir=None,
        max_tokens: int = 1024,
        temperature: float = 0.4,
    ) -> str:
        kullanici_metni = (kullanici_metni or "").strip()
        if not kullanici_metni:
            return ""
        bildir = durum_bildir or (lambda _: None)

        with requests.Session() as oturum:
            oturum.trust_env = False
            hata = gemma_gguf_hatasi(self.ayarlar)
            if hata:
                raise RuntimeError(hata)
            exe = motor_yolu(self.ayarlar)
            if exe is None:
                raise RuntimeError("llama-server.exe bulunamadı. Kurulumu çalıştırın.")
            self.sunucu.hazirla(oturum, exe, self.ayarlar.gemma_gguf_yolu, bildir)
            self.sunucu._acik_mi()

            sistem = (self.ayarlar.sistem_istemi or VARSAYILAN_ASISTAN_ISTEMI).strip()
            mesaj_listesi = gecmisi_kirp(
                sistem, self.gecmis, kullanici_metni, self._max_girdi_karakter()
            )
            istek = {
                "messages": mesaj_listesi,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "stream": True,
                # Gemma 4 kanonik Jinja şablonundaki anahtar: enable_thinking (varsayılan false).
                "chat_template_kwargs": {"enable_thinking": False},
            }

            bildir(f"{self.ayarlar.gemma_modeli.ad} yanıtlıyor…")
            suzgec = DusunceSuzgeci()
            parcalar: list[str] = []
            try:
                with oturum.post(
                    self.sunucu.adres + "/v1/chat/completions",
                    json=istek,
                    stream=True,
                    timeout=(10, 300),
                ) as yanit:
                    if not yanit.ok:
                        ayrinti = yanit.text.strip()[:600]
                        raise RuntimeError(
                            f"Gemma 4 HTTP {yanit.status_code} hatası verdi: {ayrinti}"
                        )
                    for ham_satir in yanit.iter_lines(decode_unicode=False):
                        self.sunucu._acik_mi()
                        if not ham_satir:
                            continue
                        satir = ham_satir.decode("utf-8", errors="replace").strip()
                        if not satir.startswith("data:"):
                            continue
                        veri = satir[5:].strip()
                        if veri == "[DONE]":
                            break
                        try:
                            olay = json.loads(veri)
                        except ValueError:
                            continue
                        secimler = olay.get("choices") or []
                        if not secimler:
                            continue
                        delta = secimler[0].get("delta") or {}
                        # Yalnız görünür metin içeriğini al; reasoning_content alanını yok say.
                        icerik = delta.get("content")
                        if isinstance(icerik, str) and icerik:
                            temiz = suzgec.besle(icerik)
                            if temiz:
                                parcalar.append(temiz)
                                if parca_al is not None:
                                    parca_al(temiz)
            except requests.RequestException as hata:
                log = self.sunucu.log_sonu()
                raise RuntimeError(
                    f"Gemma 4 sunucusuyla bağlantı kurulamadı: {hata}\n{log}".rstrip()
                ) from hata

            son_parca = suzgec.bitir()
            if son_parca:
                parcalar.append(son_parca)
                if parca_al is not None:
                    parca_al(son_parca)

            cevap = dusunce_temizle("".join(parcalar))
            if not cevap:
                raise RuntimeError("Gemma 4 boş yanıt döndürdü.")

            self.gecmis.append({"role": "user", "content": kullanici_metni})
            self.gecmis.append({"role": "assistant", "content": cevap})
            return cevap
