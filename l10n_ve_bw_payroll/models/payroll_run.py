# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools.misc import format_date

from . import bank_txt

PAYROLL_TYPES = [
    ("empleado", "Empleados"),
    ("empleado_mensual", "Empleados (pago mensual)"),
    ("obrero", "Obreros"),
    ("honorarios", "Honorarios Profesionales"),
]
# Tipos que se pagan por quincena (honorarios se pagan en las mismas fechas que los empleados)
FORTNIGHT_TYPES = ("empleado", "honorarios")
# tipo de nómina -> (tipo de estructura, estructura de pago regular)
TYPE_XMLIDS = {
    "empleado": ("structure_type_employee_ve", "structure_ve_regular"),
    "empleado_mensual": ("structure_type_employee_ve", "structure_ve_regular"),
    "obrero": ("structure_type_worker_ve", "structure_ve_obrero"),
    "honorarios": ("structure_type_honorarios_ve", "structure_ve_honorarios"),
}


class L10nVePayrollRun(models.Model):
    _name = "l10n.ve.payroll.run"
    _description = "Nómina VE (prenómina, emisión y cierre por tipo y período)"
    _inherit = ["mail.thread"]
    _order = "date_from desc, id desc"

    name = fields.Char(compute="_compute_name", store=True)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company,
        readonly=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    payroll_type = fields.Selection(
        PAYROLL_TYPES, string="Tipo de nómina", required=True, default="empleado",
        tracking=True)
    fortnight = fields.Selection(
        [("1", "1ª quincena (1-15)"), ("2", "2ª quincena (16-fin de mes)")],
        string="Quincena", default="1")
    reference_date = fields.Date(
        string="Fecha de referencia", required=True, default=fields.Date.context_today,
        help="Cualquier fecha dentro del período: mes (empleados y honorarios) o "
             "semana (obreros). Con ella se calculan las fechas desde/hasta.")
    date_from = fields.Date(
        string="Desde", compute="_compute_dates", store=True, readonly=False, required=True)
    date_to = fields.Date(
        string="Hasta", compute="_compute_dates", store=True, readonly=False, required=True)
    payment_date = fields.Date(
        string="Fecha de pago", compute="_compute_payment_date", store=True, readonly=False,
        help="Por defecto el fin del período; si cae sábado o domingo se adelanta al viernes "
             "anterior sin cambiar el período (se cuenta hasta el último día).")
    state = fields.Selection(
        [("draft", "Prenómina"), ("issued", "Emitida"), ("closed", "Cerrada"),
         ("cancel", "Cancelada")],
        default="draft", required=True, copy=False, tracking=True)
    payslip_ids = fields.One2many("hr.payslip", "l10n_ve_run_id", string="Recibos")
    payslip_count = fields.Integer(compute="_compute_totals")
    receipts_sent_count = fields.Integer(
        string="Recibos enviados", compute="_compute_totals",
        help="Recibos que ya se enviaron por correo a su trabajador.")
    net_total = fields.Monetary(
        string="Neto total", currency_field="currency_id", compute="_compute_totals")

    # ------------------------------------------------------------------
    # Cálculos
    # ------------------------------------------------------------------

    @api.depends("payroll_type", "reference_date", "fortnight")
    def _compute_dates(self):
        for run in self:
            ref = run.reference_date or fields.Date.context_today(run)
            if run.payroll_type == "obrero":
                start = ref - timedelta(days=ref.weekday())
                run.date_from, run.date_to = start, start + timedelta(days=6)
                continue
            first = ref.replace(day=1)
            last = first + relativedelta(months=1, days=-1)
            if run.payroll_type in FORTNIGHT_TYPES:
                if run.fortnight == "2":
                    first = first.replace(day=16)
                else:
                    last = first.replace(day=15)
            run.date_from, run.date_to = first, last

    @api.depends("date_to")
    def _compute_payment_date(self):
        for run in self:
            pay = run.date_to
            if pay and pay.weekday() >= 5:  # sábado/domingo → viernes anterior
                pay -= timedelta(days=pay.weekday() - 4)
            run.payment_date = pay

    @api.depends("payroll_type", "fortnight", "date_from", "date_to")
    def _compute_name(self):
        labels = dict(PAYROLL_TYPES)
        for run in self:
            if not run.date_from or not run.date_to:
                run.name = labels.get(run.payroll_type, "")
                continue
            if run.payroll_type == "obrero":
                detail = _("semana %(a)s al %(b)s", a=format_date(self.env, run.date_from),
                           b=format_date(self.env, run.date_to))
            else:
                month = format_date(self.env, run.date_from, date_format="MMMM yyyy")
                if run.payroll_type in FORTNIGHT_TYPES:
                    detail = _("%(q)sª quincena de %(m)s", q=run.fortnight or "1", m=month)
                else:
                    detail = month
            run.name = "%s — %s" % (labels[run.payroll_type], detail)

    @api.depends("payslip_ids", "payslip_ids.line_ids.total", "payslip_ids.l10n_ve_receipt_sent")
    def _compute_totals(self):
        for run in self:
            run.payslip_count = len(run.payslip_ids)
            run.receipts_sent_count = len(
                run.payslip_ids.filtered("l10n_ve_receipt_sent"))
            run.net_total = sum(
                line.total for slip in run.payslip_ids for line in slip.line_ids
                if line.code == "NET")

    @api.model_create_multi
    def create(self, vals_list):
        # date_from/date_to son calculados, guardados y obligatorios: el INSERT ocurre antes
        # de calcularlos, así que si el cliente no los manda se calculan aquí.
        keys = ("payroll_type", "fortnight", "reference_date")
        for vals in vals_list:
            if vals.get("date_from") and vals.get("date_to"):
                continue
            merged = {**self.default_get(list(keys)), **vals}
            tmp = self.new({k: merged[k] for k in keys if k in merged})
            if not vals.get("date_from"):
                vals["date_from"] = tmp.date_from
            if not vals.get("date_to"):
                vals["date_to"] = tmp.date_to
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Validaciones
    # ------------------------------------------------------------------

    @api.constrains("company_id", "payroll_type", "date_from", "date_to", "state")
    def _check_run(self):
        for run in self:
            if run.date_from > run.date_to:
                raise ValidationError(_("La fecha 'Desde' no puede ser posterior a 'Hasta'."))
            if run.state == "cancel":
                continue
            if self.search_count([
                    ("id", "!=", run.id), ("company_id", "=", run.company_id.id),
                    ("payroll_type", "=", run.payroll_type),
                    ("date_from", "=", run.date_from), ("date_to", "=", run.date_to),
                    ("state", "!=", "cancel")], limit=1):
                raise ValidationError(_(
                    "Ya existe una nómina de %(t)s para el período %(a)s al %(b)s. Use esa o "
                    "cancélela antes de crear otra.",
                    t=dict(PAYROLL_TYPES)[run.payroll_type], a=run.date_from, b=run.date_to))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_active(self):
        for run in self:
            if run.state not in ("draft", "cancel") or run.payslip_ids:
                raise UserError(_(
                    "Solo se puede borrar una nómina vacía en borrador o cancelada; "
                    "use Cancelar."))

    # ------------------------------------------------------------------
    # Generación de la prenómina
    # ------------------------------------------------------------------

    def _get_structure(self):
        self.ensure_one()
        return self.env.ref("l10n_ve_bw_payroll.%s" % TYPE_XMLIDS[self.payroll_type][1])

    def _get_employees(self):
        """(elegibles, omitidos por frecuencia de pago) para el tipo y período de la corrida."""
        self.ensure_one()
        ve_type = self.env.ref("l10n_ve_bw_payroll.%s" % TYPE_XMLIDS[self.payroll_type][0])
        eligible = self.env["hr.employee"]
        wrong_schedule = self.env["hr.employee"]
        for emp in self.env["hr.employee"].search([("company_id", "=", self.company_id.id)]):
            version = emp.version_id
            start = version.contract_date_start or emp._get_first_contract_date()
            end = version.contract_date_end
            if not (version.structure_type_id == ve_type and start and start <= self.date_to
                    and (not end or end >= self.date_from)):
                continue
            # Empleados: la frecuencia del contrato decide en qué tipo de corrida entran
            wanted = {"empleado": "semi-monthly", "empleado_mensual": "monthly"}.get(self.payroll_type)
            if wanted and (version.schedule_pay or "monthly") != wanted:
                wrong_schedule |= emp
                continue
            eligible |= emp
        return eligible, wrong_schedule

    def _claim_once_concepts(self):
        """Los conceptos de una sola vez (no fijos, con monto fijo) aún libres y del tipo de esta
        corrida pasan a ella: se aplican en sus recibos y en ninguna otra corrida."""
        self.ensure_one()
        concepts = self.env["l10n.ve.payroll.concept"].sudo().search([
            ("auto_apply", "=", False), ("fixed_amount", "=", True),
            ("once_run_id", "=", False),
            ("honorarios", "=", self.payroll_type == "honorarios"),
            ("company_id", "in", [False, self.company_id.id])])
        if concepts:
            concepts.write({"once_run_id": self.id})
            self.message_post(body=_(
                "Conceptos de una sola vez aplicados en esta nómina: %s.",
                ", ".join(concepts.mapped("name"))))
        return concepts

    def action_generate(self):
        Payslip = self.env["hr.payslip"]
        notes = []
        for run in self:
            if run.state != "draft":
                raise UserError(_("Solo se puede generar la prenómina de una nómina en borrador."))
            run._claim_once_concepts()
            struct = run._get_structure()
            employees, wrong_schedule = run._get_employees()
            created, duplicated = 0, []
            for emp in employees - run.payslip_ids.employee_id:
                if Payslip.search_count([
                        ("employee_id", "=", emp.id), ("struct_id", "=", struct.id),
                        ("date_from", "=", run.date_from), ("date_to", "=", run.date_to),
                        ("state", "!=", "cancel")], limit=1):
                    duplicated.append(emp.name)
                    continue
                slip = Payslip.create({
                    "name": "%s — %s" % (run.name, emp.name),
                    "employee_id": emp.id,
                    "company_id": run.company_id.id,
                    "struct_id": struct.id,
                    "date_from": run.date_from,
                    "date_to": run.date_to,
                    "l10n_ve_payment_date": run.payment_date,
                    "l10n_ve_run_id": run.id,
                })
                slip.compute_sheet()
                created += 1
            msg = _("Prenómina generada: %(n)s recibo(s) nuevo(s), %(t)s en total.",
                    n=created, t=len(run.payslip_ids))
            if wrong_schedule:
                msg += " " + _(
                    "Omitidos por tener otra frecuencia de pago en el contrato: %s.",
                    ", ".join(wrong_schedule.mapped("name")))
            if duplicated:
                msg += " " + _(
                    "Omitidos por ya tener un recibo en el período: %s.", ", ".join(duplicated))
            run.message_post(body=msg)
            notes.append(msg)
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"title": _("Prenómina"), "message": " ".join(notes),
                       "type": "success", "sticky": False},
        }

    def action_recompute(self):
        for run in self:
            if run.state != "draft":
                raise UserError(_("Solo se recalcula una prenómina en borrador."))
            run.payslip_ids.filtered(lambda s: s.state == "draft").compute_sheet()
            run.message_post(body=_("Recibos recalculados."))

    def _release_once_concepts(self):
        self.env["l10n.ve.payroll.concept"].sudo().search(
            [("once_run_id", "in", self.ids)]).write({"once_run_id": False})

    def action_cancel(self):
        for run in self:
            if run.state != "draft":
                raise UserError(_("Solo se puede cancelar una prenómina en borrador."))
            run.payslip_ids.filtered(lambda s: s.state == "draft").unlink()
            run._release_once_concepts()
            run.state = "cancel"

    def action_ve_add_concept(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": _("Agregar concepto"),
            "res_model": "l10n.ve.adjust.wizard", "view_mode": "form", "target": "new",
            "context": {"default_run_id": self.id, "default_scope": "all"},
        }

    def action_print_prenomina(self):
        return self.env.ref("l10n_ve_bw_payroll.action_report_prenomina").report_action(self)

    # ------------------------------------------------------------------
    # Emisión y cierre
    # ------------------------------------------------------------------

    def action_issue(self):
        for run in self:
            if run.state != "draft":
                raise UserError(_("Solo se puede emitir una nómina en borrador."))
            if not run.payslip_ids:
                raise UserError(_(
                    "Esta nómina no tiene recibos: genere la prenómina antes de emitir."))
            run.payslip_ids.filtered(lambda s: s.state == "draft").action_payslip_done()
            run.state = "issued"
            run.message_post(body=_(
                "Nómina emitida: %(n)s recibo(s) validado(s), con sus asientos contables.",
                n=len(run.payslip_ids)))

    def action_close(self):
        for run in self:
            if run.state != "issued":
                raise UserError(_("Solo se puede cerrar una nómina ya emitida."))
            run.state = "closed"
            run.message_post(body=_(
                "Nómina cerrada: sus %(n)s recibo(s) ya no se pueden modificar.",
                n=len(run.payslip_ids)))

    # ------------------------------------------------------------------
    # Recibos de pago: 1) un solo PDF de control para RRHH, 2) envío por correo
    # ------------------------------------------------------------------

    def _sorted_payslips(self):
        """Recibos en el orden de la prenómina: departamento, cargo y antigüedad."""
        self.ensure_one()
        return self.payslip_ids.sorted(key=ReportPrenomina._prenomina_sort_key)

    def action_print_recibos(self):
        """Genera UN PDF con los recibos de pago de todos los trabajadores de la nómina, lo
        guarda como archivo de control en la nómina (queda en el chatter) y lo descarga."""
        self.ensure_one()
        if self.state not in ("issued", "closed"):
            raise UserError(_("Los recibos de pago se imprimen una vez emitida la nómina."))
        slips = self._sorted_payslips()
        if not slips:
            raise UserError(_("Esta nómina no tiene recibos."))
        report = self.env.ref("l10n_ve_bw_payroll.action_report_payslip_ve")
        pdf, _fmt = report._render_qweb_pdf(report.report_name, res_ids=slips.ids)
        stamp = fields.Datetime.context_timestamp(self, fields.Datetime.now()).strftime("%Y-%m-%d %H:%M")
        attachment = self.env["ir.attachment"].create({
            "name": "Recibos de pago — %s (%s).pdf" % (self.name, stamp),
            "type": "binary", "raw": pdf, "mimetype": "application/pdf",
            "res_model": self._name, "res_id": self.id,
        })
        self.message_post(
            body=_("PDF de control con los %(n)s recibos de pago generado.", n=len(slips)),
            attachment_ids=[attachment.id])
        return {
            "type": "ir.actions.act_url", "target": "self",
            "url": "/web/content/%s?download=true" % attachment.id,
        }

    def action_send_recibos(self):
        """Envía a cada trabajador SU recibo de pago por correo. Salta a quien no tiene correo y a
        quien ya lo recibió; se puede volver a pulsar para completar los pendientes."""
        self.ensure_one()
        if self.state != "closed":
            raise UserError(_("Los recibos se envían con la nómina cerrada."))
        template = self.env.ref("l10n_ve_bw_payroll.mail_template_payslip_ve")
        sent, no_mail, already = [], [], []
        for slip in self._sorted_payslips():
            emp = slip.employee_id
            if slip.l10n_ve_receipt_sent:
                already.append(emp.name)
            elif not (emp.work_email or emp.private_email):
                no_mail.append(emp.name)
            else:
                template.send_mail(slip.id, force_send=False)
                slip.l10n_ve_receipt_sent = fields.Datetime.now()
                sent.append(emp.name)
        if sent:
            # Que el correo salga ya, sin esperar al ciclo normal de la cola
            cron = self.env.ref("mail.ir_cron_mail_scheduler_action", raise_if_not_found=False)
            if cron:
                cron.sudo()._trigger()
        msg = _("Recibos enviados por correo: %(n)s.", n=len(sent))
        if no_mail:
            msg += " " + _("Sin correo (no se enviaron): %s.", ", ".join(no_mail))
        if already:
            msg += " " + _("Ya enviados antes: %s.", ", ".join(already))
        self.message_post(body=msg)
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"title": _("Envío de recibos"), "message": msg,
                       "type": "warning" if no_mail else "success", "sticky": bool(no_mail)},
        }

    # ------------------------------------------------------------------
    # Archivos TXT para los bancos
    # ------------------------------------------------------------------

    def _txt_kind(self):
        """(tipo de pago de la cuenta, letra del nombre del archivo): p = personal, h = honorarios."""
        self.ensure_one()
        return ("honorarios", "h") if self.payroll_type == "honorarios" else ("nomina", "p")

    def _txt_payees(self, bank, use):
        """Pagos de esta nómina que van en el archivo de `bank`: (lista de pagos, recibos incluidos)."""
        self.ensure_one()
        payees, included = [], self.env["hr.payslip"]
        for slip in self._sorted_payslips():
            net = slip.l10n_ve_total_ves
            emp = slip.employee_id
            account = emp._ve_payment_account(use)
            if (net <= 0 or not account or account.l10n_ve_bank_code != bank.sudeban_code
                    or len(account._ve_digits()) != 20):
                continue
            rif = emp._ve_bank_rif()
            payees.append({
                "amount_cents": bank_txt.cents(net), "account": account._ve_digits(),
                "rif": rif,
                # Mercantil identifica al trabajador por la letra y la cédula (sin dígito verificador)
                "id_letter": rif[0], "id_number": int(rif[1:9]),
                "name": emp.l10n_ve_bank_name or emp.name,
                "email": emp.work_email or emp.private_email or "",
            })
            included |= slip
        return payees, included

    def action_generate_txt(self):
        """Genera un archivo TXT por banco configurado con los pagos de esta nómina cerrada."""
        self.ensure_one()
        if self.state != "closed":
            raise UserError(_("Los archivos del banco se generan con la nómina cerrada."))
        banks = self.env["l10n.ve.payroll.bank"].search([("company_id", "=", self.company_id.id)])
        if not banks:
            raise UserError(_(
                "No hay bancos configurados. Configúrelos en Nómina > Bancos de pago."))
        use, letter = self._txt_kind()
        now = fields.Datetime.context_timestamp(self, fields.Datetime.now())
        pay_date = self.payment_date or self.date_to
        included_all, lines, attachments = self.env["hr.payslip"], [], self.env["ir.attachment"]
        for bank in banks:
            payees, included = self._txt_payees(bank, use)
            if not payees:
                lines.append(_("%s: sin pagos que incluir.", bank.name))
                continue
            control = bank._take_control_number()
            if bank.bank_format == "mercantil":
                content = bank_txt.mercantil_nomina_txt(
                    control=control, pay_date=pay_date, ordenante_rif=bank.ordenante_rif,
                    debit_account=bank.debit_account, payees=payees,
                    product_code=bank.product_code or 58)
            else:
                content = bank_txt.banesco_proveedores_txt(
                    order_no=control, pay_date=pay_date, generated_at=now.replace(tzinfo=None),
                    ordenante_rif=bank.ordenante_rif, ordenante_name=bank.ordenante_name,
                    debit_account=bank.debit_account, payees=payees,
                    record_seq=bank.record_seq, desc_code=bank.desc_code or "42")
            filename = "%s%s%s%s.txt" % (bank.file_prefix, control, letter, pay_date.strftime("%Y%m%d"))
            attachments |= self.env["ir.attachment"].create({
                "name": filename, "type": "binary", "raw": content, "mimetype": "text/plain",
                "res_model": self._name, "res_id": self.id,
            })
            total = sum(p["amount_cents"] for p in payees) / 100.0
            lines.append(_("%(bank)s: %(f)s — %(n)s pago(s), total %(t)s.",
                           bank=bank.name, f=filename, n=len(payees), t=bank_txt.fmt_amount(total)))
            included_all |= included
        pending = self.payslip_ids.filtered(
            lambda s: s.l10n_ve_total_ves > 0 and s not in included_all)
        if pending:
            lines.append(_("Sin archivo (sin cuenta de pago o de un banco no configurado): %s.",
                           ", ".join(pending.mapped("employee_id.name"))))
        msg = " ".join(lines)
        self.message_post(body=msg, attachment_ids=attachments.ids)
        if len(attachments) == 1:
            return {"type": "ir.actions.act_url", "target": "self",
                    "url": "/web/content/%s?download=true" % attachments.id}
        return {"type": "ir.actions.client", "tag": "display_notification",
                "params": {"title": _("Archivos del banco"), "message": msg,
                          "type": "warning" if pending or not attachments else "success",
                          "sticky": True}}


