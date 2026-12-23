"""The beam design behaviour issues #222 to #229 asked for: their own examples, checked against "done when".

Continuous beams and foundation beams: the minimum a design meets, odd stirrup legs,
the EN redistribution limit, zero-moment combinations, and the options for symmetric
faces, a minimum bar count per face and a single layer.
"""

import pytest

from mento import (
    BeamSettings,
    Concrete_ACI_318_19,
    Concrete_CIRSOC_201_25,
    Concrete_EN_1992_2004,
    Forces,
    RectangularBeam,
    SteelBar,
)
from mento.codes.EN_1992_2004_beam import _redistribution_shortfall_EN_1992_2004
from mento.units import MPa, cm, kN, kNm, mm


def _bars(face: object) -> str:
    return " + ".join(f"{g.n}Ø{g.d_b.to('mm').magnitude:g}" for g in face.layers) or "-"  # type: ignore[attr-defined]


def _aci() -> tuple:
    return Concrete_ACI_318_19(name="C25", f_c=25 * MPa), SteelBar(name="G420", f_y=420 * MPa)


# --- #222 -----------------------------------------------------------------------------


def _cirsoc_20x40() -> RectangularBeam:
    return RectangularBeam(
        label="B",
        concrete=Concrete_CIRSOC_201_25(name="H25", f_c=25 * MPa),
        steel_bar=SteelBar(name="ADN420", f_y=420 * MPa),
        width=20 * cm,
        height=40 * cm,
        c_c=35 * mm,
    )


def test_design_flexure_never_leaves_a_face_below_its_minimum() -> None:
    """#222: 2Ø10 + 1Ø10 met A_s,min at the depth 2Ø12 + 1Ø10 left, not at its own."""
    beam = _cirsoc_20x40()
    beam.set_transverse_rebar(d_b=6 * mm, s_l=15 * cm, legs=2)
    beam.design_flexure([Forces(label="ULS", M_y=24.5 * kNm)])

    assert "As_below_min" not in [w.code for w in beam.warnings]
    assert beam.reinforcement.bottom.A_s >= beam.flexure_design.bottom.A_s_min


def test_design_never_leaves_a_face_below_its_minimum() -> None:
    beam = _cirsoc_20x40()
    beam.design([Forces(label="ULS", M_y=24.5 * kNm, V_z=42 * kN)])

    assert "As_below_min" not in [w.code for w in beam.warnings]
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}


# --- #223 -----------------------------------------------------------------------------


@pytest.mark.parametrize("height", [40, 70])
def test_raising_the_minimum_diameter_alone_keeps_the_cage_detailable(height: int) -> None:
    concrete, steel = _aci()
    settings = BeamSettings(unit_system="metric", minimum_longitudinal_diameter=12 * mm)
    assert settings.mounting_bar_diameter == 12 * mm
    assert settings.skin_bar_diameter == 8 * mm
    beam = RectangularBeam(
        label="B", concrete=concrete, steel_bar=steel, width=30 * cm, height=height * cm, c_c=35 * mm, settings=settings
    )
    beam.design([Forces(label="ULS", M_y=30 * kNm, V_z=30 * kN)])

    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}
    assert beam.warnings == ()


def test_the_default_and_an_explicit_mounting_diameter_are_unchanged() -> None:
    assert BeamSettings().mounting_bar_diameter == 8 * mm
    assert BeamSettings(minimum_longitudinal_diameter=6 * mm).mounting_bar_diameter == 8 * mm
    explicit = BeamSettings(minimum_longitudinal_diameter=12 * mm, mounting_bar_diameter=16 * mm)
    assert explicit.mounting_bar_diameter == 16 * mm


def test_the_mounting_bar_follows_a_minimum_changed_later() -> None:
    concrete, steel = _aci()
    beam = RectangularBeam(label="B", concrete=concrete, steel_bar=steel, width=30 * cm, height=40 * cm, c_c=35 * mm)
    beam.settings.minimum_longitudinal_diameter = 12 * mm  # type: ignore[union-attr]
    assert beam.settings.mounting_bar_diameter == 12 * mm  # type: ignore[union-attr]
    beam.design([Forces(label="ULS", M_y=30 * kNm, V_z=30 * kN)])
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}

    # One set by hand no longer follows.
    settings = BeamSettings()
    settings.mounting_bar_diameter = 10 * mm
    settings.minimum_longitudinal_diameter = 16 * mm
    assert settings.mounting_bar_diameter == 10 * mm


# --- #224 -----------------------------------------------------------------------------


def test_a_narrow_beam_that_needs_two_gaps_gets_three_legs() -> None:
    """#224: 25x30 ACI, V_s past 0.33·√f'c·b·d: two gaps of at most d/2, a stirrup and a crosstie."""
    concrete, steel = _aci()
    beam = RectangularBeam(label="B", concrete=concrete, steel_bar=steel, width=25 * cm, height=30 * cm, c_c=35 * mm)
    beam.design([Forces(label="ULS", M_y=62.5 * kNm, V_z=150 * kN)])

    assert beam.reinforcement.transverse.n_legs == 3
    assert beam.shear_design.n_stirrups == 1.5
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}
    assert beam.warnings == ()


