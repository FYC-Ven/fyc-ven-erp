"""Medidas y reglas de la factura que se imprime sobre el formato preimpreso (papel carta).

Todo está en milímetros, medidos desde la esquina superior izquierda de la hoja y tomados de las dos
facturas de muestra (en bolívares y en dólares). No depende de Odoo para poder probarse sola.
"""
import textwrap

# --- papel y letra
PAGE_WIDTH = 215.9
PAGE_HEIGHT = 279.4
LINE_HEIGHT = 4.2  # alto de un renglón de texto

# --- zona de los renglones de la factura
FIRST_ROW_CENTER = 94.7  # centro vertical del primer renglón
ROW_PITCH = 4.3
MAX_ROWS = 18  # renglones que caben entre los títulos de la tabla y los totales
DESCRIPTION_CHARS = 55  # caracteres por renglón de la descripción (letra de 10 pt)
ADDRESS_CHARS = 46
ADDRESS_FIRST_CENTER = 58.5
ADDRESS_PITCH = 4.3
ADDRESS_MAX_LINES = 3

# --- totales
TOTALS_FIRST_CENTER = 177.6
TOTALS_PITCH = 5.05
LEGEND_TOP = 197.1  # «ESTA FACTURA VA SIN ENMENDADURAS…» con un solo renglón de IVA


def fmt_amount(value, decimals=2):
    """Importe con el formato venezolano: 7.562.390,04"""
    text = "{:,.{d}f}".format(value or 0.0, d=decimals)
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def wrap_text(text, width):
    """Parte un texto en renglones, respetando los saltos de línea y los renglones en blanco."""
    lines = []
    for raw in (text or "").splitlines() or [""]:
        parts = textwrap.wrap(raw, width=width, break_long_words=True) or [""]
        lines.extend(parts)
    return lines


def row_count(rows):
    """Renglones que ocupan las filas de la factura (cada fila ocupa al menos uno)."""
    return sum(max(len(row["text_lines"]), 1) for row in rows)


def item_lines(rows):
    """Aplana las filas en renglones visuales con su posición vertical (`top`, en mm).

    Cada fila trae `text_lines` y, si es de producto, `qty`, `price` y `subtotal` ya formateados;
    esos tres solo salen en el primer renglón de la fila.
    """
    lines = []
    index = 0
    for row in rows:
        for position, text in enumerate(row["text_lines"] or [""]):
            first = position == 0
            lines.append({
                "top": round(FIRST_ROW_CENTER + ROW_PITCH * index - LINE_HEIGHT / 2, 2),
                "text": text,
                "indent": row.get("kind") == "note",
                "qty": row.get("qty", "") if first else "",
                "price": row.get("price", "") if first else "",
                "subtotal": row.get("subtotal", "") if first else "",
            })
            index += 1
    return lines


def address_lines(address):
    return [
        {"top": round(ADDRESS_FIRST_CENTER + ADDRESS_PITCH * i - LINE_HEIGHT / 2, 2), "text": text}
        for i, text in enumerate(wrap_text(address, ADDRESS_CHARS)[:ADDRESS_MAX_LINES])
    ]


def totals_layout(iva_rows):
    """Posición de SUBTOTAL, de cada renglón de IVA, del TOTAL y de la leyenda de enmendaduras."""
    def top(index):
        return round(TOTALS_FIRST_CENTER + TOTALS_PITCH * index - LINE_HEIGHT / 2, 2)

    rows = [{"top": top(i + 1), **row} for i, row in enumerate(iva_rows)]
    return {
        "subtotal_top": top(0),
        "iva_rows": rows,
        "total_top": top(len(iva_rows) + 1),
        "legend_top": round(LEGEND_TOP + TOTALS_PITCH * (len(iva_rows) - 1), 2),
    }
