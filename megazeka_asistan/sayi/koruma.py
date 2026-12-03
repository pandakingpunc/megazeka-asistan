"""Saf Python koruma filtresi: yalnız sayı sözcüklerindeki geçerli dönüşümleri kabul eder.

Kaynak: megazeka-sayi v3.0 (src/megazeka_sayi/cikarim.py), MIT lisansı, Mustafa Karatüm.
PyTorch/transformers bağımlılıkları çıkarılmış, yalnız ``koru``, ``_parcala`` ve yardımcıları taşınmıştır.
"""
from difflib import SequenceMatcher
import re

from .dogrula import deger_tutuyor_mu

# ---- Türkçe katlama -------------------------------------------------------------------------------
_KATLA = str.maketrans('çğıöşüâîû', 'cgiosuaiu')


def kucult(metin):
    return metin.translate(str.maketrans({'I': 'ı', 'İ': 'i'})).lower()


def fold(sozcuk):
    """Büyük/küçük harf, aksan ve noktalamadan bağımsız anahtar (rakam ve harf kalır)."""
    return ''.join(c for c in kucult(sozcuk).translate(_KATLA) if c.isalnum())


# ---- Sayı benzeri sözcük sözlüğü (katlanmış: ç→c, ğ→g, ı→i, ö→o, ş→s, ü→u) ------------------------
_SAYI_KOKLERI = ('sifir', 'bir', 'iki', 'uc', 'dort', 'dord', 'bes', 'alti', 'yedi', 'sekiz', 'dokuz', 'on', 'yirmi', 'otuz',
                 'kirk', 'elli', 'altmis', 'yetmis', 'seksen', 'doksan', 'yuz', 'bin', 'milyon', 'milyar', 'trilyon')
_KOKLER = _SAYI_KOKLERI + (
    'yarim', 'ceyrek', 'virgul', 'bucuk', 'bucug', 'yuzde', 'eksi', 'arti', 'lira', 'kurus', 'turk', 'lirasi',
    'kilogram', 'miligram', 'kilo', 'gram', 'kilometrekare', 'kilometre', 'santimetre', 'santim', 'milimetre',
    'metrekare', 'metrekup', 'metre', 'mililitre', 'litre', 'gigabayt', 'megabayt', 'terabayt', 'kilovatsaat', 'kilovat',
    'vat', 'volt', 'megahertz', 'kilohertz', 'hertz', 'derece', 'santigrat',
    'ocak', 'subat', 'mart', 'nisan', 'mayis', 'haziran', 'temmuz', 'agustos', 'eylul', 'ekim', 'kasim',
    'aralik')
_EK_GOVDE = (r'y?[ae]|y?[iu]|n?in|n?un|s[iu]|[dt][ae]n?|[dt][ae]ki|ki|y?l[ae]|l[ae]r|li[kg]|lu[kg]|'
             r'inci|nci|uncu|ncu|d[ae]n')
_EK_DESEN = r'(?:' + _EK_GOVDE + r')+'
_EK_DESEN_N = r'(?:' + _EK_GOVDE + r'|s[iu]n(?:[ae]|d[ae]n?|i))+'
_EK_PARA_DESEN = r'(?:' + _EK_GOVDE + r'|[iu]?[mn](?:[iu]z)?|[dt][iu]r|y?[dt][iu]|y?m[iu]s)+'
_EK_FIIL = re.compile(r'^(?:y?[dt][iu]|y?m[iu]s|[dt][iu]r)$')
_EK_PARA = re.compile(r'^' + _EK_PARA_DESEN + r'$')
_EK = re.compile(r'^' + _EK_DESEN + r'$')
_EK_N = re.compile(r'^' + _EK_DESEN_N + r'$')
_KOK_DESEN = '(?:' + '|'.join(sorted(_SAYI_KOKLERI, key=len, reverse=True)) + r'){2,}'
_BITISIK = re.compile(r'^' + _KOK_DESEN + r'(?:' + _EK_DESEN + r')?$')
_BITISIK_N = re.compile(r'^' + _KOK_DESEN + r'(?:' + _EK_DESEN_N + r')?$')
_SAYI_DEGIL = re.compile(r'^(?:(?:on|yuz|bin|milyon|milyar)l[ae]r\w*|on(?:unla|lar\w*)|yuz(?:me\w*|du\w*)|'
                         r'bin(?:di\w*|m\w*|ec\w*|en|ip|is\w*)|bir(?:lik|lig\w*|likte|ler\w*)|'
                         r'kirk(?:ma\w*|ar|ti\w*|mak\w*)|birbir\w*|binbir\w*|yuzuc\w*|ondal\w*)$')
