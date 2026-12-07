import re


class ImportValidationError(ValueError):
    """Critical import error: no usable result is returned."""


def parse_cents(value: str) -> int:
    """Exact German money format; never round silently."""
    m = re.fullmatch(r"([+-]?)([0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,([0-9]+))?", value.strip())
    if not m:
        raise ImportValidationError("Ungültiges deutsches Betragsformat.")
    sign, whole, fraction = m.groups()
    fraction = fraction or ""
    if fraction[2:].strip("0"):
        raise ImportValidationError("Betrag besitzt nicht darstellbare Bruchteile eines Cents.")
    cents = int(whole.replace(".", "")) * 100 + int(fraction[:2].ljust(2, "0"))
    return -cents if sign == "-" else cents


def split_position(text: str) -> tuple[str | None, str]:
    match = re.fullmatch(r"([0-9]+)\s*/\s*(\S.*)", text.strip(), re.DOTALL)
    if match:
        return match.group(1), match.group(2).strip()
    return None, text.strip()


def looks_like_sum(value: str) -> bool:
    label = value.strip().casefold().rstrip(":").strip()
    if label in {
        "summe", "gesamt", "gesamtsumme", "zwischensumme",
        "total", "subtotal", "grand total", "ergebnis", "gesamtergebnis",
        "gesamtkosten"
    }:
        return True
    return bool(re.match(r"^(?:summe|zwischen-?summe|gesamtsumme|gesamtergebnis|subtotal|grand total)(?:\s|:)", label))
