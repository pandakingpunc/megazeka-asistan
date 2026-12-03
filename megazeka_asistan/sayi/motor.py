"""Megazeka-Sayı v3.0 CTranslate2 çıkarım motoru (PyTorch/transformers bağımlılığı yok).

ByT5 bayt belirteçlemesi:
  * id 0 = "<pad>", id 1 = "</s>", id 2 = "<unk>", id (b + 3) = chr(b) (b ∈ 0..255).
  * CTranslate2 sözlüğü (`shared_vocabulary.json`) aynı eşlemeyi taşır ve `add_source_eos=false`
    olduğundan kaynak dizisinin sonuna `"</s>"` eklenir.
"""
from __future__ import annotations

import re
from pathlib import Path

from .koruma import koru, parcala_bayt

PAD_BELIRTEC = "<pad>"
EOS_BELIRTEC = "</s>"
UNK_BELIRTEC = "<unk>"
OZEL_BELIRTECLER = frozenset({PAD_BELIRTEC, EOS_BELIRTEC, UNK_BELIRTEC})

SAYI_DOSYALARI = ("config.json", "model.bin", "shared_vocabulary.json")
CUMLE_BOLUCU = re.compile(r"(?<=[.!?])\s+|(?<=[.!?][\"'”’»)])\s+|[\r\n]+")


def bayt_belirtecle(metin: str, *, eos: bool = True) -> list[str]:
    """UTF-8 metni ByT5 CTranslate2 belirteç dizgilerine çevirir (id = bayt + 3)."""
    belirtecler = [chr(b) for b in metin.encode("utf-8")]
    if eos:
        belirtecler.append(EOS_BELIRTEC)
    return belirtecler


def bayt_coz(belirtecler: list[str] | tuple[str, ...]) -> str:
    """ByT5 CTranslate2 belirteç dizgilerini UTF-8 metne geri çözer (özel belirteçler atlanır)."""
    baytlar = bytearray()
    for t in belirtecler:
        if t == EOS_BELIRTEC:
            break
        if t in OZEL_BELIRTECLER:
            continue
        if len(t) == 1:
            kod = ord(t)
            if kod < 256:
                baytlar.append(kod)
    return baytlar.decode("utf-8", errors="ignore")


def cumlelere_bol(metin: str) -> list[str]:
    """Uzun dökümü cümle düzeyinde parçalara böler (Sayı modeli cümle düzeyinde eğitildi)."""
    metin = metin.strip()
    if not metin:
        return []
    return [c.strip() for c in CUMLE_BOLUCU.split(metin) if c.strip()]


def sayi_dizini_hazir(dizin: Path) -> bool:
    return all((dizin / ad).is_file() and (dizin / ad).stat().st_size > 0 for ad in SAYI_DOSYALARI)


class SayiDonusturucu:
    """CTranslate2 tabanlı Megazeka-Sayı v3.0 motoru + saf Python koruma filtresi."""

    def __init__(
        self,
        model_dizini: str | Path,
        *,
        cihaz: str = "cpu",
        hesap_tipi: str | None = None,
        isin: int = 1,
        max_bayt: int = 192,
        is_parcacigi: int = 0,
    ):
        self.model_dizini = Path(model_dizini).expanduser().resolve()
        if not sayi_dizini_hazir(self.model_dizini):
            raise RuntimeError(
                f"Megazeka-Sayı modeli eksik veya geçersiz: {self.model_dizini}. "
                "Kurulumu çalıştırın veya Ayarlar'dan yerel Sayı modeli klasörünü seçin."
            )
        self.isin = isin
        self.max_bayt = max_bayt
        self.cihaz = cihaz
        self.hesap_tipi = hesap_tipi or ("int8_float16" if cihaz == "cuda" else "int8")
        self._is_parcacigi = is_parcacigi
        self._cevirici = None

    def _yukle(self):
        if self._cevirici is not None:
            return
        import ctranslate2

        cihaz = self.cihaz
        hesap = self.hesap_tipi
        if cihaz == "cuda":
            try:
                if ctranslate2.get_cuda_device_count() <= 0:
                    cihaz = "cpu"
                    hesap = "int8"
            except Exception:
                cihaz = "cpu"
                hesap = "int8"
        try:
            self._cevirici = ctranslate2.Translator(
                str(self.model_dizini),
                device=cihaz,
                compute_type=hesap,
                intra_threads=self._is_parcacigi,
            )
            self.cihaz = cihaz
            self.hesap_tipi = hesap
        except Exception as hata:
            if cihaz == "cuda":
                self._cevirici = ctranslate2.Translator(
                    str(self.model_dizini),
                    device="cpu",
                    compute_type="int8",
                    intra_threads=self._is_parcacigi,
                )
                self.cihaz = "cpu"
                self.hesap_tipi = "int8"
            else:
                raise RuntimeError(f"Megazeka-Sayı modeli yüklenemedi: {hata}") from hata

    def ham(self, metinler: list[str], grup: int = 32) -> list[str]:
        """Koruma olmadan ham model çıktıları (orijinal cikarim.py ile aynı parçalama ve çözme)."""
        self._yukle()
        parcalar: list[str] = []
        harita: list[tuple[int, int]] = []
        for m in metinler:
            p = [m] if len(m.encode("utf-8")) < self.max_bayt else parcala_bayt(m, self.max_bayt - 8)
            if not p:
                p = [""]
            harita.append((len(parcalar), len(p)))
            parcalar.extend(p)

        sira = sorted(range(len(parcalar)), key=lambda i: len(parcalar[i]))
        cikti = [""] * len(parcalar)
        for k in range(0, len(sira), grup):
            idx = sira[k:k + grup]
            kaynak = [bayt_belirtecle(parcalar[i]) for i in idx]
            sonuclar = self._cevirici.translate_batch(
                kaynak,
                beam_size=self.isin,
                max_decoding_length=self.max_bayt + 8,
                return_scores=False,
            )
            for i, sonuc in zip(idx, sonuclar):
                hipotez = sonuc.hypotheses[0] if sonuc.hypotheses else []
                cikti[i] = bayt_coz(hipotez)

        return [" ".join(cikti[s:s + n]) if n > 1 else cikti[s] for s, n in harita]

    def donustur(self, metinler: str | list[str], koruma: bool = True, grup: int = 32):
        """Tek metin için (metin, uyarılar), liste için [(metin, uyarılar)] döndürür."""
        tek = isinstance(metinler, str)
        liste = [metinler] if tek else list(metinler)
        if not liste:
            return ("", []) if tek else []
        hamlar = self.ham(liste, grup=grup)
        sonuc = [koru(g, h) if koruma else (h, []) for g, h in zip(liste, hamlar)]
        return sonuc[0] if tek else sonuc

    def metni_donustur(self, metin: str, koruma: bool = True, grup: int = 32) -> tuple[str, list[str]]:
        """Uzun dökümü cümlelere bölerek normalleştirir (uygulama zinciri için)."""
        cumleler = cumlelere_bol(metin)
        if not cumleler:
            return "", []
        sonuclar = self.donustur(cumleler, koruma=koruma, grup=grup)
        parcalar = [s for s, _ in sonuclar]
        uyarilar = [u for _, ul in sonuclar for u in ul]
        return " ".join(parcalar), uyarilar

    __call__ = donustur
