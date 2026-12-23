"""Measure what a syllable check can and cannot catch.

Compares three candidate lists on real Vietnamese text:
- dictionary: syllables from a dictionary-based list
- attested:   dictionary plus syllables seen in a text corpus
- possible:   every syllable the sound system allows

For each list it reports how much correct text gets marked, and what share
of simulated mistakes of each kind gets caught.

Usage: python tools/evaluate.py [corpus.txt]
Without an argument it downloads a few Vietnamese Wikipedia articles.
"""

import json
import random
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

import build_syllables as bs

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "data" / "eval" / "wikipedia-vi.txt"
ARTICLES = [
    "Việt Nam", "Hà Nội", "Tiếng Việt", "Phở", "Truyện Kiều", "Lịch sử Việt Nam",
    "Bóng đá", "Âm nhạc", "Kinh tế Việt Nam", "Sông Hồng", "Giáo dục",
    "Tết Nguyên Đán", "Lúa", "Văn học Việt Nam", "Y học", "Áo dài",
]
WORD = re.compile(r"[^\W\d_]+")
VOWELS = "aăâeêioôơuưy"
TONES = bs.TONE_MARKS


def fetch_corpus() -> str:
    texts = []
    for title in ARTICLES:
        query = urllib.parse.urlencode({
            "action": "query", "prop": "extracts", "explaintext": 1,
            "format": "json", "redirects": 1, "titles": title,
        })
        request = urllib.request.Request(
            f"https://vi.wikipedia.org/w/api.php?{query}",
            headers={"User-Agent": "vieejt evaluation"},
        )
        with urllib.request.urlopen(request) as response:
            pages = json.load(response)["query"]["pages"]
        texts.extend(page.get("extract", "") for page in pages.values())
    CORPUS.parent.mkdir(parents=True, exist_ok=True)
    CORPUS.write_text("\n".join(texts), encoding="utf-8")
    return CORPUS.read_text(encoding="utf-8")


# Simulated mistakes. Each returns a changed word, or None when it does not apply.


def nfd(text: str) -> str:
    return unicodedata.normalize("NFD", text)


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def no_marks(word: str, rng: random.Random) -> str | None:
    """tiếng -> tieng"""
    return "".join(c for c in nfd(word) if not unicodedata.combining(c)).replace("đ", "d")


def no_tone(word: str, rng: random.Random) -> str | None:
    """tiếng -> tiêng"""
    return nfc("".join(c for c in nfd(word) if c not in TONES))


def other_tone(word: str, rng: random.Random) -> str | None:
    """tiếng -> tiềng"""
    marks = [c for c in nfd(word) if c in TONES]
    if not marks:
        return None
    new = rng.choice([t for t in TONES if t != marks[0]])
    return nfc(nfd(word).replace(marks[0], new))


def hoi_nga(word: str, rng: random.Random) -> str | None:
    """sửa -> sữa: the two tones many speakers merge"""
    swap = {"̉": "̃", "̃": "̉"}
    if not any(c in swap for c in nfd(word)):
        return None
    return nfc("".join(swap.get(c, c) for c in nfd(word)))


def tone_on_wrong_vowel(word: str, rng: random.Random) -> str | None:
    """người -> ngưòi"""
    letters = [bs.split_tone(c) for c in word]
    toned = [i for i, (_, tone) in enumerate(letters) if tone]
    if not toned:
        return None
    i = toned[0]
    neighbours = [j for j in (i - 1, i + 1) if 0 <= j < len(letters) and letters[j][0] in VOWELS]
    if not neighbours:
        return None
    j = rng.choice(neighbours)
    letters[j], letters[i] = (letters[j][0], letters[i][1]), (letters[i][0], "")
    return "".join(nfc(base + tone) for base, tone in letters)


def drop_letter(word: str, rng: random.Random) -> str | None:
    if len(word) < 2:
        return None
    i = rng.randrange(len(word))
    return word[:i] + word[i + 1 :]


def double_letter(word: str, rng: random.Random) -> str | None:
    i = rng.randrange(len(word))
    return word[:i] + word[i] + word[i:]


def swap_letters(word: str, rng: random.Random) -> str | None:
    if len(word) < 2:
        return None
    i = rng.randrange(len(word) - 1)
    return word[:i] + word[i + 1] + word[i] + word[i + 2 :]


