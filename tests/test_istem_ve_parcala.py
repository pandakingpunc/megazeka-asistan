"""İstem biçimi, Dikte parçalama ve devam ettirilebilir indirme birim testleri."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import requests

from megazeka_asistan.duzeltici import parcala
from megazeka_asistan.indirici import KurulumHatasi, dosya_boyutu, indir
from megazeka_asistan.istem import mesajlar, sistem_metni

BEKLENEN_YONERGE = (
    "Sen Megazeka-Dikte'sin. Kullanıcının mikrofonla söyleyip yazıya dökülen metnini temize çek: "
    "dolguları ve tekrarları at, kendini düzelttiği yerde son söylediğini tut, noktalama ve yazımı düzelt. "
    "Anlamı, tonu ve bilgiyi değiştirme, yeni bilgi ekleme. Yalnız düzeltilmiş metni yaz."
)


class IstemTesti(unittest.TestCase):
    def test_notsuz_istem_birebir(self):
        ham = "  Ee şöyle diyelim.  "
        self.assertEqual(
            mesajlar(ham),
            [
                {"role": "system", "content": BEKLENEN_YONERGE},
                {"role": "user", "content": ham},
            ],
        )
        self.assertEqual(sistem_metni(""), BEKLENEN_YONERGE)

    def test_notlu_istem_birebir(self):
        notlar = '"Klod Kod" dersem Claude Code demek istiyorum.\nİkinci satır.'
        self.assertEqual(
            mesajlar("Ham metin", " \n" + notlar + " \n"),
            [
                {"role": "system", "content": BEKLENEN_YONERGE + "\n\nKullanıcının notları:\n" + notlar},
                {"role": "user", "content": "Ham metin"},
            ],
        )


class DikteParcalamaTesti(unittest.TestCase):
    def test_bos_metin(self):
        self.assertEqual(parcala(" \r\n\t "), [])

    def test_160_kelime_tek_parca(self):
        metin = "\n".join(["Türkçe metin."] * 80)
        self.assertEqual(parcala(metin), [metin])

    def test_uzun_cumle_bolunur(self):
        kelimeler = [f"kelime{sira}" for sira in range(301)]
        parcalar = parcala(" ".join(kelimeler))
        self.assertEqual([len(p.split()) for p in parcalar], [120, 120, 61])
        self.assertEqual(" ".join(parcalar).split(), kelimeler)


class _Yanit:
    def __init__(self, kod, basliklar, bloklar=()):
        self.status_code = kod
        self.headers = basliklar
        self.bloklar = bloklar

    def __enter__(self):
        return self

    def __exit__(self, *hata):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code), response=self)

    def iter_content(self, chunk_size):
        for blok in self.bloklar:
            if isinstance(blok, Exception):
                raise blok
            yield blok


class IndirmeTesti(unittest.TestCase):
    def setUp(self):
        dizin = TemporaryDirectory()
        self.addCleanup(dizin.cleanup)
        self.hedef = Path(dizin.name) / "model.bin"
        self.parca = self.hedef.with_suffix(".bin.part")
        self.oturum = Mock()
        self.ilerle = Mock()
        self.url = "https://example.test/model"

    def test_kesintiden_sonra_range_ile_devam(self):
        self.oturum.get.side_effect = (
            _Yanit(200, {"Content-Length": "10"}, (b"0123", requests.ConnectionError())),
            _Yanit(206, {"Content-Range": "bytes 4-9/10"}, (b"456", b"789")),
        )
        with self.assertRaises(requests.ConnectionError):
            indir(self.url, self.hedef, self.oturum, 10, self.ilerle)
        self.assertEqual(self.parca.read_bytes(), b"0123")
        self.assertEqual(indir(self.url, self.hedef, self.oturum, 10, self.ilerle), 10)
        self.assertEqual(self.hedef.read_bytes(), b"0123456789")

    def test_eksik_yanit_hata_verir(self):
        self.oturum.get.return_value = _Yanit(200, {"Content-Length": "10"}, (b"0123",))
        with self.assertRaises(KurulumHatasi):
            indir(self.url, self.hedef, self.oturum, 10, self.ilerle)
        self.assertFalse(self.hedef.exists())

    def test_head_boyutu(self):
        self.oturum.head.return_value = _Yanit(200, {"Content-Length": "42"})
        self.assertEqual(dosya_boyutu(self.oturum, self.url), 42)
