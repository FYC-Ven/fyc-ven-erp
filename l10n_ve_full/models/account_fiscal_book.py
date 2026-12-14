import base64
import io
from datetime import date, datetime, timedelta

import xlsxwriter

from odoo import api, fields, models
from odoo.exceptions import UserError

ARTICLE_NUMBERS = {"purchase": [("75", "Artículo 75")], "sale": [("76", "Artículo 76")]}
SALE_MOVE_TYPES = ("out_invoice", "out_refund", "out_debit")
PURCHASE_MOVE_TYPES = ("in_invoice", "in_refund", "in_debit")

# Columnas del detalle exportado (Excel y PDF, Etapa 5.5): (campo en account.fiscal.book.line,
# título de columna, tipo de dato para darle formato). Fuente única para ambos formatos de
# exportación, a diferencia del original que duplicaba esta lista 4 veces (Excel/PDF x compra/venta).
EXPORT_COLUMNS = [
    ("rank", "Línea", "int"),
    ("emission_date", "Fecha Emisión", "date"),
    ("accounting_date", "Fecha Contable", "date"),
    ("doc_type", "Tipo Doc.", "char"),
    ("void_form", "Forma", "char"),
    ("type", "Tipo Transacción", "char"),
    ("partner_name", "Nombre / Razón Social", "char"),
    ("partner_vat", "N° RIF", "char"),
    ("invoice_number", "N° Factura", "char"),
    ("ctrl_number", "N° Control", "char"),
    ("numero_debit_credit", "N° Nota Débito/Crédito", "char"),
    ("affected_invoice", "Documento Afectado", "char"),
    ("affected_invoice_date", "Fecha Doc. Afectado", "date"),
    ("vat_exempt", "Exento", "amount"),
    ("vat_sdcf", "SDCF", "amount"),
    ("vat_general_base", "Base General", "amount"),
    ("vat_general_tax", "IVA General", "amount"),
    ("vat_reduced_base", "Base Reducido", "amount"),
    ("vat_reduced_tax", "IVA Reducido", "amount"),
    ("vat_additional_base", "Base Adicional", "amount"),
    ("vat_additional_tax", "IVA Adicional", "amount"),
    ("wh_number", "N° Comprobante Retención", "char"),
    ("wh_rate", "% Retención", "amount"),
    ("get_wh_vat", "IVA Retenido", "amount"),
    ("total_with_iva", "Total con IVA", "amount"),
]