class ReportPrenomina(models.AbstractModel):
    _name = "report.l10n_ve_bw_payroll.report_prenomina"
    _description = "Reporte de prenómina"

    @staticmethod
    def _prenomina_sort_key(slip):
        """Departamento, luego cargo, luego antigüedad (el más antiguo primero); los que no tienen
        departamento o cargo van al final de su grupo."""
        # sudo: el departamento y el cargo solo aportan su nombre. Un trabajador puede tener un
        # departamento de la otra compañía y, con una sola compañía activa en el selector, leerlo
        # daba «Error de acceso» al imprimir la prenómina y los recibos.
        emp = slip.employee_id.sudo()
        start = slip._ve_version().contract_date_start or emp._get_first_contract_date()
        dept = emp.department_id.name or ""
        job = emp.job_title or emp.job_id.name or ""
        return (not dept, dept, not job, job, start is None, start or date.min, emp.name or "")

    @api.model
    def _get_report_values(self, docids, data=None):
        runs = self.env["l10n.ve.payroll.run"].browse(docids)
        tables = {}
        for run in runs:
            rows, concepts = [], {}
            totals = dict(assign=0.0, cesta=0.0, deduct=0.0, net=0.0, net_bs=0.0)
            for slip in run.payslip_ids.sorted(self._prenomina_sort_key):
                rate = slip.l10n_ve_bcv_rate or 0.0
                by_cat = {"assign": 0.0, "cesta": 0.0, "deduct": 0.0, "net": 0.0}
                detail = []
                for line in slip.line_ids.sorted(lambda l: (l.sequence, l.id)):
                    cat = line.category_id.code
                    key = {"BASIC": "assign", "ALW": "assign", "CESTA": "cesta",
                           "DED": "deduct", "NET": "net"}.get(cat)
                    if not key:
                        continue
                    if key != "net" and not round(line.total, 2):
                        continue  # los conceptos en cero no se muestran
                    by_cat[key] += line.total
                    detail.append({
                        "code": line.code, "name": line.name, "kind": key,
                        "amount": line.total, "amount_bs": line.total * rate,
                    })
                    if key != "net":
                        item = concepts.setdefault(line.code, {
                            "name": line.name, "total": 0.0, "sequence": line.sequence})
                        item["total"] += line.total
                net_bs = by_cat["net"] * rate
                employee = slip.employee_id.sudo()
                rows.append({
                    "employee": employee.name,
                    "identification": employee.identification_id or "",
                    "department": employee.department_id.name or "",
                    "job": employee.job_title or employee.job_id.name or "",
                    "state": slip.state, "net_bs": net_bs, "lines": detail, **by_cat,
                })
                for key, value in by_cat.items():
                    totals[key] += value
                totals["net_bs"] += net_bs
            tables[run.id] = {
                "type_label": dict(PAYROLL_TYPES)[run.payroll_type],
                "state_label": dict(run._fields["state"].selection)[run.state],
                "rows": rows, "totals": totals,
                "concepts": sorted(concepts.values(), key=lambda c: c["sequence"]),
            }
        return {
            "doc_ids": docids, "doc_model": "l10n.ve.payroll.run", "docs": runs,
            "tables": tables,
        }
