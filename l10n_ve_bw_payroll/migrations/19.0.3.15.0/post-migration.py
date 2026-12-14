# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
"""v3.15.0: el anticipo de sueldo pasa a 40 % por defecto y existe el concepto por horas
«Permiso no remunerado». Las compañias que seguian con el 45 % de fabrica pasan a 40 %; el % que
un empleado tenga en su contrato no se toca."""
import logging

from odoo import SUPERUSER_ID, api

from odoo.addons.l10n_ve_bw_payroll.hooks import ensure_default_concepts

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    companies = env["res.company"].search([("l10n_ve_advance_pct", "=", 45.0)])
    if companies:
        _logger.info("l10n_ve_bw_payroll: anticipo de sueldo 45 %% -> 40 %% en %s", companies.mapped("name"))
        companies.write({"l10n_ve_advance_pct": 40.0})
    ensure_default_concepts(env)
