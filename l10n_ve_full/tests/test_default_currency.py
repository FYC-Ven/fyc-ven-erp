from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestDefaultCurrency(TransactionCase):
    """Venezuela usa el Bolivar Soberano (VES) por defecto, no el Bolivar Fuerte (VEF)."""

    def test_venezuela_default_currency_is_ves(self):
        self.assertEqual(self.env.ref("base.ve").currency_id.name, "VES")

    def test_ves_is_active(self):
        self.assertTrue(self.env.ref("base.VES").active)

    def test_vef_is_archived_when_no_company_uses_it(self):
        from odoo.addons.l10n_ve_full.hooks import retire_vef

        vef = self.env["res.currency"].with_context(active_test=False).search([("name", "=", "VEF")], limit=1)
        if not vef or self.env["res.company"].search_count([("currency_id", "=", vef.id)]):
            self.skipTest("VEF no existe o una compañía todavía la usa")
        vef.active = True
        retire_vef(self.env)
        self.assertFalse(vef.active)
