from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from odoo.addons.l10n_ve_full.report import invoice_preprinted_layout as layout


@tagged("post_install", "-at_install")
class TestInvoicePreprinted(TransactionCase):
    """Factura de cliente sobre el formato preimpreso (papel carta)."""

    def test_amounts_use_the_venezuelan_format(self):
        self.assertEqual(layout.fmt_amount(7562390.04), "7.562.390,04")
        self.assertEqual(layout.fmt_amount(1.0), "1,00")
        self.assertEqual(layout.fmt_amount(876.7976, 4), "876,7976")
        self.assertEqual(layout.fmt_amount(False), "0,00")

    def test_long_descriptions_wrap_and_keep_blank_lines(self):
        lines = layout.wrap_text("A" * 40 + " " + "B" * 40 + "\n\nfin", layout.DESCRIPTION_CHARS)
        self.assertEqual(lines, ["A" * 40, "B" * 40, "", "fin"])

    def test_quantity_price_and_subtotal_only_on_the_first_line_of_a_row(self):
        rows = [{"kind": "product", "text_lines": ["uno", "dos"], "qty": "1,00", "price": "5,00", "subtotal": "5,00"}]
        first, second = layout.item_lines(rows)
        self.assertEqual((first["qty"], first["price"], first["subtotal"]), ("1,00", "5,00", "5,00"))
        self.assertEqual((second["qty"], second["price"], second["subtotal"]), ("", "", ""))
        self.assertAlmostEqual(second["top"] - first["top"], layout.ROW_PITCH)

    def test_rows_that_do_not_fit_are_counted(self):
        rows = [{"kind": "product", "text_lines": ["x"]}] * (layout.MAX_ROWS + 1)
        self.assertGreater(layout.row_count(rows), layout.MAX_ROWS)

    def test_totals_move_down_with_each_extra_vat_rate(self):
        one = layout.totals_layout([{"rate": "16", "amount": "1,00"}])
        two = layout.totals_layout([{"rate": "16", "amount": "1,00"}, {"rate": "8", "amount": "1,00"}])
        self.assertAlmostEqual(two["total_top"] - one["total_top"], layout.TOTALS_PITCH)
        self.assertAlmostEqual(two["legend_top"] - one["legend_top"], layout.TOTALS_PITCH)

    def test_address_is_limited_to_the_room_on_the_form(self):
        lines = layout.address_lines(", ".join(["Avenida Principal de Bello Monte"] * 6))
        self.assertEqual(len(lines), layout.ADDRESS_MAX_LINES)

    def _customer_invoice(self):
        income = self.env["account.account"].search([("account_type", "=", "income")], limit=1)
        journal = self.env["account.journal"].search(
            [("type", "=", "sale"), ("company_id", "=", self.env.company.id)], limit=1)
        if not income or not journal:
            self.skipTest("La base de pruebas no tiene plan de cuentas ni diario de ventas")
        company_partner = self.env["res.partner"].create({
            "name": "Cliente de prueba, C.A.", "street": "Av. Principal", "city": "Caracas", "phone": "0212 2008700"})
        contact = self.env["res.partner"].create({
            "name": "Carla Gomez", "parent_id": company_partner.id, "phone": "0212 5551234"})
        return self.env["account.move"].create({
            "move_type": "out_invoice",
            "journal_id": journal.id,
            "partner_id": contact.id,
            "invoice_date": "2026-11-18",
            "invoice_line_ids": [
                (0, 0, {"name": "Servicio de pruebas", "quantity": 2, "price_unit": 100.0,
                        "account_id": income.id, "tax_ids": [(5, 0, 0)]}),
                (0, 0, {"display_type": "line_note", "name": "Orden de servicio: 1816"}),
            ],
        })

    def test_form_data_of_a_real_customer_invoice(self):
        invoice = self._customer_invoice()
        form = self.env["report.l10n_ve_full.report_invoice_preprinted"]._form_data(invoice)
        self.assertEqual(form["customer"], "Cliente de prueba, C.A.")
        self.assertEqual(form["attention"], "Carla Gomez")
        self.assertEqual(form["phone"], "0212 5551234")
        self.assertEqual(form["date"], "18/11/2026")
        self.assertEqual(form["subtotal"], "200,00")
        self.assertEqual([line["text"] for line in form["items"]], ["Servicio de pruebas", "Orden de servicio: 1816"])
        self.assertEqual(form["items"][0]["qty"], "2,00")
        self.assertEqual(form["totals"]["iva_rows"][0]["amount"], "0,00")

    def test_the_report_renders_for_a_real_customer_invoice(self):
        invoice = self._customer_invoice()
        html, _kind = self.env["ir.actions.report"]._render_qweb_html(
            "l10n_ve_full.report_invoice_preprinted", invoice.ids)
        text = html if isinstance(html, str) else html.decode()
        self.assertIn("Cliente de prueba", text)
        # Lo que recibe wkhtmltopdf debe declarar la codificacion, o salen mal los acentos y la enie
        report = self.env.ref("l10n_ve_full.action_report_invoice_preprinted")
        body = str(report._prepare_html(html, report_model="account.move")[0][0])
        self.assertIn('charset="utf-8"', body[:1024])

    def test_only_customer_invoices_can_be_printed_on_the_form(self):
        report = self.env["report.l10n_ve_full.report_invoice_preprinted"]
        for kind in ("out_refund", "in_invoice", "entry"):
            move = self.env["account.move"].new({"move_type": kind})
            with self.assertRaises(UserError, msg=kind):
                report._form_data(move)
