# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.payslip_adjust import SUPPORTED_STRUCTS


class L10nVeAdjustWizard(models.TransientModel):
    """Agrega un concepto (existente o nuevo) a un recibo o a todos los de una corrida."""
    _name = "l10n.ve.adjust.wizard"
    _description = "Agregar concepto a la prenómina"

    run_id = fields.Many2one("l10n.ve.payroll.run", string="Nómina")
    payslip_id = fields.Many2one("hr.payslip", string="Recibo")
    scope = fields.Selection(
        [("one", "Solo este trabajador"), ("all", "Todos los trabajadores de la nómina")],
        string="Aplicar a", required=True, default="one")

    for_honorarios = fields.Boolean(compute="_compute_for_honorarios")
    concept_id = fields.Many2one(
        "l10n.ve.payroll.concept", string="Concepto existente",
        domain="[('honorarios', '=', for_honorarios), ('counterpart_of_id', '=', False)]",
        help="Déjelo vacío para crear un concepto nuevo.")
    new_name = fields.Char(string="Nombre del concepto nuevo")
    kind = fields.Selection(
        [("asignacion", "Asignación"), ("deduccion", "Deducción")],
        string="Tipo", default="asignacion")
    is_salary = fields.Boolean(string="Parte del salario")
    is_percent = fields.Boolean(string="Porcentaje del sueldo base")

    value = fields.Float(string="Monto / %", digits=(16, 2), required=True)
    reason = fields.Char(string="Motivo")

    # Datos del concepto elegido, para mostrarlos sin poder editarlos
    sel_kind = fields.Selection(related="concept_id.kind", string="Tipo (concepto elegido)")
    sel_is_salary = fields.Boolean(related="concept_id.is_salary", string="Parte del salario ")
    sel_is_percent = fields.Boolean(related="concept_id.is_percent", string="Porcentaje ")
    sel_by_hours = fields.Boolean(related="concept_id.by_hours", string="Por horas ")

    @api.depends("run_id.payroll_type", "payslip_id.struct_id")
    def _compute_for_honorarios(self):
        for wiz in self:
            wiz.for_honorarios = (
                wiz.payslip_id.struct_id.code == "VEHON"
                or wiz.run_id.payroll_type == "honorarios")

    @api.onchange("concept_id")
    def _onchange_concept_id(self):
        # Propone el monto o porcentaje que el concepto ya trae; se puede cambiar para este recibo
        if self.concept_id and self.concept_id.amount:
            self.value = self.concept_id.amount

    @api.onchange("kind")
    def _onchange_kind(self):
        if self.kind == "deduccion":
            self.is_salary = False

    def _get_concept(self):
        self.ensure_one()
        if self.concept_id:
            return self.concept_id
        name = (self.new_name or "").strip()
        if not name:
            raise UserError(_("Elija un concepto existente o escriba el nombre de uno nuevo."))
        Concept = self.env["l10n.ve.payroll.concept"].sudo()
        existing = Concept.with_context(active_test=False).search([("name", "=ilike", name)], limit=1)
        if existing:
            return existing
        return Concept.create({
            "name": name, "kind": self.kind,
            "is_salary": (self.is_salary and self.kind == "asignacion"
                          and not self.for_honorarios),
            "is_percent": self.is_percent,
            # En una nómina de honorarios el concepto nuevo nace de honorarios, para que su regla
            # exista en esa estructura. Sin "Monto fijo": se agrega solo al recibo que se elija.
            "honorarios": self.for_honorarios,
        })

    def _get_slips(self):
        self.ensure_one()
        if self.scope == "one":
            if not self.payslip_id:
                raise UserError(_("No hay un recibo seleccionado."))
            return self.payslip_id
        if not self.run_id:
            raise UserError(_("No hay una nómina seleccionada."))
        return self.run_id.payslip_ids

    def action_apply(self):
        self.ensure_one()
        concept = self._get_concept()
        slips = self._get_slips()
        Adjust = self.env["l10n.ve.payslip.adjust"]
        applied, skipped, first_half = 0, [], []
        for slip in slips:
            if slip.state != "draft" or slip.struct_id.code not in SUPPORTED_STRUCTS:
                skipped.append(slip.employee_id.name)
                continue
            if concept.by_hours and slip._ve_half() == 1:
                first_half.append(slip.employee_id.name)
                continue
            rule = concept.sudo().rule_ids.filtered(lambda r, s=slip: r.struct_id == s.struct_id)[:1]
            if not rule:
                skipped.append(slip.employee_id.name)
                continue
            existing = slip.l10n_ve_adjust_ids.filtered(lambda a, r=rule: a.rule_id == r)[:1]
            if existing:
                existing.write({"value": self.value})
            else:
                Adjust.create({
                    "payslip_id": slip.id, "kind": "add", "rule_id": rule.id,
                    "value": self.value, "reason": self.reason})
            applied += 1
        if self.scope == "one" and first_half:
            raise UserError(_(
                "«%s» se calcula por horas y se descuenta donde se paga el sueldo: agréguelo en el "
                "recibo de la 2ª quincena.", concept.name))
        if self.scope == "one" and not applied:
            raise UserError(_(
                "No se pudo agregar el concepto a este recibo (debe estar en borrador y ser de "
                "Empleado u Obrero)."))
        message = _("«%(concept)s» agregado a %(n)s recibo(s).", concept=concept.name, n=applied)
        if skipped:
            message += " " + _("Omitidos (no editables o sin estructura admitida): %s.", ", ".join(skipped))
        if first_half:
            message += " " + _(
                "Omitidos (las horas se descuentan en la 2ª quincena, donde se paga el sueldo): %s.",
                ", ".join(first_half))
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {
                "title": _("Concepto agregado"), "message": message, "type": "success",
                "sticky": bool(skipped),
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }
