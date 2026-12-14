# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import PayslipVeCommon


@tagged("post_install", "-at_install")
class TestHoursDeduction(PayslipVeCommon):
    """Sueldo por montos totales y deducciones por horas («Permiso no remunerado»)."""

    def _concept(self):
        return self.env["l10n.ve.payroll.concept"].search([("name", "=", "Permiso no remunerado")])

    def _add_hours(self, slip, hours):
        rule = self._concept().rule_ids.filtered(lambda r: r.struct_id == slip.struct_id)
        return self.env["l10n.ve.payslip.adjust"].create({
            "payslip_id": slip.id, "kind": "add", "rule_id": rule.id, "value": hours})

    def test_the_concept_exists_and_is_by_hours(self):
        concept = self._concept()
        self.assertEqual(len(concept), 1)
        self.assertTrue(concept.by_hours)
        self.assertEqual(concept.kind, "deduccion")
        self.assertFalse(concept.company_id)
        self.assertEqual(concept.rule_ids.struct_id, self.struct_regular | self.struct_obrero)

    def test_hours_times_hourly_wage(self):
        # Sueldo 500 / 30 = 16,6667 por día; entre 8 horas = 2,0833 por hora
        slip = self._make_payslip()
        net = self._line(slip, "NET")
        self._add_hours(slip, 8.0)
        self.assertAlmostEqual(self._line(slip, self._concept().code), -500.0 / 30.0, places=2)
        self.assertLess(self._line(slip, "NET"), net)
        self.assertAlmostEqual(self._line(slip, "BASIC"), 500.0, places=2)

    def test_basic_is_never_prorated(self):
        slip = self._make_payslip()
        self.assertAlmostEqual(self._line(slip, "BASIC"), 500.0, places=2)
        self.assertAlmostEqual(slip._ve_basic_wage(), 500.0, places=2)

    def test_hours_are_deducted_in_the_second_fortnight_only(self):
        self.version.write({"schedule_pay": "semi-monthly", "wage": 500.0})
        q1 = self._make_payslip(date_from="2026-07-01", date_to="2026-07-15")
        q2 = self._make_payslip(date_from="2026-07-16", date_to="2026-07-31")
        self._add_hours(q1, 8.0)
        self._add_hours(q2, 8.0)
        self.assertAlmostEqual(self._line(q1, self._concept().code), 0.0, places=2)
        self.assertAlmostEqual(self._line(q2, self._concept().code), -500.0 / 30.0, places=2)

    def test_by_hours_only_for_plain_deductions(self):
        Concept = self.env["l10n.ve.payroll.concept"]
        for vals in ({"kind": "asignacion"}, {"is_percent": True}, {"amount_usd": True}):
            with self.assertRaises(UserError, msg=str(vals)):
                Concept.create(dict({"name": "Horas %s" % list(vals)[0], "kind": "deduccion",
                                     "by_hours": True}, **vals))

    def test_the_names_of_the_advance_are_adelanto_de_sueldo(self):
        for code in ("VE_ADELANTO", "VE_ADELANTO_DESC"):
            rule = self.struct_regular.rule_ids.filtered(lambda r, c=code: r.code == c)
            self.assertEqual(rule.name, "Adelanto de Sueldo", code)

    def test_no_worked_days_lines_in_the_payslip(self):
        # «Asistencia» es la fila de «Días trabajados» que genera Odoo con las entradas de trabajo;
        # como se paga por montos totales, las nóminas de la localización no la generan.
        if "use_worked_day_lines" not in self.env["hr.payroll.structure"]._fields:
            self.skipTest("Esta versión de hr_payroll no tiene use_worked_day_lines")
        self.assertFalse(self.struct_regular.use_worked_day_lines)
        self.assertFalse(self._make_payslip().worked_days_line_ids)
