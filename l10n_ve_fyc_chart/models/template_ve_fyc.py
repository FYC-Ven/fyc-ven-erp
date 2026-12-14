"""Plan de cuentas de FYC (Contabilidad, versión 2026-12-04).

Las cuentas, grupos e impuestos están en `data/template/*-ve_fyc.csv`, generados del Excel de
Contabilidad. Aquí van las cuentas por defecto de la compañía y los diarios de caja y banco.
"""
from odoo import models
from odoo.addons.account.models.chart_template import template

TEMPLATE = "ve_fyc"

# Odoo crea (o renombra) por su cuenta las cuentas de cobros y pagos pendientes buscando estos ids;
# por eso las cuentas 11010901 y 11010902 los usan. Al terminar la carga se les devuelve el nombre.
NOMBRES_PUENTE = {
    "account_journal_payment_debit_account_id": "Recibos Pendientes por Conciliar (Puente Odoo)",
    "account_journal_payment_credit_account_id": "Pagos Pendientes por Conciliar (Puente Odoo)",
}

# (clave del diario, tipo, código, nombre, cuenta, moneda). La moneda va en el diario, no en la cuenta.
# «cash» y «bank» son las claves de los diarios que Odoo crea siempre. Los números de cuenta bancaria
# no van en el código: se completan en cada diario.
DIARIOS = (
    ("cash", "cash", "CAJA", "Caja Chica Moneda Local", "11010101", False),
    ("ve_fyc_cajad", "cash", "CAJAD", "Caja Chica Moneda Extranjera", "11010102", "base.USD"),
    ("ve_fyc_bpro", "bank", "BPRO", "Banco Provincial", "11010201", False),
    ("bank", "bank", "BMER", "Banco Mercantil", "11010202", False),
    ("ve_fyc_btes", "bank", "BTES", "Banco del Tesoro", "11010203", False),
    ("ve_fyc_bbfc", "bank", "BBFC", "Banco BFC", "11010204", False),
    ("ve_fyc_bban", "bank", "BBAN", "Banco Banesco", "11010205", False),
    ("ve_fyc_bcre", "bank", "BCRE", "Banco Bancrecer", "11010206", False),
    ("ve_fyc_bbnc", "bank", "BBNC", "Banco BNC", "11010207", False),
    ("ve_fyc_boce", "bank", "BOCE", "Ocean Bank (USD)", "11010301", "base.USD"),
    ("ve_fyc_bbav", "bank", "BBAV", "Banesco Cuenta Verde (USD)", "11010302", "base.USD"),
    ("ve_fyc_bmed", "bank", "BMED", "Banco Mercantil (USD)", "11010303", "base.USD"),
)


class AccountChartTemplate(models.AbstractModel):
    _inherit = "account.chart.template"

    @template(TEMPLATE)
    def _get_ve_fyc_template_data(self):
        return {
            "name": "Venezuela FYC",
            # El código más corto del plan tiene 4 dígitos. Con un valor mayor, Odoo rellena con ceros los
            # códigos cortos (4204 quedaría como 42040000).
            "code_digits": "4",
            "property_account_receivable_id": "ve_fyc_110302",
            "property_account_payable_id": "ve_fyc_210201",
        }

    @template(TEMPLATE, "res.company")
    def _get_ve_fyc_res_company(self):
        return {
            self.env.company.id: {
                "account_fiscal_country_id": "base.ve",
                "bank_account_code_prefix": "110102",
                "cash_account_code_prefix": "110101",
                "transfer_account_code_prefix": "110109",
                "transfer_account_id": "ve_fyc_11010903",
                "account_journal_suspense_account_id": "ve_fyc_11010904",
                "account_default_pos_receivable_account_id": "ve_fyc_110302",
                "income_currency_exchange_account_id": "ve_fyc_4204",
                "expense_currency_exchange_account_id": "ve_fyc_6307",
                "account_journal_early_pay_discount_gain_account_id": "ve_fyc_4205",
                "account_journal_early_pay_discount_loss_account_id": "ve_fyc_410302",
                "default_cash_difference_income_account_id": "ve_fyc_4304",
                "default_cash_difference_expense_account_id": "ve_fyc_6407",
                "account_sale_tax_id": "ve_fyc_tax_iva16_sale",
                "account_purchase_tax_id": "ve_fyc_tax_iva16_purchase",
                "income_account_id": "ve_fyc_410101",
                "expense_account_id": "ve_fyc_610231",
                "account_stock_journal_id": "inventory_valuation",
                "account_stock_valuation_id": "ve_fyc_110401",
            },
        }

    @template(TEMPLATE, "account.account")
    def _get_ve_fyc_account_account(self):
        return {"ve_fyc_110401": {"account_stock_variation_id": "ve_fyc_5101"}}

    @template(TEMPLATE, "account.journal")
    def _get_ve_fyc_account_journal(self):
        journals = {}
        for key, journal_type, code, name, account, currency in DIARIOS:
            vals = {
                "name": name, "type": journal_type, "code": code,
                "default_account_id": "ve_fyc_%s" % account, "show_on_dashboard": True,
            }
            if currency:
                vals["currency_id"] = currency
            journals[key] = vals
        return journals

    def _pre_load_data(self, template_code, company, template_data, data):
        if template_code == TEMPLATE:
            self.env.ref("base.USD").active = True
        return super()._pre_load_data(template_code, company, template_data, data)

    def _post_load_data(self, template_code, company, template_data):
        res = super()._post_load_data(template_code, company, template_data)
        if template_code == TEMPLATE:
            chart = self.with_company(company or self.env.company)
            for xmlid, name in NOMBRES_PUENTE.items():
                account = chart.ref(xmlid, raise_if_not_found=False)
                if account:
                    account.with_context(lang="en_US").name = name
        return res