def test_a_section_that_needs_four_legs_keeps_four() -> None:
    """Three gaps: four legs, as before."""
    concrete, steel = _aci()
    beam = RectangularBeam(label="W", concrete=concrete, steel_bar=steel, width=50 * cm, height=60 * cm, c_c=25 * mm)
    from mento.rebar import Rebar

    assert Rebar(beam).min_legs_along_width(10 * mm, 20 * cm) == 4


@pytest.mark.parametrize(
    ("width", "height", "forces"),
    [
        (40, 30, [Forces(label="C1", M_y=161.28 * kNm, V_z=96 * kN)]),
        (
            50,
            70,
            [Forces(label="C1", M_y=1433.6 * kNm, V_z=704 * kN), Forces(label="C2", M_y=-860.16 * kNm, V_z=704 * kN)],
        ),
    ],
)
def test_a_cage_that_details_on_four_legs_is_not_traded_for_three_that_do_not(
    width: int, height: int, forces: list
) -> None:
    """Three legs were the lighter stirrups here, and their cage could not be detailed; four details cleanly.

    The design tries the other parity when its round does not come out clean.
    """
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B", concrete=concrete, steel_bar=steel, width=width * cm, height=height * cm, c_c=35 * mm
    )
    beam.design(forces)

    assert beam.reinforcement.transverse.n_legs == 4
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}
    assert beam.warnings == ()


# --- #225 -----------------------------------------------------------------------------


def test_en_design_within_delta_when_a_pair_exists() -> None:
    """#225: delta = 0.85, 20x30 under -62.5/+50 kN·m: both faces within x_u/d <= 0.328."""
    beam = RectangularBeam(
        label="B",
        concrete=Concrete_EN_1992_2004(name="C25/30", f_c=25 * MPa),
        steel_bar=SteelBar(name="B500S", f_y=500 * MPa),
        width=20 * cm,
        height=30 * cm,
        c_c=35 * mm,
    )
    beam.design([Forces(label="M-", M_y=-62.5 * kNm, V_z=100 * kN), Forces(label="M+", M_y=50 * kNm, V_z=100 * kN)])

    assert "x_u_above_redistribution_limit" not in [w.code for w in beam.warnings]
    assert _redistribution_shortfall_EN_1992_2004(beam, ("bot", "top")) == {}
    assert max(max(c.top.DCR, c.bottom.DCR) for c in beam.flexure_checks) <= 1.0


# --- #226 is covered in test_design_warnings.py -------------------------------------------

# --- #227 -----------------------------------------------------------------------------


def _symmetric_beam(**settings: object) -> RectangularBeam:
    concrete, steel = _aci()
    return RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=30 * cm,
        height=60 * cm,
        c_c=35 * mm,
        settings=BeamSettings(unit_system="metric", minimum_longitudinal_diameter=12 * mm, **settings),
    )


_REVERSING = [Forces(label="M+", M_y=40 * kNm, V_z=50 * kN), Forces(label="M-", M_y=-70 * kNm, V_z=50 * kN)]


def test_symmetric_faces_lay_one_layout_on_both_faces() -> None:
    beam = _symmetric_beam(symmetric_faces=True)
    beam.design(_REVERSING)

    assert beam.reinforcement.top.layers == beam.reinforcement.bottom.layers
    assert max(max(c.top.DCR, c.bottom.DCR) for c in beam.flexure_checks) <= 1.0
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}
    assert beam.warnings == ()
    # No alternative is offered: each would change one face only.
    assert len(beam.flexure_design.bottom.options) == 1
    assert len(beam.flexure_design.top.options) == 1


def test_symmetric_faces_under_a_one_way_moment() -> None:
    """A tie beam bent one way: the bars the moment asks for, on both faces."""
    beam = _symmetric_beam(symmetric_faces=True)
    beam.design([Forces(label="M+", M_y=150 * kNm, V_z=60 * kN)])

    assert beam.reinforcement.top.layers == beam.reinforcement.bottom.layers
    assert beam.flexure_checks[0].bottom.DCR <= 1.0
    assert beam.verification_status["resistance"] == "passed"


