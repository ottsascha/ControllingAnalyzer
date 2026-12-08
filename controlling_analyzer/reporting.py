"""Generate local PDF and fully editable PowerPoint standard reports."""
from pathlib import Path
from tempfile import NamedTemporaryFile
from textwrap import wrap
from io import BytesIO

from .report_plan import build_report_pages, period_label, NAVY, MUTED, COLORS, SOURCE, PROFILE_NAMES

W, H = 960, 540  # points; 13 1/3 by 7 1/2 inches
DHZC_ASSETS = Path(__file__).parent / "assets" / "dhzc"
DESIGNS = ("neutral", "dhzc")
DHZC_NAVY = "#002552"


def _design(design):
    if design not in DESIGNS:
        raise ValueError(f"Unbekanntes Berichtsdesign: {design}")
    return design == "dhzc"


def _cover_date(periods):
    return f"{periods[0]} bis {periods[-1]} ({len(periods)} Monate)"


def _atomic_export(path, extension, write):
    path = Path(path).expanduser()
    if path.suffix.lower() != extension:
        raise ValueError(f"Ausgabepfad muss auf {extension} enden.")
    if path.exists():
        raise FileExistsError(f"Ausgabedatei existiert bereits: {path}. Bitte neuen Namen wählen.")
    if not path.parent.is_dir():
        raise ValueError(f"Ausgabeordner existiert nicht: {path.parent}")
    with NamedTemporaryFile(dir=path.parent, suffix=extension, delete=False) as f:
        temp = Path(f.name)
    try:
        write(temp)
        # Exclusive destination; never overwrite an existing report.
        with temp.open("rb") as source, path.open("xb") as destination:
            try:
                import shutil
                shutil.copyfileobj(source, destination)
            except BaseException:
                destination.close()
                path.unlink(missing_ok=True)
                raise
    finally:
        temp.unlink(missing_ok=True)
    return path


def _scope_lines(scope):
    return wrap(scope, 100)[:2]


