from datetime import date, datetime
from types import SimpleNamespace

from odoo.tests import TransactionCase, tagged


def _line(emission, created, invoice_id, number=False, note_number=False):
    return SimpleNamespace(
        emission_date=emission, invoice_number=number, numero_debit_credit=note_number,
        invoice_id=SimpleNamespace(create_date=created, id=invoice_id))


@tagged("post_install", "-at_install")
class TestFiscalBookOrder(TransactionCase):
    """Los libros de ventas y de compras salen en orden cronologico (fecha y hora)."""

    def _ordered(self, lines):
        key = self.env["account.fiscal.book"]._line_sort_key
        return sorted(lines, key=key)

    def test_credit_note_goes_after_its_invoice_on_the_same_day(self):
        day = date(2026, 9, 24)
        invoices = [
            _line(day, datetime(2026, 9, 24, 9, 0), 1, number="INV/2026/00001"),
            _line(day, datetime(2026, 9, 24, 10, 0), 2, number="INV/2026/00002"),
            _line(day, datetime(2026, 9, 24, 11, 0), 3, number="INV/2026/00003"),
            _line(day, datetime(2026, 9, 24, 12, 0), 4, number="INV/2026/00004"),
        ]
        note = _line(day, datetime(2026, 9, 24, 12, 30), 5, note_number="RINV/2026/00001")
        ordered = self._ordered([note] + invoices)
        self.assertEqual(ordered[-1], note)  # antes quedaba de primera
        self.assertEqual(ordered[:4], invoices)

    def test_date_comes_first_then_time(self):
        early = _line(date(2026, 9, 23), datetime(2026, 9, 25, 8, 0), 9, number="INV/2026/00009")
        late = _line(date(2026, 9, 24), datetime(2026, 9, 24, 8, 0), 1, number="INV/2026/00001")
        self.assertEqual(self._ordered([late, early]), [early, late])

    def test_notes_do_not_jump_ahead_by_having_an_empty_invoice_number(self):
        day = date(2026, 9, 24)
        invoice = _line(day, datetime(2026, 9, 24, 9, 0), 1, number="INV/2026/00001")
        note = _line(day, datetime(2026, 9, 24, 15, 0), 2, note_number="RINV/2026/00001")
        self.assertEqual(self._ordered([note, invoice]), [invoice, note])

    def test_lines_of_the_same_document_keep_their_order(self):
        day = date(2026, 9, 24)
        a = _line(day, datetime(2026, 9, 24, 9, 0), 1, number="INV/2026/00001")
        b = _line(day, datetime(2026, 9, 24, 9, 0), 1, number="INV/2026/00001")
        self.assertEqual(self._ordered([a, b]), [a, b])

    def test_a_line_without_invoice_does_not_break_the_order(self):
        day = date(2026, 9, 24)
        orphan = SimpleNamespace(
            emission_date=day, invoice_number="X", numero_debit_credit=False, invoice_id=False)
        invoice = _line(day, datetime(2026, 9, 24, 9, 0), 1, number="INV/2026/00001")
        self.assertEqual(self._ordered([invoice, orphan]), [orphan, invoice])
