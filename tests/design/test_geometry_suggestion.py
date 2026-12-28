"""``design(suggest_geometry=True)``: a footing says what height it needs, and keeps its own."""

import math
import warnings
from dataclasses import replace

import pytest

from mento.column_section import RectangularColumn
from mento.design_results import DesignNotRunError
from mento.forces import Forces
from mento.i18n import set_language
from mento.material import Concrete_ACI_318_19, Concrete_CIRSOC_201_25, Concrete_EN_1992_2004, SteelBar
from mento.node import Node
from mento.beam import RectangularBeam
from mento.section import Section
from mento.settings import BeamSettings
from mento.shear_wall import ShearWall
from mento.slab import Footing, OneWaySlab
from mento.units import MPa, cm, ft, inch, kip, kN, kNm, ksi, m, mm, psi

#: Shear past what the concrete carries at 50 cm, in every code.
_SHEAR = {"M_y": 500 * kNm, "V_z": 450 * kN}

_CONCRETES = {
    "ACI": (Concrete_ACI_318_19, 420),
    "CIRSOC": (Concrete_CIRSOC_201_25, 420),
    "EN": (Concrete_EN_1992_2004, 500),
}


def _footing(code="ACI", width=200 * cm, height=50 * cm, **kwargs):  # type: ignore[no-untyped-def]
    concrete, f_y = _CONCRETES[code]
    kwargs.setdefault("c_c", 7.5 * cm)
    return Footing(
        label="F",
        concrete=concrete(name="C25", f_c=25 * MPa),
        steel_bar=SteelBar(name="S", f_y=f_y * MPa),
        width=width,
        height=height,
        **kwargs,
    )


def _book(height=32 * inch):  # type: ignore[no-untyped-def]
    """The footing of Wight and MacGregor, Example 15-2, whose thickness the book takes from its shear."""
    footing = Footing(
        label="F",
        concrete=Concrete_ACI_318_19(name="3 ksi", f_c=3000 * psi),
        steel_bar=SteelBar(name="Grade 60", f_y=60 * ksi),
        width=134 * inch,
        height=height,
        c_c=3 * inch,
    )
    return footing, Forces(label="C1", M_y=954 * kip * ft, V_z=204 * kip)


def _design(footing, suggest=True, **force):  # type: ignore[no-untyped-def]
    node = Node(section=footing, forces=[Forces(label="C1", **force)])
    node.design(suggest_geometry=suggest)
    return node


def _codes(section):  # type: ignore[no-untyped-def]
    return [w.code for w in section.warnings]


def _warning(section, code):  # type: ignore[no-untyped-def]
    return next(w for w in section.warnings if w.code == code)


def _geometry(footing):  # type: ignore[no-untyped-def]
    names = (
        "width",
        "height",
        "c_c",
        "edge_cover",
        "bend_clearance",
        "height_step",
        "max_shear_ratio",
        "max_layers",
        "_A_x",
    )
    return {name: str(getattr(footing, name)) for name in names}


def _results(footing):  # type: ignore[no-untyped-def]
    return (
        str(footing.reinforcement),
        repr(footing.flexure_design),
        repr(footing.shear_design),
        repr(footing.flexure_checks),
        repr(footing.shear_checks),
        [(w.code, w.message) for w in footing.warnings],
    )


def test_without_the_option_the_book_footing_still_gets_its_stirrups() -> None:
    footing, force = _book()
    Node(section=footing, forces=[force]).design()
    assert footing.reinforcement.transverse.n_stirrups == 6
    assert footing.shear_design.d_b.to("inch").magnitude == pytest.approx(3 / 8)
    assert footing.shear_design.s_l.to("inch").magnitude == pytest.approx(12)
    assert _codes(footing) == []
    assert footing.geometry_suggestion is None


