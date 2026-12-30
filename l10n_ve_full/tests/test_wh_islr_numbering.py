from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestWhIslrNumbering(TransactionCase):
    """La retención de ISLR sigue los criterios de numeración de la de IVA."""

    def test_customers_and_suppliers_use_different_internal_references(self):
        Doc = self.env["account.wh.islr.doc"]
        self.assertTrue(Doc.with_context(default_type="out_invoice").retencion_seq_get().startswith("RISLRV/"))
        self.assertTrue(Doc.with_context(default_type="in_invoice").retencion_seq_get().startswith("RE/ISLR/"))

    def test_supplier_number_uses_year_and_month_of_the_accounting_date(self):
        Doc = self.env["account.wh.islr.doc"]
        first = Doc.new({"type": "in_invoice", "date_ret": "2025-12-15"})._supplier_number()
        second = Doc.new({"type": "in_refund", "date_ret": "2025-12-20"})._supplier_number()
        self.assertEqual((len(first), first[:6], second[:6]), (14, "202512", "202512"))
        self.assertEqual(int(second[6:]), int(first[6:]) + 1)

    def test_customer_voucher_without_14_digits_cannot_be_done(self):
        for number in (False, "2026", "2026-12-00044627"):
            doc = self.env["account.wh.islr.doc"].new({"type": "out_invoice", "number": number})
            with self.assertRaises(UserError, msg=str(number)):
                doc.action_confirm()
