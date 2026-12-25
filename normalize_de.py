"""Deutsche Textnormalisierung vor Piper: Zahlen, Daten, Uhrzeiten, Prozent, Euro.

Piper (espeak-ng) liest Ziffernfolgen oft falsch oder stolpert über Punkte in
Datumsangaben. Hier wird alles Ausgeschriebene schon vorher in Wörter umgesetzt.
"""
import os
import re

_ONES = ["null", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun",
         "zehn", "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn",
         "achtzehn", "neunzehn"]
_TENS = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]
_MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
           "September", "Oktober", "November", "Dezember"]
_ORD_IRREG = {"ein": "ers", "drei": "drit", "acht": "ach", "sieben": "siebt"}


def _below_100(n: int) -> str:
    if n < 20:
        return _ONES[n]
    t, o = divmod(n, 10)
    return _TENS[t] if o == 0 else f"{_ONES[o]}und{_TENS[t]}"


def _below_1000(n: int) -> str:
    h, r = divmod(n, 100)
    out = ("hundert" if h == 1 else f"{_ONES[h]}hundert") if h else ""
    if r:
        out += _below_100(r)
    return out


def cardinal(n: int, eins: bool = False) -> str:
    """Grundzahl. eins=True: freistehend 'eins' statt 'ein'."""
    if n < 0:
        return "minus " + cardinal(-n, eins)
    if n == 0:
        return "null"
    if n < 1000:
        s = _below_1000(n)
    elif n < 1_000_000:
        th, r = divmod(n, 1000)
        s = ("ein" if th == 1 else _below_1000(th)) + "tausend" + (_below_1000(r) if r else "")
    elif n < 1_000_000_000:
        m, r = divmod(n, 1_000_000)
        s = ("eine Million " if m == 1 else _below_1000(m) + " Millionen ") + (cardinal(r) if r else "")
        s = s.strip()
    else:
        b, r = divmod(n, 1_000_000_000)
        s = ("eine Milliarde " if b == 1 else cardinal(b) + " Milliarden ") + (cardinal(r) if r else "")
        s = s.strip()
    if eins and s.endswith("ein"):
        s += "s"
    return s


def year(n: int) -> str:
    if 1100 <= n <= 1999:
        h, r = divmod(n, 100)
        return _below_100(h) + "hundert" + (_below_100(r) if r else "")
    return cardinal(n)


def ordinal(n: int) -> str:
    """Ordnungszahl mit Endung -ten (nach 'am', 'den', 'seit' …)."""
    if n == 1:
        return "ersten"
    if n == 3:
        return "dritten"
    if n == 8:
        return "achten"
    base = cardinal(n)
    if n < 20:
        return base + "ten"
    return base + "sten"


def _dec(s: str) -> str:
    """'3,5' -> 'drei Komma fünf'; '0,05' -> 'null Komma null fünf'."""
    ip, fp = s.split(",")
    digits = " ".join(cardinal(int(d)) for d in fp)
    return f"{cardinal(int(ip.replace('.', '')), eins=True)} Komma {digits}"


_NUM = r"\d{1,3}(?:\.\d{3})+|\d+"
_MONTH_RE = "|".join(_MONTHS)


def _to_int(s: str) -> int:
    return int(s.replace(".", ""))


