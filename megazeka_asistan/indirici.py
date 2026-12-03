"""Kurulum dosyalarının (Whisper, llama.cpp, Megazeka-Sayı, Megazeka-Dikte, Gemma 4) devam ettirilebilir indirilmesi."""
from __future__ import annotations

import os
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from zipfile import BadZipFile, ZipFile

import requests

from .ayarlar import SAYI_DOSYALARI, WHISPER_MODELLERI, veri_dizini
from .sayi.motor import sayi_dizini_hazir

ADIMLAR = (
    ("whisper", "Whisper"),
    ("motor", "Çıkarım motoru (llama.cpp)"),
    ("sayi", "Megazeka-Sayı modeli"),
    ("dikte", "Megazeka-Dikte modeli"),
    ("gemma", "Gemma 4 modeli"),
)
WHISPER_DOSYALARI = {"config.json", "model.bin", "tokenizer.json"}
AG_ZAMAN_ASIMI = (10, 30)
ARALIK = re.compile(r"bytes (\d+)-(\d+)/(\d+)")


class KurulumHatasi(RuntimeError):
    pass


@dataclass(frozen=True)
class Ilerleme:
    adim: str
    durum: str
    mesaj: str
    indirilen: int = 0
    toplam: int | None = None
    hiz: float = 0

    def boyut_metni(self) -> str:
        toplam = "?" if self.toplam is None else f"{self.toplam / 1e6:.1f} MB"
        return f"{self.indirilen / 1e6:.1f} MB / {toplam} · {self.hiz / 1e6:.2f} MB/sn"


def dosya_hazir(yol: Path) -> bool:
    return yol.is_file() and yol.stat().st_size > 0


def _whisper_gerekli(ayarlar) -> set[str]:
    if ayarlar.whisper_boyutu == "large-v3-turbo":
        return WHISPER_DOSYALARI | {"preprocessor_config.json"}
    return WHISPER_DOSYALARI


def whisper_hazir(ayarlar) -> bool:
    dizin = ayarlar.whisper_dizini
    return all(dosya_hazir(dizin / ad) for ad in _whisper_gerekli(ayarlar)) and any(
        dosya_hazir(dizin / ad) for ad in ("vocabulary.txt", "vocabulary.json")
    )


def motor_yolu(ayarlar) -> Path | None:
    dizin = ayarlar.motor_dizini
    kurulum = dizin / Path(ayarlar.llama_cpp_varlik).stem
    for konum in (kurulum, dizin):
        aday = konum / "llama-server.exe"
        if dosya_hazir(aday):
            return aday
    if kurulum.exists():
        return next(
            (aday for aday in kurulum.rglob("llama-server.exe") if dosya_hazir(aday)),
            None,
        )
    return None


def sayi_hatasi(ayarlar) -> str:
    if sayi_dizini_hazir(ayarlar.sayi_dizini):
        return ""
    if ayarlar.yerel_sayi_klasoru:
        return f"Yerel Sayı modeli klasörü eksik veya geçersiz: {ayarlar.sayi_dizini}"
    return "Megazeka-Sayı modeli eksik. Kurulumu çalıştırın veya Ayarlar'dan yerel klasör seçin."


def dikte_gguf_hatasi(ayarlar) -> str:
    if dosya_hazir(ayarlar.dikte_gguf_yolu):
        return ""
    if ayarlar.yerel_dikte_gguf:
        return f"Yerel Megazeka-Dikte GGUF dosyası bulunamadı veya boş: {ayarlar.dikte_gguf_yolu}"
    return "Megazeka-Dikte modeli eksik. Kurulumu çalıştırın."


def gemma_gguf_hatasi(ayarlar) -> str:
    if dosya_hazir(ayarlar.gemma_gguf_yolu):
        return ""
    if ayarlar.yerel_gemma_gguf:
        return f"Yerel Gemma 4 GGUF dosyası bulunamadı veya boş: {ayarlar.gemma_gguf_yolu}"
    return f"{ayarlar.gemma_modeli.ad} modeli eksik. Kurulumu çalıştırın."


