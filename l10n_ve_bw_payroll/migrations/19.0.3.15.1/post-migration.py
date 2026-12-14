# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
"""v3.15.1: el recibo y la prenómina de empleados, obreros y honorarios ya no traen la tabla
«Días trabajados» (la fila «Asistencia» de Odoo); los recibos en borrador pierden sus filas."""
from odoo import SUPERUSER_ID, api

from odoo.addons.l10n_ve_bw_payroll.hooks import disable_worked_days


def migrate(cr, version):
    disable_worked_days(api.Environment(cr, SUPERUSER_ID, {}))
