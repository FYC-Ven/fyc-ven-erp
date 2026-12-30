from datetime import datetime
from math import isclose

from dateutil import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import DEFAULT_SERVER_DATE_FORMAT

from .res_currency_rate import _fmt

_DATETIME_FORMAT = "%Y-%m-%d"


class AccountMove(models.Model):
    _inherit = "account.move"

    supplier_invoice_number = fields.Char(
        string="Número de factura del proveedor", help="La referencia de esta factura tal como la indicó el proveedor."
    )
    sin_cred = fields.Boolean(
        string="Excluir este documento del libro fiscal",
        help="Actívelo si la factura está exenta de IVA (exención de impuestos)",
    )
    date_document = fields.Date(
        string="Fecha del documento",
        help="Fecha administrativa, generalmente la fecha impresa en la factura; se usa para mostrar en el libro de compras fiscal",
    )
    invoice_printer = fields.Char(
        string="Número de factura de impresora fiscal", help="Número de la factura en la impresora fiscal"
    )
    invoice_reverse_purchase_id = fields.Many2one("account.move", string="Factura de compra origen", copy=False)
    fiscal_printer = fields.Char(string="Número Impresora Fiscal", help="Número identificador de la impresora fiscal")

    comment_paper = fields.Char(string="Comentario")
    paper_anu = fields.Boolean(string="Papel Dañado", default=False)
    marck_paper = fields.Boolean(default=False)
    maq_fiscal_p = fields.Boolean(string="Máquina Fiscal", default=False)

    nro_ctrl = fields.Char(
        string="Número de Control",
        copy=False,
        help="Número utilizado para gestionar facturas preimpresas; requerido por ley para declarar informes fiscales correctamente.",
    )

    # Campos proveedores
    nro_planilla_impor = fields.Char(string="Nro de Planilla de Importación")
    nro_expediente_impor = fields.Char(string="Nro de Expediente de Importación")
    fecha_importacion = fields.Date(string="Fecha de la planilla de Importación")
    supplier_rank1 = fields.Integer(related="partner_id.supplier_rank")
    # Campos clientes
    customer_rank1 = fields.Integer(related="partner_id.customer_rank")

    partner_id = fields.Many2one(domain="['|', ('customer_rank', '>=', 0), ('supplier_rank', '>=', 0)]")

    rif = fields.Char(string="RIF", related="partner_id.rif", store=True)
    identification_id1 = fields.Char(string="Documento de Identidad", related="partner_id.identification_id", store=True)
    nationality1 = fields.Selection(string="Tipo Documento", related="partner_id.nationality", store=True)
    people_type_company1 = fields.Selection(
        string="Tipo de Persona compañía", related="partner_id.people_type_company", store=True
    )
    people_type_individual1 = fields.Selection(
        string="Tipo de Persona individual", related="partner_id.people_type_individual", store=True
    )
    company_type1 = fields.Selection(string="Company Type", selection=[("person", "Individual"), ("company", "Company")])
    create_invoice = fields.Boolean(string="Crear factura", default=False)

    invoice_import_id = fields.Many2one("account.move", string="Factura SENIAT", copy=False)

    contribuyente_seniat = fields.Selection(related="partner_id.contribuyente_seniat", string="Contribuyente SENIAT")

    # Retención de IVA
    rela_wh_iva = fields.Many2one("account.wh.iva", copy=False)
    wh_iva = fields.Boolean(
        "¿Ya se ha retenido esta factura con el IVA?",
        copy=False,
        tracking=True,
        help="Los movimientos de la cuenta de la factura han sido retenidos con movimientos de cuenta de los pagos.",
    )
    wh_iva_id = fields.Many2one(
        "account.wh.iva",
        string="Documento de Retención de IVA",
        compute="_compute_wh_iva_id",
        store=True,
        tracking=True,
        copy=False,
        help="Documento de retención de IVA donde esta factura está siendo retenida.",
    )
    vat_apply = fields.Boolean(
        string="Excluir este documento de la retención del IVA", tracking=True, help="Indica si se debe generar el documento de retención"
    )
    iva_number_asignado = fields.Char(string="Número retención IVA", copy=False)

    # Retención de ISLR
    islr_wh_doc_id = fields.Many2one(
        "account.wh.islr.doc",
        string="Documento de Retención de ISLR",
        copy=False,
        tracking=True,
        help="Documento de retención de ISLR generado a partir de esta factura.",
    )
    wh_xml_islr_id = fields.Many2one("account.wh.islr.xml.line", string="Línea XML de Retención de ISLR", copy=False)
    status = fields.Selection(
        [("pro", "Retención procesada"), ("no_pro", "Retención no procesada")],
        string="Estatus retención ISLR",
        readonly=True,
        default="no_pro",
        tracking=True,
    )
    islr_number_asignado = fields.Char(string="Número retención ISLR", copy=False)

    # Libro fiscal
    fb_id = fields.Many2one("account.fiscal.book", string="Libro Fiscal", copy=False, help="Libro fiscal donde está registrada esta factura.")
    issue_fb_id = fields.Many2one(
        "account.fiscal.book", string="Libro Fiscal Pendiente", copy=False, help="Libro fiscal donde se debe agregar esta factura."
    )

    def button_cancel(self):
        """Impide cancelar una factura ya cargada en un libro fiscal que no esté en Cancelado."""
        for move in self:
            if move.fb_id and move.fb_id.state != "cancel":
                raise UserError(
                    "No puede cancelar esta factura: ya está cargada en el libro fiscal «%s» (estado %s). "
                    "Cancele primero ese libro fiscal." % (move.fb_id.name, move.fb_id.state)
                )
        return super().button_cancel()

    @api.onchange("journal_id")
    def _onchange_journal_id(self):
        super()._onchange_journal_id()
        for move in self:
            if move.journal_id.eliminar_impuestos:
                for line in move.invoice_line_ids:
                    line.tax_ids = [(5, 0, 0)]

    def _get_sequence_code(self):
        """Genera el número de control usando la secuencia 'l10n_nro_control_sale'."""
        self.ensure_one()
        ir_sequence = self.env["ir.sequence"].with_company(self.company_id)
        self.nro_ctrl = ir_sequence.next_by_code("l10n_nro_control_sale")
        return self.nro_ctrl

    @api.model
    def _get_default_invoice_date(self):
        return fields.Date.today() if self._context.get("default_move_type", "entry") in ("in_invoice", "in_refund", "in_receipt") else False

    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)
        for move in moves:
            if move.invoice_date and move.date and move.invoice_date > move.date:
                raise UserError("La fecha contable no puede ser menor a la fecha de la factura")
        return moves

    def write(self, vals):
        if vals.get("move_type") in ("out_invoice", "out_refund") and vals.get("date") and not vals.get("date_document"):
            vals["date_document"] = vals["date"]
        # Se lanza el error en vez de devolver un dict de "warning": en Odoo 19 devolver algo desde
        # write() descarta el guardado en silencio, dejando pasar el duplicado sin avisar.
        if vals.get("supplier_invoice_number"):
            if not self._unique_invoice_per_partner("supplier_invoice_number", vals["supplier_invoice_number"]):
                raise ValidationError("El número de la factura del proveedor ya existe")
        if vals.get("nro_ctrl"):
            non_fiscal = self.filtered(lambda m: not m.maq_fiscal_p)
            if non_fiscal and not non_fiscal._unique_invoice_per_partner("nro_ctrl", vals["nro_ctrl"]):
                raise ValidationError("El número de control de la factura ya existe")
        if not vals.get("check_fiscal"):
            fecha_factura = self._as_date(vals.get("invoice_date")) if vals.get("invoice_date") else (self.invoice_date if len(self) < 2 else False)
            fecha = self._as_date(vals.get("date")) if vals.get("date") else (self.date if len(self) < 2 else False)
            if fecha and fecha_factura and fecha_factura > fecha:
                raise UserError("La fecha contable no puede ser menor a la fecha de la factura")
        else:
            del vals["check_fiscal"]
        return super().write(vals)

    @staticmethod
    def _as_date(value):
        if isinstance(value, str):
            return datetime.strptime(value, "%Y-%m-%d").date()
        return value

    def _unique_invoice_per_partner(self, field, value):
        """Retorna False cuando el valor ya está usado por otra factura confirmada.
        Compras: por proveedor y tipo de documento. Ventas (solo número de control): en toda la
        compañía, entre facturas y notas de crédito/débito, que comparten la numeración de las
        formas preimpresas."""
        for move in self:
            if move.move_type in ("out_invoice", "out_refund"):
                if field != "nro_ctrl":
                    continue
                domain = [
                    (field, "=", value),
                    ("move_type", "in", ("out_invoice", "out_refund")),
                    ("company_id", "=", move.company_id.id),
                    ("state", "=", "posted"),
                ]
            else:
                domain = [
                    (field, "=", value),
                    ("move_type", "=", move.move_type),
                    ("partner_id", "=", move.partner_id.id),
                    ("state", "=", "posted"),
                ]
            if self.search(domain) - move:
                return False
        return True

    @api.constrains("nro_ctrl", "state")
    def _check_nro_ctrl_unique(self):
        """Al confirmar (y al crear/editar ya confirmada) el número de control no puede repetirse:
        cubre borradores duplicados que antes se confirmaban sin validar."""
        for move in self.filtered(lambda m: m.nro_ctrl and m.state == "posted" and not m.maq_fiscal_p):
            if not move._unique_invoice_per_partner("nro_ctrl", move.nro_ctrl):
                raise ValidationError(
                    "El número de control %s ya está asignado a otra factura confirmada." % move.nro_ctrl
                )

    @api.onchange("date_document")
    def onchange_date_document(self):
        if self.date_document:
            age = self._calculate_date(str(self.date_document))
            if age and (age.days < 0 or age.months < 0 or age.years < 0):
                self.date_document = False
                return {"warning": {"title": "Advertencia!", "message": "La fecha ingresada es mayor que la fecha actual"}}

    @staticmethod
    def _calculate_date(value):
        if not value:
            return 0
        ahora = datetime.now().strftime(DEFAULT_SERVER_DATE_FORMAT)
        return relativedelta.relativedelta(datetime.strptime(ahora, _DATETIME_FORMAT), datetime.strptime(value, _DATETIME_FORMAT))

    @api.onchange("supplier_invoice_number")
    def onchange_supplier_invoice_number(self):
        if self.supplier_invoice_number and not self._unique_invoice_per_partner("supplier_invoice_number", self.supplier_invoice_number):
            self.supplier_invoice_number = False
            return {"warning": {"title": "Advertencia!", "message": "El número de la factura del proveedor ya existe"}}

    @api.onchange("nro_ctrl")
    def onchange_nro_ctrl(self):
        if self.nro_ctrl and not self.maq_fiscal_p:
            if not self._unique_invoice_per_partner("nro_ctrl", self.nro_ctrl):
                self.nro_ctrl = False
                return {"warning": {"title": "Advertencia!", "message": "El número de control de la factura ya existe"}}

    @api.onchange("partner_id")
    def _compute_partner(self):
        self.customer_rank1 = self.partner_id.customer_rank
        self.supplier_rank1 = self.partner_id.supplier_rank
        self.people_type_company1 = self.partner_id.people_type_company
        self.people_type_individual1 = self.partner_id.people_type_individual
        self.company_type1 = self.partner_id.company_type

    def _ve_rate_at(self, date):
        """Unidades de la divisa por 1 de la moneda de la compañía, a esa fecha (como la calcula Odoo)."""
        self.ensure_one()
        return self.env["res.currency"]._get_conversion_rate(
            from_currency=self.company_currency_id, to_currency=self.currency_id,
            company=self.company_id, date=date)

    def _ve_rate_info(self):
        """Datos de la tasa con la que se va a confirmar una factura en divisa."""
        self.ensure_one()
        today = fields.Date.context_today(self)
        date = self.invoice_date or today
        used = self.invoice_currency_rate
        if not self.invoice_date:
            # al confirmar, Odoo pone la fecha de hoy y recalcula la tasa, salvo que se haya cambiado a mano
            created = self.create_date.date() if self.create_date else today
            if isclose(used, self._ve_rate_at(created), rel_tol=1e-9):
                used = self._ve_rate_at(today)

        Rate = self.env["res.currency.rate"]
        domain = [("currency_id", "=", self.currency_id.id), ("company_id", "in", [False, self.company_id.root_id.id])]
        rate = Rate.search(domain + [("name", "<=", date)], order="company_id, name desc", limit=1)
        later = False
        if not rate:
            rate = Rate.search(domain, order="company_id, name asc", limit=1)
            later = bool(rate)

        code = self.currency_id.name
        company_code = self.company_currency_id.symbol
        warnings = []
        if not rate:
            warnings.append(_("No hay ninguna tasa registrada para %s.", code))
        elif later:
            warnings.append(_("No hay tasa de esa fecha ni anterior: se usa una posterior."))
        elif rate.name < date:
            warnings.append(_("La última tasa no es del día de la factura: tiene %s día(s) de atraso.",
                              (date - rate.name).days))
        registered = self._ve_rate_at(date)
        if rate and used and registered and not isclose(used, registered, rel_tol=1e-6):
            warnings.append(_(
                "La tasa de esta factura no es la registrada (%(rate)s %(currency)s): se cambió a mano o la tasa se "
                "actualizó después de cargarla.", rate=_fmt(1 / registered), currency=company_code))

        total = self.amount_total
        return {
            "move_id": self.id,
            "rate_text": "1 %s = %s %s" % (code, _fmt(1 / used), company_code) if used else "-",
            "rate_date": rate.name if rate else False,
            "updated_on": rate.write_date if rate else False,
            "updated_by": rate.sudo().write_uid.name if rate else False,
            "document_date": date,
            "total_text": "%s %s = %s %s" % (
                _fmt(round(total, 2))[:-2], code, _fmt(round(total / used, 2))[:-2], company_code) if used else "-",
            "warning": "\n".join(warnings) or False,
        }

    def _ve_rate_confirmation(self):
        """Ventana que dice de cuándo es la tasa antes de confirmar una factura en divisa. Solo al confirmar
        desde la pantalla: Odoo marca ese botón con disable_abnormal_invoice_detection=False."""
        context = self.env.context
        if context.get("ve_rate_checked") or context.get("disable_abnormal_invoice_detection", True) or len(self) != 1:
            return False
        if (self.state != "draft" or not self.is_invoice(include_receipts=True)
                or self.currency_id == self.company_currency_id):
            return False
        wizard = self.env["l10n_ve.rate.confirm"].create(self._ve_rate_info())
        return {
            "name": _("Tasa de cambio"),
            "type": "ir.actions.act_window",
            "res_model": wizard._name,
            "res_id": wizard.id,
            "view_mode": "form",
            "views": [(False, "form")],
            "target": "new",
        }

    def action_post(self):
        """OVERRIDE: avisa de la tasa en facturas en divisa y dispara la retención de IVA y de ISLR al confirmar."""
        confirmation = self._ve_rate_confirmation()
        if confirmation:
            return confirmation
        res = super().action_post()
        for move in self:
            for line in move.invoice_line_ids:
                if line.product_id.concept_id:
                    line.concept_id = line.product_id.concept_id

            if move.journal_id.eliminar_impuestos or move.state != "posted":
                continue

            if move.company_id.partner_id.wh_iva_agent and move.partner_id.wh_iva_agent and move._withholdable_tax():
                move.check_document_date()
                move.check_invoice_dates()
                if move.check_wh_apply():
                    move.check_withholdable()
                    move.action_wh_iva_supervisor()
                    move.action_wh_iva_create()

            if (
                move.company_id.partner_id.islr_withholding_agent
                and move.partner_id.islr_withholding_agent
                and not move.islr_wh_doc_id
                and move.invoice_line_ids.filtered(lambda line: line.concept_id.withholdable)
            ):
                islr_wh_doc = move._create_islr_wh_doc()
                if islr_wh_doc:
                    move.islr_wh_doc_id = islr_wh_doc.id
        return res

    def generate_islr(self):
        """Genera manualmente la retención de ISLR (botón de la factura, para cuando no se generó sola)."""
        for move in self:
            for line in move.invoice_line_ids:
                if line.product_id.concept_id:
                    line.concept_id = line.product_id.concept_id
            if move.state == "posted" and not move.islr_wh_doc_id and move.invoice_line_ids.filtered(lambda line: line.concept_id.withholdable):
                islr_wh_doc = move._create_islr_wh_doc()
                if islr_wh_doc:
                    move.islr_wh_doc_id = islr_wh_doc.id

    def _create_islr_wh_doc(self):
        """Crea el documento de retención de ISLR para esta factura, si el proveedor/cliente es agente de retención."""
        self.ensure_one()
        rp_obj = self.env["res.partner"]
        wh_doc_obj = self.env["account.wh.islr.doc"]

        if self.move_type not in ("out_invoice", "in_invoice", "out_refund", "in_refund"):
            return False
        if not rp_obj._find_accounting_partner(self.company_id.partner_id).islr_withholding_agent:
            return False

        wh_doc = wh_doc_obj.with_context(default_type=self.move_type)
        wh_ret_code = wh_doc.retencion_seq_get()
        if not wh_ret_code:
            raise UserError("Acción inválida: no se ha encontrado la secuencia para el número de comprobante de ISLR.")

        acc_partner = rp_obj._find_accounting_partner(self.partner_id)
        journal = wh_doc._get_journal(self.partner_id)
        if self.move_type in ("out_invoice", "out_refund"):
            account_id = acc_partner.property_account_receivable_id.id
        else:
            account_id = acc_partner.property_account_payable_id.id

        values = {
            "name": wh_ret_code,
            "partner_id": acc_partner.id,
            "account_id": account_id,
            "type": self.move_type,
            "journal_id": journal.id,
            "date_uid": self.date,
            "company_id": self.company_id.id,
            "date_ret": self.date,
        }
        if self.company_id.propagate_invoice_date_to_income_withholding:
            values["date_uid"] = self.invoice_date

        islr_wh_doc = wh_doc_obj.create(values)
        self.env["account.wh.islr.doc.invoices"].create({"invoice_id": self.id, "islr_wh_doc_id": islr_wh_doc.id})
        wh_doc_obj.compute_amount_wh(islr_wh_doc)

        if self.company_id.automatic_income_wh:
            islr_wh_doc.automatic_income_wh = True
        return islr_wh_doc

    def _get_move_lines2(self, to_wh, pay_journal_id, writeoff_acc_id, writeoff_journal_id, date, name):
        """Genera las líneas del asiento contable de retención de ISLR (una por concepto retenido)."""
        rp_obj = self.env["res.partner"]
        self.ensure_one()
        acc_partner = rp_obj._find_accounting_partner(self.partner_id)
        direction = {"out_invoice": -1, "in_invoice": 1, "out_refund": 1, "in_refund": -1}[self.move_type]

        lines = []
        for iwdl in to_wh:
            account = iwdl.islr_wh_doc_id.journal_id.default_islr_account
            if not account:
                raise UserError("Falta una cuenta en impuestos! El diario [%s] tiene una cuenta faltante." % iwdl.islr_wh_doc_id.journal_id.name)
            lines.append(
                (
                    0,
                    0,
                    {
                        "debit": direction * iwdl.amount if direction * iwdl.amount < 0 else 0,
                        "credit": direction * iwdl.amount if direction * iwdl.amount > 0 else 0,
                        "account_id": account.id,
                        "partner_id": acc_partner.id,
                        "ref": self.name,
                        "date": date,
                        "currency_id": self.company_id.currency_id.id,
                        "name": "%s - ISLR: %s" % (name.strip(), iwdl.islr_wh_doc_id.name.strip()),
                    },
                )
            )
        return lines

    def check_document_date(self):
        """Verifica que la factura publicada tenga fecha de documento."""
        for move in self:
            if move.move_type in ("in_invoice", "in_refund", "out_invoice", "out_refund") and move.state == "posted" and not move.date:
                raise UserError("La fecha del documento no puede estar vacía cuando la factura se encuentra publicada.")
        return True

    def check_invoice_dates(self):
        """Verifica que la fecha del documento sea menor o igual a la fecha de la factura."""
        for move in self:
            if move.move_type in ("in_invoice", "in_refund", "out_invoice", "out_refund") and move.date and not move.invoice_date <= move.date:
                raise UserError("La fecha del documento debe ser menor o igual a la fecha de la factura.")
        return True

    @api.depends("wh_iva_id.wh_lines")
    def _compute_wh_iva_id(self):
        for move in self:
            line = self.env["account.wh.iva.line"].search([("invoice_id", "=", move.id)], limit=1)
            move.wh_iva_id = line.retention_id.id if line else False

    def already_posted_iva(self):
        """Aplica la retención de IVA a facturas que ya estaban publicadas (por ejemplo, tras una reversión)."""
        if not self._withholdable_tax():
            return
        if self.company_id.partner_id.wh_iva_agent and self.partner_id.wh_iva_agent and self.state == "posted":
            self.check_document_date()
            self.check_invoice_dates()
            if self.check_wh_apply():
                self.check_withholdable()
                self.action_wh_iva_supervisor()
                self.action_wh_iva_create()

    def wh_iva_line_create(self):
        """Crea la línea de retención de IVA para esta factura."""
        partner_obj = self.env["res.partner"]
        for move in self:
            wh_iva_rate = (
                partner_obj._find_accounting_partner(move.partner_id).wh_iva_rate
                if move.move_type in ("in_invoice", "in_refund", "out_refund", "out_invoice")
                else partner_obj._find_accounting_partner(move.company_id.partner_id).wh_iva_rate
            )
            if move.debit_origin_id and move.move_type == "out_invoice":
                type_invoice = "out_debit"
            elif move.move_type == "in_invoice" and move.debit_origin_id:
                type_invoice = "in_debit"
            else:
                type_invoice = move.move_type
            values = {
                "name": "IVA WH - ORIGIN %s" % move.name,
                "invoice_id": move.id,
                "wh_iva_rate": wh_iva_rate,
                "type": type_invoice,
            }
            return self.env["account.wh.iva.line"].create(values)

    def action_wh_iva_supervisor(self):
        """Verifica que la factura tenga un monto total válido."""
        for move in self:
            if move.amount_total == 0.0:
                raise UserError(
                    "Esta factura tiene un monto total %s %s, verifique el precio de los productos" % (move.amount_total, move.currency_id.symbol)
                )
        return True

    def get_fortnight_wh_id(self):
        """Retorna el id del comprobante de retención en borrador correspondiente, si existe."""
        partner_obj = self.env["res.partner"]
        for move in self:
            acc_partner = partner_obj._find_accounting_partner(move.partner_id)
            move_type = move.move_type in ("in_refund", "out_refund")
            wh_iva = self.env["account.wh.iva"].search(
                ["&", ("state", "=", "draft"), ("type", "=", move_type), "|", ("partner_id", "=", acc_partner.id), ("partner_id", "child_of", acc_partner.id)],
                limit=1,
            )
            return wh_iva.id if wh_iva else False
        return False

    def action_wh_iva_create(self):
        """Crea (o agrega a) el comprobante de retención de IVA correspondiente a esta factura."""
        for move in self:
            if move.wh_iva_id:
                if move.wh_iva_id.state != "draft":
                    raise UserError(
                        "Ya tiene un documento de retención asociado a su factura, y no está en estado cancelado."
                    )
                continue

            line = move.wh_iva_line_create()
            fortnight_wh_id = move.get_fortnight_wh_id()
            if fortnight_wh_id:
                wh_iva = self.env["account.wh.iva"].browse(fortnight_wh_id)
                wh_iva.write({"wh_lines": [(4, line.id)]})
            else:
                partner_obj = self.env["res.partner"]
                acc_partner = partner_obj._find_accounting_partner(move.partner_id)
                if move.move_type in ("out_invoice", "out_refund"):
                    acc_id = acc_partner.property_account_receivable_id.id
                    if move.debit_origin_id and move.move_type == "out_invoice":
                        type_invoice, journal = "out_debit", acc_partner.purchase_sales_id.id
                    else:
                        type_invoice, journal = move.move_type, acc_partner.purchase_sales_id.id
                    values = {
                        "type": type_invoice,
                        "account_id": acc_id,
                        "partner_id": acc_partner.id,
                        "journal_id": journal,
                        "date_ret": move.date,
                        "period_id": move.date,
                        "date": move.date,
                    }
                else:
                    acc_id = acc_partner.property_account_payable_id.id
                    if not acc_id:
                        raise UserError("Debe configurar el socio con las cuentas de retención!")
                    if move.move_type == "in_invoice" and move.debit_origin_id:
                        type_invoice, journal = "in_debit", acc_partner.purchase_journal_id.id
                    else:
                        type_invoice, journal = move.move_type, acc_partner.purchase_journal_id.id
                    values = {
                        "type": type_invoice,
                        "account_id": acc_id,
                        "journal_id": journal,
                        "partner_id": acc_partner.id,
                        "date_ret": move.date,
                        "period_id": move.date,
                        "date": move.date,
                    }
                wh_iva = self.env["account.wh.iva"].create(values)
                wh_iva.write({"wh_lines": [(4, line.id)]})
                move.write({"wh_iva_id": wh_iva.id})
                wh_iva.compute_amount_wh()
        return True

    def validate_wh_iva_done(self):
        """Verifica que la retención de IVA de la factura de reembolso esté validada."""
        for move in self:
            if move.move_type in ("out_invoice", "out_refund") and not move.wh_iva_id:
                continue
            if move.wh_iva_id and move.wh_iva_id.state != "posted":
                raise UserError('La retención de IVA "%s" no está validada!' % move.wh_iva_id.code)
        return True

    def button_generate_wh_doc(self):
        partner_obj = self.env["res.partner"]
        res = {}
        for move in self:
            res = {
                "name": "Retención de IVA cliente",
                "type": "ir.actions.act_window",
                "res_model": "account.wh.iva",
                "view_mode": "form",
                "target": "current",
                "domain": "[('type', '=', '%s')]" % move.move_type,
                "context": {
                    "invoice_id": move.id,
                    "type": move.move_type,
                    "default_partner_id": partner_obj._find_accounting_partner(move.partner_id).id,
                    "default_name": move.name,
                    "date_ret": move.invoice_date,
                    "date": move.date,
                },
            }
        return res

    def _withholdable_tax(self):
        """Verifica si la factura tiene impuestos de tipo IVA a retener."""
        return any(tax.type_tax == "iva" for line in self.line_ids for tax in line.tax_ids)

    def _withholding_partner(self):
        """Verifica si la propia compañía es agente de retención de IVA."""
        for move in self:
            if move.move_type in ("in_invoice", "in_refund", "out_invoice", "out_refund") and self.env[
                "res.partner"
            ]._find_accounting_partner(move.company_id.partner_id).wh_iva_agent:
                return True
        return False

    def check_withholdable(self):
        """Retorna True si la factura es de compra o venta (no aplica a nota de crédito)."""
        for move in self:
            if move.move_type in ("in_invoice", "out_invoice"):
                return True
        return False

    def check_wh_apply(self):
        """Determina si corresponde aplicar la retención a esta factura."""
        result = []
        for move in self:
            if move.vat_apply or move.sin_cred:
                return False
            result.append(move._withholdable_tax())
            result.append(move._withholding_partner())
        return all(result)

    def _get_move_lines1(self, to_wh, journal_id, writeoff_account_id, writeoff_journal_id, date, name):
        """Genera las líneas del asiento contable de retención de IVA."""
        lines = []
        for move in self:
            acc_partner = self.env["res.partner"]._find_accounting_partner(move.partner_id)
            direction = {"out_invoice": -1, "in_invoice": 1, "out_refund": 1, "in_refund": -1}[move.move_type]
            amount = sum(tax.amount_ret for tax in to_wh)
            account = to_wh[:1].wh_vat_line_id.retention_id.journal_id.default_iva_account.id if to_wh else False
            if to_wh and not account:
                raise UserError("Falta una cuenta en impuestos! El impuesto [%s] tiene una cuenta faltante." % to_wh[0].name)
            lines.append(
                (
                    0,
                    0,
                    {
                        "debit": direction * amount if direction * amount < 0 else 0,
                        "credit": direction * amount if direction * amount > 0 else 0,
                        "account_id": account,
                        "partner_id": acc_partner.id,
                        "ref": move.name,
                        "date": date,
                        "name": name,
                        "amount_residual": direction * amount,
                        "currency_id": move.company_id.currency_id.id,
                    },
                )
            )
        return lines

    def ret_and_reconcile(self, pay_amount, pay_account_id, pay_journal_id, writeoff_acc_id, writeoff_journal_id, date, name, to_wh, type_retencion):
        """Genera el asiento de retención y lo concilia con la factura."""
        self.ensure_one()
        types = {"out_invoice": -1, "in_invoice": 1, "out_refund": 1, "in_refund": -1}
        direction = types[self.move_type]
        line1 = {
            "debit": direction * pay_amount if direction * pay_amount > 0 else 0,
            "credit": -direction * pay_amount if direction * pay_amount < 0 else 0,
            "account_id": pay_account_id.id,
            "partner_id": self.env["res.partner"]._find_accounting_partner(self.partner_id).id,
            "ref": self.name,
            "date": date,
            "currency_id": self.company_id.currency_id.id,
            "name": name,
        }
        lines = [(0, 0, line1)]

        if type_retencion == "wh_iva":
            line2 = self._get_move_lines1(to_wh, pay_journal_id, writeoff_acc_id, writeoff_journal_id, date, name)
        elif type_retencion == "wh_islr":
            line2 = self._get_move_lines2(to_wh, pay_journal_id, writeoff_acc_id, writeoff_journal_id, date, name)
        else:
            line2 = []

        if not line2:
            raise UserError("No se crearon movimientos contables. Verifique si hay impuestos / conceptos para retener en las facturas.")

        for _op, _id, vals in line2:
            if vals["debit"] < 0:
                vals["debit"] *= direction
            if vals["credit"] < 0:
                vals["credit"] *= direction
        lines += line2

        move = self.env["account.move"].create(
            {"ref": "%sde %s" % (name, self.name), "line_ids": lines, "journal_id": pay_journal_id, "date": date, "move_type": "entry"}
        )
        move.action_post()
        to_reconcile = self.line_ids.filtered_domain([("account_id", "=", pay_account_id.id), ("reconciled", "=", False)])
        payment_lines = move.line_ids.filtered_domain([("account_id", "=", pay_account_id.id), ("reconciled", "=", False)])
        (payment_lines + to_reconcile).reconcile()
        return move
