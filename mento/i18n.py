"""Language of the text mento presents: reports, drawings, warnings, stirrup notation.

``flexure_results_detailed``, ``shear_results_detailed`` and their ``_doc``
counterparts print English by default. Switch the whole package once and every
later report comes out translated::

    import mento

    mento.set_language("es")
    node.shear_results_detailed()        # console tables in Spanish
    node.shear_results_detailed_doc()    # Word document in Spanish

The English text a report builder produces *is* the catalog key, so the design
code modules in ``mento/codes`` stay untouched and monolingual. A catalog only
has to carry the strings that differ; anything missing falls back to English
instead of raising, so a new label always renders, translated or not.

Adding a language is data, not code: write a ``{english: translation}`` mapping
and register it in ``_CATALOGS``.

Scope. Translated: the detailed reports and the summaries, the text of the
section drawing (``beam.plot()``), the warning messages (``DesignWarning.message``,
worded when ``warnings`` is read, the reason one quotes from a detailing error
included), and the stirrup notation and cage description
when asked for through ``notation()`` / ``arrangement()`` of a transverse result,
which follow the language of the moment unless given one. Not translated: the
``str()`` of the result objects of :mod:`mento.design_results` -- the reinforcement,
design and check results -- which stays English (``DesignWarning`` is the exception:
its ``str()`` is its ``message``, worded as above), variable names (``fc``,
``Av``, ``DCR``), units, numbers, the design code designation, generated file
names, attribute names and error messages.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List, Mapping, Optional, Tuple

if TYPE_CHECKING:
    import pandas as pd

DEFAULT_LANGUAGE = "en"

# --------------------------------------------------------------------------
# Spanish catalog
# --------------------------------------------------------------------------
# Terminology follows CIRSOC 201 usage: "hormigón", "estribo", "cuantía",
# "solicitaciones", "recubrimiento", "altura útil".

ES: Dict[str, str] = {
    "Detailing notes": "Notas de detallado",
    "Supplied skin does not comply: {reason}": "Piel ingresada: NO CUMPLE: {reason}",
    "{placed} proposed legs; A_v uses {entered}. Compression support: {status}.": "{placed} ramas propuestas; A_v usa {entered}. Sujeción comprimida: {status}.",
    "passed": "cumple",
    "failed": "no cumple",
    "pending": "pendiente",
    "Detailing proposes {placed_legs} legs instead of {input_legs}: {pieces}. Enter the proposed legs to confirm; A_v still uses {input_legs}.": "El detallado propone {placed_legs} ramas en vez de {input_legs}: {pieces}. Ingrese las ramas propuestas para confirmar; A_v sigue usando {input_legs}.",
    # -- console section titles --------------------------------------------
    "===== BEAM FLEXURE DETAILED RESULTS =====": "===== RESULTADOS DETALLADOS DE FLEXIÓN DE VIGA =====",
    "===== BEAM SHEAR DETAILED RESULTS =====": "===== RESULTADOS DETALLADOS DE CORTE DE VIGA =====",
    "===== SLAB FLEXURE DETAILED RESULTS =====": "===== RESULTADOS DETALLADOS DE FLEXIÓN DE LOSA =====",
    "===== SLAB SHEAR DETAILED RESULTS =====": "===== RESULTADOS DETALLADOS DE CORTE DE LOSA =====",
    "===== SHEAR WALL DETAILED RESULTS =====": "===== RESULTADOS DETALLADOS DE TABIQUE =====",
    "MATERIALS": "MATERIALES",
    "GEOMETRY": "GEOMETRÍA",
    "FORCES": "SOLICITACIONES",
    "MAX AND MIN LIMIT CHECKS": "VERIFICACIONES DE LÍMITES MÁXIMOS Y MÍNIMOS",
    "SHEAR STRENGTH": "RESISTENCIA AL CORTE",
    "CONCRETE STRENGTH": "RESISTENCIA DEL HORMIGÓN",
    "FLEXURAL CAPACITY - TOP": "CAPACIDAD A FLEXIÓN - SUPERIOR",
    "FLEXURAL CAPACITY - BOTTOM": "CAPACIDAD A FLEXIÓN - INFERIOR",
    # -- table column headers ----------------------------------------------
    "Materials": "Materiales",
    "Geometry": "Geometría",
    "Design forces": "Solicitaciones",
    "Variable": "Variable",
    "Value": "Valor",
    "Unit": "Unidad",
    "Check": "Verificación",
    "Min.": "Mín.",
    "Max.": "Máx.",
    "Ok?": "¿Ok?",
    "Shear reinforcement strength": "Resistencia de la armadura de corte",
    "Shear strength": "Resistencia al corte",
    "Top reinforcement check": "Verificación de la armadura superior",
    "Bottom reinforcement check": "Verificación de la armadura inferior",
    # -- Word document headings --------------------------------------------
    "Concrete beam flexure check": "Verificación a flexión de viga de hormigón",
    "Concrete beam shear check": "Verificación a corte de viga de hormigón",
    "Concrete slab flexure check": "Verificación a flexión de losa de hormigón",
    "Concrete slab shear check": "Verificación a corte de losa de hormigón",
    "Concrete shear wall check": "Verificación de tabique de hormigón",
    "Beam {label} flexure check": "Verificación a flexión de viga {label}",
    "Beam {label} shear check": "Verificación a corte de viga {label}",
    "Slab {label} flexure check": "Verificación a flexión de losa {label}",
    "Slab {label} shear check": "Verificación a corte de losa {label}",
    "Shear Wall {label} shear check": "Verificación a corte de tabique {label}",
    "Made with mento {version}. Design code: {design_code}": (
        "Generado con mento {version}. Código de diseño: {design_code}"
    ),
    "Limit checks": "Verificaciones de límites",
    "Strength Checks": "Verificaciones de resistencia",
    "Section Data": "Datos de la sección",
    "Flexural Capacity Top": "Capacidad a flexión superior",
    "Flexural Capacity Bottom": "Capacidad a flexión inferior",
    # -- row labels: materials and geometry --------------------------------
    "Section Label": "Identificación de la sección",
    "Concrete strength": "Resistencia del hormigón",
    "Steel reinforcement yield strength": "Tensión de fluencia del acero",
    "Concrete density": "Densidad del hormigón",
    "Normalweight concrete": "Hormigón de densidad normal",
    "Safety factor for shear": "Coeficiente de seguridad para corte",
    "Safety factor for concrete": "Coeficiente de seguridad del hormigón",
    "Safety factor for steel": "Coeficiente de seguridad del acero",
    "Section height": "Altura de la sección",
    "Section width": "Ancho de la sección",
    "Clear cover": "Recubrimiento geométrico",
    "Mechanical top cover": "Recubrimiento mecánico superior",
    "Mechanical bottom cover": "Recubrimiento mecánico inferior",
    "Longitudinal tension rebar": "Armadura longitudinal traccionada",
    "Effective height": "Altura útil",
    # -- row labels: forces -------------------------------------------------
    "Axial, positive for compression": "Axil, positivo en compresión",
    "Shear": "Corte",
    "Top max moment": "Momento máximo superior",
    "Bottom max moment": "Momento máximo inferior",
    # -- row labels: limit checks ------------------------------------------
    "Stirrup spacing along length": "Separación de estribos en la dirección longitudinal",
    "Stirrup spacing along width": "Separación de estribos en la dirección transversal",
    "Minimum shear reinforcement": "Armadura mínima de corte",
    "Minimum rebar diameter": "Diámetro mínimo de barra",
    "Min/Max As rebar top": "As mín/máx de la armadura superior",
    "Min/Max As rebar bottom": "As mín/máx de la armadura inferior",
    "Minimum spacing top": "Separación mínima superior",
    "Minimum spacing bottom": "Separación mínima inferior",
    # -- row labels: shear reinforcement -----------------------------------
    "Number of stirrups": "Número de estribos",
    "Stirrup diameter": "Diámetro del estribo",
    "Stirrup spacing": "Separación de estribos",
    "Minimum shear reinforcing": "Armadura mínima de corte",
    "Required shear reinforcing": "Armadura de corte requerida",
    "Defined shear reinforcing": "Armadura de corte adoptada",
    "Shear rebar strength": "Resistencia de la armadura de corte",
    "Steel shear strength": "Resistencia al corte del acero",
    "Concrete shear strength": "Resistencia al corte del hormigón",
    # -- row labels: shear capacity ----------------------------------------
    "Effective shear area": "Área efectiva de corte",
    "Gross shear area": "Área bruta de corte",
    "Longitudinal reinforcement ratio": "Cuantía de armadura longitudinal",
    "Size modification factor": "Factor de modificación por tamaño",
    "Axial stress": "Tensión axial",
    "Concrete effective shear stress": "Tensión de corte efectiva del hormigón",
    "Maximum shear strength": "Resistencia máxima al corte",
    "Maximum shear capacity": "Capacidad máxima de corte",
    "Total shear strength": "Resistencia total al corte",
    "Total shear capacity": "Capacidad total de corte",
    "Max shear check": "Verificación de corte máximo",
    "Demand Capacity Ratio": "Factor de Utilización",
    "Concrete strut angle": "Ángulo de la biela de hormigón",
    "k value": "Valor de k",
    "Coefficient for long term effects and loading effects": (
        "Coeficiente de efectos de larga duración y de aplicación de la carga"
    ),
    # -- row labels: flexural capacity -------------------------------------
    "First layer bars": "Barras de la primera capa",
    "Second layer bars": "Barras de la segunda capa",
    "Third layer bars": "Barras de la tercera capa",
    "Fourth layer bars": "Barras de la cuarta capa",
    "Minimum rebar reinforcing": "Armadura mínima",
    "Required rebar reinforcing top": "Armadura superior requerida",
    "Required rebar reinforcing bottom": "Armadura inferior requerida",
    "Defined rebar reinforcing top": "Armadura superior adoptada",
    "Defined rebar reinforcing bottom": "Armadura inferior adoptada",
    "Depth of equivalent strength block ratio": "Relación de profundidad del bloque equivalente",
    "Total flexural strength": "Resistencia total a flexión",
    # -- row labels: shear wall --------------------------------------------
    "Wall thickness": "Espesor del tabique",
    "Wall length": "Longitud del tabique",
    "Wall height": "Altura del tabique",
    "Aspect ratio": "Relación de aspecto",
    "Horizontal bar spacing (E.F.)": "Separación de barras horizontales (en cada cara)",
    "Vertical bar spacing (E.F.)": "Separación de barras verticales (en cada cara)",
    "Horizontal reinforcement ratio": "Cuantía de armadura horizontal",
    "Minimum vertical reinf. ratio": "Cuantía vertical mínima",
    # EN 1992-1-1 wall tables (mento.reports.walls)
    "Design concrete strength": "Resistencia de cálculo del hormigón",
    "Design steel strength": "Resistencia de cálculo del acero",
    "Gross concrete area": "Área bruta de hormigón",
    "Lever arm": "Brazo de palanca",
    "Length to thickness ratio": "Relación longitud / espesor",
    "Horizontal reinforcement": "Armadura horizontal",
    "Vertical reinforcement": "Armadura vertical",
    "Compression chord coefficient": "Coeficiente del cordón comprimido",
    "Strength reduction factor for concrete cracked in shear": (
        "Factor de reducción de la resistencia del hormigón fisurado por corte"
    ),
    "Shear reinforcement for strength": "Armadura de corte por resistencia",
    "Minimum horizontal reinforcement": "Armadura horizontal mínima",
    # -- summary tables: headers and cell values ---------------------------
    # Only the columns that hold words. The symbol columns (b, h, As,bot, Av,
    # Mu, DCRv) are variable names and stay as they are, like everywhere else.
    "Beam": "Viga",
    "Slab": "Losa",
    "Label": "Etiqueta",
    "Level": "Nivel",
    "Position": "Posición",
    "Top": "Superior",
    "Bottom": "Inferior",
    "Status": "Estado",
    # -- summary Word reports ----------------------------------------------
    "Beam Summary Analysis": "Análisis del resumen de vigas",
    "Shear Wall Summary Analysis": "Análisis del resumen de tabiques",
    "This report presents the detailed results for the first beam of the summary, followed by summary tables for all beams.": "Este informe presenta los resultados detallados de la primera viga del resumen, seguidos de las tablas resumen de todas las vigas.",
    "Wall {storey} - {label} shear check": "Verificación a corte del tabique {storey} - {label}",
    "Summary - All Beams": "Resumen - Todas las vigas",
    "Summary - All Walls": "Resumen - Todos los tabiques",
    "This report presents the detailed results for the first wall of the summary, followed by summary tables for all walls.": "Este informe presenta los resultados detallados del primer tabique del resumen, seguidos de las tablas resumen de todos los tabiques.",
    "Beam Sections": "Secciones de vigas",
    "Slab Summary Analysis": "Análisis del resumen de losas",
    "This report presents the detailed results for the first slab of the summary, followed by summary tables for all slabs.": "Este informe presenta los resultados detallados de la primera losa del resumen, seguidos de las tablas resumen de todas las losas.",
    "Summary - All Slabs": "Resumen - Todas las losas",
    "Slab Sections": "Secciones de losas",
    "Wall Sections": "Secciones de tabiques",
    "Forces": "Solicitaciones",
    "Face": "Cara",
    "Message": "Mensaje",
    "No section misses a detailing limit.": "Ninguna sección incumple un límite de detalle.",
    (
        "Nx > 0 is compression and enters the shear check only; My > 0 puts the bottom face in tension; "
        "Vz is taken in magnitude."
    ): (
        "Nx > 0 es compresión y entra solo en la verificación al corte; My > 0 tracciona la cara inferior; "
        "Vz se toma en valor absoluto."
    ),
    (
        "Nx > 0 is compression; Vz is the in-plane shear, taken in magnitude. My is not used: the summary "
        "checks the in-plane shear only."
    ): (
        "Nx > 0 es compresión; Vz es el corte en el plano, en valor absoluto. My no se usa: el resumen "
        "verifica solo el corte en el plano."
    ),
    "Flexure Results": "Resultados de flexión",
    "Shear Results": "Resultados de corte",
    "Design Check Summary": "Resumen de verificaciones",
}

# Structured warnings (mento.design_warnings). The English templates are the
# keys; the placeholders are filled after translation.
ES.update(
    {
        "bottom face": "cara inferior",
        "top face": "cara superior",
        "Steel on the {face}: A_s = {A_s} is below the minimum it has to meet, A_s,min,eff = {A_s_min_eff}.": (
            "Armadura en la {face}: A_s = {A_s} es menor que la mínima que tiene que cumplir, "
            "A_s,mín,ef = {A_s_min_eff}."
        ),
        "Steel on the {face}: A_s = {A_s} exceeds the maximum A_s,max = {A_s_max}.": (
            "Armadura en la {face}: A_s = {A_s} supera la máxima A_s,máx = {A_s_max}."
        ),
        "{component} = {value} is given but not checked: this element reads only N_x, V_z and M_y.": (
            "{component} = {value} está dado pero no se verifica: este elemento lee sólo N_x, V_z y M_y."
        ),
        (
            "Steel on the {face}: the flexural DCR {DCR} is past the target_DCR {target} the design was asked for; "
            "the design found no layout that reaches it."
        ): (
            "Armadura en la {face}: el DCR a flexión {DCR} supera el target_DCR {target} pedido al diseño; "
            "el diseño no encontró una disposición que lo alcance."
        ),
        (
            "N_x = {value} in tension is not taken in flexure: the bars are designed and checked for simple flexure "
            "on M_y, not for combined axial force and bending. Tension lowers the flexural capacity: verify the "
            "section for N-M."
        ): (
            "N_x = {value} de tracción no se considera en flexión: las barras se diseñan y verifican a flexión "
            "simple con M_y, no a flexión compuesta. La tracción reduce la capacidad a flexión: verificar la "
            "sección a N-M."
        ),
        (
            "N_x = {value} in compression is not taken in flexure: the bars are designed and checked for simple "
            "flexure on M_y, not for combined axial force and bending. For a tension-controlled section that is "
            "on the safe side."
        ): (
            "N_x = {value} de compresión no se considera en flexión: las barras se diseñan y verifican a flexión "
            "simple con M_y, no a flexión compuesta. Para una sección controlada por tracción queda del lado "
            "seguro."
        ),
        (
            "The section is not tension-controlled (§{clause}): A_s = {A_s} on the {face} exceeds "
            "A_s,max = {A_s_max}. It does not comply, even where its capacity covers the moment."
        ): (
            "La sección no es controlada por tracción (§{clause}): A_s = {A_s} en la {face} supera "
            "A_s,máx = {A_s_max}. No cumple, aunque su capacidad alcance el momento."
        ),
        "Clear spacing between the bars on the {face}: {s} is below the minimum {s_min}.": (
            "Separación libre entre las barras de la {face}: {s} es menor que la mínima {s_min}."
        ),
        "Bar spacing on the {face}: {s} is below the minimum {s_min}.": (
            "Separación de barras en la {face}: {s} es menor que la mínima {s_min}."
        ),
        "Bar spacing on the {face}: {s} exceeds the maximum {s_max}.": (
            "Separación de barras en la {face}: {s} supera la máxima {s_max}."
        ),
        "The bars on the {face} do not fit in the width of the section.": (
            "Las barras de la {face} no entran en el ancho de la sección."
        ),
        (
            "Steel on the {face}: no layout that fits the section carries the moment "
            "(A_s,req = {A_s_req}); the design left A_s = {A_s}. Enlarge the section."
        ): (
            "Armadura en la {face}: ninguna disposición que entre en la sección resiste el momento "
            "(A_s,req = {A_s_req}); el diseño dejó A_s = {A_s}. Hay que agrandar la sección."
        ),
        (
            "Steel on the {face}: x_u/d = {x_u_d} is past the {x_u_d_max} that delta = {delta} allows "
            "(EN 1992-1-1 §5.5(4)), and the design found no layout that fits within it. Its bars allow "
            "delta >= {delta_min}: redistribute less, or enlarge the section."
        ): (
            "Armadura en la {face}: x_u/d = {x_u_d} supera el {x_u_d_max} que permite delta = {delta} "
            "(EN 1992-1-1 §5.5(4)), y el diseño no encontró un armado que entre dentro de ese límite. "
            "Sus barras permiten delta >= {delta_min}: hay que redistribuir menos o agrandar la sección."
        ),
        (
            "No layout that fits the section, with room for the vibrator between the top bars, and keeps within "
            "the code's limits on the reinforcement carries M = {M}: the closest one carries {M_capacity}. "
            "Enlarge the section."
        ): (
            "Ningún armado que entre en la sección, dejando lugar al vibrador entre las barras superiores, y "
            "respete los límites de armadura de la norma resiste M = {M}: el más cercano resiste {M_capacity}. "
            "Hay que agrandar la sección."
        ),
        (
            "Bar on the {face}: {d_b} is above the maximum {d_b_max} asked for, because no mat of bars "
            "up to that size carries the moment in one layer."
        ): (
            "Barra de la {face}: {d_b} supera el máximo pedido de {d_b_max}, porque ninguna parrilla de barras "
            "hasta ese tamaño resiste el momento en una capa."
        ),
        (
            "Not even one layer of {d_b}, the largest bar in the catalogue, carries the moment within the "
            "code's limits at h = {h}: the footing needs more depth."
        ): (
            "Ni una capa de {d_b}, la mayor barra del catálogo, resiste el momento dentro de los límites de "
            "la norma con h = {h}: la zapata necesita más canto."
        ),
        (
            "Clear spacing between the bars on the {face}: {s} leaves no room for the vibrator, {s_min}. "
            "The concrete cannot be consolidated."
        ): (
            "Separación libre entre las barras de la {face}: {s} no deja pasar el vibrador, {s_min}. "
            "El hormigón no se puede vibrar."
        ),
        "The section has no stirrups and requires shear reinforcement A_v = {A_v_req}.": (
            "La sección no tiene estribos y requiere armadura de corte A_v = {A_v_req}."
        ),
        "The stirrups provide A_v = {A_v}, below the minimum A_v,min = {A_v_min}.": (
            "Los estribos aportan A_v = {A_v}, menos que el mínimo A_v,mín = {A_v_min}."
        ),
        "Stirrup spacing along the member: {s} exceeds the maximum {s_max}.": (
            "Separación de estribos a lo largo del elemento: {s} supera la máxima {s_max}."
        ),
        "Stirrup leg spacing across the width: {s} exceeds the maximum {s_max}.": (
            "Separación de las ramas de estribo en el ancho: {s} supera la máxima {s_max}."
        ),
        "Shear V = {V} exceeds the most the section can carry, {V_max}: enlarge the section.": (
            "El corte V = {V} supera el máximo que admite la sección, {V_max}: hay que agrandarla."
        ),
        "Ties for V_y: the legs give A_v = {A_v}, below the A_v,req = {A_v_req} the shear requires.": (
            "Estribos para V_y: las ramas aportan A_v = {A_v}, menos que el A_v,req = {A_v_req} que pide el corte."
        ),
        "Ties for V_z: the legs give A_v = {A_v}, below the A_v,req = {A_v_req} the shear requires.": (
            "Estribos para V_z: las ramas aportan A_v = {A_v}, menos que el A_v,req = {A_v_req} que pide el corte."
        ),
        "Ties for V_y: the spacing {s} exceeds the maximum {s_max} for shear.": (
            "Estribos para V_y: la separación {s} supera la máxima {s_max} por corte."
        ),
        "Ties for V_z: the spacing {s} exceeds the maximum {s_max} for shear.": (
            "Estribos para V_z: la separación {s} supera la máxima {s_max} por corte."
        ),
        "Ties for V_y: the legs are {s} apart across the section, past the maximum {s_max}.": (
            "Estribos para V_y: las ramas están a {s} en la sección, más que la máxima {s_max}."
        ),
        "Ties for V_z: the legs are {s} apart across the section, past the maximum {s_max}.": (
            "Estribos para V_z: las ramas están a {s} en la sección, más que la máxima {s_max}."
        ),
        "Shear V_y = {V} exceeds the most the section can carry, {V_max}: enlarge the section.": (
            "El corte V_y = {V} supera el máximo que admite la sección, {V_max}: hay que agrandarla."
        ),
        "Shear V_z = {V} exceeds the most the section can carry, {V_max}: enlarge the section.": (
            "El corte V_z = {V} supera el máximo que admite la sección, {V_max}: hay que agrandarla."
        ),
        "{component} = {value} is given but not verified: a column is checked for shear only.": (
            "{component} = {value} está dado pero no se verifica: una columna se verifica sólo a corte."
        ),
        "Horizontal wall mesh: ρt = {rho} is below the required ρt = {rho_min}.": (
            "Malla horizontal del muro: ρt = {rho} es menor que la requerida ρt = {rho_min}."
        ),
        "Vertical wall mesh: ρl = {rho} is below the minimum ρl,min = {rho_min}.": (
            "Malla vertical del muro: ρl = {rho} es menor que la mínima ρl,mín = {rho_min}."
        ),
        "Vertical wall mesh: ρl = {rho} exceeds the maximum ρl,max = {rho_max}.": (
            "Malla vertical del muro: ρl = {rho} supera la máxima ρl,máx = {rho_max}."
        ),
        "Horizontal wall mesh spacing: {s} exceeds the maximum {s_max} ({clause}).": (
            "Separación de la malla horizontal del muro: {s} supera la máxima {s_max} ({clause})."
        ),
        "Vertical wall mesh spacing: {s} exceeds the maximum {s_max} ({clause}).": (
            "Separación de la malla vertical del muro: {s} supera la máxima {s_max} ({clause})."
        ),
        # The clauses the spacing warnings quote (DesignCode.wall_mesh_spacing_clauses).
        "§11.7.3.1; lw/5 where Vu > φVc": "§11.7.3.1; lw/5 donde Vu > φVc",
        "§11.7.2.1; lw/3 where Vu > φVc": "§11.7.2.1; lw/3 donde Vu > φVc",
        (
            "Stirrup spacing along the member: {s} exceeds the {s_max} that lateral support of the "
            "{d_b_comp} compression bars allows (16 d_b, 48 d_b of the stirrup, least dimension of the beam)."
        ): (
            "Separación de estribos a lo largo del elemento: {s} supera los {s_max} que admite el "
            "arriostramiento de las barras comprimidas {d_b_comp} (16 d_b, 48 d_b del estribo, menor "
            "dimensión de la viga)."
        ),
        (
            "Stirrup diameter {d_b} is below the minimum {d_b_min} that lateral support of "
            "{d_b_comp} compression bars requires."
        ): (
            "Diámetro de estribo {d_b} menor que el mínimo {d_b_min} que exige el arriostramiento de "
            "barras comprimidas {d_b_comp}."
        ),
        (
            "The section relies on {d_b_comp} compression bars and has no stirrups to brace them: "
            "closed stirrups of at least {d_b_min} at no more than {s_max} are required."
        ): (
            "La sección depende de barras comprimidas {d_b_comp} y no tiene estribos que las arriostren: "
            "hacen falta estribos cerrados de al menos {d_b_min} separados a lo sumo {s_max}."
        ),
    }
)

# The summaries of many sections (mento.summary_tables, mento.summary_base):
# the errors and warnings of reading their two tables, the headers of the
# check table and what design() prints. "Solicitaciones" names the forces
# table. The Warnings column holds mento's warning codes, which stay as they are.
ES.update(
    {
        (
            "{element} reads two tables, the sections and the forces, and the table given is the single table of "
            'mento 1.4.0 (it has {columns}). Convert it with `sections, forces = mento.split_single_table(table, "{kind}")` '
            "and pass both; each of its rows becomes a section of its own and that section's forces, which is what "
            "1.4.0 computed."
        ): (
            "{element} lee dos tablas, la de secciones y la de solicitaciones, y la tabla dada es la tabla única de "
            'mento 1.4.0 (tiene {columns}). Convertila con `sections, forces = mento.split_single_table(table, "{kind}")` '
            "y pasá las dos; cada fila pasa a ser una sección propia con sus solicitaciones, que es lo que calculaba "
            "1.4.0."
        ),
        (
            "{element} reads two tables, the sections and the forces, and the table given has both in one (it has "
            "{columns}). Give one row per slab in the sections table, with the layers of both faces, and one row per "
            "combination in the forces table."
        ): (
            "{element} lee dos tablas, la de secciones y la de solicitaciones, y la tabla dada tiene las dos en una "
            "(tiene {columns}). Poné una fila por losa en la tabla de secciones, con las capas de las dos caras, y una "
            "fila por combinación en la de solicitaciones."
        ),
        (
            "{element} reads two tables; the forces table is missing. A section with no combination is a row of "
            "sections and no row of forces."
        ): (
            "{element} lee dos tablas y falta la de solicitaciones. Una sección sin combinaciones es una fila de "
            "secciones sin filas de solicitaciones."
        ),
        (
            "The sections table has the force columns ({columns}) and the forces table the geometry: pass sections "
            "first, then forces."
        ): (
            "La tabla de secciones tiene las columnas de solicitaciones ({columns}) y la de solicitaciones la geometría: "
            "pasá primero las secciones y después las solicitaciones."
        ),
        "The file {path} has no sheet {sheet}: a summary file holds two sheets, {sections} and {forces}.": (
            "El archivo {path} no tiene la hoja {sheet}: un archivo de resumen tiene dos hojas, {sections} y {forces}."
        ),
        "The {table} table has no column {columns}. Its columns are {expected}.": (
            "La tabla {table} no tiene la columna {columns}. Sus columnas son {expected}."
        ),
        (
            "The {table} table has columns {element} does not read: {columns}{hint}. Its columns are {expected}; "
            "free text goes in Notes."
        ): (
            "La tabla {table} tiene columnas que {element} no lee: {columns}{hint}. Sus columnas son {expected}; "
            "el texto libre va en Notes."
        ),
        "The {table} table has the columns of a {other} ({columns}); {element} reads {expected}.": (
            "La tabla {table} tiene las columnas de otro elemento, {other} ({columns}); {element} lee {expected}."
        ),
        "A one-way slab strip is detailed without stirrups, so its sections table has no {columns}.": (
            "Una faja de losa en una dirección se arma sin estribos, así que su tabla de secciones no tiene {columns}."
        ),
        "Column {column} of the {table} table is a {kind}, and its unit row says {unit}. Use one of {allowed}.": (
            "La columna {column} de la tabla {table} es de tipo {kind} y su fila de unidades dice {unit}. "
            "Usá una de {allowed}."
        ),
        "Row {row} ({nth} data row) of the {table} table has no Label.": (
            "La fila {row} ({nth} fila de datos) de la tabla {table} no tiene Label."
        ),
        (
            "The sections table gives {label} more than once (rows {rows}). If they are different sections (e.g. a "
            "support and a midspan with different bars), give each its own label; if one section takes several "
            "combinations, give it one row here and its combinations in the forces table."
        ): (
            "La tabla de secciones da {label} más de una vez (filas {rows}). Si son secciones distintas (por ejemplo, "
            "un apoyo y un tramo con barras distintas), dale a cada una su label; si es una sección con varias "
            "combinaciones, dale una fila acá y sus combinaciones en la tabla de solicitaciones."
        ),
        "The forces table names {label} (rows {rows}), which is not in the sections table.": (
            "La tabla de solicitaciones nombra {label} (filas {rows}), que no está en la tabla de secciones."
        ),
        "{column} of {label} is empty in the {table} table.": "{column} de {label} está vacía en la tabla {table}.",
        "{column} of {label} is {value} in the {table} table, not a number.": (
            "{column} de {label} es {value} en la tabla {table}, que no es un número."
        ),
        "{column} of {label} is {value}; it cannot be negative.": "{column} de {label} es {value}; no puede ser negativa.",
        "{column} of {label} is {value}; it has to be greater than zero.": (
            "{column} de {label} es {value}; tiene que ser mayor que cero."
        ),
        "{column} of {label} is {value}; a number of bars or stirrups is a whole number.": (
            "{column} de {label} es {value}; una cantidad de barras o de estribos es un número entero."
        ),
        "{label}: {given} is given without {missing}.": "{label}: se da {given} sin {missing}.",
        "Node {label} is of {its_material}; the summary is of {material}.": (
            "El nodo {label} es de {its_material}; el resumen es de {material}."
        ),
        "Node {label} cannot be written as a table row: {reason}.": (
            "El nodo {label} no se puede escribir como una fila de la tabla: {reason}."
        ),
        "{label} has no forces in the forces table, so it has no results to report.": (
            "{label} no tiene solicitaciones en la tabla de solicitaciones, así que no tiene resultados."
        ),
        "The summary has no section {index}; its sections are {labels}.": (
            "El resumen no tiene la sección {index}; sus secciones son {labels}."
        ),
        "{labels}: no forces in the forces table; kept as given and shown as not checked.": (
            "{labels}: sin solicitaciones en la tabla de solicitaciones; se conservan tal cual y figuran como no "
            "verificadas."
        ),
        (
            "The forces table gives combination {combination} of {label} more than once (rows {rows}): a section "
            "takes each combination once. Give each row its own name (an envelope's Max and Min, each station of a "
            "member), or make them two sections."
        ): (
            "La tabla de solicitaciones da la combinación {combination} de {label} más de una vez (filas {rows}): "
            "una sección toma cada combinación una sola vez. Dale a cada fila su nombre (el Máx y el Mín de una "
            "envolvente, cada estación de una barra) o hacé de ellas dos secciones."
        ),
        (
            "legs of {label} is 1: the perimeter stirrup is closed and has two legs. Give 0 for no stirrups, or 2 or "
            "more (an odd count from 3 adds crossties or open legs to the closed stirrups)."
        ): (
            "legs de {label} es 1: el estribo perimetral es cerrado y tiene dos ramas. Poné 0 si no lleva estribos, "
            "o 2 o más (una cantidad impar desde 3 agrega trabas o patas abiertas a los estribos cerrados)."
        ),
        (
            "The forces table has no Nx column: N is taken as 0. A tension omitted makes the shear check unconservative."
        ): (
            "La tabla de solicitaciones no tiene la columna Nx: se toma N = 0. Una tracción omitida deja la "
            "verificación al corte del lado inseguro."
        ),
        (
            "{pairs}: Nx >= 0.10 f'c Ag in compression. ACI 318-19 / CIRSOC 201-25 §9.5.2.2 compute the moment "
            "strength with the axial load (§22.4, P-M interaction); closed stirrups or spirals follow Table 22.4.2.1. "
            "R/C9.5.2.2 does not require Chapter 10. mento checks bending alone (§22.3); this case needs separate verification."
        ): (
            "{pairs}: Nx >= 0,10 f'c Ag en compresión. ACI 318-19 / CIRSOC 201-25 §9.5.2.2 calculan la resistencia "
            "a flexión con el axil (§22.4, interacción P-M); estribos cerrados o zunchos según la Tabla 22.4.2.1. "
            "R/C9.5.2.2 no exige el Capítulo 10. mento verifica flexión sola (§22.3); este caso requiere verificación aparte."
        ),
        (
            "{labels}: Vu > φVc with the bars designed; more longitudinal steel, more thickness, a higher f'c, or shear "
            "reinforcement detailed as a beam (ACI 318-19 §7.6.3). check() gives them as failing."
        ): (
            "{labels}: Vu > φVc con las barras diseñadas; hace falta más armadura longitudinal, más espesor, un f'c "
            "mayor o armadura de corte detallada como en una viga (ACI 318-19 §7.6.3). check() las da como no "
            "verificadas."
        ),
        "{pairs}: repeated labels renamed; each row is a section of its own, as in 1.4.0.": (
            "{pairs}: labels repetidos renombrados; cada fila es una sección propia, como en 1.4.0."
        ),
        (
            "{labels}: 1.4.0 read n3/n4 as a second layer of the face in tension, not the opposite face; check them "
            "against your drawings."
        ): (
            "{labels}: 1.4.0 leía n3/n4 como una segunda capa de la cara traccionada, no como la cara opuesta; "
            "controlalas contra los planos."
        ),
        "{cells}: cells 1.4.0 ignored (a diameter with no bars, a stirrup with ns = 0) were dropped.": (
            "{cells}: se borraron celdas que 1.4.0 ignoraba (un diámetro sin barras, un estribo con ns = 0)."
        ),
        # -- what design(), export_design() and import_design() print -----
        "✅ Design completed for every section of the summary.": (
            "✅ Diseño completo para todas las secciones del resumen."
        ),
        "Slabs designed.": "Losas diseñadas.",
        "✅ Sections and forces written to {path}": "✅ Secciones y solicitaciones escritas en {path}",
        "✅ Sections and forces read from {path}": "✅ Secciones y solicitaciones leídas de {path}",
        # -- the check table ----------------------------------------------
        "Warnings": "Advertencias",
        "Horiz. (each face)": "Horiz. (c/cara)",
        "Vert. (each face)": "Vert. (c/cara)",
        "no forces": "sin esfuerzos",
        "no reinforcement: run design()": "sin armadura: correr design()",
    }
)

# The §24.3.2 rows of a beam's flexure limits table (mento.reports.tables).
ES.update(
    {
        "Maximum spacing top": "Separación máxima superior",
        "Maximum spacing bottom": "Separación máxima inferior",
    }
)

# The stirrup notation and the description of the cage (mento.design_results),
# asked for through ``notation()`` / ``arrangement()``. The wording is the one the notation was specified with:
# the closed stirrup and the legs beyond it first ("1e+2r" in a narrow column),
# "c/" for the spacing along the member. "Gancho suplementario" is the CIRSOC
# 201 name of the ACI crosstie.
ES.update(
    {
        "{pieces} Ø{d_b} @ {s_l}": "{pieces} Ø{d_b} c/{s_l}",
        "1 stirrup": "1 estribo",
        "1 stirrup + 1 leg": "1 estribo + 1 rama",
        "1 stirrup + {n} legs": "1 estribo + {n} ramas",
        "1s": "1e",
        "1s+{n}l": "1e+{n}r",
        "{s_w} between legs": "{s_w} entre ramas",
        "(max {s_max_w})": "(máx. {s_max_w})",
        "no stirrups": "sin estribos",
        "single perimeter stirrup": "estribo perimetral",
        "perimeter stirrup": "estribo perimetral",
        "1 inner stirrup": "1 interior",
        "{n} inner stirrups": "{n} interiores",
        "1 open leg": "1 pata abierta",
        "{n} open legs": "{n} patas abiertas",
        "1 crosstie": "1 gancho suplementario",
        "{n} crossties": "{n} ganchos suplementarios",
        "The crosstie hook size is outside the supported model": "El tamaño del gancho de la traba está fuera del modelo admitido",
    }
)

# The rows that say how many legs the cage has, how far apart, and which row of
# Table 9.7.6.2.2 set the spacing limits (mento.reports.tables). Across the width
# is "en el ancho", along the member "en la dirección longitudinal", as in the
# rows and warnings above.
ES.update(
    {
        "Number of legs": "Número de ramas",
        "Leg spacing across width": "Separación de ramas en el ancho",
        "Leg spacing across width (Table 9.7.6.2.2)": "Separación de ramas en el ancho (Tabla 9.7.6.2.2)",
        "Leg spacing across width (§9.2.2(8))": "Separación de ramas en el ancho (§9.2.2(8))",
        "Stirrup spacing along width (Table 9.7.6.2.2)": (
            "Separación de estribos en la dirección transversal (Tabla 9.7.6.2.2)"
        ),
        "Nominal shear the stirrups must carry (Vu/φ − Vc)": "Corte nominal que deben resistir los estribos (Vu/φ − Vc)",
        "Threshold of Table 9.7.6.2.2 (0.33√f'c·bw·d)": "Umbral de la Tabla 9.7.6.2.2 (0.33√f'c·bw·d)",
        "Threshold of Table 9.7.6.2.2 (4√f'c·bw·d)": "Umbral de la Tabla 9.7.6.2.2 (4√f'c·bw·d)",
        "Vs,req > Vs,lim → Table 9.7.6.2.2: d/4 along, d/2 across": (
            "Vs,req > Vs,lim → Tabla 9.7.6.2.2: d/4 a lo largo, d/2 en el ancho"
        ),
        "Vs,req ≤ Vs,lim → Table 9.7.6.2.2: d/2 along, d across": (
            "Vs,req ≤ Vs,lim → Tabla 9.7.6.2.2: d/2 a lo largo, d en el ancho"
        ),
        "Absolute cap of Table 9.7.6.2.2 in this row": "Tope absoluto de la Tabla 9.7.6.2.2 en esta fila",
        "Stirrup spacing, lateral support of compression bars (§9.7.6.4.3)": (
            "Separación de estribos, sujeción de barras comprimidas (§9.7.6.4.3)"
        ),
        "Expression (9.6N) along: 0.75·d·(1 + cot α), capped at 400 mm by mento": (
            "Expresión (9.6N) a lo largo: 0.75·d·(1 + cot α), tope de 400 mm de mento"
        ),
        "Expression (9.8N) across: 0.75·d, at most 600 mm": "Expresión (9.8N) en el ancho: 0.75·d, como máximo 600 mm",
    }
)

ES.update(
    {
        "mounting": "montaje",
        "{bars} per side (skin)": "{bars} por lateral (piel)",
        "Steel: {ratio}": "Cuantía: {ratio}",
        "Orange: mounting steel · excluded from resistance": "Montaje en naranja · sin aporte resistente",
        "Calculation model only · cage detailing not feasible": "Solo modelo de cálculo · jaula no detallable",
        "Skin proposal not shown · skin detailing not feasible": "No se muestra la propuesta de piel · detalle de piel inviable",
        "The base cage cannot be detailed: {reason}": "La jaula principal no puede detallarse: {reason}",
        "Tension-bar spacing pending · no flexure verification": "Separación por tracción pendiente · sin verificación de flexión",
    }
)

# English is the source language, so its catalog is empty: every lookup falls
# through to the key itself.
ES.update(
    {
        "Longitudinal skin reinforcement is required on both side faces (§9.7.2.3), "
        "at spacing no greater than {s_max}. It is supplementary steel, excluded from resistance.": (
            "Se requiere armadura longitudinal de piel en ambos laterales (§9.7.2.3), "
            "con separación no mayor que {s_max}. Es armadura complementaria: no se computa en la resistencia."
        ),
        "Skin reinforcement is pending: verify flexure to identify the tension face.": "Armadura de piel pendiente: verificar flexión para identificar la cara traccionada.",
        "Skin detailing cannot be evaluated: {reason}": "No se puede evaluar el detalle de piel: {reason}",
        "Skin reinforcement is not supported for this design case; this is not an exemption.": "La armadura de piel no está implementada para este caso de diseño; esto no constituye una exención.",
        "The supplementary skin proposal cannot be fitted in the cage: {reason}": "La propuesta complementaria de piel no entra en la jaula: {reason}",
        "The skin reinforcement preference cannot satisfy the detailing limits.": "La configuración de armadura de piel no permite cumplir los límites del detalle.",
    }
)

ES.update(
    {
        "EN §7.3.3(3): longitudinal skin steel is required; minimum {area} per side, adjusted maximum diameter {diameter}. Excluded from resistance.": "EN §7.3.3(3): se requiere piel longitudinal; mínimo {area} por lateral, diámetro máximo corregido {diameter}. Sin aporte resistente.",
        "EN skin detailing with axial force is not supported; the pure-bending skin proposal cannot be used.": "La piel EN con esfuerzo axial no está implementada; no corresponde aplicar la propuesta de flexión pura.",
        "Skin reinforcement is pending: the checked combinations identify no tension face. A zero-moment or capacity check does not establish an exemption.": "La armadura de piel está pendiente: las combinaciones verificadas no identifican una cara traccionada. Una comprobación con momento nulo o de capacidad no establece una exención.",
        "Review skin ({face}): {rows} rows · max interval {gap}": "Revisar piel ({face}): {rows} filas · intervalo máx. {gap}",
        "Informative review · crack width is not calculated": "Aviso informativo · no se calcula el ancho de fisura",
        "Skin not checked · unsupported design case": "Piel no comprobada · caso de diseño no implementado",
        "Review skin-steel distribution: {rows} rows per side in the tension zone, largest vertical interval {gap}, including zone boundaries. This is informative, not an additional code spacing limit; the diameter-route proposal does not verify crack width directly.": "Revisar la distribución de piel: {rows} filas por lateral en la zona traccionada, mayor intervalo vertical {gap}, incluyendo los bordes de la zona. Es informativo, no un límite normativo adicional de separación; la propuesta por diámetro no comprueba directamente el ancho de fisura.",
        "EN surface reinforcement outside the links requires separate review: Annex J covers bars >32 mm, equivalent bundles >32 mm (bundles are not modelled; check separately), or cover >70 mm. Section 8.8(8) specifies 0.01*A_ct,ext perpendicular and 0.02*A_ct,ext parallel to large bars. Longitudinal skin bars do not replace this mesh.": "La armadura superficial EN fuera de los estribos requiere revisión aparte: Anexo J para barras >32 mm, paquetes equivalentes >32 mm (mento no modela paquetes; revisarlos aparte) o recubrimiento >70 mm. El §8.8(8) especifica 0,01*A_ct,ext perpendicular y 0,02*A_ct,ext paralela a barras grandes. La piel longitudinal no sustituye esa malla.",
    }
)

_CATALOGS: Dict[str, Dict[str, str]] = {
    "en": {},
    "es": ES,
}

_language: str = DEFAULT_LANGUAGE


def available_languages() -> Tuple[str, ...]:
    """Language codes ``set_language`` accepts."""
    return tuple(sorted(_CATALOGS))


def set_language(language: str) -> None:
    """Set the language of the text mento presents from now on.

    Every detailed report and summary, the drawing, the warning messages, and
    the ``notation()`` / ``arrangement()`` of a transverse result asked for
    without a language. ``str()`` of the results of :mod:`mento.design_results`
    stays English; that of a ``DesignWarning`` is its message, which follows.

    Parameters
    ----------
    language : str
        ISO 639-1 code, ``"en"`` or ``"es"``.

    Raises
    ------
    ValueError
        If the language has no catalog.
    """
    checked_language(language)
    global _language
    _language = language


def checked_language(language: Optional[str]) -> Optional[str]:
    """``language`` itself, once it is known to have a catalog; ``None`` stays ``None``.

    For a function that takes a ``language`` argument: an explicit code is held
    to the same rule as :func:`set_language`, so a typo or a locale such as
    ``"es-AR"`` raises instead of falling back to English, while ``None`` --
    the language of the moment, which ``set_language`` already checked --
    passes through.

    Raises
    ------
    ValueError
        If ``language`` is given and has no catalog.
    """
    if language is not None and language not in _CATALOGS:
        raise ValueError(f"Unknown language {language!r}. Available: {', '.join(available_languages())}.")
    return language


def get_language() -> str:
    """The language mento currently presents its text in (see :func:`set_language`)."""
    return _language


#: Compatibility with the former count-first notation. Current transverse
#: notation uses translated leg counts and does not call this helper.
_STIRRUP_MARK: Dict[str, str] = {"en": "s", "es": "e"}


def stirrup_mark() -> str:
    """The stirrup letter of the current language: ``"s"`` in English, ``"e"`` in Spanish."""
    return _STIRRUP_MARK[_language]


def translate(text: str, language: Optional[str] = None, **fields: Any) -> str:
    """Translate one report string, filling ``{placeholders}`` from ``fields``.

    Falls back to ``text`` when the catalog has no entry for it, so an
    untranslated label still renders.
    """
    catalog = _CATALOGS.get(get_language() if language is None else language, {})
    translated = catalog.get(text, text)
    return translated.format(**fields) if fields else translated


def translate_table(data: Mapping[str, List[Any]], language: Optional[str] = None) -> Dict[str, List[Any]]:
    """Translate a report table: its column headers and its label column.

    The first column holds the row labels; the rest are values, units and check
    marks, which stay as they are. Returns a new dict — the caller's table, which
    the section keeps as state, is never modified.
    """
    if not data:
        return dict(data)

    label_column = next(iter(data))
    translated: Dict[str, List[Any]] = {}
    for column, values in data.items():
        if column == label_column:
            values = [translate(v, language) if isinstance(v, str) else v for v in values]
        translated[translate(column, language)] = values
    return translated


def translate_dataframe(df: "pd.DataFrame", language: Optional[str] = None) -> "pd.DataFrame":
    """Same as :func:`translate_table`, for the DataFrames the Word builder takes."""
    from pandas import Index

    if not len(df.columns):
        return df

    out = df.copy()
    label_column = out.columns[0]
    out[label_column] = [translate(v, language) if isinstance(v, str) else v for v in out[label_column]]
    out.columns = Index([translate(str(c), language) for c in out.columns])
    return out


# Required compression-bar support; statuses and reasons are localized.
ES.update(
    {
        "EN compression-bar support (§9.2.1.2(3), 15φ) is not verified by Mento.": "Mento no verifica la sujeción de barras comprimidas EN (§9.2.1.2(3), 15φ).",
        "Required compression-bar support fails (§9.7.6.4.4): {reason}.": "No cumple el arriostramiento de barras requeridas por compresión (§9.7.6.4.4): {reason}.",
        "Required compression-bar support is not fully verified (§9.7.6.4.4): {reason}.": "El arriostramiento de barras requeridas por compresión no está completamente verificado (§9.7.6.4.4): {reason}.",
        "Required compression-bar support: {status}": "Arriostramiento de barras requeridas por compresión: {status}",
        "failed": "no cumple",
        "pending": "pendiente",
        "A corner bar is not braced by a stirrup corner": "Una barra de esquina no está arriostrada por una esquina de estribo",
        "Two successive compression bars lack corner support": "Dos barras comprimidas consecutivas carecen de arriostramiento por esquina",
        "A required compression bar lies outside the closed stirrup": "Una barra requerida por compresión queda fuera del estribo cerrado",
        "The clear distance on a side exceeds the permitted limit": "La distancia libre a uno de los lados supera el límite permitido",
        "The 15 d_be and 150 mm limits give different outcomes; interpretation pending": "Los límites 15 d_be y 150 mm dan resultados distintos; interpretación pendiente",
        "Second-row compression support requires a separate detail": "El arriostramiento de la segunda capa comprimida requiere un detalle específico",
        "The required first compression row is missing": "Falta la primera capa requerida por compresión",
        "Required compression steel has no closed stirrups": "La armadura requerida por compresión no tiene estribos cerrados",
        "The stirrup bend is outside the supported model": "El doblado del estribo queda fuera del modelo admitido",
    }
)


ES.update(
    {
        "Resistance and detailing": "Resistencia y detallado",
        "Verification": "Verificación",
        "Resistance": "Resistencia",
        "Detailing (modelled checks)": "Detallado (chequeos modelados)",
        "Pass (modelled checks)": "Cumple (chequeos modelados)",
        "Fail": "No cumple",
        "Pending": "Pendiente",
        "Mento does not yet model axial force in EN footings (a Mento limitation, not a Eurocode prohibition). Omitting it is conservative only for compression; with tension, verify outside Mento.": "Mento todavía no modela el axil en zapatas EN (limitación de Mento, no del Eurocódigo). Omitirlo solo es conservador si es compresión; con tracción, verificar fuera de Mento.",
    }
)

ES["Mandatory detailing: compression-bar support spacing (§9.7.6.4.3)"] = (
    "Detallado obligatorio: separación del arriostramiento de barras comprimidas (§9.7.6.4.3)"
)


ES.update(
    {
        "The base cage cannot yet be verified: {reason}": "La jaula principal todavía no puede verificarse: {reason}",
        "The base cage cannot be detailed: {reason}": "La jaula principal no puede detallarse: {reason}",
    }
)

# The {reason} of the cage and skin warnings: the text of the CageDetailingError
# that stopped the detailing (mento.cage_detailing, mento.crosstie_detailing,
# mento.skin_reinforcement, the skin and bend hooks of the codes). A warning
# words it when it is read; str() of the error itself stays English. A setting
# keeps its name, since that is what has to be changed.
ES.update(
    {
        # -- the cage -------------------------------------------------------
        "The stirrup is too narrow for its required bends.": "El estribo es demasiado angosto para los doblados que requiere.",
        "This code has no supported stirrup-bend rule.": "Este código no tiene una regla de doblado de estribos implementada.",
        "Stirrup diameter exceeds the transverse-bar bend table's supported range.": "El diámetro del estribo excede el rango de la tabla de doblado de barras transversales.",
        "The resistant bars cannot fit between the stirrup corners with the required spacing.": "Las barras resistentes no entran entre las esquinas del estribo con la separación requerida.",
        "With a bar at every stirrup leg, the resistant bars sit further apart than their maximum centre spacing.": "Con una barra en cada rama del estribo, las barras resistentes quedan más separadas que su separación máxima entre ejes.",
        "The cage corners are too close, or too far apart, for the bars and spacing limits.": "Las esquinas de la jaula quedan demasiado juntas, o demasiado separadas, para las barras y los límites de separación.",
        "The legs cannot accommodate their supporting bars with the required spacing.": "Las ramas no pueden alojar sus barras de apoyo con la separación requerida.",
        "The resistant bars exceed their maximum centre spacing; mounting steel cannot replace them.": "Las barras resistentes superan su separación máxima entre ejes; la armadura de montaje no puede reemplazarlas.",
        "The supported bars do not fit within the section height.": "Las barras de la jaula no entran en la altura de la sección.",
        "A longitudinal bar would intersect a stirrup branch or bend.": "Una barra longitudinal interferiría con una rama o un doblado del estribo.",
        "A longitudinal bar would intersect an open leg.": "Una barra longitudinal interferiría con una pata abierta.",
        "The supported cage leaves insufficient clear spacing between longitudinal bars.": "La jaula deja una separación libre insuficiente entre las barras longitudinales.",
        "The required compression bars cannot be supported by the selected transverse pieces.": "Las piezas transversales elegidas no pueden arriostrar las barras requeridas por compresión.",
        "Compression support search exceeded its time budget.": "La búsqueda del arriostramiento de barras comprimidas superó su tiempo límite.",
        "mounting_bar_diameter must be positive and finite.": "mounting_bar_diameter debe ser positivo y finito.",
        "mounting_bar_diameter is below minimum_longitudinal_diameter.": "mounting_bar_diameter es menor que minimum_longitudinal_diameter.",
        # -- the crossties --------------------------------------------------
        "The crosstie bends do not fit within the section height.": "Los doblados de la traba no entran en la altura de la sección.",
        "Each crosstie end must engage one peripheral longitudinal bar.": "Cada extremo de la traba debe abrazar una barra longitudinal perimetral.",
        "A longitudinal bar would intersect a crosstie hook or tail.": "Una barra longitudinal interferiría con un gancho o una prolongación de la traba.",
        "A crosstie hook or tail violates the section cover.": "Un gancho o una prolongación de la traba invade el recubrimiento de la sección.",
        # -- the skin -------------------------------------------------------
        "The section has no height between its layers for skin bars.": "La sección no tiene altura entre sus capas para barras de piel.",
        "The two lateral skin bars cannot fit within the section width.": "Las dos barras laterales de piel no entran en el ancho de la sección.",
        "Skin bars cannot meet the cover at the required spacing.": "Las barras de piel no respetan el recubrimiento con la separación requerida.",
        "Skin reinforcement leaves insufficient clear spacing to longitudinal bars.": "La armadura de piel deja una separación libre insuficiente con las barras longitudinales.",
        "No positive skin-bar spacing is permitted for this cover and steel grade.": "Este recubrimiento y este acero no admiten ninguna separación positiva de barras de piel.",
        "No skin diameter meets the diameter cap of the code.": "Ningún diámetro de piel cumple el tope de diámetro del código.",
        "The skin cannot reach the minimum area of EN 1992-1-1 §7.3.3(3) in the web.": "La piel no alcanza el área mínima de EN 1992-1-1 §7.3.3(3) en el alma.",
        "EN skin reinforcement needs an outer tension layer.": "La armadura de piel EN necesita una capa exterior traccionada.",
        "The service neutral axis must lie above the tension layer toward compression.": "El eje neutro de servicio debe quedar más allá de la capa traccionada, hacia la compresión.",
        "skin_bar_diameter must be a length quantity.": "skin_bar_diameter debe ser una longitud.",
        "skin_bar_diameter must be finite and positive.": "skin_bar_diameter debe ser finito y positivo.",
        # The EN skin hook builds these from a setting's name and from the Table 7.2N lookup.
        "skin_crack_width must be a length quantity.": "skin_crack_width debe ser una longitud.",
        "skin_crack_width must be finite and positive.": "skin_crack_width debe ser finito y positivo.",
        "Skin service stress: Main service steel stress must be finite and positive.": "Tensión de servicio de la piel: la tensión de servicio del acero principal debe ser finita y positiva.",
        "Skin service stress: skin_crack_width must be 0.2, 0.3 or 0.4 mm for Table 7.2N.": "Tensión de servicio de la piel: skin_crack_width debe ser 0.2, 0.3 o 0.4 mm para la Tabla 7.2N.",
        "Skin service stress: Skin service stress is outside Table 7.2N.": "Tensión de servicio de la piel: la tensión de servicio queda fuera de la Tabla 7.2N.",
    }
)


# The manual skin: the notice of what it misses and its reasons.
ES.update(
    {
        "Skin layout is not verified: the detailing geometry does not contain the specified skin bars.": "La piel no está verificada: la geometría de detallado no contiene las barras de piel especificadas.",
        "The supplied skin reinforcement does not comply: {reason}": "La armadura de piel ingresada no cumple: {reason}",
        "No height is available for the supplied skin zone.": "No hay altura disponible para la zona de piel ingresada.",
        "The supplied skin bars cannot fit with the required clear spacing.": "Las barras de piel ingresadas no entran con la separación libre requerida.",
        "The supplied skin diameter exceeds the supported EN diameter limit.": "El diámetro de piel ingresado excede el límite de la propuesta EN implementada.",
        "The supplied skin does not cover the bottom tension zone.": "La piel ingresada no cubre la zona inferior traccionada.",
        "The supplied skin does not cover the top tension zone.": "La piel ingresada no cubre la zona superior traccionada.",
        "The supplied skin spacing exceeds the limit in the bottom tension zone.": "La separación de piel excede el límite en la zona inferior traccionada.",
        "The supplied skin spacing exceeds the limit in the top tension zone.": "La separación de piel excede el límite en la zona superior traccionada.",
        "The supplied skin area is insufficient in the bottom tension zone.": "El área de piel es insuficiente en la zona inferior traccionada.",
        "The supplied skin area per lateral face is insufficient.": "El área de piel por cara lateral es insuficiente.",
        "The supplied skin area is insufficient in the top tension zone.": "El área de piel es insuficiente en la zona superior traccionada.",
    }
)

# The shear report of a column section (mento/reports/columns.py).
ES.update(
    {
        "===== COLUMN SHEAR DETAILED RESULTS =====": "===== RESULTADOS DETALLADOS DE CORTE DE LA COLUMNA =====",
        "----- Shear along {direction} -----": "----- Corte según {direction} -----",
        "Concrete column shear check": "Verificación a corte de columna de hormigón",
        "Column {label} shear check": "Verificación a corte de la columna {label}",
        "Shear along {direction}": "Corte según {direction}",
        "Partial factor for concrete": "Coeficiente parcial del hormigón",
        "Partial factor for reinforcement": "Coeficiente parcial de la armadura",
        "Diameter": "Diámetro",
        "Longitudinal rebar": "Armadura longitudinal",
        "Spiral": "Espiral",
        "Hoops": "Estribos circulares",
        "Depth to the tension chord": "Profundidad al cordón traccionado",
        "Corner bars": "Barras de esquina",
        "Bars between corners, each face of the width": "Barras entre esquinas, cada cara del ancho",
        "Bars between corners, each face of the height": "Barras entre esquinas, cada cara de la altura",
        "Ties": "Estribos",
        "Crossties, faces of the width": "Ganchos, caras del ancho",
        "Crossties, faces of the height": "Ganchos, caras de la altura",
        "Crosstie bar": "Barra de los ganchos",
        "Shear along y": "Corte según y",
        "Shear along z": "Corte según z",
        "Shear reinforcement": "Armadura de corte",
        "Tie spacing along the column": "Separación de estribos a lo largo de la columna",
        "Leg spacing across the section": "Separación de ramas en la sección",
        "Shear width": "Ancho a corte",
        "Shear reinforcement required past": "Armadura de corte requerida desde",
        "Shear reinforcement required": "Armadura de corte requerida",
        "Yes": "Sí",
        "No": "No",
    }
)

# The detailed report of a punching node (mento/reports/punching.py).
ES.update(
    {
        "===== PUNCHING DETAILED RESULTS =====": "===== RESULTADOS DETALLADOS DE PUNZONADO =====",
        "Punching shear check": "Verificación a punzonado",
        "Punching node {id}": "Nudo de punzonado {id}",
        "Around the support": "Alrededor del apoyo",
        "Around the capital": "Alrededor del capitel",
        "Past the reinforcement": "Más allá de la armadura",
        "Combination: {label}": "Combinación: {label}",
        "Punching load": "Carga de punzonado",
        "Moment that loads the +y side": "Momento que carga el lado +y",
        "Moment that loads the +x side": "Momento que carga el lado +x",
        "Critical section": "Sección crítica",
        "Distance from the face": "Distancia a la cara",
        "Perimeter": "Perímetro",
        "Width along x": "Ancho según x",
        "Width along y": "Ancho según y",
        "Free edges it runs to": "Bordes libres a los que llega",
        "Centroid from the column axis, x": "Centro respecto del eje de la columna, x",
        "Centroid from the column axis, y": "Centro respecto del eje de la columna, y",
        "Inertia for Mx": "Inercia para Mx",
        "Inertia for My": "Inercia para My",
        "Punching strength": "Resistencia al punzonado",
        "Mx at the centroid of the section": "Mx en el centro de la sección",
        "My at the centroid of the section": "My en el centro de la sección",
        "Long to short side of the loaded area": "Lado mayor sobre lado menor del área cargada",
        "Location of the column": "Ubicación de la columna",
        "Size effect factor": "Factor de efecto de tamaño",
        "Concrete shear stress": "Tensión de corte del hormigón",
        "Share of Mx carried by shear": "Fracción de Mx que va por corte",
        "Share of My carried by shear": "Fracción de My que va por corte",
        "Largest shear stress": "Mayor tensión de corte",
        "Where it is": "Dónde ocurre",
        "Shear stress capacity": "Tensión de corte resistente",
        "Pressure inside the perimeter": "Presión dentro del perímetro",
        "Load less the pressure": "Carga descontada la presión",
        "Product of inertia": "Producto de inercia",
        "Openings taken as a free edge": "Aberturas tomadas como borde libre",
        "Openings that take the side facing them": "Aberturas que descuentan el lado que las enfrenta",
        "An opening the section does not touch takes the side facing it, not its tangents: this is an interpretation of §22.6.4.3, to be accepted by the engineer.": "Una abertura que la sección no toca descuenta el lado que la enfrenta, y no sus tangentes. Es una interpretación de §22.6.4.3, que debe aceptar el ingeniero.",
        "Corner solved in the slab axes": "Esquina resuelta en los ejes de la losa",
        "Corner solved in the principal axes": "Esquina resuelta en los ejes principales",
        "Corner": "Esquina",
        "Shear by both corner methods": "Corte por los dos métodos de esquina",
        "In the slab axes": "En los ejes de la losa",
        "In the principal axes": "En los ejes principales",
        "The two corner methods do not agree on this connection: choose one with corner_method.": "Los dos métodos de esquina no coinciden en este nudo. Hay que elegir uno con corner_method.",
        "Turn of the principal axes, degrees": "Giro de los ejes principales, en grados",
        "Share about the first principal axis": "Fracción por corte, primer eje principal",
        "Share about the second principal axis": "Fracción por corte, segundo eje principal",
        "Slab around the column": "Losa alrededor de la columna",
        "Flexural transfer and minimum steel": "Transferencia por flexión y armadura mínima",
        "Mx carried by flexure": "Mx que va por flexión",
        "My carried by flexure": "My que va por flexión",
        "Flexural strength of the strip": "Resistencia a flexión de la franja",
        "Minimum steel of the strip, bars along x": "Armadura mínima de la franja, barras según x",
        "Minimum steel of the strip, bars along y": "Armadura mínima de la franja, barras según y",
        "Steel in the strip": "Armadura en la franja",
        "Not checked: the top bars are not declared": "Sin verificar: falta declarar la armadura superior",
        "Not checked: the moment asks for bottom bars": "Sin verificar: el momento pide armadura inferior",
        "Not checked: the depth changes within the strip": "Sin verificar: la altura cambia dentro de la franja",
        "The strip is not tension controlled": "La franja no está controlada por tracción",
        "Not checked: strip past the capital": "Sin verificar: franja fuera del capitel",
        "Not checked: an opening cuts the strip": "Sin verificar: una abertura corta la franja",
        "Not checked: strip of a polygonal column": "Sin verificar: franja de una columna poligonal",
        "Not checked: strip of a turned column": "Sin verificar: franja de una columna girada",
        "Turn of the column, degrees": "Giro de la columna, en grados",
        "Share about the x axis of the column": "Fracción por corte, eje x de la columna",
        "Share about the y axis of the column": "Fracción por corte, eje y de la columna",
        "Not checked: the code has no strip checks yet": "Sin verificar: falta la verificación de la franja",
        "The connection complies in all combinations; {label} governs it.": "El nudo cumple en todas las combinaciones. Gobierna {label}.",
        "The connection does not comply; {label} governs it.": "El nudo no cumple. Gobierna {label}.",
        "The connection is not fully checked; see {label}.": "La verificación del nudo está incompleta. Ver {label}.",
        "Factor for the eccentricity of the load": "Factor por la excentricidad de la carga",
        "Reduced perimeter": "Perímetro reducido",
        "Modulus of the perimeter for Mx": "Módulo del perímetro para Mx",
        "Modulus of the perimeter for My": "Módulo del perímetro para My",
        "Longitudinal reinforcement ratio": "Cuantía de armadura longitudinal",
        "Least concrete shear stress": "Tensión de corte mínima del hormigón",
        "Closer than 2d": "Más cerca que 2d",
        "Mx that goes into β": "Mx que entra en β",
        "My that goes into β": "My que entra en β",
        "Steel of one row": "Armadura de una fila",
        "Steel one row needs": "Armadura que necesita una fila",
        "Perimeter that is enough": "Perímetro que alcanza",
        "Effective strength of the reinforcement": "Tensión eficaz de la armadura",
        "Reinforcement": "Armadura",
        "Detailing of the reinforcement": "Detalle de la armadura",
        "Clause": "Artículo",
        "Slab thickness": "Espesor de la losa",
        "First row from the face": "Primera fila desde la cara",
        "Rows of reinforcement": "Filas de armadura",
        "Spacing between rows": "Separación entre filas",
        "Spacing between legs, first rows": "Separación entre ramas, primeras filas",
        "Spacing between legs, outer rows": "Separación entre ramas, filas exteriores",
        "Area of one leg": "Área de una rama",
        "The connection does not comply: the detailing of the reinforcement is out of its limits.": "El nudo no cumple. El detalle de la armadura queda fuera de sus límites.",
        "Only punching is checked here: the flexure of the slab goes apart.": "Acá se verifica solo el punzonado. La flexión de la losa va aparte.",
        "The round contour is an exploratory model: review the moment transfer on its arcs.": "El contorno circular es un modelo exploratorio. Revisar la transferencia de momentos en los arcos.",
    }
)
