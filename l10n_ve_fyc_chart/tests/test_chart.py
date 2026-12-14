import csv

from odoo.tests import TransactionCase, tagged
from odoo.tools.misc import file_open

from odoo.addons.l10n_ve_full.hooks import FYC_ACCOUNT_CODES, fix_iva_accounts_and_taxes


def _csv(name):
    with file_open("l10n_ve_fyc_chart/data/template/%s" % name, "r") as handle:
        return list(csv.DictReader(handle))


@tagged("post_install", "-at_install")
class TestVeFycChartData(TransactionCase):
    """Coherencia de los datos del plan, sin cargarlo."""

    def test_codes_are_unique_and_at_least_four_digits(self):
        codes = [row["code"] for row in _csv("account.account-ve_fyc.csv")]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(min(len(code) for code in codes), 4)

    def test_thirty_five_accounts_can_be_reconciled(self):
        rows = _csv("account.account-ve_fyc.csv")
        self.assertEqual(sum(row["reconcile"] == "True" for row in rows), 35)
        for row in rows:
            if row["account_type"] in ("asset_receivable", "liability_payable"):
                self.assertEqual(row["reconcile"], "True", row["code"])

    def test_every_account_used_by_the_localization_exists(self):
        codes = {row["code"] for row in _csv("account.account-ve_fyc.csv")}
        self.assertFalse(set(FYC_ACCOUNT_CODES.values()) - codes)
        if "l10n.ve.payroll.concept" in self.env:
            from odoo.addons.l10n_ve_bw_payroll.models import fyc_accounts
            used = set(fyc_accounts.FYC_CODES.values()) | set(fyc_accounts.FYC_PAYABLE_WORKER.values()) \
                | set(fyc_accounts.FYC_PAYABLE_EMPLOYER.values())
            self.assertFalse(used - codes)


