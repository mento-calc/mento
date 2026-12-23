"""How much work ``design()`` does: rounds it need not run, and what the ones it only tries leave behind (issue #237)."""

from typing import Any, List

import pytest

from mento import (
    BeamSettings,
    Concrete_CIRSOC_201_25,
    Concrete_EN_1992_2004,
    Forces,
    OneWaySlab,
    RectangularBeam,
    SteelBar,
)
from mento.slab import Footing
from mento.units import MPa, cm, inch, kN, kNm, mm


def _en(f_c: float = 25) -> dict[str, Any]:
    return {
        "concrete": Concrete_EN_1992_2004(name=f"C{f_c}", f_c=f_c * MPa),
        "steel_bar": SteelBar(name="B500", f_y=500 * MPa),
    }


def _settings(d_min: float, d_max: float) -> BeamSettings:
    settings = BeamSettings(unit_system="metric")
    settings.minimum_longitudinal_diameter = d_min * mm
    settings.max_longitudinal_diameter = d_max * mm
    return settings


def _overloaded_strip() -> OneWaySlab:
    return OneWaySlab(label="S", width=200 * cm, height=15 * cm, c_c=25 * mm, settings=_settings(12, 20), **_en(30))


_OVERLOAD = [Forces(label="A", M_y=296 * kNm), Forces(label="B", M_y=-55 * kNm)]


@pytest.fixture
def flexure_passes(monkeypatch: pytest.MonkeyPatch) -> List[int]:
    """One entry per flexure design run."""
    passes: List[int] = []
    design = RectangularBeam._design_flexure

    def counted(self: RectangularBeam, forces: List[Forces]) -> Any:
        passes.append(1)
        return design(self, forces)

    monkeypatch.setattr(RectangularBeam, "_design_flexure", counted)
    return passes


def test_a_round_that_would_start_where_the_last_one_did_is_not_run(flexure_passes: List[int]) -> None:
    """A footing with no stirrups past the x_u/d of EN 1992-1-1 §5.5(4) is designed once, not three times."""
    footing = Footing(label="F", width=100 * cm, height=40 * cm, c_c=70 * mm, settings=_settings(20, 20), **_en())
    footing.design([Forces(label="A", M_y=308 * kNm, V_z=112 * kN)])

    assert "x_u_above_redistribution_limit" in [w.code for w in footing.warnings]
    assert footing.flexure_design.bottom.DCR < 1
    assert len(flexure_passes) == 1


def test_a_section_that_does_not_close_is_not_designed_again_from_the_same_start(flexure_passes: List[int]) -> None:
    strip = _overloaded_strip()
    strip.design(_OVERLOAD)

    assert strip.flexure_design.bottom.DCR > 1
    assert len(flexure_passes) == 1


def test_the_closest_round_is_put_back_without_designing_it_again(
    monkeypatch: pytest.MonkeyPatch, flexure_passes: List[int]
) -> None:
    """CIRSOC 30x40 whose rounds do not end on the closest: the bars kept are the ones that round laid."""
    settings = BeamSettings(unit_system="metric")
    settings.minimum_longitudinal_diameter = 12 * mm
    beam = RectangularBeam(
        label="B",
        concrete=Concrete_CIRSOC_201_25(name="H25", f_c=25 * MPa),
        steel_bar=SteelBar(name="420", f_y=420 * MPa),
        width=30 * cm,
        height=40 * cm,
        c_c=35 * mm,
        settings=settings,
    )
    put_back: List[Any] = []
    restore = RectangularBeam._restore_round

    def restored(self: RectangularBeam, snapshot: Any) -> None:
        passes = len(flexure_passes)
        restore(self, snapshot)
        put_back.append((self._design_state(), passes))

    monkeypatch.setattr(RectangularBeam, "_restore_round", restored)
    beam.design([Forces(label="A", M_y=216.2 * kNm, V_z=217 * kN), Forces(label="B", M_y=-4.4 * kNm, V_z=217 * kN)])

    assert put_back == [(beam._design_state(), len(flexure_passes))]


@pytest.mark.parametrize("method", ["design", "design_flexure"])
def test_layouts_only_tried_do_not_mark_a_face_as_not_fitting(method: str) -> None:
    """The search for the closest pair of a strip too thin tries tops that do not fit; the top it keeps was not one."""
    strip = _overloaded_strip()
    getattr(strip, method)(_OVERLOAD)

    codes = [w.code for w in strip.warnings]
    assert "section_too_small_for_moment" in codes
    assert "bars_do_not_fit" not in codes


def test_a_layer_with_a_diameter_and_no_bars_takes_no_room() -> None:
    beam = RectangularBeam(label="B", width=30 * cm, height=60 * cm, c_c=30 * mm, **_en())
    beam.set_transverse_rebar(1, 8 * mm, 15 * cm)
    beam.set_longitudinal_rebar_bot(1, 12 * mm, n3=0, d_b3=32 * mm)

    # One bar: the room beside it, 300 - 2·(30 + 8) - 12.
    assert beam._available_s_bot.to("mm").magnitude == pytest.approx(212)
    beam.set_longitudinal_rebar_bot(0, 0 * mm)
    assert beam._available_s_bot.to("mm").magnitude == pytest.approx(224)


def test_bar_geometry_reads_diameters_in_any_length_unit() -> None:
    """The floats are taken in one unit whatever the bars were written in: 2Ø1 in + 1Ø20 behind them."""
    beam = RectangularBeam(label="B", width=30 * cm, height=60 * cm, c_c=30 * mm, **_en())
    beam.set_transverse_rebar(1, 8 * mm, 15 * cm)
    beam.set_longitudinal_rebar_bot(2, 1 * inch, n3=1, d_b3=2 * cm)

    first, second = 2 * 25.4**2, 20**2
    offset = 25.4 + beam.settings.layers_spacing.to("mm").magnitude
    centroid = (first * 12.7 + second * (offset + 10)) / (first + second)
    assert beam._A_s_bot.to("mm**2").magnitude == pytest.approx((first + second) * 3.141592653589793 / 4)
    assert beam._bot_rebar_centroid.to("mm").magnitude == pytest.approx(centroid)
    assert beam._d_bot.to("mm").magnitude == pytest.approx(600 - 38 - centroid)
