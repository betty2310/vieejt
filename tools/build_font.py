"""Compile the syllable list into OpenType rules and add them to Iosevka.

The font runs a finite automaton over each word while the text is shaped:

1. Forward pass (one chained substitution lookup). Each letter is replaced
   by a copy of itself that also records the automaton state reached after
   reading it. The rule for a letter looks at the state recorded on the
   letter before it. A letter with no valid transition becomes a "dead" copy.
2. Backward pass (one reverse chained substitution lookup). The last letter
   of a word decides: an accepting state means the word is a syllable. The
   verdict then travels right to left, turning every letter back into the
   normal glyph or into its "bad" glyph.
3. A bad glyph is a colour glyph: the letter in red over a red squiggle.

A word that is still a prefix of some syllable is only marked once a space
or punctuation follows it, so it does not flash red while it is being typed.
"""

import unicodedata
from dataclasses import dataclass
from pathlib import Path

from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.otlLib.builder import buildCoverage, buildLookup, buildSingleSubstSubtable
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables as ot

import dfa

ROOT = Path(__file__).resolve().parent.parent
BASE_FONT = ROOT / "fonts" / "Iosevka-Regular-vi.ttf"
SYLLABLES = ROOT / "data" / "syllables.txt"
OUT_TTF = ROOT / "fonts" / "IosevkaVieejt-Regular.ttf"
OUT_WOFF2 = ROOT / "web" / "IosevkaVieejt-Regular.woff2"

FAMILY = "Iosevka Vieejt"
FEATURE = "rlig"  # required ligatures: on by default in every OpenType shaper
SQUIGGLE = "squiggle"

# CPAL entries: 0 colours the letter, 1 colours the squiggle.
PALETTE_LIGHT = [(0.85, 0.11, 0.11, 1.0), (0.85, 0.11, 0.11, 1.0)]
PALETTE_DARK = [(1.0, 0.45, 0.42, 1.0), (1.0, 0.45, 0.42, 1.0)]
USABLE_WITH_LIGHT_BACKGROUND, USABLE_WITH_DARK_BACKGROUND = 1, 2


@dataclass(frozen=True)
class Plan:
    """Names of every glyph the rules read or write."""

    letter_of: dict[str, str]  # base glyph of a letter the automaton knows -> lowercase letter
    word_glyphs: list[str]  # base glyphs of all letters, known or foreign
    state_pairs: list[tuple[str, int]]  # (letter, state) for each reachable pair, grouped by state

    def state(self, glyph: str, state: int) -> str:
        return f"{glyph}.s{state}"

    def dead(self, glyph: str) -> str:
        return f"{glyph}.dead"

    def bad(self, glyph: str) -> str:
        return f"{glyph}.bad"

    def glyphs_of(self, letter: str) -> list[str]:
        return [g for g, l in self.letter_of.items() if l == letter]

    def state_glyphs(self, state: int) -> list[str]:
        return [
            self.state(glyph, s)
            for letter, s in self.state_pairs
            if s == state
            for glyph in self.glyphs_of(letter)
        ]

    def base_of(self, glyph: str) -> str:
        return glyph.rsplit(".", 1)[0]


def make_plan(font: TTFont, automaton: dfa.Dfa) -> Plan:
    alphabet = {letter for edges in automaton.transitions for letter in edges}
    letter_of: dict[str, str] = {}
    word_glyphs: list[str] = []
    for codepoint, glyph in sorted(font.getBestCmap().items()):
        char = chr(codepoint)
        if unicodedata.category(char) not in ("Lu", "Ll") or glyph in word_glyphs:
            continue
        word_glyphs.append(glyph)
        if char.lower() in alphabet:
            letter_of[glyph] = char.lower()
    missing = alphabet - set(letter_of.values())
    assert not missing, f"base font lacks letters: {missing}"

    pairs = {(letter, target) for edges in automaton.transitions for letter, target in edges.items()}
    state_pairs = sorted(pairs, key=lambda pair: (pair[1], pair[0]))
    return Plan(letter_of, word_glyphs, state_pairs)


# Glyphs ----------------------------------------------------------------


