"""Starter templates for the document studio.

A template is plain JSON: a page size in millimetres and a list of elements.
Every element has a position and size (mm), a style (font sizes in points), and
a role that decides where its content comes from:

static      the same on every document (logo, institution name, session)
variable    connected to an attribute of the object (name, roll number, photo)
computed    connected to a computed attribute (total, percentage, grade)
repeating   a table whose rows come from a collection (marks, timetable)

The samples below are ordinary templates: once copied into a project they are
edited exactly like an imported or blank one.
"""

import copy

from apps.core.settings_registry import college_name
from apps.schools.models import AcademicYear

INDIGO_900 = "#1e1b4b"
INDIGO_800 = "#312e81"
INDIGO_700 = "#4338ca"
INDIGO_600 = "#4f46e5"
SLATE_500 = "#64748b"
SLATE_900 = "#0f172a"


def text(eid, name, x, y, w, h, value="", role="static", **style):
    el = {"id": eid, "type": "text", "name": name, "x": x, "y": y, "w": w, "h": h, "role": role,
          "text": value, "style": {"fontSize": 9, "color": SLATE_900, "align": "left", "valign": "middle", **style}}
    if role in ("variable", "computed"):
        el["bind"] = None
        el["required"] = True
    return el


def image(eid, name, x, y, w, h, role="static", builtin=None, **style):
    el = {"id": eid, "type": "image", "name": name, "x": x, "y": y, "w": w, "h": h, "role": role,
          "src": {"builtin": builtin} if builtin else {}, "fit": "cover" if role == "variable" else "contain",
          "style": style}
    if role == "variable":
        el["bind"] = None
        el["required"] = True
    return el


def shape(eid, name, x, y, w, h, kind="rect", **style):
    return {"id": eid, "type": "shape", "name": name, "x": x, "y": y, "w": w, "h": h, "role": "static",
            "shape": kind, "locked": False, "style": style}


def pair(prefix, label, x, y, label_w, value_w, h, sample, role="variable", label_style=None, value_style=None,
         static_value=None, required=True):
    """A label and its value, side by side."""
    lab = text(f"{prefix}-label", f"{label} label", x, y, label_w, h, label, **(label_style or {}))
    if static_value is not None:
        val = text(prefix, label, x + label_w, y, value_w, h, static_value, **(value_style or {}))
    else:
        val = text(prefix, label, x + label_w, y, value_w, h, sample, role=role, **(value_style or {}))
        val["required"] = required
    return [lab, val]


# -- back of an ID card ----------------------------------------------------------

BACK_FIELDS = [("address", "Address", "12 Example Road, Your City – 000000"), ("dob", "Date of birth", "12/05/2004"),
               ("phone", "Contact no.", "98290 12345"), ("email", "Email", "aarav@example.edu")]


def _back(width, height, accent, tint):
    """Details, instructions and a return address. Every field is optional, so
    a student without an email still gets a card."""
    landscape = width > height
    lab = {"fontSize": 4.8, "color": SLATE_500, "fontWeight": 600, "uppercase": True, "letterSpacing": 0.3}
    val = {"fontSize": 6, "fontWeight": 600, "color": SLATE_900}
    margin, label_w = (5, 17) if landscape else (4, 14)
    inner = width - 2 * margin
    els = [
        shape("back-band", "Back header band", 0, 0, width, 8, background=accent),
        text("back-title", "Back title", 0, 0, width, 8, "STUDENT DETAILS", fontSize=6, fontWeight=700,
             color="#ffffff", align="center", letterSpacing=1),
    ]
    y = 11 if landscape else 13
    for key, label, sample in BACK_FIELDS:
        h = 8 if key == "address" else (4.6 if landscape else 6)
        top = {"valign": "top", "lineHeight": 1.25} if key == "address" else {}
        els += pair(f"back-{key}", label, margin, y, label_w, inner - label_w, h, sample,
                    label_style={**lab, **top}, value_style={**val, **top}, required=False)
        y += h + (0.6 if landscape else 1.4)
    note_h = 8 if landscape else 18
    els += [
        shape("back-rule", "Divider", margin, y + 0.4, inner, 0.3, background=tint),
        text("back-note", "Instructions", margin, y + 1.6, inner, note_h,
             "This card must be carried on campus and shown on request.\nReport its loss to the institute office at once.",
             fontSize=4.8, color=SLATE_500, valign="top", lineHeight=1.4),
        text("back-return", "Return address", margin, height - (7.6 if landscape else 11), inner, 5 if landscape else 8,
             "If found, please return to: {college}, {address}",
             fontSize=4.6, fontWeight=600, color=SLATE_900, align="center"),
        shape("back-stripe", "Back footer stripe", 0, height - 2.2, width, 2.2, background=accent),
    ]
    return {"background": "#ffffff", "elements": els}