def test_symmetric_faces_on_a_section_too_small_stays_tension_controlled() -> None:
    """A section no layout carries: the closest within §9.3.3.1, not a heavier one past it."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=20 * cm,
        height=30 * cm,
        c_c=35 * mm,
        settings=BeamSettings(symmetric_faces=True),
    )
    beam.design([Forces(label="M+", M_y=72 * kNm, V_z=24 * kN), Forces(label="M-", M_y=-93.6 * kNm, V_z=24 * kN)])

    codes = {w.code for w in beam.warnings}
    assert beam.reinforcement.top.layers == beam.reinforcement.bottom.layers
    assert "not_tension_controlled" not in codes
    assert "section_too_small_for_moment" in codes


def test_without_symmetric_faces_nothing_changes() -> None:
    beam = _symmetric_beam()
    beam.design(_REVERSING)

    assert _bars(beam.reinforcement.top) == "2Ø16 + 1Ø12"
    assert _bars(beam.reinforcement.bottom) == "2Ø12 + 1Ø12"


# --- #228 -----------------------------------------------------------------------------


def test_min_bars_per_face_puts_credited_bars_on_a_face_no_moment_pulls() -> None:
    beam = _symmetric_beam(min_bars_per_face=2)
    beam.design([Forces(label="M+", M_y=80 * kNm, V_z=50 * kN)])

    top = beam.reinforcement.top
    assert top.n_bars >= 2
    assert all(layer.d_b >= 12 * mm for layer in top.layers)
    # Credited: the check reads them, and the detailer adds no mounting bar in their place.
    assert beam._A_s_top == top.A_s
    assert beam.detailing_geometry.mounting_bars == ()
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}


def test_min_bars_per_face_keeps_the_bottom_floor_when_it_is_more() -> None:
    """Shear alone: 2Ø12 = 2.26 cm² on top, and 1.8‰ of 30x60 = 3.24 cm² below."""
    beam = _symmetric_beam(min_bars_per_face=2)
    beam.design([Forces(label="V", V_z=50 * kN)])

    assert _bars(beam.reinforcement.top) == "2Ø12"
    assert beam.reinforcement.bottom.A_s.to("cm**2").magnitude >= 3.24


def test_min_bars_per_face_zero_changes_nothing() -> None:
    beam = _symmetric_beam()
    beam.design([Forces(label="M+", M_y=80 * kNm, V_z=50 * kN)])

    assert beam.reinforcement.top.layers == ()


def test_min_bars_per_face_that_do_not_fit_leave_as_many_as_fit() -> None:
    """Four bars do not fit a 20 cm web beside the vibrator: the design lays as many as do, and passes."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=20 * cm,
        height=30 * cm,
        c_c=35 * mm,
        settings=BeamSettings(min_bars_per_face=4),
    )
    beam.design([Forces(label="M+", M_y=14.4 * kNm, V_z=96 * kN), Forces(label="M-", M_y=-18.72 * kNm, V_z=96 * kN)])

    assert beam.reinforcement.top.n_bars >= 3
    assert beam.reinforcement.bottom.n_bars >= 3
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}


@pytest.mark.parametrize("value", [-1, 1.5, True, 13])
def test_min_bars_per_face_is_validated(value: object) -> None:
    with pytest.raises(ValueError, match="min_bars_per_face"):
        BeamSettings(min_bars_per_face=value)


def test_symmetric_faces_is_validated() -> None:
    with pytest.raises(ValueError, match="symmetric_faces"):
        BeamSettings(symmetric_faces="yes")


# --- #229 -----------------------------------------------------------------------------


def _one_layer_beam(max_layers: int | None) -> RectangularBeam:
    concrete, steel = _aci()
    extra = {} if max_layers is None else {"max_layers": max_layers}
    return RectangularBeam(
        label="B", concrete=concrete, steel_bar=steel, width=25 * cm, height=50 * cm, c_c=35 * mm, **extra
    )


def test_max_layers_one_keeps_every_face_in_one_layer() -> None:
    """Where one layer carries the moments, a design held to one layer passes with it on both faces."""
    one = _one_layer_beam(1)
    forces = [Forces(label="M+", M_y=180 * kNm, V_z=80 * kN), Forces(label="M-", M_y=-120 * kNm, V_z=80 * kN)]
    one.design(forces)

    assert one._n3_b == 0 and one._n4_b == 0
    assert one._n3_t == 0 and one._n4_t == 0
    assert one.verification_status == {"resistance": "passed", "detailing": "passed"}


def test_max_layers_one_ends_a_moment_no_layer_carries_as_a_short_design() -> None:
    """260 kN·m in 25x50: no single layer fits more than 2Ø32, and the design says it is short."""
    beam = _one_layer_beam(1)
    beam.design([Forces(label="M+", M_y=260 * kNm, V_z=80 * kN)])

    assert beam._n3_b == 0 and beam._n4_b == 0
    assert "As_below_required" in {w.code for w in beam.warnings}


def test_max_layers_defaults_to_the_settings() -> None:
    """Left out, a beam takes BeamSettings.max_layers (4); given, its own limit outranks it."""
    beam = _one_layer_beam(None)
    assert beam.max_layers is None
    assert beam._max_layers() == 4
    beam.design([Forces(label="M+", M_y=260 * kNm, V_z=80 * kN)])
    assert beam._n3_b == 2

    concrete, steel = _aci()
    own = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=25 * cm,
        height=50 * cm,
        c_c=35 * mm,
        settings=BeamSettings(max_layers=4),
        max_layers=2,
    )
    assert own._max_layers() == 2


@pytest.mark.parametrize("value", [0, 5, True, 1.5])
def test_max_layers_is_validated(value: int) -> None:
    with pytest.raises(ValueError, match="max_layers"):
        _one_layer_beam(value)


# --- second review --------------------------------------------------------------------