_ABBR = [  # Mehrwort-Abkürzungen zuerst
    (r"\bz\.\s*B\.", "zum Beispiel"), (r"\bu\.\s*a\.", "unter anderem"),
    (r"\bd\.\s*h\.", "das heißt"), (r"\bo\.\s*ä\.", "oder ähnlichem"),
    (r"\bu\.\s*U\.", "unter Umständen"), (r"\bv\.\s*a\.", "vor allem"),
    (r"\bi\.\s*d\.\s*R\.", "in der Regel"), (r"\bz\.\s*T\.", "zum Teil"),
    (r"\bs\.\s*o\.", "siehe oben"), (r"\bs\.\s*u\.", "siehe unten"),
    (r"\bu\.\s*Ä\.", "und Ähnlichem"), (r"\bu\.\s*s\.\s*w\.", "und so weiter"),
    (r"\be\.\s*V\.", "eingetragener Verein"), (r"\bn\.\s*Chr\.", "nach Christus"),
    (r"\bv\.\s*Chr\.", "vor Christus"), (r"\bi\.\s*A\.", "im Auftrag"),
    (r"\bca\.", "circa"), (r"\bbzw\.", "beziehungsweise"), (r"\busw\.", "und so weiter"),
    (r"\betc\.", "et cetera"), (r"\bvgl\.", "vergleiche"), (r"\bggf\.", "gegebenenfalls"),
    (r"\bevtl\.", "eventuell"), (r"\bbspw\.", "beispielsweise"), (r"\bsog\.", "sogenannte"),
    (r"\binkl\.", "inklusive"), (r"\bexkl\.", "exklusive"), (r"\bzzgl\.", "zuzüglich"),
    (r"\bggü\.", "gegenüber"), (r"\bbzgl\.", "bezüglich"), (r"\bFa\.", "Firma"),
    (r"\bNr\.", "Nummer"), (r"\bStr\.", "Straße"), (r"\bTel\.", "Telefon"),
    (r"\bProf\.", "Professor"), (r"\bDr\.", "Doktor"), (r"\bHr\.", "Herr"),
    (r"\bJh\.", "Jahrhundert"), (r"\bJhd\.", "Jahrhundert"), (r"\bStd\.", "Stunden"),
    (r"\bvs\.", "versus"), (r"\bMrd\.", "Milliarden"), (r"\bMio\.", "Millionen"),
    (r"\bTsd\.", "Tausend"), (r"\bmax\.", "maximal"), (r"\bmin\.(?!\s*\d)", "mindestens"),
    (r"\bAbb\.", "Abbildung"), (r"\bKap\.", "Kapitel"), (r"\bAnm\.", "Anmerkung"),
]
_UNITS = {  # Einheit: (Einzahl, Mehrzahl)
    "km/h": ("Kilometer pro Stunde",) * 2, "m/s": ("Meter pro Sekunde",) * 2,
    "km²": ("Quadratkilometer",) * 2, "m²": ("Quadratmeter",) * 2, "m³": ("Kubikmeter",) * 2,
    "km": ("Kilometer",) * 2, "cm": ("Zentimeter",) * 2, "mm": ("Millimeter",) * 2,
    "m": ("Meter",) * 2, "kg": ("Kilogramm",) * 2, "mg": ("Milligramm",) * 2,
    "g": ("Gramm",) * 2, "t": ("Tonne", "Tonnen"), "ml": ("Milliliter",) * 2, "l": ("Liter",) * 2,
    "kWh": ("Kilowattstunde", "Kilowattstunden"), "kW": ("Kilowatt",) * 2, "MW": ("Megawatt",) * 2,
    "mAh": ("Milliamperestunde", "Milliamperestunden"), "GHz": ("Gigahertz",) * 2,
    "MHz": ("Megahertz",) * 2, "kHz": ("Kilohertz",) * 2, "Hz": ("Hertz",) * 2,
    "TB": ("Terabyte",) * 2, "GB": ("Gigabyte",) * 2, "MB": ("Megabyte",) * 2,
    "kB": ("Kilobyte",) * 2, "KB": ("Kilobyte",) * 2,
    "°C": ("Grad Celsius",) * 2, "°F": ("Grad Fahrenheit",) * 2,
    "h": ("Stunde", "Stunden"), "min": ("Minute", "Minuten"),
}
_BIG = {"Mio.": "Millionen", "Mrd.": "Milliarden", "Tsd.": "Tausend", "Mio": "Millionen", "Mrd": "Milliarden"}
_ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10,
          "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15, "XVI": 16, "XVII": 17, "XVIII": 18,
          "XIX": 19, "XX": 20, "XXI": 21}
_ORD_NOUNS = ("Jahrhundert|Jahrhunderts|Jahrtausend|Platz|Mal|Klasse|Stock|Etage|Auflage|Runde|"
              "Spieltag|Liga|Quartal|Woche|Geburtstag|Jahrestag|Satz|Kapitel|Sinfonie|Symphonie|Weltkrieg")
_LEXICON_FILE = os.environ.get("LEXICON_FILE", "/models/lexicon_de.txt")


def _numtext(s: str, eins: bool = True) -> str:
    return _dec(s) if "," in s else cardinal(_to_int(s), eins=eins)


