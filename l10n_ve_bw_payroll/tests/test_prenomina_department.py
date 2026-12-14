# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo.tests import tagged

from .common import PayslipVeCommon


@tagged("post_install", "-at_install")
class TestPrenominaDepartment(PayslipVeCommon):
    """La prenómina se imprime aunque el departamento del trabajador sea de otra compañía."""

    def test_department_of_another_company_does_not_block_the_report(self):
        other = self.env["res.company"].create({"name": "Otra compañía de prueba"})
        department = self.env["hr.department"].with_company(other).create(
            {"name": "Departamento ajeno", "company_id": other.id})
        self.employee.department_id = department
        slip = self._make_payslip()
        user = self.env["res.users"].create({
            "name": "Usuario de nómina", "login": "nomina_dept_test",
            "company_id": self.company.id, "company_ids": [(6, 0, [self.company.id])],
            "group_ids": [(6, 0, [
                self.env.ref("base.group_user").id,
                self.env.ref("hr_payroll.group_hr_payroll_manager").id])],
        })
        key = self.env["report.l10n_ve_bw_payroll.report_prenomina"]._prenomina_sort_key
        self.assertEqual(key(slip.with_user(user).with_company(self.company))[1], "Departamento ajeno")