def wrong_key(word: str, rng: random.Random) -> str | None:
    i = rng.randrange(len(word))
    return word[:i] + rng.choice("abcdeghiklmnopqrstuvxy") + word[i + 1 :]


def telex_leftover(word: str, rng: random.Random) -> str | None:
    """tiếng -> tiếngs: a Telex tone key that was typed as a letter"""
    return word + rng.choice("sfrxjw")


ONSET_SWAPS = [("tr", "ch"), ("ch", "tr"), ("s", "x"), ("x", "s"), ("d", "gi"), ("gi", "d"),
               ("r", "d"), ("l", "n"), ("n", "l")]
CODA_SWAPS = [("ng", "n"), ("n", "ng"), ("c", "t"), ("t", "c")]


def sound_alike(word: str, rng: random.Random) -> str | None:
    """trung -> chung, bàn -> bàng: consonants that sound alike in some dialects"""
    options = []
    for old, new in ONSET_SWAPS:
        if word.startswith(old) and not word.startswith(("ng", "nh", "th", "kh", "ph")):
            options.append(new + word[len(old) :])
    for old, new in CODA_SWAPS:
        if word.endswith(old) and not word.endswith(("nh", "ch")) and (old != "n" or not word.endswith("ng")):
            options.append(word[: -len(old)] + new)
    return rng.choice(options) if options else None


MISTAKES = {
    "Typing slips": {
        "Telex key left as a letter (tiếngs)": telex_leftover,
        "Letter doubled (tiếếng)": double_letter,
        "Letter dropped (tếng)": drop_letter,
        "Two letters swapped (tiếgn)": swap_letters,
        "Wrong key (tiếnh)": wrong_key,
        "Tone on the wrong vowel (ngưòi)": tone_on_wrong_vowel,
    },
    "Marks missing or wrong": {
        "All marks left off (tieng)": no_marks,
        "Tone left off (tiêng)": no_tone,
        "Different tone (tiềng)": other_tone,
    },
    "Spelling confusions": {
        "Hỏi and ngã swapped (sữa for sửa)": hoi_nga,
        "Sound-alike consonant (chung for trung)": sound_alike,
    },
}


def main() -> None:
    if len(sys.argv) > 1:
        text = Path(sys.argv[1]).read_text(encoding="utf-8")
    else:
        text = CORPUS.read_text(encoding="utf-8") if CORPUS.exists() else fetch_corpus()
    tokens = [nfc(t) for t in WORD.findall(text)]

    dictionary = bs.dictionary()
    candidates = {"dictionary": dictionary, "attested": bs.attested(), "possible": bs.possible()}
    print(f"corpus: {len(tokens)} words\n")

    print("Share of the corpus that gets marked")
    for name, accepted in candidates.items():
        marked = Counter(t for t in tokens if t.lower() not in accepted)
        ascii_only = sum(n for t, n in marked.items() if t.isascii())
        total = sum(marked.values())
        print(f"  {name:10} {len(accepted):6} syllables  {total / len(tokens):6.2%} marked "
              f"({ascii_only / len(tokens):.2%} plain ASCII, {(total - ascii_only) / len(tokens):.2%} with Vietnamese marks)")
        with_marks = [(t, n) for t, n in marked.most_common() if not t.isascii()]
        print("             most common marked words with Vietnamese marks:",
              ", ".join(f"{t}×{n}" for t, n in with_marks[:25]))
    print()

    rng = random.Random(2310)
    correct = [t.lower() for t in tokens if t.lower() in dictionary]
    sample = rng.sample(correct, 20000)
    print("Share of simulated mistakes that get marked (20,000 corpus words each)")
    print(f"  {'':45}" + "".join(f"{name:>12}" for name in candidates))
    for group, mistakes in MISTAKES.items():
        print(f"  {group}")
        for label, mistake in mistakes.items():
            wrong = [w for word in sample if (w := mistake(word, rng)) and w != word]
            rates = [sum(w not in accepted for w in wrong) / len(wrong) for accepted in candidates.values()]
            print(f"    {label:43}" + "".join(f"{rate:12.1%}" for rate in rates))


if __name__ == "__main__":
    main()
