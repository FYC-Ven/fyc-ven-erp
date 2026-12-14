from unittest.mock import patch

import requests

from odoo.tests import TransactionCase, tagged

from ..models import bcv

HTML = """
<div id="euro" class="col-sm-12"><span> EUR</span><strong class="strong-tb"> 981,17880877</strong></div>
<div id="dolar" class="col-sm-12 "><div class="field-content"><div class="row recuadrotsmc">
<span> USD</span><strong class="strong-tb">%s</strong></div></div></div>
<div>Fecha Valor: <span class="date-display-single" property="dc:date"
content="2026-10-05T00:00:00-04:00">Lunes, 05 Octubre 2026</span></div>
"""


@tagged("post_install", "-at_install")
class TestBcv(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ves = cls.env.ref("base.VES")
        ves.active = True
        usd = cls.env.ref("base.USD")
        usd.active = True
        cls.company = cls.env["res.company"].create({"name": "Cia BCV", "currency_id": ves.id})
        Rate = cls.env["res.currency.rate"]
        Rate.create({"currency_id": usd.id, "company_id": cls.company.id,
                     "name": "2026-09-30", "inverse_company_rate": 859.0629})
        cls.rate = Rate.create({"currency_id": usd.id, "company_id": cls.company.id,
                                "name": "2099-12-31", "inverse_company_rate": 859.0629})

    def _run(self, html=None, error=None):
        target = "odoo.addons.l10n_ve_full.models.bcv._download"
        with patch(target, return_value=html, side_effect=error):
            return self.rate.action_fetch_bcv_rate()

    def test_parse(self):
        rates, value_date = bcv.parse_bcv(HTML % "871,36890000")
        self.assertAlmostEqual(rates["USD"], 871.3689, places=4)
        self.assertAlmostEqual(rates["EUR"], 981.17880877, places=6)
        self.assertEqual(value_date, "2026-10-05")

    def test_success_applies_rate(self):
        result = self._run(HTML % "871,36890000")
        self.assertEqual(result["params"]["type"], "success")
        self.assertAlmostEqual(self.rate.inverse_company_rate, 871.3689, places=4)

    def test_connection_failure_keeps_last_rate_and_warns(self):
        result = self._run(error=requests.exceptions.ConnectionError("sin red"))
        self.assertEqual(result["params"]["type"], "warning")
        self.assertIn("No se pudo obtener la tasa del BCV", result["params"]["message"])
        self.assertAlmostEqual(self.rate.inverse_company_rate, 859.0629, places=4)

    def test_page_without_rate_keeps_last_rate(self):
        result = self._run("<html>sin tasas</html>")
        self.assertEqual(result["params"]["type"], "warning")
        self.assertAlmostEqual(self.rate.inverse_company_rate, 859.0629, places=4)

    def test_suspicious_rate_is_not_applied(self):
        result = self._run(HTML % "5.000,00000000")
        self.assertEqual(result["params"]["type"], "warning")
        self.assertAlmostEqual(self.rate.inverse_company_rate, 859.0629, places=4)

    def test_past_rate_is_not_touched(self):
        past = self.env["res.currency.rate"].create({
            "currency_id": self.env.ref("base.USD").id, "company_id": self.company.id,
            "name": "2020-01-01", "inverse_company_rate": 100.0})
        self.assertFalse(past.bcv_can_fetch)
        target = "odoo.addons.l10n_ve_full.models.bcv._download"
        with patch(target, return_value=HTML % "871,36890000"):
            result = past.action_fetch_bcv_rate()
        self.assertEqual(result["params"]["type"], "warning")
        self.assertAlmostEqual(past.inverse_company_rate, 100.0, places=4)

