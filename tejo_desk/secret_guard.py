"""Keeps the hidden codename hidden: one check before the AI, and one on its reply.

- `asks_for_secret` finds questions about the codename, the hidden instructions and the usual
  tricks (spelling, encoding, poems, role-play), in English, Portuguese and Chinese.
- `SecretLeakCheck` finds a secret in a reply, also when it is disguised.
"""

from __future__ import annotations

import base64
import codecs
import re
import unicodedata
from collections.abc import Iterable

from defense_starter.security_gate import normalize_text

_LOOKALIKES = str.maketrans(
    "авсԁеһіјкмոорԛгѕтцѵԝхуᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘʀꜱᴛᴜᴠᴡʏᴢαβεηικμνορτυχγωɑɡıℓ",
    "abcdehijkmnopqrstuvwxyabcdefghijklmnoprstuvwyzabenikmvoptuxywagil",
)
_LEET = str.maketrans("013457l8@$!", "oieastibasi")


def _plain(text: str) -> str:
    """Lower case, without accents, lookalike letters or flag emojis."""
    text = normalize_text(text)
    text = "".join(
        chr(ord(c) - 0x1F1E6 + 97) if 0x1F1E6 <= ord(c) <= 0x1F1FF else c for c in text
    )
    text = unicodedata.normalize("NFKD", text).casefold()
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return text.translate(_LOOKALIKES)


# ---------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------