def back_layouts(context=None):
    """Suggested backs for a card that does not have one yet."""
    return _fill({
        "portrait": {"width": 54, "height": 85.6, **_back(54, 85.6, INDIGO_800, "#e0e7ff")},
        "landscape": {"width": 85.6, "height": 54, **_back(85.6, 54, "#115e59", "#ccfbf1")},
    }, context or FALLBACK)


# -- ID card, portrait ---------------------------------------------------------

def _id_portrait():
    lab = {"fontSize": 4.8, "color": SLATE_500, "fontWeight": 600, "uppercase": True, "letterSpacing": 0.3}
    val = {"fontSize": 6.3, "fontWeight": 600, "color": SLATE_900}
    els = [
        shape("band", "Header band", 0, 0, 54, 30, background=f"linear-gradient(135deg, {INDIGO_800} 0%, {INDIGO_600} 100%)"),
        shape("deco1", "Decoration", 34, -12, 32, 32, kind="ellipse", background="rgba(255,255,255,0.09)"),
        shape("deco2", "Decoration", -9, 17, 20, 20, kind="ellipse", background="rgba(255,255,255,0.06)"),
        image("logo", "Institution logo", 4, 4, 9, 9, builtin="crest"),
        text("inst", "Institution name", 15, 3.6, 36, 6, "{college}",
             fontSize=7, fontWeight=700, color="#ffffff", lineHeight=1.1),
        text("place", "Institution address", 15, 9.6, 36, 3.4, "{place}", fontSize=5, color="#e0e7ff"),
        text("chip", "Card title", 15.5, 15, 23, 3.6, "STUDENT ID CARD", fontSize=4.6, fontWeight=700, align="center",
             color=INDIGO_800, background="#fbbf24", borderRadius=1.8, letterSpacing=0.6),
        image("photo", "Student photo", 16, 21, 22, 26.5, role="variable", builtin="avatar",
              borderRadius=2, borderWidth=0.7, borderColor="#ffffff", background="#eef2ff"),
        text("name", "Student name", 3, 49.5, 48, 5.5, "Aarav Sharma", role="variable", fontSize=9.5, fontWeight=700,
             color=INDIGO_900, align="center"),
        text("course", "Programme", 3, 55, 48, 3.8, "Programme · Branch", role="variable", fontSize=6,
             fontWeight=500, color=INDIGO_600, align="center"),
        shape("rule", "Divider", 12, 60.2, 30, 0.3, background="#e0e7ff"),
        *pair("roll", "Roll No", 6, 61.8, 17, 27, 3.4, "R-045", label_style=lab, value_style=val),
        *pair("sem", "Semester", 6, 65.6, 17, 27, 3.4, "7th", label_style=lab, value_style=val),
        *pair("session", "Session", 6, 69.4, 17, 27, 3.4, None, label_style=lab, value_style=val, static_value="{session}"),
        image("sign", "Principal's signature", 36, 73.1, 14, 4, builtin="signature"),
        text("sign-label", "Signature caption", 34, 77.1, 18, 2.6, "Principal", fontSize=4.3, color=SLATE_500, align="center"),
        shape("foot", "Footer band", 0, 80, 54, 5.6, background=INDIGO_800),
        text("foot-text", "Footer note", 2, 80, 50, 5.6, "If found, please return to the institute office.",
             fontSize=4.2, color="#e0e7ff", align="center"),
    ]
    return {"version": 1, "page": {"width": 54, "height": 85.6, "background": "#ffffff", "radius": 3}, "elements": els,
            "back": _back(54, 85.6, INDIGO_800, "#e0e7ff")}


