from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestWhIvaCustomerNumber(TransactionCase):
    """El número de comprobante de la retención de IVA de un cliente es obligatorio."""

    def test_confirming_a_customer_voucher_without_number_is_rejected(self):
        for number in (False, "", "   "):
            voucher = self.env["account.wh.iva"].new({"type": "out_invoice", "number": number})
            with self.assertRaises(UserError, msg="número %r" % number):
                voucher.confirm_check()

    def test_credit_and_debit_notes_of_customers_too(self):
        for kind in ("out_refund", "out_debit"):
            voucher = self.env["account.wh.iva"].new({"type": kind})
            with self.assertRaises(UserError, msg=kind):
                voucher.confirm_check()

    def test_the_check_does_not_apply_to_suppliers(self):
        # el comprobante de un proveedor lo numera el sistema: la validación del número no aplica
        voucher = self.env["account.wh.iva"].new({"type": "in_invoice"})
        voucher._check_customer_number()  # no debe lanzar nada

    def test_wizard_requires_the_number_for_customers(self):
        partner = self.env["res.partner"].create({"name": "Cliente de prueba"})
        for number in (False, "   "):
            wizard = self.env["account.wh.iva.record.retention"].create(
                {"partner_id": partner.id, "control_number": number})
            with self.assertRaises(UserError, msg="número %r" % number):
                wizard.generate_retention_iva()

    def test_customer_number_needs_14_digits(self):
        Voucher = self.env["account.wh.iva"]
        for number in ("2026", "2026120004462", "202612000446270", "2026-12-00044627", "2026120004462A"):
            with self.assertRaises(UserError, msg=number):
                Voucher._validate_customer_number(number)
        self.assertEqual(Voucher._validate_customer_number(" 20261200044627 "), "20261200044627")

    def test_supplier_number_uses_year_and_month_of_the_accounting_date(self):
        first = self.env["account.wh.iva"].new({"type": "in_invoice", "date_ret": "2025-12-15"})._supplier_number()
        second = self.env["account.wh.iva"].new({"type": "in_debit", "date_ret": "2025-12-20"})._supplier_number()
        self.assertEqual((len(first), first[:6], second[:6]), (14, "202512", "202512"))
        self.assertEqual(int(second[6:]), int(first[6:]) + 1, "facturas y notas de débito comparten correlativo")