class AccountFiscalBook(models.Model):
    """Libro fiscal de Compras o Ventas exigido por el SENIAT (Reglamento de la Ley de IVA).

    Esta es la base del modelo (Etapa 5.1): campos estructurales y utilidades de período. La
    lógica que realmente arma el libro a partir de facturas y retenciones de IVA (Etapas 5.2 a
    5.4) escribe sobre estos mismos campos.
    """

    _name = "account.fiscal.book"
    _description = "Libro Fiscal de Compra o Venta"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _check_company_auto = True

    TYPES = [("sale", "Libro de Venta"), ("purchase", "Libro de Compra")]
    STATES = [("draft", "Preparándose"), ("confirmed", "Aprobado por el Responsable"), ("done", "Enviado al SENIAT"), ("cancel", "Cancelado")]
    TIME_PERIODS = [
        ("this_month", "Este mes"),
        ("this_quarter", "Este trimestre"),
        ("this_year", "Este año fiscal"),
        ("last_month", "Último mes"),
        ("last_quarter", "Último trimestre"),
        ("custom", "Personalizado"),
    ]

    @api.model
    def _default_type(self):
        return self.env.context.get("type", "purchase")

    def _selection_article_number(self):
        return ARTICLE_NUMBERS.get(self.env.context.get("type", "purchase"), ARTICLE_NUMBERS["purchase"])

    def _default_article_number(self):
        return ARTICLE_NUMBERS.get(self.env.context.get("type", "purchase"), ARTICLE_NUMBERS["purchase"])[0][0]

    name = fields.Char(string="Descripción", required=True)
    company_id = fields.Many2one("res.company", string="Compañía", required=True, readonly=True, default=lambda self: self.env.company)
    type = fields.Selection(TYPES, string="Tipo de Libro", required=True, default=_default_type, help="Libro de Venta para clientes, Libro de Compra para proveedores.")
    article_number = fields.Selection(
        _selection_article_number,
        string="Número de Artículo",
        required=True,
        default=_default_article_number,
        help="Artículo del Reglamento de la Ley de IVA que describe el tipo de libro: "
        "Art. 75 (Libro de Compra) o Art. 76 (Libro de Venta, detalle individual por operación).",
    )
    state = fields.Selection(STATES, string="Estado", required=True, readonly=True, default="draft", tracking=True)
    time_period = fields.Selection(TIME_PERIODS, string="Período", default="this_month", required=True)
    period_start = fields.Date(string="Período Inicio", required=True)
    period_end = fields.Date(string="Período Fin", required=True)
    note = fields.Text(string="Nota")

    base_amount = fields.Float(string="Base Imponible")
    tax_amount = fields.Float(string="Cantidad Gravada")

    fbl_ids = fields.One2many("account.fiscal.book.line", "fb_id", string="Líneas del Libro")
    ntp_fbl_ids = fields.One2many(
        "account.fiscal.book.line", "ntp_fb_id", string="Líneas de Detalle No Contribuyente", help="Solo aplica al libro de ventas."
    )
    fbt_ids = fields.One2many("account.fiscal.book.taxes", "fb_id", string="Líneas de Impuestos")
    fbts_ids = fields.One2many("account.fiscal.book.taxes.summary", "fb_id", string="Resumen de Impuestos")
    invoice_ids = fields.One2many("account.move", "fb_id", string="Facturas")
    issue_invoice_ids = fields.One2many("account.move", "issue_fb_id", string="Facturas Pendientes por Emitir")
    iwdl_ids = fields.One2many("account.wh.iva.line", "fb_id", string="Retenciones de IVA")

    # Campos de totalización por tipo de operación: para el libro de compras (imex=importado,
    # do=nacional) o de ventas (imex=exportado, do=nacional contribuyente "tp", ntp=no
    # contribuyente). No son campos calculados: los llena la Etapa 5.4 al armar el libro.
    imex_vat_base_sum = fields.Float(string="Monto Imponible Importación/Exportación")
    imex_exempt_vat_sum = fields.Float(string="Exento Importación/Exportación")
    imex_sdcf_vat_sum = fields.Float(string="SDCF Importación/Exportación")
    imex_general_vat_base_sum = fields.Float(string="Base IVA General Importación/Exportación")
    imex_general_vat_tax_sum = fields.Float(string="IVA General Importación/Exportación")
    imex_additional_vat_base_sum = fields.Float(string="Base IVA Adicional Importación/Exportación")
    imex_additional_vat_tax_sum = fields.Float(string="IVA Adicional Importación/Exportación")
    imex_reduced_vat_base_sum = fields.Float(string="Base IVA Reducido Importación/Exportación")
    imex_reduced_vat_tax_sum = fields.Float(string="IVA Reducido Importación/Exportación")

    do_vat_base_sum = fields.Float(string="Monto Imponible Nacional")
    do_exempt_vat_sum = fields.Float(string="Exento Nacional")
    do_sdcf_vat_sum = fields.Float(string="SDCF Nacional")
    do_general_vat_base_sum = fields.Float(string="Base IVA General Nacional")
    do_general_vat_tax_sum = fields.Float(string="IVA General Nacional")
    do_additional_vat_base_sum = fields.Float(string="Base IVA Adicional Nacional")
    do_additional_vat_tax_sum = fields.Float(string="IVA Adicional Nacional")
    do_reduced_vat_base_sum = fields.Float(string="Base IVA Reducido Nacional")
    do_reduced_vat_tax_sum = fields.Float(string="IVA Reducido Nacional")
    do_sdcf_and_exempt_sum = fields.Float(string="SDCF + Exento Nacional")
    do_adjustment_vat_tax_sum = fields.Float(string="Ajuste de IVA")

    tp_vat_base_sum = fields.Float(string="Monto Imponible Contribuyente")
    tp_exempt_vat_sum = fields.Float(string="Exento Contribuyente")
    tp_sdcf_vat_sum = fields.Float(string="SDCF Contribuyente")
    tp_general_vat_base_sum = fields.Float(string="Base IVA General Contribuyente")
    tp_general_vat_tax_sum = fields.Float(string="IVA General Contribuyente")
    tp_additional_vat_base_sum = fields.Float(string="Base IVA Adicional Contribuyente")
    tp_additional_vat_tax_sum = fields.Float(string="IVA Adicional Contribuyente")
    tp_reduced_vat_base_sum = fields.Float(string="Base IVA Reducido Contribuyente")
    tp_reduced_vat_tax_sum = fields.Float(string="IVA Reducido Contribuyente")

    ntp_vat_base_sum = fields.Float(string="Monto Imponible No Contribuyente")
    ntp_exempt_vat_sum = fields.Float(string="Exento No Contribuyente")
    ntp_sdcf_vat_sum = fields.Float(string="SDCF No Contribuyente")
    ntp_general_vat_base_sum = fields.Float(string="Base IVA General No Contribuyente")
    ntp_general_vat_tax_sum = fields.Float(string="IVA General No Contribuyente")
    ntp_additional_vat_base_sum = fields.Float(string="Base IVA Adicional No Contribuyente")
    ntp_additional_vat_tax_sum = fields.Float(string="IVA Adicional No Contribuyente")
    ntp_reduced_vat_base_sum = fields.Float(string="Base IVA Reducido No Contribuyente")
    ntp_reduced_vat_tax_sum = fields.Float(string="IVA Reducido No Contribuyente")

    partner_addr = fields.Char(string="Dirección Fiscal", compute="_compute_partner_addr")
    month_year = fields.Char(string="Mes y Año", compute="_compute_month_year")

    _period_type_company_uniq = models.Constraint(
        "unique (type, company_id, period_start, period_end)",
        "Ya existe un libro de este tipo para ese período en esta compañía.",
    )

    @api.depends("company_id")
    def _compute_partner_addr(self):
        for book in self:
            partner = self.env["res.partner"]._find_accounting_partner(book.company_id.partner_id)
            if not partner:
                book.partner_addr = "NO HAY DIRECCIÓN FISCAL DEFINIDA"
                continue
            parts = [partner.street, partner.street2, partner.zip, partner.city, partner.country_id.name]
            address = " ".join(p for p in parts if p)
            book.partner_addr = "%s, TELF.: %s" % (address, partner.phone or "") if address else "NO HAY DIRECCIÓN FISCAL DEFINIDA"

    @api.depends("period_start")
    def _compute_month_year(self):
        months = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
        for book in self:
            if not book.period_start:
                book.month_year = ""
                continue
            book.month_year = "Correspondiente al Mes de %s del año %s" % (months[book.period_start.month - 1], book.period_start.year)

    @api.onchange("time_period")
    def _onchange_time_period(self):
        if self.time_period != "custom":
            self.get_time_period(self.time_period)

    @api.onchange("article_number", "period_start", "period_end")
    def _onchange_field_clear_book(self):
        """Cambiar el artículo o el período invalida cualquier línea ya armada."""
        if self.fbl_ids or self.fbt_ids or self.fbts_ids:
            self.clear_book()

    def get_time_period(self, period_type):
        """Calcula (y para el libro actual, también guarda en period_start/period_end) el rango
        de fechas correspondiente a un período predefinido."""
        self.ensure_one()
        if not period_type:
            raise UserError("Debe seleccionar un período para el libro fiscal.")
        today = fields.Date.context_today(self)
        if period_type == "custom":
            dt_from, dt_to = self.period_start, self.period_end
        elif period_type == "this_month":
            dt_from = today.replace(day=1)
            dt_to = (dt_from + timedelta(days=31)).replace(day=1) - timedelta(days=1)
        elif period_type == "this_quarter":
            quarter = (today.month - 1) // 3 + 1
            dt_to = (today.replace(month=quarter * 3, day=1) + timedelta(days=31)).replace(day=1) - timedelta(days=1)
            dt_from = dt_to.replace(day=1, month=dt_to.month - 2)
        elif period_type == "this_year":
            fiscalyear_dates = self.company_id.compute_fiscalyear_dates(fields.Datetime.context_timestamp(self, fields.Datetime.now()))
            dt_from, dt_to = fiscalyear_dates["date_from"], fiscalyear_dates["date_to"]
        elif period_type == "last_month":
            dt_to = today.replace(day=1) - timedelta(days=1)
            dt_from = dt_to.replace(day=1)
        elif period_type == "last_quarter":
            quarter = (today.month - 1) // 3 + 1
            quarter, year = (quarter - 1, today.year) if quarter > 1 else (4, today.year - 1)
            dt_to = (today.replace(month=quarter * 3, day=1, year=year) + timedelta(days=31)).replace(day=1) - timedelta(days=1)
            dt_from = dt_to.replace(day=1, month=dt_to.month - 2)
        else:
            raise UserError("Período no reconocido: %s" % period_type)

        self.period_start, self.period_end = dt_from, dt_to
        return {"dt_from": dt_from, "dt_to": dt_to}

    @api.model_create_multi
    def create(self, vals_list):
        """No confiar en que el cliente web mande period_start/period_end ya resueltos: para
        cualquier período que no sea "custom", el propio modelo calcula las fechas a partir de
        time_period, igual que hace el onchange, para que el valor guardado sea siempre el
        correcto sin importar lo que llegue (o no llegue) en vals."""
        for vals in vals_list:
            period_type = vals.get("time_period", "this_month")
            if period_type != "custom":
                dates = self.new(vals).get_time_period(period_type)
                vals["period_start"] = dates["dt_from"]
                vals["period_end"] = dates["dt_to"]
        return super().create(vals_list)

    def write(self, vals):
        period_type = vals.get("time_period")
        if period_type and period_type != "custom":
            for book in self:
                dates = book.get_time_period(period_type)
                super(AccountFiscalBook, book).write({**vals, "period_start": dates["dt_from"], "period_end": dates["dt_to"]})
            return True
        return super().write(vals)

    def _move_types(self):
        self.ensure_one()
        return SALE_MOVE_TYPES if self.type == "sale" else PURCHASE_MOVE_TYPES

    def _get_invoice_domain(self):
        """Facturas ya confirmadas del período que corresponden a este libro. Las de venta
        incluyen las anuladas (state=cancel), pero solo si llegaron a tener número asignado
        (name != False): el libro de ventas debe mostrar la numeración consecutiva completa,
        incluyendo los documentos anulados, como exige el SENIAT — pero un borrador anulado sin
        haber sido emitido nunca no es un documento fiscal real, es solo un descarte. Las de
        compra excluyen sin_cred (facturas marcadas para no entrar al libro fiscal)."""
        self.ensure_one()
        domain = [
            ("company_id", "=", self.company_id.id),
            ("move_type", "in", self._move_types()),
            ("date", ">=", self.period_start),
            ("date", "<=", self.period_end),
        ]
        if self.type == "purchase":
            domain += [("state", "=", "posted"), ("sin_cred", "=", False)]
        else:
            domain += ["|", ("state", "=", "posted"), "&", ("state", "=", "cancel"), ("name", "!=", False)]
        return domain

    def _get_issue_invoice_domain(self):
        """Facturas del período todavía en borrador: pendientes de confirmar/emitir antes de
        poder cerrar el libro."""
        self.ensure_one()
        return [
            ("company_id", "=", self.company_id.id),
            ("move_type", "in", self._move_types()),
            ("date", ">=", self.period_start),
            ("date", "<=", self.period_end),
            ("state", "=", "draft"),
        ]

    def _get_wh_iva_line_domain(self):
        """Líneas de retención de IVA (de comprobantes ya Realizados) del período."""
        self.ensure_one()
        return [
            ("retention_id.company_id", "=", self.company_id.id),
            ("retention_id.state", "=", "done"),
            ("retention_id.type", "in", self._move_types()),
            ("date_ret", ">=", self.period_start),
            ("date_ret", "<=", self.period_end),
        ]

    def action_link_invoices(self):
        """Vincula al libro las facturas confirmadas, las pendientes por emitir, y las líneas de
        retención de IVA del período (campos fb_id/issue_fb_id/fb_id). Todavía no arma las líneas
        del libro en sí (fbl_ids) — eso es la Etapa 5.3."""
        for book in self.filtered(lambda b: b.state == "draft"):
            book.clear_book()
            invoices = self.env["account.move"].search(book._get_invoice_domain())
            invoices.write({"fb_id": book.id, "check_fiscal": True})
            pending = self.env["account.move"].search(book._get_issue_invoice_domain())
            pending.write({"issue_fb_id": book.id, "check_fiscal": True})
            wh_lines = self.env["account.wh.iva.line"].search(book._get_wh_iva_line_domain())
            if book.type == "purchase" and wh_lines:
                agent_partner = self.env["res.partner"]._find_accounting_partner(book.company_id.partner_id)
                if not agent_partner.wh_iva_agent:
                    raise UserError(
                        "El libro tiene retenciones de IVA para vincular, pero la compañía no está "
                        "marcada como agente de retención de IVA."
                    )
            wh_lines.write({"fb_id": book.id})
        return True

    def _get_partner_fiscal_info(self, partner):
        """Nombre, tipo de persona y documento fiscal (RIF o nacionalidad+cédula) del contacto,
        según sea persona jurídica o natural — mismo criterio que usan los comprobantes de
        retención en el resto del módulo."""
        agent = self.env["res.partner"]._find_accounting_partner(partner)
        if not agent:
            return "N/A", "N/A", "N/A"
        if agent.company_type == "company":
            people_type = agent.people_type_company or "N/A"
            document_v = agent.rif if people_type == "pjdo" and agent.rif else "N/A"
        else:
            people_type = agent.people_type_individual or "N/A"
            if agent.rif:
                document_v = agent.rif
            elif agent.nationality in ("V", "E"):
                document_v = "%s%s" % (agent.nationality, agent.identification_id or "")
            else:
                document_v = agent.identification_id or "N/A"
        return agent.name or "N/A", people_type, document_v

    def _get_doc_type(self, invoice):
        """'N/DB' (nota de débito), 'N/CR' (nota de crédito) o 'FACT' (factura normal)."""
        if invoice.move_type in ("in_invoice", "out_invoice"):
            return "N/DB" if invoice.debit_origin_id else "FACT"
        return "N/CR"

    def _get_void_form(self, doc_type, state):
        """Clasificación SENIAT: 02-COMP para notas de débito, 03-ANU para documentos anulados,
        01-REG para el resto."""
        if doc_type == "N/DB":
            return "02-COMP"
        if state == "cancel":
            return "03-ANU"
        return "01-REG"

    def _get_transaction_type(self, invoice):
        """Tipo de operación de la línea: 'do'/'im' (nacional/importación) para compras,
        'tp'/'ntp' (contribuyente/no contribuyente) para ventas."""
        self.ensure_one()
        if self.type == "purchase":
            return "do" if invoice.partner_id.country_id == self.env.ref("base.ve") else "im"
        return "tp" if invoice.partner_id.vat_subjected else "ntp"

    def _get_affected_document(self, invoice, doc_type):
        """Para notas de débito/crédito: número y fecha del documento original que afectan."""
        self.ensure_one()
        if doc_type == "N/DB":
            origin = invoice.debit_origin_id
            if self.type == "sale":
                return origin.name or "", origin.date or False
            return origin.supplier_invoice_number or "", origin.invoice_date or False
        if doc_type == "N/CR":
            if invoice.move_type == "out_refund":
                origin = invoice.reversed_entry_id
                return origin.name or "", origin.date or False
            if invoice.move_type == "in_refund":
                origin = invoice.invoice_reverse_purchase_id
                return origin.supplier_invoice_number or "", origin.invoice_date or False
        return "", False

    def _build_fiscal_book_line_vals(self, invoice, iwdl_line=None):
        """Arma los valores de una línea del libro a partir de una factura confirmada,
        opcionalmente asociada a la línea de retención de IVA (iwdl_line) que la generó."""
        self.ensure_one()
        doc_type = self._get_doc_type(invoice)
        sign = -1 if doc_type == "N/CR" else 1
        affected_name, affected_date = self._get_affected_document(invoice, doc_type)
        partner_name, people_type, partner_vat = self._get_partner_fiscal_info(invoice.partner_id)
        doc_number = invoice.supplier_invoice_number or invoice.name or ""

        vals = {
            "invoice_id": invoice.id,
            "emission_date": invoice.invoice_date or invoice.date or False,
            "accounting_date": invoice.date or False,
            "type": self._get_transaction_type(invoice),
            "doc_type": doc_type,
            "partner_name": partner_name,
            "people_type": people_type,
            "partner_vat": partner_vat,
            "debit_affected": affected_name if doc_type == "N/DB" else False,
            "credit_affected": affected_name if doc_type == "N/CR" else False,
            "affected_invoice": affected_name if doc_type in ("N/DB", "N/CR") else False,
            "affected_invoice_date": affected_date or False,
            "invoice_number": doc_number if doc_type == "FACT" else False,
            "numero_debit_credit": doc_number if doc_type != "FACT" else False,
            "ctrl_number": invoice.nro_ctrl or "",
            "void_form": self._get_void_form(doc_type, invoice.state),
        }
        if iwdl_line:
            vals.update(
                {
                    "iwdl_id": iwdl_line.id,
                    "accounting_date": iwdl_line.date_ret or False,
                    "wh_number": iwdl_line.retention_id.number or False,
                    "get_wh_vat": iwdl_line.amount_tax_ret * sign,
                    "wh_rate": iwdl_line.wh_iva_rate,
                }
            )
        return vals

    def _classify_invoices_for_lines(self):
        """Separa las facturas confirmadas vinculadas al libro en dos grupos: las que ya tienen
        una retención de IVA Realizada (se arma una línea por cada línea de retención), y las
        que no (se arma una línea directa por factura)."""
        self.ensure_one()
        with_retention = self.env["account.move"]
        without_retention = self.env["account.move"]
        for invoice in self.invoice_ids:
            if invoice.state == "posted" and invoice.wh_iva_id and invoice.wh_iva_id.state == "done":
                with_retention |= invoice
            else:
                without_retention |= invoice
        return with_retention, without_retention

    def _build_fiscal_book_lines(self):
        self.ensure_one()
        with_retention, without_retention = self._classify_invoices_for_lines()
        lines = []
        for invoice in with_retention:
            iwdl_lines = self.env["account.wh.iva.line"].search([("invoice_id", "=", invoice.id)])
            for iwdl_line in iwdl_lines:
                lines.append((0, 0, self._build_fiscal_book_line_vals(invoice, iwdl_line)))
        for invoice in without_retention:
            lines.append((0, 0, self._build_fiscal_book_line_vals(invoice)))
        return lines

    @staticmethod
    def _line_sort_key(line):
        """Orden cronológico de una línea del libro: fecha de emisión, luego la hora en que se
        registró el documento y, a igualdad, el documento. Antes se ordenaba por número de factura:
        las notas de crédito y de débito no lo tienen (su número va en otra columna), así que
        quedaban primero entre los documentos de la misma fecha."""
        invoice = line.invoice_id
        return (
            line.emission_date or date.min,
            (invoice.create_date if invoice else None) or datetime.min,
            invoice.id if invoice else 0,
            line.invoice_number or line.numero_debit_credit or "",
        )

    def _order_book_lines(self):
        self.ensure_one()
        ordered = self.fbl_ids.sorted(key=self._line_sort_key)
        for rank, line in enumerate(ordered, start=1):
            line.rank = rank

    def _dedupe_purchase_lines(self):
        """El libro de compras no debe repetir el mismo documento dos veces (mismo tipo, fecha,
        número de control, número de factura y proveedor) — se queda con la primera copia (según
        el rank ya asignado) y borra las demás."""
        self.ensure_one()
        if self.type != "purchase":
            return
        seen = set()
        for line in self.fbl_ids.sorted("rank"):
            key = (line.doc_type, line.emission_date, line.ctrl_number, line.invoice_number, line.invoice_id.partner_id.id)
            if key in seen:
                line.unlink()
            else:
                seen.add(key)

    def _get_tax_breakdown(self, invoice, sign):
        """Desglose de base/impuesto por tipo de alícuota (appl_type), a partir de las líneas de
        la factura. Devuelve (breakdown, total_with_iva) — breakdown es un dict
        {appl_type: (base, monto_impuesto, nombre_del_impuesto)}."""
        breakdown = {}
        total_with_iva = 0.0
        for line in invoice.invoice_line_ids:
            tax = line.tax_ids[:1]
            if not tax:
                continue
            base = line.price_subtotal * sign
            tax_amount = (line.price_total - line.price_subtotal) * sign
            total_with_iva += line.price_total * sign
            prev_base, prev_tax, _ = breakdown.get(tax.appl_type, (0.0, 0.0, tax.name))
            breakdown[tax.appl_type] = (prev_base + base, prev_tax + tax_amount, tax.name)
        return breakdown, total_with_iva

    def _link_book_lines_and_taxes(self):
        """Calcula el desglose de impuestos de cada línea del libro (a partir de la factura de
        origen), llena sus campos vat_*/total_with_iva, crea account.fiscal.book.taxes, y
        acumula el resumen por (tipo de operación, tipo de alícuota) para fbts_ids. Una factura
        anulada no aporta impuestos (queda listada, pero en ceros)."""
        self.ensure_one()
        fbt_vals = []
        summary = {}
        for fbl in self.fbl_ids:
            invoice = fbl.invoice_id or (fbl.iwdl_id.invoice_id if fbl.iwdl_id else False)
            if not invoice or invoice.state == "cancel":
                continue
            sign = -1 if fbl.doc_type == "N/CR" else 1
            breakdown, total_with_iva = self._get_tax_breakdown(invoice, sign)
            fbl.write(
                {
                    "total_with_iva": total_with_iva,
                    "vat_sdcf": breakdown.get("sdcf", (0.0, 0.0, ""))[0],
                    "vat_exempt": breakdown.get("exento", (0.0, 0.0, ""))[0],
                    "vat_general_base": breakdown.get("general", (0.0, 0.0, ""))[0],
                    "vat_general_tax": breakdown.get("general", (0.0, 0.0, ""))[1],
                    "vat_reduced_base": breakdown.get("reducido", (0.0, 0.0, ""))[0],
                    "vat_reduced_tax": breakdown.get("reducido", (0.0, 0.0, ""))[1],
                    "vat_additional_base": breakdown.get("adicional", (0.0, 0.0, ""))[0],
                    "vat_additional_tax": breakdown.get("adicional", (0.0, 0.0, ""))[1],
                }
            )
            for appl_type, (base, tax_amount, tax_name) in breakdown.items():
                fbt_vals.append((0, 0, {"fbl_id": fbl.id, "type": self.type, "base_amount": base, "tax_amount": tax_amount, "name": tax_name}))
                key = (fbl.type, appl_type)
                prev_base, prev_tax = summary.get(key, (0.0, 0.0))
                summary[key] = (prev_base + base, prev_tax + tax_amount)
        if fbt_vals:
            self.write({"fbt_ids": fbt_vals})
        self._write_book_taxes_summary(summary)

    def _write_book_taxes_summary(self, summary):
        self.ensure_one()
        self.fbts_ids.unlink()
        op_types = ("ex", "tp", "ntp") if self.type == "sale" else ("im", "do")
        tax_types = ("exento", "sdcf", "reducido", "general", "adicional")
        data = []
        for op_type in op_types:
            for tax_type in tax_types:
                base, tax_amount = summary.get((op_type, tax_type), (0.0, 0.0))
                data.append((0, 0, {"op_type": op_type, "tax_type": tax_type, "base_amount_sum": base, "tax_amount_sum": tax_amount}))
        self.write({"fbts_ids": data})

    def _reajuste_totales(self):
        self.ensure_one()
        base_amount = tax_amount = 0.0
        for line in self.fbl_ids:
            base_amount += line.vat_exempt + line.vat_general_base + line.vat_reduced_base + line.vat_additional_base
            tax_amount += line.vat_general_tax + line.vat_reduced_tax + line.vat_additional_tax
        self.write({"base_amount": base_amount, "tax_amount": tax_amount})

    def _clear_book_lines(self):
        self.ensure_one()
        self.fbl_ids.unlink()
        self.fbt_ids.unlink()
        self.fbts_ids.unlink()

    def _op_type_field_prefix(self, op_type):
        """'im'/'ex' comparten el mismo prefijo de campo ('imex') porque nunca coexisten en el
        mismo libro (compras solo usa 'im', ventas solo usa 'ex')."""
        return "imex" if op_type in ("im", "ex") else op_type

    def _update_header_totals_by_type(self):
        """Llena los ~40 campos acumuladores del encabezado (imex_*/do_*/tp_*/ntp_*) a partir del
        resumen de impuestos (fbts_ids) ya calculado. El método equivalente del original
        (update_vat_fields) tenía un bug real: ignoraba por completo el tipo de operación al
        sumar, así que un libro de compras con importaciones y nacionales mezclaba sus montos —
        acá se recalcula correctamente agrupando por (tipo de operación, tipo de alícuota)."""
        self.ensure_one()
        tax_field = {"exento": "exempt", "sdcf": "sdcf", "reducido": "reduced", "general": "general", "adicional": "additional"}
        data = {}
        for summary in self.fbts_ids:
            prefix = self._op_type_field_prefix(summary.op_type)
            field = tax_field[summary.tax_type]
            if summary.tax_type in ("exento", "sdcf"):
                key = "%s_%s_vat_sum" % (prefix, field)
                data[key] = data.get(key, 0.0) + summary.base_amount_sum
            else:
                base_key = "%s_%s_vat_base_sum" % (prefix, field)
                tax_key = "%s_%s_vat_tax_sum" % (prefix, field)
                data[base_key] = data.get(base_key, 0.0) + summary.base_amount_sum
                data[tax_key] = data.get(tax_key, 0.0) + summary.tax_amount_sum

        for prefix in ("imex", "do", "tp", "ntp"):
            data["%s_vat_base_sum" % prefix] = sum(data.get("%s_%s_vat_base_sum" % (prefix, f), 0.0) for f in ("general", "additional", "reduced"))
        data["imex_vat_base_sum"] = data.get("imex_vat_base_sum", 0.0) + data.get("imex_exempt_vat_sum", 0.0) + data.get("imex_sdcf_vat_sum", 0.0)

        if self.type == "sale":
            # El libro de ventas reporta "do" (nacional) como la suma de contribuyente + no
            # contribuyente — no viene directo de fbts_ids, se deriva de tp/ntp.
            data["do_vat_base_sum"] = data.get("tp_vat_base_sum", 0.0) + data.get("ntp_vat_base_sum", 0.0)
            for f in ("general", "additional", "reduced"):
                for amount in ("base", "tax"):
                    key = "do_%s_vat_%s_sum" % (f, amount)
                    data[key] = sum(data.get("%s_%s_vat_%s_sum" % (op, f, amount), 0.0) for op in ("tp", "ntp"))
            for f in ("exempt", "sdcf"):
                key = "do_%s_vat_sum" % f
                data[key] = sum(data.get("%s_%s_vat_sum" % (op, f), 0.0) for op in ("tp", "ntp"))

        data["do_sdcf_and_exempt_sum"] = data.get("do_exempt_vat_sum", 0.0) + data.get("do_sdcf_vat_sum", 0.0)
        self.write(data)

    def action_build_book_lines(self):
        """Arma las líneas del libro (fbl_ids) a partir de las facturas y retenciones de IVA ya
        vinculadas (botón "Vincular Facturas y Retenciones", Etapa 5.2). No vuelve a vincular
        facturas nuevas — solo reconstruye las líneas con lo que ya esté vinculado."""
        for book in self.filtered(lambda b: b.state == "draft"):
            book._clear_book_lines()
            lines = book._build_fiscal_book_lines()
            if lines:
                book.write({"fbl_ids": lines})
            book._link_book_lines_and_taxes()
            book._order_book_lines()
            book._dedupe_purchase_lines()
            book._reajuste_totales()
            book._update_header_totals_by_type()
        return True

    def clear_book(self):
        """Borra todo lo que se haya armado en el libro, dejándolo como recién creado."""
        for book in self:
            book._clear_book_lines()
        self.invoice_ids.write({"fb_id": False})
        self.issue_invoice_ids.write({"issue_fb_id": False})
        self.iwdl_ids.write({"fb_id": False})

    def action_confirm(self):
        """Aprueba el libro: si todavía no se han armado las líneas (por ejemplo, si el usuario
        vinculó facturas pero se saltó el botón "Armar Líneas del Libro"), las arma primero."""
        for book in self.filtered(lambda b: b.state == "draft"):
            if not book.fbl_ids:
                book.action_link_invoices()
                book.action_build_book_lines()
            book.state = "confirmed"

    def action_done(self):
        self.filtered(lambda b: b.state == "confirmed").write({"state": "done"})

    def action_cancel(self):
        for book in self.filtered(lambda b: b.state != "cancel"):
            book.clear_book()
            book.state = "cancel"

    def action_set_to_draft(self):
        self.filtered(lambda b: b.state == "cancel").write({"state": "draft"})

    def action_export_xlsx(self):
        """Exporta el libro (líneas + resumen de impuestos) a un archivo Excel descargable."""
        self.ensure_one()
        fp = io.BytesIO()
        workbook = xlsxwriter.Workbook(fp, {"in_memory": True})
        sheet = workbook.add_worksheet(dict(self.TYPES).get(self.type, "Libro Fiscal")[:31])

        fmt_title = workbook.add_format({"bold": True, "font_size": 14})
        fmt_subtitle = workbook.add_format({"italic": True})
        fmt_header = workbook.add_format({"bold": True, "bg_color": "#FFF5AF", "border": 1, "text_wrap": True, "align": "center"})
        fmt_date = workbook.add_format({"num_format": "dd/mm/yyyy"})
        fmt_amount = workbook.add_format({"num_format": "#,##0.00"})
        fmt_total = workbook.add_format({"bold": True, "num_format": "#,##0.00", "border": 1, "top": 2})
        fmt_text = workbook.add_format({})

        last_col = len(EXPORT_COLUMNS) - 1
        sheet.merge_range(0, 0, 0, last_col, self.company_id.name, fmt_title)
        sheet.merge_range(1, 0, 1, last_col, "RIF: %s — %s" % (self.company_id.partner_id.rif or "", dict(self.TYPES).get(self.type, "")), fmt_subtitle)
        sheet.merge_range(2, 0, 2, last_col, self.partner_addr or "", fmt_subtitle)
        sheet.merge_range(
            3, 0, 3, last_col,
            "Período: %s al %s" % (self.period_start.strftime("%d/%m/%Y"), self.period_end.strftime("%d/%m/%Y")),
            fmt_subtitle)

        header_row = 4
        for col, (_, label, _) in enumerate(EXPORT_COLUMNS):
            sheet.write(header_row, col, label, fmt_header)
            sheet.set_column(col, col, max(len(label), 12))

        row = header_row + 1
        for line in self.fbl_ids.sorted("rank"):
            for col, (fname, _, ftype) in enumerate(EXPORT_COLUMNS):
                value = line._export_field_value(fname)
                if ftype == "date":
                    sheet.write_datetime(row, col, value, fmt_date) if value else sheet.write(row, col, "", fmt_text)
                elif ftype == "amount":
                    sheet.write_number(row, col, value or 0.0, fmt_amount)
                else:
                    sheet.write(row, col, value or "", fmt_text)
            row += 1

        sheet.write(row, 0, "Totales", fmt_total)
        for col in range(1, len(EXPORT_COLUMNS)):
            fname, _, ftype = EXPORT_COLUMNS[col]
            if ftype == "amount":
                sheet.write_number(row, col, sum(self.fbl_ids.mapped(fname)), fmt_total)
            else:
                sheet.write(row, col, "", fmt_total)

        row += 3
        sheet.merge_range(row, 0, row, 3, "Resumen de Impuestos", fmt_title)
        row += 1
        for col, label in enumerate(["Tipo de Operación", "Tipo de Alícuota", "Base Imponible", "Monto"]):
            sheet.write(row, col, label, fmt_header)
        row += 1
        op_type_labels = dict(self.env["account.fiscal.book.taxes.summary"]._fields["op_type"].selection)
        tax_type_labels = dict(self.env["account.fiscal.book.taxes.summary"]._fields["tax_type"].selection)
        for summary in self.fbts_ids:
            sheet.write(row, 0, op_type_labels.get(summary.op_type, summary.op_type), fmt_text)
            sheet.write(row, 1, tax_type_labels.get(summary.tax_type, summary.tax_type), fmt_text)
            sheet.write_number(row, 2, summary.base_amount_sum, fmt_amount)
            sheet.write_number(row, 3, summary.tax_amount_sum, fmt_amount)
            row += 1

        workbook.close()
        attachment = self.env["ir.attachment"].create(
            {
                "name": "%s.xlsx" % self.name,
                "type": "binary",
                "datas": base64.encodebytes(fp.getvalue()),
                "res_model": self._name,
                "res_id": self.id,
            }
        )
        return {"type": "ir.actions.act_url", "url": "/web/content/%s?download=true" % attachment.id, "target": "self"}

    def unlink(self):
        for book in self:
            if book.state != "cancel":
                raise UserError("Solo se puede eliminar un libro fiscal en estado Cancelado.")
        return super().unlink()


