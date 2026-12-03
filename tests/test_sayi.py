"""Megazeka-Sayı bayt belirteçlemesi, parçalama ve koruma filtresi birim testleri."""
import unittest

from megazeka_asistan.sayi import (
    bayt_belirtecle,
    bayt_coz,
    cumlelere_bol,
    koru,
    parcala_bayt,
)


class ByT5BelirteclemeTesti(unittest.TestCase):
    def test_turkce_gidis_donus(self):
        metin = "Toplam 1.250,50 TL ve %12,5 indirim — saat 14.30'da görüşelim! ğüşiöçİĞÜŞÖÇ"
        belirtecler = bayt_belirtecle(metin)
        self.assertEqual(belirtecler[-1], "</s>")
        self.assertEqual(len(belirtecler), len(metin.encode("utf-8")) + 1)
        self.assertEqual(bayt_coz(belirtecler), metin)

    def test_ozel_belirtecler_ve_eos_kesimi(self):
        belirtecler = ["<pad>", "A", "B", "<unk>", "C", "</s>", "D", "E"]
        self.assertEqual(bayt_coz(belirtecler), "ABC")

    def test_eos_kapali(self):
        self.assertEqual(bayt_belirtecle("abc", eos=False), ["a", "b", "c"])

    def test_gecersiz_utf8_bayt_atlanir(self):
        belirtecler = ["a", chr(0xFF), chr(0xFE), "b", "</s>"]
        self.assertEqual(bayt_coz(belirtecler), "ab")


class SayiParcalamaTesti(unittest.TestCase):
    def test_bayt_parcalama_sinira_uyar(self):
        metin = " ".join(["yüzde on iki buçuk"] * 20)
        parcalar = parcala_bayt(metin, 60)
        self.assertGreater(len(parcalar), 1)
        self.assertTrue(all(len(p.encode("utf-8")) <= 60 for p in parcalar))
        self.assertEqual(" ".join(parcalar).split(), metin.split())

    def test_cumlelere_bol(self):
        metin = "Birinci cümle bitti. İkinci cümle soru mu? Üçüncü!\nDördüncü satır."
        self.assertEqual(
            cumlelere_bol(metin),
            ["Birinci cümle bitti.", "İkinci cümle soru mu?", "Üçüncü!", "Dördüncü satır."],
        )


class KorumaFiltresiTesti(unittest.TestCase):
    def test_gecerli_para_ve_yuzde_kabul_edilir(self):
        metin, uyari = koru(
            "toplam bin iki yüz elli lira elli kuruş",
            "toplam 1.250,50 TL",
        )
        self.assertEqual(metin, "toplam 1.250,50 TL")
        self.assertEqual(uyari, [])

        metin, uyari = koru("yüzde on iki buçuk indirim", "%12,5 indirim")
        self.assertEqual(metin, "%12,5 indirim")
        self.assertEqual(uyari, [])

    def test_es_yazimli_fiil_ve_edat_geri_alinir(self):
        metin, uyari = koru("otobüse bindi", "otobüse 1.000'di")
        self.assertEqual(metin, "otobüse bindi")
        self.assertTrue(uyari)

        metin, uyari = koru("masanın altında kaldı", "masanın 6'nda kaldı")
        self.assertEqual(metin, "masanın altında kaldı")
        self.assertTrue(uyari)

        metin, uyari = koru("ona söyledim", "10'a söyledim")
        self.assertEqual(metin, "ona söyledim")
        self.assertTrue(uyari)

    def test_uydurma_rakam_ve_sozcuk_degisimi_geri_alinir(self):
        # Değer tutmuyor: yüz yirmi üç -> 999
        metin, uyari = koru("fiyatı yüz yirmi üç lira", "fiyatı 999 TL")
        self.assertEqual(metin, "fiyatı yüz yirmi üç lira")
        self.assertTrue(uyari)

        # Sayı olmayan sözcük değiştirildi: "yarın" → "bugün" geri alınır, "14'te" kabul edilir
        metin, uyari = koru("yarın saat on dörtte gel", "bugün saat 14'te gel")
        self.assertEqual(metin, "yarın saat 14'te gel")
        self.assertTrue(uyari)

    def test_bos_cikti_girdiyi_korur(self):
        metin, uyari = koru("on beş dakika", "")
        self.assertEqual(metin, "on beş dakika")
        self.assertTrue(uyari)
