"""One clean project must give no observation; each planted error must be found."""
import copy

import pytest

from engine.ai.local_llm import unsupported_numbers
from engine.checks.geometry import needed_length
from engine.extract.classify import classify
from engine.run import files_in, load, review
from tests.synthetic import CLEAN, build


def changed(key, *path_and_value):
    """Copy of one part of the clean project with a single value replaced."""
    *path, value = path_and_value
    part = copy.deepcopy(CLEAN[key])
    target = part
    for p in path[:-1]:
        target = target[p]
    target[path[-1]] = value
    return {key: part}


PLANTED = {
    "wrong length in a row": (changed("walls", 2, 2, 350) | {"walls_total": 600}, {"ROW_LENGTH"}),
    "wrong LHS + RHS total": (changed("service", 0, 5, 1900) | {"service_total": 4400}, {"ROW_TOTAL"}),
    "wrong table total": ({"service_total": 5400}, {"TABLE_TOTAL"}),
    "impossible width": (changed("service", 1, 4, "500"), {"VALUE_RANGE"}),
    "one-side section counted twice": (changed("service", 1, [15000, 15500, 500, 500, "5.50", 1000, "TCS-3"]) | {"service_total": 5000}, {"SIDE_RULE"}),
    "wrong cross section label": (changed("service", 0, 6, "TCS-3") | {}, {"TCS_MATCH"}),
    "gap in chainage": (changed("tcs", 4, 0, 15600), {"CHAINAGE_CONTINUITY", "TCS_MATCH"}),
    "same wall twice": ({"walls": CLEAN["walls"] + [[16100, 16300, 200, "LHS"]], "walls_total": 750}, {"CHAINAGE_CONTINUITY"}),
    "two documents, different cross section": (changed("tcs", 5, 2, "TCS-1") | {"tcs_other": CLEAN["tcs"]}, {"TCS_MATCH"}),
    "bridge span differs": ({"minor_estimate": [[14000, 2, 6.0], [22000, 3, 8.0], [33000, 1, 20.0]]}, {"STRUCTURE_MATCH"}),
    "bridge not priced": ({"minor_estimate": [[14000, 2, 6.0], [33000, 1, 20.0]]}, {"STRUCTURE_MATCH"}),
    "extra bridge priced": ({"minor_estimate": CLEAN["minor"] + [[38000, 1, 9.0]]}, {"STRUCTURE_MATCH"}),
    "bridge chainage differs": ({"minor_estimate": [[14030, 2, 6.0], [22000, 3, 10.0], [33000, 1, 20.0]]}, {"STRUCTURE_MATCH"}),
    "wrong count in summary": ({"minor_stated": 5}, {"STRUCTURE_COUNT"}),
    "wrong count of existing bridges": ({"existing_stated": 3}, {"STRUCTURE_COUNT"}),
    "pavement layer differs": ({"bc": {"schedule": 50, "report": 40, "pavement": 40}}, {"PAVEMENT_LAYER"}),
    "two-lane manual cited": ({"manual": "Two Laning of Highways (IRC:SP:73-2018)"}, {"MANUAL_REFERENCE"}),
    "other state in the text": ({"growth": "traffic of Assam"}, {"FOREIGN_CONTENT"}),
    "amount is not quantity x rate": ({"amounts": {1: 5500.0}, "abstract_total": 7500.0}, {"BOQ_ARITHMETIC"}),
    "wrong sheet total": ({"abstract_total": 7900.0}, {"BOQ_ARITHMETIC"}),
    "negative quantity": ({"abstract": [[100.0, "Cum", 50.0], [-200.0, "Sqm", 10.0]], "abstract_total": 3000.0}, {"BOQ_NEGATIVE"}),
    "unit differs": ({"measured_unit": "MT"}, {"BOQ_UNIT"}),
    "broken formula": ({"formula": "#REF!"}, {"BOQ_FORMULA_ERROR"}),
    "report cost is old": ({"report_total": 9500}, {"COST_MATCH"}),
    "quantity not priced in full": ({"stones": [35, 20]}, {"QUANTITY_MATCH"}),
    "span differs on the drawing": (changed("drawn", 1, 2, 12.0), {"DRAWING_MATCH"}),
    "bridge missing on the drawing": ({"drawn": CLEAN["drawn"][:2]}, {"DRAWING_MATCH"}),
    "extra bridge on the drawing": ({"drawn": CLEAN["drawn"][:2] + [[33000, 1, 20.0], [38000, 1, 9.0]]}, {"DRAWING_MATCH"}),
    "bridge drawn at another place": (changed("drawn", 2, 0, 33200), {"DRAWING_MATCH"}),
    "superelevation differs on the drawing": (changed("curve_box", 3, 5.0), {"CURVE_MATCH"}),
    "radius differs on the drawing": (changed("curve_box", 1, 350.0), {"CURVE_MATCH"}),
    "ground level copied from the road level": ({"ground": 100.0}, {"DRAWING_LEVELS"}),
    "slow stretch not in Schedule D": ({"slow": [[20000, 20400]]}, {"SPEED_DEVIATION"}),
    "radius below the absolute minimum": (changed("alignment", 1, 2, 230) | {"curve_box": [10600, 230.0, 80, 7.0]}, {"IRC_RADIUS"}),
    "small radius not in Schedule B": ({"radius_listed": False}, {"IRC_RADIUS"}),
    "too much superelevation": (changed("alignment", 3, 4, 7), {"IRC_SUPERELEVATION"}),
    "no extra width on a sharp curve": (changed("alignment", 1, 5, None), {"IRC_WIDENING"}),
    "too steep": (changed("vertical", 2, 2, 0.04), {"IRC_GRADIENT"}),
    "gradient changes too soon": (changed("vertical", 2, 0, 11120), {"IRC_GRADE_CHANGE"}),
    "vertical curve too short": (changed("vertical", 1, 5, 120), {"IRC_SIGHT"}),
}


