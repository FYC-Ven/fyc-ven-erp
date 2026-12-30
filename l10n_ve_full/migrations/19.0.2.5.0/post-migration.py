from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Correlativo de ISLR de proveedores: con año y mes, y sin huecos, sin retroceder la numeración."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    sequence = env.ref("l10n_ve_full.sequence_withholding_islr_doc_in_invoice", raise_if_not_found=False)
    if sequence:
        # en una secuencia estándar el siguiente real está en number_next_actual: hay que copiarlo al cambiar de tipo
        sequence.write({"prefix": "%(year)s%(month)s", "implementation": "no_gap",
                        "number_next": sequence.number_next_actual})