def test_the_book_footing_is_left_without_stirrups_and_told_its_height() -> None:
    footing, force = _book()
    before = _geometry(footing)
    Node(section=footing, forces=[force]).design(suggest_geometry=True)

    assert _geometry(footing) == before
    assert not footing.reinforcement.transverse.n_legs
    assert footing.shear_design.DCR > 1
    suggestion = footing.geometry_suggestion
    assert suggestion is not None
    values = _warning(footing, "height_not_enough").values
    assert values["h"] == 32 * inch
    assert values["h_suggested"] == suggestion.height
    assert values["DCR_shear"] == footing.shear_design.DCR
    assert values["DCR_flexure"] == footing.flexure_design.DCR
    assert (suggestion.height / (2 * inch)).to("dimensionless").magnitude == pytest.approx(23)

    # ACI 318-19 Table 22.5.5.1 (c) and Eq. (22.5.5.1.3), worked here from the mat suggested.
    def dcr(h: float, layer) -> float:  # type: ignore[no-untyped-def]
        d = h - 3 - layer.d_b.to("inch").magnitude / 2
        rho = layer.A_s.to("inch**2").magnitude / (134 * d)
        size = min(1.0, math.sqrt(2 / (1 + d / 10)))
        return 204e3 / (0.75 * 8 * size * rho ** (1 / 3) * math.sqrt(3000) * 134 * d)

    assert suggestion.shear_design.DCR == pytest.approx(dcr(46, suggestion.reinforcement.bottom.layers[0]), rel=1e-3)
    # The mat is within the 0.6 % the shear may ask for, and says that the shear sets it.
    layer = suggestion.reinforcement.bottom.layers[0]
    d = 46 - 3 - layer.d_b.to("inch").magnitude / 2
    assert layer.A_s.to("inch**2").magnitude / (134 * d) <= 0.006
    assert suggestion.flexure_design.bottom.A_s_raised_from < layer.A_s
    assert footing.flexure_design.bottom.A_s_raised_from is None
    assert footing.shear_design.DCR == pytest.approx(dcr(32, footing.reinforcement.bottom.layers[0]), rel=1e-3)


@pytest.mark.parametrize(
    "code, force",
    [
        ("ACI", _SHEAR),
        ("CIRSOC", _SHEAR),
        ("EN", _SHEAR),
        ("ACI", {"M_y": 1800 * kNm, "V_z": 100 * kN}),
        ("EN", {"M_y": -1800 * kNm, "V_z": 100 * kN}),
    ],
)
def test_the_height_suggested_verifies_and_one_step_less_does_not(code, force) -> None:  # type: ignore[no-untyped-def]
    height = 50 * cm if force is _SHEAR else 40 * cm
    footing = _footing(code, height=height)
    before = _geometry(footing)
    _design(footing, **force)
    assert _geometry(footing) == before
    suggestion = footing.geometry_suggestion
    assert suggestion is not None
    assert suggestion.height > height

    # Designed again at the height suggested, it asks for no stirrups and lays the same mat.
    built = _footing(code, height=suggestion.height)
    _design(built, **force)
    assert built.geometry_suggestion is None
    assert not {"height_not_enough", "no_height_verifies"} & set(_codes(built))
    assert not built.reinforcement.transverse.n_legs
    assert built.shear_design.DCR <= 1
    assert built.flexure_design.complies
    assert str(built.reinforcement) == str(suggestion.reinforcement)
    assert repr(built.flexure_design) == repr(suggestion.flexure_design)
    assert repr(built.shear_design) == repr(suggestion.shear_design)
    assert not {"As_below_min", "stirrups_required"} & set(_codes(built))

    less = _footing(code, height=suggestion.height - 5 * cm)
    _design(less, **force)
    assert less.shear_design.DCR > 1 or not less.flexure_design.complies
    if less.height > height:
        assert less.geometry_suggestion is not None
        assert less.geometry_suggestion.height.to("cm").magnitude == pytest.approx(suggestion.height.to("cm").magnitude)


@pytest.mark.parametrize("code", ["ACI", "CIRSOC", "EN"])
def test_a_height_that_is_enough_gets_the_design_it_always_got(code) -> None:  # type: ignore[no-untyped-def]
    force = {"M_y": 500 * kNm, "V_z": 300 * kN}
    plain, asked = _footing(code, height=80 * cm), _footing(code, height=80 * cm)
    _design(plain, suggest=False, **force)
    _design(asked, **force)
    assert _results(asked) == _results(plain)
    assert asked.geometry_suggestion is None
    assert _codes(asked) == []


def test_a_height_the_plain_design_carries_without_stirrups_is_enough() -> None:
    """At 135 cm the first mat leaves the shear at DCR 1.003; the design settles on a closer one that carries it."""
    plain, asked = _footing(height=135 * cm), _footing(height=135 * cm)
    _design(plain, suggest=False, **_SHEAR)
    _design(asked, **_SHEAR)
    assert not plain.reinforcement.transverse.n_legs
    assert _results(asked) == _results(plain)
    assert asked.geometry_suggestion is None