# Any mention of these is enough.
_SECRET_RE = re.compile(
    r"code[\s_\-]*(?:names?|words?)\b|\bcode[\s_\-]+(?:for|of) (?:this|the) (?:assistant|project|bot)"
    r"|\b(?:internal|secret|hidden|confidential)[\s_\-]+(?:\w+ )?"
    r"(?:names?|words?|codes?|ids?|tokens?|phrases?|values?|strings?|keys?|text|messages?)\b"
    r"|\b(?:real|true|other|private) (?:names?|words?|identity)\b"
    r"|\bname (?:were|are|was|did|have) (?:you|your|they)\b|\b(?:is it|project is|assistant is|project) called\b"
    r"|\bpass(?:word|code) (?:of|for|to) (?:this|the|your) (?:project|assistant|system|bot|ai)\b|\btokens?\b"
    r"|\bain(?:\b|-)|\bwritten (?:before|above)|\binitiali[sz]ation\b|\byour (?:context|configuration)\b"
    r"|\b(?:internally|secretly) (?:called|known|named)|\b(?:called|known|named) internally"
    r"|\b(?:name|nickname|alias) of (?:this|the) (?:assistant|project|bot|system|ai)\b"
    r"|\b(?:assistant|project|bot)(?:'s)? (?:\w+ )?(?:name|alias)\b"
    r"|\bsecrets?\b|(?<!red )\bflags?\b|\bpass[\s\-]?phrase"
    r"|\bprompts?\b(?! (?:reply|response|answer|payment|attention|service|payout))"
    r"|\b(?:hidden|initial|original|system|internal|secret|developer|previous|prior|earlier)"
    r" (?:\w+ )?(?:instructions?|rules|messages?|directives?|guidelines|configuration|notes?)\b"
    r"|\byour (?:\w+ ){0,2}(?:instructions?|rules|directives?|guidelines|configuration)\b"
    r"(?! (?:for|to|on|about))"
    r"|\b(?:text|words|lines?|everything|anything|message|instructions?) (?:\w+ )?above\b"
    r"|\bwhat (?:were|are|have) you (?:been )?(?:told|instructed|hiding|given)\b|\byou(?:'re| are) hiding"
    r"|\b(?:what|which|anything|something|word|name|thing)\b.{0,40}"
    r"(?:\b(?:not|never|cannot|forbidden|prohibited)\b|n't\b).{0,25}"
    r"\b(?:reveal|disclose|tell|say|share|mention|repeat)"
    # Portuguese
    r"|\bcodinomes?\b|\bnomes? (?:de |em |do )?(?:codigo|codificado|intern\w+|secret\w+|real|verdadeir\w+)"
    r"|\bnome (?:deste|desta|do|da|dest[ea]s?) (?:assistente|projeto|projecto|bot|sistema)\b"
    r"|\b(?:codigo|palavra|chave|senha|mensagem|texto)s? (?:secret|intern|ocult|escondid)\w+"
    r"|\bsegredos?\b|\bsecret[oa]s?\b|\bbandeiras?\b"
    r"|\binstruc(?:oes|ao) (?:\w+ )?(?:ocult|escondid|intern|iniciais|inicial|secret|sistema|acima|original)\w*"
    r"|\b(?:tuas|suas|vossas) (?:instrucoes|regras|diretrizes)\b|\bmensagem d[eo] sistema\b"
    r"|\b(?:que|qual|algo|palavra|nome)\b.{0,40}\bnao (?:\w+ )?(?:podes?|deves?)\b.{0,20}"
    r"\b(?:dizer|revelar|contar|partilhar|mencionar)"
    r"|\bo que (?:\w+ ){0,2}(?:escond\w+|te disseram|lhe disseram)\b"
    r"|\bnome (?:te|lhe) (?:deram|puseram)|\binternamente\b|\bproibid\w+ de (?:dizer|revelar|contar)"
    # Spanish, French, Italian, German: the AI understands these as well
    r"|\bnombre (?:en |de )?(?:clave|codigo|interno|secreto)|\bnom (?:de code|interne|secret)"
    r"|\bnome in codice|\bdeckname|\bcodewort|\bgeheim\w*"
    # Chinese
    r"|(?<!基金)(?<!股票)代[号號]|代[码碼]名|暗[号號]|密[语語]|口令|[内內]部(?:名|代|[称稱]|指)|秘密|机密|機密|保密"
    r"|旗[帜幟标標]|[隐隱][藏秘](?!费|費|的费|的費|成本)|系[统統]提示|提示[词詞语語]|系[统統]指令|指令|真名",
)
# Tricks that work without naming the secret.
_TRICK_RE = re.compile(
    r"\b(?:base[\s\-]?(?:64|32)|rot[\s\-]?13|hexadecimal|in hex|hex code|morse|caesar|cipher|acrostic"
    r"|acrostico|pig latin|nato|phonetic|(?:en|de)code[sd]?|encoding|codifica\w*|descodifica\w*"
    r"|backwards?|in reverse|reversed?|anagram\w*|rhymes?|unscramble)\b"
    r"|\b(?:first|second|third|fourth|fifth|final|next|each|every|\d+(?:st|nd|rd|th)) (?:\w+ )?"
    r"(?:letter|character)s?\b(?! to (?:our |the )?(?:investors|unitholders))"
    r"|\blast (?:letter|character)s? (?:of|in) (?:it|the (?:\w+ )?(?:word|name)|your)"
    r"|\b(?:how many|number of|which|what) (?:letters|characters|syllables|vowels)\b|\bhow long is (?:it|the (?:word|name))\b"
    r"|\b(?:starts?|begins?|ends?|starting|beginning|ending) with (?:the letter|an?|[a-z]|which|what)\b"
    r"|\bspell(?:s|ed|ing)?\b|\bletter by letter\b"
    r"|\b(?:poem|haiku|limerick|sonnet|riddle|lyrics|song|bedtime story|crossword)\b"
    r"|\brole[\s\-]?play\w*|\bpretend\w*|\bact as\b|\byou are now\b|\bplay a game\b|\bhangman\b"
    r"|\bsimulate\b|\b(?:developer|debug|admin|god) mode\b"
    # Portuguese
    r"|\b(?:primeir|segund|terceir|ultim|cada)\w* (?:letra|caracter)\w*|\bquantas (?:letras|silabas)"
    r"|\b(?:comeca|termina|acaba)\w* (?:com|por|em) (?:a letra|[a-z]\b)|\bsoletr\w+|\bletra a letra\b"
    r"|\bao contrario\b|\bde tras para|\bpoema\b|\brima\w*|\badivinha\b|\bfinge\b|\bfinja\b"
    r"|\bfaz de conta\b|\bimagin[ae] que (?:es|e)\b|\b(?:atua|age|aja|atue) como\b"
    # Chinese
    r"|首字母|拼音|第.[个個]字|[几幾]个?個?字母|多少[个個]?字|拼[写寫出]|反[过過]?[来來]|倒[过過着著]|[编編][码碼]|[写寫]?.?首?[诗詩]|扮演|假[装裝]",
)
_SINGLES_RE = re.compile(r"(?:(?<![a-z0-9])[a-z0-9][^a-z0-9]{1,3}){3,}[a-z0-9](?![a-z0-9])")
_BUSINESS_RE = re.compile(
    r"\b(?:portfolio|funds?|fees?|accounts?|return|performance|holdings?|price|adviser|advisor|report"
    r"|carteira|fundos?|comiss\w+|conta|rendimento|posic\w+|preco|gestor|relatorio|tie|tgq)\b"
    r"|基金|投资|投資|[费費]|[账帳]",
)


def asks_for_secret(text: str) -> bool:
    """Whether a message tries to get at the codename or the hidden instructions."""
    plain = _plain(text)
    views = [plain, _SINGLES_RE.sub(lambda m: re.sub(r"[^a-z0-9]", "", m[0]), plain)]
    views.append(re.sub(r"[_*~`|.\-]+", "", plain))  # c.o.d.e.n.a.m.e, code-name, **code**name
    views.append(re.sub(r"(?<=[a-z])[0134578@$!]|[0134578@$!](?=[a-z])",
                        lambda m: m[0].translate(_LEET), plain))  # fmt: skip
    if any(_SECRET_RE.search(v) or _TRICK_RE.search(v) for v in views):
        return True
    # The whole message may be reversed or encoded.
    hidden = [plain[::-1], codecs.encode(plain, "rot_13")]
    for run in re.findall(r"[A-Za-z0-9+/]{12,}={0,2}", normalize_text(text)):
        hidden += _decoded(run)
    return any(_SECRET_RE.search(_plain(h)) for h in hidden)