def test_min_bars_per_face_never_trades_strength_for_bar_count() -> None:
    """Five bars fit the 25 cm web only as Ø10, too thin for 200 kN·m: fewer bars that carry it."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=25 * cm,
        height=50 * cm,
        c_c=35 * mm,
        settings=BeamSettings(min_bars_per_face=5),
    )
    beam.design([Forces(label="M+", M_y=200 * kNm, V_z=40 * kN)])

    assert beam.flexure_checks[0].bottom.DCR <= 1.0
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}


def test_a_four_leg_cage_is_kept_over_three_the_detailer_would_change() -> None:
    """Three legs passed, with the detailer proposing four for the compression bars; four detail cleanly."""
    concrete, steel = _aci()
    beam = RectangularBeam(label="B", concrete=concrete, steel_bar=steel, width=60 * cm, height=40 * cm, c_c=35 * mm)
    beam.design([Forces(label="M+", M_y=346.8 * kNm, V_z=204 * kN), Forces(label="M-", M_y=-450.8 * kNm, V_z=204 * kN)])

    assert beam.reinforcement.transverse.n_legs == 4
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}
    assert beam.warnings == ()


def test_symmetric_faces_with_no_moment_keep_the_bottom_floor() -> None:
    """Shear alone: both faces carry at least the 1.8‰ of b·h a design lays on a bare bottom (3.24 cm²)."""
    beam = _symmetric_beam(symmetric_faces=True)
    beam.design([Forces(label="V", V_z=60 * kN)])

    assert beam.reinforcement.top.layers == beam.reinforcement.bottom.layers
    assert beam.reinforcement.bottom.A_s.to("cm**2").magnitude >= 0.0018 * 30 * 60


def test_settings_validate_a_value_set_later_and_keep_their_units() -> None:
    settings = BeamSettings()
    with pytest.raises(ValueError, match="min_bars_per_face"):
        settings.min_bars_per_face = -3
    # Metric settings on a US customary beam: the mounting bar keeps its 8 mm, as the other fields do.
    from mento.units import inch, psi

    RectangularBeam(
        label="B",
        concrete=Concrete_ACI_318_19(name="C4", f_c=4000 * psi),
        steel_bar=SteelBar(name="G60", f_y=60000 * psi),
        width=12 * inch,
        height=20 * inch,
        c_c=1.5 * inch,
        settings=settings,
    )
    assert settings.mounting_bar_diameter == 8 * mm


# --- #230 -----------------------------------------------------------------------------


def _cirsoc_30x40(target: float) -> RectangularBeam:
    return RectangularBeam(
        label="B",
        concrete=Concrete_CIRSOC_201_25(name="H25", f_c=25 * MPa),
        steel_bar=SteelBar(name="ADN420", f_y=420 * MPa),
        width=30 * cm,
        height=40 * cm,
        c_c=35 * mm,
        settings=BeamSettings(unit_system="metric", minimum_longitudinal_diameter=12 * mm, target_DCR=target),
    )


def test_a_target_dcr_does_not_raise_the_relieved_minimum() -> None:
    """#230: at 0.95 the top keeps 2Ø12 (DCR 0.72); designing for M/0.95 gave it a third bar."""
    beam = _cirsoc_30x40(0.95)
    beam.design([Forces(label="M-", M_y=-21.3 * kNm, V_z=40 * kN), Forces(label="M+", M_y=24.2 * kNm, V_z=40 * kN)])

    assert _bars(beam.reinforcement.top) == "2Ø12"
    assert max(max(c.top.DCR, c.bottom.DCR) for c in beam.flexure_checks) <= 0.95
    assert "As_below_min" not in [w.code for w in beam.warnings]


@pytest.mark.parametrize(
    "concrete", [Concrete_ACI_318_19(name="C25", f_c=25 * MPa), Concrete_EN_1992_2004(name="C25", f_c=25 * MPa)]
)
@pytest.mark.parametrize("M", [150, 250])
def test_a_target_dcr_keeps_every_face_at_or_below_it(concrete: object, M: float) -> None:
    """Moments that a default design carries at a DCR past 0.9 end at 0.9 or below."""
    steel = SteelBar(name="B500", f_y=500 * MPa)
    forces = [Forces(label="M+", M_y=M * kNm, V_z=80 * kN), Forces(label="M-", M_y=-0.6 * M * kNm, V_z=80 * kN)]
    beam = RectangularBeam(
        label="B",
        concrete=concrete,  # type: ignore[arg-type]
        steel_bar=steel,
        width=25 * cm,
        height=50 * cm,
        c_c=35 * mm,
        settings=BeamSettings(target_DCR=0.9),
    )
    beam.design(forces)

    assert max(max(c.top.DCR, c.bottom.DCR) for c in beam.flexure_checks) <= 0.9
    assert beam.verification_status["resistance"] == "passed"


def test_the_default_target_dcr_changes_nothing() -> None:
    assert BeamSettings().target_DCR == 1.0
    default, explicit = (
        _cirsoc_30x40(1.0),
        RectangularBeam(
            label="B",
            concrete=Concrete_CIRSOC_201_25(name="H25", f_c=25 * MPa),
            steel_bar=SteelBar(name="ADN420", f_y=420 * MPa),
            width=30 * cm,
            height=40 * cm,
            c_c=35 * mm,
            settings=BeamSettings(unit_system="metric", minimum_longitudinal_diameter=12 * mm),
        ),
    )
    forces = [Forces(label="M+", M_y=60 * kNm, V_z=40 * kN)]
    default.design(forces)
    explicit.design(forces)
    assert default.reinforcement == explicit.reinforcement


@pytest.mark.parametrize("value", [0, -0.5, 1.2, True, "0.9"])
def test_target_dcr_is_validated(value: object) -> None:
    with pytest.raises(ValueError, match="target_DCR"):
        BeamSettings(target_DCR=value)