class AccountFiscalBookLine(models.Model):
    """Cada línea representa una factura, retención de IVA o línea consolidada de no
    contribuyentes dentro de un libro fiscal."""

    _name = "account.fiscal.book.line"
    _description = "Línea de Libro Fiscal"
    _rec_name = "rank"
    _order = "rank asc"

    TYPE = [("im", "Importación"), ("do", "Nacional"), ("ex", "Exportación"), ("tp", "Contribuyente"), ("ntp", "No Contribuyente")]

    fb_id = fields.Many2one("account.fiscal.book", string="Libro Fiscal", ondelete="cascade", index=True)
    ntp_fb_id = fields.Many2one(
        "account.fiscal.book", string="Libro de Detalle No Contribuyente", help="Solo aplica a la línea consolidada de no contribuyentes del libro de ventas."
    )
    fbt_ids = fields.One2many("account.fiscal.book.taxes", "fbl_id", string="Líneas de Impuestos")
    invoice_id = fields.Many2one("account.move", string="Factura")
    iwdl_id = fields.Many2one("account.wh.iva.line", string="Retención de IVA")
    parent_id = fields.Many2one("account.fiscal.book.line", string="Línea Consolidada", ondelete="cascade")
    child_ids = fields.One2many("account.fiscal.book.line", "parent_id", string="Líneas de Detalle")

    rank = fields.Integer(string="Línea", required=True, default=0)
    emission_date = fields.Date(string="Fecha de Emisión")
    accounting_date = fields.Date(string="Fecha Contable")
    doc_type = fields.Char(string="Tipo de Documento")
    partner_name = fields.Char(string="Nombre del Contacto")
    people_type = fields.Char(string="Tipo de Persona")
    partner_vat = fields.Char(string="N° RIF")
    affected_invoice = fields.Char(string="Factura Afectada")
    affected_invoice_date = fields.Date(string="Fecha de Factura Afectada")
    ctrl_number = fields.Char(string="N° de Control de Factura")
    invoice_number = fields.Char(string="N° de Factura")
    debit_affected = fields.Char(string="Notas de Débito Afectadas")
    credit_affected = fields.Char(string="Notas de Crédito Afectadas")
    type = fields.Selection(TYPE, string="Tipo de Transacción")
    numero_debit_credit = fields.Char(string="N° Nota de Débito/Crédito")
    void_form = fields.Char(
        string="Forma", help="Clasificación SENIAT del documento: 01-REG (normal), 02-COMP (nota de débito) o 03-ANU (anulado)."
    )

    get_wh_vat = fields.Float(string="Retención de IVA")
    wh_number = fields.Char(string="N° de Comprobante de Retención")
    wh_rate = fields.Float(string="% de Retención")

    total_with_iva = fields.Float(string="Total con IVA")
    vat_sdcf = fields.Float(string="SDCF")
    vat_exempt = fields.Float(string="Exento")
    vat_reduced_base = fields.Float(string="Base Reducida")
    vat_reduced_tax = fields.Float(string="IVA Reducido")
    vat_general_base = fields.Float(string="Base General")
    vat_general_tax = fields.Float(string="IVA General")
    vat_additional_base = fields.Float(string="Base Adicional")
    vat_additional_tax = fields.Float(string="IVA Adicional")

    get_wh_debit_credit = fields.Float(
        string="Base Débito Fiscal", compute="_compute_wh_debit_credit", store=True, help="Suma de los impuestos de la retención de IVA relacionada."
    )
    vat_reduced_rate = fields.Float(string="Alícuota Reducida", compute="_compute_vat_rates", help="Tasa efectiva del IVA reducido de esta línea.")
    vat_general_rate = fields.Float(string="Alícuota General", compute="_compute_vat_rates", help="Tasa efectiva del IVA general de esta línea.")
    vat_additional_rate = fields.Float(string="Alícuota Adicional", compute="_compute_vat_rates", help="Tasa efectiva del IVA adicional de esta línea.")

    @api.depends("iwdl_id.tax_line.amount")
    def _compute_wh_debit_credit(self):
        for line in self:
            line.get_wh_debit_credit = sum(line.iwdl_id.tax_line.mapped("amount"))

    @api.depends("vat_reduced_base", "vat_reduced_tax", "vat_general_base", "vat_general_tax", "vat_additional_base", "vat_additional_tax")
    def _compute_vat_rates(self):
        for line in self:
            line.vat_reduced_rate = line.vat_reduced_base and line.vat_reduced_tax * 100 / line.vat_reduced_base
            line.vat_general_rate = line.vat_general_base and line.vat_general_tax * 100 / line.vat_general_base
            line.vat_additional_rate = line.vat_additional_base and line.vat_additional_tax * 100 / line.vat_additional_base

    def _export_field_value(self, field_name):
        """Valor de un campo listo para exportar (Excel/PDF): un campo Selection (como "type")
        devuelve su etiqueta legible, no el código interno."""
        self.ensure_one()
        field = self._fields[field_name]
        value = getattr(self, field_name)
        if field.type == "selection":
            return dict(field.selection).get(value, value)
        return value


