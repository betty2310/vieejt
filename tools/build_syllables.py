"""Build data/syllables.txt, the list of syllables the font accepts.

Accepted = every syllable attested in either source list, plus the
old-style tone placement of each one (hòa next to hoà, thủy next to thuỷ),
because both spellings are in everyday use.
"""

import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "data" / "sources"
DICTIONARY = "luomtv-6653.txt"  # from a dictionary
CORPUS = "hieuthi-attested-7184.txt"  # seen in running text, so it holds some misspellings
POSSIBLE = "hieuthi-possible-17974.txt"  # every onset combined with every rime
EXTRA = ROOT / "data" / "extra-syllables.txt"  # hand-kept additions, mostly place names

# Combining marks for the five written tones.
TONE_MARKS = "̣̀́̃̉"


def load(name: str) -> set[str]:
    text = (SOURCES / name).read_text(encoding="utf-8")
    words = (unicodedata.normalize("NFC", line.strip().lower()) for line in text.splitlines())
    return {w for w in words if w}


def split_tone(ch: str) -> tuple[str, str]:
    """Return (letter without tone mark, tone mark or '')."""
    decomposed = unicodedata.normalize("NFD", ch)
    tone = "".join(m for m in decomposed if m in TONE_MARKS)
    base = "".join(m for m in decomposed if m not in TONE_MARKS)
    return unicodedata.normalize("NFC", base), tone


def old_style(syllable: str) -> str | None:
    """Move the tone of an open oa/oe/uy rime to its first vowel (hoà -> hòa).

    Returns None when the syllable has no such variant. 'qu' is an onset, so
    quý keeps its mark on the y.
    """
    if len(syllable) < 2:
        return None
    first, (last, tone) = syllable[-2], split_tone(syllable[-1])
    if not tone or first + last not in ("oa", "oe", "uy"):
        return None
    if first == "u" and syllable[-3:-2] == "q":
        return None
    moved = unicodedata.normalize("NFC", first + tone)
    return syllable[:-2] + moved + last


def with_old_style(syllables: set[str]) -> set[str]:
    return syllables | {v for s in syllables if (v := old_style(s))}


def tone_on_glide(syllable: str) -> bool:
    """True for qúa and gìa: the u of qu and the i of gi take no tone before a vowel."""
    if len(syllable) < 3 or syllable[0] not in "qg":
        return False
    glide, tone = split_tone(syllable[1])
    follows_vowel = split_tone(syllable[2])[0] in "aăâeêioôơuưy"
    return bool(tone) and follows_vowel and syllable[0] + glide in ("qu", "gi")


def dictionary() -> set[str]:
    return with_old_style(load(DICTIONARY))


def attested() -> set[str]:
    corpus = {s for s in load(CORPUS) if not tone_on_glide(s)}
    extra = {w for line in EXTRA.read_text(encoding="utf-8").splitlines() if (w := line.split("#")[0].strip())}
    return with_old_style(load(DICTIONARY) | corpus | extra)


def possible() -> set[str]:
    """Every syllable the sound system allows, attested or not."""
    return with_old_style(load(POSSIBLE)) | attested()


def main() -> None:
    accepted = sorted(attested())
    (ROOT / "data" / "syllables.txt").write_text("\n".join(accepted) + "\n", encoding="utf-8")
    print(f"{len(accepted)} attested syllables -> data/syllables.txt")
    print(f"{len(possible())} structurally possible syllables")


if __name__ == "__main__":
    main()
