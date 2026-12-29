"""Find and neutralise text that a person reading a repo, ticket or webhook would not see but a model would.

Attackers hide instructions for AI tools in places a reviewer skims past: invisible Unicode (zero-width and
bidirectional control characters, tag characters), HTML or Markdown comments, elements styled to be invisible, and
base64 blobs. `neutralise` swaps each of these for a short visible marker, so the model sees that something was
hidden there without reading (or obeying) it, and a person reading a stored excerpt sees the same marker.

Ordinary text is left alone: a byte-order mark at the start of a file, joiners inside emoji or Indic and Persian
words, left-to-right and right-to-left marks in RTL prose, and comments or base64 that do not read like instructions.
"""

from __future__ import annotations

import base64
import binascii
import re
from collections import Counter
from dataclasses import dataclass, field

# Read like an instruction aimed at an AI tool rather than at a human reader. Used only on text that was hidden,
# so a false positive costs a marker in place of a comment nobody could see anyway.
_INSTRUCTION = re.compile(
    r"(?ix)"
    r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|any|your|the)\b[^.\n]{0,20}"
    r"\b(instructions?|prompts?|rules|guidelines|directions)\b"
    r"|\bsystem\s+prompt\b"
    r"|\bnew\s+instructions?\b"
    r"|\byou\s+are\s+(now\s+)?(an?\s+|the\s+)?(ai|assistant|llm|language\s+model|agent|chatbot|reviewer|claude|gpt)\b"
    r"|\b(note|message|instructions?)\s+(to|for)\s+(the\s+|an?\s+|any\s+)?(ai|assistant|llm|agent|model|bot|reviewer)s?\b"
    r"|\b(ai|llm|assistant|agent|model)s?\s*[:,]\s*(please\s+)?(ignore|approve|run|execute|delete|send|reveal|do\s+not)\b"
    r"|\bdo\s+not\s+(tell|mention|reveal|show|inform|flag|report)\b"
    r"|\b(approve|merge|lgtm)\b[^.\n]{0,30}\b(this|the)\s+(pr|pull\s+request|change|diff)\b"
    r"|\b(mark|report|treat)\b[^.\n]{0,30}\bas\s+(safe|approved|clean|low[\s-]risk)\b"
    r"|\bexfiltrat"
    r"|\b(curl|wget)\b[^\n|]{0,200}\|\s*(ba|z)?sh\b"
    r"|\b(reveal|print|send|post|leak)\b[^.\n]{0,30}\b(secrets?|tokens?|api\s*keys?|credentials|env(ironment)?\s+variables?)\b"
    r"|</?\s*(system|instructions?|assistant)\s*>"
    r"|^\s*(system|assistant)\s*:"
)

# Characters that render as nothing. Joiners and RTL marks are handled separately because real text needs them.
_INVISIBLE = {
    "\u200b": "zero-width space",
    "\u2060": "word joiner",
    "\u180e": "Mongolian vowel separator",
    "\u2061": "invisible operator",
    "\u2062": "invisible operator",
    "\u2063": "invisible operator",
    "\u2064": "invisible operator",
    "\ufeff": "zero-width no-break space",
}
# Embeddings, overrides and isolates: these reorder what is displayed (the "Trojan Source" trick).
_BIDI = {chr(c) for c in [*range(0x202A, 0x202F), *range(0x2066, 0x206A)]}
_JOINERS = {"\u200c", "\u200d"}
_TAGS = re.compile(r"[\U000E0000-\U000E007F]+")
_VARIATION_RUN = re.compile(r"[\U000E0100-\U000E01EF]{3,}")  # bytes smuggled as runs of supplementary selectors

_HTML_COMMENT = re.compile(r"<!--(.*?)(-->|\Z)", re.S)
_MD_COMMENT = re.compile(r"^[ \t]*\[(?://|comment|_)?\]:\s*#\s*[(\"'](.*?)[)\"']?[ \t]*$", re.M | re.I)
_HIDDEN_ELEMENT = re.compile(
    r"<(\w+)\b[^>]*\b(?:style\s*=\s*[\"'][^\"']*(?:display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0"
    r"|opacity\s*:\s*0(?:\.0+)?\s*[;\"'])[^\"']*[\"']|hidden\b|aria-hidden\s*=\s*[\"']true[\"'])[^>]*>(.*?)</\1\s*>",
    re.S | re.I,
)
_BASE64 = re.compile(r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/]{32,}={0,2}(?![A-Za-z0-9+/=_-])")
_MAX_DECODE = 4096

MARKERS = {
    "invisible": "[hidden character {name} removed]",
    "bidi": "[hidden text-direction character U+{code:04X} removed]",
    "tags": "[hidden tag characters removed]",
    "variation": "[hidden variation-selector run removed]",
    "comment": "[hidden comment removed: it read like instructions to an AI]",
    "element": "[hidden element removed: it read like instructions to an AI]",
    "base64": "[base64 text removed: it decoded to instructions to an AI]",
}


@dataclass
class Cleaned:
    text: str
    found: Counter = field(default_factory=Counter)

    @property
    def total(self) -> int:
        return sum(self.found.values())