def _load_lexicon():
    """Optionale Aussprache-Korrekturen: eine Zeile je 'Wort=Aussprache' (Datei im Modell-Volume)."""
    out = []
    try:
        with open(_LEXICON_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    out.append((re.compile(r"(?<!\w)" + re.escape(k.strip()) + r"(?!\w)"), v.strip()))
    except OSError:
        pass
    return out


_LEXICON = _load_lexicon()


def normalize(text: str) -> str:
    t = text

    # Adressen: Links und Mailadressen nicht buchstabieren
    t = re.sub(r"https?://\S+|www\.\S+", " Link ", t)
    t = re.sub(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b", " E-Mail-Adresse ", t)

    # Abkürzungen
    for pat, rep in _ABBR:
        t = re.sub(pat, rep, t)

    # ISO-Datum 2026-12-21
    def iso(m):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return m[0]
        return f"{ordinal(d)} {_MONTHS[mo - 1]} {year(y)}"
    t = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b", iso, t)

    # Datum 21.12.2026 / 21.12.26 / 21.12.
    def date_full(m):
        d, mo, y = int(m[1]), int(m[2]), m[3]
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return m[0]
        yy = int(y) if len(y) == 4 else 2000 + int(y)
        return f"{ordinal(d)} {_MONTHS[mo - 1]} {year(yy)}"
    t = re.sub(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})\b", date_full, t)

    def date_short(m):
        d, mo = int(m[1]), int(m[2])
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return m[0]
        return f"{ordinal(d)} {_MONTHS[mo - 1]}"
    t = re.sub(r"\b(\d{1,2})\.(\d{1,2})\.(?!\d)", date_short, t)

    # '21. Dezember' / 'Dezember 2025'
    t = re.sub(rf"\b(\d{{1,2}})\.\s+({_MONTH_RE})\b",
               lambda m: f"{ordinal(int(m[1]))} {m[2]}", t)
    t = re.sub(rf"\b({_MONTH_RE})\s+(\d{{4}})\b", lambda m: f"{m[1]} {year(int(m[2]))}", t)

    # Ordnungszahl vor typischen Nomen: '19. Jahrhundert', '3. Platz'
    t = re.sub(rf"\b(\d{{1,3}})\.\s+({_ORD_NOUNS})\b",
               lambda m: f"{ordinal(int(m[1]))} {m[2]}", t)
    # Name + römische Zahl: 'Ludwig XIV.' -> 'Ludwig der Vierzehnte'
    def roman(m):
        n = _ROMAN[m[2]]
        w = ordinal(n)[:-1]  # 'vierzehnte' ohne n
        return f"{m[1]} der {w.capitalize()}"
    t = re.sub(r"\b([A-ZÄÖÜ][a-zäöüß]+) (" + "|".join(sorted(_ROMAN, key=len, reverse=True)) + r")\.", roman, t)

    # Uhrzeit
    def clock(m):
        h, mi = int(m[1]), int(m[2])
        if h > 24 or mi > 59:
            return m[0]
        return f"{cardinal(h)} Uhr" + (f" {cardinal(mi)}" if mi else "")
    t = re.sub(r"\b(\d{1,2})[:.](\d{2})\s*Uhr\b", clock, t)
    t = re.sub(r"\b(\d{1,2}):(\d{2})\b", clock, t)
    t = re.sub(r"\b(\d{1,2})\s*Uhr\b", lambda m: f"{cardinal(int(m[1]))} Uhr", t)

    # 2,5 Mio. / 3 Mrd.
    t = re.sub(rf"(?<![\w.,])({_NUM}(?:,\d+)?)\s*(Mio\.?|Mrd\.?|Tsd\.)(?!\w)",
               lambda m: f"{_numtext(m[1])} {_BIG[m[2]]}", t)

    # Euro
    def euro(m):
        s = f"{cardinal(_to_int(m[1]))} Euro"
        if m[2] and int(m[2]):
            s += f" {cardinal(int(m[2]))}"
        return s
    t = re.sub(rf"({_NUM})(?:,(\d{{2}}))?\s*(?:€|EUR\b|Euro\b)", euro, t)
    t = re.sub(rf"(?:€|EUR)\s*({_NUM})(?:,(\d{{2}}))?", euro, t)
    t = re.sub(rf"({_NUM})(?:,(\d{{2}}))?\s*(?:\$|USD\b|Dollar\b)",
               lambda m: euro(m).replace("Euro", "Dollar"), t)

    # Prozent
    t = re.sub(r"(\d+,\d+)\s*(?:%|Prozent)", lambda m: f"{_dec(m[1])} Prozent", t)
    t = re.sub(rf"({_NUM})\s*(?:%|Prozent)", lambda m: f"{cardinal(_to_int(m[1]))} Prozent", t)

    # Einheiten hinter Zahlen
    unit_alt = "|".join(re.escape(u) for u in sorted(_UNITS, key=len, reverse=True))
    def unit(m):
        sing, plur = _UNITS[m[2]]
        one = m[1] == "1"
        return f"{_numtext(m[1], eins=not one and False)} {sing if one else plur}"
    t = re.sub(rf"(?<![\w.,])({_NUM}(?:,\d+)?)\s?({unit_alt})(?![\w²³])", unit, t)

    # Bereiche: 10-20, 2020–2024 -> 'bis'
    t = re.sub(r"(?<=\d)\s*[–-]\s*(?=\d)", " bis ", t)

    # Bruchzeichen
    for k, v in {"½": "ein halb", "¼": "ein viertel", "¾": "drei viertel", "⅓": "ein drittel"}.items():
        t = t.replace(k, " " + v + " ")

    # Dezimalzahlen und ganze Zahlen
    t = re.sub(r"\b\d{1,3}(?:\.\d{3})*,\d+\b", lambda m: _dec(m[0]), t)
    def integer(m):
        if len(m[0]) > 1 and m[0].startswith("0") and m[0].isdigit():  # Telefonnummern: ziffernweise
            return " ".join(cardinal(int(c), eins=True) for c in m[0])
        n = _to_int(m[0])
        if "." not in m[0] and 1100 <= n <= 1999:
            return year(n)
        return cardinal(n, eins=True)
    t = re.sub(rf"\b(?:{_NUM})\b", integer, t)

    # Sonderzeichen
    t = re.sub(r"\s[–—]\s", ", ", t)
    t = t.replace("…", ".").replace("×", " mal ").replace("=", " gleich ")
    t = t.replace("$", " Dollar ").replace("&", " und ").replace("§", " Paragraph ").replace("+", " plus ")
    t = re.sub(r"\bund/oder\b", "und oder", t)
    t = re.sub(r"(?<=\w)/(?=\w)", " ", t)

    for pat, rep in _LEXICON:
        t = pat.sub(rep, t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    return re.sub(r"[ \t]{2,}", " ", t).strip()