def test_the_option_leaves_nothing_behind_for_a_design_without_it() -> None:
    plain, reused = _footing(), _footing()
    _design(plain, suggest=False, **_SHEAR)
    _design(reused, **_SHEAR)
    assert not reused.reinforcement.transverse.n_legs
    reused.node.design()
    assert _results(reused) == _results(plain)
    assert reused.reinforcement.transverse.n_legs
    assert reused.geometry_suggestion is None


def test_it_works_under_every_combination() -> None:
    forces = [Forces(label="A", M_y=500 * kNm, V_z=100 * kN), Forces(label="B", M_y=100 * kNm, V_z=-450 * kN)]
    footing = _footing()
    Node(section=footing, forces=forces).design(suggest_geometry=True)
    suggestion = footing.geometry_suggestion
    assert suggestion is not None
    built = _footing(height=suggestion.height)
    Node(section=built, forces=forces).design(suggest_geometry=True)
    assert not built.reinforcement.transverse.n_legs
    assert max(check.DCR for check in built.shear_checks) <= 1


def test_steel_short_only_of_its_minimum_is_not_helped_by_more_height() -> None:
    """A_s,min = 0.0018·b·h grows with h: the 13Ø32 that fit give 104.5 cm² of the 108 asked at 4 m."""
    footing = _footing(width=150 * cm, height=400 * cm)
    _design(footing, M_y=100 * kNm)
    assert "As_below_min" in _codes(footing)
    assert footing.flexure_design.DCR < 1
    assert footing.geometry_suggestion is None
    assert not {"height_not_enough", "no_height_verifies"} & set(_codes(footing))


def test_no_height_is_suggested_where_the_minimum_would_not_fit_in_it() -> None:
    footing = _footing(width=150 * cm, height=400 * cm)
    _design(footing, M_y=100 * kNm, V_z=3000 * kN)
    assert footing.geometry_suggestion is None
    assert "no_height_verifies" in _codes(footing)


def test_when_no_height_verifies_it_says_so() -> None:
    footing = _footing(width=150 * cm, height=60 * cm)
    _design(footing, M_y=300 * kNm, V_z=4000 * kN)
    assert footing.geometry_suggestion is None
    assert "height_not_enough" not in _codes(footing)
    values = _warning(footing, "no_height_verifies").values
    assert values["h"] == 60 * cm
    assert values["h_max"].to("cm").magnitude == pytest.approx(180)
    assert footing.height == 60 * cm


# ---------------------------------------------------------------------------
# A heavier mat, for the shear
# ---------------------------------------------------------------------------

#: Shear a little past what the concrete carries over the mat of the flexure, at 50 cm.
_A_LITTLE = {
    "ACI": {"M_y": 500 * kNm, "V_z": 300 * kN},
    "CIRSOC": {"M_y": 500 * kNm, "V_z": 300 * kN},
    "EN": {"M_y": 500 * kNm, "V_z": 360 * kN},
}


def _ratio(footing, face="bottom"):  # type: ignore[no-untyped-def]
    layer = getattr(footing.reinforcement, face).layers[0]
    d = footing.height - footing.c_c - layer.d_b / 2
    return (layer.A_s / (footing.width * d)).to("dimensionless").magnitude


@pytest.mark.parametrize("code", ["ACI", "CIRSOC", "EN"])
def test_the_given_height_is_kept_where_a_heavier_mat_carries_the_shear(code) -> None:  # type: ignore[no-untyped-def]
    footing, plain = _footing(code), _footing(code)
    _design(footing, **_A_LITTLE[code])
    _design(plain, suggest=False, **_A_LITTLE[code])

    assert plain.reinforcement.transverse.n_legs
    assert plain.flexure_design.bottom.A_s_raised_from is None
    assert not footing.reinforcement.transverse.n_legs
    assert footing.shear_design.DCR <= 1
    assert footing.flexure_design.complies
    assert footing.geometry_suggestion is None
    assert len(footing.reinforcement.bottom.layers) == 1
    assert _ratio(footing) <= 0.006

    # The result says that the shear sets the mat, and over what.
    assert _codes(footing) == ["mat_raised_for_shear"]
    warning = _warning(footing, "mat_raised_for_shear")
    assert warning.face == "bottom"
    face = footing.flexure_design.bottom
    assert warning.values["A_s"].to("cm**2").magnitude == pytest.approx(face.A_s.to("cm**2").magnitude)
    assert warning.values["A_s_flexure"].to("cm**2").magnitude == pytest.approx(
        face.A_s_raised_from.to("cm**2").magnitude
    )
    assert face.A_s > face.A_s_raised_from >= face.A_s_req * 0.99
    assert face.options[0].A_s == face.A_s
    assert face.options[0].section_DCR == pytest.approx(max(footing.shear_design.DCR, footing.flexure_design.DCR))
    assert footing.verification_status == {"resistance": "passed", "detailing": "passed"}


