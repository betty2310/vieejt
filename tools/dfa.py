"""Minimal deterministic automaton for a finite word list.

State 0 is the start state. A missing transition means the word is dead:
no accepted word starts with what has been read so far.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Dfa:
    transitions: list[dict[str, int]]  # transitions[state][letter] -> state
    accepting: frozenset[int]

    def run(self, word: str) -> int | None:
        """Return the state after reading word, or None if it died."""
        state = 0
        for letter in word:
            state = self.transitions[state].get(letter)
            if state is None:
                return None
        return state

    def accepts(self, word: str) -> bool:
        return self.run(word) in self.accepting

    @property
    def edge_count(self) -> int:
        return sum(len(t) for t in self.transitions)


def build(words: set[str]) -> Dfa:
    # Build a trie, then merge nodes that accept the same set of suffixes.
    children: list[dict[str, int]] = [{}]
    final: list[bool] = [False]
    # Sorted, so state numbers and the built font are the same on every run.
    for word in sorted(words):
        node = 0
        for letter in word:
            if letter not in children[node]:
                children[node][letter] = len(children)
                children.append({})
                final.append(False)
            node = children[node][letter]
        final[node] = True

    # A trie node has a higher index than its parent, so walking the indices
    # backwards visits every child before its parent.
    merged: dict[tuple, int] = {}
    canonical = [0] * len(children)
    for node in range(len(children) - 1, -1, -1):
        signature = (final[node], tuple(sorted((l, canonical[c]) for l, c in children[node].items())))
        canonical[node] = merged.setdefault(signature, node)

    # Renumber the surviving nodes, start state first.
    survivors = sorted(set(canonical))
    number = {node: i for i, node in enumerate(survivors)}
    transitions = [
        {letter: number[canonical[child]] for letter, child in children[node].items()}
        for node in survivors
    ]
    accepting = frozenset(number[node] for node in survivors if final[node])
    assert number[canonical[0]] == 0
    return Dfa(transitions, accepting)