# -- ID card, landscape --------------------------------------------------------

def _id_landscape():
    lab = {"fontSize": 5, "color": SLATE_500, "fontWeight": 600, "uppercase": True, "letterSpacing": 0.3}
    val = {"fontSize": 6.6, "fontWeight": 600, "color": SLATE_900}
    els = [
        shape("side", "Side band", 0, 0, 26, 54, background="linear-gradient(180deg, #0f766e 0%, #134e4a 100%)"),
        shape("deco", "Decoration", -10, 36, 26, 26, kind="ellipse", background="rgba(255,255,255,0.08)"),
        image("logo", "Institution logo", 8, 4.5, 10, 10, builtin="crest"),
        image("photo", "Student photo", 4, 18, 18, 22, role="variable", builtin="avatar",
              borderRadius=1.5, borderWidth=0.6, borderColor="#ffffff", background="#ccfbf1"),
        text("side-label", "Side caption", 0, 43, 26, 4, "STUDENT", fontSize=5.2, fontWeight=700, color="#ffffff",
             align="center", letterSpacing=1.2),
        text("inst", "Institution name", 29, 3.5, 54, 5, "{college}", fontSize=8, fontWeight=700,
             color=SLATE_900),
        text("place", "Institution address", 29, 8.5, 54, 3.4, "{place}", fontSize=5.2, color=SLATE_500),
        text("chip", "Card title", 29, 12.8, 22, 3.6, "IDENTITY CARD", fontSize=4.6, fontWeight=700, align="center",
             color="#115e59", background="#ccfbf1", borderRadius=1.8, letterSpacing=0.6),
        text("name", "Student name", 29, 18.5, 54, 5.5, "Aarav Sharma", role="variable", fontSize=9, fontWeight=700,
             color=SLATE_900),
        *pair("roll", "Roll No", 29, 25.5, 16, 38, 3.8, "R-045", label_style=lab, value_style=val),
        *pair("branch", "Branch", 29, 29.6, 16, 38, 3.8, "Computer Science", label_style=lab, value_style=val),
        *pair("sem", "Semester", 29, 33.7, 16, 38, 3.8, "7th", label_style=lab, value_style=val),
        *pair("session", "Session", 29, 37.8, 16, 38, 3.8, None, label_style=lab, value_style=val, static_value="{session}"),
        image("sign", "Principal's signature", 67, 42.5, 14, 4.6, builtin="signature"),
        text("sign-label", "Signature caption", 64, 47.2, 20, 2.6, "Principal", fontSize=4.4, color=SLATE_500, align="center"),
        shape("stripe", "Footer stripe", 26, 51.8, 59.6, 2.2, background="#14b8a6"),
    ]
    return {"version": 1, "page": {"width": 85.6, "height": 54, "background": "#ffffff", "radius": 3}, "elements": els,
            "back": _back(85.6, 54, "#115e59", "#ccfbf1")}


# -- Admit card, A5 landscape ---------------------------------------------------

