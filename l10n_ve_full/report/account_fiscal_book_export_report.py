from odoo import api, models
from odoo.exceptions import UserError

from ..models.account_fiscal_book import EXPORT_COLUMNS


class AccountFiscalBookExportReport(models.AbstractModel):
    _name = "report.l10n_ve_full.report_fiscal_book_export"
    _description = "Libro Fiscal (Compra o Venta)"

    @api.model
    def _get_report_values(self, docids, data=None):
        if not docids:
            raise UserError("Se necesita seleccionar el libro fiscal a imprimir.")
        books = self.env["account.fiscal.book"].browse(docids)
        return {"data": books, "model": self, "columns": EXPORT_COLUMNS}

    @staticmethod
    def separador_cifra(valor):
        return "{:,.2f}".format(valor or 0.0).replace(",", "@").replace(".", ",").replace("@", ".")
