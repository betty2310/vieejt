"""How well would a small neural network do the same job as the syllable list?

Trains small networks to answer "is this string a Vietnamese syllable?" and
counts their mistakes. The list answers that question exactly, so every
error below is one the network adds. Needs scikit-learn.

Every valid syllable is in the training set, because the set is closed: the
best the network can do is memorise it. Invalid strings are simulated typos;
a fifth of them are held out for the test.
"""

import random
import warnings

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.neural_network import MLPClassifier

import build_syllables as bs
from evaluate import MISTAKES

MAX_LENGTH = 9  # the longest syllable has 7 letters


def typos(accepted: list[str], rng: random.Random) -> list[str]:
    mistakes = [m for group in MISTAKES.values() for m in group.values()]
    wrong = set()
    for word in accepted:
        for mistake in mistakes:
            for _ in range(3):
                typo = mistake(word, rng)
                if typo:
                    wrong.add(typo)
    return sorted(wrong - set(accepted))


def encode(words: list[str], alphabet: dict[str, int]) -> csr_matrix:
    """One-hot letter per position; unknown letters share one slot."""
    width = len(alphabet) + 1
    rows, columns = [], []
    for row, word in enumerate(words):
        for position, letter in enumerate(word[:MAX_LENGTH]):
            rows.append(row)
            columns.append(position * width + alphabet.get(letter, len(alphabet)))
    data = np.ones(len(rows), dtype=np.float32)
    return csr_matrix((data, (rows, columns)), shape=(len(words), MAX_LENGTH * width))


def quantise(model: MLPClassifier, levels: int) -> None:
    """Round every weight to one of `levels` evenly spaced values per layer."""
    for arrays in (model.coefs_, model.intercepts_):
        for array in arrays:
            step = 2 * np.abs(array).max() / (levels - 1)
            array[:] = np.round(array / step) * step


def main() -> None:
    rng = random.Random(2310)
    accepted = sorted(bs.attested())
    wrong = typos(accepted, rng)
    rng.shuffle(wrong)
    held_out = len(wrong) // 5
    test_wrong, train_wrong = wrong[:held_out], wrong[held_out:]
    alphabet = {letter: i for i, letter in enumerate(sorted({c for w in accepted for c in w}))}

    train_x = encode(accepted + train_wrong, alphabet)
    train_y = np.array([1] * len(accepted) + [0] * len(train_wrong))
    valid_x, test_x = encode(accepted, alphabet), encode(test_wrong, alphabet)
    print(f"{len(accepted)} valid syllables, {len(train_wrong)} typos to train on, {len(test_wrong)} held out\n")
    print(f"{'hidden units':>12} {'weights':>8}   {'valid syllables marked wrong':>30}   {'held-out typos missed':>22}")

    for hidden in (16, 64, 256):
        model = MLPClassifier(hidden_layer_sizes=(hidden,), max_iter=80, random_state=0)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model.fit(train_x, train_y)
        weights = sum(a.size for a in model.coefs_ + model.intercepts_)
        for label, levels in (("", None), (" (5-bit)", 32)):
            if levels:
                quantise(model, levels)
            false_alarms = int((model.predict(valid_x) == 0).sum())
            missed = int((model.predict(test_x) == 1).sum())
            print(f"{str(hidden) + label:>12} {weights:8}   "
                  f"{false_alarms:6} of {len(accepted)} ({false_alarms / len(accepted):6.2%})          "
                  f"{missed:6} of {len(test_wrong)} ({missed / len(test_wrong):6.2%})")


if __name__ == "__main__":
    main()