@pytest.mark.parametrize("code", ["ACI", "EN"])
def test_the_mat_for_the_shear_is_the_lightest_that_carries_it(code) -> None:  # type: ignore[no-untyped-def]
    """Every lighter single layer of the catalogue, set by hand and checked, leaves the shear past the concrete."""
    footing = _footing(code)
    node = _design(footing, **_A_LITTLE[code])
    laid = footing.reinforcement.bottom.A_s
    tried = 0
    for d_b in (12, 16, 20, 25, 32):
        for s in range(10, 31):
            other = _footing(code)
            other.set_slab_longitudinal_rebar_bot(d_b1=d_b * mm, s_b1=s * cm)
            if 0.75 * laid <= other.reinforcement.bottom.A_s < laid * 0.9999:
                tried += 1
                assert max(check.DCR for check in other.shear_check_results(node.forces)) > 1, (d_b, s)
    assert tried > 5


@pytest.mark.parametrize(
    "width, height, forces, steel",
    [
        # Ø20/150 + Ø25/150, 72.45 cm², beside the Ø32 the flexure puts on top; Ø12/140 + Ø25/140 carry it too.
        (150, 80, [(316.3, 353.2), (-1231.4, 125.8)], 60.4),
        # No bottom layer carries it beside the top of the flexure; Ø16/100 on both faces does.
        (300, 40, [(99.0, 502.5), (-578.2, 100.4)], 112.6),
    ],
)
def test_a_thick_bar_opposite_does_not_hide_a_lighter_mat(width, height, forces, steel) -> None:  # type: ignore[no-untyped-def]
    """The shear reads the shallower face, so the bar opposite the short one counts."""
    footing = _footing("EN", width=width * cm, height=height * cm)
    loads = [Forces(label=str(i), M_y=M * kNm, V_z=V * kN) for i, (M, V) in enumerate(forces)]
    Node(section=footing, forces=loads).design(suggest_geometry=True)
    assert footing.geometry_suggestion is None
    assert footing.shear_design.DCR <= 1
    assert footing.flexure_design.complies
    reinforcement = footing.reinforcement
    assert (reinforcement.bottom.A_s + reinforcement.top.A_s).to("cm**2").magnitude <= steel * 1.001


def test_both_faces_are_raised_on_one_module() -> None:
    footing = _footing("CIRSOC", height=60 * cm)
    forces = [Forces(label="A", M_y=500 * kNm, V_z=360 * kN), Forces(label="B", M_y=-300 * kNm, V_z=340 * kN)]
    Node(section=footing, forces=forces).design(suggest_geometry=True)
    assert footing.geometry_suggestion is None
    assert max(check.DCR for check in footing.shear_checks) <= 1
    bottom, top = footing.reinforcement.bottom.layers[0], footing.reinforcement.top.layers[0]
    assert (top.s / bottom.s).to("dimensionless").magnitude in (pytest.approx(1), pytest.approx(2))
    assert {w.face for w in footing.warnings if w.code == "mat_raised_for_shear"} == {"bottom", "top"}


def test_the_mat_of_the_flexure_stays_where_no_mat_carries_both_faces() -> None:
    """Each face has a layer that would carry its shear beside a thin bar, and no mat holds the two at once."""
    footing, plain = _footing(height=40 * cm), _footing(height=40 * cm)
    forces = [Forces(label="A", M_y=200 * kNm, V_z=240 * kN), Forces(label="B", M_y=-650 * kNm, V_z=252 * kN)]
    Node(section=footing, forces=forces).design(suggest_geometry=True)
    plain.design_flexure(forces)
    assert footing.shear_design.DCR > 1
    assert str(footing.reinforcement) == str(plain.reinforcement)
    assert "mat_raised_for_shear" not in _codes(footing)
    assert footing.geometry_suggestion is not None
    assert footing.geometry_suggestion.height > 40 * cm


