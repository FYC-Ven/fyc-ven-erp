from odoo import fields, models


class AccountWhIslrDocLine(models.Model):
    _name = "account.wh.islr.doc.line"
    _description = "Línea de Documento de Retención de ISLR"
    _rec_name = "concept_id"

    name = fields.Char(string="Descripción")
    invoice_id = fields.Many2one("account.move", string="Factura", ondelete="set null")
    amount = fields.Float(string="Cantidad Retenida", help="Monto retenido del monto base")
    base_amount = fields.Float(string="Cantidad Base")
    raw_base_ut = fields.Float(string="Base en UT")
    raw_tax_ut = fields.Float(string="Impuesto Retenido en UT")
    subtract = fields.Float(string="Sustraer")
    islr_wh_doc_id = fields.Many2one("account.wh.islr.doc", string="Documento de Retención", ondelete="cascade")
    concept_id = fields.Many2one("account.wh.islr.concept", string="Concepto de Retención")
    retencion_islr = fields.Float(string="% Tasa de Retención")
    xml_ids = fields.One2many("account.wh.islr.xml.line", "islr_wh_doc_line_id", string="Líneas XML")
    iwdi_id = fields.Many2one("account.wh.islr.doc.invoices", string="Factura Retenida", ondelete="cascade")
    partner_id = fields.Many2one("res.partner", related="islr_wh_doc_id.partner_id", store=True)
