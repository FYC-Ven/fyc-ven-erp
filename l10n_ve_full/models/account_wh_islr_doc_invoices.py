from odoo import api, fields, models
from odoo.exceptions import UserError


class AccountWhIslrDocInvoices(models.Model):
    _name = "account.wh.islr.doc.invoices"
    _description = "Factura Retenida de ISLR"
    _rec_name = "invoice_id"

    sustraendo = fields.Float(string="Sustraendo")
    islr_wh_doc_id = fields.Many2one("account.wh.islr.doc", string="Documento de Retención", ondelete="cascade")
    invoice_id = fields.Many2one("account.move", string="Factura")
    supplier_invoice_number = fields.Char(related="invoice_id.supplier_invoice_number", string="N° Factura Proveedor")
    islr_xml_id = fields.One2many("account.wh.islr.xml.line", "islr_wh_doc_inv_id", string="Retención de ISLR")
    amount_islr_ret = fields.Float(string="Cantidad Retenida")
    base_ret = fields.Float(string="Base de la Retención")
    iwdl_ids = fields.One2many("account.wh.islr.doc.line", "iwdi_id", string="Conceptos de Retención")
    move_id = fields.Many2one("account.move", string="Asiento Contable", ondelete="restrict", readonly=True)

    def get_amount_all(self, doc_invoice):
        """Recalcula los montos totales de la factura a partir de sus líneas de concepto."""
        lines = self.env["account.wh.islr.doc.line"].search([("iwdi_id", "=", doc_invoice.id)])
        amount_islr_ret = sum((line.base_amount * line.retencion_islr / 100) - line.subtract for line in lines)
        doc_invoice.write({"amount_islr_ret": amount_islr_ret, "base_ret": sum(lines.mapped("base_amount"))})
        return True

    @api.model
    def _get_concepts(self, invoice):
        """Devuelve los ids de los conceptos de retención de ISLR presentes en las líneas de la factura."""
        return list({line.concept_id.id for line in invoice.invoice_line_ids if line.concept_id and line.concept_id.withholdable})

    def _withholdable_invoices(self, invoices):
        """Filtra, de una lista de facturas, solo las que tienen conceptos retenibles."""
        return invoices.filtered(lambda inv: self._get_concepts(inv))

    def _get_partners(self, invoice):
        """Devuelve (vendedor, comprador, si el comprador es agente de retención)."""
        rp_obj = self.env["res.partner"]
        inv_partner = rp_obj._find_accounting_partner(invoice.partner_id)
        company_partner = rp_obj._find_accounting_partner(invoice.company_id.partner_id)
        if invoice.move_type in ("in_invoice", "in_refund"):
            vendor, buyer = inv_partner, company_partner
        else:
            vendor, buyer = company_partner, inv_partner
        return vendor, buyer, buyer.islr_withholding_agent

    def _get_residence(self, vendor, buyer):
        """True si el vendedor es residente/domiciliado fiscalmente, según su tipo de persona."""
        self._get_country_fiscal(vendor)
        self._get_country_fiscal(buyer)
        party = vendor if self.invoice_id.move_type in ("in_invoice", "in_refund") else buyer
        if party.company_type == "person":
            return party.people_type_individual == "pnre"
        return party.people_type_company == "pjdo"

    def _get_nature(self, partner):
        """True si el socio es persona natural, False si es jurídica."""
        return self.env["res.partner"]._find_accounting_partner(partner).company_type == "person"

    def _get_country_fiscal(self, partner):
        acc_partner = self.env["res.partner"]._find_accounting_partner(partner)
        if not acc_partner.country_id:
            raise UserError('Acción no válida: retención de ISLR imposible, el socio "%s" no tiene país definido en su dirección.' % acc_partner.name)
        return acc_partner.country_id.id

    @api.model
    def _get_rate(self, concept_id, residence, nature, base=0.0, inv_brw=None, date=False):
        """Devuelve la tasa de retención (base%, mínimo, %, sustraendo, código, id, nombre) según
        concepto/naturaleza/residencia. No soporta tasas progresivas (acumulación por UT)."""
        islr_rate_obj = self.env["account.wh.islr.rates"]
        concept = self.env["account.wh.islr.concept"].browse(concept_id)

        rate = islr_rate_obj.search(
            [("concept_id", "=", concept_id), ("nature", "=", nature), ("residence", "=", residence), ("rate2", "=", False)],
            order="minimum desc",
            limit=1,
        )
        if not rate:
            raise UserError(
                'Falta la configuración: no hay tarifas disponibles para "Persona %s %s" en el concepto "%s".'
                % ("Natural" if nature else "Jurídica", "Domiciliada" if residence else "No Domiciliada", concept.name)
            )

        # La UT vigente a la fecha del documento -no siempre la más reciente que exista en el
        # sistema-, ya que puede cambiar más de una vez al año y hay que respetar la que aplicaba
        # cuando se generó la retención.
        ut_amount = self.env["account.ut"].get_amount_ut(date)
        # Ajuste específico del SENIAT para la tarifa de personas naturales residentes con
        # mínimo de 83.33 UT (constante heredada del módulo original, sin documentar allí tampoco).
        adjustment = 0.0034 if rate.minimum == 83.33 and rate.name == "PNRE" else 0.0
        rate_minimum = round(ut_amount * (rate.minimum + adjustment) * (rate.wh_perc / 100), 2)
        rate_subtract = round(ut_amount * rate.subtract * (rate.wh_perc / 100), 2)

        if nature:
            return (rate.base, rate_minimum, rate.wh_perc, rate_subtract, rate.code, rate.id, rate.name, False)
        return (rate.base, 0, rate.wh_perc, 0, rate.code, rate.id, rate.name, False)

    def _get_xml_lines(self, move_line):
        """Extrae de una línea de factura los valores para crear su línea XML de retención."""
        rp_obj = self.env["res.partner"]
        acc_partner = rp_obj._find_accounting_partner(move_line.move_id.partner_id)
        vendor, buyer, wh_agent = self._get_partners(move_line.move_id)

        document_v = False
        if vendor.company_type == "company":
            if vendor.people_type_company == "pjdo" and vendor.rif:
                document_v = vendor.rif.replace("-", "")
        elif vendor.company_type == "person":
            if vendor.nationality in ("V", "E"):
                document_v = str(vendor.nationality) + str(vendor.identification_id)
            else:
                document_v = vendor.identification_id

        if not move_line.concept_id:
            raise UserError("La factura tiene una línea sin concepto de retención de ISLR.")

        return {
            "account_invoice_id": move_line.move_id.id,
            "wh": 0.0,
            "base": 0.0,
            "invoice_number": move_line.move_id.supplier_invoice_number,
            "partner_id": acc_partner.id,
            "concept_id": move_line.concept_id.id,
            "partner_vat": (document_v or "")[0:12],
            "porcent_rete": 0.0,
            "control_number": move_line.move_id.nro_ctrl,
            "account_invoice_line_id": move_line.id,
            "concept_code": "000",
            "type": "invoice",
        }

    def _get_wh(self, iwdl_id, concept_id):
        """Calcula el monto retenido de una línea de concepto y lo guarda en `iwdl_id` (y en sus líneas XML).
        Los montos de la factura se convierten a la moneda de la compañía a la tasa vigente en la
        fecha de la factura antes de aplicar cualquier cálculo -las tarifas de account.wh.islr.rates
        (mínimo, sustraendo) siempre están en Bs, calculadas a partir de la Unidad Tributaria."""
        ut_obj = self.env["account.ut"]
        money2ut = ut_obj.compute
        ut_date = iwdl_id.islr_wh_doc_id.date_uid

        invoice = iwdl_id.invoice_id
        convert = ut_obj.sxc(
            invoice.currency_id.id,
            invoice.company_id.currency_id.id,
            invoice.invoice_date or invoice.date,
            company=invoice.company_id,
        )

        vendor, buyer, wh_agent = self._get_partners(invoice)
        apply_income = not vendor.islr_exempt
        residence = self._get_residence(vendor, buyer)
        nature = self._get_nature(vendor)

        base = 0.0
        wh_concept = 0.0
        sb_concept = 0.0

        if invoice.move_type in ("in_invoice", "in_refund"):
            for line in iwdl_id.xml_ids:
                base += convert(line.account_invoice_line_id.price_subtotal)
            rate_tuple = self._get_rate(concept_id, residence, nature, base=base, inv_brw=invoice, date=ut_date)

            apply_income = apply_income and base >= rate_tuple[0] * rate_tuple[1] / 100.0
            subtract = rate_tuple[1] if apply_income else 0.0
            sb_concept = subtract
            for line in iwdl_id.xml_ids:
                base_line = convert(line.account_invoice_line_id.price_subtotal)
                wh = 0.0
                if apply_income:
                    wh_calc = (rate_tuple[0] / 100.0) * (rate_tuple[2] / 100.0) * base_line
                    if subtract >= wh_calc:
                        subtract -= wh_calc
                    else:
                        wh = wh_calc - subtract
                        subtract = 0.0
                line.write(
                    {
                        "wh": wh,
                        "raw_tax_ut": money2ut(wh, ut_date),
                        "sustract": subtract,
                        "base": base_line * (rate_tuple[0] / 100.0),
                        "raw_base_ut": money2ut(base_line, ut_date),
                        "rate_id": rate_tuple[5],
                        "porcent_rete": rate_tuple[2],
                        "concept_code": rate_tuple[4],
                    }
                )
                wh_concept += wh
        else:  # Clientes
            for line in invoice.invoice_line_ids:
                if line.concept_id.id == concept_id:
                    base += convert(line.price_subtotal)
            rate_tuple = self._get_rate(concept_id, residence, nature, base=0.0, inv_brw=invoice, date=ut_date)
            apply_income = apply_income and base >= rate_tuple[0] * rate_tuple[1] / 100.0
            sb_concept = rate_tuple[3] if apply_income else 0.0
            if apply_income:
                wh_concept = (rate_tuple[0] / 100.0) * rate_tuple[2] * base / 100.0 - sb_concept

        iwdl_id.write(
            {
                "amount": wh_concept,
                "raw_tax_ut": money2ut(wh_concept, ut_date),
                "subtract": sb_concept,
                "base_amount": base * (rate_tuple[0] / 100.0),
                "raw_base_ut": money2ut(base, ut_date),
                "retencion_islr": rate_tuple[2],
            }
        )
        return True

    def load_taxes(self):
        """Reconstruye las líneas XML y de concepto de retención de la factura vinculada."""
        self.ensure_one()
        ixwl_obj = self.env["account.wh.islr.xml.line"]
        iwdl_obj = self.env["account.wh.islr.doc.line"]

        if not self.invoice_id:
            return True

        concept_list = self._get_concepts(self.invoice_id)

        if self.invoice_id.move_type in ("in_invoice", "in_refund"):
            ixwl_obj.search([("islr_wh_doc_inv_id", "=", self.id)]).unlink()

            xmls = {}
            for move_line in self.invoice_id.line_ids:
                values = self._get_xml_lines(move_line)
                values["islr_wh_doc_inv_id"] = self.id
                if not values.get("invoice_number"):
                    raise UserError("Complete el número de factura de proveedor para poder calcular la retención.")
                xml_line = ixwl_obj.create(values)
                move_line.wh_xml_id = xml_line.id
                xmls.setdefault(move_line.concept_id.id, []).append(xml_line.id)

            iwdl_obj.search([("invoice_id", "=", self.invoice_id.id)]).unlink()
            for concept_id in concept_list:
                iwdl_id = iwdl_obj.create(
                    {
                        "islr_wh_doc_id": self.islr_wh_doc_id.id,
                        "concept_id": concept_id,
                        "invoice_id": self.invoice_id.id,
                        "xml_ids": [(6, 0, xmls.get(concept_id, []))],
                        "iwdi_id": self.id,
                    }
                )
                self._get_wh(iwdl_id, concept_id)
        else:
            iwdl_obj.search([("iwdi_id", "=", self.id)]).unlink()
            for concept_id in concept_list:
                iwdl_id = iwdl_obj.create(
                    {"islr_wh_doc_id": self.islr_wh_doc_id.id, "concept_id": concept_id, "invoice_id": self.invoice_id.id, "iwdi_id": self.id}
                )
                self._get_wh(iwdl_id, concept_id)
        return True
