"""Ortak llama-server süreç yöneticisi (Megazeka-Dikte ve Gemma 4 tarafından paylaşılır)."""
from __future__ import annotations

import atexit
import socket
import subprocess
import threading
import time
from pathlib import Path

import requests

from .ayarlar import veri_dizini


def _bos_port() -> int:
    with socket.socket() as soket:
        soket.bind(("127.0.0.1", 0))
        return soket.getsockname()[1]


def _bilinmeyen_bayrak(log: str, bayrak: str) -> bool:
    bayrak = bayrak.lower()
    return any(
        bayrak in satir
        and any(
            sozcuk in satir
            for sozcuk in ("unknown", "unrecognized", "invalid argument", "invalid option")
        )
        for satir in log.lower().splitlines()
    )


class LlamaSunucu:
    """Yerel 127.0.0.1 üzerinde tek bir GGUF modeli sunan llama-server alt süreci."""

    def __init__(
        self,
        ad: str,
        log_adi: str,
        *,
        baglam: int = 4096,
        gpu_katman: int = 99,
        fit_kullan: bool = False,
        fit_hedef_mib: int | None = None,
        kademeli_gpu: bool = False,
        ek_bayraklar: tuple[str, ...] = (),
        baslatma_zaman_asimi: int = 180,
    ):
        self.ad = ad
        self.log_yolu = veri_dizini() / log_adi
        self.baglam = baglam
        self.gpu_katman = gpu_katman
        self.fit_kullan = fit_kullan
        self.fit_hedef_mib = fit_hedef_mib
        self.kademeli_gpu = kademeli_gpu
        self.ek_bayraklar = tuple(ek_bayraklar)
        self.baslatma_zaman_asimi = baslatma_zaman_asimi

        self.surec: subprocess.Popen | None = None
        self.adres: str | None = None
        self.aktif_katman: int | str | None = None
        self._log_konumu = 0
        self._kilit = threading.Lock()
        self._kapatiliyor = threading.Event()
        atexit.register(self.kapat)

    @property
    def calisiyor_mu(self) -> bool:
        return self.surec is not None and self.surec.poll() is None

    def _acik_mi(self):
        if self._kapatiliyor.is_set():
            raise InterruptedError(f"{self.ad} durduruldu.")

    def log_sonu(self, satir_sayisi: int = 12) -> str:
        try:
            with self.log_yolu.open("rb") as log:
                konum = max(self._log_konumu, log.seek(0, 2) - 8192)
                log.seek(konum)
                satirlar = log.read().decode("utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        return "\n".join(satirlar[-satir_sayisi:])

    def _baslat(
        self,
        exe: Path,
        model_yolu: Path,
        katman: int | None,
        webui_bayragi: bool,
        fit_etkin: bool,
        ek_bayraklar: tuple[str, ...],
    ) -> subprocess.Popen:
        port = _bos_port()
        komut = [
            str(exe),
            "-m", str(model_yolu),
            "--jinja",
            "-c", str(self.baglam),
            "--host", "127.0.0.1",
            "--port", str(port),
        ]
        if fit_etkin:
            komut.extend(["--fit", "on"])
            if self.fit_hedef_mib is not None:
                komut.extend(["--fit-target", str(self.fit_hedef_mib)])
            if katman is not None:
                # --fit yalnızca belirtilmemiş parametreleri ayarlar; açık -ngl verilmezse katmanları da ayarlar.
                pass
            self.aktif_katman = "auto(--fit)"
        else:
            ngl = 0 if katman is None else katman
            komut.extend(["-ngl", str(ngl)])
            self.aktif_katman = ngl
        if webui_bayragi:
            komut.append("--no-webui")
        if ek_bayraklar:
            komut.extend(ek_bayraklar)

        with self._kilit:
            self._acik_mi()
            self.log_yolu.parent.mkdir(parents=True, exist_ok=True)
            with self.log_yolu.open("ab") as log:
                self._log_konumu = log.tell()
                self.surec = subprocess.Popen(
                    komut,
                    cwd=exe.parent,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            self.adres = f"http://127.0.0.1:{port}"
            return self.surec

    def _sureci_durdur(self):
        with self._kilit:
            surec, self.surec = self.surec, None
            if surec is None or surec.poll() is not None:
                return
            surec.terminate()
            try:
                surec.wait(timeout=3)
            except subprocess.TimeoutExpired:
                surec.kill()
                surec.wait()

    def kapat(self):
        self._kapatiliyor.set()
        self._sureci_durdur()
        atexit.unregister(self.kapat)

    def _saglik_bekle(self, oturum: requests.Session, surec: subprocess.Popen, son_zaman: float) -> str:
        while time.monotonic() < son_zaman:
            self._acik_mi()
            if surec.poll() is not None:
                return f"llama-server.exe kapandı (kod {surec.returncode})."
            try:
                timeout = max(0.05, min(0.8, son_zaman - time.monotonic()))
                with oturum.get(self.adres + "/health", timeout=timeout) as yanit:
                    if yanit.status_code == 200 and surec.poll() is None:
                        return ""
            except requests.RequestException:
                pass
            self._kapatiliyor.wait(0.2)
        return f"{self.ad} motoru {self.baslatma_zaman_asimi} saniye içinde hazır olmadı."

    def hazirla(self, oturum: requests.Session, exe: Path, model_yolu: Path, bildir):
        """Sunucuyu çalışır duruma getirir; bellek/GPU yetersizse kademeli olarak düşer."""
        self._acik_mi()
        if self.calisiyor_mu:
            return

        # Denenecek yapılandırmalar: (fit_etkin, katman)
        denemeler: list[tuple[bool, int]] = []
        if self.fit_kullan and self.gpu_katman > 0:
            denemeler.append((True, self.gpu_katman))
            denemeler.append((False, self.gpu_katman))
        else:
            denemeler.append((False, self.gpu_katman))

        if self.kademeli_gpu and self.gpu_katman > 0:
            # Kısmi GPU adımları (ör. 24, 12) ve en son CPU (0)
            for kismi in (24, 12):
                if kismi < self.gpu_katman:
                    denemeler.append((False, kismi))
        if self.gpu_katman > 0:
            denemeler.append((False, 0))

        webui_bayragi = True
        ek_bayraklar = self.ek_bayraklar
        son_zaman = time.monotonic() + self.baslatma_zaman_asimi
        bildir(f"{self.ad} motoru başlatılıyor…")

        sira = 0
        while sira < len(denemeler):
            fit_etkin, katman = denemeler[sira]
            try:
                surec = self._baslat(exe.resolve(), model_yolu.resolve(), katman, webui_bayragi, fit_etkin, ek_bayraklar)
            except InterruptedError:
                raise
            except OSError as hata:
                raise RuntimeError(f"llama-server.exe başlatılamadı: {hata}") from hata

            hata = self._saglik_bekle(oturum, surec, son_zaman)
            if not hata:
                return

            erken_kapandi = surec.poll() is not None
            self._sureci_durdur()
            log = self.log_sonu()

            if erken_kapandi and time.monotonic() < son_zaman:
                if webui_bayragi and _bilinmeyen_bayrak(log, "--no-webui"):
                    webui_bayragi = False
                    continue
                if fit_etkin and _bilinmeyen_bayrak(log, "--fit"):
                    sira += 1
                    continue
                if ek_bayraklar and any(_bilinmeyen_bayrak(log, b) for b in ek_bayraklar if b.startswith("-")):
                    ek_bayraklar = ()
                    continue
                if sira + 1 < len(denemeler):
                    sira += 1
                    sonraki_fit, sonraki_katman = denemeler[sira]
                    if sonraki_katman == 0 and not sonraki_fit:
                        bildir(f"{self.ad} GPU ile başlatılamadı. CPU ile deneniyor…")
                    else:
                        bildir(f"{self.ad} kısmi GPU ({sonraki_katman} katman) ile deneniyor…")
                    continue

            raise RuntimeError(f"{self.ad}: {hata}\nGünlük: {self.log_yolu}\n{log}".rstrip())