_BAGLAMLI = re.compile(r'^(?:on(?:a|u|un|da|dan)|yuz(?:u|un|um|unu|une|unde|unden|le)|bine|'
                       r'bir(?:i|in|ini|ine|inde|inden|isi|iyle))$')
_PARA_OLCU_KOKLERI = ('lira', 'kurus', 'lirasi', 'kilogram', 'miligram', 'kilo', 'gram', 'kilometrekare', 'kilometre',
                      'santimetre', 'santim', 'milimetre', 'metrekare', 'metrekup', 'metre', 'mililitre', 'litre',
                      'gigabayt', 'megabayt', 'terabayt', 'kilovat', 'vat', 'volt', 'megahertz', 'kilohertz', 'hertz',
                      'derece', 'santigrat')
_SAYI_SOZ = frozenset(_SAYI_KOKLERI)
_ONLUKLAR = ('yirmi', 'otuz', 'kirk', 'elli', 'altmis', 'yetmis', 'seksen', 'doksan')
_SAAT_YUKLEM = frozenset({'gece', 'geciyor', 'geciyordu', 'gececek', 'kala', 'kalmisti', 'kalir', 'var', 'vardi', 'varken'})
_AY_ADLARI = frozenset({'ocak', 'subat', 'mart', 'nisan', 'mayis', 'haziran', 'temmuz', 'agustos', 'eylul', 'ekim', 'kasim',
                        'aralik'})
_AY_TAMLAYAN = frozenset({'ayin'} | {(m[:-1] + 'g' if m in ('ocak', 'aralik') else m) + e
                                      for m in _AY_ADLARI for e in ('in', 'un')})
_GUN_ZAMANI = frozenset({'sabah', 'aksam', 'gece', 'ogle', 'ogleden', 'oglen', 'ikindi', 'sabahin', 'aksamin', 'gecenin'})
_GUN_ADLARI = frozenset({'pazartesi', 'sali', 'carsamba', 'persembe', 'cuma', 'cumartesi', 'pazar', 'bugun', 'yarin', 'dun'})
_BAGLAM_SOZ = frozenset({'saat', 'yuzde', 'virgul', 'eksi', 'arti'})


def _on_baglami_mi(onceki):
    """``onceki`` (girdideki bir önceki sözcük) saat/yüzde/ay/gün zamanı ya da sayı sözcüğü/rakamı mı?"""
    if onceki is None:
        return False
    f = fold(onceki)
    return bool(f) and (f in _BAGLAM_SOZ or f in _AY_ADLARI or f in _AY_TAMLAYAN or f in _GUN_ZAMANI or f in _SAYI_SOZ
                        or f[0].isdigit())


def _saat_deyisi_mi(sonraki):
    """``sonraki`` (girdide sözcüğü izleyen sözcükler): bir ya da birkaç sayı/``çeyrek`` + geçe/kala/var mı?"""
    n = 0
    for w in sonraki:
        f = fold(w)
        if f == 'ceyrek' or f in _SAYI_SOZ or (f[:1].isdigit() and f.isdigit()):
            n += 1
        else:
            return n > 0 and f in _SAAT_YUKLEM
    return False


def _rakamli_ek_mi(f):
    """Rakamla başlayan sözcük (``60'ı``, ``22500``, ``900'ün``): rakamlardan sonra yalnız ek kalmalı."""
    k = 0
    while k < len(f) and f[k].isdigit():
        k += 1
    return k > 0 and (k == len(f) or bool(_EK.match(f[k:])))


def sayi_benzeri_mi(sozcuk, onceki=None, sonraki=(), saat_once=False):
    """Sözcük (noktalama temizlenerek) bir sayı/para/birim/ay sözcüğü ya da eklenmiş biçimi mi?"""
    f = fold(sozcuk)
    if not f:
        return True
    if f.startswith('saat'):
        return fold(onceki or '') in ('kilovat', 'megavat') and (f == 'saat' or bool(_EK.match(f[4:])))
    if f.isdigit() or f in _KOKLER:
        return True
    if f[0].isdigit():
        return _rakamli_ek_mi(f)
    if _BAGLAMLI.match(f):
        return (_on_baglami_mi(onceki) or _saat_deyisi_mi(sonraki)
                or (f == 'onda' and fold(onceki or '') in _GUN_ADLARI))
    if _SAYI_DEGIL.match(f):
        return False
    if any(f.startswith(k) and _EK.match(f[len(k):]) for k in _KOKLER) or _BITISIK.match(f):
        return True
    if any(f.startswith(k) and _EK_PARA.match(f[len(k):]) for k in _PARA_OLCU_KOKLERI):
        return True
    if saat_once and any(f.startswith(k) and _EK_FIIL.match(f[len(k):]) for k in _SAYI_KOKLERI):
        return True
    if any(f.startswith(k) and _EK_N.match(f[len(k):]) for k in _ONLUKLAR):
        return True
    if _on_baglami_mi(onceki):
        return any(f.startswith(k) and _EK_N.match(f[len(k):]) for k in _KOKLER) or bool(_BITISIK_N.match(f))
    return False


