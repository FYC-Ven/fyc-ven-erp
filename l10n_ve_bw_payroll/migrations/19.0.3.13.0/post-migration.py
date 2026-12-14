# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
"""v3.13 hace único por banco el número de control (común a todas las compañías): las
configuraciones que ya existían quedan con el mayor de sus contadores, para no repetir números."""


def migrate(cr, version):
    cr.execute("""
        UPDATE l10n_ve_payroll_bank b
           SET control_next = m.mx
          FROM (SELECT bank_format, MAX(control_next) AS mx
                  FROM l10n_ve_payroll_bank GROUP BY bank_format) m
         WHERE b.bank_format = m.bank_format AND b.control_next <> m.mx
    """)
