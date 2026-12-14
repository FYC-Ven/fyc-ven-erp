from odoo import api, fields, models
from odoo.exceptions import UserError


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    rif = fields.Char(string="RIF", related="partner_id.rif", store=True)
    identification_id = fields.Char("Documento de Identidad", related="partner_id.identification_id", store=True)
    nationality = fields.Selection(string="Tipo Documento", related="partner_id.nationality", store=True)
    people_type_company = fields.Selection(string="Tipo de Persona (Compañía)", related="partner_id.people_type_company")
    people_type_individual = fields.Selection(string="Tipo de Persona (Individual)", related="partner_id.people_type_individual")
    company_type = fields.Selection(string="Company Type", related="partner_id.company_type")

    def _check_partner_fiscal_data(self, partner):
        if partner.country_id.code != "VE":
            return
        if partner.company_type == "person" and not partner.identification_id:
            raise UserError(
                "El Proveedor no posee Documento Fiscal, por favor diríjase a la configuración de %s, y realice "
                "el registro correctamente para poder continuar" % partner.name
            )
        if partner.company_type == "company" and partner.people_type_company == "pjdo" and not partner.rif:
            raise UserError(
                "El Proveedor no posee Documento Fiscal, por favor diríjase a la configuración de %s, y realice "
                "el registro correctamente para poder continuar" % partner.name
            )

    def write(self, vals):
        if vals.get("partner_id"):
            self._check_partner_fiscal_data(self.env["res.partner"].browse(vals["partner_id"]))
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("partner_id"):
                self._check_partner_fiscal_data(self.env["res.partner"].browse(vals["partner_id"]))
        return super().create(vals_list)
