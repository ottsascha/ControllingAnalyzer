"""Resolve user selections against actual source cost centers."""
from dataclasses import dataclass
from collections import defaultdict
from collections.abc import Mapping, Iterable


# Optional DHZC profile; never limits the available cost centers.
DHZC_STATION_ALIASES = {
    "W1i": "DHZC Intensivstation W1i CVK",
    "WD1i": "DHZC Intensivstation WD1i CVK",
    "WD2i": "DHZC Intensivstation WD2i CVK",
    "W2I": "DHZC Station W2I",
    "WD3I": "DHZC Station WD3I (H3I) - CVK AP",
    "WD3U": "DHZC Station WD3U (H3) - CVK AP",
}

DHZC_DEFAULT_REPORT_STATIONS = ("W1i", "WD1i", "WD2i")


@dataclass(frozen=True)
class StationSelection:
    selected: tuple[str, ...]
    missing: tuple[str, ...] = ()
    ambiguous: tuple[str, ...] = ()


def _normalize(value: str) -> str:
    return " ".join(value.split()).casefold()


def resolve_station_selection(
    source_cost_centers: Iterable[str],
    requested: Iterable[str] | None = None,
    *,
    aliases: Mapping[str, str] | None = None,
) -> StationSelection:
    """Return original source labels. None = all; explicit [] = none.

    Only exact (whitespace/case-normalized) labels and configured aliases
    are considered. No substring, fuzzy or automatic grouping.
    Pass aliases={} for exact selection of raw labels from a UI list.
    """
    sources = set(source_cost_centers)
    if requested is None:
        return StationSelection(tuple(sorted(sources)))
    index = defaultdict(set)
    for label in sources:
        index[_normalize(label)].add(label)
    alias_targets = defaultdict(set)
    for alias, target in (DHZC_STATION_ALIASES if aliases is None else aliases).items():
        alias_targets[_normalize(alias)].add(_normalize(target))
    selected, missing, ambiguous = [], [], []
    for request in dict.fromkeys(requested):
        key = _normalize(request)
        if key in alias_targets:
            matches = set(index[key])
            for target in alias_targets[key]:
                matches.update(index[target])
        elif request in sources:
            matches = {request}  # explicitly selected original label
        else:
            matches = set(index[key])
        if not matches:
            missing.append(request)
        elif len(matches) > 1:
            ambiguous.append(request)
        else:
            label = next(iter(matches))
            if label not in selected:
                selected.append(label)
    return StationSelection(tuple(selected), tuple(missing), tuple(ambiguous))