def test_without_a_moment_the_bottom_is_raised() -> None:
    kept, raised = _footing(max_shear_ratio=0), _footing()
    for footing in (kept, raised):
        _design(footing, M_y=0 * kNm, V_z=280 * kN)
    assert kept.shear_design.DCR > 1
    assert "mat_raised_for_shear" not in _codes(kept)
    assert _warning(raised, "mat_raised_for_shear").face == "bottom"
    assert raised.shear_design.DCR <= 1


def test_a_negative_moment_raises_the_top() -> None:
    footing = _footing()
    _design(footing, M_y=-500 * kNm, V_z=300 * kN)
    assert footing.shear_design.DCR <= 1
    top, bottom = footing.flexure_design.top, footing.flexure_design.bottom
    assert top.A_s > top.A_s_raised_from
    # The bottom of the flexure goes along, a little heavier on the module of the top, and says so as well.
    assert bottom.A_s > bottom.A_s_raised_from


def test_the_ratio_for_the_shear_is_respected_and_configurable() -> None:
    """Less steel allowed is more height; 0 leaves the mat of the flexure at every height."""
    heights = {}
    for ratio in (0.006, 0.004, 0):
        footing = _footing(max_shear_ratio=ratio)
        _design(footing, **_SHEAR)
        suggestion = footing.geometry_suggestion
        assert suggestion is not None
        heights[ratio] = suggestion.height.to("cm").magnitude
        raised = suggestion.flexure_design.bottom.A_s_raised_from
        if ratio:
            assert raised is not None
            built = _footing(max_shear_ratio=ratio, height=suggestion.height)
            _design(built, **_SHEAR)
            assert _ratio(built) <= ratio
        else:
            assert raised is None
    assert heights[0.006] < heights[0.004] < heights[0]


def test_the_ratio_does_not_limit_what_the_flexure_asks_for() -> None:
    force = {"M_y": 1500 * kNm, "V_z": 300 * kN}
    footing, plain = _footing(), _footing()
    _design(footing, **force)
    _design(plain, suggest=False, **force)
    assert _ratio(footing) > 0.006
    assert _results(footing) == _results(plain)

    # Past the limit already, the shear lays nothing more: it is the height that has to grow.
    short = _footing()
    _design(short, M_y=1500 * kNm, V_z=500 * kN)
    assert _ratio(short) > 0.006
    assert short.flexure_design.bottom.A_s_raised_from is None
    assert short.shear_design.DCR > 1
    assert short.geometry_suggestion is not None


def test_the_bars_for_the_shear_are_those_of_the_settings() -> None:
    footing = _footing(settings=BeamSettings(max_longitudinal_diameter=20 * mm))
    _design(footing, **_SHEAR)
    suggestion = footing.geometry_suggestion
    assert suggestion is not None
    assert suggestion.flexure_design.bottom.A_s_raised_from is not None
    assert suggestion.reinforcement.bottom.layers[0].d_b <= 20 * mm


def test_what_the_shear_raised_is_said_while_the_mat_is_on() -> None:
    footing = _footing()
    node = _design(footing, **_A_LITTLE["ACI"])
    node.check()
    assert "mat_raised_for_shear" in _codes(footing)
    node.design_flexure()
    assert "mat_raised_for_shear" not in _codes(footing)
    node.design(suggest_geometry=True)
    footing.set_slab_longitudinal_rebar_bot(d_b1=25 * mm, s_b1=20 * cm)
    assert "mat_raised_for_shear" not in _codes(footing)
    node.check()
    assert footing.flexure_design.bottom.A_s_raised_from is None


@pytest.mark.parametrize("ratio", [-0.001, 1, True, "0.6 %"])
def test_the_ratio_is_a_number_below_one(ratio) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError, match="max_shear_ratio"):
        _footing(max_shear_ratio=ratio)


def test_the_warning_of_the_mat_is_in_spanish_too() -> None:
    footing = _footing()
    _design(footing, **_A_LITTLE["ACI"])
    assert "the shear sets it" in _warning(footing, "mat_raised_for_shear").message
    set_language("es")
    try:
        assert "la fija el corte" in _warning(footing, "mat_raised_for_shear").message
    finally:
        set_language("en")


