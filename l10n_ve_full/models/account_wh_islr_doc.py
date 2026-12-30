import time

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .account_wh_iva import CUSTOMER_TYPES, SUPPLIER_TYPES


class AccountWhIslrDoc(models.Model):
    _name = "account.wh.islr.doc"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_ret desc, number desc"
    _description = "Documento de Retención de ISLR"
    _check_company_auto = True

    @api.depends("number", "state", "name", "invoice_number")
    def _compute_display_name(self):
        for doc in self:
            if doc.number and doc.state == "done":
                doc.display_name = "%s (%s)" % (doc.number, doc.invoice_number or doc.name)
            else:
                doc.display_name = doc.name

    @api.model
    def _get_type(self):
        return self.env.context.get("default_type", "in_invoice")

    @api.model
    def _get_journal(self, partner=None):
        """Devuelve el diario de retención de ISLR configurado en el socio; si el socio no tiene uno
        propio, usa el de la compañía como diario por defecto."""
        move_type = self.env.context.get("default_type")
        company_partner = self.env.company.partner_id
        filtro = partner or company_partner
        if move_type in ("out_invoice", "out_refund"):
            journal = filtro.sale_islr_journal_id or company_partner.sale_islr_journal_id
        else:
            journal = filtro.purchase_islr_journal_id or company_partner.purchase_islr_journal_id
        if not journal and move_type:
            raise UserError(
                "Configuración incompleta. No se encuentra un diario para ejecutar la retención de ISLR "
                "automáticamente; cree uno en Contactos > Contabilidad > Diario de retención ISLR."
            )
        return journal

    desc = fields.Char(string="Descripción")
    name = fields.Char(string="Referencia interna", required=True, default="/", copy=False)
    number = fields.Char(string="Número de Comprobante", copy=False, tracking=True)
    invoice_number = fields.Char(
        string="N° de Factura", compute="_compute_invoice_number", store=True,
        help="Números de las facturas objeto de la retención",
    )
    number_comprobante = fields.Char(string="Número de Comprobante de Retención", tracking=True)
    type = fields.Selection(
        [
            ("out_invoice", "Factura de Cliente"),
            ("in_invoice", "Factura de Proveedor"),
            ("in_refund", "Nota de Crédito de Proveedor"),
            ("out_refund", "Nota de Crédito de Cliente"),
        ],
        string="Tipo",
        readonly=True,
        default=_get_type,
        tracking=True,
    )
    state = fields.Selection(
        [("draft", "Borrador"), ("confirmed", "Confirmado"), ("done", "Realizado"), ("cancel", "Cancelado")],
        string="Estado",
        readonly=True,
        default="draft",
        tracking=True,
    )
    date_ret = fields.Date(string="Fecha Contable", readonly=True)
    date_uid = fields.Date(string="Fecha de Retención", readonly=True)
    account_id = fields.Many2one("account.account", string="Cuenta", readonly=True)
    partner_id = fields.Many2one("res.partner", string="Empresa", required=True, readonly=True)
    currency_id = fields.Many2one(
        "res.currency", string="Moneda", required=True, readonly=True, default=lambda self: self.env.company.currency_id.id
    )
    journal_id = fields.Many2one("account.journal", string="Diario", required=True, readonly=True, default=_get_journal)
    company_id = fields.Many2one("res.company", string="Compañía", required=True, readonly=True, default=lambda self: self.env.company)
    amount_total_ret = fields.Float(string="Monto Total Retenido", compute="_compute_amount_total", store=True)
    concept_ids = fields.One2many("account.wh.islr.doc.line", "islr_wh_doc_id", string="Conceptos de Retención", readonly=True)
    invoice_ids = fields.One2many("account.wh.islr.doc.invoices", "islr_wh_doc_id", string="Facturas Retenidas", readonly=True)
    move_ids = fields.One2many("account.move", "islr_wh_doc_id", string="Facturas")
    user_id = fields.Many2one("res.users", string="Responsable", default=lambda self: self.env.user)
    automatic_income_wh = fields.Boolean(string="Retención Automática de Ingresos")

    def _invoice_numbers(self):
        """Números de las facturas retenidas: el del proveedor en compras, el nuestro en ventas."""
        self.ensure_one()
        numbers = []
        for invoice in self.invoice_ids.invoice_id:
            number = invoice.is_purchase_document() and invoice.supplier_invoice_number or invoice.name
            if number and number != "/" and number not in numbers:
                numbers.append(number)
        return numbers

    @api.depends("invoice_ids.invoice_id.name", "invoice_ids.invoice_id.supplier_invoice_number",
                 "invoice_ids.invoice_id.move_type")
    def _compute_invoice_number(self):
        for doc in self:
            numbers = ", ".join(doc._invoice_numbers())
            # al cancelar se quitan las facturas: el comprobante cancelado conserva su número
            doc.invoice_number = numbers or (doc.state == "cancel" and doc.invoice_number)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                doc_type = vals.get("type") or self._get_type()
                vals["name"] = self.with_context(default_type=doc_type).retencion_seq_get() or "/"
        return super().create(vals_list)

    @api.depends("concept_ids.amount")
    def _compute_amount_total(self):
        for doc in self:
            doc.amount_total_ret = sum(doc.concept_ids.mapped("amount"))

    @api.constrains("partner_id", "type")
    def _check_partner(self):
        rp_obj = self.env["res.partner"]
        for doc in self:
            if doc.type in ("out_invoice", "out_refund"):
                agent = rp_obj._find_accounting_partner(doc.partner_id).islr_withholding_agent
            else:
                agent = rp_obj._find_accounting_partner(doc.company_id.partner_id).islr_withholding_agent
            if not agent:
                raise UserError("El socio debe ser un agente de retención de ISLR.")

    def retencion_seq_get(self):
        """Referencia interna del documento: clientes y proveedores usan secuencias distintas."""
        code = "account.wh.islr.doc.out_invoice" if self._get_type() in CUSTOMER_TYPES else "account.wh.islr.doc"
        return self.env["ir.sequence"].next_by_code(code)

    @api.model
    def compute_amount_wh(self, doc):
        """Recalcula el monto retenido de cada factura asociada a este documento."""
        for invoice_doc in doc.invoice_ids:
            invoice_doc.load_taxes()
            self.env["account.wh.islr.doc.invoices"].get_amount_all(invoice_doc)
        return True

    def action_done(self):
        """Asigna el número del comprobante, genera el asiento contable, y marca el documento como Realizado."""
        for doc in self:
            if doc.type in CUSTOMER_TYPES:
                number = self.env["account.wh.iva"]._validate_customer_number(doc.number)
                if number != doc.number:
                    doc.number = number
            doc.action_number()
            doc.action_move_create()
            doc.write({"state": "done"})
            doc.invoice_ids.invoice_id.write({"status": "pro"})
        return True

    def action_cancel_process(self):
        """Elimina las líneas de retención y de XML, y revierte el estado de las facturas."""
        for doc in self:
            xml_lines = self.env["account.wh.islr.xml.line"].search([("islr_wh_doc_line_id", "in", doc.concept_ids.ids)])
            xml_lines.unlink()
            doc.concept_ids.unlink()
            doc.invoice_ids.unlink()
            doc.move_ids.write({"status": "no_pro", "islr_wh_doc_id": False})
            doc.move_ids.invoice_line_ids.write({"apply_wh": False})
        return True

    @api.onchange("partner_id")
    def onchange_partner_id(self):
        """Al cambiar el socio, limpia las facturas/líneas de retención cargadas y recarga las facturas pendientes."""
        self.invoice_ids = [(5, 0, 0)]
        self.concept_ids = [(5, 0, 0)]
        if not self.partner_id:
            return
        rp_obj = self.env["res.partner"]
        acc_part_id = rp_obj._find_accounting_partner(self.partner_id)
        domain = [("state", "=", "posted"), ("islr_wh_doc_id", "=", False)]
        if self.type in ("out_invoice", "out_refund"):
            self.account_id = acc_part_id.property_account_receivable_id.id
            domain += [("move_type", "in", ("out_invoice", "out_refund")), ("partner_id", "child_of", acc_part_id.id)]
        else:
            self.account_id = acc_part_id.property_account_payable_id.id
            domain += [("move_type", "in", ("in_invoice", "in_refund")), ("partner_id", "child_of", acc_part_id.id)]
        invoices = self.env["account.move"].search(domain)
        withholdable = invoices.filtered(lambda inv: self.env["account.wh.islr.doc.invoices"]._get_concepts(inv))
        self.invoice_ids = [(0, 0, {"invoice_id": inv.id}) for inv in withholdable]

    def action_confirm(self):
        """Un solo paso: confirma y realiza la retención (número, asiento contable y conciliación)."""
        for doc in self:
            doc.write({"automatic_income_wh": doc.company_id.automatic_income_wh})
        return self.action_done()

    def _supplier_number(self):
        """Número del comprobante de un proveedor: un solo correlativo, con el año y el mes de la fecha
        contable. Si el documento o su factura ya tuvieron número (se canceló y se rehace) se reutiliza,
        salvo que otro vigente lo esté usando."""
        self.ensure_one()
        for number in [self.number] + self.invoice_ids.invoice_id.mapped("islr_number_asignado"):
            if number and not self.sudo().search_count(
                    [("id", "!=", self.id), ("number", "=", number),
                     ("type", "in", SUPPLIER_TYPES), ("state", "!=", "cancel")]):
                return number
        date = fields.Date.to_string(self.date_ret or self.date_uid or fields.Date.context_today(self))
        return self.env["ir.sequence"].with_company(self.company_id).with_context(
            ir_sequence_date=date).next_by_code("account.wh.islr.doc.in_invoice", sequence_date=date)

    def action_number(self):
        """Asigna el número de comprobante a las retenciones de proveedor."""
        for doc in self:
            if doc.type in SUPPLIER_TYPES:
                number = doc._supplier_number()
                if not number:
                    raise UserError("Falta configuración: sin secuencia configurada para la retención de ISLR de proveedores.")
                doc.write({"number": number})
                doc.invoice_ids.invoice_id.write({"islr_number_asignado": number})
        return True

    def action_cancel(self):
        for doc in self:
            doc.cancel_move()
            doc.action_cancel_process()
            doc.write({"state": "cancel", "automatic_income_wh": False})
        return True

    def cancel_move(self):
        for doc in self:
            if doc.state == "done":
                for move in doc.invoice_ids.move_id:
                    move.button_draft()
                    move.button_cancel()
            doc.write({"state": "cancel"})
        return True

    def action_cancel_draft(self):
        self.write({"state": "draft"})
        return True

    def action_move_create(self):
        """Genera el asiento contable de la retención y lo concilia con la(s) factura(s)."""
        for doc in self:
            if not doc.date_uid:
                doc.date_uid = fields.Date.context_today(doc)
            if doc.type in ("in_invoice", "in_refund"):
                if not doc.date_ret:
                    doc.date_ret = doc.date_uid
            elif not doc.date_ret:
                doc.date_ret = fields.Date.context_today(doc)

            for line in doc.invoice_ids:
                if doc.type in ("in_invoice", "in_refund"):
                    name = "COMP. RET. ISLR %s Doc. %s" % (doc.name, line.invoice_id.supplier_invoice_number or "")
                else:
                    name = "COMP. RET. ISLR %s Doc. %s" % (doc.name, line.invoice_id.display_name or "")
                ret_move = line.invoice_id.ret_and_reconcile(
                    sum(line.iwdl_ids.mapped("amount")), doc.account_id, doc.journal_id.id, False, False, doc.date_ret, name, line.iwdl_ids, "wh_islr"
                )
                line.write({"move_id": ret_move.id})

            for line in doc.concept_ids:
                line.xml_ids.write({"date_ret": doc.date_ret})

            if not doc.invoice_ids:
                raise UserError("Advertencia: recuerde seleccionar las facturas a retener.")
        return True

    def unlink(self):
        for doc in self:
            if doc.state != "cancel":
                raise UserError("Procedimiento inválido: el documento de retención debe estar en estado Cancelado para poder eliminarse.")
        return super().unlink()

    def _dummy_cancel_check(self):
        """Punto de extensión para agregar validaciones adicionales antes de cancelar."""
        return True

    def _check_xml_wh_lines(self):
        for doc in self:
            xml_docs = (doc.invoice_ids.islr_xml_id.islr_xml_wh_doc).filtered(lambda x: x.state != "draft")
            if xml_docs:
                note = "El siguiente XML de ISLR debe estar en Borrador antes de cancelar este documento:\n\n"
                note += "\n".join(xml_docs.mapped("name"))
                raise UserError(note)
        return True

    def cancel_check(self):
        return bool(self._check_xml_wh_lines() and self._dummy_cancel_check())
