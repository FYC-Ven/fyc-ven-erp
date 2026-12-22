# Revisión de SOLO LECTURA de las cuentas "fijas" que Odoo 19 necesita (no escribe nada: termina con rollback).
#
# Cómo usarlo (en la terminal de Odoo.sh del proyecto, rama main o testing):
#   1) escribir:  odoo-bin shell        y esperar  In [1]:
#   2) escribir:  %cpaste               (Enter)
#   3) pegar TODO este archivo          (clic derecho > Paste)
#   4) escribir en una línea sola:  --  (y Enter)
#   5) copiar lo que salga y enviarlo
#   6) salir con:  exit()
# Nada de esto es de Word: copiar desde este archivo de texto.

import collections
Campos = env['ir.model.fields'].sudo()
base = env['ir.module.module'].sudo().search([('name', '=', 'base')], limit=1)
print("Versión de Odoo:", base.latest_version)
print("Módulos de nómina/contabilidad:", env['ir.module.module'].sudo().search([('state', '=', 'installed'), '|', ('name', 'like', 'l10n_'), ('name', 'in', ('account_accountant', 'stock_account', 'account_asset', 'mrp_account'))]).mapped('name'))
problemas = []

def cuentas_de(modelo):
    return Campos.search([('model', '=', modelo), ('ttype', '=', 'many2one'), ('relation', '=', 'account.account')], order='name')

for c in env['res.company'].sudo().search([]):
    c = c.with_company(c)  # el código de cada cuenta depende de la compañía: sin esto salen vacíos
    print("\n" + "=" * 78)
    print("COMPAÑÍA:", c.name, "| plan (chart_template):", c.chart_template, "| país fiscal:", c.account_fiscal_country_id.code, "| moneda:", c.currency_id.name)
    cuentas = c.env['account.account'].sudo().search([('company_ids', 'in', c.id)])
    tipos = collections.Counter(cuentas.mapped('account_type'))
    print("Cuentas:", len(cuentas), "| grupos:", c.env['account.group'].sudo().search_count([('company_id', '=', c.id)]))
    print("Por tipo:", dict(tipos))
    for tipo in ('asset_receivable', 'liability_payable', 'equity_unaffected', 'asset_cash'):
        if not tipos.get(tipo):
            problemas.append("%s: no hay cuentas de tipo %s" % (c.name, tipo))
    if tipos.get('equity_unaffected', 0) != 1:
        problemas.append("%s: debe haber EXACTAMENTE 1 cuenta equity_unaffected y hay %s" % (c.name, tipos.get('equity_unaffected', 0)))
    sin_conc = cuentas.filtered(lambda a: a.account_type in ('asset_receivable', 'liability_payable') and not a.reconcile)
    if sin_conc:
        problemas.append("%s: cuentas por cobrar/pagar sin 'conciliar': %s" % (c.name, sin_conc.mapped('code')))

    print("\n-- 1) Cuentas por defecto de la compañía")
    for f in cuentas_de('res.company'):
        v = c[f.name]
        print("   %-8s %-52s %s" % ("OK" if v else "VACÍO", f.name, ("%s %s [%s]" % (v.code, v.name[:30], v.account_type)) if v else ""))
    print("\n-- 1b) Diarios por defecto de la compañía (diferidos, etc.)")
    for f in Campos.search([('model', '=', 'res.company'), ('ttype', '=', 'many2one'), ('relation', '=', 'account.journal')], order='name'):
        v = c[f.name]
        print("   %-8s %-52s %s" % ("OK" if v else "VACÍO", f.name, v.code if v else ""))
    print("\n-- 2) Grupos de impuestos (cuentas de cierre)")
    for g in c.env['account.tax.group'].sudo().search([('company_id', '=', c.id)]):
        print("   %-34s pagar=%s cobrar=%s anticipo=%s" % (g.name[:34], g.tax_payable_account_id.code or "VACÍO", g.tax_receivable_account_id.code or "VACÍO", g.advance_tax_payment_account_id.code or "-"))

    print("\n-- 3) Impuestos: líneas de impuesto sin cuenta")
    for t in c.env['account.tax'].sudo().search([('company_id', '=', c.id)]):
        sin = t.invoice_repartition_line_ids.filtered(lambda l: l.repartition_type == 'tax' and not l.account_id) | t.refund_repartition_line_ids.filtered(lambda l: l.repartition_type == 'tax' and not l.account_id)
        if sin and t.amount:
            print("   SIN CUENTA:", t.name, "(%s%%, %s)" % (t.amount, t.type_tax_use))
            problemas.append("%s: el impuesto %s tiene líneas de impuesto sin cuenta" % (c.name, t.name))
    print("   (fin; solo se listan los impuestos con monto que tienen líneas sin cuenta)")

    print("\n-- 4) Valores por defecto de clientes y categorías de producto")
    try:
        p = c.env['res.partner'].new({})
        print("   Cliente  por cobrar:", p.property_account_receivable_id.code or "VACÍO", "| por pagar:", p.property_account_payable_id.code or "VACÍO")
        if not p.property_account_receivable_id or not p.property_account_payable_id:
            problemas.append("%s: contacto nuevo sin cuenta por cobrar/pagar por defecto" % c.name)
    except Exception as e:
        print("   No se pudo comprobar el contacto:", e)
    try:
        cat = c.env['product.category'].sudo().search([], limit=1)
        if not cat:
            print("   (no hay categorías de producto: el módulo de productos no está instalado)")
        for f in cuentas_de('product.category'):
            v = cat[f.name]
            print("   Categoría 'All' %-44s %s" % (f.name, v.code if v else "VACÍO"))
    except Exception as e:
        print("   No se pudo comprobar la categoría:", e)

    print("\n-- 5) Diarios")
    for j in c.env['account.journal'].sudo().search([('company_id', '=', c.id)], order='type, code'):
        falta = j.type in ('bank', 'cash') and not j.default_account_id
        print("   %-6s %-8s %-34s cuenta=%s moneda=%s %s" % (j.code, j.type, j.name[:34], j.default_account_id.code or "-", j.currency_id.name or "-", "<-- SIN CUENTA" if falta else ""))
        if falta:
            problemas.append("%s: el diario %s no tiene cuenta" % (c.name, j.name))

print("\n" + "=" * 78)
print("RESUMEN: %s problema(s)" % len(problemas))
for p_ in problemas:
    print("  -", p_)
print("(Los campos VACÍO de la sección 1 no siempre son un problema: depende de los módulos instalados. Envíenlos igual.)")
env.cr.rollback()