@tagged("post_install", "-at_install")
class TestVeFycChartLoad(TransactionCase):
    """Carga del plan en una compañía nueva."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref("base.VES").active = True
        cls.company = cls.env["res.company"].create(
            {"name": "Prueba plan FYC", "country_id": cls.env.ref("base.ve").id})
        cls.env.user.company_ids |= cls.company
        cls.env["account.chart.template"].try_loading("ve_fyc", company=cls.company, install_demo=False)

    def _code(self, account):
        return account.with_company(self.company).code

    def _accounts(self):
        return self.env["account.account"].with_company(self.company).search(
            [("company_ids", "in", self.company.id)])

    def test_all_accounts_with_their_exact_codes_and_no_extra_ones(self):
        codes = sorted(self._accounts().mapped("code"))
        self.assertEqual(codes, sorted(row["code"] for row in _csv("account.account-ve_fyc.csv")))

    def test_company_defaults(self):
        company = self.company
        self.assertEqual(company.currency_id.name, "VES")
        for field_name, code in (
                ("account_journal_suspense_account_id", "11010904"), ("transfer_account_id", "11010903"),
                ("income_currency_exchange_account_id", "4204"), ("expense_currency_exchange_account_id", "6307"),
                ("account_journal_early_pay_discount_gain_account_id", "4205"),
                ("account_journal_early_pay_discount_loss_account_id", "410302"),
                ("default_cash_difference_income_account_id", "4304"),
                ("default_cash_difference_expense_account_id", "6407"),
                ("income_account_id", "410101"), ("expense_account_id", "610231")):
            self.assertEqual(self._code(company[field_name]), code, field_name)
        partner = self.env["res.partner"].with_company(company).create({"name": "Cliente"})
        self.assertEqual(self._code(partner.property_account_receivable_id), "110302")
        self.assertEqual(self._code(partner.property_account_payable_id), "210201")

    def test_outstanding_accounts_keep_the_names_of_accounting(self):
        names = {account.code: account.with_context(lang="en_US").name for account in self._accounts()}
        self.assertEqual(names["11010901"], "Recibos Pendientes por Conciliar (Puente Odoo)")
        self.assertEqual(names["11010902"], "Pagos Pendientes por Conciliar (Puente Odoo)")

    def test_bank_and_cash_journals_use_the_accounts_of_the_plan(self):
        journals = self.env["account.journal"].search(
            [("company_id", "=", self.company.id), ("type", "in", ("bank", "cash"))])
        self.assertEqual(len(journals), 12)
        self.assertEqual(sorted(self._code(j.default_account_id) for j in journals), sorted(
            row["code"] for row in _csv("account.account-ve_fyc.csv") if row["account_type"] == "asset_cash"))
        self.assertEqual(len(journals.filtered(lambda j: j.currency_id.name == "USD")), 4)

    def test_withholding_itf_and_igtf_accounts(self):
        fix_iva_accounts_and_taxes(self.env)
        Journal = self.env["account.journal"].with_company(self.company)
        for journal_code, code in (("RISC", "21050101"), ("RISV", "110502")):
            journal = Journal.search([("company_id", "=", self.company.id), ("code", "=", journal_code)])
            self.assertEqual(self._code(journal.default_islr_account), code, journal_code)
        self.assertEqual(self._code(self.company.account_wh_itf_id), "610307")
        self.assertEqual(self._code(self.company.account_debit_wh_igtf_id), "21050304")
        self.assertEqual(self._code(self.company.account_credit_wh_igtf_id), "610307")
        taxes = self.env["account.tax"].search([("company_id", "=", self.company.id), ("active", "=", True)])
        self.assertEqual(len(taxes.filtered(lambda t: t.name == "IVA 16% (Ventas)")), 1)
        # no se crearon cuentas fuera del plan
        self.assertEqual(len(self._accounts()), len(_csv("account.account-ve_fyc.csv")))

    def test_payroll_rules_use_the_accounts_of_the_plan(self):
        if "l10n.ve.payroll.concept" not in self.env:
            self.skipTest("La nómina no está instalada")
        from odoo.addons.l10n_ve_bw_payroll.hooks import map_rule_accounts
        map_rule_accounts(self.env, self.company)
        for xmlid, debit, credit in (
                ("rule_ve_reg_basic", "610101", False), ("rule_ve_reg_bnoct", "610105", False),
                ("rule_ve_reg_ivss_emp", "21040904", False), ("rule_ve_reg_ivss_pat", "610118", "21040903"),
                ("rule_ve_reg_faov_emp", "21040906", False), ("rule_ve_reg_faov_pat", "610120", "21040905"),
                ("rule_ve_reg_inces_pat", "610119", "21040901"), ("rule_ve_util_inces_emp", "21040902", False),
                ("rule_ve_reg_adelanto", "11030303", False), ("rule_ve_reg_net", False, "210401"),
                ("rule_ve_liq_net", False, "210407"), ("rule_ve_hon_net", False, "210201")):
            rule = self.env.ref("l10n_ve_bw_payroll.%s" % xmlid).with_company(self.company)
            self.assertEqual(self._code(rule.account_debit) if rule.account_debit else False, debit, xmlid)
            self.assertEqual(self._code(rule.account_credit) if rule.account_credit else False, credit, xmlid)
        self.assertEqual(len(self._accounts()), len(_csv("account.account-ve_fyc.csv")))


@tagged("post_install", "-at_install")
class TestVeFycInstalador(TransactionCase):
    """Puerta de entrada para el script de la laptop."""

    def test_diagnostico_devuelve_datos_simples(self):
        datos = self.env["fyc.instalador"].diagnostico()
        self.assertEqual(set(datos["modulos"]), {"l10n_ve_full", "l10n_ve_fyc_chart", "l10n_ve_bw_payroll"})
        self.assertEqual(datos["esperado"]["cuentas"], len(_csv("account.account-ve_fyc.csv")))
        self.assertEqual(datos["esperado"]["grupos"], len(_csv("account.group-ve_fyc.csv")))
        self.assertIsInstance(datos["datos_de_ejemplo"], bool)
        self.assertTrue(datos["companias"])

    def test_solo_un_administrador_puede_usarlo(self):
        from odoo.exceptions import AccessError
        from odoo.tests.common import new_test_user
        usuario = new_test_user(self.env, login="sin_permiso_instalador", groups="base.group_user")
        with self.assertRaises(AccessError):
            self.env["fyc.instalador"].with_user(usuario).diagnostico()
        with self.assertRaises(AccessError):
            self.env["fyc.instalador"].with_user(usuario).ejecutar()
