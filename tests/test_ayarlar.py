"""Ayarlar doğrulama, kaydet/oku ve ortam değişkeni testleri."""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from megazeka_asistan.ayarlar import SAYI_DEPO, Ayarlar, veri_dizini


class AyarlarTesti(unittest.TestCase):
    def test_sayi_depo_sabiti(self):
        self.assertEqual(SAYI_DEPO, "pandakingpunc/megazeka-sayi-ct2")

    def test_kaydet_ve_oku_ev_degiskeni(self):
        with TemporaryDirectory() as gecici:
            with patch.dict(os.environ, {"MEGAZEKA_ASISTAN_EV": gecici}):
                self.assertEqual(veri_dizini(), Path(gecici).resolve())
                ayar = Ayarlar(
                    whisper_boyutu="small",
                    gemma_boyutu="e2b",
                    sayi_etkin=False,
                    dikte_etkin=True,
                    notlar="Özel terim.",
                )
                ayar.dogrula()
                ayar.kaydet()
                okunan = Ayarlar.oku()
                self.assertEqual(okunan.whisper_boyutu, "small")
                self.assertEqual(okunan.gemma_boyutu, "e2b")
                self.assertFalse(okunan.sayi_etkin)
                self.assertTrue(okunan.dikte_etkin)
                self.assertEqual(okunan.notlar, "Özel terim.")

    def test_gecersiz_gemma_boyutu_hata_verir(self):
        ayar = Ayarlar(gemma_boyutu="999b")
        with self.assertRaises(ValueError):
            ayar.dogrula()

    def test_gecersiz_yerel_gguf_uzantisi_hata_verir(self):
        ayar = Ayarlar(yerel_gemma_gguf="model.bin")
        with self.assertRaises(ValueError):
            ayar.dogrula()
