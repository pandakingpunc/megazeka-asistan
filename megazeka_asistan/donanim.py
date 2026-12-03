"""Donanım tespiti (RAM, ayrık GPU ve ayrılmış VRAM) ve bilgisayara göre Gemma 4 modeli önerisi."""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
from dataclasses import dataclass

try:
    import winreg
except ImportError:  # pragma: no cover
    winreg = None


DISPLAY_CLASS_KEY = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"

# Tümleşik / sanal ekran bağdaştırıcıları (paylaşımlı sistem belleği ayrılmış VRAM sayılmaz).
_SANAL_GPU = re.compile(
    r"microsoft basic display|microsoft remote display|virtual display|parsec|rdp|citrix|vmware|virtualbox|hyper-v",
    re.IGNORECASE,
)
_TUMLESIK_GPU = re.compile(
    r"\bintel\b.*\b(uhd|hd graphics|iris|graphics)\b"
    r"|\bamd\s+radeon\(tm\)\s+graphics\b"
    r"|\bamd\s+radeon\s+vega\s+\d+\b",
    re.IGNORECASE,
)
_AYRIK_INTEL = re.compile(r"\bintel\b.*\barc\b.*\b[ab]\d{3}\b", re.IGNORECASE)


@dataclass(frozen=True)
class GpuBilgisi:
    ad: str
    vram_bayt: int
    ayrik: bool = True
    kaynak: str = "kayit-defteri"

    @property
    def vram_gb(self) -> float:
        return self.vram_bayt / (1024**3)


@dataclass(frozen=True)
class DonanimBilgisi:
    ram_bayt: int
    gpular: tuple[GpuBilgisi, ...] = ()

    @property
    def ram_gb(self) -> float:
        return self.ram_bayt / (1024**3)

    @property
    def en_iyi_gpu(self) -> GpuBilgisi | None:
        ayriklar = [g for g in self.gpular if g.ayrik and g.vram_bayt > 0]
        if not ayriklar:
            return None
        return max(ayriklar, key=lambda g: g.vram_bayt)

    @property
    def vram_bayt(self) -> int:
        gpu = self.en_iyi_gpu
        return gpu.vram_bayt if gpu is not None else 0

    @property
    def vram_gb(self) -> float:
        return self.vram_bayt / (1024**3)

    def ozet(self) -> str:
        ram_metin = f"RAM {round(self.ram_gb)} GB" if self.ram_bayt > 0 else "RAM bilinmiyor"
        gpu = self.en_iyi_gpu
        if gpu is not None:
            vram_metin = f"{round(gpu.vram_gb)} GB" if gpu.vram_gb >= 1 else f"{gpu.vram_bayt // (1024**2)} MB"
            return f"{ram_metin}, {gpu.ad} {vram_metin}"
        if self.gpular:
            return f"{ram_metin}, ayrık GPU yok ({self.gpular[0].ad})"
        return f"{ram_metin}, ayrık GPU yok"


@dataclass(frozen=True)
class GemmaModeli:
    anahtar: str
    ad: str
    repo: str
    dosya: str
    boyut_bayt: int
    min_vram_gb: float
    min_ram_gb: float
    aciklama: str

    @property
    def boyut_gb(self) -> float:
        return self.boyut_bayt / 1e9

    def boyut_etiketi(self) -> str:
        return f"{self.boyut_gb:.1f}".replace(".", ",") + " GB"


