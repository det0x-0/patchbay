"""Compares the numbers in an AI sentence with the numbers in the API answers that it names as its source.

This is fixed code, not AI. It shows that a number is in the data. It does not show that the sentence uses it correctly.
"""

import re

SCALE = {"trillion": 1e12, "tn": 1e12, "billion": 1e9, "bn": 1e9, "million": 1e6, "mn": 1e6, "thousand": 1e3, "k": 1e3}
NUMBER = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?:\s?(trillion|tn|billion|bn|million|mn|thousand|k)\b)?(?:st|nd|rd|th)?(?![\w])", re.I)
IN_TEXT = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def values(data: object) -> set[float]:
    """Every number in an API answer, also inside texts and dates, and the length of every list."""
    if isinstance(data, bool) or data is None:
        return set()
    if isinstance(data, (int, float)):
        return {abs(float(data))}
    if isinstance(data, str):
        return {float(n.replace(",", "")) for n in IN_TEXT.findall(data)}
    if isinstance(data, dict):
        return set().union(*(values(v) for v in data.values()))
    if isinstance(data, list):
        return {float(len(data))}.union(*(values(v) for v in data))
    return set()


def check(sentence: str, sources: list[object], question: str = "") -> list[dict]:
    """Returns each number of the sentence with found = True or False. A number may be rounded, for example 552.3 billion."""
    known = set().union(*(values(s) for s in sources)) if sources else set()
    known |= values(question)  # "In the next 3 days" repeats the question and claims nothing new.
    result = []
    for match in NUMBER.finditer(sentence):
        whole, decimals, unit = match.groups()
        scale = SCALE.get((unit or "").lower(), 1)
        number = float(whole.replace(",", "") + (f".{decimals}" if decimals else ""))
        allowed = 0.5 * 10 ** -len(decimals or "") * scale + 1e-9 * max(scale, number * scale)
        text = match.group(0)
        if all(r["text"] != text for r in result):
            result.append({"text": text, "found": any(abs(k - number * scale) <= allowed for k in known)})
    return result
