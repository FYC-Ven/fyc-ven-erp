"""Utilidad manual para el día en que la compañía de prueba ("VE Company") vuelva a aparecer con
la moneda VEF en vez de VES (reset de Odoo.sh por "Rebuild", por inactividad prolongada de la
rama, o por partir de una base de datos nueva). NO se instala ni se ejecuta automáticamente con el
módulo — es un archivo de conveniencia para uso manual desde el Shell de Odoo.sh, igual que
dev_seed.py.

Borra TODOS los asientos contables, retenciones de IVA/ISLR y libros fiscales ya registrados en
la compañía (Odoo no permite cambiar la moneda de una compañía con historial contable), y luego
la deja en VES. Úsalo solo sobre una compañía de pruebas cuyos datos sean descartables — no sobre
una compañía con contabilidad real.

Uso desde el Shell:

    from odoo.addons.l10n_ve_full.dev_reset_currency import reset_test_accounting_and_fix_currency
    reset_test_accounting_and_fix_currency(env)

Si la compañía no se llama exactamente "VE Company", pasa el nombre:

    reset_test_accounting_and_fix_currency(env, company_name="Mi Compañía de Pruebas")
"""

from odoo.addons.l10n_ve_full.hooks import fix_company_currency


def reset_test_accounting_and_fix_currency(env, company_name="VE Company"):
    company = env["res.company"].search([("name", "=", company_name)], limit=1)
    if not company:
        print("No se encontró la compañía %r, no se puede continuar." % company_name)
        return

    if company.currency_id.name == "VES":
        print("%s ya está en VES, no hay nada que hacer." % company.name)
        return

    # Documentos propios del módulo que referencian facturas via ondelete="restrict"
    # (account.wh.iva.line, account.wh.iva.line.tax, account.wh.islr.doc.invoices): hay que
    # cancelarlos y borrarlos antes de poder borrar las facturas mismas.
    for model in ["account.wh.iva", "account.wh.islr.doc", "account.fiscal.book"]:
        recs = env[model].search([("company_id", "=", company.id)])
        print("%s a borrar: %s" % (model, len(recs)))
        if recs:
            recs.action_cancel()
            recs.unlink()

    payments = env["account.payment"].search([("company_id", "=", company.id)])
    print("account.payment a borrar: %s" % len(payments))
    if payments:
        payments.action_draft()
        payments.unlink()

    moves = env["account.move"].search([("company_id", "=", company.id)])
    print("account.move a borrar: %s" % len(moves))
    if moves:
        moves.filtered(lambda m: m.state == "posted").button_draft()
        moves.unlink()

    restantes = env["account.move.line"].search_count([("company_id", "=", company.id)])
    print("Líneas contables restantes: %s" % restantes)
    if restantes:
        print("Quedaron líneas sin borrar; revisa el error antes de continuar (no se cambió la moneda).")
        return

    fix_company_currency(env)
    env.cr.commit()
    print("Moneda final de %s: %s" % (company.name, company.currency_id.name))
