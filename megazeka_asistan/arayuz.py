"""Megazeka-Asistan PySide6 masaüstü arayüzü (Megazeka-Dikte ile aynı görsel aile)."""
from __future__ import annotations

import sys
from dataclasses import replace
from threading import Event
from time import monotonic

from PySide6.QtCore import QThread, QTimer, Qt, Signal
from PySide6.QtGui import QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .ayarlar import Ayarlar
from .donanim import GEMMA_MODELLERI, donanim_tespit, gemma_oner
from .indirici import ADIMLAR, Ilerleme, kur, kurulum_durumu
from .istem import VARSAYILAN_ASISTAN_ISTEMI
from .kayit import Kayit, mikrofonlar
from .sesli_oku import TURKCE_SES_YOK_MESAJI, SesliOkuyucu, turkce_ses_bul
from .zincir import AsistanZinciri

ZINCIR_ASAMALARI = (
    ("whisper", "Whisper"),
    ("sayi", "Sayı"),
    ("dikte", "Dikte"),
    ("gemma", "Gemma 4"),
)


def _dugme(metin: str, fn) -> QPushButton:
    dugme = QPushButton(metin)
    dugme.clicked.connect(fn)
    return dugme


def _etiket(metin: str = "") -> QLabel:
    etiket = QLabel(metin)
    etiket.setWordWrap(True)
    etiket.setTextFormat(Qt.TextFormat.PlainText)
    return etiket


def _gemma_secenekleri_doldur(kutu: QComboBox, oneri, secili_anahtar: str):
    kutu.blockSignals(True)
    kutu.clear()
    for m in GEMMA_MODELLERI:
        etiket = f"{m.ad} ({m.boyut_etiketi()})"
        if m.anahtar == oneri.anahtar:
            etiket += " — Önerilen"
        elif oneri.uyarilar.get(m.anahtar):
            etiket += " — Uyarı"
        kutu.addItem(etiket, m.anahtar)
    idx = kutu.findData(secili_anahtar)
    kutu.setCurrentIndex(max(0, idx))
    kutu.blockSignals(False)


def _koyu_tema_mi() -> bool:
    uyg = QApplication.instance()
    if uyg is None:
        return False
    return uyg.palette().color(QPalette.ColorRole.Window).lightness() < 128