def draw_squiggle(font: TTFont, advance: int) -> None:
    """A zigzag under the baseline that joins up across neighbouring letters."""
    centre, amplitude, half_thickness = -228, 30, 19
    quarter = advance / 8
    xs = [0, quarter, 3 * quarter, 5 * quarter, 7 * quarter, advance]
    ys = [centre, centre + amplitude, centre - amplitude, centre + amplitude, centre - amplitude, centre]
    top = [(round(x), y + half_thickness) for x, y in zip(xs, ys)]
    bottom = [(round(x), y - half_thickness) for x, y in zip(xs, ys)]

    pen = TTGlyphPen(None)
    pen.moveTo(top[0])
    for point in top[1:] + bottom[::-1]:
        pen.lineTo(point)
    pen.closePath()
    font["glyf"][SQUIGGLE] = pen.glyph()
    font["hmtx"][SQUIGGLE] = (advance, 0)


def add_composite(font: TTFont, name: str, components: list[str]) -> None:
    glyf, hmtx = font["glyf"], font["hmtx"]
    pen = TTGlyphPen(glyf)
    for component in components:
        pen.addComponent(component, (1, 0, 0, 1, 0, 0))
    glyph = pen.glyph()
    glyf[name] = glyph
    glyph.recalcBounds(glyf)
    advance = hmtx[components[0]][0]
    hmtx[name] = (advance, getattr(glyph, "xMin", 0))


def add_glyphs(font: TTFont, plan: Plan) -> None:
    advance = font["hmtx"][plan.word_glyphs[0]][0]
    draw_squiggle(font, advance)
    # State and dead glyphs never reach the screen: the backward pass
    # replaces every one. They still draw the letter, so a shaper that
    # skipped that pass would show plain text instead of blanks.
    for letter, state in plan.state_pairs:
        for glyph in plan.glyphs_of(letter):
            add_composite(font, plan.state(glyph, state), [glyph])
    for glyph in plan.word_glyphs:
        add_composite(font, plan.dead(glyph), [glyph])
    for glyph in plan.word_glyphs:
        # Without colour support this composite is what shows: the letter
        # with a squiggle in the text colour.
        add_composite(font, plan.bad(glyph), [glyph, SQUIGGLE])
    font.setGlyphOrder(font["glyf"].glyphOrder)


def add_colour(font: TTFont, plan: Plan) -> None:
    layers = {plan.bad(glyph): [(SQUIGGLE, 1), (glyph, 0)] for glyph in plan.word_glyphs}
    font["COLR"] = buildCOLR(layers, version=0, glyphMap=font.getReverseGlyphMap())
    font["CPAL"] = buildCPAL(
        [PALETTE_LIGHT, PALETTE_DARK],
        paletteTypes=[USABLE_WITH_LIGHT_BACKGROUND, USABLE_WITH_DARK_BACKGROUND],
    )


# Rules -----------------------------------------------------------------


def class_def(classes: dict[str, int]) -> ot.ClassDef:
    table = ot.ClassDef()
    table.classDefs = dict(classes)
    return table


def class_rule(backtrack: list[int], lookup_index: int) -> ot.ChainSubClassRule:
    """Rule for one input glyph: when the glyph before it has the given class, apply a lookup."""
    record = ot.SubstLookupRecord()
    record.SequenceIndex = 0
    record.LookupListIndex = lookup_index
    rule = ot.ChainSubClassRule()
    rule.Backtrack, rule.BacktrackGlyphCount = backtrack, len(backtrack)
    rule.Input, rule.InputGlyphCount = [], 1
    rule.LookAhead, rule.LookAheadGlyphCount = [], 0
    rule.SubstLookupRecord, rule.SubstCount = [record], 1
    return rule


def class_subtable(
    glyph_map: dict[str, int],
    input_classes: dict[str, int],
    backtrack_classes: dict[str, int],
    rules: dict[int, list[ot.ChainSubClassRule]],
) -> ot.ChainContextSubst:
    """Chained context subtable, format 2: rules keyed by the class of the input glyph."""
    subtable = ot.ChainContextSubst()
    subtable.Format = 2
    subtable.Coverage = buildCoverage(set(input_classes), glyph_map)
    subtable.InputClassDef = class_def(input_classes)
    subtable.BacktrackClassDef = class_def(backtrack_classes)
    subtable.LookAheadClassDef = class_def({})
    subtable.ChainSubClassSet = []
    for input_class in range(max(rules) + 1):
        if input_class not in rules:
            subtable.ChainSubClassSet.append(None)
            continue
        rule_set = ot.ChainSubClassSet()
        rule_set.ChainSubClassRule = rules[input_class]
        rule_set.ChainSubClassRuleCount = len(rules[input_class])
        subtable.ChainSubClassSet.append(rule_set)
    subtable.ChainSubClassSetCount = len(subtable.ChainSubClassSet)
    return subtable


