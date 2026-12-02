from dataclasses import dataclass, field, fields
from typing import Any, ClassVar, Dict

from mento.units import inch, mm

# Sentinel to detect if user passed a value
_NOT_SET = object()

#: The most layers of longitudinal bars a beam face carries. Each layer holds
#: two bar groups -- the corner bars and the bars between them -- so a face is
#: :data:`BAR_GROUPS`, ``n1/d_b1`` and ``n2/d_b2`` nearest the face, ``n3/n4``
#: behind them, then ``n5/n6`` and ``n7/n8``.
MAX_LAYERS = 4
BAR_GROUPS = tuple(range(1, 2 * MAX_LAYERS + 1))


@dataclass
class BeamSettings:
    """
    Settings for beam design with separate metric and imperial defaults.
    Can optionally be initialized with a `Concrete` material to determine the unit system.

    Detailing preferences, not code provisions, with two exceptions that are
    printed identically by ACI 318-19 and CIRSOC 201-25:

    * ``clear_spacing`` -- ACI 318-19 §25.2.1 / CIRSOC 201-25 §25.2.1 ask for
      the greatest of 25 mm (1 in.), d_b and (4/3)*d_agg between parallel bars
      of one layer. The 25 mm here is the first of those three; the bar
      diameter is taken into account where the layer is laid out, and the
      aggregate term is not modelled.
    * ``layers_spacing`` -- ACI 318-19 §25.2.2 / CIRSOC 201-25 §25.2.2 ask for
      at least 25 mm (1 in.) of clear distance between layers.

    The rest have no clause behind them. ``vibrator_size`` is site practice.
    ``stirrup_diameter_ini`` is the stirrup assumed while the effective depth
    is first computed, before a stirrup has been chosen: neither code states a
    minimum stirrup diameter for a beam, and the 8 mm is simply a bar of the
    local catalogue (CIRSOC 201-25 §20.2.1.3, Tabla 20.2.1, which starts at
    6 mm). A design never starts below the smallest stirrup its code's
    catalogue offers, so under ACI 318-19 in metric units, whose catalogue
    starts at 10 mm, it starts at 10 mm; under CIRSOC 201-25 and EN 1992-1-1
    it starts at 8 mm, and the effective depth shifts slightly once the
    stirrup is chosen.
    ``minimum_longitudinal_diameter``, ``max_longitudinal_diameter``,
    ``max_diameter_diff`` and ``max_bars_per_layer`` bound the search, and are
    the engineer's choice.

    ``mounting_bar_diameter`` is a cross-section detailing preference: 8 mm
    in metric units, No. 3 (3/8 in.) in imperial units, or
    ``minimum_longitudinal_diameter`` when that is larger and the mounting
    bar is not given -- the cage takes no mounting bar thinner than that
    minimum. It supplies missing
    supports at stirrup corners; the supplementary bars are recorded in
    ``beam.detailing_geometry.mounting_bars`` and are not credited in strength.
    This preference is not a code minimum.

    ``skin_bar_diameter`` is the smallest diameter mento's skin criterion uses
    (8 mm / No. 3), whatever ``minimum_longitudinal_diameter`` is: that
    minimum is the flexural steel's, and skin bars are not flexural steel.
    ``skin_bar_spacing`` is the most its skin bars are apart
    under a code that prints no spacing for them, EN 1992-1-1 (280 mm / 11 in.);
    see :mod:`mento.skin_reinforcement`.

    Available Parameters with Default Values:
    -----------------------------------------
    Unit system: "metric" or "imperial"

    Metric Defaults:
      - clear_spacing: 25 mm
      - stirrup_diameter_ini: 8 mm
      - vibrator_size: 30 mm
      - layers_spacing: 25 mm
      - max_diameter_diff: 5 mm
      - minimum_longitudinal_diameter: 8 mm
      - max_longitudinal_diameter: 32 mm
      - max_bars_per_layer: 12
      - max_layers: 4
      - design_options: 3
      - min_bars_per_face: 0
      - symmetric_faces: False
      - target_DCR: 1.0

    Imperial Defaults:
      - clear_spacing: 1 inch
      - stirrup_diameter_ini: 3/8 inch
      - vibrator_size: 1.25 inch
      - layers_spacing: 1 inch
      - max_diameter_diff: 0.25 inch
      - minimum_longitudinal_diameter: 3/8 inch
      - max_longitudinal_diameter: 1.693 inch
      - max_bars_per_layer: 12
      - max_layers: 4
      - design_options: 3

    ``max_layers`` is how many layers of bars a design may put on a beam face,
    1 to 4 (:data:`MAX_LAYERS`). The search only reaches past two layers when
    no layout in two carries the area -- a transfer beam, say -- so the
    default changes nothing in a section two layers can reinforce. A slab
    strip keeps to its own limit (two, mirrored) whatever this says, and a
    footing to ``Footing.max_layers``. A beam's own
    ``RectangularBeam(max_layers=...)`` outranks it for that beam.

    ``min_bars_per_face`` (default 0) asks a beam design for at least that
    many bars of at least ``minimum_longitudinal_diameter`` on every face,
    whatever the moment, in the first layer -- as many as fit the width when
    that many do not: ``min_bars_per_face=2`` with
    ``minimum_longitudinal_diameter=12 * mm`` puts at least 2Ø12 on top and
    bottom. They are reported in ``reinforcement`` and credited in strength,
    as compression steel where the face is compressed, and the stirrup
    design lays the legs that brace them. Where no cage can brace that many,
    the design lays one bar fewer per face. A bottom no moment
    pulls still takes the 1.8‰ of the gross section a design gives it when
    that is more. Practice, not a code minimum; slabs and footings ignore it.

    ``symmetric_faces`` (default False) asks a beam design for one layout on
    both faces: the lightest that carries every combination with the face in
    compression counted as compression steel, laid out under the rules of
    both faces (the vibrator's gap of the top, the spacing caps of a face in
    tension). Its alternatives are not offered: each would change one face.
    The face in compression is counted as compression steel, and the
    stirrup design lays the legs that brace it (ACI 318-19 / CIRSOC 201-25
    §9.7.6.4.3); a layout that carries the moments but whose cage cannot be
    built is left, in the next design round, for the next the search ranks.

    ``target_DCR`` (default 1.0) is the flexural DCR a design sizes every
    face to at most: 0.95 keeps a 5 % strength margin. Only strength reads
    it; the minimum steel and its relief (ACI 318-19 / CIRSOC 201-25
    §9.6.1.3) read the real moments, so a margin adds no minimum steel.

    ``design_options`` is how many alternatives a design keeps per group of
    bars -- each face of longitudinal steel and the stirrups -- for
    ``flexure_design.bottom.options``, ``.top.options`` and
    ``shear_design.options``. The first is always the one applied.
    """

    # Class-level default values (documented but not shown in hover)
    _metric_defaults: ClassVar[Dict[str, Any]] = {
        "clear_spacing": 25 * mm,
        "stirrup_diameter_ini": 8 * mm,
        "vibrator_size": 30 * mm,
        "layers_spacing": 25 * mm,
        "max_diameter_diff": 5 * mm,
        "minimum_longitudinal_diameter": 8 * mm,
        "mounting_bar_diameter": 8 * mm,
        "skin_bar_diameter": 8 * mm,
        "skin_bar_spacing": 280 * mm,
        "skin_crack_width": 0.3 * mm,
        "max_longitudinal_diameter": 32 * mm,
        "max_bars_per_layer": 12,
        "max_layers": MAX_LAYERS,
        "design_options": 3,
        "min_bars_per_face": 0,
        "symmetric_faces": False,
        "target_DCR": 1.0,
    }

    _imperial_defaults: ClassVar[Dict[str, Any]] = {
        "clear_spacing": 1 * inch,
        "stirrup_diameter_ini": 3 / 8 * inch,
        "vibrator_size": 1.25 * inch,
        "layers_spacing": 1 * inch,
        "max_diameter_diff": 0.25 * inch,
        "minimum_longitudinal_diameter": 3 / 8 * inch,
        "mounting_bar_diameter": 3 / 8 * inch,
        "skin_bar_diameter": 3 / 8 * inch,
        "skin_bar_spacing": 11 * inch,
        "skin_crack_width": 0.3 * mm,
        "max_longitudinal_diameter": 1.693 * inch,
        "max_bars_per_layer": 12,
        "max_layers": MAX_LAYERS,
        "design_options": 3,
        "min_bars_per_face": 0,
        "symmetric_faces": False,
        "target_DCR": 1.0,
    }

    unit_system: str = "metric"

    clear_spacing: Any = field(default=_NOT_SET)
    stirrup_diameter_ini: Any = field(default=_NOT_SET)
    vibrator_size: Any = field(default=_NOT_SET)
    layers_spacing: Any = field(default=_NOT_SET)
    max_diameter_diff: Any = field(default=_NOT_SET)
    minimum_longitudinal_diameter: Any = field(default=_NOT_SET)
    max_longitudinal_diameter: Any = field(default=_NOT_SET)
    max_bars_per_layer: Any = field(default=_NOT_SET)
    max_layers: Any = field(default=_NOT_SET)
    design_options: Any = field(default=_NOT_SET)
    mounting_bar_diameter: Any = field(default=_NOT_SET)
    # Skin-steel detailing preference, not a code minimum or resistant steel.
    skin_bar_diameter: Any = field(default=_NOT_SET)
    skin_bar_spacing: Any = field(default=_NOT_SET)
    skin_crack_width: Any = field(default=_NOT_SET)
    # Practice preferences of a design, not code provisions (issues #228, #227).
    min_bars_per_face: Any = field(default=_NOT_SET)
    symmetric_faces: Any = field(default=_NOT_SET)
    target_DCR: Any = field(default=_NOT_SET)

    def __post_init__(self) -> None:
        defaults = self._imperial_defaults if self.unit_system == "imperial" else self._metric_defaults

        # A mounting bar not given follows minimum_longitudinal_diameter
        # (issue #223): it is longitudinal steel at the stirrup corners, and
        # the cage refuses one thinner than that minimum. Remembered on the
        # first pass, since a beam runs this again once it knows its units.
        if not hasattr(self, "_mounting_follows_minimum"):
            self._mounting_follows_minimum = self.mounting_bar_diameter is _NOT_SET
            # The defaults the other fields took: a beam in other units does
            # not move them, so it does not move the mounting bar either.
            self._built_unit_system = self.unit_system

        for f in fields(self):
            if not f.init or f.name == "unit_system":
                continue

            current_value = getattr(self, f.name)

            if current_value is _NOT_SET:
                # Past __setattr__: a default is not a value given.
                object.__setattr__(self, f.name, defaults[f.name])

        self._follow_minimum()

        self._validate()

    def _validate(self) -> None:
        """The checks a value set later has to pass as well as one given at construction."""
        if self.max_bars_per_layer < 1:
            raise ValueError("max_bars_per_layer must be at least 1")
        if (
            isinstance(self.max_layers, bool)
            or not isinstance(self.max_layers, int)
            or not 1 <= self.max_layers <= MAX_LAYERS
        ):
            raise ValueError(f"max_layers must be an integer from 1 to {MAX_LAYERS}")
        if isinstance(self.design_options, bool) or not isinstance(self.design_options, int) or self.design_options < 1:
            raise ValueError("design_options must be an integer of at least 1")
        n = self.min_bars_per_face
        if isinstance(n, bool) or not isinstance(n, int) or n < 0 or n > self.max_bars_per_layer:
            raise ValueError("min_bars_per_face must be an integer from 0 to max_bars_per_layer")
        if not isinstance(self.symmetric_faces, bool):
            raise ValueError("symmetric_faces must be True or False")
        t = self.target_DCR
        if isinstance(t, bool) or not isinstance(t, (int, float)) or not 0 < t <= 1:
            raise ValueError("target_DCR must be a number in (0, 1]")

    def _follow_minimum(self) -> None:
        """Put the mounting bar a design was not given at the larger of its default and the longitudinal minimum."""
        if getattr(self, "_mounting_follows_minimum", False) and self.minimum_longitudinal_diameter is not _NOT_SET:
            built = getattr(self, "_built_unit_system", self.unit_system)
            defaults = self._imperial_defaults if built == "imperial" else self._metric_defaults
            object.__setattr__(
                self,
                "mounting_bar_diameter",
                max(defaults["mounting_bar_diameter"], self.minimum_longitudinal_diameter),
            )

    def __setattr__(self, name: str, value: Any) -> None:
        """Keep a mounting bar not given in step with ``minimum_longitudinal_diameter`` changed later.

        Setting ``mounting_bar_diameter`` once the settings exist makes it a
        given value, which no longer follows.
        """
        built = hasattr(self, "_mounting_follows_minimum")
        before = getattr(self, name, _NOT_SET)
        object.__setattr__(self, name, value)
        if not built:
            return  # still being built: __post_init__ settles it
        if name == "mounting_bar_diameter":
            object.__setattr__(self, "_mounting_follows_minimum", False)
        elif name == "minimum_longitudinal_diameter":
            self._follow_minimum()
        elif name in ("min_bars_per_face", "symmetric_faces", "max_bars_per_layer", "design_options", "target_DCR"):
            try:
                self._validate()
            except ValueError:
                object.__setattr__(self, name, before)  # a rejected value leaves the settings as they were
                raise

    def __str__(self) -> str:
        """Returns only the current settings, excluding class defaults."""
        settings_list = []
        for name, value in vars(self).items():
            # Skip private and special attributes, and the unit_system field
            if not name.startswith("_") and name != "unit_system":
                if hasattr(value, "magnitude") and hasattr(value, "units"):  # It's a Quantity
                    settings_list.append(f"{name}: {value.magnitude:.2f} {value.units:~}")
                else:
                    settings_list.append(f"{name}: {value}")
        return "\n".join(settings_list)