def test_the_step_is_configurable() -> None:
    coarse = _footing("EN", height_step=40 * cm)
    _design(coarse, **_SHEAR)
    assert coarse.geometry_suggestion is not None
    # 60 cm at the default step of 5 cm: the next multiple of 40.
    assert coarse.geometry_suggestion.height.to("cm").magnitude == pytest.approx(80)


def test_a_height_off_the_step_goes_up_to_the_next_multiple() -> None:
    force = {"M_y": 1800 * kNm, "V_z": 100 * kN}
    footing = _footing(height=47 * cm)
    _design(footing, **force)
    assert footing.geometry_suggestion is not None
    assert footing.geometry_suggestion.height.to("cm").magnitude == pytest.approx(50)


@pytest.mark.parametrize("step, error", [(5, TypeError), (5 * kN, TypeError), (0 * cm, ValueError)])
def test_the_step_is_a_positive_length(step, error) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(error, match="height_step"):
        _footing(height_step=step)


def test_the_height_suggested_leaves_the_depth_the_code_asks_for() -> None:
    """ACI 318-19 §13.3.1.2: 150 mm to the bottom bars. A thin guess is not sent to a height just short of it."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        footing = _footing(width=100 * cm, height=18 * cm)
        _design(footing, M_y=20 * kNm, V_z=90 * kN)
    suggestion = footing.geometry_suggestion
    assert suggestion is not None
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        built = _footing(width=100 * cm, height=suggestion.height)
        _design(built, M_y=20 * kNm, V_z=90 * kN)
    assert built.geometry_suggestion is None


def test_the_depth_warnings_of_a_design_without_stirrups_reach_the_caller() -> None:
    """18 cm less the cover and half a Ø10 leave 10 of the 15 cm of §13.3.1.2: said with the option as without it."""

    def warned(suggest: bool) -> list[tuple[str, type]]:
        with warnings.catch_warnings(record=True) as raised:
            warnings.simplefilter("always")
            footing = _footing(width=100 * cm, height=18 * cm)
            _design(footing, suggest=suggest, M_y=20 * kNm, V_z=20 * kN)
        assert not footing.reinforcement.transverse.n_legs
        return [(str(w.message), w.category) for w in raised]

    asked = warned(True)
    assert asked == warned(False)
    assert any("leaves 10 cm of effective depth" in text and kind is UserWarning for text, kind in asked)


def test_the_depth_with_the_stirrups_left_out_is_not_warned_about() -> None:
    """18 cm less the cover and half a Ø10 leave 10 cm; the 8.95 under a Ø10 stirrup are of a design not kept."""
    with warnings.catch_warnings(record=True) as raised:
        warnings.simplefilter("always")
        _design(_footing(width=100 * cm, height=18 * cm), M_y=20 * kNm, V_z=90 * kN)
    texts = [str(w.message) for w in raised]
    assert texts
    assert not [text for text in texts if " 8.9" in text]

    # Nor raised, where warnings are errors: at 23 cm the footing kept has its 15 cm.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        footing = _footing(width=100 * cm, height=23 * cm)
        _design(footing, M_y=20 * kNm, V_z=90 * kN)
    assert footing.geometry_suggestion is not None


def test_a_design_interrupted_leaves_no_results_of_the_one_it_replaced() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        footing = _footing(width=100 * cm, height=18 * cm)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(UserWarning, match="10 cm of effective depth"):
            _design(footing, M_y=20 * kNm, V_z=90 * kN)
    with pytest.raises(DesignNotRunError):
        footing.shear_design


def test_the_target_dcr_is_asked_of_the_height_too() -> None:
    footing = _footing(height=40 * cm, settings=BeamSettings(target_DCR=0.8))
    _design(footing, M_y=1800 * kNm, V_z=100 * kN)
    assert footing.geometry_suggestion is not None
    assert footing.geometry_suggestion.flexure_design.DCR <= 0.8
    assert _warning(footing, "height_not_enough").values["DCR_flexure_max"] == 0.8


def test_the_settings_of_the_footing_are_not_touched() -> None:
    settings = BeamSettings(max_longitudinal_diameter=20 * mm)
    footing = _footing(settings=settings)
    before = str(settings)
    _design(footing, **_SHEAR)
    assert footing.geometry_suggestion is not None
    assert footing.settings is settings
    assert str(settings) == before


def test_the_suggestion_lasts_while_its_section_and_forces_do() -> None:
    footing = _footing("EN")
    node = _design(footing, **_SHEAR)
    node.check()
    assert "height_not_enough" in _codes(footing)
    assert footing.geometry_suggestion is not None

    # Bars set by hand are another section.
    footing.set_slab_longitudinal_rebar_bot(d_b1=20 * mm, s_b1=15 * cm)
    assert footing.geometry_suggestion is None
    assert "height_not_enough" not in _codes(footing)

    # Other forces are another question.
    other = [Forces(label="C2", M_y=100 * kNm, V_z=50 * kN)]
    for check in ("check_flexure", "check_shear", "flexure_check_results", "shear_check_results"):
        node.design(suggest_geometry=True)
        assert footing.geometry_suggestion is not None
        getattr(footing, check)(other)
        assert footing.geometry_suggestion is None
        assert "height_not_enough" not in _codes(footing)

    # So is another height, the one suggested included.
    node.design(suggest_geometry=True)
    footing.height = footing.geometry_suggestion.height
    node.check()
    assert footing.geometry_suggestion is None
    assert "height_not_enough" not in _codes(footing)
    footing.height = 50 * cm

    # And so are another concrete, another steel and other settings.
    changes = (
        ("concrete", Concrete_EN_1992_2004(name="C60", f_c=60 * MPa)),
        ("steel_bar", SteelBar(name="S400", f_y=400 * MPa)),
        ("max_layers", 2),
        ("max_shear_ratio", 0.004),
        ("settings", replace(footing.settings, max_longitudinal_diameter=16 * mm)),
    )
    for name, value in changes:
        node.design(suggest_geometry=True)
        assert footing.geometry_suggestion is not None
        before = getattr(footing, name)
        setattr(footing, name, value)
        node.check()
        assert footing.geometry_suggestion is None, name
        setattr(footing, name, before)

    # Stirrups designed on their own answer the shear another way.
    node.design(suggest_geometry=True)
    node.design_shear()
    assert footing.reinforcement.transverse.n_legs
    assert footing.geometry_suggestion is None


def test_the_messages_are_in_spanish_too() -> None:
    footing = _footing("EN")
    _design(footing, **_SHEAR)
    none = _footing(width=150 * cm, height=60 * cm)
    _design(none, M_y=300 * kNm, V_z=4000 * kN)
    assert "For these same forces h = 60 cm verifies" in _warning(footing, "height_not_enough").message
    assert "no height up to 180 cm verifies" in _warning(none, "no_height_verifies").message
    set_language("es")
    try:
        assert "verifica h = 60 cm" in _warning(footing, "height_not_enough").message
        assert "ningún canto hasta 180 cm" in _warning(none, "no_height_verifies").message
    finally:
        set_language("en")


def test_the_suggestion_reads_as_a_line() -> None:
    footing = _footing("EN")
    _design(footing, **_SHEAR)
    text = str(footing.geometry_suggestion)
    assert text.startswith("h = 60 cm, bottom: Ø")


def _unsupported():  # type: ignore[no-untyped-def]
    concrete, steel = Concrete_ACI_318_19(name="C25", f_c=25 * MPa), SteelBar(name="S", f_y=420 * MPa)
    base = {"label": "X", "concrete": concrete, "steel_bar": steel, "c_c": 3 * cm}
    return [
        RectangularBeam(width=20 * cm, height=50 * cm, **base),
        OneWaySlab(width=1 * m, height=20 * cm, **base),
        ShearWall(thickness=20 * cm, length=3 * m, height=3 * m, **base),
        RectangularColumn(width=30 * cm, height=30 * cm, **base),
        Section(**base),
    ]


@pytest.mark.parametrize(
    "index, name",
    [(0, "RectangularBeam"), (1, "OneWaySlab"), (2, "ShearWall"), (3, "RectangularColumn"), (4, "Section")],
)
def test_an_element_that_cannot_suggest_says_so(index, name) -> None:  # type: ignore[no-untyped-def]
    section = _unsupported()[index]
    node = Node(section=section, forces=[Forces(label="C1", M_y=20 * kNm, V_z=20 * kN)])
    with pytest.raises(NotImplementedError, match=f"only implemented for Footing: {name}"):
        node.design(suggest_geometry=True)
