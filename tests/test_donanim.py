"""Sahte donanım profilleriyle Gemma 4 öneri ve uyarı eşlemesi testleri."""
import unittest

from megazeka_asistan.donanim import DonanimBilgisi, GpuBilgisi, _ayrik_gpu_mu, gemma_oner

GB = 1024**3


class DonanimOneriTesti(unittest.TestCase):
    def test_bilinmeyen_donanim_guvenli_e2b_onerir(self):
        oneri = gemma_oner(DonanimBilgisi(ram_bayt=0, gpular=()))
        self.assertEqual(oneri.anahtar, "e2b")
        self.assertEqual(oneri.uyarilar["e2b"], "")
        self.assertTrue(oneri.uyarilar["e4b"])

    def test_ayrik_gpu_yoksa_e2b_onerilir(self):
        donanim = DonanimBilgisi(
            ram_bayt=16 * GB,
            gpular=(GpuBilgisi("Intel(R) UHD Graphics", 128 * 1024**2, ayrik=False),),
        )
        self.assertIsNone(donanim.en_iyi_gpu)
        oneri = gemma_oner(donanim)
        self.assertEqual(oneri.anahtar, "e2b")
        self.assertTrue(oneri.uyarilar["e4b"])

    def test_rtx_4060_8gb_16gb_ram_e4b_onerir(self):
        donanim = DonanimBilgisi(
            ram_bayt=16 * GB,
            gpular=(GpuBilgisi("NVIDIA GeForce RTX 4060", 8188 * 1024**2, ayrik=True),),
        )
        oneri = gemma_oner(donanim)
        self.assertEqual(oneri.anahtar, "e4b")
        self.assertEqual(oneri.uyarilar["e2b"], "")
        self.assertEqual(oneri.uyarilar["e4b"], "")
        self.assertTrue(oneri.uyarilar["12b"])

    def test_12gb_vram_16gb_ram_12b_onerir(self):
        donanim = DonanimBilgisi(
            ram_bayt=16 * GB,
            gpular=(GpuBilgisi("NVIDIA GeForce RTX 3060", 12 * GB, ayrik=True),),
        )
        oneri = gemma_oner(donanim)
        self.assertEqual(oneri.anahtar, "12b")
        self.assertEqual(oneri.uyarilar["12b"], "")
        self.assertTrue(oneri.uyarilar["26b"])

    def test_24gb_vram_32gb_ram_31b_onerir(self):
        donanim = DonanimBilgisi(
            ram_bayt=32 * GB,
            gpular=(GpuBilgisi("NVIDIA GeForce RTX 4090", 24 * GB, ayrik=True),),
        )
        oneri = gemma_oner(donanim)
        self.assertEqual(oneri.anahtar, "31b")
        self.assertEqual(oneri.uyarilar["31b"], "")

    def test_tumlesik_ve_sanal_gpu_filtresi(self):
        self.assertFalse(_ayrik_gpu_mu("Intel(R) UHD Graphics 770", 4 * GB))
        self.assertFalse(_ayrik_gpu_mu("Microsoft Basic Display Adapter", 4 * GB))
        self.assertFalse(_ayrik_gpu_mu("AMD Radeon(TM) Graphics", 512 * 1024**2))
        self.assertTrue(_ayrik_gpu_mu("NVIDIA GeForce RTX 4060", 8 * GB))
        self.assertTrue(_ayrik_gpu_mu("AMD Radeon RX 7800 XT", 16 * GB))
        self.assertTrue(_ayrik_gpu_mu("Intel(R) Arc(TM) A770 Graphics", 16 * GB))