def reverse_subtable(
    glyph_map: dict[str, int], mapping: dict[str, str], next_glyph: list[str] | None
) -> ot.ReverseChainSingleSubst:
    """Replace glyphs per mapping, optionally only when followed by one of next_glyph."""
    subtable = ot.ReverseChainSingleSubst()
    subtable.Format = 1
    subtable.Coverage = buildCoverage(set(mapping), glyph_map)
    subtable.Substitute = [mapping[glyph] for glyph in subtable.Coverage.glyphs]
    subtable.GlyphCount = len(subtable.Substitute)
    subtable.BacktrackCoverage, subtable.BacktrackGlyphCount = [], 0
    lookahead = [buildCoverage(set(next_glyph), glyph_map)] if next_glyph else []
    subtable.LookAheadCoverage, subtable.LookAheadGlyphCount = lookahead, len(lookahead)
    return subtable


def build_lookups(font: TTFont, plan: Plan, automaton: dfa.Dfa, first_index: int) -> tuple[list[ot.Lookup], list[int]]:
    """Return the new lookups and the indices of the two the feature runs."""
    glyph_map = font.getReverseGlyphMap()
    states = sorted({state for _, state in plan.state_pairs})
    lookups: list[ot.Lookup] = []

    def add(lookup: ot.Lookup) -> int:
        lookups.append(lookup)
        return first_index + len(lookups) - 1

    # One helper lookup per state: "this letter, now in state T".
    to_state = {
        state: add(buildLookup([buildSingleSubstSubtable({
            plan.base_of(glyph): glyph for glyph in plan.state_glyphs(state)
        })]))
        for state in states
    }
    to_dead = add(buildLookup([buildSingleSubstSubtable({g: plan.dead(g) for g in plan.word_glyphs})]))

    all_state_glyphs = [glyph for state in states for glyph in plan.state_glyphs(state)]
    dead_glyphs = [plan.dead(g) for g in plan.word_glyphs]

    # Forward pass. Subtables are tried in order and the first match wins.
    forward: list[ot.ChainContextSubst] = []

    # (a) Inside a word, a defined transition: one subtable per letter keeps
    # every subtable far below the 64 KB offset limit.
    for letter in sorted(set(plan.letter_of.values())):
        sources = [s for s in states if letter in automaton.transitions[s]]
        if not sources:
            continue
        backtrack_classes = {
            glyph: number
            for number, source in enumerate(sources, start=1)
            for glyph in plan.state_glyphs(source)
        }
        rules = [
            class_rule([number], to_state[automaton.transitions[source][letter]])
            for number, source in enumerate(sources, start=1)
        ]
        forward.append(class_subtable(glyph_map, {g: 1 for g in plan.glyphs_of(letter)}, backtrack_classes, {1: rules}))

    # (b) Inside a word, no transition: the word is dead from here on.
    in_word = {glyph: 1 for glyph in all_state_glyphs + dead_glyphs}
    forward.append(class_subtable(glyph_map, {g: 1 for g in plan.word_glyphs}, in_word, {1: [class_rule([1], to_dead)]}))

    # (c) First letter of a word: transition from the start state.
    start_targets = sorted(set(automaton.transitions[0].values()))
    target_class = {target: number for number, target in enumerate(start_targets, start=1)}
    dead_class = len(start_targets) + 1
    start_classes = {
        glyph: target_class.get(automaton.transitions[0].get(plan.letter_of.get(glyph)), dead_class)
        for glyph in plan.word_glyphs
    }
    start_rules = {number: [class_rule([], to_state[target])] for target, number in target_class.items()}
    start_rules[dead_class] = [class_rule([], to_dead)]
    forward.append(class_subtable(glyph_map, start_classes, {}, start_rules))
    forward_index = add(buildLookup(forward))

    # Backward pass. Glyphs to the right are already final when a glyph is visited.
    in_flight = all_state_glyphs + dead_glyphs
    to_plain = {glyph: plan.base_of(glyph) for glyph in in_flight}
    to_bad = {glyph: plan.bad(plan.base_of(glyph)) for glyph in in_flight}
    accepting = {g for state in states if state in automaton.accepting for g in plan.state_glyphs(state)}
    unfinished = [g for g in all_state_glyphs if g not in accepting]
    bad_glyphs = [plan.bad(g) for g in plan.word_glyphs]
    word_related = set(plan.word_glyphs) | set(in_flight) | set(bad_glyphs)
    boundary = [g for g in font.getGlyphOrder() if g not in word_related]

    backward = [
        # Not the last letter: copy the verdict of the letter to the right.
        reverse_subtable(glyph_map, to_bad, bad_glyphs),
        reverse_subtable(glyph_map, to_plain, plan.word_glyphs),
        # Last letter of a word: decide.
        reverse_subtable(glyph_map, {g: to_bad[g] for g in dead_glyphs}, None),
        reverse_subtable(glyph_map, {g: to_plain[g] for g in accepting}, None),
        # A prefix of a syllable is wrong once the word has ended, and is
        # left alone at the end of the text, where it may still be growing.
        reverse_subtable(glyph_map, {g: to_bad[g] for g in unfinished}, boundary),
        reverse_subtable(glyph_map, {g: to_plain[g] for g in unfinished}, None),
    ]
    backward_index = add(buildLookup(backward))
    return lookups, [forward_index, backward_index]


