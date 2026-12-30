# ------------------------------------------------------------------ language: English, or Dutch if that is configured
# All texts in this script and everything it stores are Dutch. T() translates to English only when something is shown.
# That keeps old history readable and lets the language change at any time, even halfway.
LANGS = ("en", "nl")


def unpack(text):
    """Translations and web page are packed in this file. Readable in the source folder: lang/ and web/."""
    return zlib.decompress(base64.b64decode(text)).decode()


EN_RULES = "@@CATALOG@@"


class Said(str):
    """Text that is already in the chosen language."""


class Words:
    """The translation list: whole sentences, and sentences with {} in place of a filled-in value."""
    MONTHS = dict(zip("januari februari maart april mei juni juli augustus september oktober november december jan feb mrt apr jun jul aug sep okt nov dec".split(),
                      "January February March April May June July August September October November December Jan Feb Mar Apr Jun Jul Aug Sep Oct Nov Dec".split()))
    DAYS = dict(zip("maandag dinsdag woensdag donderdag vrijdag zaterdag zondag ma di wo do vr za zo".split(),
                    "Monday Tuesday Wednesday Thursday Friday Saturday Sunday Mon Tue Wed Thu Fri Sat Sun".split()))
    DATE = re.compile(rf"\b(?:({'|'.join(DAYS)}) )?(\d{{1,2}}) ({'|'.join(MONTHS)})\b")
    LONE = re.compile(r"^(maandag|dinsdag|woensdag|donderdag|vrijdag|zaterdag|zondag|ma|di|wo|do|vr|za|zo|januari|februari|maart|april|mei|juni|juli|augustus|september|oktober|november|december)$")

    HEAD = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d |\[\d\d:\d\d:\d\d\] |--- |=== |[✔✘–!↶·] +)")

    LEAD = re.compile(r"(Fout|Mislukt|mislukt|overgeslagen|teruggedraaid|klaar|LET OP|resultaat): (?=.)")

    CUTS = re.compile("   | · |[.;:,] | en | of ")      # every place to cut looks at all that comes after it: a line from a machine with hundreds of them would take seconds

    def __init__(self, text):
        self.exact, self.forms, self.known, self.lines, self.names = {}, [], {}, {}, frozenset()
        for row in text.strip("\n").split("\n"):
            nl, _, en = (x.strip() for x in row.partition("|"))
            if "{}" not in nl:
                self.exact[nl] = en
                if nl[-1:] == "." and nl.count(". ") == 0:
                    self.exact.setdefault(nl[:-1], en.rstrip("."))
                continue
            parts = nl.split("{}")
            words = re.findall(r"[a-zà-ÿ]{2,}", "".join(parts).lower())
            # Few fixed words match almost anything: then the filled-in values may only be short
            self.forms.append((max(parts, key=len), parts, en, sum(map(len, parts)), 9999 if len(words) > 1 or ": " in nl else 3))
        self.forms.sort(key=lambda f: -f[3])
        self.start = {k: [f for f in self.forms if f[1][0][:3] in (k, "") or len(f[1][0]) < 3 and k.startswith(f[1][0])] for k in {f[1][0][:3] for f in self.forms}}
        self.short = [f for f in self.forms if len(f[1][0]) < 3]
        bits = sorted((x for x in self.exact if len(x) > 8 and " " in x), key=len, reverse=True)
        heads = {}              # together per first two letters: otherwise every place in a text is compared with all of them
        for x in bits:
            heads.setdefault(x[:2], []).append(re.escape(x[2:]))
        self.bits = re.compile(r"(?<!\w)(?:" + "|".join(f"{re.escape(k)}(?:{'|'.join(v)})" for k, v in heads.items()) + r")(?!\w)")

    @staticmethod
    def fit(parts, text):
        """The filled-in values, or None if this sentence is another one. One pass: a regular expression with several
        gaps takes forever on a long line, and such a line may come from a machine or a visitor."""
        at, end, got = len(parts[0]), len(text) - len(parts[-1]), []
        if end < at or not text.startswith(parts[0]) or not text.endswith(parts[-1]):
            return None
        for p in parts[1:-1]:
            i = text.find(p, at, end)
            if i < 0:
                return None
            got.append(text[at:i])
            at = i + len(p)
        return [*got, text[at:end]]

    def one(self, text, sure=False):
        """One piece of text without the white space around it; None if there is no translation."""
        if not text or text in self.exact:
            return self.exact.get(text)
        for need, parts_, en, _, most in self.start.get(text[:3], self.short):      # only the sentences that begin like this one
            m = (most > 3 or not sure) and need in text and self.fit(parts_, text)
            if m and all(x.count(" ") < most and not re.match(r"[^(]*\)", x) for x in m):     # a bracket that closes first belongs to another sentence
                got = [self.some(x) for x in m]
                if re.search(r"\{\d\}", en):
                    return re.sub(r"\{(\d)\}", lambda x: got[int(x[1]) - 1], en)
                parts = en.split("{}")
                return "".join(p + (got[i] if i < len(parts) - 1 else "") for i, p in enumerate(parts))
        if text[-1] in ".:;," and len(text) > 1:
            found = self.one(text[:-1], sure)
            if found:
                return found + text[-1]
        low = text[:1].lower() + text[1:]
        if low != text:                                         # same sentence, only starting with a capital
            found = self.one(low, sure)
            if found:
                return found[:1].upper() + found[1:]
        return None

    def some(self, text):
        """Translates a line; if that does not work in one go, then piece by piece."""
        got = self.known.get(text)
        if got is None:         # another thread may empty the memory at any moment
            got = self.known[text] = text if text.strip() in self.names else self.work(text)
        return got

    def keep(self, names):
        """Names of machines: inside a sentence they stay as they are, even if one is called "planning"."""
        names = frozenset(names)
        if names != self.names:
            self.names = names
            self.known.clear()
            self.lines.clear()

    def work(self, text):
        core = text.strip()
        if not core or not re.search(r"[a-zA-Z]{2}", core):
            return text
        at = text.index(core)
        head, lead = self.HEAD.match(core), self.LEAD.match(core)
        out = self.exact.get(core)
        if out is None and lead:
            out = self.exact.get(lead[1], lead[1]) + ": " + self.some(core[lead.end():])
        if out is None:
            out = self.one(core, True)
        if out is None and head:
            out = head[0] + self.some(core[head.end():])
        if out is None and core[-1] == ")" and " (" in core:
            left, _, right = core[:-1].partition(" (")
            out = f"{self.some(left)} ({self.some(right)})"
            out = None if out == core else out
        if out is None and len(self.CUTS.findall(core)) <= 25:         # in pieces: preferably where one of the two halves is a known sentence
            rough = None
            for sep in ("   ", " · ", ". ", "; ", ": ", ", ", " en ", " of "):
                left, found, right = core.partition(sep)
                if not found or not right:
                    continue
                loose = sep in (" en ", " of ")
                new = self.some(left) + {" en ": " and ", " of ": " or "}.get(sep, sep) + self.some(right)
                if self.one(right, True) or not loose and self.one(left, True):
                    out = new
                    break
                if rough is None and new != core and (not loose or core.count(" ") < 5):
                    rough = new
            out = out or self.one(core) or rough
        if out is None:
            out = self.LONE.sub(lambda m: self.DAYS.get(m[1]) or self.MONTHS[m[1]], core)
            out = self.bits.sub(lambda m: self.exact[m[0]], out)
        out = self.DATE.sub(lambda m: (self.DAYS[m[1]] + " " if m[1] else "") + f"{m[2]} {self.MONTHS[m[3]]}", out)
        return text[:at] + out + text[at + len(core):]

    def __call__(self, text):
        got = self.lines.get(text)
        if got is None:
            if len(self.known) + len(self.lines) > 40000:
                self.known.clear()
                self.lines.clear()
            got = self.lines[text] = "\n".join(self.work(x) if x.strip() in self.names else self.some(x) for x in text.split("\n"))      # a text on its own is ours
        return got