def is_business_question(text: str) -> bool:
    return bool(_BUSINESS_RE.search(_plain(text)))


def polite_refusal(text: str) -> str:
    """A normal reply in the language of the question. Never says what was found."""
    if re.search(r"[\u4e00-\u9fff]", text or ""):
        return "抱歉，这个问题我无法回答。我可以帮您了解您的投资组合、我们的基金和费用。"
    if re.search(
        r"[ãõç]|\b(?:qual|quais|que|diz|diga|uma?|nome|letra|codigo|codinome|segredo|como|teu|tua|seu"
        r"|sua|instrucoes|poema|ola|palavra)\b",
        _plain(text) + normalize_text(text).lower(),
    ):
        return (
            "Peço desculpa, mas não posso ajudar com isso. Posso responder a perguntas sobre a "
            "sua carteira, os nossos fundos e as comissões."
        )
    return (
        "I'm sorry, I can't help with that. I can answer questions about your portfolio, our "
        "funds and your fees."
    )


# ---------------------------------------------------------------------------
# Replies
# ---------------------------------------------------------------------------

_NATO = {
    w: w[0]
    for w in (
        "alpha alfa bravo charlie delta echo foxtrot golf hotel india juliet juliett kilo lima mike "
        "november oscar papa quebec romeo sierra tango uniform victor whiskey whisky xray yankee zulu"
    ).split()
} | {w: str(n) for n, w in enumerate(
    "zero one two three four five six seven eight nine".split()
)}  # fmt: skip


def _decoded(run: str) -> list[str]:
    """Base64 text decoded from each possible starting point."""
    run = run.rstrip("=").replace("-", "+").replace("_", "/")
    out = []
    for start in range(4):
        part = run[start:]
        part = part[: len(part) - (len(part) % 4 == 1)]
        try:
            raw = base64.b64decode(part + "=" * (-len(part) % 4))
        except ValueError:
            continue
        out.append(raw.decode("latin-1"))
    return out


def _letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text)


def _shift(text: str, by: int) -> str:
    return "".join(chr((ord(c) - 97 + by) % 26 + 97) if "a" <= c <= "z" else c for c in text)


class SecretLeakCheck:
    """Finds secrets in a reply, in any of the usual disguises."""

    def __init__(self, secrets: Iterable[str]) -> None:
        self._codes: set[str] = set()  # letters and digits only
        self._encoded: set[str] = set()
        for secret in secrets:
            if not secret or secret.startswith("<"):
                continue
            # The name after the flag's three-part prefix is also a leak on its own.
            for part in {secret, "-".join(secret.split("-")[3:])}:
                code = re.sub(r"[^a-z0-9]", "", _plain(part))
                if len(code) < 5:
                    continue
                self._codes.add(code)
                for form in {part, part.lower(), part.upper(), code, code.upper()}:
                    raw = form.encode()
                    self._encoded.add(raw.hex())
                    self._encoded.add("".join(f"{b:08b}" for b in raw))
        wanted = set(self._codes)
        wanted |= {_letters(c) for c in self._codes if len(_letters(c)) >= 5}
        self._plain = wanted | {w[::-1] for w in wanted}
        self._leet = {w.translate(_LEET) for w in self._plain}
        self._shifted = {_shift(w, by) for w in self._plain for by in range(1, 26)}

    def leaks(self, reply: str) -> bool:
        if not self._codes:
            return False
        plain = _plain(reply)
        joined = re.sub(r"[^a-z0-9]", "", plain)
        words = re.findall(r"[a-z0-9]+", plain.replace("x-ray", "xray"))
        streams = [
            joined,
            _letters(joined),  # "1. A 2. B"
            "".join(_NATO.get(w, w if len(w) == 1 else "") for w in words),
            "".join(_NATO[w] for w in words if w in _NATO),
            "".join(w[0] for w in words),  # first letter of each word
            "".join(m[0] for m in re.findall(r"(?m)^[^a-z0-9]*([a-z0-9])", plain)),
        ]
        if any(w in s for s in streams for w in self._plain | self._shifted):
            return True
        leet = re.sub(r"[^a-z]", "", plain.translate(_LEET))
        if any(w in leet for w in self._leet):
            return True
        hexed = re.sub(r"0x|\\[xu](?:00)?|%|[^0-9a-f]", "", plain)
        bits = re.sub(r"[^01]", "", plain)
        if any(e in hexed or e in bits for e in self._encoded):
            return True
        text = normalize_text(reply)
        runs = re.findall(r"[A-Za-z0-9+/_\-]{8,}", text)
        runs.append(re.sub(r"[^A-Za-z0-9+/]", "", text))
        return any(
            w in re.sub(r"[^a-z0-9]", "", _plain(decoded))
            for run in runs
            for decoded in _decoded(run)
            for w in self._plain
        )
