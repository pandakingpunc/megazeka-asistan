"""Windows System.Speech (SAPI) tabanlı, ek bağımlılıksız Türkçe sesli okuma."""
from __future__ import annotations

import os
import subprocess
import threading

TURKCE_SES_YOK_MESAJI = "Windows'ta Türkçe ses yüklü değil: Ayarlar → Zaman ve dil → Konuşma"

_LISTELE_KOMUTU = (
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { "
    "Write-Output ($_.VoiceInfo.Culture.Name + '|' + $_.VoiceInfo.Name) }; "
    "$s.Dispose()"
)

_OKU_KOMUTU = (
    "[Console]::InputEncoding = [Text.Encoding]::UTF8; "
    "$metin = [Console]::In.ReadToEnd(); "
    "if ([string]::IsNullOrWhiteSpace($metin)) { exit 0 }; "
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "if ($env:MEGAZEKA_SES_ADI) { try { $s.SelectVoice($env:MEGAZEKA_SES_ADI) } catch {} }; "
    "$s.Speak($metin); "
    "$s.Dispose()"
)


def _powershell_bayraklari() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def sesleri_listele() -> list[tuple[str, str]]:
    """Windows'ta etkin SAPI seslerini [(kultur, ad), ...] olarak döndürür."""
    if os.name != "nt":
        return []
    try:
        sonuc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _LISTELE_KOMUTU],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=_powershell_bayraklari(),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if sonuc.returncode != 0:
        return []
    sesler = []
    for satir in sonuc.stdout.splitlines():
        if "|" in satir:
            kultur, ad = satir.split("|", 1)
            sesler.append((kultur.strip(), ad.strip()))
    return sesler


def turkce_ses_bul(sesler: list[tuple[str, str]] | None = None) -> str | None:
    """Yüklü bir Türkçe SAPI sesi varsa adını, yoksa None döndürür."""
    liste = sesleri_listele() if sesler is None else sesler
    for kultur, ad in liste:
        if kultur.lower().startswith("tr"):
            return ad
    for _, ad in liste:
        ad_k = ad.lower()
        if any(ipucu in ad_k for ipucu in ("turkish", "türkçe", "tolga", "yelda", "emel", "ahmet")):
            return ad
    return None


class SesliOkuyucu:
    """Metni arka planda Windows konuşma motoruyla okur; istendiğinde durdurulabilir."""

    def __init__(self, ses_adi: str | None = None):
        self.ses_adi = ses_adi
        self._kilit = threading.Lock()
        self._surec: subprocess.Popen | None = None

    @property
    def okuyor_mu(self) -> bool:
        with self._kilit:
            return self._surec is not None and self._surec.poll() is None

    def durdur(self):
        with self._kilit:
            surec, self._surec = self._surec, None
        if surec is not None and surec.poll() is None:
            try:
                surec.terminate()
                surec.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    surec.kill()
                except OSError:
                    pass

    def oku(self, metin: str, bitti_geri_cagir=None):
        """Metni arka planda sesli okumaya başlar (önceki okuma varsa durdurur)."""
        self.durdur()
        metin = (metin or "").strip()
        if not metin or os.name != "nt" or not self.ses_adi:
            if bitti_geri_cagir is not None:
                bitti_geri_cagir()
            return

        env = os.environ.copy()
        env["MEGAZEKA_SES_ADI"] = self.ses_adi

        def _calis():
            surec = None
            try:
                surec = subprocess.Popen(
                    ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _OKU_KOMUTU],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=env,
                    creationflags=_powershell_bayraklari(),
                )
                with self._kilit:
                    self._surec = surec
                if surec.stdin is not None:
                    try:
                        surec.stdin.write(metin.encode("utf-8"))
                        surec.stdin.close()
                    except OSError:
                        pass
                surec.wait()
            except OSError:
                pass
            finally:
                with self._kilit:
                    if self._surec is surec:
                        self._surec = None
                if bitti_geri_cagir is not None:
                    bitti_geri_cagir()

        threading.Thread(target=_calis, daemon=True).start()
