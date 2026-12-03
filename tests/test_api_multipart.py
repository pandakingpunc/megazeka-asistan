"""Yerel OpenAI uyumlu API multipart/form-data ayrıştırma testleri."""
import unittest

from megazeka_asistan.api_sunucu import multipart_ayristir


class MultipartAyristirmaTesti(unittest.TestCase):
    def test_dosya_ve_alanlar_crlf(self):
        ct = 'multipart/form-data; boundary="----Sinir123"'
        ses_bayt = b"RIFF\x00\x01\x02\xffWAVEfmt "
        govde = (
            b"------Sinir123\r\n"
            b'Content-Disposition: form-data; name="response_format"\r\n\r\n'
            b"text\r\n"
            b"------Sinir123\r\n"
            b'Content-Disposition: form-data; name="file"; filename="ornek.wav"\r\n'
            b"Content-Type: audio/wav\r\n\r\n"
            + ses_bayt
            + b"\r\n------Sinir123--\r\n"
        )
        alanlar, dosyalar = multipart_ayristir(ct, govde)
        self.assertEqual(alanlar, {"response_format": "text"})
        self.assertIn("file", dosyalar)
        self.assertEqual(dosyalar["file"], ("ornek.wav", ses_bayt))

    def test_sinir_eksikse_hata_verir(self):
        with self.assertRaises(ValueError):
            multipart_ayristir("application/json", b"{}")
