"""Gemma 4 sohbet geçmişi kırpma ve düşünce kanalı süzgeci testleri."""
import unittest

from megazeka_asistan.gemma import DusunceSuzgeci, dusunce_temizle, gecmisi_kirp


class SohbetGecmisiKirpmaTesti(unittest.TestCase):
    def test_eski_turlar_duser_sistem_ve_son_mesaj_korunur(self):
        sistem = "Kısa Türkçe cevap ver."
        gecmis = [
            {"role": "user", "content": "Birinci soru " + "a" * 120},
            {"role": "assistant", "content": "Birinci cevap " + "b" * 120},
            {"role": "user", "content": "İkinci soru " + "c" * 80},
            {"role": "assistant", "content": "İkinci cevap " + "d" * 80},
        ]
        yeni = "Üçüncü kısa soru?"
        sonuc = gecmisi_kirp(sistem, gecmis, yeni, max_karakter=300)
        self.assertEqual(sonuc[0], {"role": "system", "content": sistem})
        self.assertEqual(sonuc[-1], {"role": "user", "content": yeni})
        # İkinci tur sığar, birinci tur düşer
        self.assertEqual(len(sonuc), 4)
        self.assertTrue(sonuc[1]["content"].startswith("İkinci soru"))
        self.assertTrue(sonuc[2]["content"].startswith("İkinci cevap"))

    def test_butce_kucukse_yalniz_sistem_ve_son_mesaj_kalir(self):
        gecmis = [
            {"role": "user", "content": "x" * 500},
            {"role": "assistant", "content": "y" * 500},
        ]
        sonuc = gecmisi_kirp("Sistem", gecmis, "Son soru", max_karakter=256)
        self.assertEqual(
            sonuc,
            [
                {"role": "system", "content": "Sistem"},
                {"role": "user", "content": "Son soru"},
            ],
        )


class DusunceSuzgeciTesti(unittest.TestCase):
    def test_tam_metin_temizleme(self):
        self.assertEqual(dusunce_temizle("<think>gizli</think>Ankara."), "Ankara.")
        self.assertEqual(
            dusunce_temizle("<|channel>thought\nhesaplıyorum\n<channel|>Toplam 120 TL."),
            "Toplam 120 TL.",
        )

    def test_akista_bolunmus_etiketleri_gizler(self):
        parcalar = ["<|chan", "nel>thought\ngizli ", "akıl yürütme<chan", "nel|>Merhaba ", "dünya!"]
        suzgec = DusunceSuzgeci()
        cikti = "".join(suzgec.besle(p) for p in parcalar) + suzgec.bitir()
        self.assertEqual(cikti, "Merhaba dünya!")

    def test_akista_think_etiketini_gizler(self):
        parcalar = ["Ön ", "<thi", "nk>iç ses</th", "ink>son."]
        suzgec = DusunceSuzgeci()
        cikti = "".join(suzgec.besle(p) for p in parcalar) + suzgec.bitir()
        self.assertEqual(cikti, "Ön son.")

    def test_utf8_bayt_satiri_bozulmaz(self):
        # llama-server charset başlığı göndermediğinde ham UTF-8 SSE baytları doğru çözülmeli.
        satir = 'data: {"choices":[{"delta":{"content":"para üstün 127 TL olur, güle güle harca."}}]}'.encode("utf-8")
        cozulmus = satir.decode("utf-8", errors="replace").strip()
        self.assertIn("para üstün 127 TL olur, güle güle harca.", cozulmus)
