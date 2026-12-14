import base64
import csv
import io
import time

from odoo import fields, models
from odoo.exceptions import UserError

from odoo.addons.l10n_ve_full.models.account_wh_islr_xml import CSV_TEMPLATE_FIELDNAMES as FIELDNAMES


class EmployeeIncomeWh(models.TransientModel):
    _name = "employee.income.wh"
    _description = "Importar Retenciones de ISLR a Empleados (CSV)"

    obj_file = fields.Binary(string="Archivo CSV", required=True)

    def _parse_csv(self, csv_file):
        data_file = io.StringIO(csv_file.decode("utf-8"))
        rows = list(csv.reader(data_file, delimiter=";"))
        if not rows or rows[0] != FIELDNAMES:
            raise UserError(
                "El archivo no tiene la estructura correcta. La primera línea debe ser exactamente:\n%s" % ";".join(FIELDNAMES)
            )
        return rows[1:]

    def _find_partner_by_document(self, document):
        """Busca el contacto por el mismo criterio que usa el resto del módulo para representar el
        documento de identidad en el XML: rif (personas jurídicas) o nacionalidad+cédula (personas
        naturales, ej. "V12345678"). Los empleados casi siempre son personas naturales, así que
        buscar solo por `rif` (como hacía el wizard original) nunca los encontraba."""
        rp_obj = self.env["res.partner"]
        partner = rp_obj.search([("rif", "=", document)])
        if partner:
            return partner
        nationality, identification_id = (document[:1], document[1:]) if document[:1] in ("V", "E") else (False, document)
        domain = [("identification_id", "=", identification_id)]
        if nationality:
            domain.append(("nationality", "=", nationality))
        return rp_obj.search(domain)

    def _parse_row(self, row, row_number):
        if len(row) != len(FIELDNAMES):
            raise UserError("Línea %s: se esperaban %s columnas y se encontraron %s" % (row_number, len(FIELDNAMES), len(row)))
        data = dict(zip(FIELDNAMES, row))

        partner = self._find_partner_by_document(data["RifRetenido"])
        if len(partner) != 1:
            raise UserError("Línea %s: no se encuentra un contacto único con RIF/cédula %s" % (row_number, data["RifRetenido"]))
        if not partner.people_type_individual:
            raise UserError("Línea %s: el contacto con RIF/cédula %s no tiene asignado el tipo de persona" % (row_number, data["RifRetenido"]))

        rate = self.env["account.wh.islr.rates"].search(
            [("code", "=", data["CodigoConcepto"]), ("name", "=", partner.people_type_individual.upper())]
        )
        if not rate:
            raise UserError("Línea %s: no se encuentra el concepto de retención con código %s" % (row_number, data["CodigoConcepto"]))

        try:
            date_ret = time.strptime(data["FechaOperacion"], "%d/%m/%Y")
        except ValueError:
            raise UserError("Línea %s: la fecha «%s» debe tener el formato DD/MM/AAAA" % (row_number, data["FechaOperacion"]))

        try:
            base = float(data["MontoOperacion"])
            porcent_rete = float(data["PorcentajeRetencion"])
        except ValueError:
            raise UserError("Línea %s: el monto o el porcentaje de retención no son números válidos" % row_number)

        return {
            "partner_id": partner.id,
            "partner_vat": data["RifRetenido"],
            "invoice_number": data["NumeroFactura"],
            "control_number": data["NumeroControl"],
            "concept_code": data["CodigoConcepto"],
            "concept_id": rate.concept_id.id,
            "rate_id": rate.id,
            "base": base,
            "porcent_rete": porcent_rete,
            "wh": base * porcent_rete / 100,
            "date_ret": time.strftime("%Y-%m-%d", date_ret),
            "islr_xml_wh_doc": self.env.context.get("active_id"),
            "type": "employee",
        }

    def process_employee_income_wh(self):
        self.ensure_one()
        active_id = self.env.context.get("active_id")
        if not active_id:
            raise UserError("Este asistente debe abrirse desde un documento de exportación de XML de ISLR.")

        rows = self._parse_csv(base64.decodebytes(self.obj_file))
        lines_vals = [self._parse_row(row, i + 2) for i, row in enumerate(rows)]

        self.env["account.wh.islr.xml.line"].search([("islr_xml_wh_doc", "=", active_id), ("type", "=", "employee")]).unlink()
        self.env["account.wh.islr.xml.line"].create(lines_vals)

        return {"type": "ir.actions.client", "tag": "reload"}
