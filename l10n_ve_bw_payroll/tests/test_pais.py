from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPayrollCountry(TransactionCase):
    """Los datos de la nómina no pueden depender del país de la compañía que esté activa al instalar."""

    def test_categoria_cesta_es_de_venezuela(self):
        categoria = self.env.ref("l10n_ve_bw_payroll.salary_rule_category_cesta")
        self.assertEqual(categoria.country_id, self.env.ref("base.ve"))

    def test_categorias_de_las_reglas_coinciden_con_el_pais_de_su_estructura(self):
        reglas = self.env["hr.salary.rule"].search([("struct_id.country_id", "=", self.env.ref("base.ve").id)])
        self.assertTrue(reglas)
        for regla in reglas:
            pais = regla.category_id.country_id
            self.assertTrue(not pais or pais == regla.struct_id.country_id, regla.code)
