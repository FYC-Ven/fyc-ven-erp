# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
import base64
import io
from datetime import date

import openpyxl

from odoo.exceptions import UserError
from odoo.tests import tagged

from ..models import payment_excel
from .common import PayslipVeCommon

MERCANTIL_ACC_1 = "01050000000000000001"
MERCANTIL_ACC_2 = "01050000000000000002"
BANESCO_ACC = "01340000000000000003"


def _xlsx(rows):
    book = openpyxl.Workbook()
    sheet = book.active
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


MERCANTIL_ROWS = [
    ["CUENTA BANCARIA", None, "CI", "Asignacion"],
    [MERCANTIL_ACC_1, "PEREZ, ANA", 1234567, 26020],
    [MERCANTIL_ACC_2, "GOMEZ LUIS", 87654321, 208160.5],
    [None, None, None, None],
    [None, None, "TOTAL", 234180.5],
]
BANESCO_ROWS = [
    ["Monto", "RIF", None, "CORREO", "CUENTA BANCARIA", "BANCO"],
    [58545.0, "V012345674", "ANTEQUERA MIRTHA", "m@x.com", BANESCO_ACC, "BANESCO"],
]


@tagged("post_install", "-at_install")
class TestPaymentExcel(PayslipVeCommon):
    """Lector de los Excel de pagos manuales (datos inventados, sin personas reales)."""

    def _parse(self, rows):
        return payment_excel.parse_payments(payment_excel.read_rows(_xlsx(rows), "x.xlsx"))

    def test_mercantil_layout_and_declared_total(self):
        payments, declared = self._parse(MERCANTIL_ROWS)
        self.assertEqual(len(payments), 2)
        self.assertEqual(declared, 234180.5)
        first = payments[0]
        self.assertEqual(
            (first["account"], first["name"], first["amount"], first["letter"], first["number"]),
            (MERCANTIL_ACC_1, "PEREZ, ANA", 26020.0, "V", 1234567))
        self.assertEqual(payments[1]["amount"], 208160.5)

    def test_banesco_layout_uses_rif_without_check_digit(self):
        payments, declared = self._parse(BANESCO_ROWS)
        self.assertIsNone(declared)
        pay = payments[0]
        self.assertEqual((pay["name"], pay["email"], pay["letter"], pay["number"]),
                         ("ANTEQUERA MIRTHA", "m@x.com", "V", 1234567))
        self.assertEqual(pay["amount"], 58545.0)

    def test_columns_in_any_order(self):
        rows = [["Asignacion", "CI", "Nombre", "CUENTA BANCARIA"],
                [100, 1234567, "ANA", MERCANTIL_ACC_1]]
        payments, _declared = self._parse(rows)
        self.assertEqual(payments[0]["account"], MERCANTIL_ACC_1)
        self.assertEqual(payments[0]["name"], "ANA")

    def test_amount_text_with_comma(self):
        self.assertEqual(payment_excel._number("1.234,56"), 1234.56)
        self.assertEqual(payment_excel._number("26020"), 26020.0)
        self.assertIsNone(payment_excel._number("abc"))

    def test_file_without_the_columns_is_rejected(self):
        with self.assertRaises(ValueError):
            self._parse([["a", "b"], [1, 2]])

    def test_not_an_excel_is_rejected(self):
        with self.assertRaises(ValueError):
            payment_excel.read_rows(b"esto no es un excel", "x.xlsx")


