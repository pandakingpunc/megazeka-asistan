"""Megazeka-Dikte düzeltme istemcisi (ortak LlamaSunucu üzerinde)."""
from __future__ import annotations

import re

import requests

from .indirici import dikte_gguf_hatasi, motor_yolu
from .istem import mesajlar
from .llama_sunucu import LlamaSunucu

CUMLE_SINIRI = re.compile(r"(?<=[.!?])\s+|(?<=[.!?][\"'”’»)])\s+|[\r\n]+")
DUSUNCE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def parcala(ham: str) -> list[str]:
    ham = ham.strip()
    if not ham:
        return []
    if len(ham.split()) <= 160:
        return [ham]

    parcalar = []
    bekleyen = []
    for cumle in CUMLE_SINIRI.split(ham):
        kelimeler = cumle.split()
        if len(bekleyen) + len(kelimeler) > 120 and bekleyen:
            parcalar.append(" ".join(bekleyen))
            bekleyen = []
        for baslangic in range(0, len(kelimeler), 120):
            bolum = kelimeler[baslangic:baslangic + 120]
            if len(bolum) == 120:
                parcalar.append(" ".join(bolum))
            else:
                bekleyen.extend(bolum)
    if bekleyen:
        parcalar.append(" ".join(bekleyen))
    return parcalar


class Duzeltici:
    """Megazeka-Dikte GGUF modelini ayrı bir llama-server sürecinde çalıştırır."""

    def __init__(self, ayarlar):
        self.ayarlar = ayarlar
        self.sunucu = LlamaSunucu(
            ad="Megazeka-Dikte",
            log_adi="llama-dikte.log",
            baglam=4096,
            gpu_katman=ayarlar.gpu_katman_dikte,
            fit_kullan=False,
            kademeli_gpu=False,
            ek_bayraklar=("-np", "1"),
        )

    def kapat(self):
        self.sunucu.kapat()

    def _hazirla(self, oturum: requests.Session, bildir):
        hata = dikte_gguf_hatasi(self.ayarlar)
        if hata:
            raise RuntimeError(hata)
        exe = motor_yolu(self.ayarlar)
        if exe is None:
            raise RuntimeError("llama-server.exe bulunamadı. Kurulumu çalıştırın.")
        self.sunucu.hazirla(oturum, exe, self.ayarlar.dikte_gguf_yolu, bildir)

    def _parcayi_duzelt(self, oturum: requests.Session, ham: str, notlar: str) -> str:
        try:
            with oturum.post(
                self.sunucu.adres + "/v1/chat/completions",
                json={
                    "messages": mesajlar(ham, notlar or None, yonerge=True),
                    "temperature": 0,
                    "max_tokens": max(256, min(1536, len(ham) // 2 + 64)),
                    "chat_template_kwargs": {"enable_thinking": False},
                },
                timeout=(5, 300),
            ) as yanit:
                if not yanit.ok:
                    ayrinti = yanit.text.strip()[:600]
                    raise RuntimeError(
                        f"Düzeltme motoru HTTP {yanit.status_code} hatası verdi: {ayrinti}"
                    )
                metin = yanit.json()["choices"][0]["message"]["content"]
                if not isinstance(metin, str):
                    raise ValueError("Metin alanı boş.")
                sonuc = DUSUNCE.sub("", metin).strip()
                if not sonuc:
                    raise ValueError("Düzeltilmiş metin boş.")
                return sonuc
        except requests.RequestException as hata:
            log = self.sunucu.log_sonu()
            raise RuntimeError(
                f"Düzeltme motoruyla bağlantı kurulamadı: {hata}\n{log}".rstrip()
            ) from hata
        except (KeyError, IndexError, TypeError, ValueError) as hata:
            raise RuntimeError(f"Düzeltme motoru geçerli metin döndürmedi: {hata}") from hata

    def duzelt(self, ham: str, notlar: str, bildir) -> str:
        parcalar = parcala(ham)
        if not parcalar:
            return ""
        notlar = (notlar or "").strip()
        with requests.Session() as oturum:
            oturum.trust_env = False
            self._hazirla(oturum, bildir)
            sonuclar = []
            for sira, parca in enumerate(parcalar, start=1):
                self.sunucu._acik_mi()
                bildir(f"Megazeka-Dikte düzeltiyor · parça {sira}/{len(parcalar)}")
                sonuclar.append(self._parcayi_duzelt(oturum, parca, notlar))
            return " ".join(sonuclar)
