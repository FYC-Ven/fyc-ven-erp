"""Puesta en marcha de una base NUEVA de FYC (sin transacciones): compañías, plan de cuentas,
impuestos, diarios, retenciones y cuentas de nómina.

Se puede usar de dos maneras:

1. Desde la laptop, con el script `herramientas/instalar_proyecto_fyc.py`, que llama al modelo
   `fyc.instalador` (ver `models/instalador.py`) con una clave de API de administrador.
2. Desde el Shell de Odoo.sh (odoo-bin shell):

    from odoo.addons.l10n_ve_fyc_chart.instalacion import instalar_fyc
    instalar_fyc(env)                  # ensayo: hace todo, muestra el informe y no guarda nada
    instalar_fyc(env, dry_run=False)   # lo hace de verdad

Se niega a trabajar con una compañía que ya tenga asientos: es solo para una base vacía.
Los RIF, direcciones, logos y números de cuenta bancaria se completan después en pantalla.
"""
import csv

from odoo.exceptions import UserError
from odoo.tools.misc import file_open

from odoo.addons.l10n_ve_full.hooks import (
    fix_company_currency, fix_iva_accounts_and_taxes, grant_accounting_groups, rename_accounting_menu)

from .models.template_ve_fyc import TEMPLATE

COMPANIAS = ("FYC Soluciones Integrales C. A.", "FYC Grupo")
NOMBRES_DE_FABRICA = ("My Company", "YourCompany", "My Company (San Francisco)", "Mi empresa")
# Módulos que el proyecto necesita, en el orden en que se instalan.
MODULOS = ("l10n_ve_full", "l10n_ve_fyc_chart", "l10n_ve_bw_payroll")


def _compania(env, nombre, es_la_principal):
    Company = env["res.company"].with_context(active_test=False)
    company = Company.search([("name", "=", nombre)], limit=1)
    if not company and es_la_principal:
        # Se aprovecha la compañía de fábrica si está vacía. Vale si tiene nombre de fábrica o si es la
        # única de la base (una base recién creada: Odoo.sh pone allí el nombre del proyecto).
        main = env.ref("base.main_company")
        es_de_fabrica = main.name in NOMBRES_DE_FABRICA or Company.search_count([]) == 1
        if es_de_fabrica and not main.root_id._existing_accounting():
            main.name = nombre
            company = main
    if not company:
        company = env["res.company"].create({"name": nombre, "country_id": env.ref("base.ve").id})
    if company.root_id._existing_accounting():
        raise UserError(
            "%s ya tiene asientos contables: este instalador es solo para una base sin transacciones." % nombre)
    return company


def esperado():
    """Cuentas y grupos que debe tener cada compañía, contados desde los CSV del plan."""
    cuentas = grupos = 0
    with file_open("l10n_ve_fyc_chart/data/template/account.account-ve_fyc.csv", "r") as handle:
        cuentas = sum(1 for _ in csv.DictReader(handle))
    with file_open("l10n_ve_fyc_chart/data/template/account.group-ve_fyc.csv", "r") as handle:
        grupos = sum(1 for _ in csv.DictReader(handle))
    return {"cuentas": cuentas, "grupos": grupos}


def estadisticas(env, company):
    scope = env(context=dict(env.context, allowed_company_ids=[company.id]))
    Account = scope["account.account"].with_company(company)
    return {
        "nombre": company.name,
        "moneda": company.currency_id.name,
        "plan": company.chart_template or "",
        "cuentas": Account.search_count([("company_ids", "in", company.id)]),
        "grupos": scope["account.group"].search_count([("company_id", "=", company.id)]),
        "diarios": scope["account.journal"].search_count([("company_id", "=", company.id)]),
        "asientos": scope["account.move"].search_count([("company_id", "=", company.id)]),
        "cuenta_itf": company.account_wh_itf_id.with_company(company).code or "",
    }


