import base64
import time
from collections import defaultdict
from xml.etree.ElementTree import Element, SubElement, tostring

from odoo import api, fields, models

CSV_TEMPLATE_FIELDNAMES = [
    "RifRetenido",
    "NumeroFactura",
    "NumeroControl",
    "CodigoConcepto",
    "FechaOperacion",
    "MontoOperacion",
    "PorcentajeRetencion",
]


class AccountWhIslrXml(models.Model):
    _name = "account.wh.islr.xml"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _check_company_auto = True
    _description = "Documento de Exportación XML de Retenciones de ISLR"

    name = fields.Char(
        string="Descripción", required=True, tracking=True, default=lambda self: "Retención de ingresos %s" % time.strftime("%m/%Y")
    )
    company_id = fields.Many2one("res.company", string="Compañía", required=True, default=lambda self: self.env.company)
    state = fields.Selection(
        [("draft", "Borrador"), ("confirmed", "Confirmado"), ("done", "Realizado")],
        string="Estado",
        readonly=True,
        default="draft",
        tracking=True,
    )
    amount_total_ret = fields.Float(string="Total de Retención de Ingresos", compute="_compute_amounts", store=True)
    amount_total_base = fields.Float(string="Base sin Impuestos", compute="_compute_amounts", store=True)
    xml_ids = fields.One2many("account.wh.islr.xml.line", "islr_xml_wh_doc", string="Líneas del Documento XML")
    invoice_xml_ids = fields.One2many(
        "account.wh.islr.xml.line", "islr_xml_wh_doc", string="Líneas de Facturas", domain=[("type", "=", "invoice")]
    )
    employee_xml_ids = fields.One2many(
        "account.wh.islr.xml.line", "islr_xml_wh_doc", string="Líneas de Empleados", domain=[("type", "=", "employee")]
    )
    user_id = fields.Many2one("res.users", string="Usuario", default=lambda self: self.env.user)
    xml_filename = fields.Char(string="Nombre del Archivo XML")
    xml_binary = fields.Binary(string="Archivo XML")
    date_start = fields.Date(string="Fecha Inicio", required=True)
    date_end = fields.Date(string="Fecha Fin", required=True)

    @api.depends("xml_ids.wh", "xml_ids.base")
    def _compute_amounts(self):
        for doc in self:
            doc.amount_total_ret = sum(doc.xml_ids.mapped("wh"))
            doc.amount_total_base = sum(doc.xml_ids.mapped("base"))

    def copy(self, default=None):
        default = dict(default or {}, xml_ids=[], invoice_xml_ids=[], employee_xml_ids=[])
        return super().copy(default)

    def _get_period(self):
        self.ensure_one()
        year, month, _day = str(self.date_end).split("-")
        return year + month

    def action_generate_line_xml(self):
        """Agrega al documento las líneas de retención de facturas del período que todavía no
        pertenecen a otro documento XML (evita robarle líneas a un documento de otro mes/compañía
        ya generado). Solo vincula líneas nuevas: nunca toca las que ya estaban vinculadas a este
        mismo documento, así que se puede pulsar el botón varias veces sin perder nada ya cargado
        (asignar directamente el One2many, en cambio, desvincula todo lo que no viniera en la
        búsqueda — incluida la línea que ya tenía este documento, por no volver a aparecer en una
        búsqueda que solo trae líneas todavía libres)."""
        for doc in self:
            lines = self.env["account.wh.islr.xml.line"].search(
                [
                    ("date_ret", ">=", doc.date_start),
                    ("date_ret", "<=", doc.date_end),
                    ("type", "=", "invoice"),
                    ("islr_xml_wh_doc", "=", False),
                    ("account_invoice_id.company_id", "=", doc.company_id.id),
                ]
            )
            for line in lines:
                if line.partner_id.rif:
                    line.partner_vat = line.partner_id.rif.replace("-", "")
            lines.write({"islr_xml_wh_doc": doc.id})
        return True

    def action_confirm(self):
        self.write({"state": "confirmed"})
        return True

    def action_cancel_draft(self):
        self.write({"state": "draft", "xml_binary": False, "xml_filename": False})
        return True

    def action_done(self):
        for doc in self:
            doc._write_attachment(doc._build_xml())
            doc.state = "done"
        return True

    def _write_attachment(self, xml_bytes):
        self.ensure_one()
        filename = "ISLR_%s.xml" % time.strftime("%Y_%m_%d_%H%M%S")
        self.write({"xml_filename": filename, "xml_binary": base64.encodebytes(xml_bytes)})

    def _build_xml(self):
        """Genera el XML de "Relación de Retenciones de ISLR" que exige el SENIAT, agrupando las
        líneas por proveedor/factura/concepto (varias líneas de una misma factura y concepto se
        suman en una sola entrada del XML)."""
        self.ensure_one()
        rp_obj = self.env["res.partner"]
        company_vat = (rp_obj._find_accounting_partner(self.company_id.partner_id).rif or "").replace("-", "")

        root = Element("RelacionRetencionesISLR")
        root.attrib["RifAgente"] = company_vat
        root.attrib["Periodo"] = self._get_period()

        grouped = defaultdict(float)
        dates = {}
        for line in self.xml_ids:
            key = (line.partner_vat, line.control_number, line.porcent_rete, line.concept_code, line.invoice_number)
            grouped[key] += line.base
            dates[key] = line.date_ret

        for key in sorted(grouped, key=lambda k: k[3] or ""):
            partner_vat, control_number, porcent_rete, concept_code, invoice_number = key
            base = grouped[key]
            date_ret = dates[key]

            detalle = SubElement(root, "DetalleRetencion")
            SubElement(detalle, "RifRetenido").text = partner_vat or ""

            invoice_number = (invoice_number or "").replace("-", "")
            control_number = (control_number or "").replace("-", "")
            SubElement(detalle, "NumeroFactura").text = invoice_number[-10:] if len(invoice_number) > 10 else invoice_number
            SubElement(detalle, "NumeroControl").text = control_number[-10:] if len(control_number) > 10 else control_number

            if date_ret:
                SubElement(detalle, "FechaOperacion").text = date_ret.strftime("%d/%m/%Y")
            SubElement(detalle, "CodigoConcepto").text = concept_code or ""
            SubElement(detalle, "MontoOperacion").text = str(base)
            SubElement(detalle, "PorcentajeRetencion").text = str(porcent_rete)

        return tostring(root, encoding="ISO-8859-1")

    def import_xml_employee(self):
        self.ensure_one()
        return {
            "name": "Importar Retenciones a Empleados",
            "type": "ir.actions.act_window",
            "res_model": "employee.income.wh",
            "view_mode": "form",
            "target": "new",
            "context": {"active_id": self.id},
        }

    def download_xml_employee_template(self):
        self.ensure_one()
        content = ";".join(CSV_TEMPLATE_FIELDNAMES) + "\r\n"
        attachment = self.env["ir.attachment"].create(
            {
                "name": "Plantilla_retencion_empleados.csv",
                "type": "binary",
                "datas": base64.encodebytes(content.encode("utf-8")),
                "res_model": self._name,
                "res_id": self.id,
            }
        )
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/%s?download=true" % attachment.id,
            "target": "self",
        }
