# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import PayslipVeCommon


@tagged("post_install", "-at_install")
class TestConceptAuto(PayslipVeCommon):

    def _concept(self, **kw):
        vals = {"name": "Bono Fijo", "kind": "asignacion", "auto_apply": True,
                "fixed_amount": True, "amount": 100.0, "fortnight": "both"}
        vals.update(kw)
        return self.env["l10n.ve.payroll.concept"].create(vals)

    def test_auto_concept_applies_without_adjustment(self):
        slip = self._make_payslip()
        net = self._line(slip, "NET")
        concept = self._concept()
        slip.compute_sheet()
        self.assertAlmostEqual(self._line(slip, concept.code), 100.0, places=2)
        self.assertAlmostEqual(self._line(slip, "NET"), net + 100.0, places=2)

    def test_fortnight_selection(self):
        concept = self._concept(fortnight="2")
        first = self._make_payslip(date_from="2026-07-01", date_to="2026-07-15")
        second = self._make_payslip(date_from="2026-07-16", date_to="2026-07-31")
        self.assertAlmostEqual(self._line(first, concept.code), 0.0, places=2)
        self.assertAlmostEqual(self._line(second, concept.code), 100.0, places=2)

    def test_adjustment_overrides_the_fixed_amount(self):
        concept = self._concept()
        slip = self._make_payslip()
        rule = concept.rule_ids.filtered(lambda r: r.struct_id == slip.struct_id)
        self.env["l10n.ve.payslip.adjust"].create({
            "payslip_id": slip.id, "kind": "add", "rule_id": rule.id, "value": 40.0})
        self.assertAlmostEqual(self._line(slip, concept.code), 40.0, places=2)

    def test_removing_an_auto_concept_from_one_slip(self):
        concept = self._concept()
        slip = self._make_payslip()
        rule = concept.rule_ids.filtered(lambda r: r.struct_id == slip.struct_id)
        self.assertAlmostEqual(self._line(slip, concept.code), 100.0, places=2)
        self.env["l10n.ve.payslip.adjust"].create({
            "payslip_id": slip.id, "kind": "remove", "rule_id": rule.id,
            "reason": "No le corresponde este mes"})
        self.assertAlmostEqual(self._line(slip, concept.code), 0.0, places=2)

    def test_percent_of_basic(self):
        concept = self._concept(is_percent=True, amount=10.0)
        slip = self._make_payslip()
        self.assertAlmostEqual(
            self._line(slip, concept.code), self._line(slip, "BASIC") * 0.10, places=2)

    def test_auto_forces_fixed_amount(self):
        # Aunque la pantalla no envíe "Monto fijo" (campo de solo lectura), un Fijo lo lleva siempre
        concept = self._concept(fixed_amount=False)
        self.assertTrue(concept.fixed_amount)
        concept.write({"auto_apply": False, "fixed_amount": False})
        concept.write({"auto_apply": True})
        self.assertTrue(concept.fixed_amount)

    def test_auto_requires_an_amount(self):
        with self.assertRaises(UserError):
            self._concept(amount=0.0)

    def test_concept_without_honorarios_flag_lives_in_employee_and_worker(self):
        concept = self._concept()
        self.assertEqual(
            concept.rule_ids.struct_id, self.struct_regular | self.struct_obrero)

    # --- una sola vez: no fijo, con monto fijo --------------------------------------------------

    def _run(self, reference_date):
        run = self.env["l10n.ve.payroll.run"].create({
            "company_id": self.company.id, "payroll_type": "empleado_mensual",
            "reference_date": reference_date})
        run.action_generate()
        return run

    def test_once_concept_applies_only_to_the_next_run(self):
        concept = self._concept(auto_apply=False)  # no fijo, con monto fijo
        first = self._run("2026-07-10")
        self.assertEqual(concept.once_run_id, first)
        self.assertAlmostEqual(self._line(first.payslip_ids, concept.code), 100.0, places=2)
        first.action_issue()
        second = self._run("2026-08-10")
        self.assertAlmostEqual(self._line(second.payslip_ids, concept.code), 0.0, places=2)
        self.assertEqual(concept.once_run_id, first)

    def test_cancelling_the_run_releases_the_once_concept(self):
        concept = self._concept(auto_apply=False)
        first = self._run("2026-07-10")
        first.action_cancel()
        self.assertFalse(concept.once_run_id)
        second = self._run("2026-08-10")
        self.assertAlmostEqual(self._line(second.payslip_ids, concept.code), 100.0, places=2)

    def test_once_concept_survives_recompute_in_its_run(self):
        concept = self._concept(auto_apply=False)
        run = self._run("2026-07-10")
        run.action_recompute()
        self.assertAlmostEqual(self._line(run.payslip_ids, concept.code), 100.0, places=2)

    def test_concept_without_fixed_amount_is_not_applied_alone(self):
        concept = self._concept(auto_apply=False, fixed_amount=False, amount=0.0)
        run = self._run("2026-07-10")
        self.assertAlmostEqual(self._line(run.payslip_ids, concept.code), 0.0, places=2)

    def test_concept_of_another_company_is_ignored(self):
        other = self.env["res.company"].create({"name": "Otra Cia"})
        concept = self._concept(company_id=other.id)
        slip = self._make_payslip()
        self.assertAlmostEqual(self._line(slip, concept.code), 0.0, places=2)

    # --- contrapartida en la 2ª quincena -------------------------------------------------------

    def _with_counterpart(self, **kw):
        vals = {"name": "Adelanto", "fortnight": "1", "counterpart_on": True,
                "counterpart_name": "Descuento adelanto"}
        vals.update(kw)
        return self._concept(**vals)

    def test_counterpart_is_the_opposite_in_second_fortnight(self):
        concept = self._with_counterpart()
        child = concept.counterpart_ids
        self.assertEqual(len(child), 1)
        self.assertEqual(child.kind, "deduccion")
        self.assertEqual(child.fortnight, "2")
        self.assertEqual(child.amount, 100.0)
        self.assertEqual(child.name, "Descuento adelanto")
        first = self._make_payslip(date_from="2026-07-01", date_to="2026-07-15")
        second = self._make_payslip(date_from="2026-07-16", date_to="2026-07-31")
        self.assertAlmostEqual(self._line(first, concept.code), 100.0, places=2)
        self.assertAlmostEqual(self._line(first, child.code), 0.0, places=2)
        self.assertAlmostEqual(self._line(second, concept.code), 0.0, places=2)
        self.assertAlmostEqual(self._line(second, child.code), -100.0, places=2)

    def test_counterpart_reduces_the_net_of_second_fortnight(self):
        second = self._make_payslip(date_from="2026-07-16", date_to="2026-07-31")
        net = self._line(second, "NET")
        self._with_counterpart()
        second.compute_sheet()
        self.assertAlmostEqual(self._line(second, "NET"), net - 100.0, places=2)

    def test_counterpart_is_hidden_from_the_concept_list(self):
        concept = self._with_counterpart()
        listed = self.env["l10n.ve.payroll.concept"].search([("counterpart_of_id", "=", False)])
        self.assertIn(concept, listed)
        self.assertNotIn(concept.counterpart_ids, listed)

    def test_counterpart_follows_the_amount(self):
        concept = self._with_counterpart()
        concept.amount = 250.0
        self.assertEqual(concept.counterpart_ids.amount, 250.0)

    def test_counterpart_is_archived_when_turned_off(self):
        concept = self._with_counterpart()
        concept.counterpart_on = False
        self.assertFalse(concept.counterpart_ids.active)
        concept.counterpart_on = True
        self.assertTrue(concept.counterpart_ids.active)
        self.assertEqual(len(concept.counterpart_ids), 1)

    def test_counterpart_is_archived_with_its_concept(self):
        concept = self._with_counterpart()
        concept.active = False
        self.assertFalse(concept.counterpart_ids.active)

    def test_counterpart_of_a_deduction_is_an_assignment(self):
        concept = self._with_counterpart(
            name="Préstamo", kind="deduccion", counterpart_name="Reintegro préstamo")
        self.assertEqual(concept.counterpart_ids.kind, "asignacion")

    def test_counterpart_only_for_fixed_first_fortnight(self):
        with self.assertRaises(UserError):
            self._with_counterpart(fortnight="both")
        with self.assertRaises(UserError):
            self._with_counterpart(counterpart_name="")

    def test_counterpart_in_honorarios_lives_in_honorarios_structure(self):
        concept = self._with_counterpart(honorarios=True)
        self.assertEqual(concept.counterpart_ids.rule_ids.struct_id, self.struct_honorarios)
