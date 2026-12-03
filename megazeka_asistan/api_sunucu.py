"""Hermes ve OpenAI uyumlu yerel ajanlar için HTTP API sunucusu (yalnız 127.0.0.1).

Uç noktalar:
  - GET  /health
  - GET  /v1/models                 (Gemma 4 llama-server'ına vekil)
  - POST /v1/chat/completions       (Gemma 4 llama-server'ına vekil, stream dahil)
  - POST /v1/audio/transcriptions   (Whisper → Megazeka-Sayı → Megazeka-Dikte)
"""
from __future__ import annotations

import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests

from .zincir import AsistanZinciri

_BOUNDARY = re.compile(r'boundary=(?:"([^"]+)"|([^;\s]+))', re.IGNORECASE)
_DISP_NAME = re.compile(r'\bname="([^"]+)"', re.IGNORECASE)
_DISP_FILENAME = re.compile(r'\bfilename="([^"]*)"', re.IGNORECASE)


def multipart_ayristir(content_type: str, govde: bytes) -> tuple[dict[str, str], dict[str, tuple[str, bytes]]]:
    """multipart/form-data gövdesini (alanlar, dosyalar) olarak ayrıştırır (standart kütüphanesiz saf Python)."""
    eslesme = _BOUNDARY.search(content_type or "")
    if not eslesme:
        raise ValueError("Content-Type başlığında geçerli bir multipart boundary bulunamadı.")
    sinir = (eslesme.group(1) or eslesme.group(2)).encode("latin-1")
    ayrac = b"--" + sinir

    alanlar: dict[str, str] = {}
    dosyalar: dict[str, tuple[str, bytes]] = {}

    parcalar = govde.split(ayrac)
    # İlk parça preamble, son parça '--...' epilogue.
    for parca in parcalar[1:]:
        if parca.startswith(b"--"):
            break
        if parca.startswith(b"\r\n"):
            parca = parca[2:]
        elif parca.startswith(b"\n"):
            parca = parca[1:]
        if parca.endswith(b"\r\n"):
            parca = parca[:-2]
        elif parca.endswith(b"\n"):
            parca = parca[:-1]

        bolum = parca.find(b"\r\n\r\n")
        ayrac_uzun = 4
        if bolum < 0:
            bolum = parca.find(b"\n\n")
            ayrac_uzun = 2
        if bolum < 0:
            continue

        baslik_bayt = parca[:bolum]
        icerik = parca[bolum + ayrac_uzun:]
        basliklar = {}
        for satir in baslik_bayt.decode("latin-1", errors="replace").splitlines():
            if ":" in satir:
                k, v = satir.split(":", 1)
                basliklar[k.strip().lower()] = v.strip()

        disp = basliklar.get("content-disposition", "")
        ad_es = _DISP_NAME.search(disp)
        if not ad_es:
            continue
        ad = ad_es.group(1)
        dosya_es = _DISP_FILENAME.search(disp)
        if dosya_es is not None:
            dosyalar[ad] = (dosya_es.group(1) or "ses.wav", icerik)
        else:
            alanlar[ad] = icerik.decode("utf-8", errors="replace")

    return alanlar, dosyalar


class _ApiDurumu:
    def __init__(self, ayarlar):
        self.ayarlar = ayarlar
        self.zincir = AsistanZinciri(ayarlar)
        self.transkripsiyon_kilidi = threading.Lock()
        self.gemma_kilidi = threading.Lock()

    def gemma_adresi(self) -> str:
        with self.gemma_kilidi:
            gemma = self.zincir._gemma_hazirla()
            return gemma.hazirla(lambda m: print(f"[API] {m}", file=sys.stderr, flush=True))

    def kapat(self):
        self.zincir.kapat()


