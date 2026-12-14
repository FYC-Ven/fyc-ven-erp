# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
import base64
import re

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError

from . import bank_txt, payment_excel


class L10nVeManualPayment(models.Model):
    """Carga manual de pagos (bonos, etc.): RRHH sube el Excel del banco, revisa los pagos y
    genera el TXT con el mismo formato que los archivos de la nómina. Queda registrado el Excel
    original, el TXT y el número de control usado."""
    _name = "l10n.ve.manual.payment"
    _description = "Carga manual de pagos"
    _inherit = ["mail.thread"]
    _order = "id desc"

    name = fields.Char(compute="_compute_name", store=True)
    company_id = fields.Many2one(
        "res.company", string="Compañía", required=True, default=lambda s: s.env.company,
        readonly=True)
    bank_id = fields.Many2one(
        "l10n.ve.payroll.bank", string="Banco", required=True, tracking=True,
        domain="[('company_id', '=', company_id)]",
        help="Banco al que corresponde el archivo de Excel. Define el formato del TXT.")
    bank_format = fields.Selection(related="bank_id.bank_format")
    pay_type = fields.Selection(
        [("p", "Personal (p)"), ("h", "Honorarios (h)")], string="Tipo de pago", required=True,
        default="p", help="Letra que lleva el nombre del archivo: p = personal, h = honorarios.")
    pay_date = fields.Date(string="Fecha de pago", required=True, default=fields.Date.context_today)
    excel_file = fields.Binary(string="Archivo Excel", attachment=True, copy=False)
    excel_filename = fields.Char(string="Nombre del archivo Excel", copy=False)
    line_ids = fields.One2many("l10n.ve.manual.payment.line", "payment_id", string="Pagos", copy=False)
    line_count = fields.Integer(compute="_compute_totals")
    error_count = fields.Integer(compute="_compute_totals")
    total_amount = fields.Float(compute="_compute_totals", digits=(16, 2))
    state = fields.Selection(
        [("draft", "Borrador"), ("generated", "TXT generado")], default="draft", tracking=True,
        readonly=True, copy=False)
    control_number = fields.Integer(string="Número de control", readonly=True, copy=False)
    txt_attachment_id = fields.Many2one("ir.attachment", string="Archivo TXT", readonly=True, copy=False)

    @api.depends("bank_id.name", "pay_date", "pay_type")
    def _compute_name(self):
        for rec in self:
            rec.name = _("Pagos manuales %(bank)s — %(date)s (%(type)s)",
                         bank=rec.bank_id.name or "", date=rec.pay_date or "", type=rec.pay_type or "")

    @api.depends("line_ids.amount", "line_ids.error")
    def _compute_totals(self):
        for rec in self:
            rec.line_count = len(rec.line_ids)
            rec.error_count = len(rec.line_ids.filtered("error"))
            rec.total_amount = sum(rec.line_ids.mapped("amount"))

    # --- lectura del Excel -----------------------------------------------------------------

    def action_read_file(self):
        self.ensure_one()
        if self.state != "draft":
            raise UserError(_("El TXT ya se generó: cree una carga nueva."))
        if not self.excel_file:
            raise UserError(_("Cargue primero el archivo de Excel."))
        try:
            payments, declared = payment_excel.parse_payments(
                payment_excel.read_rows(base64.b64decode(self.excel_file), self.excel_filename))
        except ValueError as exc:
            raise UserError(str(exc)) from exc
        if not payments:
            raise UserError(_("El archivo no tiene pagos: revise que las filas tengan cuenta y monto."))
        self.line_ids = [Command.clear()] + [Command.create({
            "sequence": p["row"], "excel_row": p["row"], "name": p["name"], "account": p["account"],
            "email": p["email"], "amount": p["amount"], "id_letter": p["letter"] or "V",
            "id_number": p["number"] or 0}) for p in payments]
        total = sum(p["amount"] for p in payments)
        note = _("Archivo leído: %(n)s pago(s), total %(t)s.", n=len(payments), t=bank_txt.fmt_amount(total))
        if declared is not None and abs(declared - total) > 0.005:
            note += " " + _(
                "OJO: el archivo declara un total de %(d)s, que no coincide con la suma de los pagos.",
                d=bank_txt.fmt_amount(declared))
        self.message_post(body=note)
        return True

    # --- generación del TXT ----------------------------------------------------------------

    def _payees(self):
        payees = []
        for line in self.line_ids.sorted("sequence"):
            payees.append({
                "amount_cents": bank_txt.cents(line.amount), "account": line.account,
                "name": line.name, "email": line.email, "id_letter": line.id_letter,
                "id_number": line.id_number, "rif": line._rif(),
            })
        return payees

    def action_generate(self):
        self.ensure_one()
        if self.state != "draft":
            raise UserError(_("El TXT de esta carga ya se generó."))
        if not self.line_ids:
            raise UserError(_("No hay pagos: lea primero el archivo de Excel."))
        bad = self.line_ids.filtered("error")
        if bad:
            raise UserError(_("Corrija estas líneas antes de generar el archivo:\n%s") % "\n".join(
                "• %s: %s" % (line.name or line.account or line.excel_row, line.error) for line in bad[:15]))
        bank = self.bank_id.sudo()
        payees = self._payees()
        control = bank._take_control_number()
        if bank.bank_format == "mercantil":
            content = bank_txt.mercantil_nomina_txt(
                control=control, pay_date=self.pay_date, ordenante_rif=bank.ordenante_rif,
                debit_account=bank.debit_account, payees=payees,
                product_code=bank.product_code or 58)
        else:
            now = fields.Datetime.context_timestamp(self, fields.Datetime.now())
            content = bank_txt.banesco_proveedores_txt(
                order_no=control, pay_date=self.pay_date, generated_at=now.replace(tzinfo=None),
                ordenante_rif=bank.ordenante_rif, ordenante_name=bank.ordenante_name,
                debit_account=bank.debit_account, payees=payees,
                record_seq=bank.record_seq, desc_code=bank.desc_code or "42")
        filename = "%s%s%s%s.txt" % (bank.file_prefix, control, self.pay_type, self.pay_date.strftime("%Y%m%d"))
        attachment = self.env["ir.attachment"].create({
            "name": filename, "type": "binary", "raw": content, "mimetype": "text/plain",
            "res_model": self._name, "res_id": self.id})
        self.write({"state": "generated", "control_number": control, "txt_attachment_id": attachment.id})
        self.message_post(
            body=_("Archivo del banco: %(f)s — %(n)s pago(s), total %(t)s.",
                   f=filename, n=len(payees), t=bank_txt.fmt_amount(self.total_amount)),
            attachment_ids=attachment.ids)
        return self.action_download()

    def action_download(self):
        self.ensure_one()
        if not self.txt_attachment_id:
            raise UserError(_("Todavía no se ha generado el TXT."))
        return {"type": "ir.actions.act_url", "target": "self",
                "url": "/web/content/%s?download=true" % self.txt_attachment_id.id}

    @api.ondelete(at_uninstall=False)
    def _unlink_except_generated(self):
        if self.filtered(lambda r: r.state == "generated"):
            raise UserError(_("No se puede borrar una carga con el TXT generado: queda como registro."))