# Resmî Google QAT Q4_0 GGUF adayları (Apache-2.0, kapılı değil; yalnız metin modeli, mmproj inmez).
# Eşikler `reports/bellek-olcumu.md` ölçüm ve hesaplarına dayanır (Whisper + Sayı + Dikte + Gemma birlikte):
#   - Sabit temel yük (ölçülen): Masaüstü ~1,5 GB VRAM + Dikte v1.4 ~2,87 GB VRAM (Whisper ve Sayı CPU'da).
#   - E2B (ölçülen): GPU'da +1,34 GB VRAM (68–93 tok/sn, PLE CPU_Mapped); CPU'da 16,5 tok/sn → ayrık GPU şart değil.
#   - E4B (ölçülen): GPU'da +2,91 GB VRAM (toplam 7,24/8,0 GB, 62–66 tok/sn, PLE CPU_Mapped); CPU'da 8,1–8,8 tok/sn
#     (<10 tok/sn akıcılık sınırı) → 8 GB+ ayrık VRAM ve 16 GB+ RAM gerekli.
#   - 12B, 26B A4B, 31B (ölçülmedi, hesaplandı): dosya boyutu + Dikte (2,9 GB) + sistem/KV marjı ile muhafazakâr eşikler;
#     yalnız ihtiyacı açıkça karşılayan büyük kartlarda önerilir (12B→16 GB, 26B→24 GB, 31B→32 GB VRAM).
GEMMA_MODELLERI: tuple[GemmaModeli, ...] = (
    GemmaModeli(
        anahtar="e2b",
        ad="Gemma 4 E2B",
        repo="google/gemma-4-E2B-it-qat-q4_0-gguf",
        dosya="gemma-4-E2B_q4_0-it.gguf",
        boyut_bayt=3_349_516_256,
        min_vram_gb=0.0,
        min_ram_gb=8.0,
        aciklama="En hafif seçenek; CPU'da bile akıcı (~16,5 tok/sn), 8 GB+ RAM için.",
    ),
    GemmaModeli(
        anahtar="e4b",
        ad="Gemma 4 E4B",
        repo="google/gemma-4-E4B-it-qat-q4_0-gguf",
        dosya="gemma-4-E4B_q4_0-it.gguf",
        boyut_bayt=5_154_941_280,
        min_vram_gb=7.5,
        min_ram_gb=15.0,
        aciklama="Dengeli seçenek; 8 GB+ ayrık VRAM ve 16 GB+ RAM'de akıcı (~65 tok/sn).",
    ),
    GemmaModeli(
        anahtar="12b",
        ad="Gemma 4 12B",
        repo="google/gemma-4-12B-it-qat-q4_0-gguf",
        dosya="gemma-4-12b-it-qat-q4_0.gguf",
        boyut_bayt=6_975_879_296,
        min_vram_gb=15.0,
        min_ram_gb=15.0,
        aciklama="Yüksek kalite (hesaplanan eşik); 16 GB+ ayrık VRAM ve 16 GB+ RAM önerilir.",
    ),
    GemmaModeli(
        anahtar="26b",
        ad="Gemma 4 26B A4B",
        repo="google/gemma-4-26B-A4B-it-qat-q4_0-gguf",
        dosya="gemma-4-26B_q4_0-it.gguf",
        boyut_bayt=14_439_363_584,
        min_vram_gb=22.0,
        min_ram_gb=30.0,
        aciklama="MoE aktif 4B (hesaplanan eşik); 24 GB+ ayrık VRAM ve 32 GB+ RAM gerekir.",
    ),
    GemmaModeli(
        anahtar="31b",
        ad="Gemma 4 31B",
        repo="google/gemma-4-31B-it-qat-q4_0-gguf",
        dosya="gemma-4-31B_q4_0-it.gguf",
        boyut_bayt=17_651_001_568,
        min_vram_gb=28.0,
        min_ram_gb=30.0,
        aciklama="En büyük yoğun model (hesaplanan eşik); 32 GB+ ayrık VRAM ve 32 GB+ RAM gerekir.",
    ),
)

GEMMA_SOZLUK: dict[str, GemmaModeli] = {m.anahtar: m for m in GEMMA_MODELLERI}


@dataclass(frozen=True)
class GemmaOnerisi:
    anahtar: str
    model: GemmaModeli
    neden: str
    uyarilar: dict[str, str]  # model anahtarı -> sığmama/yavaşlık uyarısı (uygunsa boş dizgi)


def _ayrik_gpu_mu(ad: str, vram_bayt: int) -> bool:
    if not ad or _SANAL_GPU.search(ad):
        return False
    if _AYRIK_INTEL.search(ad):
        return vram_bayt >= 2 * 1024**3
    if _TUMLESIK_GPU.search(ad):
        return False
    # 1 GB altı "ayrılmış" bellek çoğunlukla tümleşik GPU için ayrılmış sabit arabellek olur.
    if vram_bayt < 1024**3:
        return False
    return True


def _ram_tespit() -> int:
    if os.name == "nt":
        try:
            durum = (ctypes.c_uint64 * 8)()
            ctypes.cast(durum, ctypes.POINTER(ctypes.c_uint32))[0] = ctypes.sizeof(durum)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(durum)):
                return int(durum[1])
        except (AttributeError, OSError):
            return 0
    else:
        try:
            return int(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"))
        except (AttributeError, OSError, ValueError):
            return 0
    return 0


def _reg_bayt_coz(deger) -> int:
    if isinstance(deger, int):
        return max(0, deger)
    if isinstance(deger, (bytes, bytearray)) and len(deger) in (4, 8):
        return int.from_bytes(deger, "little", signed=False)
    return 0


def _kayit_defteri_gpulari() -> list[GpuBilgisi]:
    if os.name != "nt" or winreg is None:
        return []
    gpular: list[GpuBilgisi] = []
    try:
        ana = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, DISPLAY_CLASS_KEY)
    except OSError:
        return []
    with ana:
        sira = 0
        while True:
            try:
                alt_ad = winreg.EnumKey(ana, sira)
                sira += 1
            except OSError:
                break
            if not alt_ad.isdigit():
                continue
            try:
                alt = winreg.OpenKey(ana, alt_ad)
            except OSError:
                continue
            with alt:
                try:
                    ad, _ = winreg.QueryValueEx(alt, "DriverDesc")
                except OSError:
                    continue
                if not isinstance(ad, str) or not ad.strip():
                    continue
                ad = ad.strip()
                if _SANAL_GPU.search(ad):
                    continue
                vram = 0
                for alan in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
                    try:
                        ham, _ = winreg.QueryValueEx(alt, alan)
                        vram = _reg_bayt_coz(ham)
                        if vram > 0:
                            break
                    except OSError:
                        continue
                gpular.append(
                    GpuBilgisi(
                        ad=ad,
                        vram_bayt=vram,
                        ayrik=_ayrik_gpu_mu(ad, vram),
                        kaynak="kayit-defteri",
                    )
                )
    return gpular


def _nvidia_smi_gpulari() -> list[GpuBilgisi]:
    try:
        sonuc = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if sonuc.returncode != 0:
        return []
    gpular: list[GpuBilgisi] = []
    for satir in sonuc.stdout.splitlines():
        if "," not in satir:
            continue
        ad, mib = satir.rsplit(",", 1)
        ad = ad.strip()
        try:
            vram = int(float(mib.strip())) * 1024 * 1024
        except ValueError:
            continue
        if ad and vram > 0:
            gpular.append(GpuBilgisi(ad=ad, vram_bayt=vram, ayrik=True, kaynak="nvidia-smi"))
    return gpular


def _gpulari_birlestir(reg_liste: list[GpuBilgisi], nv_liste: list[GpuBilgisi]) -> tuple[GpuBilgisi, ...]:
    if not nv_liste:
        return tuple(reg_liste)
    # NVIDIA kartlarında nvidia-smi değerini (MiB bazlı kesin bellek) esas al; diğer üreticileri kayıt defterinden koru.
    diger = [g for g in reg_liste if "nvidia" not in g.ad.lower()]
    return tuple(nv_liste + diger)


def donanim_tespit() -> DonanimBilgisi:
    """Toplam RAM ve ayrılmış VRAM'li ekran kartlarını tespit eder; başarısızsa güvenli varsayılana düşer."""
    ram = _ram_tespit()
    reg_gpu = _kayit_defteri_gpulari()
    nv_gpu = _nvidia_smi_gpulari()
    return DonanimBilgisi(ram_bayt=ram, gpular=_gpulari_birlestir(reg_gpu, nv_gpu))


def _etiket_gb(deger: float) -> int:
    """Uyarı metinleri için teknik tolerans eşiğini kullanıcı dostu nominal GB'a yuvarlar (ör. 7.5→8, 22→24, 28→32)."""
    for nominal in (4, 6, 8, 12, 16, 20, 24, 32, 48, 64):
        if deger <= nominal and (nominal - deger) <= 4.0:
            return nominal
    return round(deger)


def _model_uyarisi(model: GemmaModeli, donanim: DonanimBilgisi) -> str:
    if donanim.ram_bayt <= 0:
        if model.anahtar == "e2b":
            return ""
        return "Donanım tespit edilemedi; bu boyut belleğe sığmayabilir."
    ram_gb = donanim.ram_gb
    vram_gb = donanim.vram_gb
    eksikler = []
    if ram_gb < model.min_ram_gb:
        eksikler.append(f"en az {_etiket_gb(model.min_ram_gb)} GB RAM önerilir")
    if model.min_vram_gb > 0 and vram_gb < model.min_vram_gb:
        eksikler.append(f"en az {_etiket_gb(model.min_vram_gb)} GB ayrık VRAM önerilir")
    if not eksikler:
        return ""
    return "Yavaş çalışabilir veya belleğe sığmayabilir (" + ", ".join(eksikler) + ")."


def gemma_oner(donanim: DonanimBilgisi) -> GemmaOnerisi:
    """Whisper + Megazeka-Dikte + Gemma aynı anda akıcı çalışacak en büyük Gemma 4 modelini önerir."""
    uyarilar = {m.anahtar: _model_uyarisi(m, donanim) for m in GEMMA_MODELLERI}

    if donanim.ram_bayt <= 0:
        model = GEMMA_SOZLUK["e2b"]
        return GemmaOnerisi(
            anahtar=model.anahtar,
            model=model,
            neden="Donanım bilgisi okunamadı; güvenli seçenek olarak Gemma 4 E2B önerildi.",
            uyarilar=uyarilar,
        )

    ram_gb = donanim.ram_gb
    vram_gb = donanim.vram_gb

    # En büyük uygun modeli seç (Whisper + Dikte + Gemma birlikte bellek ve hız ölçümünden türetilmiş eşikler).
    secilen = GEMMA_SOZLUK["e2b"]
    for aday in reversed(GEMMA_MODELLERI):
        if ram_gb >= aday.min_ram_gb and vram_gb >= aday.min_vram_gb:
            secilen = aday
            break

    if vram_gb < 1.0:
        neden = f"Ayrık GPU bulunamadı ({donanim.ozet()}); CPU'da en akıcı seçenek Gemma 4 E2B."
    else:
        neden = f"Bilgisayarınız: {donanim.ozet()} → Önerilen: {secilen.ad} ({secilen.boyut_etiketi()})"

    return GemmaOnerisi(
        anahtar=secilen.anahtar,
        model=secilen,
        neden=neden,
        uyarilar=uyarilar,
    )