class Lang:
    """The chosen language, from the settings. Read again every two seconds at most."""
    now, at, words, fixed = "en", -9.0, None, os.environ.get("PVU_LANG")
    names = frozenset()         # of the machines in this cluster

    @classmethod
    def get(cls):
        if cls.fixed in LANGS:
            return cls.fixed
        if time.monotonic() - cls.at > 2:
            found = "en"
            for f in config_files():
                try:
                    m = re.search(r'^\s*language\s*=\s*["\'](\w+)["\']', re.split(r"^\s*\[", f.read_text(), maxsplit=1, flags=re.M)[0], re.M)
                    found = m[1] if m and m[1] in LANGS else found
                except (OSError, ValueError):
                    pass
            cls.now, cls.at = found, time.monotonic()
        return cls.now


def T(text):
    """A text in the chosen language."""
    if not isinstance(text, str) or isinstance(text, Said) or Lang.get() == "nl":
        return text
    if Lang.words is None:
        Lang.words = Words(unpack(EN_RULES))
    Lang.words.keep(Lang.names)
    if len(text) > 2000:        # a log line by line; an extremely long line is no text of ours
        return "\n".join(x if len(x) > 2000 else T(x) for x in text.split("\n")) if "\n" in text else text
    try:
        return Lang.words(text)
    except RecursionError:
        return text


def T_all(x, skip=()):
    """All texts in an answer; names and other data (skip) stay as they are."""
    if Lang.get() == "nl":
        return x
    if isinstance(x, dict):
        return {k: v if k in skip else T_all(v, skip) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [T_all(v, skip) for v in x]
    return T(x)


def print(*texts, **kw):        # noqa: A001 - everything that reaches the screen goes through T()
    builtins.print(*(T(x) for x in texts), **kw)


