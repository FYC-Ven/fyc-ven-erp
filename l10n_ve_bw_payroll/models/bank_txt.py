# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
"""Formateadores de los archivos TXT de pago de nómina para los bancos.

Funciones puras (sin ORM) para poder probarlas contra los archivos reales de cada banco.

Banesco: plataforma "Pago a Proveedores" (PAYMUL), ancho fijo, Latin-1, CRLF tras cada línea.
Mercantil: nómina (BAMRVECA), 400 posiciones por línea, Latin-1, CRLF entre líneas y NINGUNO al
final. Layouts reconstruidos de los archivos reales generados por los Excel de cada banco; ver la
validación en tests/test_bank_txt.py y el detalle de columnas en cada línea.
"""
import re
import unicodedata

BANESCO_SUDEBAN = "0134"
MERCANTIL_SUDEBAN = "0105"
# Parte final fija de cada línea de pago de Mercantil (posiciones 187 a 400): ceros, espacios y
# ceros que el banco espera tal cual (en todos los archivos de ejemplo es idéntica).
MERCANTIL_TAIL = "0" * 15 + " " * 50 + "0000" + " " * 110 + "0" * 35


def clean_name(value, width=35):
    """Mayúsculas, sin acentos ni símbolos, espacios simples; como lo exige el banco."""
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^A-Za-z0-9 ]+", " ", text.upper())
    return re.sub(r" +", " ", text).strip()[:width]


def cents(amount):
    """Monto en céntimos enteros (sin separadores, como van en el archivo)."""
    return int(round(round(amount, 2) * 100))


def banesco_proveedores_txt(*, order_no, pay_date, generated_at, ordenante_rif, ordenante_name,
                            debit_account, payees, record_seq=5, desc_code="42"):
    """Archivo de Banesco de pago a proveedores/nómina.

    payees: lista de dicts {amount_cents, account(20 dígitos), rif(10, sin guiones), name, email}.
    pay_date y generated_at son date/datetime. Devuelve bytes (Latin-1, CRLF).
    """
    if not payees:
        raise ValueError("No hay pagos que incluir en el archivo.")
    total = sum(p["amount_cents"] for p in payees)
    lines = [
        "HDRBANESCO" + " " * 8 + "ED" + "  " + "95BPAYMULP",
        "01SCV" + " " * 32 + "9" + "  " + str(order_no).ljust(35) + generated_at.strftime("%Y%m%d%H%M%S"),
        ("02" + "%08d" % record_seq + " " * 22 + ordenante_rif.ljust(17)
         + ordenante_name[:35].ljust(35) + "%015d" % total + "VES " + debit_account
         + " " * 14 + "BANESCO" + " " * 4 + pay_date.strftime("%Y%m%d")),
    ]
    for i, p in enumerate(payees, 1):
        lines.append(
            "03" + "%08d" % i + " " * 22 + "%015d" % p["amount_cents"] + "VES" + p["account"]
            + " " * 10 + p["account"][:4] + " " * 10 + p["rif"].ljust(10) + " " * 7
            + clean_name(p["name"]).ljust(70) + (p.get("email") or "")[:70].ljust(70)
            + " " * 131 + desc_code.ljust(3))
    lines.append("06" + "%015d" % 1 + "%015d" % len(payees) + "%015d" % total)
    return ("\r\n".join(lines) + "\r\n").encode("latin-1")


def mercantil_nomina_txt(*, control, pay_date, ordenante_rif, debit_account, payees, product_code=58):
    """Archivo de Mercantil de pago de nómina (cada línea de 400 posiciones, Latin-1).

    Línea 1 (cabecera): "1" + "BAMRVECA" + 4 espacios + control (15 dígitos) + "NOMIN" +
    código (10 dígitos) + RIF de la empresa (letra + 15 dígitos) + nº de pagos (8) + total en céntimos
    (17) + fecha de pago AAAAMMDD + cuenta a debitar (20), y ceros hasta las 400 posiciones.
    Líneas de pago: "2" + letra de la cédula + cédula (15) + "1000000000000" + 30 espacios + cuenta
    (20) + monto en céntimos (17) + letra + cédula (15) + código (10 dígitos) + "000" + nombre (60)
    + cola fija. `product_code` es 58 en casi todos los archivos de ejemplo y 222 en dos de 28 pagos.

    payees: lista de dicts {amount_cents, account(20 dígitos), id_letter, id_number, name}.
    Las líneas van separadas por CRLF y el archivo termina SIN salto de línea (como los reales).
    """
    if not payees:
        raise ValueError("No hay pagos que incluir en el archivo.")
    total = sum(p["amount_cents"] for p in payees)
    head = ("1BAMRVECA" + " " * 4 + "%015d" % control + "NOMIN" + "%010d" % product_code
            + ordenante_rif[0] + ordenante_rif[1:].rjust(15, "0") + "%08d" % len(payees)
            + "%017d" % total + pay_date.strftime("%Y%m%d") + debit_account)
    lines = [head.ljust(400, "0")]
    for p in payees:
        doc = "%015d" % int(p["id_number"])
        lines.append(
            "2" + p["id_letter"] + doc + "1000000000000" + " " * 30 + p["account"]
            + "%017d" % p["amount_cents"] + p["id_letter"] + doc + "%010d000" % product_code
            + clean_name(p["name"], 60).ljust(60) + MERCANTIL_TAIL)
    return "\r\n".join(lines).encode("latin-1")


def fmt_amount(value):
    """1234567.89 -> 1.234.567,89 (para los mensajes)."""
    return "{:,.2f}".format(value).translate({44: 46, 46: 44})