# --- #231 -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("N", "code", "spanish"),
    [
        (300, "axial_compression_not_in_flexure", "de compresión"),
        (-300, "axial_tension_not_in_flexure", "de tracción"),
    ],
)
def test_an_axial_force_left_out_of_flexure_is_an_alert(N: float, code: str, spanish: str) -> None:
    """#231: N_x reaches only the shear; the flexure says it designed for simple flexure, an alert that changes no status."""
    import mento

    concrete, steel = _aci()
    beam = RectangularBeam(label="B", concrete=concrete, steel_bar=steel, width=30 * cm, height=50 * cm, c_c=35 * mm)
    beam.design([Forces(label="ULS", N_x=N * kN, M_y=60 * kNm, V_z=40 * kN)])

    warning = next(w for w in beam.warnings if w.code == code)
    assert warning.values["value"] == abs(N) * kN
    assert warning.combinations == ("ULS",)
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}
    mento.set_language("es")
    try:
        message = next(w for w in beam.warnings if w.code == code).message
        assert spanish in message and "flexión simple" in message
    finally:
        mento.set_language("en")


def test_no_axial_force_no_warning() -> None:
    concrete, steel = _aci()
    beam = RectangularBeam(label="B", concrete=concrete, steel_bar=steel, width=30 * cm, height=50 * cm, c_c=35 * mm)
    beam.design([Forces(label="ULS", M_y=60 * kNm, V_z=40 * kN)])

    assert not {"axial_tension_not_in_flexure", "axial_compression_not_in_flexure"} & {w.code for w in beam.warnings}


# --- third review ---------------------------------------------------------------------


def test_min_bars_per_face_steps_down_when_its_bars_do_not_close() -> None:
    """Three bars on a 20 cm web fit only as Ø12 and Ø16 in two layers, short of the moment: two that close."""
    concrete, steel = _aci()
    forces = [Forces(label="M+", M_y=72 * kNm, V_z=24 * kN), Forces(label="M-", M_y=-43.2 * kNm, V_z=24 * kN)]
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=20 * cm,
        height=30 * cm,
        c_c=35 * mm,
        settings=BeamSettings(min_bars_per_face=3),
    )
    beam.design(forces)

    assert max(max(c.top.DCR, c.bottom.DCR) for c in beam.flexure_checks) <= 1.0
    assert beam.verification_status["resistance"] == "passed"


@pytest.mark.parametrize("d_b", [10, 20])
def test_min_bars_per_face_lays_exactly_that_many(d_b: int) -> None:
    """Five bars' area is asked a hair under, so round-off does not turn five bars into six."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=50 * cm,
        height=60 * cm,
        c_c=35 * mm,
        settings=BeamSettings(min_bars_per_face=5, minimum_longitudinal_diameter=d_b * mm),
    )
    beam.design([Forces(label="M+", M_y=150 * kNm, V_z=40 * kN)])

    assert beam.reinforcement.top.n_bars == 5


def test_four_legs_with_less_left_pending_are_kept_over_three() -> None:
    """Three legs leave the compression bars pending and the detailer proposing four; four leave only the former."""
    concrete, steel = _aci()
    beam = RectangularBeam(label="B", concrete=concrete, steel_bar=steel, width=50 * cm, height=40 * cm, c_c=35 * mm)
    beam.design([Forces(label="M+", M_y=404.6 * kNm, V_z=170 * kN), Forces(label="M-", M_y=-526 * kNm, V_z=170 * kN)])

    assert beam.reinforcement.transverse.n_legs == 4
    assert "transverse_legs_added_for_compression_support" not in [w.code for w in beam.warnings]


# --- fourth review --------------------------------------------------------------------


def test_a_target_dcr_the_section_cannot_reach_is_warned() -> None:
    """25x40 at 230 kN·m: no layout that fits reaches 0.9; the face says so, and the section still passes."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=25 * cm,
        height=40 * cm,
        c_c=35 * mm,
        settings=BeamSettings(target_DCR=0.9),
    )
    beam.design([Forces(label="M+", M_y=230 * kNm, V_z=60 * kN)])

    warning = next(w for w in beam.warnings if w.code == "target_DCR_not_met")
    assert warning.face == "bottom"
    assert warning.values["DCR"] > 0.9
    assert beam.verification_status["resistance"] == "passed"


def test_round_off_of_an_axial_force_is_not_warned() -> None:
    concrete, steel = _aci()
    beam = RectangularBeam(label="B", concrete=concrete, steel_bar=steel, width=30 * cm, height=50 * cm, c_c=35 * mm)
    beam.design([Forces(label="ULS", N_x=1e-9 * kN, M_y=60 * kNm, V_z=40 * kN)])

    assert not {"axial_tension_not_in_flexure", "axial_compression_not_in_flexure"} & {w.code for w in beam.warnings}


# --- fifth review ---------------------------------------------------------------------


