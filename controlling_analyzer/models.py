from dataclasses import dataclass
from collections import Counter


@dataclass(frozen=True, order=True)
class Period:
    year: int
    month: int

    def __str__(self):
        return f"{self.year:04d}-{self.month:02d}"


@dataclass(frozen=True)
class Booking:
    source_row: int
    cost_center: str
    cost_type: str
    cost_type_1: str
    cost_type_2: str
    original_text: str
    material_number: str | None
    description: str
    document_number: str
    period: Period
    amount_cents: int

    @property
    def item_key(self):
        if self.material_number is not None:
            return ("material", self.material_number)
        return ("text", self.cost_type, self.description)


@dataclass
class ImportResult:
    periods: tuple[Period, ...]
    bookings: list[Booking]
    source_rows: int
    empty_amount_rows: int
    issues: Counter
    source_sheet: str | None = None
    source_cost_centers: tuple[str, ...] = ()
    source_cost_types: tuple[str, ...] = ()
    source_amount_cells: int | None = None
    source_station_period_totals: dict[tuple[str, Period], int] | None = None

    @property
    def total_cents(self):
        return sum(b.amount_cents for b in self.bookings)

    @property
    def totals_by_period(self):
        totals = dict.fromkeys(self.periods, 0)
        for booking in self.bookings:
            totals[booking.period] += booking.amount_cents
        return totals
