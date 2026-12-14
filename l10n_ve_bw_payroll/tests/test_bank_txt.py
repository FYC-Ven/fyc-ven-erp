# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from datetime import date, datetime

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from ..models import bank_txt
from .common import PayslipVeCommon

ACCOUNT = "01340363583631311612"
DEBIT = "01340069530691040028"


@tagged("post_install", "-at_install")
class TestBankTxtFormat(PayslipVeCommon):
    """Formateador puro del archivo de Banesco (validado además contra los archivos reales)."""

    def _txt(self, payees):
        return bank_txt.banesco_proveedores_txt(
            order_no=616, pay_date=date(2026, 9, 30), generated_at=datetime(2026, 9, 30, 8, 45, 8),
            ordenante_rif="J306005773", ordenante_name="FYC Soluciones Integrales",
            debit_account=DEBIT, payees=payees)

    def test_clean_name(self):
        self.assertEqual(bank_txt.clean_name("  María  Pérez-Ñúñez "), "MARIA PEREZ NUNEZ")
        self.assertEqual(len(bank_txt.clean_name("A" * 50)), 35)

    def test_cents(self):
        self.assertEqual(bank_txt.cents(5490.5), 549050)
        self.assertEqual(bank_txt.cents(0.1 + 0.2), 30)

    def test_layout_lengths_and_totals(self):
        payees = [
            {"amount_cents": 549050, "account": ACCOUNT, "rif": "V168173098",
             "name": "Acuña Yennifer", "email": "y@x.com"},
            {"amount_cents": 549050, "account": ACCOUNT, "rif": "V164305313",
             "name": "Blanco Yennifer", "email": ""},
        ]
        raw = self._txt(payees)
        self.assertTrue(raw.endswith(b"\r\n"))
        lines = raw.decode("latin-1").split("\r\n")[:-1]
        self.assertEqual([len(l) for l in lines], [32, 89, 156, 385, 385, 47])
        self.assertEqual(lines[1][40:75].strip(), "616")
        self.assertEqual(lines[1][75:89], "20260930084508")
        self.assertEqual(lines[2][84:99], "000000001098100")
        self.assertEqual(lines[2][148:156], "20260930")
        self.assertEqual(lines[3][111:125], "ACUNA YENNIFER")
        self.assertEqual(lines[5], "06" + "000000000000001" + "000000000000002" + "000000001098100")

    def test_no_payees_raises(self):
        with self.assertRaises(ValueError):
            self._txt([])


