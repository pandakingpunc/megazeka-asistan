"""Uygulama ayarları, veri dizini ve varsayılan model tanımları."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile

from .donanim import GEMMA_SOZLUK, donanim_tespit, gemma_oner
from .istem import VARSAYILAN_ASISTAN_ISTEMI
from .sayi.motor import SAYI_DOSYALARI

WHISPER_MODELLERI = {
    "large-v3-turbo": "dropbox-dash/faster-whisper-large-v3-turbo",
    "medium": "Systran/faster-whisper-medium",
    "small": "Systran/faster-whisper-small",
}

SAYI_DEPO = "pandakingpunc/megazeka-sayi-ct2"
DIKTE_DEPO = "pandakingpunc/megazeka-dikte-tr-GGUF"
DIKTE_DOSYA = "megazeka-dikte-v1.4-q4_k_m.gguf"


def veri_dizini() -> Path:
    ozel = os.environ.get("MEGAZEKA_ASISTAN_EV")
    if ozel:
        return Path(ozel).expanduser().resolve()
    yerel = os.environ.get("LOCALAPPDATA")
    return Path(yerel or Path.home() / ".local" / "share") / "MegazekaAsistan"


def varsayilan_whisper(donanim=None) -> str:
    bilgi = donanim_tespit() if donanim is None else donanim
    ram = bilgi.ram_bayt
    return "small" if ram and ram < 8 * 1024**3 else "large-v3-turbo"


def varsayilan_gemma(donanim=None) -> str:
    bilgi = donanim_tespit() if donanim is None else donanim
    return gemma_oner(bilgi).anahtar


def _varsayilan_ayar_degerleri():
    bilgi = donanim_tespit()
    return varsayilan_whisper(bilgi), varsayilan_gemma(bilgi)


@dataclass
class Ayarlar:
    whisper_boyutu: str = field(default_factory=varsayilan_whisper)
    whisper_cihazi: str = "otomatik"

    sayi_etkin: bool = True
    sayi_cihazi: str = "cpu"
    sayi_depo: str = SAYI_DEPO
    yerel_sayi_klasoru: str = ""

    dikte_etkin: bool = True
    dikte_repo: str = DIKTE_DEPO
    dikte_dosya: str = DIKTE_DOSYA
    yerel_dikte_gguf: str = ""

    gemma_boyutu: str = field(default_factory=varsayilan_gemma)
    yerel_gemma_gguf: str = ""
    gemma_baglam: int = 4096

    llama_cpp_etiket: str = "b12844"
    llama_cpp_varlik: str = "llama-b12844-bin-win-vulkan-x64.zip"
    gpu_katman_dikte: int = 99
    gpu_katman_gemma: int = 99

    sistem_istemi: str = VARSAYILAN_ASISTAN_ISTEMI
    sesli_oku: bool = False
    mikrofon: int | None = None
    notlar: str = ""

    @property
    def whisper_dizini(self) -> Path:
        return veri_dizini() / "modeller" / f"whisper-{self.whisper_boyutu}"

    @property
    def motor_dizini(self) -> Path:
        return veri_dizini() / "motor" / f"llama-{self.llama_cpp_etiket}"

    @property
    def sayi_dizini(self) -> Path:
        if self.yerel_sayi_klasoru:
            return Path(self.yerel_sayi_klasoru).expanduser().resolve()
        repo = self.sayi_depo.split("/")
        return veri_dizini().joinpath("modeller", "sayi", *repo)

    @property
    def dikte_gguf_yolu(self) -> Path:
        if self.yerel_dikte_gguf:
            return Path(self.yerel_dikte_gguf).expanduser().resolve()
        repo = self.dikte_repo.split("/")
        return veri_dizini().joinpath("modeller", "dikte", *repo, self.dikte_dosya)

    @property
    def gemma_modeli(self):
        return GEMMA_SOZLUK[self.gemma_boyutu]

    @property
    def gemma_gguf_yolu(self) -> Path:
        if self.yerel_gemma_gguf:
            return Path(self.yerel_gemma_gguf).expanduser().resolve()
        model = self.gemma_modeli
        return veri_dizini().joinpath("modeller", "gemma", *model.repo.split("/"), model.dosya)

    def dogrula(self):
        if self.whisper_boyutu not in WHISPER_MODELLERI:
            raise ValueError("Geçerli bir Whisper modeli seçin.")
        if self.whisper_cihazi not in {"otomatik", "cpu", "cuda"}:
            raise ValueError("Geçerli bir Whisper cihazı seçin.")
        if self.sayi_cihazi not in {"cpu", "cuda"}:
            raise ValueError("Geçerli bir Sayı cihazı seçin (cpu veya cuda).")
        if self.gemma_boyutu not in GEMMA_SOZLUK:
            raise ValueError("Geçerli bir Gemma 4 boyutu seçin.")
        if not (512 <= self.gemma_baglam <= 131072):
            raise ValueError("Gemma bağlam uzunluğu 512 ile 131072 arasında olmalı.")
        guvenli_ad(self.llama_cpp_etiket, "llama.cpp etiketi")
        guvenli_ad(self.llama_cpp_varlik, "llama.cpp ZIP dosya adı", ".zip")

        if not self.yerel_sayi_klasoru:
            _repo_dogrula(self.sayi_depo, "Megazeka-Sayı Hugging Face repo adı")

        if self.yerel_dikte_gguf:
            if Path(self.yerel_dikte_gguf).suffix.lower() != ".gguf":
                raise ValueError("Yerel Megazeka-Dikte modeli için bir .gguf dosyası seçin.")
        else:
            _repo_dogrula(self.dikte_repo, "Megazeka-Dikte Hugging Face repo adı")
            guvenli_ad(self.dikte_dosya, "Megazeka-Dikte dosya adı", ".gguf")

        if self.yerel_gemma_gguf:
            if Path(self.yerel_gemma_gguf).suffix.lower() != ".gguf":
                raise ValueError("Yerel Gemma 4 modeli için bir .gguf dosyası seçin.")

    @classmethod
    def oku(cls) -> "Ayarlar":
        yol = veri_dizini() / "ayarlar.json"
        w_vars, g_vars = _varsayilan_ayar_degerleri()
        varsayilan = cls(whisper_boyutu=w_vars, gemma_boyutu=g_vars)
        try:
            veri = json.loads(yol.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return varsayilan
        except (OSError, ValueError) as hata:
            raise ValueError(f"Ayarlar okunamadı ({yol}): {hata}") from hata
        if not isinstance(veri, dict):
            raise ValueError(f"Ayarlar bir JSON nesnesi olmalı ({yol}).")
        for alan in fields(cls):
            if alan.name not in veri:
                continue
            deger = veri[alan.name]
            mevcut = getattr(varsayilan, alan.name)
            if alan.name == "mikrofon":
                if deger is None or (type(deger) is int and deger >= 0):
                    varsayilan.mikrofon = deger
            elif alan.name in {"gpu_katman_dikte", "gpu_katman_gemma"}:
                if type(deger) is int and 0 <= deger <= 9999:
                    setattr(varsayilan, alan.name, deger)
            elif alan.name == "gemma_baglam":
                if type(deger) is int and 512 <= deger <= 131072:
                    varsayilan.gemma_baglam = deger
            elif isinstance(mevcut, bool):
                if type(deger) is bool:
                    setattr(varsayilan, alan.name, deger)
            elif isinstance(mevcut, str):
                if isinstance(deger, str):
                    setattr(varsayilan, alan.name, deger)
        return varsayilan

    def kaydet(self):
        yol = veri_dizini() / "ayarlar.json"
        yol.parent.mkdir(parents=True, exist_ok=True)
        gecici = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=yol.parent, delete=False
            ) as dosya:
                gecici = Path(dosya.name)
                json.dump(asdict(self), dosya, ensure_ascii=False, indent=2)
                dosya.write("\n")
            gecici.replace(yol)
        finally:
            if gecici is not None:
                gecici.unlink(missing_ok=True)


def _repo_dogrula(repo_metin: str, alan: str):
    parcalar = repo_metin.split("/")
    if len(parcalar) not in {1, 2}:
        raise ValueError(f"{alan} kullanıcı/repo biçiminde olmalı.")
    for parca in parcalar:
        guvenli_ad(parca, alan)


def guvenli_ad(ad: str, alan: str, uzanti: str = ""):
    if (
        not ad
        or ad in {".", ".."}
        or ad[-1] in {".", " "}
        or any(harf in '<>:"/\\|?*' or ord(harf) < 32 for harf in ad)
        or not ad.lower().endswith(uzanti)
        or PureWindowsPath(ad).is_reserved()
    ):
        raise ValueError(f"{alan} geçersiz: {ad!r}")


__all__ = [
    "Ayarlar",
    "DIKTE_DEPO",
    "DIKTE_DOSYA",
    "SAYI_DEPO",
    "SAYI_DOSYALARI",
    "WHISPER_MODELLERI",
    "guvenli_ad",
    "varsayilan_gemma",
    "varsayilan_whisper",
    "veri_dizini",
]
