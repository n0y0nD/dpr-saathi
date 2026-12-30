"""An invented demo project with planted mistakes, for the public demo. It shares no data with any real DPR."""
import copy
from pathlib import Path

from tests.synthetic import CLEAN, build


def _demo_changes() -> dict:
    c = copy.deepcopy
    walls, service, alignment, vertical = c(CLEAN["walls"]), c(CLEAN["service"]), c(CLEAN["alignment"]), c(CLEAN["vertical"])
    walls[2][2] = 350                       # length does not match the chainages
    service[0][5] = 1900                    # LHS + RHS is not the row total
    service[1][4] = "500"                   # width typed as 500 m
    alignment[1][2] = 230                   # radius below the IRC minimum
    vertical[2][2] = 0.04                   # gradient steeper than IRC allows
    return {
        "walls": walls, "walls_total": 600, "service": service, "service_total": 4400,
        "minor_estimate": [[14000, 2, 6.0], [22000, 3, 8.0], [33000, 1, 20.0]],
        "drawn": [[14000, 2, 6.0], [22000, 3, 12.0], [33000, 1, 20.0]],
        "bc": {"schedule": 50, "report": 40, "pavement": 40},
        "manual": "Two Laning of Highways (IRC:SP:73-2018)",
        "growth": "traffic of Assam",
        "measured_unit": "MT", "formula": "#REF!", "report_total": 9500, "stones": [35, 20],
        "ground": 100.0, "alignment": alignment, "curve_box": [10600, 230.0, 80, 7.0], "vertical": vertical,
    }


def make_demo(folder: Path) -> Path:
    """Write the demo documents once and return their folder."""
    folder.mkdir(parents=True, exist_ok=True)
    if not any(folder.iterdir()):
        build(folder, _demo_changes())
    return folder
