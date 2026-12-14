"""Cuentas de nómina en el plan de FYC (módulo l10n_ve_fyc_chart).

El módulo trabaja con sus códigos de siempre; en una compañía con el plan FYC se traducen a los de
Contabilidad. OJO: varios códigos viejos existen en el plan FYC con otro significado (610301 es
«Patente de Industria y Comercio», 610401 «Depreciación Edificios»…), por eso la traducción es
obligatoria. Sin dependencias de Odoo para poder comprobarla sola.
"""
FYC_TEMPLATE = "ve_fyc"

FYC_CODES = {
    "110202": "11030303",  # adelanto de sueldo
    "610101": "610101", "610102": "610105", "610103": "610106", "610104": "610107", "610105": "610115",
    "610201": "610103", "210502": "21040907",
    "210507": "21050102", "210704": "210401", "210501": "210401", "210508": "210407",
    "610301": "610118", "610303": "610118", "610302": "610120", "610304": "610119",
    "610305": "610305", "210510": "21040907",
    "210601": "2104101", "210602": "2104103", "210603": "2104102",
    "220101": "220301", "220102": "220302",
    "610401": "610108", "610402": "610109", "610403": "610110", "610404": "610131", "610405": "610111",
    "510105": "510304", "210511": "210201", "430105": "4305",
}
# IVSS, RPE, FAOV e INCES por pagar: el plan FYC separa lo retenido al trabajador del aporte patronal
FYC_PAYABLE_WORKER = {"210503": "21040904", "210505": "21040904", "210504": "21040906", "210506": "21040902"}
FYC_PAYABLE_EMPLOYER = {"210503": "21040903", "210505": "21040903", "210504": "21040905", "210506": "21040901"}


def fyc_code(code, employer=False):
    payable = FYC_PAYABLE_EMPLOYER if employer else FYC_PAYABLE_WORKER
    return payable.get(code) or FYC_CODES[code]


def account_code(company, code, employer=False):
    """Código de la cuenta en el plan de `company`."""
    if company.chart_template != FYC_TEMPLATE:
        return code
    return fyc_code(code, employer)
