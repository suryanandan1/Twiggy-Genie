"""Turning what a person typed into simple tokens (English, Hindi, Hinglish)."""

import re
import unicodedata
from typing import Literal

Language = Literal["en", "hinglish", "hi"]

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
# Words that are clearly Hindi in Latin letters. "do" and "me" are left out:
# they are English words too.
_HINGLISH = frozenset(
    "aap andar aur bhai bhej bhejo chahiye chaiye dijiye haan haanji hai hain hatao hatado hu hoon "
    "hun jaldi kaha kahan kam kar karo kardo karna karke khana kitna kitne ko koi kuch kya mangao "
    "mangwao mangwana mat mein mera mere meri mujhe nahi nahin nhi paisa rupaye sasta teekha theek "
    "thik thoda wala wali yaar".split()
)


def normalize(text: str) -> str:
    """Lower case, plain digits, punctuation as spaces (commas kept as ' , ')."""
    text = unicodedata.normalize("NFKC", text).lower().replace("\u2019", "'")
    text = "".join(str(unicodedata.digit(ch)) if ch.isdigit() else ch for ch in text)
    text = re.sub(r"(?<=\d),(?=\d)", "", text)  # 2,000 -> 2000
    text = re.sub(r"(?<=[^\W\d_])'(?=[^\W\d_])", "", text)  # don't -> dont
    out = []
    for i, ch in enumerate(text):
        decimal_point = ch == "." and text[i - 1 : i].isdigit() and text[i + 1 : i + 2].isdigit()
        if ch == ",":
            out.append(" , ")
        elif ch == "₹":
            out.append(" ₹ ")
        elif ch.isalnum() or unicodedata.category(ch).startswith("M") or decimal_point:
            out.append(ch)
        else:
            out.append(" ")
    return " ".join("".join(out).split())


def tokens(text: str) -> list[str]:
    return [t for t in normalize(text).split() if t != ","]


def numbers(text: str) -> set[float]:
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", normalize(text))}


def detect_language(text: str, previous: Language) -> Language:
    """For the fixed messages only; the model follows the user's language itself.
    A short neutral message ("2", "yes") keeps the conversation's language."""
    if _DEVANAGARI.search(text):
        return "hi"
    words = tokens(text)
    if any(w in _HINGLISH for w in words):
        return "hinglish"
    return "en" if len(words) >= 3 else previous
