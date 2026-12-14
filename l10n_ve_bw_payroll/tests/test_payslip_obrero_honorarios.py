# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import PayslipVeCommon


@tagged("post_install", "-at_install")
class TestPayslipObrero(PayslipVeCommon):
    """Fase 1: solo el pago semanal regular del Obrero (sueldo + IVSS/RPE/FAOV/
    ISLR/INCES). Sin anticipo, sin vacaciones/utilidades/liquidación/horas
    extra/cesta ticket todavía."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.obrero = cls.env["hr.employee"].create({
            "name": "Obrero de Prueba",
            "company_id": cls.company.id,
        })
        cls.obrero.version_id.write({
            "wage": 500.0,
            "contract_date_start": "2026-01-15",
            "structure_type_id": cls.env.ref(
                "l10n_ve_bw_payroll.structure_type_worker_ve").id,
            "schedule_pay": "weekly",
            "l10n_ve_ari_percentage": 10.0,
        })

    def test_basic_weekly_wage(self):
        # Semana con exactamente 1 lunes (2026-07-06 al 2026-07-10)
        slip = self._make_payslip(
            struct=self.struct_obrero, employee=self.obrero,
            date_from="2026-07-06", date_to="2026-07-10")
        self.assertAlmostEqual(self._line(slip, "BASIC"), 500.0 / 30.0 * 7.0, places=2)

    def test_no_adelanto_concepts(self):
        slip = self._make_payslip(
            struct=self.struct_obrero, employee=self.obrero,
            date_from="2026-07-06", date_to="2026-07-12")
        for code in ("VE_ADELANTO", "VE_ADELANTO_DESC"):
            self.assertFalse(slip.line_ids.filtered(lambda l, code=code: l.code == code),
                              "El obrero no debe tener anticipo de sueldo")

    def test_legal_deductions_present_with_monday(self):
        # Semana 2026-07-06 (lunes) al 2026-07-12 (domingo): 1 lunes cotizable
        slip = self._make_payslip(
            struct=self.struct_obrero, employee=self.obrero,
            date_from="2026-07-06", date_to="2026-07-12")
        self.assertLess(self._line(slip, "VE_IVSS_EMP"), 0.0)
        self.assertLess(self._line(slip, "VE_RPE_EMP"), 0.0)
        self.assertLess(self._line(slip, "VE_FAOV_EMP"), 0.0)
        self.assertLess(self._line(slip, "VE_ISLR"), 0.0)
        # Ambos topes aplican (SM Bs 130, tasa 100 → 5 SM = 6,50 USD, 10 SM = 13 USD al mes):
        # base semanal = tope × 12/52; retención = base semanal × tasa × Nº de lunes (1).
        self.assertAlmostEqual(-self._line(slip, "VE_IVSS_EMP"), 6.5 * 12 / 52 * 0.04, delta=0.005)
        # la línea se redondea a centavos (0,015 -> 0,02): la tolerancia es 1 centavo
        self.assertAlmostEqual(-self._line(slip, "VE_RPE_EMP"), 13.0 * 12 / 52 * 0.005, delta=0.01)
        self.assertAlmostEqual(self._line(slip, "VE_RPE_PAT"), 13.0 * 12 / 52 * 0.02, delta=0.005)

    def test_weekly_even_if_contract_says_monthly(self):
        # La estructura Obrero manda: aunque el contrato quede en frecuencia mensual,
        # IVSS y RPE se calculan por semana (1 lunes), no como un mes completo.
        self.obrero.version_id.schedule_pay = "monthly"
        slip = self._make_payslip(
            struct=self.struct_obrero, employee=self.obrero,
            date_from="2026-07-06", date_to="2026-07-12")
        self.assertAlmostEqual(-self._line(slip, "VE_IVSS_EMP"), 6.5 * 12 / 52 * 0.04, delta=0.005)
        # la línea se redondea a centavos (0,015 -> 0,02): la tolerancia es 1 centavo
        self.assertAlmostEqual(-self._line(slip, "VE_RPE_EMP"), 13.0 * 12 / 52 * 0.005, delta=0.01)

    def test_rpe_five_mondays_costs_more_than_four(self):
        # Mismo esquema que el IVSS: el RPE del mes crece con el número de lunes.
        four = self._make_payslip(
            struct=self.struct_obrero, employee=self.obrero,
            date_from="2026-07-01", date_to="2026-07-31")
        five = self._make_payslip(
            struct=self.struct_obrero, employee=self.obrero,
            date_from="2026-06-29", date_to="2026-07-31")
        self.assertGreater(
            -self._line(five, "VE_RPE_EMP"), -self._line(four, "VE_RPE_EMP"))

    def test_journals_created_and_assigned(self):
        from ..hooks import _ensure_journals
        self.struct_obrero.with_company(self.company).journal_id = False
        self.struct_honorarios.with_company(self.company).journal_id = False
        _ensure_journals(self.env, self.company)
        obrero_journal = self.struct_obrero.with_company(self.company).journal_id
        hon_journal = self.struct_honorarios.with_company(self.company).journal_id
        self.assertTrue(obrero_journal)
        self.assertTrue(hon_journal)
        self.assertNotEqual(obrero_journal, hon_journal)

    def test_no_monday_week_has_no_ivss(self):
        # Semana 2026-07-07 (martes) al 2026-07-11 (sábado): sin lunes
        slip = self._make_payslip(
            struct=self.struct_obrero, employee=self.obrero,
            date_from="2026-07-07", date_to="2026-07-11")
        self.assertEqual(self._line(slip, "VE_IVSS_EMP"), 0.0)


@tagged("post_install", "-at_install")
class TestPayslipHonorarios(PayslipVeCommon):
    """Honorarios Profesionales: la estructura solo trae el NETO; el honorario y sus deducciones
    (p. ej. la retención de ISLR del 3 %) son conceptos con la marca "Honorarios"."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.profesional = cls.env["hr.employee"].create({
            "name": "Profesional de Prueba",
            "company_id": cls.company.id,
        })
        cls.profesional.version_id.write({
            "wage": 800.0,
            "contract_date_start": "2026-01-15",
            "structure_type_id": cls.env.ref(
                "l10n_ve_bw_payroll.structure_type_honorarios_ve").id,
            "schedule_pay": "semi-monthly",
        })

    def _concept(self, name, **kw):
        vals = {"name": name, "honorarios": True, "kind": "asignacion", "auto_apply": True,
                "fixed_amount": True, "amount": 198.54, "fortnight": "both"}
        vals.update(kw)
        return self.env["l10n.ve.payroll.concept"].create(vals)

    def _slip(self, date_from="2026-07-16", date_to="2026-07-31"):
        return self._make_payslip(
            struct=self.struct_honorarios, employee=self.profesional,
            date_from=date_from, date_to=date_to)

    def test_without_concepts_net_is_zero(self):
        slip = self._slip()
        self.assertAlmostEqual(self._line(slip, "NET"), 0.0, places=2)
        self.assertFalse(slip.line_ids.filtered(lambda l: l.code == "BASIC"))

    def test_fixed_concept_applies_automatically(self):
        concept = self._concept("Honorarios Profesionales")
        slip = self._slip()
        self.assertAlmostEqual(self._line(slip, concept.code), 198.54, places=2)
        self.assertAlmostEqual(self._line(slip, "NET"), 198.54, places=2)

    def test_concept_lives_only_in_honorarios_structure(self):
        concept = self._concept("Honorarios Profesionales")
        self.assertEqual(concept.rule_ids.struct_id, self.struct_honorarios)

    def test_islr_three_percent_over_total(self):
        self._concept("Honorarios Profesionales")
        islr = self._concept("Retención ISLR 3%", kind="deduccion", is_percent=True, amount=3.0)
        slip = self._slip()
        self.assertAlmostEqual(self._line(slip, islr.code), -198.54 * 0.03, places=2)
        self.assertAlmostEqual(self._line(slip, "NET"), 198.54 * 0.97, places=2)

    def test_fortnight_filter(self):
        concept = self._concept("Solo 1ª", fortnight="1")
        first = self._slip("2026-07-01", "2026-07-15")
        second = self._slip("2026-07-16", "2026-07-31")
        self.assertAlmostEqual(self._line(first, concept.code), 198.54, places=2)
        self.assertAlmostEqual(self._line(second, concept.code), 0.0, places=2)

    def test_amount_in_usd_is_converted_to_bolivares(self):
        from unittest.mock import patch
        concept = self._concept("En dólares", amount=40.0, amount_usd=True)
        with patch.object(type(self.env["hr.payslip"]), "_ve_usd_to_company",
                          lambda slip, amount: amount * 100.0):
            slip = self._slip()
        self.assertAlmostEqual(self._line(slip, concept.code), 4000.0, places=2)

    def test_no_legal_deductions(self):
        self._concept("Honorarios Profesionales")
        slip = self._slip()
        for code in ("VE_IVSS_EMP", "VE_RPE_EMP", "VE_FAOV_EMP", "VE_ISLR",
                     "VE_IVSS_PAT", "VE_FAOV_PAT", "VE_INCES_PAT"):
            self.assertFalse(slip.line_ids.filtered(lambda l, code=code: l.code == code),
                              "Honorarios no debe tener deducciones/aportes de ley: %s" % code)

    def test_regular_structure_does_not_get_honorarios_concept(self):
        concept = self._concept("Honorarios Profesionales")
        slip = self._make_payslip()  # empleado regular
        self.assertFalse(slip.line_ids.filtered(lambda l: l.code == concept.code))

    # --- retención sobre conceptos elegidos (Aplica sobre) ------------------------------------

    def _retention(self, bases, **kw):
        vals = {"name": "Retención ISLR", "kind": "deduccion", "is_percent": True, "amount": 3.0,
                "fortnight": "2", "base_concept_ids": [(6, 0, bases.ids)],
                "base_period": "slip"}
        vals.update(kw)
        return self._concept(**vals)

    def test_retention_only_on_selected_concepts(self):
        hon = self._concept("Honorarios Profesionales")
        viatico = self._concept("Viático", amount=50.0)
        islr = self._retention(hon)
        slip = self._slip("2026-07-16", "2026-07-31")
        self.assertAlmostEqual(self._line(slip, islr.code), -198.54 * 0.03, places=2)
        self.assertAlmostEqual(
            self._line(slip, "NET"), 198.54 + 50.0 - 198.54 * 0.03, places=2)
        self.assertTrue(viatico)

    def test_retention_month_accumulated_in_second_fortnight(self):
        hon = self._concept("Honorarios Profesionales")
        islr = self._retention(hon, base_period="month")
        first = self._slip("2026-07-01", "2026-07-15")
        second = self._slip("2026-07-16", "2026-07-31")
        self.assertAlmostEqual(self._line(first, islr.code), 0.0, places=2)
        self.assertAlmostEqual(self._line(second, islr.code), -(2 * 198.54) * 0.03, places=2)

    def test_retention_every_fortnight_does_not_withhold_twice(self):
        hon = self._concept("Honorarios Profesionales")
        islr = self._retention(hon, base_period="month", fortnight="both")
        first = self._slip("2026-07-01", "2026-07-15")
        second = self._slip("2026-07-16", "2026-07-31")
        # 1ª: 3 % de 198,54 = 5,96. La 2ª retiene el 3 % de TODO el mes (397,08 = 11,91) menos lo ya
        # retenido: 5,95. El céntimo no es un error: así el mes completo queda exacto.
        self.assertAlmostEqual(self._line(first, islr.code), -5.96, places=2)
        self.assertAlmostEqual(self._line(second, islr.code), -5.95, places=2)
        self.assertAlmostEqual(
            self._line(first, islr.code) + self._line(second, islr.code), -11.91, places=2)

    def test_retention_rate_changes_by_date(self):
        hon = self._concept("Honorarios Profesionales")
        islr = self._retention(hon, fortnight="both")
        self.env["l10n.ve.payroll.concept.rate"].create(
            {"concept_id": islr.id, "date_from": "2026-07-16", "rate": 4.0})
        first = self._slip("2026-07-01", "2026-07-15")
        second = self._slip("2026-07-16", "2026-07-31")
        self.assertAlmostEqual(self._line(first, islr.code), -198.54 * 0.03, places=2)
        self.assertAlmostEqual(self._line(second, islr.code), -198.54 * 0.04, places=2)

    def test_retention_base_must_be_a_matching_assignment(self):
        hon = self._concept("Honorarios Profesionales")
        other_deduction = self._concept("Otra deducción", kind="deduccion", amount=1.0)
        with self.assertRaises(UserError):
            self._retention(other_deduction, name="Retención mala")
        regular = self._concept("Bono empleado", honorarios=False)
        with self.assertRaises(UserError):
            self._retention(regular, name="Retención mala 2")
        self.assertTrue(hon)