def kurulum_durumu(ayarlar):
    s_hata = sayi_hatasi(ayarlar)
    d_hata = dikte_gguf_hatasi(ayarlar)
    g_hata = gemma_gguf_hatasi(ayarlar)
    return (
        (whisper_hazir(ayarlar), "İndirme gerekiyor."),
        (motor_yolu(ayarlar) is not None, "İndirme gerekiyor."),
        (not s_hata, s_hata),
        (not d_hata, d_hata),
        (not g_hata, g_hata),
    )


def _uzunluk(deger) -> int | None:
    return int(deger) if deger and deger.isascii() and deger.isdecimal() else None


def dosya_boyutu(oturum, url: str) -> int | None:
    with oturum.head(
        url, allow_redirects=True, headers={"Accept-Encoding": "identity"},
        timeout=AG_ZAMAN_ASIMI,
    ) as yanit:
        if yanit.status_code in {403, 405, 501}:
            return None
        yanit.raise_for_status()
        return _uzunluk(yanit.headers.get("Content-Length"))


def indir(url: str, hedef: Path, oturum, toplam: int | None, bildir) -> int:
    """Bir dosyayı akışla indir ve tamamlanınca .part dosyasını hedefe taşı."""
    hedef.parent.mkdir(parents=True, exist_ok=True)
    parca = hedef.with_name(hedef.name + ".part")
    konum = parca.stat().st_size if parca.exists() else 0
    if dosya_hazir(hedef):
        boyut = hedef.stat().st_size
        bildir(boyut, boyut, 0)
        return boyut
    if konum and toplam == konum:
        parca.replace(hedef)
        bildir(konum, toplam, 0)
        return konum
    if toplam is not None and konum > toplam:
        konum = 0

    bildir(konum, toplam, 0)
    baslik = {"Accept-Encoding": "identity"}
    if konum:
        baslik["Range"] = f"bytes={konum}-"
    with oturum.get(url, headers=baslik, stream=True, timeout=AG_ZAMAN_ASIMI) as yanit:
        if yanit.status_code == 416 and konum:
            mevcut_boyut = re.fullmatch(r"bytes \*/(\d+)", yanit.headers.get("Content-Range", ""))
            if mevcut_boyut and int(mevcut_boyut[1]) == konum:
                parca.replace(hedef)
                bildir(konum, konum, 0)
                return konum
            parca.unlink()
            return indir(url, hedef, oturum, toplam, bildir)
        yanit.raise_for_status()
        if yanit.status_code == 206:
            aralik = ARALIK.fullmatch(yanit.headers.get("Content-Range", ""))
            if not aralik or int(aralik[1]) != konum or int(aralik[2]) + 1 != int(aralik[3]):
                raise KurulumHatasi(f"Sunucu geçersiz bir indirme aralığı döndürdü: {hedef.name}")
            toplam = int(aralik[3])
        elif yanit.status_code == 200:
            konum = 0
            uzunluk = _uzunluk(yanit.headers.get("Content-Length"))
            toplam = uzunluk if uzunluk is not None else toplam
        else:
            raise KurulumHatasi(f"Beklenmeyen indirme yanıtı ({yanit.status_code}): {hedef.name}")

        baslangic = son_bildirim = time.monotonic()
        ilk_konum = konum
        with parca.open("ab" if konum else "wb") as dosya:
            for blok in yanit.iter_content(chunk_size=256 * 1024):
                if not blok:
                    continue
                dosya.write(blok)
                konum += len(blok)
                simdi = time.monotonic()
                if simdi - son_bildirim >= 0.25:
                    bildir(konum, toplam, (konum - ilk_konum) / max(0.001, simdi - baslangic))
                    son_bildirim = simdi
        if not konum or (toplam is not None and konum != toplam):
            raise KurulumHatasi(f"İndirme tamamlanamadı: {hedef.name}. Tekrar deneyin.")
        parca.replace(hedef)
        hiz = (konum - ilk_konum) / max(0.001, time.monotonic() - baslangic)
        bildir(konum, konum, hiz)
        return konum


