# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import PayslipVeCommon


@tagged("post_install", "-at_install")
class TestPayslipAdjust(PayslipVeCommon):

    def _concept(self, **kw):
        vals = {"name": "Bono de Prueba", "kind": "asignacion",
                "is_salary": False, "is_percent": False}
        vals.update(kw)
        return self.env["l10n.ve.payroll.concept"].create(vals)

    def _rule(self, concept, slip):
        return concept.rule_ids.filtered(lambda r: r.struct_id == slip.struct_id)

    def _add(self, slip, concept, value):
        return self.env["l10n.ve.payslip.adjust"].create({
            "payslip_id": slip.id, "kind": "add",
            "rule_id": self._rule(concept, slip).id, "value": value})

    def _legal(self, slip, code, kind, value=0.0, reason="Corrección autorizada"):
        rule = slip.struct_id.rule_ids.filtered(lambda r: r.code == code)
        return self.env["l10n.ve.payslip.adjust"].create({
            "payslip_id": slip.id, "kind": kind, "rule_id": rule.id,
            "value": value, "reason": reason})

    def test_concept_creates_rules_in_empleado_and_obrero(self):
        concept = self._concept()
        self.assertEqual(concept.code, "VE_AJ_%03d" % concept.id)
        self.assertEqual(
            concept.rule_ids.struct_id, self.struct_regular | self.struct_obrero)

    def test_add_non_salary_changes_net_only(self):
        slip = self._make_payslip()
        net, islr, basic = self._line(slip, "NET"), self._line(slip, "VE_ISLR"), self._line(slip, "BASIC")
        self._add(slip, self._concept(), 100.0)
        self.assertAlmostEqual(self._line(slip, self._concept_code(slip)), 100.0, places=2)
        self.assertAlmostEqual(self._line(slip, "NET"), net + 100.0, places=2)
        self.assertAlmostEqual(self._line(slip, "VE_ISLR"), islr, places=2)
        self.assertAlmostEqual(self._line(slip, "BASIC"), basic, places=2)

    def _concept_code(self, slip):
        return slip.l10n_ve_adjust_ids.rule_id.code

    def test_add_salary_concept_feeds_legal_bases(self):
        slip = self._make_payslip()
        islr = self._line(slip, "VE_ISLR")
        self._add(slip, self._concept(name="Bono Salarial", is_salary=True), 100.0)
        # ARI 10 %: el ISLR retiene 10 % más del monto agregado
        self.assertAlmostEqual(self._line(slip, "VE_ISLR"), islr - 10.0, places=2)

    def test_add_percent_of_basic(self):
        slip = self._make_payslip()
        basic = self._line(slip, "BASIC")
        self._add(slip, self._concept(name="Prima", is_percent=True), 10.0)
        self.assertAlmostEqual(self._line(slip, self._concept_code(slip)), basic * 0.10, places=2)

    def test_add_deduction_is_negative(self):
        slip = self._make_payslip()
        net = self._line(slip, "NET")
        self._add(slip, self._concept(name="Préstamo", kind="deduccion"), 50.0)
        self.assertAlmostEqual(self._line(slip, self._concept_code(slip)), -50.0, places=2)
        self.assertAlmostEqual(self._line(slip, "NET"), net - 50.0, places=2)

    def test_legal_adjust_requires_reason(self):
        slip = self._make_payslip()
        with self.assertRaises(ValidationError):
            self._legal(slip, "BASIC", "modify", 400.0, reason="")

    def test_modify_basic_cascades_to_deductions(self):
        slip = self._make_payslip()
        islr = self._line(slip, "VE_ISLR")
        adj = self._legal(slip, "BASIC", "modify", 400.0)
        self.assertAlmostEqual(self._line(slip, "BASIC"), 400.0, places=2)
        self.assertAlmostEqual(adj.previous_amount, 500.0, places=2)
        self.assertLess(abs(self._line(slip, "VE_ISLR")), abs(islr))

    def test_modify_deduction_keeps_sign(self):
        slip = self._make_payslip()
        self._legal(slip, "VE_ISLR", "modify", 7.0)
        self.assertAlmostEqual(self._line(slip, "VE_ISLR"), -7.0, places=2)

    def test_remove_concept(self):
        slip = self._make_payslip()
        self._legal(slip, "VE_ISLR", "remove")
        self.assertAlmostEqual(self._line(slip, "VE_ISLR"), 0.0, places=2)

    def test_adjust_survives_recompute_and_unlink_restores(self):
        slip = self._make_payslip()
        net = self._line(slip, "NET")
        adj = self._add(slip, self._concept(), 100.0)
        slip.compute_sheet()
        self.assertAlmostEqual(self._line(slip, "NET"), net + 100.0, places=2)
        adj.unlink()
        self.assertAlmostEqual(self._line(slip, "NET"), net, places=2)

    def test_total_lines_cannot_be_adjusted(self):
        slip = self._make_payslip()
        with self.assertRaises(ValidationError):
            self._legal(slip, "NET", "modify", 1.0)

    def test_locked_once_slip_is_validated(self):
        slip = self._make_payslip()
        adj = self._add(slip, self._concept(), 100.0)
        slip.action_payslip_done()
        with self.assertRaises(UserError):
            adj.write({"value": 5.0})
        with self.assertRaises(UserError):
            adj.unlink()
        with self.assertRaises(UserError):
            self._add(slip, self._concept(name="Otro"), 1.0)

    def test_honorarios_admits_adjustments(self):
        slip = self.env["hr.payslip"].create({
            "name": "Hon", "employee_id": self.employee.id, "company_id": self.company.id,
            "struct_id": self.struct_honorarios.id,
            "date_from": "2026-07-01", "date_to": "2026-07-31"})
        concept = self._concept(name="Bono honorarios", honorarios=True)
        self.env["l10n.ve.payslip.adjust"].create({
            "payslip_id": slip.id, "kind": "add",
            "rule_id": concept.rule_ids[:1].id, "value": 50.0})
        self.assertAlmostEqual(self._line(slip, concept.code), 50.0, places=2)
        self.assertAlmostEqual(self._line(slip, "NET"), 50.0, places=2)

    def test_wizard_creates_reuses_concept_and_applies_to_run(self):
        slip = self._make_payslip()
        Wizard = self.env["l10n.ve.adjust.wizard"]
        wiz = Wizard.create({
            "payslip_id": slip.id, "scope": "one", "new_name": "Viático",
            "kind": "asignacion", "is_salary": False, "value": 30.0})
        wiz.action_apply()
        concept = self.env["l10n.ve.payroll.concept"].search([("name", "=", "Viático")])
        self.assertEqual(len(concept), 1)
        self.assertAlmostEqual(self._line(slip, concept.code), 30.0, places=2)
        # Segundo uso con el mismo nombre: reutiliza el concepto y actualiza el valor
        Wizard.create({
            "payslip_id": slip.id, "scope": "one", "new_name": "viático", "value": 45.0}).action_apply()
        self.assertEqual(self.env["l10n.ve.payroll.concept"].search_count([("name", "=ilike", "viático")]), 1)
        self.assertAlmostEqual(self._line(slip, concept.code), 45.0, places=2)

    def test_wizard_proposes_the_concept_amount(self):
        concept = self._concept(name="Bono 10%", is_percent=True, fixed_amount=True, amount=10.0)
        slip = self._make_payslip()
        wiz = self.env["l10n.ve.adjust.wizard"].new({
            "payslip_id": slip.id, "scope": "one", "concept_id": concept.id})
        wiz._onchange_concept_id()
        self.assertEqual(wiz.value, 10.0)

    def test_wizard_on_honorarios_slip_creates_a_honorarios_concept(self):
        slip = self.env["hr.payslip"].create({
            "name": "Hon", "employee_id": self.employee.id, "company_id": self.company.id,
            "struct_id": self.struct_honorarios.id,
            "date_from": "2026-07-01", "date_to": "2026-07-31"})
        self.env["l10n.ve.adjust.wizard"].create({
            "payslip_id": slip.id, "scope": "one", "new_name": "Bono único",
            "kind": "asignacion", "value": 75.0}).action_apply()
        concept = self.env["l10n.ve.payroll.concept"].search([("name", "=", "Bono único")])
        self.assertTrue(concept.honorarios)
        self.assertAlmostEqual(self._line(slip, concept.code), 75.0, places=2)

