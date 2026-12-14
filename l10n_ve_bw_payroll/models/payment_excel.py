# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
"""Lector de los Excel de pagos manuales (bonos, etc.) que RRHH prepara para cada banco.

Funciones puras (sin ORM). Reconocen las listas simples que se usan hoy:
- Banesco: columnas Monto, RIF, (nombre sin título), CORREO, CUENTA BANCARIA, BANCO.
- Mercantil: columnas CUENTA BANCARIA, (nombre sin título), CI, Asignacion; con una fila TOTAL.
Se identifican por los títulos de las columnas, no por su posición, así que sirven en cualquier
orden y con columnas extra.
"""
import io
import re
import unicodedata

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000
HEADER_SCAN_ROWS = 15
AMOUNT_HEADERS = ("monto", "asignacion", "importe", "total a pagar", "pago")
NAME_HEADERS = ("nombre", "beneficiario", "trabajador", "empleado")


def _norm(value):
    text = unicodedata.normalize("NFKD", str(value if value is not None else ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip().lower()


def read_rows(content, filename=""):
    """Filas (listas de valores) de cada hoja del archivo .xlsx o .xls."""
    if len(content) > MAX_BYTES:
        raise ValueError("El archivo es demasiado grande (máximo 5 MB).")
    name = (filename or "").lower()
    if name.endswith(".xls") or content[:4] == b"\xd0\xcf\x11\xe0":
        try:
            import xlrd
        except ImportError as exc:
            raise ValueError(
                "No se puede leer un archivo .xls en este servidor: guárdelo como .xlsx "
                "(Excel > Guardar como > Libro de Excel) y vuélvalo a cargar.") from exc
        book = xlrd.open_workbook(file_contents=content)
        return [[[sheet.cell_value(r, c) for c in range(sheet.ncols)] for r in range(sheet.nrows)]
                for sheet in book.sheets() if sheet.visibility == 0]
    try:
        import openpyxl
        book = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception as exc:  # archivo dañado o de otro tipo
        raise ValueError("No se pudo leer el archivo: ¿es un Excel (.xlsx o .xls)?") from exc
    sheets = []
    for sheet in book.worksheets:
        if sheet.sheet_state == "visible":
            sheets.append([list(row) for row in sheet.iter_rows(values_only=True)])
    return sheets


def _find_header(rows):
    """(índice de la fila de títulos, {campo: columna}) o (None, None)."""
    for index, row in enumerate(rows[:HEADER_SCAN_ROWS]):
        heads = [_norm(c) for c in row]
        cols = {}
        for col, head in enumerate(heads):
            if not head:
                continue
            if "cuenta" in head and "account" not in cols:
                cols["account"] = col
            elif head in AMOUNT_HEADERS and "amount" not in cols:
                cols["amount"] = col
            elif head in ("rif", "r.i.f.") and "rif" not in cols:
                cols["rif"] = col
            elif head in ("ci", "c.i.", "cedula", "cedula de identidad") and "ci" not in cols:
                cols["ci"] = col
            elif any(k in head for k in ("correo", "email", "e-mail")) and "email" not in cols:
                cols["email"] = col
            elif any(k in head for k in NAME_HEADERS) and "name" not in cols:
                cols["name"] = col
        if "account" in cols and "amount" in cols:
            if "name" not in cols:
                # el nombre suele ir en una columna sin título
                for col, head in enumerate(heads):
                    if not head and any(
                            isinstance(r[col] if col < len(r) else None, str) and (r[col] or "").strip()
                            for r in rows[index + 1:index + 6]):
                        cols["name"] = col
                        break
            return index, cols
    return None, None


def _number(value):
    """Número de una celda; admite texto como «1.234,56» o «1234.56». None si no es un número."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[^0-9,.\-]", "", str(value))
    if not text or text in ("-", ".", ","):
        return None
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def _cell(row, col):
    return row[col] if col is not None and col < len(row) else None


def split_document(rif=None, ci=None):
    """(letra, número de cédula) a partir de un RIF (letra + 8 dígitos + verificador) o de una
    cédula suelta. (None, None) si no se puede."""
    rif_text = re.sub(r"[^A-Za-z0-9]", "", str(rif or "")).upper()
    if re.fullmatch(r"[VEJGP][0-9]{9}", rif_text):
        return rif_text[0], int(rif_text[1:9])
    ci_text = re.sub(r"[^A-Za-z0-9]", "", str(int(ci) if isinstance(ci, float) and ci == int(ci) else (ci or ""))).upper()
    letter = ci_text[0] if ci_text[:1] in ("V", "E", "J", "G", "P") else "V"
    digits = ci_text[1:] if ci_text[:1] in ("V", "E", "J", "G", "P") else ci_text
    if digits.isdigit() and 1 <= len(digits) <= 9:
        return letter, int(digits)
    return None, None


def parse_payments(sheets):
    """Pagos del archivo: (lista de dicts, total que declara el archivo o None).

    Cada pago: {row, account, name, email, amount, letter, number}. `account` queda como texto
    tal cual (la validación de longitud y banco la hace quien lo usa)."""
    for rows in sheets:
        index, cols = _find_header(rows)
        if cols is None:
            continue
        payments, declared = [], None
        for offset, row in enumerate(rows[index + 1:index + 1 + MAX_ROWS]):
            texts = [_norm(c) for c in row if isinstance(c, str)]
            amount = _number(_cell(row, cols["amount"]))
            if "total" in texts:  # fila de totales del archivo
                if amount is not None:
                    declared = amount
                continue
            raw_account = _cell(row, cols["account"])
            if raw_account in (None, ""):
                continue
            if isinstance(raw_account, float):
                # un número de 20 dígitos guardado como número pierde dígitos en Excel
                account = "%d" % raw_account if raw_account < 1e15 else ""
            else:
                account = re.sub(r"[\s\-]", "", str(raw_account))
            letter, number = split_document(_cell(row, cols.get("rif")), _cell(row, cols.get("ci")))
            payments.append({
                "row": index + 2 + offset, "account": account,
                "name": re.sub(r"\s+", " ", str(_cell(row, cols.get("name")) or "")).strip(),
                "email": str(_cell(row, cols.get("email")) or "").strip(),
                "amount": round(amount or 0.0, 2), "letter": letter, "number": number,
            })
        return payments, declared
    raise ValueError(
        "No se encontraron las columnas del archivo. Debe tener, como mínimo, los títulos "
        "«CUENTA BANCARIA» y «Monto» (o «Asignacion»), además del nombre y la cédula o el RIF.")
