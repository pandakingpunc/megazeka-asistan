"""Megazeka-Sayı v3.0 (ByT5-base + LoRA) modelini CTranslate2 biçimine dönüştürür.

Kullanım:
  .build-sayi\\cvenv\\Scripts\\python.exe araclar\\sayi_ct2.py \\
      --taban <base-byt5-base> --adaptor <v3e-base-9000> \\
      --cikti .build-sayi\\megazeka-sayi-v3.0-ct2 --niceleme int8
"""
import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def donustur(taban: Path, adaptor: Path, cikti: Path, niceleme: str = "int8", birlesik: Path | None = None):
    import ctranslate2
    import torch
    from peft import PeftModel
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    print(f"Taban model yükleniyor: {taban}", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(str(taban), local_files_only=True)
    model = AutoModelForSeq2SeqLM.from_pretrained(
        str(taban), torch_dtype=torch.float32, local_files_only=True
    )

    print(f"LoRA adaptörü birleştiriliyor: {adaptor}", flush=True)
    peft_model = PeftModel.from_pretrained(model, str(adaptor), local_files_only=True)
    merged = peft_model.merge_and_unload()
    merged.eval()

    def _kaydet_ve_cevir(hedef_birlesik: Path):
        hedef_birlesik.mkdir(parents=True, exist_ok=True)
        print(f"Birleştirilmiş model kaydediliyor: {hedef_birlesik}", flush=True)
        merged.save_pretrained(str(hedef_birlesik), safe_serialization=True)
        tokenizer.save_pretrained(str(hedef_birlesik))

        cikti.parent.mkdir(parents=True, exist_ok=True)
        print(f"CTranslate2 dönüşümü başlıyor ({niceleme}) → {cikti}", flush=True)
        converter = ctranslate2.converters.TransformersConverter(str(hedef_birlesik))
        converter.convert(output_dir=str(cikti), quantization=niceleme, force=True)

    if birlesik is not None:
        _kaydet_ve_cevir(birlesik)
    else:
        with TemporaryDirectory(prefix="megazeka-sayi-merged-") as gecici:
            _kaydet_ve_cevir(Path(gecici))

    # Oluşan dosyaları ve sözlük özetini raporla
    dosyalar = sorted(cikti.iterdir(), key=lambda p: p.name)
    toplam = sum(p.stat().st_size for p in dosyalar if p.is_file())
    print(f"Tamamlandı ({toplam / 1e6:.1f} MB):")
    for d in dosyalar:
        if d.is_file():
            print(f"  {d.name:30s} {d.stat().st_size / 1e6:7.2f} MB")

    sozluk_yolu = cikti / "shared_vocabulary.json"
    if sozluk_yolu.is_file():
        sozluk = json.loads(sozluk_yolu.read_text(encoding="utf-8"))
        print(f"Sözlük boyutu: {len(sozluk)}, ilk 10: {sozluk[:10]!r}")


def main(argv=None):
    for akis in (sys.stdout, sys.stderr):
        if hasattr(akis, "reconfigure"):
            akis.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Megazeka-Sayı v3.0 ByT5+LoRA → CTranslate2 dönüştürücü")
    ap.add_argument("--taban", required=True, help="Yerel google/byt5-base klasörü")
    ap.add_argument("--adaptor", required=True, help="Yerel LoRA kontrol noktası klasörü")
    ap.add_argument("--cikti", required=True, help="CTranslate2 çıktı klasörü")
    ap.add_argument(
        "--niceleme",
        default="int8",
        choices=("int8", "int8_float16", "float16", "float32"),
        help="CTranslate2 ağırlık niceleme türü (varsayılan: int8)",
    )
    ap.add_argument("--birlesik", default=None, help="İsteğe bağlı: birleştirilmiş HF modelini sakla")
    args = ap.parse_args(argv)

    donustur(
        taban=Path(args.taban).resolve(),
        adaptor=Path(args.adaptor).resolve(),
        cikti=Path(args.cikti).resolve(),
        niceleme=args.niceleme,
        birlesik=Path(args.birlesik).resolve() if args.birlesik else None,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