class L10nVeManualPaymentLine(models.Model):
    _name = "l10n.ve.manual.payment.line"
    _description = "Pago de una carga manual"
    _order = "sequence, id"

    payment_id = fields.Many2one("l10n.ve.manual.payment", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    excel_row = fields.Integer(string="Fila del Excel", readonly=True)
    name = fields.Char(string="Nombre")
    id_letter = fields.Selection(
        [("V", "V"), ("E", "E"), ("J", "J"), ("G", "G"), ("P", "P")], string="Letra", default="V")
    id_number = fields.Integer(string="Cédula")
    account = fields.Char(string="Cuenta (20 dígitos)")
    email = fields.Char(string="Correo")
    amount = fields.Float(string="Monto", digits=(16, 2))
    error = fields.Char(string="Problema", compute="_compute_error", store=True)

    def _rif(self):
        """RIF de 10 caracteres (letra + 8 dígitos + dígito verificador), para Banesco."""
        self.ensure_one()
        from stdnum.ve import rif as ve_rif  # incluido con Odoo (base_vat)
        base = self.id_letter + str(self.id_number).zfill(8)
        return base + str(ve_rif.calc_check_digit(base))

    @api.depends("name", "id_letter", "id_number", "account", "amount",
                 "payment_id.bank_id.sudeban_code", "payment_id.bank_id.name")
    def _compute_error(self):
        for line in self:
            problems = []
            code = line.payment_id.bank_id.sudeban_code
            account = line.account or ""
            if not re.fullmatch(r"[0-9]{20}", account):
                problems.append(_("la cuenta debe tener 20 dígitos"))
            elif code and not account.startswith(code):
                problems.append(_(
                    "la cuenta no es de %(bank)s (empieza por %(got)s, debe empezar por %(code)s): "
                    "use el archivo del banco que corresponde",
                    bank=line.payment_id.bank_id.name, got=account[:4], code=code))
            if line.amount <= 0:
                problems.append(_("el monto debe ser mayor que cero"))
            if not (line.name or "").strip():
                problems.append(_("falta el nombre"))
            if not 1 <= (line.id_number or 0) <= 99999999:
                problems.append(_("falta la cédula o el RIF"))
            line.error = "; ".join(problems) if problems else False