def add_rules(font: TTFont, plan: Plan, automaton: dfa.Dfa) -> None:
    gsub = font["GSUB"].table
    lookups, feature_lookups = build_lookups(font, plan, automaton, len(gsub.LookupList.Lookup))
    gsub.LookupList.Lookup.extend(lookups)
    gsub.LookupList.LookupCount = len(gsub.LookupList.Lookup)

    record = ot.FeatureRecord()
    record.FeatureTag = FEATURE
    record.Feature = ot.Feature()
    record.Feature.FeatureParams = None
    record.Feature.LookupListIndex = feature_lookups
    record.Feature.LookupCount = len(feature_lookups)
    feature_index = len(gsub.FeatureList.FeatureRecord)
    gsub.FeatureList.FeatureRecord.append(record)
    gsub.FeatureList.FeatureCount = feature_index + 1

    # Turn the feature on for every script and language the base font knows.
    for script_record in gsub.ScriptList.ScriptRecord:
        script = script_record.Script
        language_systems = [r.LangSys for r in script.LangSysRecord]
        if script.DefaultLangSys:
            language_systems.append(script.DefaultLangSys)
        for language_system in language_systems:
            language_system.FeatureIndex.append(feature_index)
            language_system.FeatureCount = len(language_system.FeatureIndex)


def rename(font: TTFont) -> None:
    for record in font["name"].names:
        text = record.toUnicode()
        if record.nameID == 6:
            record.string = text.replace("Iosevka", FAMILY.replace(" ", ""))
        elif record.nameID in (1, 3, 4, 16):
            record.string = text.replace("Iosevka", FAMILY)


def main() -> None:
    words = set(SYLLABLES.read_text(encoding="utf-8").split())
    automaton = dfa.build(words)
    font = TTFont(BASE_FONT)
    base_glyph_count = len(font.getGlyphOrder())
    plan = make_plan(font, automaton)

    add_glyphs(font, plan)
    add_rules(font, plan, automaton)
    add_colour(font, plan)
    rename(font)
    font.save(OUT_TTF)

    # Browsers do not need glyph names.
    font = TTFont(OUT_TTF)
    font["post"].formatType = 3
    font.flavor = "woff2"
    font.save(OUT_WOFF2)

    print(f"{len(words)} syllables, {len(automaton.transitions)} states, {automaton.edge_count} transitions")
    print(f"glyphs: {base_glyph_count} -> {len(font.getGlyphOrder())}")
    for path in (OUT_TTF, OUT_WOFF2):
        print(f"{path.relative_to(ROOT)}: {path.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
