"""
Keep every job, degree, project, certificate and other entry when an AI rewrites a resume.

An AI sometimes leaves something out. Its answer is compared with the original resume, and what
is missing is put back with the original text.
"""

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List

Entry = Dict[str, Any]

# The fields that tell one entry from another, the most important one first
NAMES = {
    "education": ("institution", "degree"),
    "experience": ("company", "position"),
    "projects": ("name",),
    "certifications": ("name", "issuer"),
    "others": ("title", "organization"),
}
DATES = ("start_date", "date_obtained", "date", "end_date")


def keep_entries(section: str, original: List[Entry], answer: List[Entry], put_back: List[str]) -> List[Entry]:
    """Return the AI's entries, plus the ones it left out. The names of those are added to put_back."""
    fields = NAMES[section]
    partners = _find_partners(fields, original, answer)
    result = list(answer)
    for number, entry in enumerate(original):
        if number in partners:
            # An empty field was left out too, for example the dates of a job
            rewritten = partners[number]
            rewritten.update({key: value for key, value in entry.items() if value and not rewritten.get(key)})
            continue
        # The old place of an entry is after the one before it
        before = partners.get(number - 1)
        place = next((i + 1 for i, other in enumerate(result) if other is before), 0)
        partners[number] = dict(entry)
        result.insert(place, partners[number])
        name = ", ".join(str(entry[field]) for field in fields if entry.get(field))
        put_back.append(name or f"an entry without a name in {section}")
    return result


def keep_sections(original: Dict[str, Any], answer: Dict[str, Any], put_back: List[str]) -> Dict[str, Any]:
    """Do the same for "Others", where every section has its own list of entries."""
    kept = {}
    for name, items in original.items():
        found = answer.get(name)
        if isinstance(items, list) and all(isinstance(item, dict) for item in items):
            found = [item for item in found if isinstance(item, dict)] if isinstance(found, list) else []
            kept[name] = keep_entries("others", items, found, put_back)
        else:
            kept[name] = found or items
    return {**kept, **{name: items for name, items in answer.items() if name not in original}}


def _find_partners(fields, original: List[Entry], answer: List[Entry]) -> Dict[int, Entry]:
    """Find for each original entry the one that the AI made of it. Each one is used only once."""
    def same_name(entry: Entry, other: Entry) -> bool:
        return _is_same(entry.get(fields[0]), other.get(fields[0]))

    # The AI can also change a name. But an entry that it wrote twice does not stand for another one.
    new_names = [not any(same_name(entry, other) for entry in original) for other in answer]
    pairs = [(same_name(entry, other), _likeness(fields, entry, other), i, j)
             for i, entry in enumerate(original) for j, other in enumerate(answer)
             if (same_name(entry, other) or new_names[j]) and _is_same_year(entry, other)]
    partners: Dict[int, Entry] = {}
    used = set()
    for _, _, i, j in sorted(pairs, key=lambda pair: (not pair[0], -pair[1])):  # The best matches first
        if i not in partners and j not in used:
            partners[i] = answer[j]
            used.add(j)
    return partners


def _plain(value: Any) -> str:
    return " ".join(re.findall(r"\w+", str(value or "").lower()))


def _is_same(name: Any, other: Any) -> bool:
    """Tell whether two names mean the same, such as "Sample Co." and "Sample Co, Inc."."""
    a, b = _plain(name), _plain(other)
    if not a or not b:
        return a == b
    return f" {a} " in f" {b} " or f" {b} " in f" {a} " or SequenceMatcher(None, a, b).ratio() >= 0.8


def _likeness(fields, entry: Entry, other: Entry) -> float:
    return sum(SequenceMatcher(None, _plain(entry.get(field)), _plain(other.get(field))).ratio() for field in fields)


def _is_same_year(entry: Entry, other: Entry) -> bool:
    """Tell two jobs at the same company apart. A missing date does not count as a difference."""
    for field in DATES:
        a, b = (re.search(r"\d{4}", str(item.get(field) or "")) for item in (entry, other))
        if a and b:
            return a[0] == b[0]
    return True
