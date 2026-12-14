from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestIslrConceptCodes(TransactionCase):
    """La lista de conceptos de ISLR muestra los códigos de sus tasas, separados por coma."""

    def _concept(self, codes):
        return self.env["account.wh.islr.concept"].create({
            "name": "Concepto de prueba",
            "rate_ids": [(0, 0, {"code": code, "base": 100, "minimum": 0, "wh_perc": 3, "subtract": 0})
                         for code in codes],
        })

    def test_codes_are_sorted_and_joined_by_comma(self):
        self.assertEqual(self._concept(["004", "002", "003"]).rate_codes, "002, 003, 004")

    def test_repeated_codes_appear_once(self):
        self.assertEqual(self._concept(["002", "002", "003"]).rate_codes, "002, 003")

    def test_concept_without_rates_has_no_codes(self):
        self.assertFalse(self._concept([]).rate_codes)