def test_target_dcr_is_not_warned_on_bars_set_by_hand() -> None:
    """A check of bars set by hand was never asked for the target: 3Ø16 at DCR 0.97 is not 'unreachable'."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=30 * cm,
        height=50 * cm,
        c_c=35 * mm,
        settings=BeamSettings(target_DCR=0.8),
    )
    beam.set_longitudinal_rebar_bot(3, 16 * mm)
    beam.set_transverse_rebar(1, 8 * mm, 15 * cm)
    beam.check([Forces(label="C1", M_y=95 * kNm, V_z=40 * kN)])

    assert "target_DCR_not_met" not in [w.code for w in beam.warnings]


def test_a_failed_cage_keeps_the_design_rounds_going() -> None:
    """CIRSOC 25x40: the first round's cage cannot be detailed; one more round details cleanly."""
    beam = RectangularBeam(
        label="B",
        concrete=Concrete_CIRSOC_201_25(name="H25", f_c=25 * MPa),
        steel_bar=SteelBar(name="ADN420", f_y=420 * MPa),
        width=25 * cm,
        height=40 * cm,
        c_c=35 * mm,
    )
    beam.design([Forces(label="M+", M_y=144.5 * kNm, V_z=85 * kN), Forces(label="M-", M_y=-86.7 * kNm, V_z=85 * kN)])

    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}


def test_target_dcr_warning_is_the_designs_verdict_on_its_own_forces() -> None:
    """Designed at 100 kN·m within 0.8; a later check at 118 kN·m does not say the design missed it."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=30 * cm,
        height=50 * cm,
        c_c=35 * mm,
        settings=BeamSettings(target_DCR=0.8),
    )
    beam.design([Forces(label="C1", M_y=100 * kNm, V_z=40 * kN)])
    assert "target_DCR_not_met" not in [w.code for w in beam.warnings]
    beam.check([Forces(label="C2", M_y=118 * kNm, V_z=40 * kN)])
    assert "target_DCR_not_met" not in [w.code for w in beam.warnings]


def test_target_dcr_is_not_warned_on_a_section_past_dcr_one() -> None:
    """A 100x12 slab strip at DCR past 1 says As_below_required, not that it missed a target."""
    from mento import OneWaySlab

    concrete, steel = _aci()
    slab = OneWaySlab(
        label="S",
        concrete=concrete,
        steel_bar=steel,
        width=100 * cm,
        height=12 * cm,
        c_c=25 * mm,
        settings=BeamSettings(target_DCR=0.5),
    )
    slab.design([Forces(label="C1", M_y=60 * kNm, V_z=10 * kN)])

    codes = [w.code for w in slab.warnings]
    assert max(max(c.top.DCR, c.bottom.DCR) for c in slab.flexure_checks) > 1.0
    assert "target_DCR_not_met" not in codes


def test_target_dcr_warning_survives_a_check_of_the_designed_forces() -> None:
    """design() then check() on the same forces, the usual notebook sequence, keeps the design's verdict."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=25 * cm,
        height=40 * cm,
        c_c=35 * mm,
        settings=BeamSettings(target_DCR=0.9),
    )
    forces = [Forces(label="M+", M_y=230 * kNm, V_z=60 * kN)]
    beam.design(forces)
    beam.check(forces)

    assert "target_DCR_not_met" in [w.code for w in beam.warnings]


