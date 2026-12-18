import csv
import hashlib
import io
import json
import zipfile
from datetime import date, timedelta

from django.conf import settings
from django.utils import timezone

from .form_definition import FIELDS, SECTIONS, value_of
from .models import AuditEvent, DayEntry
from .services import verify_chain

WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def _build_meta():
    meta = {}
    for section in SECTIONS:
        for item in section.items:
            for f in item.fields:
                parts = [item.label] + ([f.label] if f.label and f.label != item.label else [])
                label = " – ".join(parts)
                meta[f.id] = (label, item.numbers)
    return meta


FIELD_META = _build_meta()


def field_label(field_id):
    """German label (with criteria numbers) for a field id or a row id like 'x[uid]'."""
    base, _, rest = field_id.partition("[")
    label, numbers = FIELD_META.get(base, (field_id, ""))
    if numbers:
        label = f"{label} ({numbers})"
    return label + (" [Zeile]" if rest else "")


def option_label(field, value):
    return dict(field.options).get(value, value)


def display_value(field, value):
    if value in (None, "", []):
        return ""
    if field.widget in ("scale5", "choice"):
        return option_label(field, value)
    if field.widget == "multi":
        return ", ".join(option_label(field, v) for v in value)
    return str(value)


def format_ts(ts):
    return timezone.localtime(ts).strftime("%d.%m.%Y %H:%M:%S")


def audit_value_text(v):
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def parse_range(start, end):
    today = timezone.localdate()
    try:
        d1 = date.fromisoformat(start)
        d2 = date.fromisoformat(end)
    except (TypeError, ValueError):
        d2 = today
        d1 = today - timedelta(days=13)
    if d1 > d2:
        d1, d2 = d2, d1
    return d1, d2


def entries_in(d1, d2):
    return list(DayEntry.objects.filter(date__gte=d1, date__lte=d2).order_by("date"))


def events_in(d1, d2):
    return list(AuditEvent.objects.filter(entry_date__gte=d1, entry_date__lte=d2).order_by("id"))


def day_summary(entry):
    """[(section title, [(label, numbers, [lines])])] for read-only display."""
    data = entry.data if entry else {}
    out = []
    for section in SECTIONS:
        items = []
        for item in section.items:
            if item.retired and not any(data.get(f.id) not in (None, "", []) for f in item.fields):
                continue
            lines = []
            for f in item.fields:
                v = value_of(f, data)
                if f.widget == "rows":
                    for r in v or []:
                        lines.append(" · ".join(
                            f"{c.label or c.id}: {display_value(c, r.get(c.id))}"
                            for c in f.columns if r.get(c.id)))
                    continue
                text = display_value(f, v)
                if text:
                    lines.append(f"{f.label}: {text}" if f.label else text)
            items.append((item.label, item.numbers, lines))
        out.append((section.title, items))
    return out