def run(folder, changes=None):
    return review(load(files_in(build(folder, changes))))


def test_clean_project_has_no_observation(tmp_path):
    assert [(f.check, f.title) for f in run(tmp_path)] == []


@pytest.mark.parametrize("name", PLANTED)
def test_planted_error_is_found(tmp_path, name):
    changes, expected = PLANTED[name]
    found = run(tmp_path, changes)
    assert expected <= {f.check for f in found}, [(f.check, f.title) for f in found]
    for f in found:
        assert f.evidence and all(e.page or e.cell for e in f.evidence)
        assert f.reference and f.action and f.status == "Pending officer review"


def test_same_bridge_measured_along_skew_is_only_advisory(tmp_path):
    # 60 degree skew: 10 m square length is 20 m along the skew
    found = run(tmp_path, {"minor": [[14000, 2, 10.0], [22000, 2, 10.0]], "minor_stated": 2,
                           "minor_estimate": [[14000, 1, 10.0], [22000, 1, 10.0]], "minor_skew": 60,
                           "drawn": [[14000, 2, 10.0], [22000, 2, 10.0]]})
    assert {(f.check, f.severity) for f in found} == {("STRUCTURE_MATCH", "Advisory")}


def test_scanned_schedule_gives_the_same_result(tmp_path):
    """Schedules that are only pictures are read with OCR: no false error, and a real one is still found."""
    clean = run(tmp_path, {"scan": ("Schedule D", "TCS Schedule")})
    assert {f.check for f in clean} == {"SCANNED_PAGE"}, [(f.check, f.title) for f in clean]
    found = run(tmp_path, {"scan": ("TCS Schedule",), "tcs_other": changed("tcs", 5, 2, "TCS-1")["tcs"]})
    assert "TCS_MATCH" in {f.check for f in found}


def test_curve_length_for_sight_distance():
    # IRC:SP:23: L = N S^2 / 9.6 on a crest, N S^2 / (1.5 + 0.035 S) in a sag
    assert round(needed_length(100, 0.04, "crest")) == 540
    assert round(needed_length(100, 0.06, "sag")) == 249


def test_ai_draft_with_new_number_is_rejected():
    assert unsupported_numbers("Use 50 mm as per clause 9.9", "Schedule B requires 50 mm") == {"9.9"}
    assert unsupported_numbers("Rs. 1,000 at 12+300", "1000 at 12+300") == set()


@pytest.mark.parametrize("name,kind", [("Schedule B (X).pdf", "schedule_b"), ("TCS Schedule.pdf", "tcs_schedule"),
                                       ("Draft DPR Main Report.pdf", "main_report"), ("Cost Estimate.xlsx", "cost_estimate"),
                                       ("X - Plan & Profile.pdf", "plan_profile"), ("Curve Reports.xlsx", "curve_report"),
                                       ("Road Furniture Drawing.pdf", "furniture_drawing")])
def test_document_type(name, kind):
    assert classify(name) == kind