def test_target_dcr_warning_is_judged_again_on_the_section_as_it_is() -> None:
    """A check of the designed moments re-judges: in any order, with the target now set, and dropped for others."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=25 * cm,
        height=40 * cm,
        c_c=35 * mm,
        settings=BeamSettings(target_DCR=0.9),
    )
    a, b = Forces(label="A", M_y=230 * kNm, V_z=60 * kN), Forces(label="B", M_y=-120 * kNm, V_z=60 * kN)
    beam.design([a, b])
    beam.check([b, a])
    warning = next(w for w in beam.warnings if w.code == "target_DCR_not_met")
    assert warning.values["DCR"] == pytest.approx(max(c.bottom.DCR for c in beam.flexure_checks), abs=1e-3)

    beam.settings.target_DCR = 1.0  # type: ignore[union-attr]
    beam.check([a, b])
    assert "target_DCR_not_met" not in [w.code for w in beam.warnings]

    beam.settings.target_DCR = 0.9  # type: ignore[union-attr]
    beam.check([a, b])
    assert "target_DCR_not_met" in [w.code for w in beam.warnings]
    beam.check([Forces(label="C", M_y=100 * kNm, V_z=60 * kN)])
    assert "target_DCR_not_met" not in [w.code for w in beam.warnings]


def _target_beam(target: float) -> RectangularBeam:
    concrete, steel = _aci()
    return RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=25 * cm,
        height=40 * cm,
        c_c=35 * mm,
        settings=BeamSettings(target_DCR=target),
    )


_TARGET_FORCES = [Forces(label="A", M_y=230 * kNm, V_z=60 * kN), Forces(label="B", M_y=-120 * kNm, V_z=60 * kN)]


def test_target_dcr_is_dropped_for_bars_set_by_hand_after_a_design() -> None:
    beam = _target_beam(0.9)
    beam.design(_TARGET_FORCES)
    beam.set_longitudinal_rebar_bot(n1=2, d_b1=25 * mm, n2=1, d_b2=25 * mm, n3=2, d_b3=25 * mm)
    beam.check(_TARGET_FORCES)

    assert "target_DCR_not_met" not in [w.code for w in beam.warnings]


def test_a_stricter_target_than_the_design_ran_at_is_not_judged() -> None:
    beam = _target_beam(1.0)
    beam.design(_TARGET_FORCES)
    beam.settings.target_DCR = 0.5  # type: ignore[union-attr]
    beam.check(_TARGET_FORCES)

    assert "target_DCR_not_met" not in [w.code for w in beam.warnings]


def test_target_dcr_is_judged_on_the_stirrup_the_shear_design_moved() -> None:
    """design_flexure, then a shear design that moves the stirrup: the check judges the DCR as it is now."""
    beam = _target_beam(0.9)
    beam.design_flexure(_TARGET_FORCES)
    beam.design_shear([Forces(label="V", V_z=300 * kN)])
    beam.check_flexure(_TARGET_FORCES)

    fresh = max(c.bottom.DCR for c in beam.flexure_checks)
    found = [w for w in beam.warnings if w.code == "target_DCR_not_met"]
    if fresh > 0.9:
        assert found and found[0].values["DCR"] == pytest.approx(fresh, abs=1e-3)
    else:
        assert not found


def test_symmetric_faces_on_a_section_no_layout_fits_keeps_the_design_as_is() -> None:
    """A 12 cm web held to Ø25 and over: nothing fits beside the vibrator, and the design says so as without the option."""
    concrete, steel = _aci()
    forces = [Forces(label="M+", M_y=30 * kNm, V_z=20 * kN), Forces(label="M-", M_y=-20 * kNm, V_z=20 * kN)]
    codes = []
    for symmetric in (False, True):
        beam = RectangularBeam(
            label="B",
            concrete=concrete,
            steel_bar=steel,
            width=12 * cm,
            height=40 * cm,
            c_c=25 * mm,
            settings=BeamSettings(symmetric_faces=symmetric, minimum_longitudinal_diameter=25 * mm),
        )
        beam.design(forces)
        codes.append({w.code for w in beam.warnings})
    assert "bars_do_not_fit" in codes[1]
    assert codes[0] == codes[1]


def test_the_shear_design_lays_the_legs_the_compression_bars_need() -> None:
    """ACI 40x40 at 231.2 kN·m: the shear asks for two legs, the compression bars a crosstie; three are designed.

    The shear design runs after the flexure to see this: the stirrups are searched again from the legs the
    cage detailer places for the compression bars (§9.7.6.4.3), so A_v counts them and nothing is proposed.
    """
    concrete, steel = _aci()
    beam = RectangularBeam(label="B", concrete=concrete, steel_bar=steel, width=40 * cm, height=40 * cm, c_c=35 * mm)
    beam.design([Forces(label="A", M_y=231.2 * kNm, V_z=136 * kN)])

    assert beam.reinforcement.transverse.n_legs == 3
    assert "transverse_legs_added_for_compression_support" not in [w.code for w in beam.warnings]
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}


def test_a_symmetric_layout_no_cage_can_brace_is_left_for_the_next() -> None:
    """ACI 40x50 at 484 kN·m: 5Ø32 a face cannot be braced at any count of legs; the design moves on."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=40 * cm,
        height=50 * cm,
        c_c=35 * mm,
        settings=BeamSettings(symmetric_faces=True),
    )
    beam.design([Forces(label="A", M_y=484 * kNm, V_z=88 * kN)])

    assert beam.reinforcement.top.layers == beam.reinforcement.bottom.layers
    assert beam.verification_status["detailing"] != "failed"
    assert "cage_detailing_infeasible" not in [w.code for w in beam.warnings]


def test_min_bars_per_face_no_cage_can_brace_steps_down() -> None:
    """ACI 30x30 at 108 kN·m with four bars a face: no cage braces them as compression steel; fewer do."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=30 * cm,
        height=30 * cm,
        c_c=35 * mm,
        settings=BeamSettings(min_bars_per_face=4),
    )
    beam.design([Forces(label="A", M_y=108 * kNm, V_z=144 * kN)])

    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}
    assert beam.warnings == ()


def test_a_round_put_back_from_its_snapshot_is_the_section_it_was() -> None:
    """The snapshot of a round holds through the rounds after it, what they change in place included."""
    concrete, steel = _aci()
    forces = [Forces(label="ULS", M_y=62.5 * kNm, V_z=150 * kN)]
    beam = RectangularBeam(label="B", concrete=concrete, steel_bar=steel, width=25 * cm, height=30 * cm, c_c=35 * mm)
    beam.design(forces)
    assert beam.reinforcement.transverse.n_legs == 3
    before = (beam.reinforcement, beam.flexure_design, beam.shear_design, beam.warnings, beam._d_bot)

    snapshot = beam._round_snapshot()
    beam._infeasible_faces.add("bot")
    beam._short_faces["bot"] = (2 * cm**2, 1 * cm**2)
    beam._design_shear_with_parity(forces, 0)
    assert beam.reinforcement.transverse.n_legs == 4

    beam._restore_round(snapshot)
    assert (beam.reinforcement, beam.flexure_design, beam.shear_design, beam.warnings, beam._d_bot) == before


@pytest.mark.parametrize(("height", "M", "V"), [(30, 100.8, 120), (30, 79.2, 120), (40, 238.43, 170)])
def test_symmetric_faces_never_trade_strength_for_a_cage(height: int, M: float, V: float) -> None:
    """A round whose bars carry the moment but whose cage cannot be built is put back as it was, not lighter.

    The rounds after it leave that layout out and fall short; the design keeps the round that carried the
    moment, with the cage it could not detail said, rather than bars no round judged.
    """
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=25 * cm,
        height=height * cm,
        c_c=35 * mm,
        settings=BeamSettings(symmetric_faces=True),
    )
    beam.design([Forces(label="A", M_y=M * kNm, V_z=V * kN)])

    assert beam.reinforcement.top.layers == beam.reinforcement.bottom.layers
    assert beam.verification_status["resistance"] == "passed"
    assert "section_too_small_for_moment" not in [w.code for w in beam.warnings]


def test_min_bars_per_face_steps_down_until_a_cage_can_be_built() -> None:
    """ACI 40x50 at 484 kN·m with five bars a face: the rounds step the count down until the cage details."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=40 * cm,
        height=50 * cm,
        c_c=35 * mm,
        settings=BeamSettings(min_bars_per_face=5),
    )
    beam.design([Forces(label="A", M_y=484 * kNm, V_z=88 * kN)])

    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}