@tagged("post_install", "-at_install")
class TestBankTxtMercantil(PayslipVeCommon):
    """Formateador puro del archivo de Mercantil (validado además contra los archivos reales, que
    no se incluyen aquí por llevar datos personales)."""

    def _txt(self):
        payees = [
            {"amount_cents": 3950550, "account": "01050000000000000001", "id_letter": "V",
             "id_number": 1234567, "name": "Pérez Ñúñez, Ana"},
            {"amount_cents": 3950550, "account": "01050000000000000002", "id_letter": "E",
             "id_number": 87654321, "name": "Gómez Luis"},
        ]
        return bank_txt.mercantil_nomina_txt(
            control=521, pay_date=date(2026, 10, 14), ordenante_rif="J306005773",
            debit_account="01050000000000009999", payees=payees)

    def test_no_trailing_newline_and_400_wide(self):
        raw = self._txt()
        self.assertFalse(raw.endswith(b"\r\n"))
        lines = raw.decode("latin-1").split("\r\n")
        self.assertEqual([len(l) for l in lines], [400, 400, 400])
        self.assertEqual(len(bank_txt.MERCANTIL_TAIL), 214)

    def test_header_fields(self):
        head = self._txt().decode("latin-1").split("\r\n")[0]
        self.assertEqual(head[:9], "1BAMRVECA")
        self.assertEqual(head[9:13], " " * 4)
        self.assertEqual(head[13:28], "000000000000521")
        self.assertEqual(head[28:43], "NOMIN0000000058")
        self.assertEqual(head[43:59], "J000000306005773")
        self.assertEqual(head[59:67], "00000002")
        self.assertEqual(head[67:84], "00000000007901100")
        self.assertEqual(head[84:92], "20261014")
        self.assertEqual(head[92:112], "01050000000000009999")
        self.assertEqual(head[112:], "0" * 288)

    def test_payment_line_fields(self):
        line = self._txt().decode("latin-1").split("\r\n")[1]
        self.assertEqual(line[:17], "2V000000001234567")
        self.assertEqual(line[17:30], "1000000000000")
        self.assertEqual(line[30:60], " " * 30)
        self.assertEqual(line[60:80], "01050000000000000001")
        self.assertEqual(line[80:97], "00000000003950550")
        self.assertEqual(line[97:113], "V000000001234567")
        self.assertEqual(line[113:126], "0000000058000")
        self.assertEqual(line[126:186], "PEREZ NUNEZ ANA".ljust(60))
        self.assertEqual(line[186:], bank_txt.MERCANTIL_TAIL)
        foreign = self._txt().decode("latin-1").split("\r\n")[2]
        self.assertEqual(foreign[:17], "2E000000087654321")

    def test_product_code_goes_in_header_and_every_payment(self):
        payees = [{"amount_cents": 100, "account": "01050000000000000001", "id_letter": "V",
                   "id_number": 1, "name": "Ana"}]
        raw = bank_txt.mercantil_nomina_txt(
            control=7, pay_date=date(2026, 10, 14), ordenante_rif="J306005773",
            debit_account="01050000000000009999", payees=payees, product_code=222)
        head, line = raw.decode("latin-1").split("\r\n")
        self.assertEqual(head[33:43], "0000000222")
        self.assertEqual(line[113:126], "0000000222000")

    def test_no_payees_raises(self):
        with self.assertRaises(ValueError):
            bank_txt.mercantil_nomina_txt(
                control=1, pay_date=date(2026, 10, 14), ordenante_rif="J306005773",
                debit_account="01050000000000009999", payees=[])


