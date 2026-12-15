"""Yerel Türkçe dikte düzeltmesi (tamamen çevrimdışı, milisaniyeler).

- Türkçede sık yapılan yazım yanlışları (herkez → herkes, yanlız → yalnız, farketmez → fark etmez…)
- Bitişik/ayrı yazım hataları (birşey → bir şey, herşey → her şey, bir çok → birçok…)
- Noktalama ve boşluk düzeni (Merhaba,Nasılsın → Merhaba, Nasılsın)
- Kullanıcının özel sözcük/terim listesindeki yazımın birebir uygulanması

Konuşma dili, argo ve devrik cümleler kasıtlı olarak değiştirilmez; yalnızca yüksek
kesinlikli düzeltmeler yapılır. Bağlama bağlı eş sesli kelime karışıklıkları (ör. "de/da",
"ki", "mi") için kullanıcının özel sözcük listesi ve Whisper'ın bağlam ipucu kullanılır.
"""
from __future__ import annotations

import re


# --------------------------------------------------------------------------- Türkçe büyük/küçük harf

def tr_lower(text: str) -> str:
    """Türkçe kurallarına uygun küçük harf (İ→i, I→ı); uzunluğu korur."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def tr_upper(text: str) -> str:
    return text.replace("i", "İ").replace("ı", "I").upper()


def _match_case(original: str, replacement: str) -> str:
    """Değiştirilen sözcüğün büyük/küçük harf düzenini korur."""
    if not original or not replacement:
        return replacement
    letters = [c for c in original if c.isalpha()]
    if len(letters) > 1 and all(c.isupper() for c in letters):
        return tr_upper(replacement)
    if original[0].isupper():
        return tr_upper(replacement[0]) + replacement[1:]
    return replacement


# --------------------------------------------------------------------------- kural sözlüğü
# Anahtarlar küçük harfle yazılır. Yalnızca yüksek kesinlikli, anlamı değiştirmeyen
# düzeltmeler eklenmelidir.
_WORD_FIXES: dict[str, str] = {
    # sık karıştırılan sözcükler
    "herkez": "herkes",
    "herkeze": "herkese",
    "herkezi": "herkesi",
    "herkezin": "herkesin",
    "herkezle": "herkesle",
    "herkezden": "herkesten",
    "herkezde": "herkeste",
    "yanlız": "yalnız",
    "yanlızca": "yalnızca",
    "yanlızlık": "yalnızlık",
    "yanlızlaşma": "yalnızlaşma",
    "yalnış": "yanlış",
    "yalnışlık": "yanlışlık",
    "yalnışça": "yanlışça",
    "yalnışlar": "yanlışlar",
    "malesef": "maalesef",
    "mağlesef": "maalesef",
    "süpriz": "sürpriz",
    "süprizi": "sürprizi",
    "süprizler": "sürprizler",
    "orjinal": "orijinal",
    "orjinali": "orijinali",
    "orjinalini": "orijinalini",
    "orjinalmiş": "orijinalmiş",
    "şöför": "şoför",
    "şöförü": "şoförü",
    "şöförler": "şoförler",
    "klavuz": "kılavuz",
    "klavuzu": "kılavuzu",
    "klavuzluk": "kılavuzluk",
    "entellektüel": "entelektüel",
    "profösör": "profesör",
    "profösörü": "profesörü",
    "hisetmek": "hissetmek",
    "hisettim": "hissettim",
    "hisetti": "hissetti",
    "zanetmek": "zannetmek",
    "zanettim": "zannettim",
    "zanetti": "zannetti",
    "yanısıra": "yanı sıra",
    # "fark etmek" her zaman ayrı yazılır
    "farkettim": "fark ettim",
    "farkettin": "fark ettin",
    "farketti": "fark etti",
    "farkettik": "fark ettik",
    "farkettiniz": "fark ettiniz",
    "farkettiler": "fark ettiler",
    "farketmez": "fark etmez",
    "farketmiyor": "fark etmiyor",
    "farketmiyordu": "fark etmiyordu",
    "farketmedi": "fark etmedi",
    "farketmedim": "fark etmedim",
    "farketmedin": "fark etmedin",
    "farkediyor": "fark ediyor",
    "farkediyorum": "fark ediyorum",
    "farkediyorsun": "fark ediyorsun",
    "farkediyoruz": "fark ediyoruz",
    "farkediyorlar": "fark ediyorlar",
    "farkeder": "fark eder",
    "farkederim": "fark ederim",
    "farkedersin": "fark edersin",
    "farkederiz": "fark ederiz",
    "farkedecek": "fark edecek",
    "farkedeceğim": "fark edeceğim",
    "farkedeceksin": "fark edeceksin",
    "farkedeceğiz": "fark edeceğiz",
    "farkedin": "fark edin",
    "farkedilir": "fark edilir",
    "farkedilmiyor": "fark edilmiyor",
    "farkedilmedi": "fark edilmedi",
    "farkedilmeli": "fark edilmeli",
    "farkeder etmez": "fark eder etmez",
    # bitişik yazılanlar
    "birşey": "bir şey",
    "birşeyi": "bir şeyi",
    "birşeye": "bir şeye",
    "birşeyin": "bir şeyin",
    "birşeyden": "bir şeyden",
    "birşeyde": "bir şeyde",
    "birşeyle": "bir şeyle",
    "birşeyler": "bir şeyler",
    "birşeyleri": "bir şeyleri",
    "birşeylerin": "bir şeylerin",
    "birşeylere": "bir şeylere",
    "birşeymiş": "bir şeymiş",
    "birşeydir": "bir şeydir",
    "herşey": "her şey",
    "herşeyi": "her şeyi",
    "herşeye": "her şeye",
    "herşeyin": "her şeyin",
    "herşeyden": "her şeyden",
    "herşeyde": "her şeyde",
    "herşeyle": "her şeyle",
    "herşeyleri": "her şeyleri",
    "herşeymiş": "her şeymiş",
    "hiçbirşey": "hiçbir şey",
    "hiçbirşeyi": "hiçbir şeyi",
    "hiçbirşeye": "hiçbir şeye",
    "hiçbirşeyin": "hiçbir şeyin",
    "hiçkimse": "hiç kimse",
    "hiçkimseyi": "hiç kimseyi",
    "hiçkimseye": "hiç kimseye",
    "hiçkimsenin": "hiç kimsenin",
    "herhangibir": "herhangi bir",
    "herhangibiri": "herhangi biri",
    "herhangibirşey": "herhangi bir şey",
    "hemde": "hem de",
    "yada": "ya da",
    "birde": "bir de",
    "şuan": "şu an",
    "şuanda": "şu anda",
    "özürdilerim": "özür dilerim",
    "teşekkürederim": "teşekkür ederim",
    "iyigünler": "iyi günler",
    "iyiakşamlar": "iyi akşamlar",
    "hoşçakal": "hoşça kal",
    "hoşçakalın": "hoşça kalın",
    "değilmi": "değil mi",
    "değilmisin": "değil misin",
    "varmı": "var mı",
    "yokmu": "yok mu",
    "oldumu": "oldu mu",
    "bumu": "bu mu",
    "şumu": "şu mu",
    "öylemi": "öyle mi",
    "böylemi": "böyle mi",
    "yane": "yani",
    "hıç": "hiç",
    "herneyse": "her neyse",
    "hernekadar": "her ne kadar",
    "neolur": "ne olur",
    "neolursa": "ne olursa",
    "nasılolur": "nasıl olur",
    "hergün": "her gün",
    "hergece": "her gece",
    "hersabah": "her sabah",
    "herhafta": "her hafta",
    "heray": "her ay",
    "heryıl": "her yıl",
    "herzaman": "her zaman",
    "herzamanki": "her zamanki",
    "heryer": "her yer",
    "heryerde": "her yerde",
    "heryere": "her yere",
    "heryerden": "her yerden",
    "heryeri": "her yeri",
    "birgün": "bir gün",
    "birsürü": "bir sürü",
    "birzamanlar": "bir zamanlar",
    "bu gün": "bugün",
    "ilkönce": "ilk önce",
    "enazından": "en azından",
    "enbaşta": "en başta",
    "enönemlisi": "en önemlisi",
    "çokta": "çok da",
    # ayrı yazılması gereken sık kalıplar
    "bir çok": "birçok",
    "bir kaç": "birkaç",
    "bir çoğu": "birçoğu",
    "bir çoğumuz": "birçoğumuz",
    "bir çoğunuz": "birçoğunuz",
    "pekçok": "pek çok",
    "her hangi": "herhangi",
    "her hangi bir": "herhangi bir",
    "hiç bir": "hiçbir",
    "hiç bir şey": "hiçbir şey",
}


def _phrase_regex(phrase: str) -> re.Pattern:
    # tr_lower uzunluğu koruduğu için katlanmış metin üzerinde güvenle aranabilir.
    escaped = re.escape(tr_lower(phrase))
    escaped = escaped.replace(r"\ ", r"\s+")
    return re.compile(r"(?<![\wÇĞİÖŞÜçğıöşü])" + escaped + r"(?![\wÇĞİÖŞÜçğıöşü])")


_COMPILED_FIXES: list[tuple[re.Pattern, str]] = [
    (_phrase_regex(k), v) for k, v in sorted(_WORD_FIXES.items(), key=lambda kv: -len(kv[0]))
]


def normalize_spacing(text: str) -> str:
    """Boşlukları ve noktalama çevresini düzenler; kelimelere dokunmaz."""
    text = text.replace("\u00ad", "").replace("\u200b", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"([,;!?])(?=[^\s\d])", r"\1 ", text)
    # "Merhaba.Dünya" → "Merhaba. Dünya" (ondalık sayılara ve kısaltmalara dikkat)
    text = re.sub(r"(?<=[^\d\s.])\.(?=[A-ZÇĞİÖŞÜ])", ". ", text)
    text = re.sub(r"\.{4,}", "...", text)
    text = re.sub(r"!{3,}", "!", text)
    text = re.sub(r"\?{3,}", "?", text)
    return text.strip()


def _apply_vocab(text: str, vocab: list[str]) -> tuple[str, int]:
    """Kullanıcının özel sözcük listesindeki yazımı birebir uygular (ekleri korur)."""
    count = 0
    for term in sorted(vocab, key=len, reverse=True):
        if len(term) < 2:
            continue
        pattern = _phrase_regex(term)
        folded = tr_lower(text)
        pieces: list[str] = []
        last = 0
        for m in pattern.finditer(folded):
            matched = text[m.start():m.end()]
            pieces.append(text[last:m.start()])
            pieces.append(term)
            last = m.end()
            if matched != term:
                count += 1
        if pieces:
            pieces.append(text[last:])
            text = "".join(pieces)
    return text, count


def apply_rules(text: str, vocab: list[str] | None = None) -> tuple[str, int]:
    """Kural motorunu uygular. (yeni_metin, değişiklik_sayısı) döndürür."""
    changes = 0
    for pattern, replacement in _COMPILED_FIXES:
        folded = tr_lower(text)
        out: list[str] = []
        last = 0
        for m in pattern.finditer(folded):
            out.append(text[last:m.start()])
            out.append(_match_case(text[m.start():m.end()], replacement))
            last = m.end()
            changes += 1
        if out:
            out.append(text[last:])
            text = "".join(out)
    if vocab:
        text, vocab_changes = _apply_vocab(text, vocab)
        changes += vocab_changes
    normalized = normalize_spacing(text)
    if normalized != text:
        changes += 1
    text = normalized
    return text, changes


def correct(text: str, cfg) -> tuple[str, bool]:
    """Dikte metnini ayarlara göre düzeltir. (metin, düzeltme_uygulandı_mı) döndürür."""
    raw = " ".join((text or "").split())
    if not raw:
        return "", False
    if not getattr(cfg, "auto_correct", True):
        return raw, False
    corrected, changes = apply_rules(raw, cfg.vocab_list())
    corrected = " ".join((corrected or "").split())
    corrected = corrected or raw
    return corrected, bool(changes and corrected != raw)
