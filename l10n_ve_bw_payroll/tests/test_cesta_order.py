# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo.tests import tagged

from .common import PayslipVeCommon


@tagged("post_install", "-at_install")
class TestCestaOrder(PayslipVeCommon):
    """El cesta ticket no suma al Neto y sale después de él."""

    def test_cesta_is_after_the_net_and_does_not_change_it(self):
        slip = self._make_payslip()
        self.assertAlmostEqual(self._line(slip, "VE_CESTA"), 40.0, places=2)
        lines = slip.line_ids.sorted(lambda l: (l.sequence, l.id))
        codes = lines.mapped("code")
        self.assertGreater(codes.index("VE_CESTA"), codes.index("NET"))
        net = self._line(slip, "BASIC") + self._line(slip, "VE_ISLR") + self._line(slip, "VE_IVSS_EMP") \
            + self._line(slip, "VE_RPE_EMP") + self._line(slip, "VE_FAOV_EMP")
        self.assertAlmostEqual(self._line(slip, "NET"), net, delta=0.05)

    def test_cesta_feeds_the_pension_base_even_after_the_net(self):
        # los aportes patronales (CEPP) usan la base con el cesta: debe calcularse antes de ellos
        slip = self._make_payslip()
        self.assertAlmostEqual(self._line(slip, "VE_CEPP_PAT"), 0.09 * 540.0, delta=0.05)

    def test_the_receipt_prints_the_cesta_after_the_net(self):
        slip = self._make_payslip()
        html, _kind = self.env["ir.actions.report"]._render_qweb_html(
            "l10n_ve_bw_payroll.report_payslip_ve", slip.ids)
        text = html if isinstance(html, str) else html.decode()
        self.assertIn("Beneficio pagado aparte", text)
        self.assertLess(text.index("Neto a Pagar"), text.index("Beneficio pagado aparte"))
