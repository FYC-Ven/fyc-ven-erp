from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Deja una sola secuencia de comprobantes de proveedor, sin huecos, sin retroceder el correlativo."""
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    main = env.ref("l10n_ve_full.sequence_purchase_wh_iva", raise_if_not_found=False)
    other = env.ref("l10n_ve_full.sequence_withholding_iva_in_invoice", raise_if_not_found=False)
    if not main:
        return
    # en una secuencia estándar el siguiente real está en number_next_actual: hay que copiarlo al cambiar de tipo
    number_next = max(seq.number_next_actual for seq in (main, other) if seq)
    main.write({"implementation": "no_gap", "number_next": number_next})
    if other:
        other.write({"active": False, "name": "Secuencia retención IVA proveedor (sin uso)"})