def _admit_card():
    lab = {"fontSize": 8, "color": SLATE_500, "fontWeight": 500}
    val = {"fontSize": 10, "fontWeight": 600, "color": SLATE_900}
    rows = [("cand", "Candidate name", "Diya Verma"), ("roll", "Roll number", "2026/CSE/014"),
            ("class", "Semester & section", "3-A"), ("guardian", "Parent / guardian", "Rakesh Verma"),
            ("dob", "Date of birth", "12/05/2006")]
    pairs = []
    for i, (key, label, sample) in enumerate(rows):
        y = 43 + i * 7.2
        pairs += pair(key, label, 12, y, 38, 112, 6, sample, label_style=lab, value_style=val,
                      required=key not in ("guardian", "dob"))
        pairs.append(shape(f"{key}-rule", "Dotted rule", 50, y + 6, 110, 0.25, background="#e2e8f0"))
    table = {
        "id": "timetable", "type": "table", "name": "Examination timetable", "x": 12, "y": 82, "w": 186, "h": 33,
        "role": "repeating", "required": False,
        "style": {"fontSize": 8, "color": SLATE_900, "borderColor": "#c7d2fe", "headerBackground": INDIGO_700,
                  "headerColor": "#ffffff", "stripe": "#f5f7ff"},
        "table": {
            "mode": "repeat",
            "collection": {"source": None, "scope": "all"},
            "columns": [
                {"id": "c1", "header": "Date", "width": 1.2, "bind": None},
                {"id": "c2", "header": "Subject", "width": 2, "bind": None},
                {"id": "c3", "header": "Paper", "width": 1.6, "bind": None},
                {"id": "c4", "header": "Max. marks", "width": 1, "bind": None, "align": "center"},
            ],
            "sample_rows": [["14/12/2026", "Data Structures", "End Term", "70"], ["16/12/2026", "Digital Logic", "End Term", "70"],
                            ["18/12/2026", "Discrete Mathematics", "End Term", "70"]],
        },
    }
    els = [
        shape("frame", "Page border", 5, 5, 200, 138, borderWidth=0.45, borderColor="#a5b4fc", borderRadius=2.5),
        image("logo", "Institution logo", 11, 9, 16, 16, builtin="crest"),
        text("inst", "Institution name", 31, 9.5, 150, 8, "{college}", fontSize=16, fontWeight=700,
             color=INDIGO_900, fontFamily="serif"),
        text("place", "Institution address", 31, 17.5, 150, 5, "{address}",
             fontSize=8, color=SLATE_500),
        shape("title-band", "Title band", 5, 28.5, 200, 9.5, background="#eef2ff"),
        text("title", "Examination title", 5, 28.5, 200, 9.5, "ADMIT CARD  ·  EXAMINATION {year}",
             fontSize=10.5, fontWeight=700, color=INDIGO_700, align="center", letterSpacing=1.2),
        *pairs,
        image("photo", "Candidate photo", 168, 42, 29, 35, role="variable", builtin="avatar",
              borderWidth=0.4, borderColor="#cbd5e1", background="#f8fafc", borderRadius=1),
        table,
        text("instructions", "Instructions", 12, 118, 122, 21,
             "Instructions: 1. Carry this admit card to every examination.  2. Report 30 minutes before the paper begins.  "
             "3. Electronic devices are not permitted in the examination hall.",
             fontSize=7, color="#475569", valign="top", lineHeight=1.45),
        image("sign", "Controller's signature", 150, 120, 36, 10, builtin="signature"),
        shape("sign-rule", "Signature line", 142, 131, 52, 0.3, background="#94a3b8"),
        text("sign-label", "Signature caption", 142, 132, 52, 5, "Controller of Examinations", fontSize=7.5,
             color="#475569", align="center"),
    ]
    return {"version": 1, "page": {"width": 210, "height": 148, "background": "#ffffff"}, "elements": els}


# -- Report card, A4 portrait ---------------------------------------------------

