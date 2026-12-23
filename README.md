# vieejt

Iosevka Vieejt is a font that marks misspelled Vietnamese words. A word that is not a Vietnamese syllable is drawn in red with a squiggle under it. The check runs inside the font, as OpenType rules, while the text is shaped. The page that uses it needs no JavaScript.

"Vieejt" is what comes out when you type "Việt" with the Telex input method switched off. The font marks its own name.

This is a proof of concept: one weight, tested in Chromium only.

## Try it

The page is live at <https://betty2310.github.io/vieejt/>. Type in the text box.

`web/index.html` is plain HTML with three CSS rules, which load the font and size the text box. It blocks all scripts with a Content-Security-Policy tag, and it explains in Vietnamese how the font works.

To run it locally:

```sh
python3 -m http.server --directory web
```

A workflow copies `web/` to the `gh-pages` branch on every push to `main`, and GitHub Pages serves that branch.

To use the font elsewhere:

```css
@font-face {
  font-family: "Iosevka Vieejt";
  src: url("IosevkaVieejt-Regular.woff2") format("woff2");
}
textarea {
  font-family: "Iosevka Vieejt", monospace;
  font-palette: light; /* or dark */
}
```

`font-feature-settings: "rlig" 0` turns the checking off. `@font-palette-values` with `override-colors` changes the colours: entry 0 is the letter, entry 1 is the squiggle.

## How it works

Written Vietnamese is a sequence of syllables separated by spaces, and the set of syllables is closed: about 7,900 are in use. A finite automaton with 641 states accepts exactly that set. The font runs the automaton on every word.

1. **Forward pass.** One chained substitution lookup replaces each letter with a copy of itself that also records the automaton state after that letter. The rule for a letter reads the state recorded on the letter before it. This works because a lookup walks the text left to right and sees its own earlier substitutions. A letter with no valid transition becomes a "dead" copy, and so does every letter after it.
2. **Backward pass.** One reverse chained substitution lookup walks right to left. The last letter of a word decides: an accepting state means the word is a syllable. Each earlier letter copies the verdict of the letter to its right. Every letter ends as either its normal glyph or its "bad" glyph.
3. **Colour.** A bad glyph is a COLR colour glyph with two layers, a squiggle and the letter, both red.

A word that is still a prefix of some syllable, such as `ngh`, is marked only when a space or punctuation follows it. A word that no syllable can start with, such as `tiengs`, is marked at once. This keeps text from flashing red while it is typed.

Upper and lower case are treated alike. Both tone placements are accepted (`hoà` and `hòa`, `thuỷ` and `thủy`).

The whole thing adds 3,273 glyphs and 643 lookups to the base font. Two of those lookups do the work; the rest are one small helper per state. The WOFF2 file is 55 KB.

## Build

```sh
uv sync
uv run python tools/build_syllables.py   # data/sources/* -> data/syllables.txt
uv run python tools/build_font.py        # -> fonts/*.ttf and web/*.woff2
uv run python tools/check_font.py        # shapes text with HarfBuzz and checks every verdict
```

`tools/check_font.py` shapes every accepted syllable, 20,000 random sentences of real syllables, single-edit typos and random strings, and the same text in decomposed Unicode. It compares what the font marks with the syllable list.

To accept another syllable, add it to `data/extra-syllables.txt` and rebuild.

`fonts/Iosevka-Regular-vi.ttf` is Iosevka 34.9.2 cut down to Latin and Vietnamese. `tools/fetch_base_font.sh` recreates it.

## What it catches and what it cannot

A syllable check finds words that cannot be Vietnamese. It does not know which word was meant, so a mistake that produces another real syllable passes.

`tools/evaluate.py` measures this on 147,000 words of Vietnamese Wikipedia. It applies one kind of mistake to 20,000 correct words and counts how many the list marks.

| Mistake | Marked |
| --- | --- |
| Telex key left as a letter (`tiếngs`) | 100% |
| Letter doubled (`tiếếng`) | 99.9% |
| Two letters swapped (`tiếgn`) | 97% |
| Tone on the wrong vowel (`ngưòi`) | 98% |
| Wrong key (`tiếnh`) | 80% |
| Letter dropped (`tếng`) | 46% |
| Different tone (`tiềng`) | 40% |
| Hỏi and ngã swapped (`sữa` for `sửa`) | 47% |
| All marks left off (`tieng`) | 31% |
| Sound-alike consonant (`chung` for `trung`) | 29% |
| Tone left off (`tiêng`) | 24% |

On the correct text, 2.5% of words are marked. Nearly all are foreign words, names and abbreviations (`email`, `Google`, `km`, `HCM`).

Other limits:

- **Wrong word, right syllable.** `chính tã`, `sinh đẹp` and `toi di an com` pass. Catching these needs the words around them.
- **Foreign words and abbreviations** are always marked.
- **Decomposed Unicode** (a letter followed by combining marks) works in HarfBuzz, which joins the marks before the rules run. Other shaping engines are not tested.
- **An unfinished word at the end of a line** stays unmarked, because the browser shapes each line of a text box on its own.
- **Only HarfBuzz is tested** (Chromium and the HarfBuzz library). Firefox and Android also use HarfBuzz. Safari uses CoreText and Windows apps use DirectWrite; the lookup types are standard, but neither engine has been tried.
- **Iosevka's Vietnamese letter forms are off.** The base font's `locl` feature is removed, because for text tagged `lang="vi"` it splits letters such as `ế` into parts before the spelling rules run.

## Why a list and not a neural network

Geist Mono Highlight compiles a trained network into font rules because syntax highlighting has no closed answer. Vietnamese syllables do: the list is the answer. A network can only approximate it.

`tools/nn_baseline.py` (run it with `uv run --group research`) trains small networks on the same question, "is this string a syllable?", with every valid syllable in the training set.

| Checker | Valid syllables marked wrong | Unseen typos missed |
| --- | --- | --- |
| Syllable list (641 states) | 0 | 0 |
| Network, 13,000 weights | 25% | 3.6% |
| Network, 52,000 weights | 5% | 3.2% |
| Network, 208,000 weights | 0.01% | 3.6% |

The 52,000-weight network is the size of the one in Geist Mono Highlight. That font needs 3,603 lookups and 49,563 glyphs, and weighs 6.6 MB as a TTF. In the same HarfBuzz harness it shapes 1,000 lines in about 3.4 seconds. This font shapes 1,000 lines in about 0.13 seconds.

Plain structural rules (any onset with any rime) are smaller still, 76 states, but accept 18,351 syllables. They miss every hỏi/ngã swap and most wrong tones, because the result is always pronounceable.

A network becomes the right tool for the mistakes the list cannot see: a real syllable in the wrong place. That needs context across words and is the next experiment, not part of this one.

## Data and licences

- `data/sources/luomtv-6653.txt`: syllables from a dictionary, from <https://github.com/vietnameselanguage/syllable>.
- `data/sources/hieuthi-attested-7184.txt` and `hieuthi-possible-17974.txt`: syllables seen in text, and every onset combined with every rime, by Hieu-Thi Luong (<http://hieuthi.com/blog/2017/03/21/all-vietnamese-syllables.html>). The corpus list contains a few common misspellings such as `qúa`; `tools/build_syllables.py` removes those.
- Neither source states a licence. Check before publishing the font.
- Iosevka is under the SIL Open Font License 1.1 (`fonts/LICENSE-Iosevka.md`). The built font is a modified version and stays under the same licence.
