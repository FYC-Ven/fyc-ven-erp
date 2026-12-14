# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from datetime import date

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import PayslipVeCommon


@tagged("post_install", "-at_install")
class TestPayrollRun(PayslipVeCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Employee = cls.env["hr.employee"]

        def _worker(name, xmlid, schedule, wage):
            emp = Employee.create({"name": name, "company_id": cls.company.id})
            emp.version_id.write({
                "wage": wage, "contract_date_start": "2026-01-15",
                "structure_type_id": cls.env.ref("l10n_ve_bw_payroll.%s" % xmlid).id,
                "schedule_pay": schedule, "l10n_ve_ari_percentage": 10.0,
            })
            return emp

        cls.quincenal = _worker("Empleado Quincenal", "structure_type_employee_ve",
                                "semi-monthly", 500.0)
        cls.obrero = _worker("Obrero Semanal", "structure_type_worker_ve", "weekly", 500.0)
        cls.profesional = _worker("Profesional", "structure_type_honorarios_ve",
                                  "monthly", 800.0)

    def _run(self, payroll_type, reference_date, fortnight="1"):
        return self.env["l10n.ve.payroll.run"].create({
            "company_id": self.company.id, "payroll_type": payroll_type,
            "reference_date": reference_date, "fortnight": fortnight,
        })

    def test_period_dates(self):
        first = self._run("empleado", "2026-09-20", "1")
        self.assertEqual((first.date_from, first.date_to), (date(2026, 9, 1), date(2026, 9, 15)))
        second = self._run("empleado", "2026-09-20", "2")
        self.assertEqual((second.date_from, second.date_to), (date(2026, 9, 16), date(2026, 9, 30)))
        week = self._run("obrero", "2026-09-23")  # miércoles
        self.assertEqual((week.date_from, week.date_to), (date(2026, 9, 21), date(2026, 9, 27)))
        # Honorarios se pagan en las mismas fechas que los empleados: por quincena
        hon1 = self._run("honorarios", "2026-09-10", "1")
        self.assertEqual((hon1.date_from, hon1.date_to), (date(2026, 9, 1), date(2026, 9, 15)))
        hon2 = self._run("honorarios", "2026-09-10", "2")
        self.assertEqual((hon2.date_from, hon2.date_to), (date(2026, 9, 16), date(2026, 9, 30)))
        mensual = self._run("empleado_mensual", "2026-09-10")
        self.assertEqual((mensual.date_from, mensual.date_to), (date(2026, 9, 1), date(2026, 9, 30)))

    def test_create_without_dates_uses_defaults(self):
        # Sin fechas ni tipo/quincena: se aplican los defaults (empleados, 1ª quincena)
        run = self.env["l10n.ve.payroll.run"].create({
            "company_id": self.company.id, "reference_date": "2026-09-24"})
        self.assertEqual((run.date_from, run.date_to), (date(2026, 9, 1), date(2026, 9, 15)))

    def test_payment_date_weekend_moves_to_friday(self):
        # 15-ago-2026 es sábado y 15-nov-2026 domingo: se paga el viernes, el período no cambia
        sat = self._run("empleado", "2026-08-10", "1")
        self.assertEqual(sat.date_to, date(2026, 8, 15))
        self.assertEqual(sat.payment_date, date(2026, 8, 14))
        sun = self._run("empleado", "2026-11-10", "1")
        self.assertEqual(sun.date_to, date(2026, 11, 15))
        self.assertEqual(sun.payment_date, date(2026, 11, 13))
        weekday = self._run("empleado", "2026-09-10", "1")  # 15-sep-2026 es martes
        self.assertEqual(weekday.payment_date, date(2026, 9, 15))

    def test_generate_empleados_only_quincenal(self):
        run = self._run("empleado", "2026-07-20", "2")
        run.action_generate()
        # el empleado mensual de PayslipVeCommon queda omitido; el quincenal entra
        self.assertEqual(run.payslip_ids.employee_id, self.quincenal)
        slip = run.payslip_ids
        self.assertEqual(slip.struct_id, self.struct_regular)
        self.assertEqual((slip.date_from, slip.date_to), (date(2026, 7, 16), date(2026, 7, 31)))
        self.assertEqual(slip.l10n_ve_payment_date, run.payment_date)
        self.assertEqual(slip.l10n_ve_run_id, run)
        self.assertEqual(slip.state, "draft")

    def test_generate_empleado_mensual(self):
        run = self._run("empleado_mensual", "2026-07-20")
        self.assertEqual((run.date_from, run.date_to), (date(2026, 7, 1), date(2026, 7, 31)))
        run.action_generate()
        # solo el empleado de pago mensual (el de PayslipVeCommon); el quincenal queda fuera
        self.assertEqual(run.payslip_ids.employee_id, self.employee)
        self.assertEqual(run.payslip_ids.struct_id, self.struct_regular)
        # y el mensual no entra en la corrida quincenal
        quincenal = self._run("empleado", "2026-07-20", "2")
        quincenal.action_generate()
        self.assertNotIn(self.employee, quincenal.payslip_ids.employee_id)

    def test_generate_obrero_and_honorarios(self):
        week = self._run("obrero", "2026-09-23")
        week.action_generate()
        self.assertEqual(week.payslip_ids.employee_id, self.obrero)
        self.assertEqual(week.payslip_ids.struct_id, self.struct_obrero)
        month = self._run("honorarios", "2026-09-10")
        month.action_generate()
        self.assertEqual(month.payslip_ids.employee_id, self.profesional)
        self.assertEqual(month.payslip_ids.struct_id, self.struct_honorarios)

    def test_generate_is_idempotent(self):
        run = self._run("obrero", "2026-09-23")
        run.action_generate()
        run.action_generate()
        self.assertEqual(len(run.payslip_ids), 1)

    def test_duplicate_run_is_blocked(self):
        self._run("obrero", "2026-09-23")
        with self.assertRaises(ValidationError):
            self._run("obrero", "2026-09-24")  # misma semana

    def test_cancel_removes_draft_slips_and_frees_period(self):
        run = self._run("obrero", "2026-09-23")
        run.action_generate()
        run.action_cancel()
        self.assertEqual(run.state, "cancel")
        self.assertFalse(run.payslip_ids)
        self._run("obrero", "2026-09-23")  # ya se puede crear otra

    def test_prenomina_report_totals_match_slips(self):
        run = self._run("obrero", "2026-09-23")
        run.action_generate()
        values = self.env["report.l10n_ve_bw_payroll.report_prenomina"]._get_report_values(run.ids)
        table = values["tables"][run.id]
        self.assertEqual(len(table["rows"]), 1)
        self.assertAlmostEqual(table["totals"]["net"], run.net_total, places=2)
        self.assertGreater(table["totals"]["assign"], 0.0)
        self.assertLess(table["totals"]["deduct"], 0.0)
        self.assertEqual(table["type_label"], "Obreros")

    def test_prenomina_order_department_job_seniority(self):
        Department = self.env["hr.department"]
        admin = Department.create({"name": "Administración"})
        ops = Department.create({"name": "Operaciones"})

        def _obrero(name, dept, job, start):
            emp = self.env["hr.employee"].create({
                "name": name, "company_id": self.company.id,
                "department_id": dept.id if dept else False, "job_title": job})
            emp.version_id.write({
                "wage": 500.0, "contract_date_start": start,
                "structure_type_id": self.env.ref("l10n_ve_bw_payroll.structure_type_worker_ve").id,
                "schedule_pay": "weekly"})
            return emp

        _obrero("Analista Nuevo", admin, "Analista", "2026-03-01")
        _obrero("Analista Antiguo", admin, "Analista", "2026-01-15")
        _obrero("Contador", admin, "Contador", "2026-01-10")
        _obrero("Chofer", ops, "Chofer", "2026-01-01")
        run = self._run("obrero", "2026-09-23")
        run.action_generate()
        values = self.env["report.l10n_ve_bw_payroll.report_prenomina"]._get_report_values(run.ids)
        names = [r["employee"] for r in values["tables"][run.id]["rows"]]
        # "Obrero Semanal" (setUpClass) no tiene departamento: va al final
        self.assertEqual(
            names,
            ["Analista Antiguo", "Analista Nuevo", "Contador", "Chofer", "Obrero Semanal"])

    def test_action_issue_requires_payslips(self):
        run = self._run("obrero", "2026-09-23")
        with self.assertRaises(UserError):
            run.action_issue()

    def test_action_issue_validates_payslips(self):
        run = self._run("obrero", "2026-09-23")
        run.action_generate()
        run.action_issue()
        self.assertEqual(run.state, "issued")
        self.assertTrue(all(s.state != "draft" for s in run.payslip_ids))
        self.assertTrue(all(s.move_id for s in run.payslip_ids))

    def test_cannot_close_before_issue(self):
        run = self._run("obrero", "2026-09-23")
        run.action_generate()
        with self.assertRaises(UserError):
            run.action_close()

    def test_close_locks_the_payslips(self):
        run = self._run("obrero", "2026-09-23")
        run.action_generate()
        run.action_issue()
        run.action_close()
        self.assertEqual(run.state, "closed")
        slip = run.payslip_ids
        with self.assertRaises(UserError):
            slip.write({"l10n_ve_bcv_rate": 999.0})
        with self.assertRaises(UserError):
            slip.line_ids[:1].unlink()
        with self.assertRaises(UserError):
            slip.compute_sheet()
        with self.assertRaises(UserError):
            slip.action_payslip_cancel()
        with self.assertRaises(UserError):
            slip.unlink()

    def test_close_does_not_block_paid_transition(self):
        run = self._run("obrero", "2026-09-23")
        run.action_generate()
        run.action_issue()
        run.action_close()
        run.payslip_ids.write({"state": "paid"})
        self.assertTrue(all(s.state == "paid" for s in run.payslip_ids))

    def test_print_recibos_creates_control_pdf(self):
        run = self._run("obrero", "2026-09-23")
        run.action_generate()
        with self.assertRaises(UserError):
            run.action_print_recibos()  # aún en prenómina
        run.action_issue()
        action = run.action_print_recibos()
        attachment = self.env["ir.attachment"].search([
            ("res_model", "=", "l10n.ve.payroll.run"), ("res_id", "=", run.id)])
        self.assertEqual(len(attachment), 1)
        self.assertIn(str(attachment.id), action["url"])

    def test_send_recibos_skips_without_email_and_does_not_repeat(self):
        run = self._run("obrero", "2026-09-23")
        run.action_generate()
        run.action_issue()
        with self.assertRaises(UserError):
            run.action_send_recibos()  # solo con la nómina cerrada
        run.action_close()
        run.action_send_recibos()  # el obrero no tiene correo
        self.assertEqual(run.receipts_sent_count, 0)
        self.obrero.work_email = "obrero@example.com"
        run.action_send_recibos()
        self.assertEqual(run.receipts_sent_count, 1)
        slip = run.payslip_ids
        mails = self.env["mail.mail"].search([("model", "=", "hr.payslip"), ("res_id", "=", slip.id)])
        self.assertEqual(len(mails), 1)
        run.action_send_recibos()  # no se reenvía
        self.assertEqual(self.env["mail.mail"].search_count([
            ("model", "=", "hr.payslip"), ("res_id", "=", slip.id)]), 1)

