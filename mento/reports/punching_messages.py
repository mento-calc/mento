"""Spanish presentation of stable punching design diagnostics."""

_MESSAGES = {
    "first_line": "Primera línea demasiado alejada",
    "radial_spacing": "Paso radial excesivo",
    "transverse_spacing": "Separación transversal excesiva",
    "shaft_outside_slab": "El fuste sobresale de la losa",
    "shaft_interference": "Interferencia entre ramas o con el apoyo",
    "stirrup_depth": "Altura útil insuficiente para estribos",
    "stress_ceiling": "Se supera la tensión máxima",
    "insufficient_strength": "Resistencia interior insuficiente",
    "stud_minimum": "Área de pernos inferior al mínimo",
    "outer_strength": "Resistencia exterior insuficiente",
    "search_limit": "Se agotaron las líneas ensayadas",
    "review_short_first_offset": "Revisar proximidad de la primera línea",
    "edge_cover": "Recubrimiento insuficiente en el borde libre",
    "edge_lines": "No entran suficientes líneas hacia un borde libre",
    "head": "Falta declarar la cabeza del perno (head)",
    "rail_width": "Falta declarar el ancho del riel (rail_width)",
    "review_stirrup_pairing": "Revisar pares de ramas",
    "verify_stud_assembly_20_4_1": "Verificar el conjunto de pernos (§20.4.1)",
    "verify_wire_detailing_and_anchorage": "Verificar detalle y anclaje del alambre",
    "verify_stirrup_material_20_2_1": "Verificar material de estribos (§20.2.1)",
}


def diagnostics(codes: tuple[str, ...]) -> str:
    return " · ".join(_MESSAGES.get(code, code) for code in codes)
