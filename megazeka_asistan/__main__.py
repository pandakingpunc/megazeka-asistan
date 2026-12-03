"""Megazeka-Asistan komut satırı ve arayüz giriş noktası."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .ayarlar import Ayarlar


class TurkceArgumanlar(argparse.ArgumentParser):
    def format_usage(self):
        return super().format_usage().replace("usage:", "kullanım:", 1)

    def format_help(self):
        return super().format_help().replace("usage:", "kullanım:", 1)

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"Hata: {message}\n")


def _argumanlar(argv):
    parser = TurkceArgumanlar(
        prog="python -m megazeka_asistan",
        description="Tamamen yerel Türkçe sesli asistan: Whisper → Megazeka-Sayı → Megazeka-Dikte → Gemma 4.",
        add_help=False,
    )
    parser._optionals.title = "seçenekler"
    parser.add_argument("-h", "--help", action="help", help="Bu yardım metnini göster.")

    kip = parser.add_mutually_exclusive_group()
    kip.add_argument("--kurulum", action="store_true", help="Eksik kurulum dosyalarını indir.")
    kip.add_argument("--donanim", action="store_true", help="Tespit edilen donanımı ve Gemma 4 önerisini yazdır.")
    kip.add_argument("--metin", metavar="METİN", help="Zinciri verilen ham metinle çalıştır ve her aşamayı yazdır.")
    kip.add_argument("--dosya", metavar="YOL", help="Zinciri ses dosyasıyla çalıştır ve her aşamayı yazdır.")
    kip.add_argument("--sunucu", action="store_true", help="OpenAI uyumlu yerel HTTP API sunucusunu başlat.")

    parser.add_argument("--port", type=int, default=8765, help="API sunucu portu (varsayılan: 8765).")
    parser.add_argument("--notlar", metavar="METİN", help="Megazeka-Dikte için kişisel notlar.")
    parser.add_argument("--gguf-dikte", metavar="YOL", help="Yerel Megazeka-Dikte GGUF dosya yolu.")
    parser.add_argument("--gguf-gemma", metavar="YOL", help="Yerel Gemma 4 GGUF dosya yolu.")
    parser.add_argument("--sayi-klasoru", metavar="KLASÖR", help="Yerel Megazeka-Sayı CTranslate2 klasörü.")
    parser.add_argument("--sayi-kapali", action="store_true", help="Megazeka-Sayı aşamasını atla.")
    parser.add_argument("--dikte-kapali", action="store_true", help="Megazeka-Dikte aşamasını atla.")

    args = parser.parse_args(argv)
    if args.port < 1 or args.port > 65535:
        parser.error("--port 1 ile 65535 arasında olmalı.")
    return args


def _durum(mesaj: str):
    print(mesaj, file=sys.stderr, flush=True)


def _donanim_yazdir():
    from .donanim import GEMMA_MODELLERI, donanim_tespit, gemma_oner

    bilgi = donanim_tespit()
    oneri = gemma_oner(bilgi)
    print(f"Donanım : {bilgi.ozet()}")
    if bilgi.gpular:
        for gpu in bilgi.gpular:
            tur = "ayrık" if gpu.ayrik else "tümleşik/paylaşımlı"
            print(f"  GPU   : {gpu.ad} · {gpu.vram_gb:.2f} GB ({tur}, {gpu.kaynak})")
    print(f"Öneri   : {oneri.model.ad} ({oneri.model.boyut_etiketi()}) — {oneri.neden}")
    print("\nAday Gemma 4 modelleri (resmî QAT Q4_0 GGUF):")
    for m in GEMMA_MODELLERI:
        isaret = " [önerilen]" if m.anahtar == oneri.anahtar else ""
        uyari = oneri.uyarilar.get(m.anahtar, "")
        ek = f" — UYARI: {uyari}" if uyari else ""
        print(f"  - {m.ad:16s} ({m.boyut_etiketi():>6s}) · {m.repo}/{m.dosya}{isaret}{ek}")


def _kurulum(ayarlar: Ayarlar):
    from .indirici import ADIMLAR, kur

    etiketler = dict(ADIMLAR)

    def bildir(olay):
        metin = f"{etiketler[olay.adim]} · {olay.mesaj}"
        if olay.indirilen or olay.toplam is not None:
            metin += f" · {olay.boyut_metni()}"
        if olay.durum != "hata":
            print(metin, flush=True)

    kur(ayarlar, bildir)


def _zinciri_calistir(args, ayarlar: Ayarlar):
    from .zincir import AsistanZinciri

    if args.dosya is not None and not Path(args.dosya).is_file():
        raise ValueError(f"Ses dosyası bulunamadı: {args.dosya}")
    if args.metin is not None and not args.metin.strip():
        raise ValueError("Çalıştırmak için boş olmayan bir metin girin.")

    zincir = AsistanZinciri(ayarlar)
    gemma_basladi = False

    def parca_yaz(parca: str):
        nonlocal gemma_basladi
        if not gemma_basladi:
            print("\n=== Gemma 4 cevabı ===", flush=True)
            gemma_basladi = True
        print(parca, end="", flush=True)

    try:
        sonuc = zincir.calistir(
            ses=str(Path(args.dosya).resolve()) if args.dosya is not None else None,
            metin=args.metin,
            notlar=args.notlar,
            cevap_uret=True,
            parca_al=parca_yaz,
            durum_bildir=_durum,
        )
    finally:
        zincir.kapat()

    if gemma_basladi:
        print("", flush=True)

    # Özet bloklarını düzenli biçimde göster
    print("\n--- Aşama çıktıları ---")
    if args.dosya is not None:
        print(f"[Whisper]        {sonuc.ham_metin}")
    else:
        print(f"[Girdi]          {sonuc.ham_metin}")
    if ayarlar.sayi_etkin:
        print(f"[Megazeka-Sayı]  {sonuc.sayi_sonrasi}")
    else:
        print("[Megazeka-Sayı]  (kapalı)")
    if ayarlar.dikte_etkin:
        print(f"[Megazeka-Dikte] {sonuc.dikte_sonrasi}")
    else:
        print("[Megazeka-Dikte] (kapalı)")
    print(f"[Temiz metin]    {sonuc.temiz_metin}")
    if not gemma_basladi and sonuc.cevap:
        print(f"[Gemma 4]        {sonuc.cevap}")

    sure_parcalari = []
    if "whisper" in sonuc.sureler:
        cihaz = f" ({sonuc.whisper_cihaz.upper()})" if sonuc.whisper_cihaz else ""
        sure_parcalari.append(f"Whisper{cihaz} {sonuc.sureler['whisper']:.2f} sn")
    if "sayi" in sonuc.sureler:
        sure_parcalari.append(f"Sayı {sonuc.sureler['sayi']:.2f} sn")
    if "dikte" in sonuc.sureler:
        sure_parcalari.append(f"Dikte {sonuc.sureler['dikte']:.2f} sn")
    if "gemma" in sonuc.sureler:
        sure_parcalari.append(f"Gemma {sonuc.sureler['gemma']:.2f} sn")
    if sure_parcalari:
        print("\nSüreler · " + " · ".join(sure_parcalari))


def _cli_override_uygula(ayarlar: Ayarlar, args):
    if args.gguf_dikte is not None:
        ayarlar.yerel_dikte_gguf = args.gguf_dikte.strip()
        if not ayarlar.yerel_dikte_gguf:
            raise ValueError("--gguf-dikte için yerel bir .gguf dosya yolu belirtin.")
    if args.gguf_gemma is not None:
        ayarlar.yerel_gemma_gguf = args.gguf_gemma.strip()
        if not ayarlar.yerel_gemma_gguf:
            raise ValueError("--gguf-gemma için yerel bir .gguf dosya yolu belirtin.")
    if args.sayi_klasoru is not None:
        ayarlar.yerel_sayi_klasoru = args.sayi_klasoru.strip()
        if not ayarlar.yerel_sayi_klasoru:
            raise ValueError("--sayi-klasoru için yerel bir model klasörü belirtin.")
    if args.sayi_kapali:
        ayarlar.sayi_etkin = False
    if args.dikte_kapali:
        ayarlar.dikte_etkin = False


def main(argv=None):
    for akis in (sys.stdout, sys.stderr):
        if hasattr(akis, "reconfigure"):
            akis.reconfigure(encoding="utf-8")

    args = _argumanlar(argv)
    if args.donanim:
        _donanim_yazdir()
        return 0

    cli_kipi = args.kurulum or args.sunucu or args.metin is not None or args.dosya is not None
    if not cli_kipi:
        from .arayuz import calistir

        return calistir(
            gguf_dikte=args.gguf_dikte,
            gguf_gemma=args.gguf_gemma,
            sayi_klasoru=args.sayi_klasoru,
        )

    try:
        ayarlar = Ayarlar.oku()
        _cli_override_uygula(ayarlar, args)
        ayarlar.dogrula()
        if args.kurulum:
            _kurulum(ayarlar)
        elif args.sunucu:
            from .api_sunucu import sunucu_calistir

            sunucu_calistir(ayarlar, port=args.port)
        else:
            _zinciri_calistir(args, ayarlar)
    except KeyboardInterrupt:
        _durum("İşlem durduruldu.")
        return 130
    except (OSError, RuntimeError, ValueError, ImportError) as hata:
        _durum(f"Hata: {hata}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