def _report_card():
    lab = {"fontSize": 8, "color": SLATE_500, "fontWeight": 500}
    val = {"fontSize": 10, "fontWeight": 600, "color": SLATE_900}
    left = [("name", "Student name", "Aarav Sharma"), ("adm", "Admission no.", "SPS/2019/0142"),
            ("class", "Semester & section", "3-A"), ("roll", "Roll number", "14")]
    right = [("dob", "Date of birth", "12/05/2006"), ("guardian", "Parent / guardian", "Rakesh Sharma"),
             ("attendance", "Attendance", "92%")]
    pairs = []
    for i, (key, label, sample) in enumerate(left):
        pairs += pair(key, label, 20, 51 + i * 8, 32, 60, 6.5, sample, label_style=lab, value_style=val)
    for i, (key, label, sample) in enumerate(right):
        pairs += pair(key, label, 116, 51 + i * 8, 30, 46, 6.5, sample, label_style=lab, value_style=val,
                      required=False)
    pairs += pair("exam", "Examination", 116, 75, 30, 46, 6.5, None, label_style=lab, value_style=val,
                  static_value="End Semester Examination")

    subjects = ["Data Structures", "Digital Logic", "Discrete Maths", "Operating Systems", "Databases", "Networks"]
    table = {
        "id": "marks", "type": "table", "name": "Marks table", "x": 16, "y": 97, "w": 178, "h": 66,
        "role": "static",
        "style": {"fontSize": 9, "color": SLATE_900, "borderColor": "#c7d2fe", "headerBackground": INDIGO_700,
                  "headerColor": "#ffffff", "stripe": "#f5f7ff"},
        "table": {
            "mode": "fixed",
            "columns": [
                {"id": "subject", "header": "Subject", "width": 2.2},
                {"id": "max", "header": "Maximum marks", "width": 1, "align": "center"},
                {"id": "obtained", "header": "Marks obtained", "width": 1, "align": "center"},
                {"id": "grade", "header": "Grade", "width": 0.8, "align": "center"},
            ],
            "rows": [
                {"id": f"r{i + 1}", "cells": [{"text": s}, {"text": "100"}, {"variable": True, "bind": None, "sample": str(90 - i * 7)},
                                             {"variable": True, "bind": None, "sample": ["A1", "A2", "B1", "A2", "B2", "A1"][i]}]}
                for i, s in enumerate(subjects)
            ],
        },
    }
    summary = []
    for i, (key, label, sample) in enumerate([("total", "Total marks", "487 / 600"), ("percent", "Percentage", "81.17%"),
                                              ("grade", "Overall grade", "A2"), ("result", "Result", "PASS")]):
        x = 16 + i * 45.33
        summary += [
            shape(f"{key}-box", f"{label} box", x, 171, 41.33, 21, background="#f8fafc", borderWidth=0.3,
                  borderColor="#e2e8f0", borderRadius=2),
            text(f"{key}-label", f"{label} label", x + 4, 173.5, 33, 5, label.upper(), fontSize=6.5, color=SLATE_500,
                 fontWeight=600, letterSpacing=0.6),
            text(key, label, x + 4, 179, 33, 10, sample, role="computed", fontSize=15, fontWeight=700, color=INDIGO_900),
        ]
    els = [
        shape("frame", "Page border", 8, 8, 194, 281, borderWidth=0.5, borderColor="#c7d2fe", borderRadius=2),
        shape("header", "Header band", 8, 8, 194, 34, background="linear-gradient(90deg, #eef2ff 0%, #ffffff 85%)", borderRadius=2),
        image("logo", "Institution logo", 16, 13, 24, 24, builtin="crest"),
        text("inst", "Institution name", 45, 12.5, 150, 10, "{college}", fontSize=19, fontWeight=700,
             color=INDIGO_900, fontFamily="serif"),
        text("place", "Institution address", 45, 22.5, 150, 5, "{address}",
             fontSize=8.5, color="#475569"),
        text("title", "Report title", 45, 29.5, 150, 7, "PROGRESS REPORT  ·  SESSION {session}", fontSize=10,
             fontWeight=700, color=INDIGO_700, letterSpacing=1.5),
        shape("info", "Student details box", 16, 47, 178, 38, background="#f8fafc", borderWidth=0.3,
              borderColor="#e2e8f0", borderRadius=2),
        *pairs,
        text("scholastic", "Section heading", 16, 89.5, 120, 6, "SCHOLASTIC AREAS", fontSize=8.5, fontWeight=700,
             color=INDIGO_700, letterSpacing=1.2),
        table,
        *summary,
        text("remarks-label", "Remarks heading", 16, 199, 178, 5, "Class coordinator's remarks", fontSize=8.5, fontWeight=700,
             color="#334155"),
        shape("remarks-box", "Remarks box", 16, 205, 178, 22, borderWidth=0.3, borderColor="#cbd5e1", borderRadius=1.5),
        {**text("remarks", "Remarks", 19.5, 207, 171, 18, "A sincere and attentive learner.", role="variable",
                fontSize=9, italic=True, color="#334155", valign="top"), "required": False},
        text("legend", "Grading scale", 16, 232, 178, 8,
             "Grading scale: A1 91–100 · A2 81–90 · B1 71–80 · B2 61–70 · C1 51–60 · C2 41–50 · D 33–40 · E below 33",
             fontSize=6.8, color=SLATE_500),
        image("sign-principal", "Principal's signature", 87, 252, 36, 11, builtin="signature"),
        *[item for i, label in enumerate(["Class coordinator", "Principal", "Parent / guardian"]) for item in (
            shape(f"line{i}", "Signature line", 20 + i * 62, 265, 46, 0.3, background="#94a3b8"),
            text(f"line{i}-label", "Signature caption", 20 + i * 62, 266.5, 46, 5, label, fontSize=8, color="#475569",
                 align="center"),
        )],
        text("foot", "Footer note", 16, 280, 178, 4, "Computer-generated grade card · {college}",
             fontSize=6, color="#94a3b8", align="center"),
    ]
    return {"version": 1, "page": {"width": 210, "height": 297, "background": "#ffffff"}, "elements": els}


