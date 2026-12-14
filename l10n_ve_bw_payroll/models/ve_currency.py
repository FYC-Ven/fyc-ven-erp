# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo import _
from odoo.exceptions import UserError


def usd_to_company(env, company, amount, date):
    """Convierte un monto expresado en USD a la moneda de la compañía a la
    tasa de `date`. Con compañía en USD devuelve el monto tal cual. Sin tasa
    cargada falla en voz alta: res.currency._convert cae en silencio a 1:1 y
    eso aquí sería un recibo errado."""
    company_currency = company.currency_id
    usd = env.ref("base.USD")
    if company_currency == usd:
        return amount
    rate = env["res.currency"]._get_conversion_rate(usd, company_currency, company, date)
    if not rate or rate == 1.0:
        raise UserError(_(
            "No hay tasa USD → %s cargada al %s: cargue la tasa del dólar en "
            "Contabilidad > Monedas antes de calcular la nómina.",
            company_currency.name, date))
    return amount * rate


def fmt_ve(value, digits=2):
    """Número con el formato venezolano: miles con punto y decimales con coma (1.234.567,89)."""
    return ("{:,.%df}" % digits).format(value or 0.0).translate({44: 46, 46: 44})
