"""Megazeka-Dikte (birebir eğitim istemi) ve Gemma 4 asistan sistem istemleri."""

# Megazeka-Dikte eğitim reposundaki (src/ortak.py) ve megazeka-dikte-app'teki istemle birebir.
SABIT_YONERGE = (
    "Sen Megazeka-Dikte'sin. Kullanıcının mikrofonla söyleyip yazıya dökülen metnini temize çek: "
    "dolguları ve tekrarları at, kendini düzelttiği yerde son söylediğini tut, noktalama ve yazımı düzelt. "
    "Anlamı, tonu ve bilgiyi değiştirme, yeni bilgi ekleme. Yalnız düzeltilmiş metni yaz."
)
NOT_BASLIGI = "Kullanıcının notları:"

VARSAYILAN_ASISTAN_ISTEMI = (
    "Sen kullanıcının bilgisayarında tamamen yerel çalışan Türkçe bir sesli asistansın. "
    "Kısa, doğal ve konuşma diline uygun cevaplar ver. "
    "Emin olmadığın ya da bilmediğin bir şeyi uydurma; bilmediğini açıkça söyle. "
    "Cevapların sesli okunabileceği için gereksiz Markdown biçimlendirmesi (yıldız, başlık, tablo) kullanma."
)


def sistem_metni(notlar=None, yonerge=True):
    if not yonerge and not notlar:
        return None
    parcalar = [SABIT_YONERGE] if yonerge else []
    if notlar and notlar.strip():
        parcalar.append(f"{NOT_BASLIGI}\n{notlar.strip()}")
    return "\n\n".join(parcalar) if parcalar else None


def mesajlar(ham, notlar=None, yonerge=True):
    m = []
    s = sistem_metni(notlar, yonerge)
    if s:
        m.append({"role": "system", "content": s})
    m.append({"role": "user", "content": ham})
    return m
