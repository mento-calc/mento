"""Spanish punching calculation notes. Read only complete, freshly checked snapshots."""

from __future__ import annotations

from mento.reports.punching_messages import diagnostics

from copy import copy
from io import BytesIO
import math
from pathlib import Path
from typing import Any, TYPE_CHECKING, Sequence

from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from mento._version import __version__
from mento.i18n import translate
from mento.plots.punching_check import _comparable, _corner_labels, _paths, plot_check
from mento.reports.punching import REASONS
from mento.reports.table_style import TableStyle
from mento.results import DocumentBuilder

if TYPE_CHECKING:
    from mento.punching import PunchingNode
    from mento.punching_results import PunchingCheck, PunchingConnection, PunchingRequirement

_NAVY = "15364F"
_TEAL = "006D65"
_GREY = "456076"
_RUST = "A63916"
_METHOD = {
    "slab_axes_v11": "Ejes de losa",
    "principal_axes_421_20": "Ejes principales",
    "coupled_tensor": "Tensor acoplado",
}
_REF = {"column": "Columna", "drop_panel": "Ábaco", "shear_cap": "Cabezal de corte", "reinforcement": "Exterior"}
_CONTROL = {
    "shear_stress": "Corte sin armadura",
    "moment_flexure": "Flexión de la franja, M{axis}",
    "minimum_steel": "Armadura mínima, barras según {axis}",
    "strip": "Flexión y armadura mínima",
}
_STATUS = {"pass": "Cumple", "fail": "No cumple", "incomplete": "Incompleto"}
_RANK = {"pass": 0, "incomplete": 1, "fail": 2}
_FORM = {"rectangular": "Rectangular", "circular": "Circular", "regular_polygon": "Polígono regular"}


def fmt(value: float, digits: int = 3) -> str:
    """Spanish decimal separator, including when the source uses US units."""
    text = f"{value:.{digits}f}"
    if float(text) == 0:
        text = text.lstrip("-")
    return text.replace(".", ",").replace("-", "−")


def _q(value: Any, unit: str, digits: int = 3) -> str:
    return fmt(float(value.to(unit).magnitude), digits)


def _dimension(value: Any, unit: str) -> str:
    """Preserve user-specified dimensions finer than the automatic schedule grid."""
    magnitude = float(value.to(unit).magnitude)
    if magnitude == round(magnitude, 2):
        return fmt(magnitude, 2)
    return str(magnitude).replace(".", ",")


def _point(xy: Any, unit: str, digits: int = 3) -> str:
    return "(" + " / ".join(_q(v, unit, digits) for v in xy) + ")"


def _units(node: PunchingNode) -> tuple[str, str, str, str, str]:
    return (
        ("in", "kip", "kip*ft", "psi", "lbf/ft**2")
        if node.slab.unit_system == "imperial"
        else ("mm", "kN", "kN*m", "MPa", "kPa")
    )


def _field(p: Any, code: str) -> None:
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), code)
    p._p.append(field)