def diagnostico(env):
    """Estado de la base, en datos simples (se devuelve tal cual por la API). Solo lee."""
    Module = env["ir.module.module"]
    base = Module.search([("name", "=", "base")], limit=1)
    modulos = {m.name: m.state for m in Module.search([("name", "in", list(MODULOS))])}
    companias = env["res.company"].with_context(active_test=False).search([])
    return {
        "datos_de_ejemplo": bool(base.demo),
        "modulos": {nombre: modulos.get(nombre, "no existe") for nombre in MODULOS},
        "companias": [estadisticas(env, company) for company in companias],
        "esperado": esperado(),
        "companias_fyc": list(COMPANIAS),
    }


def instalar_fyc(env, dry_run=True, salida=print):
    # Si el módulo no está instalado, Odoo lo instalaría solo a mitad de la carga (y eso GUARDA en la
    # base): el ensayo dejaría de ser un ensayo.
    pendientes = env["ir.module.module"].search(
        [("name", "in", ("l10n_ve_fyc_chart", "l10n_ve_full")), ("state", "!=", "installed")])
    if pendientes:
        raise UserError("Instale primero en Aplicaciones: %s." % ", ".join(pendientes.mapped("shortdesc")))
    if env["ir.module.module"].search([("name", "=", "base")], limit=1).demo:
        salida("AVISO: esta base trae datos de ejemplo de Odoo (compañías de EE. UU., contactos, productos). "
               "Para el proyecto real use la rama de producción, que no los carga.")
    env.ref("base.VES").active = True
    companias = env["res.company"]
    for indice, nombre in enumerate(COMPANIAS):
        company = _compania(env, nombre, es_la_principal=indice == 0)
        company.write({"country_id": env.ref("base.ve").id})
        if company.chart_template != TEMPLATE:
            env["account.chart.template"].try_loading(TEMPLATE, company=company, install_demo=False)
        companias |= company

    admin = env.ref("base.user_admin")
    admin.write({"company_ids": [(4, c.id) for c in companias], "company_id": companias[0].id})

    fix_iva_accounts_and_taxes(env)
    fix_company_currency(env)
    grant_accounting_groups(env)
    rename_accounting_menu(env)

    nomina = "l10n.ve.payroll.concept" in env
    if nomina:
        from odoo.addons.l10n_ve_bw_payroll.hooks import post_init_hook
        post_init_hook(env)

    informe(env, companias, nomina, salida)
    if dry_run:
        env.cr.rollback()
        env.invalidate_all()
        salida("ENSAYO terminado: no se guardó nada. Para hacerlo de verdad: instalar_fyc(env, dry_run=False)")
    else:
        env.cr.commit()
        # Desde el shell, el servidor web no se entera solo: guarda en memoria las compañías de cada
        # usuario y daría «Access to unauthorized or invalid companies».
        env.registry.signal_changes()
        salida("LISTO. Si la pantalla muestra un error de compañías, ejecute en la terminal: odoosh-restart http")
    return True


def informe(env, companias, nomina, salida=print):
    for company in companias:
        scope = env(context=dict(env.context, allowed_company_ids=[company.id]))
        datos = estadisticas(env, company)
        salida("=" * 70)
        salida("%s | moneda: %s | plan: %s" % (datos["nombre"], datos["moneda"], datos["plan"]))
        salida("  cuentas: %s | grupos: %s | diarios: %s | asientos: %s" % (
            datos["cuentas"], datos["grupos"], datos["diarios"], datos["asientos"]))
        salida("  cuenta ITF: %s" % (datos["cuenta_itf"] or "SIN CUENTA"))
        if nomina:
            sin_cuenta = []
            for rule in scope["hr.salary.rule"].with_company(company).search(
                    [("struct_id.code", "in", ("VEREG", "VEOBR", "VEHON", "VEVAC", "VEUTIL", "VELIQ"))]):
                if rule.category_id.code in ("GROSS",) or rule.code == "GROSS":
                    continue
                if not (rule.account_debit or rule.account_credit):
                    sin_cuenta.append("%s/%s" % (rule.struct_id.code, rule.code))
            salida("  reglas de nómina sin cuenta (revisar): %s" % (", ".join(sin_cuenta) or "ninguna"))