@tagged("post_install", "-at_install")
class TestManualPayment(PayslipVeCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Bank = cls.env["res.bank"]
        cls.mercantil = Bank.create({"name": "Mercantil", "l10n_ve_sudeban_code": "0105"})
        cls.banesco = Bank.create({"name": "Banesco", "l10n_ve_sudeban_code": "0134"})
        PayrollBank = cls.env["l10n.ve.payroll.bank"]
        cls.merc_cfg = PayrollBank.create({
            "name": "Mercantil", "bank_id": cls.mercantil.id, "company_id": cls.company.id,
            "bank_format": "mercantil", "sudeban_code": "0105", "file_prefix": "m",
            "ordenante_rif": "J306005773", "debit_account": "01050000000000009999",
            "control_next": 454})
        cls.banesco_cfg = PayrollBank.create({
            "name": "Banesco", "bank_id": cls.banesco.id, "company_id": cls.company.id,
            "bank_format": "banesco", "ordenante_rif": "J306005773",
            "ordenante_name": "FYC Grupo", "debit_account": "01340000000000009999",
            "control_next": 550})

    def _payment(self, bank, rows, **kw):
        vals = {"bank_id": bank.id, "company_id": self.company.id, "pay_date": date(2026, 11, 20),
                "excel_file": base64.b64encode(_xlsx(rows)), "excel_filename": "pagos.xlsx"}
        vals.update(kw)
        return self.env["l10n.ve.manual.payment"].create(vals)

    def test_mercantil_flow_generates_the_file(self):
        pay = self._payment(self.merc_cfg, MERCANTIL_ROWS)
        pay.action_read_file()
        self.assertEqual((pay.line_count, pay.error_count), (2, 0))
        self.assertAlmostEqual(pay.total_amount, 234180.5, places=2)
        pay.action_generate()
        self.assertEqual(pay.state, "generated")
        self.assertEqual(pay.control_number, 454)
        self.assertEqual(self.merc_cfg.control_next, 455)
        self.assertEqual(pay.txt_attachment_id.name, "m454p20261120.txt")
        lines = pay.txt_attachment_id.raw.decode("latin-1").split("\r\n")
        self.assertEqual([len(l) for l in lines], [400, 400, 400])
        self.assertEqual(lines[0][59:67], "00000002")
        self.assertEqual(lines[1][:17], "2V000000001234567")
        self.assertEqual(lines[1][80:97], "00000000002602000")

    def test_banesco_flow_generates_the_file(self):
        pay = self._payment(self.banesco_cfg, BANESCO_ROWS, pay_type="h")
        pay.action_read_file()
        self.assertEqual((pay.line_count, pay.error_count), (1, 0))
        pay.action_generate()
        self.assertEqual(pay.txt_attachment_id.name, "b550h20261120.txt")
        lines = pay.txt_attachment_id.raw.decode("latin-1").split("\r\n")[:-1]
        self.assertEqual([len(l) for l in lines], [32, 89, 156, 385, 47])
        self.assertEqual(lines[3][50:70], BANESCO_ACC)
        self.assertEqual(lines[3][111:127], "ANTEQUERA MIRTHA")

    def test_account_of_another_bank_blocks_the_file(self):
        rows = [MERCANTIL_ROWS[0], [BANESCO_ACC, "OTRO BANCO", 1234567, 100]]
        pay = self._payment(self.merc_cfg, rows)
        pay.action_read_file()
        self.assertEqual(pay.error_count, 1)
        self.assertIn("0105", pay.line_ids.error)
        with self.assertRaises(UserError):
            pay.action_generate()
        self.assertEqual(self.merc_cfg.control_next, 454)  # no gastó número de control

    def test_fixing_a_line_clears_the_problem(self):
        rows = [MERCANTIL_ROWS[0], ["123", "ANA", 1234567, 100]]
        pay = self._payment(self.merc_cfg, rows)
        pay.action_read_file()
        self.assertEqual(pay.error_count, 1)
        pay.line_ids.account = MERCANTIL_ACC_1
        self.assertEqual(pay.error_count, 0)

    def test_generated_cannot_be_read_again_or_deleted(self):
        pay = self._payment(self.merc_cfg, MERCANTIL_ROWS)
        pay.action_read_file()
        pay.action_generate()
        with self.assertRaises(UserError):
            pay.action_read_file()
        with self.assertRaises(UserError):
            pay.action_generate()
        with self.assertRaises(UserError):
            pay.unlink()

    def test_total_mismatch_is_reported(self):
        rows = [r[:] for r in MERCANTIL_ROWS]
        rows[-1][3] = 999
        pay = self._payment(self.merc_cfg, rows)
        pay.action_read_file()
        self.assertIn("no coincide", pay.message_ids[0].body)
