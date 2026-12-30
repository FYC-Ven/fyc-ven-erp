from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestRateConfirm(TransactionCase):

    def _invoice(self, days=0):
        income = self.env["account.account"].search([("account_type", "=", "income")], limit=1)
        journal = self.env["account.journal"].search(
            [("type", "=", "sale"), ("company_id", "=", self.env.company.id)], limit=1)
        if not income or not journal:
            self.skipTest("La base de pruebas no tiene plan de cuentas ni diario de ventas")
        company_currency = self.env.company.currency_id
        currency = self.env.ref("base.EUR" if company_currency.name == "USD" else "base.USD")
        currency.active = True
        today = fields.Date.context_today(self.env.user)
        root = self.env.company.root_id
        rate = self.env["res.currency.rate"].search(
            [("currency_id", "=", currency.id), ("company_id", "=", root.id), ("name", "=", today)])
        if not rate:
            self.env["res.currency.rate"].create(
                {"currency_id": currency.id, "company_id": root.id, "name": today, "rate": 0.5})
        return self.env["account.move"].create({
            "move_type": "out_invoice",
            "journal_id": journal.id,
            "currency_id": currency.id,
            "partner_id": self.env["res.partner"].create({"name": "Cliente de la tasa"}).id,
            "invoice_date": today + timedelta(days=days),
            "invoice_line_ids": [
                (0, 0, {"name": "Servicio", "quantity": 1, "price_unit": 100.0,
                        "account_id": income.id, "tax_ids": [(5, 0, 0)]})],
        })

    def test_confirming_from_the_screen_asks_first(self):
        invoice = self._invoice()
        action = invoice.with_context(disable_abnormal_invoice_detection=False).action_post()
        self.assertEqual(action["res_model"], "l10n_ve.rate.confirm")
        self.assertEqual(invoice.state, "draft")
        wizard = self.env["l10n_ve.rate.confirm"].browse(action["res_id"])
        self.assertEqual(wizard.rate_date, invoice.invoice_date)
        self.assertTrue(wizard.updated_on)
        wizard.action_confirm()
        self.assertEqual(invoice.state, "posted")

    def test_an_old_rate_is_flagged(self):
        info = self._invoice(days=10)._ve_rate_info()
        self.assertIn("10", info["warning"])

    def test_programmatic_posting_is_not_interrupted(self):
        invoice = self._invoice()
        invoice.action_post()
        self.assertEqual(invoice.state, "posted")
