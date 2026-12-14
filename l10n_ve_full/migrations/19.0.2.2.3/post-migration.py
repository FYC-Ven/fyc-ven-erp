"""v2.2.3 ordena los libros fiscales cronologicamente (fecha y hora), con las notas de credito y de
debito despues de su factura. Reordena los libros que siguen en borrador; los confirmados no se tocan."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for book in env["account.fiscal.book"].search([("state", "=", "draft")]):
        book._order_book_lines()