def _dosyalari_indir(dosyalar, oturum, ilerle, adim: str) -> int:
    boyutlar = [
        hedef.stat().st_size if dosya_hazir(hedef) else dosya_boyutu(oturum, url)
        for url, hedef in dosyalar
    ]
    biten = 0
    for sira, (url, hedef) in enumerate(dosyalar):
        def bildir(boyut, dosya_toplami, hiz):
            kalan = boyutlar[sira + 1:]
            toplam = None
            if dosya_toplami is not None and None not in kalan:
                toplam = biten + dosya_toplami + sum(kalan)
            ilerle(Ilerleme(adim, "calisiyor", hedef.name, biten + boyut, toplam, hiz))

        biten += indir(url, hedef, oturum, boyutlar[sira], bildir)
    return biten


def _whisper_indir(ayarlar, oturum, ilerle) -> int:
    from huggingface_hub import HfApi, hf_hub_url

    repo = WHISPER_MODELLERI[ayarlar.whisper_boyutu]
    try:
        adlar = set(HfApi().list_repo_files(repo))
    except Exception as hata:
        raise KurulumHatasi(
            f"Hugging Face dosya listesi alınamadı ({repo}). Bağlantıyı kontrol edip tekrar deneyin."
        ) from hata
    sozlukler = adlar & {"vocabulary.txt", "vocabulary.json"}
    gerekli = _whisper_gerekli(ayarlar)
    if not (gerekli <= adlar and sozlukler):
        raise KurulumHatasi(f"Whisper deposunda gerekli dosyalar eksik: {repo}")
    secilen = gerekli | sozlukler | (adlar & {"preprocessor_config.json"})
    dosyalar = [
        (hf_hub_url(repo, ad), ayarlar.whisper_dizini / ad)
        for ad in sorted(secilen)
    ]
    return _dosyalari_indir(dosyalar, oturum, ilerle, "whisper")


def _motor_indir(ayarlar, oturum, ilerle) -> int:
    etiket = quote(ayarlar.llama_cpp_etiket, safe="")
    varlik = ayarlar.llama_cpp_varlik
    url = f"https://github.com/ggml-org/llama.cpp/releases/download/{etiket}/{quote(varlik)}"
    zip_yolu = ayarlar.motor_dizini / varlik
    boyut = _dosyalari_indir([(url, zip_yolu)], oturum, ilerle, "motor")
    ilerle(Ilerleme("motor", "calisiyor", "ZIP arşivi açılıyor…", boyut, boyut))
    kurulum = zip_yolu.with_suffix("")
    try:
        with TemporaryDirectory(dir=zip_yolu.parent) as gecici:
            icerik = Path(gecici) / "icerik"
            with ZipFile(zip_yolu) as arsiv:
                arsiv.extractall(icerik)
            sunucu = next(
                (yol for yol in icerik.rglob("llama-server.exe") if dosya_hazir(yol)),
                None,
            )
            if sunucu is None:
                raise KurulumHatasi("ZIP arşivinde llama-server.exe yok. Ayarlar'dan varlığı kontrol edin.")
            if kurulum.exists():
                kurulum.replace(Path(gecici) / "eski")
            icerik.replace(kurulum)
    except BadZipFile as hata:
        zip_yolu.unlink(missing_ok=True)
        raise KurulumHatasi("llama.cpp ZIP arşivi bozuk. Tekrar deneyin.") from hata
    zip_yolu.unlink(missing_ok=True)
    return boyut


