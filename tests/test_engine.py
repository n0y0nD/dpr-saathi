"""One clean project must give no observation; each planted error must be found."""
import copy

import pytest

from engine.ai.local_llm import unsupported_numbers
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
                           "minor_estimate": [[14000, 1, 10.0], [22000, 1, 10.0]], "minor_skew": 60})
    assert {(f.check, f.severity) for f in found} == {("STRUCTURE_MATCH", "Advisory")}


def test_ai_draft_with_new_number_is_rejected():
    assert unsupported_numbers("Use 50 mm as per clause 9.9", "Schedule B requires 50 mm") == {"9.9"}
    assert unsupported_numbers("Rs. 1,000 at 12+300", "1000 at 12+300") == set()


@pytest.mark.parametrize("name,kind", [("Schedule B (X).pdf", "schedule_b"), ("TCS Schedule.pdf", "tcs_schedule"),
                                       ("Draft DPR Main Report.pdf", "main_report"), ("Cost Estimate.xlsx", "cost_estimate")])
def test_document_type(name, kind):
    assert classify(name) == kind