_BIRIMLER = {'kg', 'g', 'km', 'm', 'cm', 'mm', 'l', 'ml', 'm²', 'gb', 'mb', 'tb', 'kw', 'w', 'v', '°c', 'tl', 'kr',
             'mg', 'm³', 'km²', 'kwh', 'hz', 'mhz', 'khz'}

_KENAR_NOKTALAMA = '.,;:!?()[]"“”„«»…'


def _kenar_ayir(w):
    """``w`` → (baştaki noktalama, çekirdek, sondaki noktalama); yalnız noktalamadan oluşan sözcükte baş doludur."""
    cekirdek = w.lstrip(_KENAR_NOKTALAMA)
    bas = w[:len(w) - len(cekirdek)]
    govde = cekirdek.rstrip(_KENAR_NOKTALAMA)
    return bas, govde, cekirdek[len(govde):]


def _kenar_tamamla(eski_kenar, yeni_kenar):
    """Çıktı kenarında girdidekinin eksik/kısalmış hâli varsa girdideki kenarı döndürür."""
    if eski_kenar and eski_kenar != yeni_kenar and (eski_kenar.startswith(yeni_kenar) or eski_kenar.endswith(yeni_kenar)):
        return eski_kenar
    return yeni_kenar


def _kenar_noktalama(eski, yeni):
    """Kabul edilen bölgede girdi bölgesinin ilk/son sözcüğündeki kenar noktalaması çıktıda eksikse girdiden tamamlanır."""
    yeni = list(yeni)
    bas_e, _, _ = _kenar_ayir(eski[0])
    bas_y, govde_y, son_y = _kenar_ayir(yeni[0])
    if govde_y or son_y:
        yeni[0] = _kenar_tamamla(bas_e, bas_y) + govde_y + son_y
    _, govde_e, son_e = _kenar_ayir(eski[-1])
    bas_y, govde_y, son_y = _kenar_ayir(yeni[-1])
    if govde_e or son_e:
        yeni[-1] = bas_y + govde_y + _kenar_tamamla(son_e, son_y)
    return yeni


def _sayisal_sozcuk_mu(s):
    cekirdek = kucult(s.split("'")[0].strip(_KENAR_NOKTALAMA))
    return any(c.isdigit() for c in s) or '%' in s or cekirdek in _BIRIMLER


def _cikti_sayi_iceriyor(sozcukler):
    return any(_sayisal_sozcuk_mu(s) for s in sozcukler)


def _cikti_temiz_mi(eski, yeni):
    """Bölge çıktısındaki her sözcük rakam/%/birim kısaltması ya da girdi bölgesinden gelen sözcük olmalı."""
    kalan = {fold(w) for w in eski}
    return all(_sayisal_sozcuk_mu(w) or fold(w) in kalan for w in yeni)


def _ekli_ay_tarihi(a, b, i, j, x, y):
    """``kasımda`` → ``Kasım'da``: çıktı büyük harfli ay adı + kesme + ek olmalı ve hemen öncesinde rakam bulunmalı."""
    if "'" not in y or y.count("'") != 1 or not y[:1].isupper():
        return False
    kok, ek = y.split("'")
    if not ek or fold(kok) not in _AY_ADLARI or kucult(kok + ek) != kucult(x):
        return False
    if i == 0 or j == 0:
        return False
    onceki_cikti = b[j - 1]
    return any(c.isdigit() for c in onceki_cikti)


_NOKTALAMA = set(".,:;'’%-+")


def _yalniz_noktalama_farki(x, y):
    """Rakam içeren iki sözcük yalnız noktalama/işaretle ayrışıyor mu? (``14:30'da`` → ``14.30'da``)"""
    sade = lambda w: ''.join(c for c in w if c not in _NOKTALAMA)
    return any(c.isdigit() for c in x) and any(c.isdigit() for c in y) and sade(x) == sade(y)