def _sayi_indir(ayarlar, oturum, ilerle) -> int:
    if ayarlar.yerel_sayi_klasoru:
        raise KurulumHatasi(sayi_hatasi(ayarlar))
    from huggingface_hub import hf_hub_url

    dosyalar = [
        (hf_hub_url(ayarlar.sayi_depo, ad), ayarlar.sayi_dizini / ad)
        for ad in SAYI_DOSYALARI
    ]
    try:
        return _dosyalari_indir(dosyalar, oturum, ilerle, "sayi")
    except requests.HTTPError as hata:
        kod = hata.response.status_code if hata.response is not None else None
        if kod in {401, 403, 404}:
            raise KurulumHatasi(
                f"Megazeka-Sayı modeli Hugging Face'te bulunamadı ({ayarlar.sayi_depo}, HTTP {kod}). "
                "Ayarlar'dan yerel Sayı modeli klasörünü seçebilirsiniz."
            ) from hata
        raise


def _dikte_indir(ayarlar, oturum, ilerle) -> int:
    if ayarlar.yerel_dikte_gguf:
        raise KurulumHatasi(dikte_gguf_hatasi(ayarlar))
    from huggingface_hub import hf_hub_url

    url = hf_hub_url(ayarlar.dikte_repo, ayarlar.dikte_dosya)
    return _dosyalari_indir([(url, ayarlar.dikte_gguf_yolu)], oturum, ilerle, "dikte")


def _gemma_indir(ayarlar, oturum, ilerle) -> int:
    if ayarlar.yerel_gemma_gguf:
        raise KurulumHatasi(gemma_gguf_hatasi(ayarlar))
    from huggingface_hub import hf_hub_url

    model = ayarlar.gemma_modeli
    url = hf_hub_url(model.repo, model.dosya)
    return _dosyalari_indir([(url, ayarlar.gemma_gguf_yolu)], oturum, ilerle, "gemma")


@contextmanager
def _kurulum_kilidi():
    veri_dizini().mkdir(parents=True, exist_ok=True)
    with (veri_dizini() / "kurulum.lock").open("a+b") as dosya:
        try:
            if os.name == "nt":
                import msvcrt

                dosya.seek(0)
                msvcrt.locking(dosya.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(dosya.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as hata:
            raise KurulumHatasi("Başka bir kurulum çalışıyor. Bitince tekrar deneyin.") from hata
        yield


def _hazir_mesaji(adim: str, ayarlar) -> str:
    if adim == "sayi" and ayarlar.yerel_sayi_klasoru:
        return "Yerel klasör kullanılıyor."
    if adim == "dikte" and ayarlar.yerel_dikte_gguf:
        return "Yerel GGUF kullanılıyor."
    if adim == "gemma" and ayarlar.yerel_gemma_gguf:
        return "Yerel GGUF kullanılıyor."
    return "Hazır."


def kur(ayarlar, ilerle):
    ayarlar.dogrula()
    with _kurulum_kilidi(), requests.Session() as oturum:
        isler = (_whisper_indir, _motor_indir, _sayi_indir, _dikte_indir, _gemma_indir)
        for (adim, etiket), (hazir, _), islem in zip(
            ADIMLAR, kurulum_durumu(ayarlar), isler
        ):
            if hazir:
                ilerle(Ilerleme(adim, "hazir", _hazir_mesaji(adim, ayarlar)))
                continue
            ilerle(Ilerleme(adim, "calisiyor", "Kurulum hazırlanıyor…"))
            try:
                boyut = islem(ayarlar, oturum, ilerle)
            except requests.RequestException as hata:
                kod = hata.response.status_code if hata.response is not None else None
                if kod in {401, 403, 404}:
                    mesaj = f"{etiket} dosyası alınamadı (HTTP {kod}). Ayarları kontrol edip tekrar deneyin."
                else:
                    mesaj = f"{etiket} indirilemedi. İnternet bağlantısını kontrol edip tekrar deneyin."
                ilerle(Ilerleme(adim, "hata", mesaj))
                raise KurulumHatasi(mesaj) from hata
            except (KurulumHatasi, OSError, ValueError) as hata:
                ilerle(Ilerleme(adim, "hata", str(hata)))
                raise
            ilerle(Ilerleme(adim, "hazir", "Kurulum tamamlandı.", boyut, boyut))
