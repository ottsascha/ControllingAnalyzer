"""Matplotlib renderer for the shared chart model (PDF export)."""
from io import BytesIO
from .report_plan import COLORS, NAVY, MUTED


def chart_image(spec, *, height=4.5, width=12.15, colors=COLORS):
    # Non-interactive backend: no user-visible windows or GUI requirement.
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    from matplotlib.ticker import FuncFormatter
    import math

    def eur(value, _):
        return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").removesuffix(",00")

    fig = Figure(figsize=(width, height), dpi=150, facecolor="white")
    ax = fig.add_subplot(111)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(axis="both", length=0, labelcolor=MUTED, labelsize=10)
    if spec.kind == "bar":
        values = [v / 100 for v in spec.series[0].cents]
        positions = list(range(len(values)))
        bars = ax.barh(positions, values, height=0.66,
                       color=[colors[0] if v >= 0 else colors[4] for v in values])
        ax.set_yticks(positions, spec.categories)
        ax.invert_yaxis()
        ax.axvline(0, color="#A2B0BC", linewidth=0.9)
        ax.grid(axis="x", color="#E5EBEF")
        ax.xaxis.set_major_formatter(FuncFormatter(eur))
        ax.set_xlabel("Nettokosten (EUR)", color=MUTED)
        ax.margins(x=0.18)
        for bar, value in zip(bars, values):
            ax.annotate(eur(value, None), (value, bar.get_y() + bar.get_height() / 2),
                        xytext=(5 if value >= 0 else -5, 0), textcoords="offset points",
                        ha="left" if value >= 0 else "right", va="center", fontsize=9, color=NAVY)
        fig.subplots_adjust(left=0.36, right=0.94, top=0.96, bottom=0.15)
    else:
        for idx, s in enumerate(spec.series):
            values = [math.nan if v is None else v / 100 for v in s.cents]
            ax.plot(range(len(values)), values, linewidth=2.2, marker="o", markersize=5,
                    color=colors[idx % len(colors)], label=s.label)
        ax.set_xticks(range(len(spec.categories)), spec.categories)
        ax.set_ylabel("Nettokosten (EUR)", color=MUTED)
        ax.yaxis.set_major_formatter(FuncFormatter(eur))
        ax.grid(axis="y", color="#E5EBEF")
        ax.axhline(0, color="#A2B0BC", linewidth=0.8)
        if len(spec.series) > 1:
            ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=2, frameon=False, fontsize=9)
        fig.subplots_adjust(left=0.13, right=0.96, top=0.95, bottom=0.27 if len(spec.series) > 1 else 0.13)
    target = BytesIO()
    fig.savefig(target, format="png", dpi=150)
    target.seek(0)
    return target