def export_hash(entries, events):
    payload = json.dumps(
        [[str(e.date), e.data, str(e.done_at)] for e in entries] + [[ev.hash] for ev in events],
        sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()[:12]


# ---------- CSV / XLSX ----------

def _day_table(entries):
    cols = [f for f in FIELDS.values() if f.widget != "rows"]
    header = ["Datum", "Status", "Bestätigt am", "Nachträge"] + [field_label(f.id) for f in cols]
    rows = [[str(e.date), e.status,
             format_ts(e.done_at) if e.done_at else "", ", ".join(e.nachtraege)]
            + [display_value(f, value_of(f, e.data)) for f in cols] for e in entries]
    return header, rows


def _row_table(entries):
    header = ["Datum", "Bereich", "Zeile", "Uhrzeit", "Wo", "Dauer (min)", "Wie gelöst", "Text"]
    rows = []
    for e in entries:
        for fid in ("c_hang", "e_besonderes"):
            for i, r in enumerate(e.data.get(fid, []), 1):
                rows.append([str(e.date), field_label(fid), i, r.get("zeit", ""), r.get("wo", ""),
                             r.get("dauer", ""), display_value(FIELDS[fid].columns[3], r.get("geloest", ""))
                             if fid == "c_hang" else "", r.get("text", "")])
    return header, rows


def _audit_table(events):
    header = ["Zeitpunkt", "Tag", "Feld", "Alt", "Neu", "Art", "Akteur"]
    rows = [[format_ts(ev.ts), str(ev.entry_date), field_label(ev.field_id),
             audit_value_text(ev.old_value), audit_value_text(ev.new_value), ev.kind, ev.actor]
            for ev in events]
    return header, rows


def build_tables(d1, d2):
    entries, events = entries_in(d1, d2), events_in(d1, d2)
    return {"tage": _day_table(entries), "zeilen": _row_table(entries),
            "protokoll": _audit_table(events)}


def build_csv_zip(d1, d2):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, (header, rows) in build_tables(d1, d2).items():
            s = io.StringIO()
            w = csv.writer(s, delimiter=";")
            w.writerow(header)
            w.writerows(rows)
            z.writestr(f"{name}.csv", "\ufeff" + s.getvalue())
    return buf.getvalue()


def build_xlsx(d1, d2):
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    for name, (header, rows) in build_tables(d1, d2).items():
        ws = wb.create_sheet(name.capitalize())
        ws.append(header)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------- JSON backup ----------

def export_all_json():
    return json.dumps({
        "generated": timezone.now().isoformat(),
        "days": [{"date": str(e.date), "status": e.status, "done_at": e.done_at.isoformat() if e.done_at else None,
                  "nachtraege": e.nachtraege, "schema_version": e.schema_version, "data": e.data}
                 for e in DayEntry.objects.order_by("date")],
        "audit": [{"id": ev.id, "ts": ev.ts.isoformat(), "entry_date": str(ev.entry_date),
                   "field_id": ev.field_id, "old": ev.old_value, "new": ev.new_value, "kind": ev.kind,
                   "actor": ev.actor, "prev_hash": ev.prev_hash, "hash": ev.hash}
                  for ev in AuditEvent.objects.order_by("id")],
    }, ensure_ascii=False, indent=1)


# ---------- PDF ----------

def build_pdf(d1, d2):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import Flowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    entries, events = entries_in(d1, d2), events_in(d1, d2)
    ok, count, _bad = verify_chain()
    stamp = timezone.localtime().strftime("%d.%m.%Y %H:%M")
    short = export_hash(entries, events)

    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["Normal"], fontSize=9, leading=11)
    small = ParagraphStyle("s", parent=body, fontSize=7, leading=8, textColor=colors.grey)
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=16)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11, backColor=colors.HexColor("#e8e8e8"),
                        spaceBefore=6, spaceAfter=3, borderPadding=2)

    def P(text, style=body):
        return Paragraph(escape(str(text)), style)

    class Boxes(Flowable):
        """Option line with drawn tick boxes."""
        def __init__(self, options, selected):
            super().__init__()
            self.options, self.selected = options, set(selected)
            self.width = 110 * mm
            self.height = 12

        def wrap(self, aw, ah):
            self.width = aw
            x, lines = 0, 1
            for _, lbl in self.options:
                w = 12 + len(lbl) * 4.6 + 8
                if x + w > aw and x:
                    lines += 1
                    x = 0
                x += w
            self.height = 13 * lines
            return aw, self.height

        def draw(self):
            c = self.canv
            c.setFont("Helvetica", 9)
            x, y = 0, self.height - 11
            for val, lbl in self.options:
                w = 12 + len(lbl) * 4.6 + 8
                if x + w > self.width and x:
                    x, y = 0, y - 13
                c.rect(x, y, 8, 8)
                if val in self.selected:
                    c.line(x + 1, y + 1, x + 7, y + 7)
                    c.line(x + 1, y + 7, x + 7, y + 1)
                c.drawString(x + 12, y, lbl)
                x += w

    def field_flowables(f, v):
        if f.widget in ("scale5", "choice", "multi"):
            sel = v if isinstance(v, list) else ([v] if v else [])
            out = [Boxes(f.options, sel)]
            return ([P(f.label, small)] + out) if f.label else out
        if f.widget == "rows":
            rows = v or []
            if not rows:
                return [P("–", small)]
            hdr = [P(c.label or c.id, small) for c in f.columns]
            t = Table([hdr] + [[P(display_value(c, r.get(c.id))) for c in f.columns] for r in rows],
                      colWidths=None)
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            return [t]
        text = display_value(f, v) or ("0" if f.widget == "counter" else "")
        return [P(f"{f.label}: {text}" if f.label else text)]

    story = []
    story += [P("Pflegetagebuch", h1), Spacer(1, 6)]
    cover = [
        ("Name", settings.PATIENT_NAME), ("Geburtsdatum", settings.PATIENT_DOB),
        ("Versichertennummer", settings.INSURANCE_NUMBER), ("Pflegekasse", settings.INSURER),
        ("Pflegeperson", settings.CAREGIVER_NAME),
        ("Zeitraum", f"{d1.strftime('%d.%m.%Y')} – {d2.strftime('%d.%m.%Y')}"),
        ("Erstellt am", stamp + " Uhr"), ("Tage mit Einträgen", len(entries)),
    ]
    t = Table([[P(k, small), P(v)] for k, v in cover], colWidths=[45 * mm, 120 * mm])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.lightgrey)]))
    story += [t, PageBreak()]

    for e in entries:
        story.append(P(f"{WEEKDAYS[e.date.weekday()]}, {e.date.strftime('%d.%m.%Y')}", h1))
        for section in SECTIONS:
            story.append(P(section.title, h2))
            rows = []
            for item in section.items:
                if item.retired and not any(e.data.get(f.id) not in (None, "", []) for f in item.fields):
                    continue
                cells = []
                for f in item.fields:
                    cells += field_flowables(f, value_of(f, e.data))
                label = [P(item.label)] + ([P(item.numbers, small)] if item.numbers else [])
                rows.append([label, cells])
            if rows:
                tb = Table(rows, colWidths=[62 * mm, 118 * mm])
                tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.lightgrey)]))
                story.append(tb)
        story.append(Spacer(1, 8))
        done = f"Digital geführt, bestätigt am {format_ts(e.done_at)[:-3]} Uhr" if e.done_at else "Nicht bestätigt"
        story.append(KeepTogether([
            P("Nachträge: " + (", ".join(date.fromisoformat(d).strftime("%d.%m.%Y") for d in e.nachtraege) or "–")),
            P(done)]))
        story.append(PageBreak())

    story += [P("Anhang: Änderungsprotokoll", h1),
              P(f"Zeitraum {d1.strftime('%d.%m.%Y')} – {d2.strftime('%d.%m.%Y')}, {len(events)} Ereignisse. "
                f"Prüfung der Hash-Kette (gesamtes Protokoll, {count} Ereignisse): "
                f"{'in Ordnung' if ok else 'FEHLERHAFT'}."), Spacer(1, 6)]
    small_cell = ParagraphStyle("c", parent=body, fontSize=7, leading=8)
    hdr = [P(h, small_cell) for h in ("Zeitpunkt", "Tag", "Feld", "Alt → Neu", "Akteur")]
    data = [hdr] + [[P(format_ts(ev.ts), small_cell), P(ev.entry_date.strftime("%d.%m.%Y"), small_cell),
                     P(field_label(ev.field_id), small_cell),
                     P(f"{audit_value_text(ev.old_value)} → {audit_value_text(ev.new_value)}", small_cell),
                     P(ev.actor, small_cell)] for ev in events]
    at = Table(data, colWidths=[28 * mm, 18 * mm, 55 * mm, 66 * mm, 13 * mm], repeatRows=1)
    at.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(at)

    class Numbered(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                self.setFont("Helvetica", 7)
                self.setFillColor(colors.grey)
                self.drawString(15 * mm, 8 * mm, f"Erstellt {stamp} · Prüfsumme {short}")
                self.drawRightString(A4[0] - 15 * mm, 8 * mm, f"Seite {self._pageNumber} / {total}")
                super().showPage()
            super().save()

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                      topMargin=15 * mm, bottomMargin=16 * mm, title="Pflegetagebuch").build(
        story, canvasmaker=Numbered)
    return buf.getvalue()