def _parcalar(a, b):
    """Hizalamayı ('esit'|'degis'|'rakam', i1, i2, eski, yeni, j1) parçalarına çevirir."""
    fa, fb = [fold(w) for w in a], [fold(w) for w in b]
    bas = 0
    while bas < min(len(a), len(b)) and fa[bas] == fb[bas]:
        bas += 1
    son = 0
    while son < min(len(a), len(b)) - bas and fa[len(a) - 1 - son] == fb[len(b) - 1 - son]:
        son += 1
    ops = [('equal', 0, bas, 0, bas)] if bas else []
    ops += [(e, i1 + bas, i2 + bas, j1 + bas, j2 + bas) for e, i1, i2, j1, j2 in SequenceMatcher(
        None, fa[bas:len(a) - son], fb[bas:len(b) - son], autojunk=False).get_opcodes()]
    if son:
        ops.append(('equal', len(a) - son, len(a), len(b) - son, len(b)))
    parca = []
    for etiket, i1, i2, j1, j2 in ops:
        if etiket == 'equal':
            for k in range(i2 - i1):
                x, y = a[i1 + k], b[j1 + k]
                tur = 'rakam' if x != y and any(c.isdigit() for c in x) and any(c.isdigit() for c in y) else 'esit'
                parca.append([tur, i1 + k, i1 + k + 1, [x], [y], j1 + k])
        else:
            parca.append(['degis', i1, i2, a[i1:i2], b[j1:j2], j1])
    etkin = [p[0] == 'degis' for p in parca]
    for sira in (range(len(parca)), range(len(parca) - 1, -1, -1)):
        yon = 1 if sira[0] == 0 else -1
        for k in sira:
            if parca[k][0] == 'rakam' and 0 <= k - yon < len(parca) and etkin[k - yon]:
                etkin[k] = True
    sonuc = []
    for k, p in enumerate(parca):
        if etkin[k]:
            if sonuc and sonuc[-1][0] == 'degis':
                son = sonuc[-1]
                son[2] = p[2]
                son[3] = son[3] + p[3]
                son[4] = son[4] + p[4]
            else:
                sonuc.append(['degis', p[1], p[2], list(p[3]), list(p[4]), p[5]])
        else:
            sonuc.append(p)
    return sonuc


def koru(girdi, ham):
    """(metin, uyarılar). ``ham`` modelin ürettiği metin; yalnız sayı bölgelerindeki değişiklikler kabul edilir."""
    uyarilar = []
    a, b = girdi.split(), ham.split()
    if not b:
        return girdi, ['model boş çıktı üretti; girdi korundu']
    if not a:
        return girdi, []
    sonuc = []
    for tur, i1, i2, eski, yeni, j1 in _parcalar(a, b):
        if tur != 'degis':
            x, y = eski[0], yeni[0]
            if tur == 'rakam':
                sonuc.append(y if _yalniz_noktalama_farki(x, y) else x)
                continue
            ay = fold(x) in _AY_ADLARI and x != y and kucult(x) == kucult(y)
            if not ay and x != y and _ekli_ay_tarihi(a, b, i1, j1, x, y):
                ay = True
            sonuc.append(y if ay else x)
            continue
        if not eski:
            uyarilar.append(f'eklenen "{" ".join(yeni)}" reddedildi (girdide karşılığı yok)')
            continue
        if not yeni:
            uyarilar.append(f'silinen "{" ".join(eski)}" geri alındı')
            sonuc.extend(eski)
            continue
        girdi_ok = all(sayi_benzeri_mi(w, a[i1 + k - 1] if i1 + k > 0 else None, a[i1 + k + 1:i1 + k + 4],
                                       any(fold(x) == 'saat' for x in a[max(0, i1 + k - 4):i1 + k]))
                       for k, w in enumerate(eski))
        cikti_ok = _cikti_sayi_iceriyor(yeni) and _cikti_temiz_mi(eski, yeni)
        if girdi_ok and cikti_ok and not deger_tutuyor_mu(eski, yeni, a[i1 - 1] if i1 > 0 else None,
                                                           a[i2] if i2 < len(a) else None):
            uyarilar.append(f'"{" ".join(eski)}" → "{" ".join(yeni)}" geri alındı (sayı değeri tutmuyor)')
            sonuc.extend(eski)
        elif girdi_ok and cikti_ok:
            sonuc.extend(_kenar_noktalama(eski, yeni))
        else:
            neden = 'sayı olmayan sözcük değişti' if not girdi_ok else 'çıktıda rakam/birim yok'
            uyarilar.append(f'"{" ".join(eski)}" → "{" ".join(yeni)}" geri alındı ({neden})')
            sonuc.extend(eski)
    if sonuc == a:
        return girdi, uyarilar
    return ' '.join(sonuc), uyarilar


def parcala_bayt(metin, sinir):
    """Çok uzun girdiyi sözcük sınırlarında ``sinir`` bayttan kısa parçalara böler (orijinal ``_parcala``)."""
    parcalar, mevcut = [], []
    for w in metin.split():
        if mevcut and len(' '.join(mevcut + [w]).encode('utf-8')) > sinir:
            parcalar.append(' '.join(mevcut))
            mevcut = []
        mevcut.append(w)
    if mevcut:
        parcalar.append(' '.join(mevcut))
    return parcalar
