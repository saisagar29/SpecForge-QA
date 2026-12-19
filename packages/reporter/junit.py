"""Aggregate JUnit XML including k6 gate results."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

from .models import Report


def write_junit(report: Report, path: str | Path, pytest_xml: str | Path | None = None) -> str:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    source = Path(pytest_xml) if pytest_xml else None
    if source is not None and source.exists():
        tree = ET.parse(source)
        root = tree.getroot()
    else:
        root = ET.Element("testsuites")
        tree = ET.ElementTree(root)

    gates = report.gates.gates
    suite = ET.SubElement(
        root,
        "testsuite",
        {
            "name": "specforge.k6.gates",
            "tests": str(len(gates)),
            "failures": str(sum(1 for gate in gates if not gate.passed)),
            "errors": "0",
        },
    )
    for gate in gates:
        case = ET.SubElement(
            suite,
            "testcase",
            {
                "name": gate.metric,
                "classname": f"specforge.gates.{report.profile}",
                "time": "0",
            },
        )
        if not gate.passed:
            failure = ET.SubElement(case, "failure", {"message": f"{gate.metric} gate failed"})
            failure.text = f"actual={gate.actual}{gate.unit} limit={gate.limit}{gate.unit} ({gate.comparison})"

    ET.indent(tree, space="  ")
    tree.write(target, encoding="utf-8", xml_declaration=True)
    return target.as_posix()
