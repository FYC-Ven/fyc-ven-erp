import re

from odoo import api, fields, models
from odoo.exceptions import UserError

RIF_RE = re.compile(r"[VEJGC]-[0-9]{8,9}-[0-9]")
EMAIL_RE = re.compile(r"\b[\w.%+-]+@[\w.-]+\.[a-zA-Z]{2,3}\b")

# Normaliza guiones "elegantes" (comunes al copiar desde Word/WhatsApp/PDF) al guion ASCII normal.
_DASH_CHARS = "‐‑‒–—−"


def _normalize_rif(value):
    if not value:
        return value
    value = value.strip().upper()
    for dash in _DASH_CHARS:
        value = value.replace(dash, "-")
    return value


class ResPartner(models.Model):
    _inherit = "res.partner"

    nationality = fields.Selection(
        [("V", "Venezolano"), ("E", "Extranjero"), ("P", "Pasaporte")], string="Tipo Documento", default="V"
    )
    identification_id = fields.Char(string="Documento de Identidad")
    value_parent = fields.Boolean(string="Valor parent_id", compute="_compute_value_parent")
    people_type_individual = fields.Selection(
        [("pnre", "PNRE Persona Natural Residente"), ("pnnr", "PNNR Persona Natural No Residente")],
        string="Tipo de Persona individual",
        default="pnre",
    )
    people_type_company = fields.Selection(
        [("pjdo", "PJDO Persona Jurídica Domiciliada"), ("pjnd", "PJND Persona Jurídica No Domiciliada")],
        string="Tipo de Persona compañía",
        default="pjdo",
    )
    rif = fields.Char(string="RIF")

    wh_iva_agent = fields.Boolean(
        "¿Es Agente de Retención (IVA)?", default=True, help="Indique si el socio es un agente de retención de IVA"
    )
    wh_iva_rate = fields.Float(
        string="% Retención de IVA", default=75.0, help="Se coloca el porcentaje de la Tasa de retención de IVA"
    )
    vat_subjected = fields.Boolean(
        "Declaración legal de IVA",
        default=True,
        help="Marque esta casilla si el socio está sujeto al IVA. Se utilizará para la declaración legal del IVA.",
    )

    purchase_journal_id = fields.Many2one(
        "account.journal", "Diario de Compra para IVA", company_dependent=True, domain="[('is_iva_journal', '=', True)]"
    )
    purchase_sales_id = fields.Many2one(
        "account.journal", "Diario de Venta para IVA", company_dependent=True, domain="[('is_iva_journal', '=', True)]"
    )

    # ISLR
    islr_withholding_agent = fields.Boolean(
        "¿Agente de retención de ingresos?", default=True, help="Verifique si el partner es un agente de retención de ingresos"
    )
    spn = fields.Boolean("¿Es una sociedad de personas físicas?", help="Indica si se refiere a una sociedad de personas físicas.")
    islr_exempt = fields.Boolean("¿Está exento de retención de ingresos?", help="Si el individuo está exento de retención de ingresos")
    purchase_islr_journal_id = fields.Many2one(
        "account.journal", "Diario de Compra para ISLR", company_dependent=True, domain="[('is_islr_journal', '=', True)]"
    )
    sale_islr_journal_id = fields.Many2one(
        "account.journal", "Diario de Venta para ISLR", company_dependent=True, domain="[('is_islr_journal', '=', True)]"
    )

    same_vat_partner_id = fields.Many2one(
        "res.partner", string="Contacto con el mismo RIF", compute="_compute_same_rif_partner_id", store=False
    )

    contribuyente_seniat = fields.Selection(
        [("ordinario", "Ordinario"), ("especial", "Especial"), ("formal", "Formal"), ("gobernamental", "Gubernamental")],
        string="Contribuyente",
        default="ordinario",
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("rif"):
                vals["rif"] = _normalize_rif(vals["rif"])
            if vals.get("vat"):
                if vals.get("company_type") == "person":
                    vals["identification_id"] = vals["vat"]
                elif vals.get("company_type") == "company":
                    vals["rif"] = vals["rif"] or _normalize_rif(vals["vat"])
                else:
                    vals["identification_id"] = vals["vat"]
            if vals.get("identification_id") and not self._check_identification_duplicate(vals["identification_id"]):
                raise UserError(
                    "El cliente o proveedor ya se encuentra registrado con el Documento: %s" % vals.get("identification_id")
                )
        partners = super().create(vals_list)
        for partner, vals in zip(partners, vals_list):
            if vals.get("rif"):
                if partner.country_id.code == "VE":
                    partner._check_rif_format(vals["rif"])
                    partner._check_rif_duplicate(vals["rif"])
                partner.vat = vals["rif"]
            if vals.get("email"):
                partner._check_email_format(vals["email"])
        return partners

    @api.depends("rif", "company_id")
    def _compute_same_rif_partner_id(self):
        for partner in self:
            # se usa _origin para funcionar también dentro de un onchange()
            partner_id = partner._origin.id
            # active_test=False: si el partner ya fue desactivado se quiere seguir viendo el aviso,
            # para poder reactivarlo en vez de crear uno nuevo (lo que perdería su historial).
            Partner = self.with_context(active_test=False).sudo()
            domain = [
                ("rif", "=", partner.rif),
                ("company_id", "in", [False, partner.company_id.id]),
            ]
            if partner_id:
                domain += [("id", "!=", partner_id), "!", ("id", "child_of", partner_id)]
            partner.same_vat_partner_id = bool(partner.rif) and not partner.parent_id and Partner.search(domain, limit=1)

    @api.onchange("rif")
    def _onchange_rif(self):
        for partner in self:
            partner.rif = _normalize_rif(partner.rif)
            partner.vat = partner.rif or ""

    @api.depends("company_type", "parent_id.active")
    def _compute_value_parent(self):
        for partner in self:
            partner.value_parent = partner.parent_id.active

    def _check_identification_duplicate(self, identification_id):
        matches = self.search([("identification_id", "=", identification_id)])
        return not any(m.customer_rank or m.supplier_rank for m in matches)

    @api.onchange("company_type")
    def _onchange_company_type_country(self):
        if self.company_type == "person":
            self.country_id = self.env.ref("base.ve").id
        elif self.company_type == "company":
            self.country_id = False

    def _check_rif_format(self, rif):
        if not RIF_RE.fullmatch(_normalize_rif(rif)):
            raise UserError(
                "El rif tiene el formato incorrecto. Ej: V-01234567-8, E-01234567-8, J-01234567-8 o "
                "G-01234567-8. Por favor verifique el formato y si posee los 12 caracteres como se indica "
                "en el Ej. e intente de nuevo"
            )

    def _check_rif_duplicate(self, rif):
        duplicate = self.env["res.partner"].search([("rif", "=", rif), ("id", "not in", self.ids)], limit=1)
        if duplicate:
            raise UserError(
                "El cliente o proveedor ya se encuentra registrado con el rif: %s y se encuentra activo" % rif
            )

    def _check_email_format(self, email):
        if not EMAIL_RE.search(email):
            raise UserError("El email es incorrecto. Ej: cuenta@dominio.xxx. Por favor intente de nuevo")