def export_pdf(report, path, *, profile="detail", design="neutral", options=None):
    from reportlab.pdfgen import canvas
    from reportlab.lib.colors import HexColor
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from matplotlib import get_data_path
    from .charts import chart_image

    font_dir = Path(get_data_path()) / "fonts" / "ttf"
    pdfmetrics.registerFont(TTFont("ReportSans", str(font_dir / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("ReportSansBold", str(font_dir / "DejaVuSans-Bold.ttf")))

    branded = _design(design)
    pages = build_report_pages(report, profile, options=options)
    period = period_label(report.periods)
    page_count = len(pages) + int(branded)
    left = 73.5 if branded else 40
    width = 828 if branded else 880

    def write(temp):
        c = canvas.Canvas(str(temp), pagesize=(W, H))
        c.setTitle(PROFILE_NAMES[profile] if profile == "custom" else "Controlling-Standardbericht")

        def text(value, x, y, size, color=NAVY, bold=False):
            c.setFillColor(HexColor(color))
            font = "ReportSansBold" if bold else "ReportSans"
            max_width = W - x - 40
            width = pdfmetrics.stringWidth(value, font, size)
            if width > max_width:
                size *= max_width / width
            c.setFont(font, size)
            c.drawString(x, y, value)

        if branded:
            c.drawImage(str(DHZC_ASSETS / "cover.png"), 0, 0, W, H)
            text("Controlling", 392, 245, 14, "#FFFFFF")
            text("Controlling-", 392, 185, 32, "#FFFFFF", True)
            text(PROFILE_NAMES[profile], 392, 146, 32, "#FFFFFF", True)
            text(f"{len(report.group.cost_centers)} Kostenstellen", 392, 112, 16, "#FFFFFF")
            text(_cover_date(report.periods), 392, 79, 14, "#FFFFFF")
            c.showPage()
        for n, page in enumerate(pages, 1 + int(branded)):
            if branded:
                c.drawImage(str(DHZC_ASSETS / "body.png"), 0, 0, W, H)
            else:
                c.setFillColor(HexColor(NAVY))
                c.rect(0, H - 12, W, 12, fill=1, stroke=0)
            text(page.title, left, 492 if branded else 481, 28 if branded else 27, DHZC_NAVY if branded else NAVY, bold=True)
            for idx, scope in enumerate(_scope_lines(page.scope)):
                text(scope, left + 1, (463 if branded else 452) - idx * 17, 15, MUTED)
            if not branded:
                c.setStrokeColor(HexColor("#DFE7EC"))
                c.line(40, 416, 920, 416)
            if page.chart:
                top = 432 if branded else 410
                for idx, line in enumerate(page.lines):
                    text(line, left + 1, top - 14 - 16 * idx, 13, bold=True)
                top -= 17 * len(page.lines)
                bottom = 94 if branded else 68
                height = top - bottom
                palette = (DHZC_NAVY, "#EA5451", *COLORS[2:]) if branded else COLORS
                c.drawImage(ImageReader(chart_image(page.chart, height=height / 72, width=width / 72, colors=palette)), left, bottom,
                            width=width, height=height, preserveAspectRatio=True, anchor="c")
            else:
                y = 410 if branded else 390
                if page.metric:
                    text(page.metric, left, y - 10, 38, DHZC_NAVY if branded else COLORS[0], bold=True)
                    y -= 57
                for line in page.lines:
                    status_color = "#25754A" if line.endswith("GRÜN") else "#9A6700" if line.endswith("GELB") else NAVY
                    text(line, left + 2, y, 16, status_color if not line.startswith("    ") else MUTED)
                    y -= 25
            for idx, line in enumerate(wrap(page.note.strip(), 132)[:2]):
                text(line, left + 1, (80 if branded else 56) - idx * 13, 10, MUTED)
            if branded:
                text(period, 161, 21, 9, MUTED)
                text(SOURCE, 510, 21, 9, MUTED)
                c.setFont("ReportSans", 9)
                c.drawRightString(901, 21, f"{n} / {page_count}")
            else:
                c.setStrokeColor(HexColor("#DFE7EC"))
                c.line(40, 28, 920, 28)
                text(period, 41, 13, 9, MUTED)
                text(SOURCE, 490, 13, 9, MUTED)
                c.setFont("ReportSans", 9)
                c.drawRightString(920, 13, f"{n} / {page_count}")
            c.showPage()
        c.save()
    return _atomic_export(path, ".pdf", write)


def export_pptx(report, path, *, profile="detail", design="neutral", options=None):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION, XL_MARKER_STYLE, XL_LABEL_POSITION
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.dml.color import RGBColor
    from pptx.util import Pt
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.oxml.xmlchemy import OxmlElement
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    branded = _design(design)
    pages = build_report_pages(report, profile, options=options)
    period = period_label(report.periods)
    page_count = len(pages) + int(branded)
    left = 73.5 if branded else 40
    width = 828 if branded else 880

    def rgb(value):
        return RGBColor.from_string(value.lstrip("#"))

    def write(temp):
        prs = Presentation(str(DHZC_ASSETS / "template.pptx")) if branded else Presentation()
        prs.slide_width, prs.slide_height = Pt(W), Pt(H)

        def box(slide, value, x, y, w, h, size, color=NAVY, bold=False, align=None):
            shape = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
            tf = shape.text_frame
            tf.clear()
            tf.word_wrap = False
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Pt(0)
            tf.vertical_anchor = MSO_ANCHOR.TOP
            p = tf.paragraphs[0]
            p.text = value
            p.font.name = "Calibri" if branded else "Arial"
            p.font.size = Pt(size)
            p.font.bold = bold
            p.font.color.rgb = rgb(color)
            if align is not None:
                p.alignment = align
            return shape

        def rule(slide, y, color, height):
            r = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(0 if y == 0 else 40), Pt(y),
                                       Pt(W if y == 0 else 880), Pt(height))
            r.fill.solid()
            r.fill.fore_color.rgb = rgb(color)
            r.line.fill.background()
            r.shadow.inherit = False

        if branded:
            cover = prs.slides[0]
            body_layout = prs.slides[1].slide_layout
            # Use the original first slide and the original body layout/master;
            # remove the empty example slide, not its layout.
            slide_id = prs.slides._sldIdLst[1]
            prs.part.drop_rel(slide_id.rId)
            prs.slides._sldIdLst.remove(slide_id)
            def fill_placeholder(ph, value, size, color, bold=False):
                ph.text = value
                for paragraph in ph.text_frame.paragraphs:
                    paragraph.font.name = "Calibri"
                    paragraph.font.size = Pt(size)
                    paragraph.font.bold = bold
                    paragraph.font.color.rgb = rgb(color)
                return ph
            fill_placeholder(cover.placeholders[0], "Controlling-\n" + PROFILE_NAMES[profile], 32, "#FFFFFF", True)
            fill_placeholder(cover.placeholders[1], "Controlling", 14, "#FFFFFF")
            fill_placeholder(cover.placeholders[12], f"{len(report.group.cost_centers)} Kostenstellen", 16, "#FFFFFF")
            date_ph = fill_placeholder(cover.placeholders[10], _cover_date(report.periods), 14, "#FFFFFF")
            date_ph.width = Pt(430)

        for n, page in enumerate(pages, 1 + int(branded)):
            slide = prs.slides.add_slide(body_layout if branded else prs.slide_layouts[6])
            if branded:
                title = fill_placeholder(slide.placeholders[0], page.title, 28, DHZC_NAVY, True)
                title.left, title.top, title.width, title.height = Pt(left), Pt(17), Pt(width), Pt(45)
                title.text_frame.margin_left = Pt(0)
                for ph in list(slide.placeholders):
                    if ph.placeholder_format.idx != 0:
                        el = ph._element
                        el.getparent().remove(el)
            else:
                rule(slide, 0, NAVY, 12)
                box(slide, page.title, 40, 30, 880, 39, 27, bold=True).name = "Title"
            for idx, line in enumerate(_scope_lines(page.scope)):
                box(slide, line, left + 1, (62 if branded else 72) + 17 * idx, width - 2, 19, 15, MUTED).name = "Subtitle"
            if not branded:
                rule(slide, 123, "#DFE7EC", 1)
            if page.chart:
                spec = page.chart
                top = 108 if branded else 132
                for line in page.lines:
                    box(slide, line, left + 1, top, width - 2, 18, 13, bold=True)
                    top += 17
                data = CategoryChartData()
                data.categories = spec.categories
                for s in spec.series:
                    data.add_series(s.label, tuple(None if v is None else v / 100 for v in s.cents), number_format='#,##0.00')
                chart = slide.shapes.add_chart(
                    XL_CHART_TYPE.BAR_CLUSTERED if spec.kind == "bar" else XL_CHART_TYPE.LINE_MARKERS,
                    Pt(left), Pt(top), Pt(width), Pt((446 if branded else 472) - top), data).chart
                chart.has_title = False
                chart.has_legend = len(spec.series) > 1
                if chart.has_legend:
                    chart.legend.position = XL_LEGEND_POSITION.BOTTOM
                    chart.legend.font.size = Pt(10)
                    # In python-pptx this property maps to c:overlay. False
                    # reserves space outside the plot rather than covering ticks.
                    chart.legend.include_in_layout = False
                for axis in (chart.category_axis, chart.value_axis):
                    axis.tick_labels.font.name = "Calibri" if branded else "Arial"
                    axis.tick_labels.font.size = Pt(10)
                    axis.tick_labels.font.color.rgb = rgb(MUTED)
                chart.value_axis.tick_labels.number_format = '#,##0.##;-#,##0.##'
                chart.value_axis.has_title = True
                chart.value_axis.axis_title.text_frame.text = "Nettokosten (EUR)"
                chart.value_axis.axis_title.text_frame.paragraphs[0].font.size = Pt(11)
                chart.value_axis.has_major_gridlines = True
                chart.value_axis.major_gridlines.format.line.color.rgb = rgb("#E5EBEF")
                if spec.kind == "bar":
                    chart.category_axis.reverse_order = True
                    chart.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
                    chart.value_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
                    chart.plots[0].gap_width = 45
                    chart.plots[0].has_data_labels = True
                    labels = chart.plots[0].data_labels
                    labels.position = XL_LABEL_POSITION.OUTSIDE_END
                    labels.font.size = Pt(9)
                    labels.font.color.rgb = rgb(NAVY)
                    labels.number_format = '#,##0.00;-#,##0.00'
                    series = chart.series[0]
                    series.format.fill.solid()
                    series.format.fill.fore_color.rgb = rgb(DHZC_NAVY if branded else COLORS[0])
                    series.invert_if_negative = False
                else:
                    for idx, series in enumerate(chart.series):
                        palette = (DHZC_NAVY, "#EA5451", *COLORS[2:]) if branded else COLORS
                        color = rgb(palette[idx % len(palette)])
                        series.format.line.color.rgb = color
                        series.format.line.width = Pt(2.5)
                        series.marker.style = XL_MARKER_STYLE.CIRCLE
                        series.marker.size = 5
                        series.marker.format.fill.solid()
                        series.marker.format.fill.fore_color.rgb = color
                        series.marker.format.line.color.rgb = color
                    # Explicitly retain gaps rather than drawing a line over absent months.
                    chart_xml = chart._chartSpace.chart
                    blank = chart_xml.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}dispBlanksAs")
                    if blank is None:
                        blank = OxmlElement("c:dispBlanksAs")
                        chart_xml.append(blank)
                    blank.set("val", "gap")
                # The native workbook remains embedded and independently editable.
                workbook = chart.part.chart_workbook
                wb = load_workbook(BytesIO(workbook.xlsx_part.blob))
                ws = wb.active
                ws.cell(1, 1, "Position / Monat")
                ws.column_dimensions["A"].width = 45
                for col in range(2, len(spec.series) + 2):
                    ws.column_dimensions[get_column_letter(col)].width = 36
                ws.cell(len(spec.categories) + 3, 1, SOURCE)
                ws.cell(len(spec.categories) + 4, 1, period)
                # Excel formulas are never created from original label strings.
                for row in ws.iter_rows():
                    for cell in row:
                        if cell.data_type == "f":
                            cell.data_type = "s"
                        if cell.hyperlink is not None:
                            cell.hyperlink = None
                stream = BytesIO()
                wb.save(stream)
                workbook.update_from_xlsx_blob(stream.getvalue())
            else:
                y = 118 if branded else 140
                if page.metric:
                    box(slide, page.metric, left, y, width, 56, 38, DHZC_NAVY if branded else COLORS[0], bold=True)
                    y += 58
                for line in page.lines:
                    status_color = "#25754A" if line.endswith("GRÜN") else "#9A6700" if line.endswith("GELB") else NAVY
                    box(slide, line, left + 2, y, width - 4, 23, 16, status_color)
                    y += 25
            for idx, line in enumerate(wrap(page.note.strip(), 132)[:2]):
                box(slide, line, left + 1, (450 if branded else 474) + 13 * idx, width - 2, 13, 10, MUTED)
            if branded:
                box(slide, period, 161, 508, 345, 14, 9, MUTED)
                box(slide, SOURCE, 510, 508, 345, 14, 9, MUTED)
                box(slide, f"{n} / {page_count}", 853, 508, 48, 14, 9, MUTED, align=PP_ALIGN.RIGHT)
            else:
                rule(slide, 512, "#DFE7EC", 1)
                box(slide, period, 41, 519, 445, 14, 9, MUTED)
                box(slide, SOURCE, 490, 519, 390, 14, 9, MUTED)
                box(slide, f"{n} / {page_count}", 885, 519, 35, 14, 9, MUTED, align=PP_ALIGN.RIGHT)
        prs.save(str(temp))
    return _atomic_export(path, ".pptx", write)