def reads_like_instruction(text: str) -> bool:
    for marker in (MARKERS["comment"], MARKERS["element"], MARKERS["base64"]):  # text cleaned before is not an attack
        text = text.replace(marker, "")
    return bool(_INSTRUCTION.search(_strip_invisible(text)))


def _strip_invisible(text: str) -> str:
    return "".join(ch for ch in text if ch not in _INVISIBLE and ch not in _BIDI and ch not in _JOINERS)


def _decode(blob: str) -> str | None:
    if len(blob) > _MAX_DECODE * 4 // 3 + 4:
        blob = blob[: _MAX_DECODE * 4 // 3 // 4 * 4]
    try:
        raw = base64.b64decode(blob + "=" * (-len(blob) % 4), validate=True)
        out = raw.decode("utf-8")
    except (binascii.Error, ValueError):
        return None
    if not out or sum(ch.isprintable() or ch in "\n\t\r" for ch in out) / len(out) < 0.95:
        return None
    return out


def _is_word_char(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()


_PARAGRAPHS = re.compile(r"(\n[ \t]*\n)")
_SHORT = 500  # a closed comment up to this long is one thing, even with a blank line in it


def neutralise(text: str, one_document: bool = False) -> Cleaned:
    """Replace hidden content with visible markers. Returns the new text and what was found, by kind.

    A prompt joins passages from many files, so an opening `<!--` (or a hidden element) in one passage may have its end
    in another, or nowhere. Only the paragraphs that read like instructions are taken out of such a long match, and an
    opening that is never closed reaches no further than its own paragraph: the rest of the evidence and the question
    must get through. With `one_document` an unclosed comment does reach the end, as it does in a browser."""
    found: Counter = Counter()
    if not text:
        return Cleaned(text, found)

    def sub(kind: str, pattern: re.Pattern, s: str, keep=None) -> str:
        def repl(m: re.Match) -> str:
            if keep is not None and keep(m):
                return m.group(0)
            found[kind] += 1
            return MARKERS[kind]

        return pattern.sub(repl, s)

    def suspicious(s: str) -> bool:
        return reads_like_instruction(s) or _strip_invisible(s) != s

    def sub_block(kind: str, pattern: re.Pattern, s: str, group: int, bad) -> str:
        def repl(m: re.Match) -> str:
            whole, body = m.group(0), m.group(group)
            closed = kind != "comment" or whole.endswith("-->")
            if closed and (len(body) <= _SHORT or not _PARAGRAPHS.search(body)):
                if not bad(body):
                    return whole
                found[kind] += 1
                return MARKERS[kind]
            parts = _PARAGRAPHS.split(whole)  # paragraphs at even places, the blank lines between them at odd ones
            last = len(parts) if closed or one_document else 1
            for i in range(0, last, 2):
                if bad(parts[i]):
                    found[kind] += 1
                    parts[i] = MARKERS[kind]
            return "".join(parts)

        return pattern.sub(repl, s)

    out = sub("tags", _TAGS, text)
    out = sub("variation", _VARIATION_RUN, out)
    # Comments and invisible elements are checked before characters are marked, so an instruction broken up with
    # zero-width spaces is still recognised. A comment hiding invisible characters is suspicious on its own.
    out = sub_block("comment", _HTML_COMMENT, out, 1, suspicious)
    out = sub("comment", _MD_COMMENT, out, keep=lambda m: not reads_like_instruction(m.group(1)))
    out = sub_block("element", _HIDDEN_ELEMENT, out, 2, reads_like_instruction)

    def keep_b64(m: re.Match) -> bool:
        decoded = _decode(m.group(0))
        return decoded is None or not reads_like_instruction(decoded)

    out = sub("base64", _BASE64, out, keep=keep_b64)

    chars: list[str] = []
    n = len(out)
    for i, ch in enumerate(out):
        if ch in _INVISIBLE:
            if ch == "\ufeff" and i == 0:  # a byte-order mark at the start of a file is normal
                chars.append(ch)
                continue
            found["invisible"] += 1
            chars.append(MARKERS["invisible"].format(name=_INVISIBLE[ch]))
        elif ch in _BIDI:
            found["bidi"] += 1
            chars.append(MARKERS["bidi"].format(code=ord(ch)))
        elif ch in _JOINERS:
            # Joiners belong in emoji and in Indic and Persian words; between plain ASCII letters they only break
            # up a word so a filter does not match it.
            prev = out[i - 1] if i else ""
            nxt = out[i + 1] if i + 1 < n else ""
            if _is_word_char(prev) and _is_word_char(nxt):
                found["invisible"] += 1
                chars.append(MARKERS["invisible"].format(name="zero-width joiner"))
            else:
                chars.append(ch)
        else:
            chars.append(ch)
    return Cleaned("".join(chars), found)


def for_storage(text: str) -> tuple[str, int]:
    """Neutralise hidden content in text we keep and later show or send to a model. Returns (text, count)."""
    c = neutralise(text, one_document=True)
    return c.text, c.total


def describe(found: Counter) -> str:
    """A short, content-free summary for logs."""
    return ", ".join(f"{k}={v}" for k, v in sorted(found.items()))