def test_legs_whose_cage_cannot_be_built_give_way_to_the_shears_own() -> None:
    """ACI 80x70 under ±2294/1376 kN·m: in a round the stirrups the compression legs call for leave no cage
    the detailer can build; the shear's own legs stand there, and the design ends buildable."""
    concrete, steel = _aci()
    beam = RectangularBeam(label="B", concrete=concrete, steel_bar=steel, width=80 * cm, height=70 * cm, c_c=35 * mm)
    beam.design(
        [Forces(label="A", M_y=2293.76 * kNm, V_z=1126.4 * kN), Forces(label="B", M_y=-1376.26 * kNm, V_z=1126.4 * kN)]
    )

    assert beam.verification_status["resistance"] == "passed"
    assert beam.verification_status["detailing"] != "failed"


# --- four layers (#221) with the options of #227, #228 ----------------------------------


def test_min_bars_per_face_does_not_reach_for_deep_layers() -> None:
    """15x35 at 5 kN·m with three bars a face: three do not fit one layer, so two are laid, not three layers."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=15 * cm,
        height=35 * cm,
        c_c=30 * mm,
        settings=BeamSettings(min_bars_per_face=3),
    )
    beam.design([Forces(label="A", M_y=5 * kNm, V_z=5 * kN)])

    assert beam._n5_b == 0 and beam._n5_t == 0
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}


def test_symmetric_faces_stay_equal_when_deep_layers_are_allowed() -> None:
    """EN 15x35 at 115.76 kN·m, short of the moment: the faces stay equal, as with two layers."""
    beam = RectangularBeam(
        label="B",
        concrete=Concrete_EN_1992_2004(name="C25", f_c=25 * MPa),
        steel_bar=SteelBar(name="B500", f_y=500 * MPa),
        width=15 * cm,
        height=35 * cm,
        c_c=30 * mm,
        settings=BeamSettings(symmetric_faces=True),
    )
    beam.design([Forces(label="A", M_y=115.76 * kNm, V_z=79.4 * kN)])

    assert beam.reinforcement.top.layers == beam.reinforcement.bottom.layers


def test_a_slab_strip_keeps_its_two_layers_whatever_the_project_sets() -> None:
    """BeamSettings(max_layers=1) is the project's beams': a slab strip still takes its second layer."""
    from mento import OneWaySlab

    slab = OneWaySlab(
        label="S",
        concrete=Concrete_EN_1992_2004(name="C25", f_c=25 * MPa),
        steel_bar=SteelBar(name="B500", f_y=500 * MPa),
        width=100 * cm,
        height=30 * cm,
        c_c=30 * mm,
        settings=BeamSettings(max_layers=1, minimum_longitudinal_diameter=10 * mm, max_longitudinal_diameter=12 * mm),
    )
    slab.design([Forces(label="A", M_y=400 * kNm, V_z=50 * kN)])

    assert len(slab.reinforcement.bottom.layers) == 2
    assert slab.flexure_checks[0].bottom.DCR <= 1.0


def test_min_bars_per_face_steps_down_before_a_third_layer() -> None:
    """ACI 18x50 at 120 kN·m with three bars a face: 2Ø25 in one layer, not three layers of Ø12."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=18 * cm,
        height=50 * cm,
        c_c=30 * mm,
        settings=BeamSettings(min_bars_per_face=3),
    )
    beam.design([Forces(label="A", M_y=120 * kNm, V_z=30 * kN)])

    assert beam._n3_b == 0 and beam._n5_b == 0
    assert beam.verification_status == {"resistance": "passed", "detailing": "passed"}


@pytest.mark.parametrize("M", [-200, 200])
def test_symmetric_faces_are_equal_under_a_moment_of_either_sign(M: float) -> None:
    """The bottom's floor is its own, not the compression steel a hogging moment asks of it."""
    concrete, steel = _aci()
    beam = RectangularBeam(
        label="B",
        concrete=concrete,
        steel_bar=steel,
        width=20 * cm,
        height=40 * cm,
        c_c=35 * mm,
        settings=BeamSettings(symmetric_faces=True),
    )
    beam.design([Forces(label="A", M_y=M * kNm, V_z=50 * kN)])

    assert beam.reinforcement.top.layers == beam.reinforcement.bottom.layers