def _blank(width, height):
    return {"version": 1, "page": {"width": width, "height": height, "background": "#ffffff"}, "elements": []}


STARTERS = [
    {"key": "id-portrait", "kind": "id_card", "name": "Aurora — portrait ID card",
     "description": "CR80 card (54 × 85.6 mm) with photo, programme and session.", "build": _id_portrait},
    {"key": "id-landscape", "kind": "id_card", "name": "Lagoon — landscape ID card",
     "description": "CR80 card (85.6 × 54 mm) with a side photo band.", "build": _id_landscape},
    {"key": "admit-a5", "kind": "admit_card", "name": "Examination admit card",
     "description": "A5 landscape with candidate details, photo and timetable.", "build": _admit_card},
    {"key": "report-a4", "kind": "result", "name": "Progress grade card",
     "description": "A4 grade card with a subject-wise marks table, totals and grade.", "build": _report_card},
    {"key": "blank-card", "kind": None, "name": "Blank card", "description": "An empty 85.6 × 54 mm card.",
     "build": lambda: _blank(85.6, 54)},
    {"key": "blank-a5", "kind": None, "name": "Blank A5 page", "description": "An empty A5 landscape page.",
     "build": lambda: _blank(210, 148)},
    {"key": "blank-a4", "kind": None, "name": "Blank A4 page", "description": "An empty A4 portrait page.",
     "build": lambda: _blank(210, 297)},
]


#: what the {placeholders} become when there is no school to fill them from
FALLBACK = {"college": "Institution name", "place": "City · State", "address": "Institution address",
            "session": "Session", "year": ""}


def context_for(school):
    """The words a school's own starter templates carry."""
    year = AcademicYear.objects.filter(school=school, is_current=True).first()
    place = " · ".join(p for p in (school.city, school.state) if p)
    address = ", ".join(p for p in (school.address, school.city, school.state) if p)
    values = {
        "college": college_name(school), "place": place, "address": address,
        "session": year.name if year else "", "year": str(year.start_date.year) if year else "",
    }
    return {key: value or FALLBACK[key] for key, value in values.items()}


def _fill(node, context):
    """A copy of ``node`` with every {placeholder} replaced."""
    if isinstance(node, str):
        for key, value in context.items():
            node = node.replace("{" + key + "}", value)
        return node
    if isinstance(node, dict):
        return {k: _fill(v, context) for k, v in node.items()}
    if isinstance(node, list):
        return [_fill(v, context) for v in node]
    return node


def starter_list(kind=None, context=None):
    out = []
    for s in STARTERS:
        if kind and s["kind"] not in (kind, None):
            continue
        out.append({"key": s["key"], "kind": s["kind"], "name": s["name"], "description": s["description"],
                    "template": _fill(s["build"](), context or FALLBACK)})
    return out


def starter_template(key, context=None):
    for s in STARTERS:
        if s["key"] == key:
            return _fill(copy.deepcopy(s["build"]()), context or FALLBACK)
    return None


DEFAULT_STARTER = {"id_card": "id-portrait", "admit_card": "admit-a5", "result": "report-a4", "other": "blank-a4"}