@tagged("post_install", "-at_install")
class TestBankTxtRun(PayslipVeCommon):
    """El TXT lee las cuentas bancarias ESTÁNDAR de Odoo (res.partner.bank) y los bancos del
    catálogo de Contabilidad (res.bank)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Employee = cls.env["hr.employee"]
        Bank = cls.env["res.bank"]
        cls.banesco = Bank.create({"name": "Banesco", "l10n_ve_sudeban_code": "0134"})
        cls.mercantil = Bank.create({"name": "Mercantil", "l10n_ve_sudeban_code": "0105"})

        def _account(emp, number, bank, use=False):
            return cls.env["res.partner.bank"].create({
                "partner_id": emp._ve_work_contact().id, "acc_number": number,
                "bank_id": bank.id, "l10n_ve_used_for": use})

        def _worker(name, ident, email=None):
            emp = Employee.create({
                "name": name, "company_id": cls.company.id, "identification_id": ident,
                "work_email": email or False, "l10n_ve_bank_name": name.upper()})
            emp.version_id.write({
                "wage": 500.0, "contract_date_start": "2026-01-15",
                "structure_type_id": cls.env.ref("l10n_ve_bw_payroll.structure_type_worker_ve").id,
                "schedule_pay": "weekly", "l10n_ve_ari_percentage": 10.0})
            return emp

        cls._account = staticmethod(_account)
        cls.with_account = _worker("Obrero Con Cuenta", "12345678", "o@example.com")
        _account(cls.with_account, ACCOUNT, cls.banesco)
        cls.other_bank = _worker("Obrero Otro Banco", "23456789")
        _account(cls.other_bank, "01050000000000000000", cls.mercantil)
        cls.no_account = _worker("Obrero Sin Cuenta", "34567890")
        cls.bank = cls.env["l10n.ve.payroll.bank"].create({
            "name": "Banesco", "bank_id": cls.banesco.id, "company_id": cls.company.id,
            "ordenante_rif": "J306005773", "ordenante_name": "FYC Soluciones Integrales",
            "debit_account": DEBIT, "control_next": 616})

    def _closed_run(self):
        run = self.env["l10n.ve.payroll.run"].create({
            "company_id": self.company.id, "payroll_type": "obrero",
            "reference_date": "2026-09-23"})
        run.action_generate()
        run.action_issue()
        run.action_close()
        return run

    def test_rif_is_computed_from_cedula(self):
        rif = self.with_account._ve_bank_rif()
        self.assertEqual(len(rif), 10)
        self.assertTrue(rif.startswith("V12345678"))

    def test_bank_code_comes_from_the_catalog(self):
        acc = self.with_account._ve_payment_account("nomina")
        self.assertEqual(acc.bank_id, self.banesco)
        self.assertEqual(acc.l10n_ve_bank_code, "0134")
        self.assertEqual(acc.l10n_ve_employee_id, self.with_account)

    def test_account_selection_by_use(self):
        extra = self._account(self.with_account, DEBIT, self.banesco, "honorarios")
        self.assertEqual(self.with_account._ve_payment_account("honorarios"), extra)
        self.assertEqual(self.with_account._ve_payment_account("nomina").acc_number, ACCOUNT)

    def test_payment_account_needs_20_digits(self):
        with self.assertRaises(ValidationError):
            self._account(self.with_account, "123", self.banesco, "nomina")

    def test_sudeban_code_is_unique_and_4_digits(self):
        with self.assertRaises(ValidationError):
            self.env["res.bank"].create({"name": "Malo", "l10n_ve_sudeban_code": "12"})

    def test_requires_closed_run(self):
        run = self.env["l10n.ve.payroll.run"].create({
            "company_id": self.company.id, "payroll_type": "obrero",
            "reference_date": "2026-09-23"})
        run.action_generate()
        with self.assertRaises(UserError):
            run.action_generate_txt()

    def test_generate_txt_file_and_counter(self):
        run = self._closed_run()
        run.action_generate_txt()
        att = self.env["ir.attachment"].search([
            ("res_model", "=", "l10n.ve.payroll.run"), ("res_id", "=", run.id),
            ("name", "like", ".txt")])
        self.assertEqual(len(att), 1)
        self.assertEqual(att.name, "b616p%s.txt" % run.payment_date.strftime("%Y%m%d"))
        self.assertEqual(self.bank.control_next, 617)
        lines = att.raw.decode("latin-1").split("\r\n")[:-1]
        # un solo pago: el obrero con cuenta Banesco (el de otro banco y el sin cuenta no entran)
        self.assertEqual([len(l) for l in lines], [32, 89, 156, 385, 47])
        self.assertEqual(lines[3][50:70], ACCOUNT)
        self.assertEqual(lines[3][111:129], "OBRERO CON CUENTA ")
        self.assertIn("Obrero Sin Cuenta", run.message_ids[0].body)

    def test_honorarios_uses_h_and_its_own_account(self):
        run = self.env["l10n.ve.payroll.run"].new({"payroll_type": "honorarios"})
        self.assertEqual(run._txt_kind(), ("honorarios", "h"))


    def test_generate_mercantil_file(self):
        mercantil_bank = self.env["l10n.ve.payroll.bank"].create({
            "name": "Mercantil", "bank_id": self.mercantil.id, "company_id": self.company.id,
            "bank_format": "mercantil", "sudeban_code": "0105", "file_prefix": "m",
            "ordenante_rif": "J306005773", "debit_account": "01050000000000009999",
            "control_next": 521})
        run = self._closed_run()
        run.action_generate_txt()
        att = self.env["ir.attachment"].search([
            ("res_model", "=", "l10n.ve.payroll.run"), ("res_id", "=", run.id),
            ("name", "=like", "m%.txt")])
        self.assertEqual(att.name, "m521p%s.txt" % run.payment_date.strftime("%Y%m%d"))
        self.assertEqual(mercantil_bank.control_next, 522)
        raw = att.raw
        self.assertFalse(raw.endswith(b"\r\n"))
        lines = raw.decode("latin-1").split("\r\n")
        # un solo pago: el obrero con cuenta de Mercantil
        self.assertEqual([len(l) for l in lines], [400, 400])
        self.assertEqual(lines[1][:17], "2V000000023456789")
        self.assertEqual(lines[1][60:80], "01050000000000000000")
        self.assertEqual(lines[1][126:186].strip(), "OBRERO OTRO BANCO")

    def test_mercantil_does_not_need_the_company_name(self):
        bank = self.env["l10n.ve.payroll.bank"].create({
            "name": "Mercantil", "bank_id": self.mercantil.id, "company_id": self.company.id,
            "bank_format": "mercantil", "sudeban_code": "0105", "file_prefix": "m",
            "ordenante_rif": "J306005773", "debit_account": "01050000000000009999"})
        self.assertFalse(bank.ordenante_name)
        with self.assertRaises(ValidationError):  # Banesco sí lo exige
            self.bank.ordenante_name = ""


@tagged("post_install", "-at_install")
class TestSharedControlNumber(PayslipVeCommon):
    """El número de control es único por banco y común a todas las compañías."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.other_company = cls.env["res.company"].create({"name": "Otra compania de prueba"})
        cls.Bank = cls.env["l10n.ve.payroll.bank"]

    def _banesco(self, company, control):
        return self.Bank.create({
            "name": "Banesco", "company_id": company.id, "bank_format": "banesco",
            "ordenante_rif": "J306005773", "ordenante_name": "Empresa de prueba",
            "debit_account": DEBIT, "control_next": control})

    def _mercantil(self, company, control):
        return self.Bank.create({
            "name": "Mercantil", "company_id": company.id, "bank_format": "mercantil",
            "sudeban_code": "0105", "file_prefix": "m", "ordenante_rif": "J306005773",
            "debit_account": "01050000000000009999", "control_next": control})

    def test_both_companies_share_one_counter(self):
        a = self._banesco(self.company, 100)
        b = self._banesco(self.other_company, 5)
        # la configuración nueva adopta el contador vigente del banco
        self.assertEqual(b.control_next, 100)
        self.assertEqual(a._take_control_number(), 100)
        self.assertEqual((a.control_next, b.control_next), (101, 101))
        self.assertEqual(b._take_control_number(), 101)
        self.assertEqual((a.control_next, b.control_next), (102, 102))

    def test_reset_in_one_company_resets_all(self):
        a = self._banesco(self.company, 612)
        b = self._banesco(self.other_company, 1)
        b.control_next = 1  # p. ej. al empezar el año
        self.assertEqual(a.control_next, 1)
        self.assertEqual(a._take_control_number(), 1)
        self.assertEqual(b.control_next, 2)

    def test_each_bank_has_its_own_counter(self):
        banesco = self._banesco(self.company, 616)
        mercantil = self._mercantil(self.company, 517)
        banesco._take_control_number()
        self.assertEqual((banesco.control_next, mercantil.control_next), (617, 517))
        mercantil_other = self._mercantil(self.other_company, 1)
        self.assertEqual(mercantil_other.control_next, 517)

    def test_first_configuration_keeps_its_number(self):
        self.assertEqual(self._banesco(self.company, 616).control_next, 616)

    def test_a_payroll_user_can_take_a_number(self):
        a = self._banesco(self.company, 50)
        user = self.env["res.users"].create({
            "name": "RRHH de prueba", "login": "rrhh_prueba_contador",
            "company_id": self.company.id, "company_ids": [(6, 0, self.company.ids)],
            "group_ids": [(6, 0, [self.env.ref("hr_payroll.group_hr_payroll_user").id])]})
        self.assertEqual(a.with_user(user)._take_control_number(), 50)
        self.assertEqual(a.control_next, 51)

    # --- pantalla de RRHH «Números de control» ---------------------------------------------------

    def _rrhh_user(self):
        return self.env["res.users"].create({
            "name": "RRHH de prueba 2", "login": "rrhh_prueba_control",
            "company_id": self.company.id, "company_ids": [(6, 0, self.company.ids)],
            "group_ids": [(6, 0, [self.env.ref("hr_payroll.group_hr_payroll_user").id])]})

    def _wizard(self, user, new_number, current=100, reason="Reinicio de año"):
        return self.env["l10n.ve.control.number.wizard"].with_user(user).create({
            "reason": reason,
            "line_ids": [(0, 0, {"bank_format": "banesco", "seen_number": current,
                                 "new_number": new_number})]})

    def test_wizard_default_lists_each_bank_with_its_current_number(self):
        self._banesco(self.company, 100)
        self._mercantil(self.other_company, 517)
        user = self._rrhh_user()
        res = self.env["l10n.ve.control.number.wizard"].with_user(user).default_get(["line_ids"])
        lines = [cmd[2] for cmd in res["line_ids"]]
        self.assertEqual(
            {(l["bank_format"], l["seen_number"]) for l in lines},
            {("banesco", 100), ("mercantil", 517)})

    def test_rrhh_user_changes_the_number_for_all_companies_and_it_is_logged(self):
        a = self._banesco(self.company, 100)
        b = self._banesco(self.other_company, 100)
        user = self._rrhh_user()
        self._wizard(user, 1).action_apply()
        self.assertEqual((a.control_next, b.control_next), (1, 1))
        for bank in (a, b):  # el aviso queda en el registro del banco de CADA compañía
            bodies = " ".join(bank.message_ids.mapped("body"))
            self.assertIn("Reinicio de año", bodies)
            self.assertIn("de 100 a 1", bodies)

    def test_wizard_name_and_current_number_are_computed_by_the_server(self):
        self._banesco(self.company, 100)
        user = self._rrhh_user()
        wizard = self._wizard(user, 7)
        line = wizard.line_ids
        label = "Banesco — Pago a Proveedores (PAYMUL)"  # el nombre del formato, como sale en pantalla
        self.assertEqual((line.name, line.current_number), (label, 100))
        result = wizard.action_apply()
        # El número actual es calculado y queda en memoria; en pantalla se vuelve a abrir al guardar.
        line.invalidate_recordset(["current_number"])
        self.assertEqual(line.current_number, 7)
        self.assertIn("%s: 100 → 7" % label, result["params"]["message"])

    def test_wizard_never_resets_a_line_the_user_did_not_touch(self):
        banesco = self._banesco(self.company, 100)
        mercantil = self._mercantil(self.company, 517)
        user = self._rrhh_user()
        wizard = self.env["l10n.ve.control.number.wizard"].with_user(user).create({
            "reason": "Reinicio de año",
            "line_ids": [
                (0, 0, {"bank_format": "banesco", "seen_number": 100, "new_number": 1}),
                (0, 0, {"bank_format": "mercantil", "seen_number": 517, "new_number": 517})]})
        mercantil._take_control_number()  # un archivo de Mercantil sale mientras tanto
        wizard.action_apply()
        self.assertEqual(banesco.control_next, 1)
        self.assertEqual(mercantil.control_next, 518)  # no se devolvió a 517

    def test_wizard_requires_a_reason_and_a_real_change(self):
        self._banesco(self.company, 100)
        user = self._rrhh_user()
        with self.assertRaises(UserError):
            self._wizard(user, 100).action_apply()  # sin cambio
        with self.assertRaises(UserError):
            self._wizard(user, 5, reason="  ").action_apply()  # sin motivo
        with self.assertRaises(UserError):
            self._wizard(user, 0).action_apply()  # fuera de rango

    def test_wizard_detects_a_number_that_changed_meanwhile(self):
        a = self._banesco(self.company, 100)
        user = self._rrhh_user()
        wizard = self._wizard(user, 1)
        a._take_control_number()  # otro archivo se genera mientras la ventana estaba abierta
        with self.assertRaises(UserError):
            wizard.action_apply()
        self.assertEqual(a.control_next, 101)

    def test_taking_a_number_does_not_fill_the_change_log(self):
        a = self._banesco(self.company, 100)
        before = len(a.message_ids)
        a._take_control_number()
        a._take_control_number()
        self.assertEqual(len(a.message_ids), before)
