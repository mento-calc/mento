"""The punching page of the user guide runs, and what it says of its examples is true."""

import re
from pathlib import Path
from textwrap import dedent
from typing import Any

import matplotlib
import pytest

GUIDE = Path(__file__).parents[2] / "docs" / "source" / "user_guide" / "punching.rst"


def test_the_guide_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    matplotlib.use("Agg")
    monkeypatch.chdir(tmp_path)  # it writes a Word document
    blocks = re.findall(r"\.\. code-block:: python\n\n((?: {4}.*\n|\n)+)", GUIDE.read_text(encoding="utf-8"))
    names: dict[str, Any] = {}
    for block in blocks:
        exec(dedent(block), names)  # noqa: S102
    assert names["interior"].check().status == names["edge"].check().status == "pass"
    assert names["opened"].check().status == names["capped"].check().status == "incomplete"
    assert names["edge"].check().shear.section.edges == ("+x",)
    assert names["corner"].check().shear.section.edges == ("+x", "+y")
    assert names["design"].status == "sized" and names["design"].layout.lines > 1
    assert names["opened"].check().shear.DCR > names["interior"].check().shear.DCR > names["capped"].check().shear.DCR
    assert list(tmp_path.glob("*.docx"))
