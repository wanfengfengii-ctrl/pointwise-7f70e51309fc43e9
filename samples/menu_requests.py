import argparse
import json
from pathlib import Path

from pattern.connectivity import measure_support
from pattern.importer import parse_sheet


HERE = Path(__file__).resolve().parent
LANTERN = {"A": {"candidates": ["x", "y"], "minimum": "x"},
           "B": {"candidates": ["z"], "minimum": "z"}}
CONFLICT = {"A": {"candidates": ["z", "x"], "minimum": "z"},
            "B": {"candidates": ["w", "v", "y1", "y2"], "minimum": "w"}}
THREE = {"A": {"candidates": ["x"], "minimum": "x"},
         "B": {"candidates": ["y"], "minimum": "y"}}
CONFLICT_SHEET = {
    "sheet_id": "menu-conflict",
    "nodes": [0, 1, 2, 3, 4, 5],
    "frame": 0,
    "centers": {"莲心": 1},
    "bridges": [
        {"id": "x", "ends": [0, 1]},
        {"id": "y1", "ends": [0, 2]},
        {"id": "y2", "ends": [2, 1]},
        {"id": "z", "ends": [0, 3]},
        {"id": "w", "ends": [0, 4]},
        {"id": "v", "ends": [0, 5]},
    ],
}


def lantern_sheet():
    return json.loads((HERE / "lantern.json").read_text(encoding="utf-8"))


def three_bridge_sheet():
    template = lantern_sheet()
    template["sheet_id"] = "lantern-three"
    template["bridges"].append({"id": "q", "ends": [0, 1]})
    return template


def check_samples():
    cases = (
        (lantern_sheet(), (("x", "z"), ("y", "z"), ("x", "y", "z")), (True, True, False)),
        (CONFLICT_SHEET, (("x", "y1"), ("x", "y2"), ("x", "v"), ("z", "y1")),
         (False, False, True, True)),
        (three_bridge_sheet(), (("x", "y"), ("x", "q"), ("y", "q"), ("x", "y", "q")),
         (True, True, True, False)),
    )
    observed = {}
    for template, cuts, expected in cases:
        sheet = parse_sheet(template)
        actual = tuple(measure_support(sheet, bridges).all_connected for bridges in cuts)
        if actual != expected:
            raise AssertionError(f"{sheet.sheet_id}: {actual!r} != {expected!r}")
        observed[sheet.sheet_id] = [{"cuts": bridges, "connected": connected}
                                   for bridges, connected in zip(cuts, actual, strict=True)]
    return observed


def main():
    cases = {"lantern": LANTERN, "conflict": CONFLICT, "three": THREE, "conflict-sheet": CONFLICT_SHEET}
    parser = argparse.ArgumentParser(description="读取任选剪单样例或核对原纸样的支撑事实")
    parser.add_argument("sample", choices=(*cases, "three-sheet", "check"))
    name = parser.parse_args().sample
    if name == "check":
        value = check_samples()
    elif name == "three-sheet":
        value = three_bridge_sheet()
    else:
        value = cases[name]
    print(json.dumps(value, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
