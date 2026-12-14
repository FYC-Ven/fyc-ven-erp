# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError

MAX_CONTROL = 99999999


class L10nVeControlNumberWizard(models.TransientModel):
    """Pantalla de RRHH para corregir el número de control de los archivos de cada banco.

    El número es único por banco y común a todas las compañías. RRHH genera los archivos, así que
    es quien lo corrige si la secuencia se desordena (p. ej. un archivo hecho fuera del sistema) o al
    empezar un año. No expone el resto de la configuración del banco (RIF, cuenta a debitar), que
    sigue siendo del administrador de nómina.

    Del navegador solo se confía en lo que el usuario edita (el número nuevo) y en el número que
    había al abrir la pantalla; el nombre del banco y el número actual los calcula siempre el
    servidor (el navegador no envía al guardar los campos de solo lectura)."""
    _name = "l10n.ve.control.number.wizard"
    _description = "Números de control de los archivos del banco"

    line_ids = fields.One2many(
        "l10n.ve.control.number.wizard.line", "wizard_id", string="Bancos")
    reason = fields.Char(
        string="Motivo del cambio",
        help="Queda anotado en el registro del banco junto con quién lo cambió y cuándo.")

    @api.model
    def _banks(self, bank_format):
        return self.env["l10n.ve.payroll.bank"].sudo().with_context(active_test=False).search(
            [("bank_format", "=", bank_format)])

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if "line_ids" in fields_list:
            labels = dict(self.env["l10n.ve.payroll.bank"]._fields["bank_format"].selection)
            lines = []
            for bank_format in labels:
                banks = self._banks(bank_format)
                if banks:
                    number = max(banks.mapped("control_next"))
                    lines.append(Command.create({
                        "bank_format": bank_format, "seen_number": number, "new_number": number}))
            res["line_ids"] = lines
        return res

    def action_apply(self):
        self.ensure_one()
        # solo cuentan las líneas que el usuario tocó (distintas de lo que había al abrir)
        changes = self.line_ids.filtered(lambda l: l.new_number != l.seen_number)
        if not changes:
            raise UserError(_("No cambió ningún número."))
        if not (self.reason or "").strip():
            raise UserError(_("Escriba el motivo del cambio: queda anotado en el registro del banco."))
        done = []
        for line in changes:
            if not 1 <= line.new_number <= MAX_CONTROL:
                raise UserError(_(
                    "El número de control de %(bank)s debe estar entre 1 y %(max)s.",
                    bank=line.name, max=MAX_CONTROL))
            banks = self._banks(line.bank_format)
            if not banks:
                raise UserError(_("No hay un banco de pago configurado para %s.", line.name))
            actual = max(banks.mapped("control_next"))
            if actual != line.seen_number:
                raise UserError(_(
                    "El número de %(bank)s cambió mientras tenía esta pantalla abierta (ahora es "
                    "%(actual)s). Ábrala de nuevo y repita el cambio.", bank=line.name, actual=actual))
            banks.write({"control_next": line.new_number})
            note = _(
                "%(user)s cambió el próximo número de control de %(old)s a %(new)s. Motivo: %(why)s",
                user=self.env.user.name, old=actual, new=line.new_number, why=self.reason.strip())
            for bank in banks:  # message_post va de a un registro: hay un banco por compañía
                bank.message_post(body=note)
            done.append("%s: %s → %s" % (line.name, actual, line.new_number))
        # vuelve a abrir la pantalla ya con los números nuevos, para comprobar el resultado
        reopen = self.env["ir.actions.act_window"]._for_xml_id(
            "l10n_ve_bw_payroll.action_control_number_wizard")
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {
                "title": _("Número de control actualizado"), "message": "; ".join(done),
                "type": "success", "sticky": False, "next": reopen},
        }


class L10nVeControlNumberWizardLine(models.TransientModel):
    _name = "l10n.ve.control.number.wizard.line"
    _description = "Línea del asistente de números de control"

    wizard_id = fields.Many2one(
        "l10n.ve.control.number.wizard", required=True, ondelete="cascade")
    bank_format = fields.Char()
    seen_number = fields.Integer(
        help="Número que había al abrir la pantalla: sirve para detectar que cambió mientras tanto.")
    new_number = fields.Integer(string="Próximo número nuevo")
    name = fields.Char(string="Banco", compute="_compute_bank")
    current_number = fields.Integer(string="Próximo número actual", compute="_compute_bank")

    @api.depends("bank_format")
    def _compute_bank(self):
        Bank = self.env["l10n.ve.payroll.bank"].sudo().with_context(active_test=False)
        labels = dict(Bank._fields["bank_format"].selection)
        for line in self:
            banks = Bank.search([("bank_format", "=", line.bank_format)]) if line.bank_format else Bank
            line.name = labels.get(line.bank_format) or line.bank_format or ""
            line.current_number = max(banks.mapped("control_next")) if banks else 0
