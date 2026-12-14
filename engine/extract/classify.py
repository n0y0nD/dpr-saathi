"""Decide what kind of DPR document a file is, from its name and opening text."""
import re

RULES = [
    ("curve_report", r"curve report"),
    ("plan_profile", r"plan\s*(&|and)\s*profile|\bp\s*&\s*p\b"),
    ("furniture_drawing", r"road furniture"),
    ("tcs_schedule", r"tcs schedule"),
    ("tcs_drawings", r"\btcs\b|typical cross"),
    ("schedule_a", r"schedule[\s\-–]*a\b"),
    ("schedule_b", r"schedule[\s\-–]*b\b"),
    ("schedule_c", r"schedule[\s\-–]*c\b"),
    ("schedule_d", r"schedule[\s\-–]*d\b"),
    ("pavement_report", r"pavement design"),
    ("traffic_report", r"traffic (survey|report)"),
    ("main_report", r"main report|detailed project report|\bdpr\b"),
    ("cost_estimate", r"cost estimate|\bboq\b|estimate"),
]

LABELS = {
    "curve_report": "Curve Report", "plan_profile": "Plan and Profile", "furniture_drawing": "Road Furniture Drawing",
    "tcs_schedule": "TCS Schedule", "tcs_drawings": "TCS Drawings",
    "schedule_a": "Schedule A", "schedule_b": "Schedule B",
    "schedule_c": "Schedule C", "schedule_d": "Schedule D",
    "pavement_report": "Pavement Design Report",
    "traffic_report": "Traffic Survey Report", "main_report": "Main Report",
    "cost_estimate": "Cost Estimate", "other": "Other document",
}


def classify(filename: str, opening_text: str = "") -> str:
    for text in (filename.lower().replace("_", " "), opening_text.lower()[:1500]):
        for kind, pattern in RULES:
            if re.search(pattern, text):
                return kind
    return "other"