class ZincirSeridi(QFrame):
    """Üstte Whisper → Sayı → Dikte → Gemma 4 durum ve süre şeridi."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._koyu = _koyu_tema_mi()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        if self._koyu:
            self.setStyleSheet(
                "ZincirSeridi { background: #262a32; border: 1px solid #3a404d; border-radius: 6px; }"
            )
        else:
            self.setStyleSheet(
                "ZincirSeridi { background: #f4f6f9; border: 1px solid #d5dbe3; border-radius: 6px; }"
            )
        duzen = QHBoxLayout(self)
        duzen.setContentsMargins(10, 6, 10, 6)
        duzen.setSpacing(6)
        self._etiketler: dict[str, QLabel] = {}
        for sira, (anahtar, ad) in enumerate(ZINCIR_ASAMALARI):
            if sira > 0:
                ok = QLabel("→")
                ok.setStyleSheet("color: #8c96a8; font-weight: bold; border: none; background: transparent;")
                duzen.addWidget(ok)
            lbl = QLabel(f"{ad}: bekliyor")
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(self._stil("bekliyor"))
            duzen.addWidget(lbl, 1)
            self._etiketler[anahtar] = lbl

    def _stil(self, durum: str) -> str:
        if self._koyu:
            renkler = {
                "bekliyor": ("#2f3540", "#c8d0dc", "#454e5e"),
                "calisiyor": ("#453516", "#ffd166", "#8c681c"),
                "bitti": ("#1b3b29", "#8ee0aa", "#2f6e4b"),
                "atlandi": ("#2b2f38", "#8f98a8", "#3e4452"),
                "hata": ("#4a1f24", "#ff9aa2", "#8f3740"),
            }
        else:
            renkler = {
                "bekliyor": ("#eef1f5", "#4c566a", "#cfd6e0"),
                "calisiyor": ("#fff4db", "#9a5b00", "#e6b85c"),
                "bitti": ("#e5f6eb", "#1f6f3c", "#8bc9a0"),
                "atlandi": ("#f2f3f5", "#7c8594", "#d9dde3"),
                "hata": ("#fdeaea", "#a82424", "#e39b9b"),
            }
        arka, yazi, kenar = renkler.get(durum, renkler["bekliyor"])
        return (
            f"background: {arka}; color: {yazi}; border: 1px solid {kenar}; "
            "border-radius: 4px; padding: 4px 8px; font-weight: 600;"
        )

    def sifirla(self, sayi_etkin: bool = True, dikte_etkin: bool = True):
        for anahtar, ad in ZINCIR_ASAMALARI:
            if anahtar == "sayi" and not sayi_etkin:
                self.guncelle(anahtar, "atlandi", None)
            elif anahtar == "dikte" and not dikte_etkin:
                self.guncelle(anahtar, "atlandi", None)
            else:
                self.guncelle(anahtar, "bekliyor", None)

    def guncelle(self, anahtar: str, durum: str, sure: float | None):
        lbl = self._etiketler.get(anahtar)
        if lbl is None:
            return
        ad = dict(ZINCIR_ASAMALARI)[anahtar]
        if durum == "calisiyor":
            metin = f"{ad}: çalışıyor…"
        elif durum == "bitti" and sure is not None:
            metin = f"{ad}: {sure:.2f} sn"
        elif durum == "bitti":
            metin = f"{ad}: tamam"
        elif durum == "atlandi":
            metin = f"{ad}: atlandı"
        elif durum == "hata":
            metin = f"{ad}: hata"
        else:
            metin = f"{ad}: bekliyor"
        lbl.setText(metin)
        lbl.setStyleSheet(self._stil(durum))


class SohbetKarti(QFrame):
    """Tek bir konuşma turu: temiz kullanıcı mesajı, katlanabilir ara adımlar ve Gemma 4 cevabı."""

    def __init__(
        self,
        *,
        ses_girdisi: bool,
        ham: str = "",
        sayi_sonrasi: str = "",
        dikte_sonrasi: str = "",
        temiz: str = "",
        sesli_okunabilir: bool = False,
        oku_fn=None,
        parent=None,
    ):
        super().__init__(parent)
        koyu = _koyu_tema_mi()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        if koyu:
            kart_arka, kart_kenar = "#262a32", "#3a404d"
            k_baslik_renk, k_balon_arka, k_balon_yazi = "#82b4ff", "#1f2b3d", "#eef3fa"
            ara_dugme_renk, ara_arka, ara_kenar, ara_baslik_renk, ara_yazi = "#a3b1c6", "#1e222a", "#333946", "#9aa6b8", "#d5dce6"
            a_baslik_renk, a_balon_arka, a_balon_yazi = "#7be09e", "#1d2e24", "#e9f7ee"
            sure_renk = "#9aa6b8"
        else:
            kart_arka, kart_kenar = "#ffffff", "#dce2ea"
            k_baslik_renk, k_balon_arka, k_balon_yazi = "#2b547e", "#eef4fb", "#1b2430"
            ara_dugme_renk, ara_arka, ara_kenar, ara_baslik_renk, ara_yazi = "#546274", "#f8f9fb", "#e3e7ee", "#526072", "#2d3748"
            a_baslik_renk, a_balon_arka, a_balon_yazi = "#1f6f3c", "#f5fbf7", "#18231c"
            sure_renk = "#6b7687"

        self.setStyleSheet(
            f"SohbetKarti {{ background: {kart_arka}; border: 1px solid {kart_kenar}; border-radius: 8px; }}"
        )
        duzen = QVBoxLayout(self)
        duzen.setContentsMargins(12, 10, 12, 10)
        duzen.setSpacing(6)

        # Kullanıcı mesajı
        ust = QHBoxLayout()
        k_baslik = QLabel("Siz")
        k_baslik.setStyleSheet(f"color: {k_baslik_renk}; font-weight: bold; border: none; background: transparent;")
        ust.addWidget(k_baslik)
        ust.addStretch(1)
        duzen.addLayout(ust)

        self.kullanici_etiketi = _etiket(temiz or ham)
        self.kullanici_etiketi.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.kullanici_etiketi.setStyleSheet(
            f"background: {k_balon_arka}; border-radius: 6px; padding: 8px 10px; color: {k_balon_yazi}; border: none;"
        )
        duzen.addWidget(self.kullanici_etiketi)

        # Katlanabilir ara adımlar
        self.ara_dugme = QToolButton()
        self.ara_dugme.setText("Ara adımlar (Whisper → Sayı → Dikte)")
        self.ara_dugme.setCheckable(True)
        self.ara_dugme.setChecked(True)
        self.ara_dugme.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.ara_dugme.setArrowType(Qt.ArrowType.DownArrow)
        self.ara_dugme.setStyleSheet(
            f"QToolButton {{ border: none; background: transparent; color: {ara_dugme_renk}; font-size: 11px; }}"
        )
        self.ara_dugme.toggled.connect(self._ara_ac_kapa)
        duzen.addWidget(self.ara_dugme, alignment=Qt.AlignmentFlag.AlignLeft)

        self.ara_kutu = QFrame()
        self.ara_kutu.setStyleSheet(
            f"QFrame {{ background: {ara_arka}; border: 1px solid {ara_kenar}; border-radius: 5px; }}"
        )
        ara_duzen = QFormLayout(self.ara_kutu)
        ara_duzen.setContentsMargins(10, 6, 10, 6)
        ara_duzen.setSpacing(4)
        self.ham_lbl = _etiket(ham)
        self.sayi_lbl = _etiket(sayi_sonrasi)
        self.dikte_lbl = _etiket(dikte_sonrasi)
        for l in (self.ham_lbl, self.sayi_lbl, self.dikte_lbl):
            l.setStyleSheet(f"color: {ara_yazi}; font-size: 11px; border: none; background: transparent;")
            l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        for baslik_metin, deger_lbl in (
            ("Whisper ham:" if ses_girdisi else "Ham girdi:", self.ham_lbl),
            ("Sayı sonrası:", self.sayi_lbl),
            ("Dikte sonrası:", self.dikte_lbl),
        ):
            b_lbl = QLabel(baslik_metin)
            b_lbl.setStyleSheet(
                f"color: {ara_baslik_renk}; font-size: 11px; font-weight: 600; border: none; background: transparent;"
            )
            ara_duzen.addRow(b_lbl, deger_lbl)
        duzen.addWidget(self.ara_kutu)

        # Gemma 4 cevabı
        a_ust = QHBoxLayout()
        a_baslik = QLabel("Gemma 4")
        a_baslik.setStyleSheet(f"color: {a_baslik_renk}; font-weight: bold; border: none; background: transparent;")
        a_ust.addWidget(a_baslik)
        a_ust.addStretch(1)
        self.sure_lbl = QLabel("")
        self.sure_lbl.setStyleSheet(f"color: {sure_renk}; font-size: 11px; border: none; background: transparent;")
        a_ust.addWidget(self.sure_lbl)
        if sesli_okunabilir and oku_fn is not None:
            self.oku_dugmesi = QPushButton("Sesli oku")
            self.oku_dugmesi.setFixedHeight(22)
            self.oku_dugmesi.clicked.connect(lambda: oku_fn(self.cevap_metni))
            a_ust.addWidget(self.oku_dugmesi)
        self.kopyala_dugmesi = QPushButton("Kopyala")
        self.kopyala_dugmesi.setFixedHeight(22)
        self.kopyala_dugmesi.clicked.connect(self._kopyala)
        a_ust.addWidget(self.kopyala_dugmesi)
        duzen.addLayout(a_ust)

        self.cevap_metni = ""
        self.cevap_etiketi = _etiket("Yanıt bekleniyor…")
        self.cevap_etiketi.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.cevap_etiketi.setStyleSheet(
            f"background: {a_balon_arka}; border-radius: 6px; padding: 8px 10px; color: {a_balon_yazi}; border: none;"
        )
        duzen.addWidget(self.cevap_etiketi)

    def _ara_ac_kapa(self, acik: bool):
        self.ara_kutu.setVisible(acik)
        self.ara_dugme.setArrowType(Qt.ArrowType.DownArrow if acik else Qt.ArrowType.RightArrow)

    def ara_adimlari_guncelle(self, *, ham: str, sayi: str, dikte: str, temiz: str):
        self.ham_lbl.setText(ham or "—")
        self.sayi_lbl.setText(sayi or "—")
        self.dikte_lbl.setText(dikte or "—")
        self.kullanici_etiketi.setText(temiz or ham)

    def cevap_ekle(self, parca: str):
        self.cevap_metni += parca
        self.cevap_etiketi.setText(self.cevap_metni)

    def cevabi_bitir(self, cevap: str, sure_ozeti: str):
        self.cevap_metni = cevap
        self.cevap_etiketi.setText(cevap)
        self.sure_lbl.setText(sure_ozeti)

    def _kopyala(self):
        if self.cevap_metni:
            QApplication.clipboard().setText(self.cevap_metni)


class AyarPenceresi(QDialog):
    def __init__(self, ayarlar: Ayarlar, donanim, oneri, parent):
        super().__init__(parent)
        self.setWindowTitle("Ayarlar")
        self.resize(680, 620)
        self.ayarlar = ayarlar
        self.oneri = oneri

        dis = QVBoxLayout(self)
        kaydir = QScrollArea()
        kaydir.setWidgetResizable(True)
        kaydir.setFrameShape(QFrame.Shape.NoFrame)
        ic = QWidget()
        duzen = QVBoxLayout(ic)
        form = QFormLayout()
        duzen.addLayout(form)

        # Donanım bilgisi
        oneri_etiketi = _etiket(oneri.neden)
        oneri_etiketi.setStyleSheet("color: #2b547e; font-weight: 600;")
        form.addRow("Donanım", oneri_etiketi)

        # Gemma 4 seçimi
        self.gemma = QComboBox()
        _gemma_secenekleri_doldur(self.gemma, oneri, ayarlar.gemma_boyutu)
        self.gemma.currentIndexChanged.connect(self._gemma_uyari_guncelle)
        form.addRow("Gemma 4 boyutu", self.gemma)

        self.gemma_uyari = _etiket()
        self.gemma_uyari.setStyleSheet("color: #a85b00; font-size: 11px;")
        form.addRow("", self.gemma_uyari)
        self._gemma_uyari_guncelle()

        self.yerel_gemma = QLineEdit(ayarlar.yerel_gemma_gguf)
        gemma_satir = QHBoxLayout()
        gemma_satir.addWidget(self.yerel_gemma, 1)
        gemma_satir.addWidget(_dugme("Gözat…", self._gemma_gguf_sec))
        form.addRow("Yerel Gemma GGUF", gemma_satir)

        self.gemma_baglam = QSpinBox()
        self.gemma_baglam.setRange(512, 131072)
        self.gemma_baglam.setSingleStep(1024)
        self.gemma_baglam.setValue(ayarlar.gemma_baglam)
        form.addRow("Gemma bağlam (token)", self.gemma_baglam)

        self.katman_gemma = QSpinBox()
        self.katman_gemma.setRange(0, 9999)
        self.katman_gemma.setValue(ayarlar.gpu_katman_gemma)
        self.katman_gemma.setSpecialValueText("0 (CPU)")
        form.addRow("Gemma GPU katmanı", self.katman_gemma)

        # Whisper
        self.whisper = QComboBox()
        for deger, metin in (
            ("large-v3-turbo", "large-v3-turbo (1,6 GB)"),
            ("medium", "medium (1,5 GB)"),
            ("small", "small (0,5 GB)"),
        ):
            self.whisper.addItem(metin, deger)
        self.whisper.setCurrentIndex(max(0, self.whisper.findData(ayarlar.whisper_boyutu)))
        form.addRow("Whisper boyutu", self.whisper)

        self.whisper_cihaz = QComboBox()
        for deger, metin in (("otomatik", "Otomatik"), ("cpu", "CPU"), ("cuda", "CUDA")):
            self.whisper_cihaz.addItem(metin, deger)
        self.whisper_cihaz.setCurrentIndex(max(0, self.whisper_cihaz.findData(ayarlar.whisper_cihazi)))
        form.addRow("Whisper cihazı", self.whisper_cihaz)

        # Megazeka-Sayı
        self.sayi_cihaz = QComboBox()
        for deger, metin in (("cpu", "CPU (int8, önerilen)"), ("cuda", "CUDA (GPU)")):
            self.sayi_cihaz.addItem(metin, deger)
        self.sayi_cihaz.setCurrentIndex(max(0, self.sayi_cihaz.findData(ayarlar.sayi_cihazi)))
        form.addRow("Megazeka-Sayı cihazı", self.sayi_cihaz)

        self.sayi_depo = QLineEdit(ayarlar.sayi_depo)
        form.addRow("Sayı HF deposu", self.sayi_depo)

        self.yerel_sayi = QLineEdit(ayarlar.yerel_sayi_klasoru)
        sayi_satir = QHBoxLayout()
        sayi_satir.addWidget(self.yerel_sayi, 1)
        sayi_satir.addWidget(_dugme("Gözat…", self._sayi_klasoru_sec))
        form.addRow("Yerel Sayı modeli klasörü", sayi_satir)

        # Megazeka-Dikte
        self.dikte_repo = QLineEdit(ayarlar.dikte_repo)
        form.addRow("Dikte HF deposu", self.dikte_repo)
        self.dikte_dosya = QLineEdit(ayarlar.dikte_dosya)
        form.addRow("Dikte GGUF dosyası", self.dikte_dosya)

        self.yerel_dikte = QLineEdit(ayarlar.yerel_dikte_gguf)
        dikte_satir = QHBoxLayout()
        dikte_satir.addWidget(self.yerel_dikte, 1)
        dikte_satir.addWidget(_dugme("Gözat…", self._dikte_gguf_sec))
        form.addRow("Yerel Dikte GGUF", dikte_satir)

        self.katman_dikte = QSpinBox()
        self.katman_dikte.setRange(0, 9999)
        self.katman_dikte.setValue(ayarlar.gpu_katman_dikte)
        self.katman_dikte.setSpecialValueText("0 (CPU)")
        form.addRow("Dikte GPU katmanı", self.katman_dikte)

        # llama.cpp motoru
        self.etiket = QLineEdit(ayarlar.llama_cpp_etiket)
        form.addRow("llama.cpp etiketi", self.etiket)
        self.varlik = QLineEdit(ayarlar.llama_cpp_varlik)
        form.addRow("llama.cpp ZIP varlığı", self.varlik)

        # Mikrofon
        self.mikrofon = QComboBox()
        self.mikrofon.addItem("Varsayılan aygıt", None)
        mikrofon_hatasi = ""
        try:
            for sira, ad, surucu in mikrofonlar():
                self.mikrofon.addItem(f"{ad} ({surucu})", sira)
        except (OSError, RuntimeError) as hata:
            mikrofon_hatasi = f"Mikrofonlar listelenemedi: {hata}"
        secili = self.mikrofon.findData(ayarlar.mikrofon)
        if secili < 0 and ayarlar.mikrofon is not None:
            self.mikrofon.addItem(f"Aygıt {ayarlar.mikrofon} (bulunamadı)", ayarlar.mikrofon)
            secili = self.mikrofon.count() - 1
        self.mikrofon.setCurrentIndex(max(0, secili))
        form.addRow("Mikrofon", self.mikrofon)
        if mikrofon_hatasi:
            duzen.addWidget(_etiket(mikrofon_hatasi))

        # Sistem istemi
        istem_grup = QGroupBox("Asistan sistem istemi")
        istem_duzen = QVBoxLayout(istem_grup)
        self.sistem_istemi = QPlainTextEdit(ayarlar.sistem_istemi)
        self.sistem_istemi.setMaximumHeight(95)
        istem_duzen.addWidget(self.sistem_istemi)
        istem_duzen.addWidget(
            _dugme("Varsayılana dön", lambda: self.sistem_istemi.setPlainText(VARSAYILAN_ASISTAN_ISTEMI)),
            alignment=Qt.AlignmentFlag.AlignRight,
        )
        duzen.addWidget(istem_grup)

        kaydir.setWidget(ic)
        dis.addWidget(kaydir, 1)

        islemler = QDialogButtonBox()
        islemler.addButton("Kaydet", QDialogButtonBox.ButtonRole.AcceptRole)
        islemler.addButton("İptal", QDialogButtonBox.ButtonRole.RejectRole)
        islemler.accepted.connect(self.accept)
        islemler.rejected.connect(self.reject)
        dis.addWidget(islemler)

    def _gemma_uyari_guncelle(self):
        anahtar = self.gemma.currentData()
        uyari = self.oneri.uyarilar.get(anahtar, "") if anahtar else ""
        self.gemma_uyari.setVisible(bool(uyari))
        self.gemma_uyari.setText(uyari)

    def _sayi_klasoru_sec(self):
        yol = QFileDialog.getExistingDirectory(self, "Yerel Sayı modeli klasörünü seç", self.yerel_sayi.text())
        if yol:
            self.yerel_sayi.setText(yol)

    def _dikte_gguf_sec(self):
        yol, _ = QFileDialog.getOpenFileName(
            self, "Yerel Megazeka-Dikte GGUF seç", self.yerel_dikte.text(), "GGUF dosyaları (*.gguf)"
        )
        if yol:
            self.yerel_dikte.setText(yol)

    def _gemma_gguf_sec(self):
        yol, _ = QFileDialog.getOpenFileName(
            self, "Yerel Gemma 4 GGUF seç", self.yerel_gemma.text(), "GGUF dosyaları (*.gguf)"
        )
        if yol:
            self.yerel_gemma.setText(yol)

    def accept(self):
        yeni = replace(
            self.ayarlar,
            whisper_boyutu=self.whisper.currentData(),
            whisper_cihazi=self.whisper_cihaz.currentData(),
            sayi_cihazi=self.sayi_cihaz.currentData(),
            sayi_depo=self.sayi_depo.text().strip(),
            yerel_sayi_klasoru=self.yerel_sayi.text().strip(),
            dikte_repo=self.dikte_repo.text().strip(),
            dikte_dosya=self.dikte_dosya.text().strip(),
            yerel_dikte_gguf=self.yerel_dikte.text().strip(),
            gemma_boyutu=self.gemma.currentData(),
            yerel_gemma_gguf=self.yerel_gemma.text().strip(),
            gemma_baglam=self.gemma_baglam.value(),
            llama_cpp_etiket=self.etiket.text().strip(),
            llama_cpp_varlik=self.varlik.text().strip(),
            gpu_katman_dikte=self.katman_dikte.value(),
            gpu_katman_gemma=self.katman_gemma.value(),
            sistem_istemi=self.sistem_istemi.toPlainText().strip() or VARSAYILAN_ASISTAN_ISTEMI,
            mikrofon=self.mikrofon.currentData(),
        )
        try:
            yeni.dogrula()
            yeni.kaydet()
        except (ValueError, OSError) as hata:
            QMessageBox.warning(self, "Ayarlar kaydedilemedi", str(hata))
            return
        self.ayarlar = yeni
        super().accept()


class ArkaPlanIsi(QThread):
    kurulum = Signal(object)
    durum = Signal(str)
    asama = Signal(str, str, object)
    ara_sonuc = Signal(object)
    parca = Signal(str)
    tamamlandi = Signal(object)
    hata = Signal(str)

    def __init__(self, islem, parent):
        super().__init__(parent)
        self.islem = islem
        self.durdurma = Event()

    def bildir(self, sinyal, *degerler):
        if self.durdurma.is_set():
            raise InterruptedError("İşlem durduruldu.")
        sinyal.emit(*degerler)

    def run(self):
        try:
            if not self.durdurma.is_set():
                self.islem(self)
        except InterruptedError:
            pass
        except Exception as hata:
            if not self.durdurma.is_set():
                self.hata.emit(str(hata))


class AnaPencere(QMainWindow):
    okuma_bitti = Signal()

    def __init__(self, *, gguf_dikte=None, gguf_gemma=None, sayi_klasoru=None):
        super().__init__()
        self.setWindowTitle("Megazeka-Asistan")
        self.resize(980, 760)
        self.setMinimumSize(720, 560)

        self.is_parcacigi: ArkaPlanIsi | None = None
        self.kapatiliyor = False
        self.kayit = Kayit()
        self.aktif_kart: SohbetKarti | None = None
        self.ayar_hatasi = ""

        self.donanim = donanim_tespit()
        self.oneri = gemma_oner(self.donanim)
        self.turkce_ses = turkce_ses_bul()
        self.okuyucu = SesliOkuyucu(self.turkce_ses)
        self.okuma_bitti.connect(self._okuma_durumu_guncelle)

        try:
            self.ayarlar = Ayarlar.oku()
        except ValueError as hata:
            self.ayarlar = Ayarlar()
            self.ayar_hatasi = str(hata)

        if gguf_dikte:
            self.ayarlar.yerel_dikte_gguf = gguf_dikte.strip()
        if gguf_gemma:
            self.ayarlar.yerel_gemma_gguf = gguf_gemma.strip()
        if sayi_klasoru:
            self.ayarlar.yerel_sayi_klasoru = sayi_klasoru.strip()

        self.zincir = AsistanZinciri(self.ayarlar)

        merkez = QWidget()
        duzen = QVBoxLayout(merkez)
        duzen.setContentsMargins(16, 12, 16, 10)
        duzen.setSpacing(8)
        self.setCentralWidget(merkez)

        # Üst başlık çubuğu
        ust = QHBoxLayout()
        baslik = QLabel("Megazeka-Asistan")
        yazi = baslik.font()
        yazi.setPointSize(16)
        yazi.setBold(True)
        baslik.setFont(yazi)
        ust.addWidget(baslik)
        ust.addStretch(1)
        self.yeni_sohbet_dugmesi = _dugme("Yeni sohbet", self._yeni_sohbet)
        ust.addWidget(self.yeni_sohbet_dugmesi)
        self.kurulum_dugmesi = _dugme("Kurulum", self._kurulumu_goster)
        ust.addWidget(self.kurulum_dugmesi)
        self.ayar_dugmesi = _dugme("Ayarlar", self._ayarlari_ac)
        ust.addWidget(self.ayar_dugmesi)
        duzen.addLayout(ust)

        self.sayfalar = QStackedWidget()
        duzen.addWidget(self.sayfalar, 1)
        self.kurulum_sayfasi = self._kurulum_sayfasini_yap()
        self.ana_sayfa = self._ana_sayfayi_yap()
        self.sayfalar.addWidget(self.kurulum_sayfasi)
        self.sayfalar.addWidget(self.ana_sayfa)

        self.durum = _etiket("Hazır.")
        self.durum.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.durum.setMaximumHeight(90)
        self.durum.setStyleSheet("color: #9aa6b8;" if _koyu_tema_mi() else "color: #424e5e;")
        duzen.addWidget(self.durum)

        # Kısayol: uygulama odaktayken Ctrl+Boşluk ile kayıt başlat/durdur
        self.kayit_kisayolu = QShortcut(QKeySequence("Ctrl+Space"), self)
        self.kayit_kisayolu.activated.connect(self._kisayol_kayit)

        self.kayit_saati = QTimer(self, interval=80)
        self.kayit_saati.timeout.connect(self._kayit_gostergesi)
        self.not_saati = QTimer(self, singleShot=True, interval=400)
        self.not_saati.timeout.connect(self._not_yaz)
        self.notlar.textChanged.connect(self._not_degisikligi)

        hazir = self._kurulum_durumunu_goster()
        if hazir:
            self._ana_sayfaya_gec()
        elif not self.ayar_hatasi:
            QTimer.singleShot(0, self._kurulumu_baslat)
        self._kontroller()

    def _kurulum_sayfasini_yap(self) -> QWidget:
        sayfa = QWidget()
        duzen = QVBoxLayout(sayfa)
        duzen.setContentsMargins(0, 0, 0, 0)
        duzen.setSpacing(8)

        # Donanım önerisi ve Gemma boyutu seçimi
        oneri_grup = QGroupBox("Bilgisayarınıza göre Gemma 4 önerisi")
        oneri_duzen = QVBoxLayout(oneri_grup)
        self.kurulum_oneri_lbl = _etiket(self.oneri.neden)
        self.kurulum_oneri_lbl.setStyleSheet("font-weight: 600; color: #1d4f7a;")
        oneri_duzen.addWidget(self.kurulum_oneri_lbl)

        secim_satiri = QHBoxLayout()
        secim_satiri.addWidget(QLabel("Gemma 4 modeli:"))
        self.kurulum_gemma = QComboBox()
        _gemma_secenekleri_doldur(self.kurulum_gemma, self.oneri, self.ayarlar.gemma_boyutu)
        self.kurulum_gemma.currentIndexChanged.connect(self._kurulum_gemma_degisti)
        secim_satiri.addWidget(self.kurulum_gemma, 1)
        oneri_duzen.addLayout(secim_satiri)

        self.kurulum_gemma_uyari = _etiket()
        self.kurulum_gemma_uyari.setStyleSheet("color: #a85b00; font-size: 11px;")
        oneri_duzen.addWidget(self.kurulum_gemma_uyari)
        self._kurulum_gemma_uyari_guncelle()
        duzen.addWidget(oneri_grup)

        self.adimlar: dict[str, tuple[QLabel, QProgressBar, QLabel]] = {}
        for adim, ad in ADIMLAR:
            grup = QGroupBox(ad)
            alan = QVBoxLayout(grup)
            alan.setSpacing(3)
            mesaj = _etiket()
            bar = QProgressBar()
            bar.setAccessibleName(f"{ad} kurulum ilerlemesi")
            boyut = _etiket()
            alan.addWidget(mesaj)
            alan.addWidget(bar)
            alan.addWidget(boyut)
            duzen.addWidget(grup)
            self.adimlar[adim] = (mesaj, bar, boyut)

        duzen.addStretch(1)
        dugmeler = QHBoxLayout()
        dugmeler.addStretch(1)
        self.tekrar = _dugme("İndir / Tekrar dene", self._kurulumu_baslat)
        self.kurulumu_durdur = _dugme("Durdur", self._kurulumu_durdur)
        self.devam = _dugme("Ana ekrana geç", self._ana_sayfaya_gec)
        dugmeler.addWidget(self.tekrar)
        dugmeler.addWidget(self.kurulumu_durdur)
        dugmeler.addWidget(self.devam)
        duzen.addLayout(dugmeler)
        return sayfa

    def _ana_sayfayi_yap(self) -> QWidget:
        sayfa = QWidget()
        duzen = QVBoxLayout(sayfa)
        duzen.setContentsMargins(0, 0, 0, 0)
        duzen.setSpacing(8)

        # Üst zincir şeridi
        self.zincir_seridi = ZincirSeridi()
        self.zincir_seridi.sifirla(self.ayarlar.sayi_etkin, self.ayarlar.dikte_etkin)
        duzen.addWidget(self.zincir_seridi)

        # Aşama anahtarları ve sesli okuma seçeneği
        anahtarlar = QHBoxLayout()
        self.sayi_anahtar = QCheckBox("Sayı normalleştirme")
        self.sayi_anahtar.setChecked(self.ayarlar.sayi_etkin)
        self.sayi_anahtar.toggled.connect(self._asama_anahtari_degisti)
        anahtarlar.addWidget(self.sayi_anahtar)

        self.dikte_anahtar = QCheckBox("Dikte düzeltme")
        self.dikte_anahtar.setChecked(self.ayarlar.dikte_etkin)
        self.dikte_anahtar.toggled.connect(self._asama_anahtari_degisti)
        anahtarlar.addWidget(self.dikte_anahtar)

        self.sesli_oku_anahtar = QCheckBox("Cevabı sesli oku")
        if self.turkce_ses:
            self.sesli_oku_anahtar.setChecked(self.ayarlar.sesli_oku)
            self.sesli_oku_anahtar.setToolTip(f"Türkçe ses: {self.turkce_ses}")
            self.sesli_oku_anahtar.toggled.connect(self._sesli_oku_degisti)
        else:
            self.sesli_oku_anahtar.setChecked(False)
            self.sesli_oku_anahtar.setEnabled(False)
            self.sesli_oku_anahtar.setToolTip(TURKCE_SES_YOK_MESAJI)
        anahtarlar.addWidget(self.sesli_oku_anahtar)

        self.okumayi_durdur = _dugme("Okumayı durdur", self._okumayi_durdur)
        self.okumayi_durdur.setVisible(False)
        anahtarlar.addWidget(self.okumayi_durdur)

        if not self.turkce_ses:
            ses_bilgi = QLabel(f"({TURKCE_SES_YOK_MESAJI})")
            ses_bilgi.setStyleSheet("color: #7c8594; font-size: 11px;")
            anahtarlar.addWidget(ses_bilgi)

        anahtarlar.addStretch(1)
        self.not_dugmesi = QToolButton()
        self.not_dugmesi.setText("Kullanıcı notları")
        self.not_dugmesi.setCheckable(True)
        self.not_dugmesi.setChecked(bool(self.ayarlar.notlar.strip()))
        self.not_dugmesi.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.not_dugmesi.setArrowType(
            Qt.ArrowType.DownArrow if self.not_dugmesi.isChecked() else Qt.ArrowType.RightArrow
        )
        self.not_dugmesi.toggled.connect(self._not_paneli_ac_kapa)
        anahtarlar.addWidget(self.not_dugmesi)
        duzen.addLayout(anahtarlar)

        # Katlanabilir kullanıcı notları (kişisel sözlük)
        self.not_grup = QGroupBox("Kullanıcı notları (Megazeka-Dikte kişisel sözlük)")
        not_duzen = QVBoxLayout(self.not_grup)
        not_duzen.setContentsMargins(8, 6, 8, 6)
        self.notlar = QPlainTextEdit(self.ayarlar.notlar)
        self.notlar.setAccessibleName("Kullanıcı notları")
        self.notlar.setPlaceholderText('"Klod Kod" dersem Claude Code demek istiyorum.')
        self.notlar.setMaximumHeight(72)
        not_duzen.addWidget(self.notlar)
        self.not_grup.setVisible(self.not_dugmesi.isChecked())
        duzen.addWidget(self.not_grup)

        # Konuşma akışı
        self.sohbet_alani = QScrollArea()
        self.sohbet_alani.setWidgetResizable(True)
        if _koyu_tema_mi():
            self.sohbet_alani.setStyleSheet(
                "QScrollArea { background: #1c1f26; border: 1px solid #353b47; border-radius: 6px; }"
            )
        else:
            self.sohbet_alani.setStyleSheet(
                "QScrollArea { background: #f6f8fb; border: 1px solid #d5dbe3; border-radius: 6px; }"
            )
        self.sohbet_icerik = QWidget()
        self.sohbet_icerik.setStyleSheet("background: transparent;")
        self.sohbet_duzeni = QVBoxLayout(self.sohbet_icerik)
        self.sohbet_duzeni.setContentsMargins(10, 10, 10, 10)
        self.sohbet_duzeni.setSpacing(10)
        self.bos_sohbet_etiketi = _etiket(
            "Mikrofona konuşun (Kaydet veya Ctrl+Boşluk), bir ses dosyası açın ya da aşağıya yazın.\n"
            "Tüm modeller yalnızca bu bilgisayarda çalışır."
        )
        self.bos_sohbet_etiketi.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bos_sohbet_etiketi.setStyleSheet("color: #6b7687; padding: 36px;")
        self.sohbet_duzeni.addWidget(self.bos_sohbet_etiketi)
        self.sohbet_duzeni.addStretch(1)
        self.sohbet_alani.setWidget(self.sohbet_icerik)
        duzen.addWidget(self.sohbet_alani, 1)

        # Ses kayıt ve dosya araçları
        ses_satiri = QHBoxLayout()
        self.kaydet = _dugme("Kaydet (Ctrl+Boşluk)", self._kayit_dugmesi)
        self.dosya_ac = _dugme("Dosyadan aç…", self._dosyadan_ac)
        ses_satiri.addWidget(self.kaydet)
        ses_satiri.addWidget(self.dosya_ac)
        ses_satiri.addStretch(1)
        self.sure = QLabel("00:00")
        ses_satiri.addWidget(self.sure)
        self.seviye = QProgressBar()
        self.seviye.setValue(0)
        self.seviye.setTextVisible(False)
        self.seviye.setFixedWidth(120)
        self.seviye.setAccessibleName("Mikrofon ses seviyesi")
        ses_satiri.addWidget(self.seviye)
        duzen.addLayout(ses_satiri)

        # Metin yazma kutusu
        giris_satiri = QHBoxLayout()
        self.metin_kutusu = QLineEdit()
        self.metin_kutusu.setPlaceholderText("Mesaj yazın… (Whisper atlanır; açıksa Sayı ve Dikte'den geçer)")
        self.metin_kutusu.returnPressed.connect(self._metin_gonder)
        self.metin_kutusu.textChanged.connect(self._kontroller)
        self.gonder = _dugme("Gönder", self._metin_gonder)
        giris_satiri.addWidget(self.metin_kutusu, 1)
        giris_satiri.addWidget(self.gonder)
        duzen.addLayout(giris_satiri)
        return sayfa

    def _not_paneli_ac_kapa(self, acik: bool):
        self.not_grup.setVisible(acik)
        self.not_dugmesi.setArrowType(Qt.ArrowType.DownArrow if acik else Qt.ArrowType.RightArrow)

    def _kurulum_gemma_uyari_guncelle(self):
        anahtar = self.kurulum_gemma.currentData()
        uyari = self.oneri.uyarilar.get(anahtar, "") if anahtar else ""
        self.kurulum_gemma_uyari.setVisible(bool(uyari))
        self.kurulum_gemma_uyari.setText(uyari)

    def _kurulum_gemma_degisti(self):
        anahtar = self.kurulum_gemma.currentData()
        if not anahtar or anahtar == self.ayarlar.gemma_boyutu:
            return
        self.ayarlar.gemma_boyutu = anahtar
        self.ayarlar.yerel_gemma_gguf = ""
        try:
            self.ayarlar.kaydet()
        except OSError:
            pass
        self._kurulum_gemma_uyari_guncelle()
        self._zinciri_yenile(gemma_degisti=True)
        self._kurulum_durumunu_goster()
        self._kontroller()

    def _asama_anahtari_degisti(self):
        self.ayarlar.sayi_etkin = self.sayi_anahtar.isChecked()
        self.ayarlar.dikte_etkin = self.dikte_anahtar.isChecked()
        self.zincir.ayarlar.sayi_etkin = self.ayarlar.sayi_etkin
        self.zincir.ayarlar.dikte_etkin = self.ayarlar.dikte_etkin
        self.zincir_seridi.sifirla(self.ayarlar.sayi_etkin, self.ayarlar.dikte_etkin)
        try:
            self.ayarlar.kaydet()
        except OSError:
            pass

    def _sesli_oku_degisti(self):
        self.ayarlar.sesli_oku = self.sesli_oku_anahtar.isChecked()
        try:
            self.ayarlar.kaydet()
        except OSError:
            pass

    def _kontroller(self):
        bos = self.is_parcacigi is None and not self.kapatiliyor
        kayitta = self.kayit.akis is not None
        ana_ekran = self.sayfalar.currentWidget() == self.ana_sayfa
        self.ayar_dugmesi.setEnabled(bos and not kayitta)
        self.kurulum_dugmesi.setVisible(ana_ekran)
        self.kurulum_dugmesi.setEnabled(bos and not kayitta)
        self.yeni_sohbet_dugmesi.setVisible(ana_ekran)
        self.yeni_sohbet_dugmesi.setEnabled(bos and not kayitta)
        self.kurulum_gemma.setEnabled(bos)
        self.tekrar.setEnabled(bos and not self.ayar_hatasi)
        kurulum_suruyor = not ana_ekran and self.is_parcacigi is not None
        self.kurulumu_durdur.setVisible(kurulum_suruyor)
        self.kurulumu_durdur.setEnabled(
            kurulum_suruyor and not self.kapatiliyor and not self.is_parcacigi.durdurma.is_set()
        )
        self.devam.setEnabled(bos and self.kurulum_hazir)
        self.kaydet.setEnabled(bos)
        self.dosya_ac.setEnabled(bos and not kayitta)
        self.metin_kutusu.setEnabled(bos and not kayitta)
        self.gonder.setEnabled(bos and not kayitta and bool(self.metin_kutusu.text().strip()))
        self.sayi_anahtar.setEnabled(bos and not kayitta)
        self.dikte_anahtar.setEnabled(bos and not kayitta)

    def _adimi_goster(self, olay: Ilerleme):
        if self.kapatiliyor:
            return
        mesaj, bar, boyut = self.adimlar[olay.adim]
        hazir = olay.durum == "hazir"
        mesaj.setStyleSheet("color: #278545; font-weight: bold;" if hazir else "")
        mesaj.setText(("✓ " if hazir else "") + olay.mesaj)
        bar.setRange(0, 100)
        if hazir:
            bar.setValue(100)
        elif olay.toplam:
            bar.setValue(min(100, round(olay.indirilen * 100 / olay.toplam)))
        elif olay.durum == "calisiyor":
            bar.setRange(0, 0)
        else:
            bar.setValue(0)
        boyut.setVisible(olay.durum == "calisiyor" or olay.toplam is not None)
        boyut.setText(olay.boyut_metni())

    def _kurulum_durumunu_goster(self, *, ilerlemeyi_koru: bool = False) -> bool:
        try:
            self.ayarlar.dogrula()
            durumlar = kurulum_durumu(self.ayarlar)
        except (ValueError, OSError) as hata:
            durumlar = ((False, "Ayarlar kontrol edilmeli."),) * len(ADIMLAR)
            self.ayar_hatasi = str(hata)
        for (adim, _), (hazir, mesaj) in zip(ADIMLAR, durumlar):
            if hazir:
                if adim == "sayi" and self.ayarlar.yerel_sayi_klasoru:
                    mesaj = "Yerel klasör kullanılıyor."
                elif adim == "dikte" and self.ayarlar.yerel_dikte_gguf:
                    mesaj = "Yerel GGUF kullanılıyor."
                elif adim == "gemma" and self.ayarlar.yerel_gemma_gguf:
                    mesaj = "Yerel GGUF kullanılıyor."
                else:
                    mesaj = "Hazır."
            if not ilerlemeyi_koru:
                self._adimi_goster(Ilerleme(adim, "hazir" if hazir else "bekliyor", mesaj))
        self.kurulum_hazir = not self.ayar_hatasi and all(hazir for hazir, _ in durumlar)
        self.tekrar.setVisible(not self.kurulum_hazir)
        if self.ayar_hatasi:
            self.durum.setText(f"{self.ayar_hatasi} Ayarlar'ı açıp kaydedin.")
        return self.kurulum_hazir

    def _kurulumu_goster(self):
        _gemma_secenekleri_doldur(self.kurulum_gemma, self.oneri, self.ayarlar.gemma_boyutu)
        self._kurulum_gemma_uyari_guncelle()
        self.sayfalar.setCurrentWidget(self.kurulum_sayfasi)
        self._kurulum_durumunu_goster()
        if self.kurulum_hazir:
            self.durum.setText("Kurulum hazır.")
        self._kontroller()

    def _ana_sayfaya_gec(self):
        if self.kurulum_hazir:
            self.sayfalar.setCurrentWidget(self.ana_sayfa)
            self.durum.setText("Hazır.")
            self._kontroller()

    def _kurulumu_baslat(self):
        if self.kapatiliyor or self.is_parcacigi is not None or self.ayar_hatasi:
            return
        self._kurulum_durumunu_goster()
        ayarlar = replace(self.ayarlar)
        self.durum.setText("Kurulum çalışıyor…")
        self._isi_baslat(
            lambda isci: kur(ayarlar, lambda olay: isci.bildir(isci.kurulum, olay))
        )

    def _kurulumu_durdur(self):
        if self.is_parcacigi is not None:
            self.is_parcacigi.durdurma.set()
            self.durum.setText("Kurulum durduruluyor…")
            self._kontroller()

    def _zinciri_yenile(
        self,
        *,
        whisper_degisti: bool = False,
        sayi_degisti: bool = False,
        dikte_degisti: bool = False,
        gemma_degisti: bool = False,
    ):
        self.zincir.ayarlar = self.ayarlar
        if whisper_degisti:
            self.zincir.yazici.ayarlar = self.ayarlar
            self.zincir.yazici.model = None
            self.zincir.yazici.cihaz = None
        if sayi_degisti:
            self.zincir.sayi = None
        if dikte_degisti and self.zincir.duzeltici is not None:
            self.zincir.duzeltici.kapat()
            self.zincir.duzeltici = None
        if gemma_degisti and self.zincir.gemma is not None:
            self.zincir.gemma.kapat()
            self.zincir.gemma = None

    def _ayarlari_ac(self):
        self._notlari_kaydet()
        onceki = self.ayarlar
        pencere = AyarPenceresi(onceki, self.donanim, self.oneri, self)
        if pencere.exec() != QDialog.DialogCode.Accepted:
            return
        self.ayarlar = pencere.ayarlar
        self.ayar_hatasi = ""
        motor_degisti = (onceki.llama_cpp_etiket, onceki.llama_cpp_varlik) != (
            self.ayarlar.llama_cpp_etiket,
            self.ayarlar.llama_cpp_varlik,
        )
        self._zinciri_yenile(
            whisper_degisti=(onceki.whisper_boyutu, onceki.whisper_cihazi)
            != (self.ayarlar.whisper_boyutu, self.ayarlar.whisper_cihazi),
            sayi_degisti=(onceki.sayi_dizini, onceki.sayi_cihazi)
            != (self.ayarlar.sayi_dizini, self.ayarlar.sayi_cihazi),
            dikte_degisti=motor_degisti
            or (onceki.dikte_gguf_yolu, onceki.gpu_katman_dikte)
            != (self.ayarlar.dikte_gguf_yolu, self.ayarlar.gpu_katman_dikte),
            gemma_degisti=motor_degisti
            or (onceki.gemma_gguf_yolu, onceki.gpu_katman_gemma, onceki.gemma_baglam)
            != (self.ayarlar.gemma_gguf_yolu, self.ayarlar.gpu_katman_gemma, self.ayarlar.gemma_baglam),
        )
        if self._kurulum_durumunu_goster():
            self._ana_sayfaya_gec()
        else:
            self._kurulumu_goster()
            self._kurulumu_baslat()

    def _yeni_sohbet(self):
        self._okumayi_durdur()
        self.zincir.sohbeti_sifirla()
        while self.sohbet_duzeni.count() > 2:
            oge = self.sohbet_duzeni.takeAt(1)
            widget = oge.widget()
            if widget is not None:
                widget.deleteLater()
        self.bos_sohbet_etiketi.setVisible(True)
        self.zincir_seridi.sifirla(self.ayarlar.sayi_etkin, self.ayarlar.dikte_etkin)
        self.durum.setText("Yeni sohbet başlatıldı.")

    def _not_degisikligi(self):
        self.ayarlar.notlar = self.notlar.toPlainText()
        self.not_saati.start()

    def _notlari_kaydet(self):
        if not self.not_saati.isActive():
            return
        self.not_saati.stop()
        self._not_yaz()

    def _not_yaz(self):
        try:
            self.ayarlar.kaydet()
        except OSError as hata:
            self.durum.setText(f"Kullanıcı notları kaydedilemedi: {hata}")

    def _kisayol_kayit(self):
        if self.sayfalar.currentWidget() == self.ana_sayfa and self.kaydet.isEnabled():
            self._kayit_dugmesi()

    def _kayit_gostergesi(self):
        dakika, saniye = divmod(int(self.kayit.sure), 60)
        self.sure.setText(f"{dakika:02d}:{saniye:02d}")
        self.seviye.setValue(min(100, round(self.kayit.seviye * 300)))
        if self.kayit.uyari:
            self.durum.setText(self.kayit.uyari)

    def _kayit_dugmesi(self):
        if self.kayit.akis is None:
            self._okumayi_durdur()
            try:
                self.kayit.baslat(self.ayarlar.mikrofon)
            except Exception as hata:
                self.durum.setText(f"Mikrofon açılamadı: {hata}")
                return
            self.kaydet.setText("Durdur (Ctrl+Boşluk)")
            self.durum.setText("Kayıt sürüyor…")
            self.kayit_gostergesi()
            self.kayit_saati.start()
            self._kontroller()
            return
        self.kayit_saati.stop()
        self.seviye.setValue(0)
        self.kaydet.setText("Kaydet (Ctrl+Boşluk)")
        try:
            ses = self.kayit.durdur()
        except Exception as hata:
            self.durum.setText(f"Kayıt durdurulamadı: {hata}")
            self._kontroller()
            return
        if ses.size:
            self._zincir_baslat(ses=ses)
        else:
            self.durum.setText("Kayıt boş.")
            self._kontroller()

    def _dosyadan_ac(self):
        yol, _ = QFileDialog.getOpenFileName(
            self, "Ses dosyası aç", "",
            "Ses dosyaları (*.m4a *.mp3 *.wav *.ogg *.opus *.flac *.aac *.wma *.webm *.mp4);;Tüm dosyalar (*)",
        )
        if yol:
            self._zincir_baslat(ses=yol)

    def _metin_gonder(self):
        metin = self.metin_kutusu.text().strip()
        if not metin or self.is_parcacigi is not None:
            return
        self.metin_kutusu.clear()
        self._zincir_baslat(metin=metin)

    def _asagi_kaydir(self):
        bar = self.sohbet_alani.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _sesli_oku_baslat(self, metin: str):
        if not self.turkce_ses or not metin.strip():
            return
        self.okumayi_durdur.setVisible(True)
        self.okuyucu.oku(metin, bitti_geri_cagir=self.okuma_bitti.emit)

    def _okumayi_durdur(self):
        self.okuyucu.durdur()
        self.okumayi_durdur.setVisible(False)

    def _okuma_durumu_guncelle(self):
        self.okumayi_durdur.setVisible(self.okuyucu.okuyor_mu)

    def _zincir_baslat(self, *, ses=None, metin: str | None = None):
        self._okumayi_durdur()
        self.bos_sohbet_etiketi.setVisible(False)
        self.zincir_seridi.sifirla(self.ayarlar.sayi_etkin, self.ayarlar.dikte_etkin)
        self.durum.setText("İşlem başlatılıyor…")

        kart = SohbetKarti(
            ses_girdisi=ses is not None,
            ham=metin or "Ses yazıya dökülüyor…",
            sesli_okunabilir=bool(self.turkce_ses),
            oku_fn=self._sesli_oku_baslat,
        )
        self.sohbet_duzeni.insertWidget(self.sohbet_duzeni.count() - 1, kart)
        self.aktif_kart = kart
        QTimer.singleShot(0, self._asagi_kaydir)

        notlar = self.notlar.toPlainText()
        zincir = self.zincir

        def calistir(isci: ArkaPlanIsi):
            def durum_al(msg: str):
                isci.bildir(isci.durum, msg)

            def asama_al(adim: str, hal: str, sure):
                isci.bildir(isci.asama, adim, hal, sure)

            # Önce Whisper + Sayı + Dikte
            sureler: dict[str, float] = {}
            whisper_cihaz = ""
            if ses is not None:
                asama_al("whisper", "calisiyor", None)
                t0 = monotonic()
                ham = zincir.yazici.yaz(ses, lambda m, _: durum_al(m))
                dt = monotonic() - t0
                sureler["whisper"] = dt
                whisper_cihaz = zincir.yazici.cihaz or ""
                asama_al("whisper", "bitti", dt)
            else:
                ham = (metin or "").strip()
                asama_al("whisper", "atlandi", None)

            if not ham.strip():
                isci.bildir(isci.ara_sonuc, ("(konuşma algılanmadı)", "—", "—", "(konuşma algılanmadı)"))
                durum_al("Konuşma algılanmadı.")
                return

            ara = zincir.metin_isle(
                ham,
                notlar=notlar,
                durum_bildir=durum_al,
                asama_bildir=asama_al,
            )
            ara.sureler = {**sureler, **ara.sureler}
            ara.whisper_cihaz = whisper_cihaz
            isci.bildir(
                isci.ara_sonuc,
                (
                    ara.ham_metin,
                    ara.sayi_sonrasi if zincir.ayarlar.sayi_etkin else "(kapalı)",
                    ara.dikte_sonrasi if zincir.ayarlar.dikte_etkin else "(kapalı)",
                    ara.temiz_metin,
                ),
            )

            asama_al("gemma", "calisiyor", None)
            t0 = monotonic()
            gemma = zincir._gemma_hazirla()
            ara.cevap = gemma.sor(
                ara.temiz_metin,
                parca_al=lambda p: isci.bildir(isci.parca, p),
                durum_bildir=durum_al,
            )
            dt = monotonic() - t0
            ara.sureler["gemma"] = dt
            asama_al("gemma", "bitti", dt)
            isci.bildir(isci.tamamlandi, ara)
            durum_al("Tamamlandı.")

        self._isi_baslat(calistir)

    def _isi_baslat(self, islem):
        isci = ArkaPlanIsi(islem, self)
        self.is_parcacigi = isci
        isci.kurulum.connect(self._adimi_goster)
        isci.durum.connect(self._durumu_yaz)
        isci.asama.connect(self.zincir_seridi.guncelle)
        isci.ara_sonuc.connect(self._ara_sonuc_goster)
        isci.parca.connect(self._parca_ekle)
        isci.tamamlandi.connect(self._tur_tamamlandi)
        isci.hata.connect(self._is_hatasi)
        isci.finished.connect(self._is_bitti)
        isci.finished.connect(isci.deleteLater)
        self._kontroller()
        isci.start()

    def _ara_sonuc_goster(self, veriler):
        if self.aktif_kart is not None:
            ham, sayi, dikte, temiz = veriler
            self.aktif_kart.ara_adimlari_guncelle(ham=ham, sayi=sayi, dikte=dikte, temiz=temiz)
            self._asagi_kaydir()

    def _parca_ekle(self, parca: str):
        if self.aktif_kart is not None:
            self.aktif_kart.cevap_ekle(parca)
            self._asagi_kaydir()

    def _tur_tamamlandi(self, sonuc):
        if self.aktif_kart is not None:
            parcalar = []
            for anahtar, ad in ZINCIR_ASAMALARI:
                if anahtar in sonuc.sureler:
                    parcalar.append(f"{ad} {sonuc.sureler[anahtar]:.2f} sn")
            self.aktif_kart.cevabi_bitir(sonuc.cevap, " · ".join(parcalar))
            self._asagi_kaydir()
        if self.ayarlar.sesli_oku and self.turkce_ses and sonuc.cevap:
            self._sesli_oku_baslat(sonuc.cevap)

    def _durumu_yaz(self, mesaj: str):
        if not self.kapatiliyor:
            self.durum.setText(mesaj)

    def _is_hatasi(self, hata: str):
        self._durumu_yaz(hata)
        if not self.kapatiliyor and self.sayfalar.currentWidget() == self.ana_sayfa:
            QMessageBox.warning(self, "İşlem tamamlanamadı", hata)

    def _is_bitti(self):
        durduruldu = self.is_parcacigi.durdurma.is_set()
        self.is_parcacigi = None
        if self.kapatiliyor:
            self.close()
            return
        if self.sayfalar.currentWidget() == self.kurulum_sayfasi:
            if self._kurulum_durumunu_goster(ilerlemeyi_koru=not durduruldu):
                self.durum.setText("Kurulum tamamlandı.")
            elif durduruldu:
                self.durum.setText("Kurulum durduruldu.")
        self._kontroller()

    def closeEvent(self, olay):
        self.kapatiliyor = True
        self._notlari_kaydet()
        self._okumayi_durdur()
        self.kayit_saati.stop()
        if self.kayit.akis is not None:
            try:
                self.kayit.kapat()
            except (RuntimeError, OSError):
                pass
        if self.is_parcacigi is not None:
            self.is_parcacigi.durdurma.set()
        self.zincir.kapat()
        if self.is_parcacigi is not None:
            self.durum.setText("İşlem durduruluyor…")
            self._kontroller()
            olay.ignore()
        else:
            olay.accept()


def calistir(*, gguf_dikte=None, gguf_gemma=None, sayi_klasoru=None) -> int:
    uygulama = QApplication(sys.argv[:1])
    uygulama.setApplicationName("Megazeka-Asistan")
    pencere = AnaPencere(
        gguf_dikte=gguf_dikte,
        gguf_gemma=gguf_gemma,
        sayi_klasoru=sayi_klasoru,
    )
    pencere.show()
    return uygulama.exec()
