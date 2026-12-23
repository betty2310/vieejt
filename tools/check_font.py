"""Shape text with HarfBuzz and check the font marks exactly the wrong words.

The expected verdicts come straight from the syllable list, not from the
automaton the font was built from.
"""

import random
import re
import sys
import unicodedata
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "fonts" / "IosevkaVieejt-Regular.ttf"
SYLLABLES = ROOT / "data" / "syllables.txt"

WORD = re.compile(r"[^\W\d_]+")


class Shaper:
    def __init__(self, path: Path) -> None:
        self.font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
        self.glyph_names = TTFont(path).getGlyphOrder()

    def shape(self, text: str, features: dict[str, bool] | None = None, language: str = "vi") -> list[tuple[int, str]]:
        """Return (index of the character in text, glyph name) for each glyph."""
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        buffer.language = language  # browsers pass the page's lang; fonts can have rules per language
        hb.shape(self.font, buffer, features or {})
        return [(info.cluster, self.glyph_names[info.codepoint]) for info in buffer.glyph_infos]

    def marked_words(self, text: str) -> list[tuple[str, bool]]:
        """Return each word with whether the font marked it. Fails on a half-marked word."""
        bad_at = {}
        for cluster, name in self.shape(text):
            suffix = name.rpartition(".")[2] if "." in name else ""
            assert not re.fullmatch(r"s\d+|dead", suffix), f"state glyph {name} left in {text!r}"
            bad_at[cluster] = suffix == "bad"
        result = []
        for match in WORD.finditer(text):
            verdicts = {bad_at[i] for i in range(match.start(), match.end()) if i in bad_at}
            assert len(verdicts) == 1, f"word {match.group()!r} is half marked in {text!r}"
            result.append((match.group(), verdicts.pop()))
        return result


def expected(text: str, accepted: set[str], prefixes: set[str]) -> list[tuple[str, bool]]:
    result = []
    for match in WORD.finditer(text):
        word = match.group().lower()
        still_typing = match.end() == len(text)
        wrong = word not in prefixes if still_typing else word not in accepted
        result.append((match.group(), wrong))
    return result


def random_case(word: str, rng: random.Random) -> str:
    style = rng.choice(["lower", "lower", "upper", "title", "mixed"])
    if style == "mixed":
        return "".join(rng.choice([c.lower(), c.upper()]) for c in word)
    return getattr(word, style)()


def mutate(word: str, alphabet: str, rng: random.Random) -> str:
    position = rng.randrange(len(word))
    kind = rng.choice(["drop", "swap", "replace", "insert"])
    if kind == "drop":
        return word[:position] + word[position + 1 :]
    if kind == "swap" and position + 1 < len(word):
        return word[:position] + word[position + 1] + word[position] + word[position + 2 :]
    letter = rng.choice(alphabet)
    if kind == "replace":
        return word[:position] + letter + word[position + 1 :]
    return word[:position] + letter + word[position:]


def main() -> None:
    accepted = set(SYLLABLES.read_text(encoding="utf-8").split())
    prefixes = {word[:n] for word in accepted for n in range(1, len(word) + 1)}
    alphabet = "".join(sorted({c for word in accepted for c in word})) + "fjwzçñü"
    shaper = Shaper(FONT)
    rng = random.Random(2310)
    failures = []

    def check(text: str) -> None:
        got, want = shaper.marked_words(text), expected(text, accepted, prefixes)
        if got != want:
            failures.append((text, [w for w in zip(got, want) if w[0] != w[1]]))

    # Every syllable is left alone, mid-sentence and at the end of the text.
    for word in sorted(accepted):
        check(f"{word} {word.upper()}, {word}")

    # Sentences of real syllables, single-edit typos and random strings.
    syllables = sorted(accepted)
    separators = [" ", " ", " ", ", ", ". ", "-", " 12 ", "\n", "(", "?"]
    for _ in range(20000):
        words = []
        for _ in range(rng.randrange(1, 9)):
            roll = rng.random()
            if roll < 0.4:
                word = rng.choice(syllables)
            elif roll < 0.85:
                word = mutate(rng.choice(syllables), alphabet, rng)
            else:
                word = "".join(rng.choice(alphabet) for _ in range(rng.randrange(1, 8)))
            if word:
                words.append(random_case(word, rng))
        text = "".join(word + rng.choice(separators) for word in words)
        check(text if rng.random() < 0.5 else text.rstrip(" ,.-(?\n12"))

    # Decomposed input (letter + combining marks) ends as the same glyphs
    # as precomposed input.
    for word in syllables + ["tiengs", "nguời", "đựơc"]:
        text = f"{word} {word.upper()} "
        composed = [name for _, name in shaper.shape(text)]
        decomposed = [name for _, name in shaper.shape(unicodedata.normalize("NFD", text))]
        if composed != decomposed:
            failures.append((word, "decomposed input is shaped differently", decomposed))

    # The verdicts do not depend on the language the text is tagged with.
    for word in syllables:
        if any("." in name for _, name in shaper.shape(f"{word} ", language="en")):
            failures.append((word, "marked when the text is tagged as English"))

    # With the feature off the font is plain Iosevka.
    plain = shaper.shape("tiengs viet ", {"rlig": False})
    if any("." in name for _, name in plain):
        failures.append(("rlig off", plain))

    for failure in failures[:20]:
        print("FAIL", failure)
    print(f"{len(failures)} failures")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