def _isleyici_olustur(durum: _ApiDurumu):
    class ApiIsleyici(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):
            print(f"[API] {self.address_string()} - {format % args}", file=sys.stderr, flush=True)

        def _json_gonder(self, kod: int, veri: dict):
            govde = json.dumps(veri, ensure_ascii=False).encode("utf-8")
            self.send_response(kod)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(govde)))
            self.end_headers()
            self.wfile.write(govde)

        def _metin_gonder(self, kod: int, metin: str):
            govde = metin.encode("utf-8")
            self.send_response(kod)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(govde)))
            self.end_headers()
            self.wfile.write(govde)

        def _hata_gonder(self, kod: int, mesaj: str):
            self._json_gonder(kod, {"error": {"message": mesaj, "type": "api_error"}})

        def _govde_oku(self) -> bytes:
            uzunluk_str = self.headers.get("Content-Length")
            if not uzunluk_str or not uzunluk_str.isdigit():
                raise ValueError("Geçerli Content-Length başlığı gerekli.")
            uzunluk = int(uzunluk_str)
            if uzunluk > 200 * 1024 * 1024:
                raise ValueError("İstek gövdesi 200 MB sınırını aşıyor.")
            return self.rfile.read(uzunluk)

        def do_GET(self):
            yol = self.path.split("?", 1)[0]
            if yol == "/health":
                self._json_gonder(200, {"status": "ok"})
                return
            if yol == "/v1/models":
                self._gemma_vekil("GET", "/v1/models", None)
                return
            self._hata_gonder(404, f"Bilinmeyen uç nokta: {yol}")

        def do_POST(self):
            yol = self.path.split("?", 1)[0]
            if yol == "/v1/audio/transcriptions":
                self._transkripsiyon()
                return
            if yol == "/v1/chat/completions":
                try:
                    ham = self._govde_oku()
                    veri = json.loads(ham.decode("utf-8"))
                except (ValueError, UnicodeDecodeError) as hata:
                    self._hata_gonder(400, f"Geçersiz JSON gövdesi: {hata}")
                    return
                if isinstance(veri, dict) and "chat_template_kwargs" not in veri:
                    veri["chat_template_kwargs"] = {"enable_thinking": False}
                self._gemma_vekil(
                    "POST",
                    "/v1/chat/completions",
                    json.dumps(veri, ensure_ascii=False).encode("utf-8"),
                )
                return
            self._hata_gonder(404, f"Bilinmeyen uç nokta: {yol}")

        def _transkripsiyon(self):
            try:
                govde = self._govde_oku()
                alanlar, dosyalar = multipart_ayristir(self.headers.get("Content-Type", ""), govde)
            except ValueError as hata:
                self._hata_gonder(400, str(hata))
                return

            if "file" not in dosyalar:
                self._hata_gonder(400, "multipart gövdede 'file' alanı eksik.")
                return

            dosya_adi, icerik = dosyalar["file"]
            if not icerik:
                self._hata_gonder(400, "Gönderilen ses dosyası boş.")
                return
            uzanti = Path(dosya_adi).suffix or ".wav"
            bicim = (alanlar.get("response_format") or "json").strip().lower()
            if bicim not in {"json", "text", "verbose_json"}:
                self._hata_gonder(400, f"Desteklenmeyen response_format: {bicim}")
                return
            notlar = alanlar.get("prompt")

            gecici = None
            try:
                with NamedTemporaryFile(suffix=uzanti, delete=False) as f:
                    gecici = Path(f.name)
                    f.write(icerik)
                with durum.transkripsiyon_kilidi:
                    sonuc = durum.zincir.calistir(
                        ses=str(gecici),
                        notlar=notlar,
                        cevap_uret=False,
                        durum_bildir=lambda m: print(f"[API] {m}", file=sys.stderr, flush=True),
                    )
            except Exception as hata:
                self._hata_gonder(500, str(hata))
                return
            finally:
                if gecici is not None:
                    gecici.unlink(missing_ok=True)

            if bicim == "text":
                self._metin_gonder(200, sonuc.temiz_metin)
            elif bicim == "verbose_json":
                self._json_gonder(
                    200,
                    {
                        "text": sonuc.temiz_metin,
                        "raw_text": sonuc.ham_metin,
                        "after_sayi": sonuc.sayi_sonrasi,
                        "timings": {k: round(v, 3) for k, v in sonuc.sureler.items()},
                    },
                )
            else:
                self._json_gonder(200, {"text": sonuc.temiz_metin})

        def _gemma_vekil(self, metod: str, yol: str, govde: bytes | None):
            try:
                hedef_adres = durum.gemma_adresi() + yol
            except Exception as hata:
                self._hata_gonder(503, f"Gemma 4 sunucusu başlatılamadı: {hata}")
                return

            basliklar = {}
            if govde is not None:
                basliklar["Content-Type"] = "application/json"

            try:
                with requests.Session() as oturum:
                    oturum.trust_env = False
                    with oturum.request(
                        metod, hedef_adres, data=govde, headers=basliklar,
                        stream=True, timeout=(10, 300),
                    ) as yanit:
                        ct = yanit.headers.get("Content-Type", "application/json")
                        akis = "text/event-stream" in ct.lower()
                        self.send_response(yanit.status_code)
                        self.send_header("Content-Type", ct)
                        if akis:
                            self.send_header("Cache-Control", "no-cache")
                            self.send_header("Connection", "close")
                            self.end_headers()
                            self.close_connection = True
                            for parca in yanit.iter_content(chunk_size=None):
                                if parca:
                                    self.wfile.write(parca)
                                    self.wfile.flush()
                        else:
                            veri = yanit.content
                            self.send_header("Content-Length", str(len(veri)))
                            self.end_headers()
                            self.wfile.write(veri)
            except requests.RequestException as hata:
                self._hata_gonder(502, f"Gemma 4 sunucusuyla iletişim kurulamadı: {hata}")

    return ApiIsleyici


def sunucu_calistir(ayarlar, port: int = 8765):
    """Yalnız 127.0.0.1 üzerinde OpenAI uyumlu yerel API sunucusunu başlatır."""
    durum = _ApiDurumu(ayarlar)
    sunucu = ThreadingHTTPServer(("127.0.0.1", port), _isleyici_olustur(durum))
    print(f"Megazeka-Asistan yerel API dinliyor: http://127.0.0.1:{port}", flush=True)
    print("  POST /v1/audio/transcriptions  (Whisper → Sayı → Dikte)", flush=True)
    print("  POST /v1/chat/completions      (Gemma 4, akış destekli)", flush=True)
    print("  GET  /v1/models                (Gemma 4)", flush=True)
    print("Durdurmak için Ctrl+C.", flush=True)
    try:
        sunucu.serve_forever()
    except KeyboardInterrupt:
        print("\nYerel API sunucusu kapatılıyor…", flush=True)
    finally:
        sunucu.server_close()
        durum.kapat()