def _math_run(text: str) -> Any:
    r = OxmlElement("m:r")
    t = OxmlElement("m:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    return r


def _math(text: str) -> Any:
    """Small OMML expression made of operators and explicitly subscripted symbols."""
    eq = OxmlElement("m:oMath")
    for token in text.split("|"):
        if "_" not in token:
            eq.append(_math_run(token))
        else:
            symbol, sub = token.split("_", 1)
            item = OxmlElement("m:sSub")
            for tag, value in (("e", symbol), ("sub", sub)):
                part = OxmlElement("m:" + tag)
                part.append(_math_run(value))
                item.append(part)
            eq.append(item)
    return eq


def _control(item: PunchingRequirement) -> str:
    """What a requirement checks, without the direction where it has none."""
    text = _CONTROL[item.name]
    return text.format(axis=item.direction) if item.direction else text.split(",")[0]


def _reason(item: PunchingRequirement) -> str:
    if not item.reason:
        return ""
    text = translate(REASONS[item.reason], "es").removeprefix("Sin verificar: ")
    return text[0].upper() + text[1:]


def _envelope(connection: PunchingConnection) -> list[PunchingRequirement]:
    """The worst combination of each requirement, by status and then by ratio, in the order they were checked."""
    worst: dict[tuple[str, str, str | None], PunchingRequirement] = {}
    for item in connection.requirements:
        if item.status == "not_applicable" or item.name == "corner_method":
            continue
        key = (item.name, item.clause, item.direction)
        kept = worst.get(key)
        if kept is None or (_RANK[item.status], item.DCR or 0.0) > (_RANK[kept.status], kept.DCR or 0.0):
            worst[key] = item
    return list(worst.values())


def _turn(opening: Any) -> str:
    """The angle of a turned opening, counterclockwise."""
    degrees = float(opening.rotation.to("degree").magnitude)
    return f", girada {degrees:.1f}°" if degrees else ""


class PunchingReport:
    """One editable Word report, with optional detail, comparison and layout pages."""

    def __init__(self, title: str) -> None:
        style = TableStyle(
            name="Mento Punzonado",
            header_fill=_NAVY,
            header_color="FFFFFF",
            text_color=_NAVY,
            band_fill="EDF4F6",
            border_color="CBD9DE",
            cell_padding_pt=4.0,
            inside_pt=0.35,
            top_pt=0,
            bottom_pt=0.5,
            header_rule_pt=0,
        )
        self.builder = DocumentBuilder(
            title, font_name="Times New Roman", font_size=12, language="es", table_style=style
        )
        self.builder.set_margins(top=2.15, bottom=2.05, left=2.0, right=2.0)
        self.doc: Any = self.builder.doc
        self.title = title
        self.doc.core_properties.title = title
        self.doc.core_properties.author = "Mento"
        self.doc.core_properties.subject = "Punzonado de losas. Versión para revisión técnica"
        self.doc.core_properties.comments = ""
        self.pages = 0
        for name, size, color in [
            ("Normal", 12, "192E3D"),
            ("Title", 20, _NAVY),
            ("Heading 1", 18, _NAVY),
            ("Heading 2", 13, _TEAL),
            ("Caption", 10, _GREY),
        ]:
            st = self.doc.styles[name]
            st.font.name = "Times New Roman"
            st.font.size = Pt(size)
            st.font.color.rgb = RGBColor.from_string(color)
            st.font.bold = name in ("Title", "Heading 1", "Heading 2")
            st.font.italic = False
            for x in st.element.xpath("./w:pPr/w:pBdr|./w:pPr/w:numPr|./w:pPr/w:ind"):
                x.getparent().remove(x)
            for elem in st.element.xpath("./w:rPr/w:rFonts"):
                for prop in list(elem.attrib):
                    if "theme" in prop.lower():
                        del elem.attrib[prop]
            st.paragraph_format.line_spacing = 1.08
            st.paragraph_format.space_after = Pt(6)
            st.paragraph_format.space_before = Pt(9 if name == "Heading 2" else 0)
        sec = self.doc.sections[0]
        sec.header_distance = sec.footer_distance = Cm(1.05)
        for head, where in [(True, sec.header), (False, sec.footer)]:
            line = where.paragraphs[0]
            line.style = "Normal"
            line.paragraph_format.tab_stops.add_tab_stop(Cm(16.95), WD_TAB_ALIGNMENT.RIGHT)
            line.paragraph_format.space_after = Pt(0)
            self.run(
                line,
                "MENTO    /    ESTRUCTURAS DE HORMIGÓN"
                if head
                else f"Mento {__version__}     Para revisión de ingeniería",
                10,
                _TEAL if head else _GREY,
                head,
            )
            self.run(line, "\tPUNZONADO DE LOSAS" if head else "\tPágina ", 10, _GREY, head)
            if not head:
                _field(line, "PAGE")
                self.run(line, " de ", 10, _GREY)
                _field(line, "NUMPAGES")

    @staticmethod
    def run(p: Any, text: str, size: float, color: str, bold: bool = False) -> Any:
        r = p.add_run(text)
        r.font.name = "Times New Roman"
        r.font.size = Pt(size)
        r.font.color.rgb = RGBColor.from_string(color)
        r.bold = bold
        return r

    def page(self, tag: str, title: str) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.page_break_before = bool(self.pages)
        self.pages += 1
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_after = Pt(4)
        self.run(p, f"{self.pages:02d}    /    {tag.upper()}", 10, _TEAL, True)
        self.doc.add_paragraph(title, style="Title" if self.pages == 1 else "Heading 1")

    def heading(self, text: str) -> None:
        self.doc.add_paragraph(text, style="Heading 2")

    def paragraph(self, text: str, *, note: bool = False) -> None:
        p = self.doc.add_paragraph(text, style="Caption" if note else "Normal")
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.widow_control = True

    def equation(self, text: str) -> None:
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p._p.append(_math(text))

    def table(
        self,
        columns: Sequence[str],
        rows: Sequence[Sequence[str]],
        widths: Sequence[float],
        left: tuple[int, ...] = (0,),
    ) -> None:
        if not rows or len(columns) != len(widths) or any(len(row) != len(columns) for row in rows):
            raise ValueError("Missing or inconsistent table data.")
        tb = self.doc.add_table(rows=len(rows) + 1, cols=len(columns))
        self.builder._apply_table_style(tb, self.builder.table_style_id())
        tb.autofit = False
        sizes = [Cm(16.96 * w / sum(widths)) for w in widths]
        for col, w in zip(tb.columns, sizes, strict=True):
            col.width = w
        for i, (tr, values) in enumerate(zip(tb.rows, [columns, *rows], strict=True)):
            props = tr._tr.get_or_add_trPr()
            props.append(OxmlElement("w:cantSplit"))
            if i == 0:
                props.append(OxmlElement("w:tblHeader"))
            for j, (cell, val) in enumerate(zip(tr.cells, values, strict=True)):
                cell.width = sizes[j]
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                p = cell.paragraphs[0]
                p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.02
                p.paragraph_format.keep_with_next = i == 0
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j in left else WD_ALIGN_PARAGRAPH.RIGHT
                accent = val in ("Supera 1", "No cumple")
                self.run(p, val, 10.5, "FFFFFF" if i == 0 else _RUST if accent else _NAVY, i == 0 or accent)

    def figure(self, fig: Any, caption: str) -> None:
        data = BytesIO()
        fig.savefig(data, format="png", dpi=245, facecolor="white")
        data.seek(0)
        p = self.doc.add_paragraph()
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_after = Pt(0)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        shape = p.add_run().add_picture(data, width=Cm(16.95))
        shape._inline.docPr.set("descr", caption)
        self.paragraph(caption, note=True)

    def check(self, node: PunchingNode, *, compare: bool = False, source: str = "") -> None:
        n = copy(node)
        result = n.check()
        r = result.shear
        assert r is not None
        p = r.section
        assert p
        length, force, moment, stress, pressure = _units(n)
        pair = result.comparison or (n.compare_corner_methods() if compare else None)
        cases = (pair.slab_axes, pair.principal_axes) if pair else (r,)
        self.page("Memoria de cálculo", self.title)
        self._verdict(n, result)
        if pair and pair.different_outcome:
            self.paragraph(
                "El método de esquina cambia el dictamen sin armadura de corte. La demanda supera la resistencia en una de las dos verificaciones. La elección del procedimiento requiere revisión de ingeniería."
            )
        else:
            state = "supera la resistencia" if r.DCR > 1 else "queda dentro de la resistencia"
            self.paragraph(
                f"A corte, la combinación {r.combination or 'sin etiqueta'} {state} de punzonado sin armadura de corte en la sección gobernante. La relación demanda/resistencia (DCR) es {fmt(r.DCR, 5)}."
            )
        self.heading(f"{p.edition}   /   Verificación sin armadura de corte")
        rows = []
        for case in cases:
            s = case.section
            assert s
            rows.append(
                [
                    _METHOD[s.method],
                    case.combination or "Sin etiqueta",
                    _q(case.v_u, stress),
                    _q(case.v_c, stress),
                    fmt(case.DCR, 5),
                    "Supera 1" if case.DCR > 1 else "Hasta 1",
                ]
            )
        self.table(
            ["Método", "Caso", f"Demanda ({stress})", f"φvc ({stress})", "DCR", "Control"],
            rows,
            [3.45, 2.55, 3.25, 2.45, 2.15, 2.4],
            (0, 1),
        )
        overlay = pair is not None and _comparable(pair.slab_axes, pair.principal_axes)
        self.heading("Sección crítica y distribución de tensiones")
        fig = plot_check(n, pair.slab_axes, other=pair.principal_axes) if pair and overlay else plot_check(n, r)
        caption = "O es el centro de la columna y G el del perímetro resistente. La línea verde en planta delimita el contorno que transmite corte."
        if p.active_openings:
            caption += " El trazo discontinuo en planta marca la porción descontada."
        if p.arcs:
            caption += " La extensión del método a arcos es experimental."
        if pair and not overlay:
            caption += (
                f" Se muestra únicamente el resultado en {_METHOD[p.method].lower()}, porque las secciones difieren."
            )
        self.figure(fig, caption)
        self.heading("Lectura del resultado")
        self.paragraph(
            f"Se adopta el máximo valor absoluto de la tensión. Con {_METHOD[p.method].lower()}, el pico firmado es {_q(p.signed_stress, stress)} {stress} en {_point(p.vertex, length)} {length}. La resistencia de diseño ya incluye el factor φ."
        )
        if pair and overlay:
            self.paragraph(
                "Las dos evaluaciones combinan los momentos simultáneamente. Los ejes principales siguen la alternativa basada en ACI 421.1R-20, apéndice B. Se conserva la opción en ejes de losa para comparar con la planilla."
            )
        self._connection(n, result, corner=pair is not None)
        if source:
            self.paragraph(source, note=True)
        self.paragraph(
            "La armadura superior declarada se supone anclada y repartida en toda la franja. Faltan los controles de integridad, anclaje y detalle constructivo.",
            note=True,
        )
        self._actions(n, r)
        if pair and overlay:
            self._corner(n, cases)
        if len(n.punching_checks) > 1 or len(r.section_checks) > 1 or n.openings or n.capital:
            self._levels(n)

    def _verdict(self, n: PunchingNode, result: PunchingConnection) -> None:
        """The whole connection first, so that a shear ratio is not taken for it."""
        item = result.governing
        if item.reason == "corner_methods_differ":
            text = (
                "Dictamen incompleto. Los dos métodos de esquina no coinciden y hay que elegir uno con corner_method."
            )
        else:
            label = n.punching_checks[item.load_index].combination if item.load_index is not None else ""
            where = f"{_control(item)}, combinación {label or 'sin etiqueta'}"
            if item.DCR is not None:
                where += f", con DCR {fmt(item.DCR, 3)}"
            if result.status == "pass":
                text = f"El nudo cumple a corte sin armadura, a flexión y en armadura mínima. Gobierna: {where}."
            elif result.status == "fail":
                text = f"El nudo no cumple sin armadura de corte. Gobierna: {where}."
            else:
                text = f"Dictamen incompleto. Falta verificar: {where}."
            if item.reason:
                text += f" {_reason(item)}."
        p = self.doc.add_paragraph()
        self.run(p, text, 12, _NAVY if result.status == "pass" else _RUST, True)

    def _connection(self, n: PunchingNode, result: PunchingConnection, *, corner: bool) -> None:
        """Every requirement of the connection, by each corner method where none was chosen."""
        area, moment = ("in**2", "kip*ft") if n.slab.unit_system == "imperial" else ("cm**2", "kN*m")
        stress = _units(n)[3]
        reasons: list[str] = []
        self.page("Dictamen", "Controles del nudo")
        for one in result.by_method or (result,):
            if corner and one.method:
                self.heading(_METHOD[one.method])
            rows = []
            for item in _envelope(one):
                unit = {"shear_stress": stress, "moment_flexure": moment}.get(item.name, area)
                shown = unit.replace("**2", "²").replace("*", " ")
                rows.append(
                    [
                        _control(item) + (f" (§{item.clause})" if item.clause else ""),
                        (n.punching_checks[item.load_index].combination if item.load_index is not None else "")
                        or "Sin etiqueta",
                        "—" if item.demand is None else f"{_q(abs(item.demand), unit)} {shown}",
                        "—" if item.capacity is None else f"{_q(item.capacity, unit)} {shown}",
                        "—" if item.DCR is None else fmt(item.DCR, 3),
                        _STATUS[item.status],
                    ]
                )
                if item.reason and f"{_control(item)}. {_reason(item)}." not in reasons:
                    reasons.append(f"{_control(item)}. {_reason(item)}.")
            self.table(
                ["Control", "Caso", "Demanda", "Provisto", "DCR", "Dictamen"], rows, [5.6, 2.2, 3, 3, 1.5, 2.3], (0, 1)
            )
        for text in reasons:
            self.paragraph(text, note=True)

    def _actions(self, n: PunchingNode, r: PunchingCheck) -> None:
        p = r.section
        assert p and p.pressure_area is not None and p.pressure_centroid
        length, force, moment, stress, pressure = _units(n)
        mlabel = moment.replace("*", " ")
        qlabel = "psf" if length == "in" else "kPa"
        assert r.load_index is not None
        f = n.forces[r.load_index]
        col = n.loaded_column
        shape = _FORM[col.shape]
        size = _q(col.b, length, 2)
        if col.shape == "rectangular":
            size += " × " + _q(col.h, length, 2)
            if n.rotation.magnitude:
                size += f" {length} girada {fmt(float(n.rotation.to('degree').magnitude), 2)}°, en"
        else:
            size = "Ø " + size + (f" ({col.sides} lados)" if col.sides else "")
        edges = ", ".join(f"{k} a {_q(v, length, 2)} {length}" for k, v in n.edges.items()) or "sin bordes declarados"
        self.page(
            f"Acciones y resistencia     /     {r.combination or 'Envolvente'}", "De la reacción al perímetro crítico"
        )
        self.paragraph(
            f"Columna {shape.lower()} de {size} {length}. Losa de {_q(n.slab.h, length, 2)} {length} y altura útil media de losa de {_q(n.slab.d_avg, length, 2)} {length}. Bordes medidos desde la cara real, {edges}."
        )
        if p.equivalent_side is not None:
            self.paragraph(f"Cuadrado de igual área de lado {_q(p.equivalent_side, length)} {length}.")
        self.table(
            ["Magnitud", "Valor", "Magnitud", "Valor"],
            [
                ["Perímetro útil", f"{_q(r.b_0, length)} {length}", "Altura útil local", f"{_q(r.d, length)} {length}"],
                ["Centroide G", _point(p.centroid, length), "Centro de carga Q", _point(p.pressure_centroid, length)],
                [
                    "Área cargada",
                    f"{_q(p.pressure_area, length + '**2', 2)} {length}²",
                    "Presión uniforme",
                    f"{_q(f.q_u, pressure, 2)} {qlabel}",
                ],
            ],
            [3.6, 4.8, 3.8, 4.8],
            (0, 2),
        )
        self.paragraph(
            f"Coordenadas (x / y) en {length} desde O. La presión actúa hacia abajo sobre el área cargada. La sección seleccionada se verifica en el contorno de {_REF[p.reference].lower()}.",
            note=True,
        )
        self.heading("Traslado de las acciones a G")
        self.equation("V_net| = |V_z| − |q_u| A")
        self.equation("M_x,G| = |M_x,O| − |V_z| |y_G| − |q_u| A (|y_Q| − |y_G|)")
        self.equation("M_y,G| = |M_y,O| − |V_z| |x_G| − |q_u| A (|x_Q| − |x_G|)")
        self.table(
            ["Referencia", f"V ({force})", f"Mx ({mlabel})", f"My ({mlabel})"],
            [
                ["Columna, O", _q(f.V_z, force, 4), _q(f.M_x, moment, 4), _q(f.M_y, moment, 4)],
                ["Sección, G", _q(p.V_net, force, 4), _q(p.M_x_G, moment, 4), _q(p.M_y_G, moment, 4)],
            ],
            [5, 4, 4, 4],
        )
        self.equation("v_dir| = |V_net| / (|b_0| d)")
        self.paragraph(
            f"El corte directo aporta {_q(p.direct, stress, 4)} {stress}. Los momentos se aplican en G según {p.edition}, §8.4.4.2. El signo positivo de V es ascendente."
        )
        self.heading(f"Resistencia de diseño según la tabla {p.strength_table}")
        concrete: Any = n.slab.concrete
        self.paragraph(
            f"Se toma f′c = {_q(n.slab.concrete.f_c, stress, 2)} {stress}, β = {fmt(p.beta, 3)}, αs = {fmt(p.alpha_s, 0)}, λs = {fmt(p.lambda_s or 0, 4)} y φ = {fmt(concrete.phi_v, 2)}. El factor para hormigón liviano es λ = {fmt(concrete.lambda_factor, 2)}."
        )
        if p.fc_for_vc is not None and p.fc_for_vc < concrete.f_c:
            self.paragraph(
                f"Para calcular la resistencia al corte se limita f′c a {_q(p.fc_for_vc, stress, 2)} {stress}."
            )
        self.table(
            ["Límite", "Expresión", f"φvc ({stress})", "Control"],
            [
                [
                    f"({k})",
                    {"a": "General", "b": "Proporción del apoyo", "c": "Relación entre d y perímetro"}[k],
                    _q(v, stress, 4),
                    "Gobierna" if k in p.governing_rows else "—",
                ]
                for k, v in p.strength_rows
            ],
            [2.3, 7.0, 4.0, 3.7],
            (0, 1),
        )
        self.paragraph(
            f"Se compara la demanda de {_q(r.v_u, stress, 4)} {stress} con el mínimo de {_q(r.v_c, stress, 4)} {stress}. El cociente es {fmt(r.DCR, 5)} con {_METHOD[p.method].lower()}. El cálculo utiliza los valores sin redondear."
        )

    def _corner(self, n: PunchingNode, cases: Sequence[PunchingCheck]) -> None:
        length, _, _, stress, _ = _units(n)
        a, b = cases
        s, t = a.section, b.section
        assert s and t
        self.page("Transferencia de momentos", "Dos procedimientos para la esquina")
        self.paragraph(
            "Cada procedimiento tiene su propia envolvente. La orientación de los ejes y las propiedades que intervienen en la transferencia de momento se muestran para la combinación gobernante de cada uno."
        )
        self.table(
            ["Propiedad", "Ejes de losa", "Ejes principales"],
            [
                ["Combinación", a.combination or "Sin etiqueta", b.combination or "Sin etiqueta"],
                ["Giro respecto de x", *[fmt(math.degrees(p.angle), 3) + "°" for p in (s, t)]],
                [f"Jx ({length}⁴)", *[_q(p.J[0], length + "**4", 2) for p in (s, t)]],
                [f"Jy ({length}⁴)", *[_q(p.J[1], length + "**4", 2) for p in (s, t)]],
                ["Fracción γv en x", *[fmt(p.gamma_v[0], 5) for p in (s, t)]],
                ["Fracción γv en y", *[fmt(p.gamma_v[1], 5) for p in (s, t)]],
                [f"Pico firmado ({stress})", *[_q(p.signed_stress, stress, 4) for p in (s, t)]],
                ["Demanda / resistencia", fmt(a.DCR, 5), fmt(b.DCR, 5)],
            ],
            [6.5, 5.2, 5.3],
        )
        self.heading("Tensiones sobre el perímetro")
        self.equation("v(P) = |v_dir| + |γ_vx| |M_x,G| y′ / |J_x| + |γ_vy| |M_y,G| x′ / |J_y")
        self.paragraph(
            "Las coordenadas relativas a G y los momentos de la expresión se toman en los ejes de cada cálculo. En la tabla, las posiciones se indican en ejes de losa desde O."
        )
        coords: dict[tuple[float, float], list[str]] = {}
        for i, p in enumerate((s, t)):
            for x, y, v in p.vertex_stresses:
                key = (float(x.to(length).magnitude), float(y.to(length).magnitude))
                coords.setdefault(key, ["—", "—"])[i] = _q(v, stress, 3)
        labels = _corner_labels(_paths(a))
        keys = list(labels) if labels and labels.keys() == coords.keys() else list(coords)
        self.table(
            ["Punto", f"x ({length})", f"y ({length})", f"Losa ({stress})", f"Principales ({stress})"],
            [[labels.get((x, y), str(i)), fmt(x), fmt(y), *coords[x, y]] for i, (x, y) in enumerate(keys, 1)],
            [2, 3.2, 3.2, 4, 4.6],
            (0,),
        )
        if (
            a.combination == b.combination
            and a.v_u.magnitude > 0
            and (s.M_x_G, s.M_y_G, s.V_net) == (t.M_x_G, t.M_y_G, t.V_net)
        ):
            change = 100 * (float(b.v_u.magnitude) / float(a.v_u.magnitude) - 1)
            self.paragraph(
                f"Con las mismas acciones, la variación del pico absoluto al pasar de los ejes de losa a los principales es de {fmt(change, 2)} %. La resistencia de diseño es la misma en ambas verificaciones."
            )
        self.heading("Criterio de revisión")
        self.paragraph(
            "En la L, el modelo en ejes de losa conserva el término de altura útil al cubo y desacopla las direcciones. La opción en principales rota las inercias de línea y los momentos, y recalcula las fracciones sobre las proyecciones del perímetro."
        )
        self.paragraph(
            "Para elegir un modelo de proyecto hay que verificar el equilibrio y el alcance reglamentario, además de la transferencia por flexión que da cada uno.",
            note=True,
        )

    def _levels(self, n: PunchingNode) -> None:
        length, _, _, stress, _ = _units(n)
        self.page("Trazabilidad", "Combinaciones y secciones verificadas")
        rows = []
        for check in n.punching_checks:
            for r in check.section_checks or (check,):
                p = r.section
                assert p and p.gross_length is not None
                rows.append(
                    [
                        r.combination or "Sin etiqueta",
                        _REF[p.reference],
                        _q(p.gross_length, length, 2),
                        _q(r.b_0, length, 2),
                        _q(r.v_u, stress),
                        fmt(r.DCR, 5),
                    ]
                )
        self.table(
            ["Caso", "Sección", f"Bruto ({length})", f"Útil ({length})", f"vu ({stress})", "DCR"],
            rows,
            [3, 3, 3, 3, 2.65, 2.35],
            (0, 1),
        )
        self.paragraph(
            "La envolvente toma la mayor relación demanda/resistencia. Las longitudes brutas corresponden a la sección antes de descontar las sombras de las aberturas."
        )
        if n.capital:
            cap = n.capital
            self.paragraph(
                f"{_REF[cap.kind]} de {_q(cap.b, length)} × {_q(cap.h, length)} {length}. Espesor adicional de {_q(cap.thickness, length)} {length}."
            )
        if n.openings:
            self.heading("Aberturas en planta")
            self.table(
                ["N.º", "Forma", f"Centro ({length})", f"Dimensiones ({length})"],
                [
                    [
                        str(i),
                        _FORM[o.shape],
                        _point((o.x, o.y), length),
                        _point((o.b, o.h), length) + _turn(o)
                        if o.shape == "rectangular"
                        else "Ø " + _q(o.diameter, length),
                    ]
                    for i, o in enumerate(n.openings, 1)
                ],
                [1.4, 4, 5.8, 5.8],
                (0, 1),
            )
        for idx, case in enumerate(n.punching_checks, 1):
            for r in case.section_checks or (case,):
                p = r.section
                if p and p.active_openings:
                    self.paragraph(
                        f"Caso {r.combination or idx}, {_REF[p.reference].lower()}. Aberturas activas según §22.6.4.3 del reglamento seleccionado, {', '.join(map(str, p.active_openings))}.",
                        note=True,
                    )
                if p and (touched := [i for i in p.openings_as_edge if i not in p.openings_beyond]):
                    self.paragraph(
                        f"Tomadas como borde libre, por ser menos desfavorable que sus tangentes: {', '.join(map(str, touched))}.",
                        note=True,
                    )
                if p and p.openings_beyond:
                    self.paragraph(
                        f"Descuentan el lado de la sección que las enfrenta, por ser menos desfavorable que sus tangentes: {', '.join(map(str, p.openings_beyond))}. La sección no llega a tocarlas. Es una interpretación de §22.6.4.3, que debe aceptar el ingeniero.",
                        note=True,
                    )

    def reinforcement(self, node: PunchingNode, options: dict[str, Any], *, context: str = "") -> None:
        n = copy(node)
        design = n.design(**options)
        length, _, _, stress, _ = _units(n)
        r = design.bare
        p = r.section
        assert p
        self.page(f"Armadura preliminar     /     {r.combination or 'Envolvente'}", "Control del perímetro exterior")
        if context:
            self.paragraph(context)
        pairs = [
            (place, both)
            for place, both in (("Sin armadura", design.corner_bare), ("Exterior", design.corner_outer))
            if both is not None
        ]
        if pairs:
            self.paragraph(
                "No se eligió un método de esquina. La armadura se dimensiona para cumplir con los dos, "
                "con el más desfavorable en cada sección."
            )
            self.table(
                ["DCR por método", "Ejes de losa", "Ejes principales"],
                [[place, fmt(both.slab_axes.DCR, 5), fmt(both.principal_axes.DCR, 5)] for place, both in pairs],
                [6.0, 5.5, 5.5],
                (0,),
            )
        layout = design.layout
        if layout is None or design.outer is None:
            self.paragraph(
                "La verificación sin armadura no exige refuerzo de corte."
                if design.status == "not_required"
                else "Se rechazó la disposición antes del control exterior."
            )
            if design.issues:
                self.paragraph("Controles pendientes según Mento. " + diagnostics(design.issues))
            return
        outer = design.outer
        assert outer.section and design.inner_DCR is not None
        kind = "pernos" if layout.system == "studs" else "ramas de estribo"
        self.paragraph(
            f"{p.edition}, {'los dos métodos de esquina' if pairs else _METHOD[p.method].lower()}. Se estudian {layout.lines} líneas de {layout.legs_per_line} {kind} de diámetro {_dimension(layout.diameter, length)} {length}. Primera línea a {_dimension(layout.first, length)} {length} de la cara y paso radial de {_dimension(layout.spacing, length)} {length}."
        )
        if layout.spans is not None:
            places = 1 if length == "mm" else 2
            along = [
                f"En las caras {face} van de {_q(low, length, places)} a {_q(high, length, places)} {length} a lo largo de {t}."
                for (low, high), face, t in zip(layout.spans, ("±x", "±y"), "yx")
            ]
            self.paragraph(
                "Junto al borde libre las ramas se corren hacia adentro para respetar el recubrimiento. "
                "Las posiciones se miden desde el eje de la columna. " + " ".join(along)
            )
        for side, fit in layout.cut_short:
            self.paragraph(f"Hacia el borde libre {side} entran {fit} de las {layout.lines} líneas.")
        self.figure(
            plot_check(n, outer, design=design),
            "Los puntos azules representan las ramas y el trazo azul punteado marca la sección interior. El perímetro verde y la tensión corresponden a la sección exterior de §22.6.4.2.",
        )
        self.table(
            ["Verificación", "Combinación", f"Perímetro ({length})", "DCR", "Control"],
            [
                [
                    name,
                    c.combination or "Sin etiqueta",
                    _q(c.b_0, length, 2),
                    fmt(dcr, 5),
                    "Supera 1" if dcr > 1 else "Hasta 1",
                ]
                for name, c, dcr in [
                    ("Sin armadura", r, r.DCR),
                    ("Interior con armadura", r, design.inner_DCR),
                    ("Exterior", outer, outer.DCR),
                ]
            ],
            [5.0, 3.4, 3.8, 2.1, 2.7],
            (0, 1),
        )
        self.paragraph(
            f"Área por línea requerida de {_q(design.A_v_required, length + '**2', 4)} {length}² y provista de {_q(design.A_v_provided, length + '**2', 4)} {length}². En el exterior se compara {_q(outer.v_u, stress)} con {_q(outer.v_c, stress)} {stress}."
        )
        if design.issues:
            self.paragraph("Detalle rechazado. Controles pendientes según Mento, " + diagnostics(design.issues) + ".")
        if design.missing:
            self.paragraph(
                "Datos por declarar para ubicar la armadura junto al borde libre. " + diagnostics(design.missing) + "."
            )
        if design.advisories:
            self.paragraph("Advertencias del cálculo, " + diagnostics(design.advisories) + ".", note=True)
        self.paragraph(
            "Esquema preliminar. Verificar por separado anclaje, interferencias, recubrimiento y requisitos del producto antes de considerar un detalle de obra.",
            note=True,
        )

    def save(self, filename: str | Path) -> Path:
        path = Path(filename)
        if path.suffix.lower() != ".docx":
            raise ValueError("The calculation note needs a .docx filename.")
        self.builder.save(str(path))
        return path