class AccountFiscalBookTaxes(models.Model):
    _name = "account.fiscal.book.taxes"
    _description = "Impuesto de Línea de Libro Fiscal"

    fb_id = fields.Many2one("account.fiscal.book", string="Libro Fiscal")
    fbl_id = fields.Many2one("account.fiscal.book.line", string="Línea del Libro")
    type = fields.Char(string="Tipo")
    exento = fields.Float(string="Monto Exento")
    base_amount = fields.Float(string="Base Imponible")
    tax_amount = fields.Float(string="Monto Gravado")
    name = fields.Char(string="Descripción")


class AccountFiscalBookTaxesSummary(models.Model):
    _name = "account.fiscal.book.taxes.summary"
    _description = "Resumen de Impuestos de Libro Fiscal"
    _order = "op_type, tax_type asc"
    _rec_name = "tax_type"

    TAX_TYPE = [
        ("exento", "0% Exento"),
        ("sdcf", "Sin Derecho a Crédito Fiscal"),
        ("general", "Alícuota General"),
        ("reducido", "Alícuota Reducida"),
        ("adicional", "Alícuota General + Adicional"),
    ]
    OP_TYPE = [("im", "Importaciones"), ("do", "Nacionales"), ("ex", "Exportaciones"), ("tp", "Contribuyente"), ("ntp", "No Contribuyente")]

    fb_id = fields.Many2one("account.fiscal.book", string="Libro Fiscal")
    tax_type = fields.Selection(TAX_TYPE, string="Tipo de Impuesto")
    op_type = fields.Selection(OP_TYPE, string="Tipo de Operación")
    base_amount_sum = fields.Float(string="Suma de Base Imponible")
    tax_amount_sum = fields.Float(string="Suma del Monto Gravado")
