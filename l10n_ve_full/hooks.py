import logging

_logger = logging.getLogger(__name__)


def _get_free_code(company, account_env, code):
    """Devuelve `code` si está libre para la compañía, o el próximo entero libre."""
    while account_env.search_count([("company_ids", "in", company.id), ("code", "=", code)]):
        code = str(int(code) + 1)
    return code


# Plan de cuentas de FYC (módulo l10n_ve_fyc_chart): sus cuentas ya existen, no se crean otras.
FYC_TEMPLATE = "ve_fyc"
IVA_ACCOUNT_CODES = {"debito": "2172003", "credito": "1151004", "ret_compras": "2172004", "ret_ventas": "1151003"}
FYC_ACCOUNT_CODES = {
    "debito": "21050201", "credito": "110505", "ret_compras": "21050202", "ret_ventas": "110507",
    "islr_compras": "21050101", "islr_ventas": "110502",
    "itf": "610307", "igtf_cobrado": "21050304", "igtf_pagado": "610307",
}


def fix_iva_accounts_and_taxes(env):
    """Corrige el plan de cuentas/impuestos de IVA que trae `l10n_ve` incompleto: la cuenta de
    débito fiscal está mal tipada como activo, no existe cuenta para la retención de ITF, y las
    alícuotas de IVA que trae la compañía no tienen cuenta contable asociada. Agrega además las
    alícuotas vigentes (16%, 8%, 31%, exportación, exento) para venta y compra.
    """
    bad_sequences = env["ir.sequence"].search(
        [
            (
                "code",
                "in",
                [
                    "account.wh.iva.in_invoice",
                    "purchase.account.wh.iva.sequence",
                    "account.wh.islr.doc",
                    "account.wh.islr.doc.in_invoice",
                    "account.wh.islr.doc.out_invoice",
                ],
            ),
            ("company_id", "!=", False),
        ]
    )
    if bad_sequences:
        _logger.info(
            "l10n_ve_full: corrigiendo company_id de %s secuencias de retencion", len(bad_sequences)
        )
        bad_sequences.company_id = False

    companies = env["res.company"].search([("account_fiscal_country_id.code", "=", "VE")])
    for company in companies:
        Account = env["account.account"].with_company(company)
        Tax = env["account.tax"].with_company(company)

        is_fyc = company.chart_template == FYC_TEMPLATE
        codes = FYC_ACCOUNT_CODES if is_fyc else IVA_ACCOUNT_CODES

        def by_code(key):
            return Account.search([("company_ids", "in", company.id), ("code", "=", codes[key])], limit=1)

        debit_account = by_code("debito")
        if debit_account and debit_account.account_type != "liability_current":
            debit_account.account_type = "liability_current"

        credit_account = by_code("credito")

        purchase_wh_account = by_code("ret_compras")
        if purchase_wh_account and purchase_wh_account.account_type != "liability_current":
            purchase_wh_account.account_type = "liability_current"

        sale_wh_account = by_code("ret_ventas")

        Journal = env["account.journal"].with_company(company)

        ric_journal = Journal.search([("company_id", "=", company.id), ("code", "=", "RIC")], limit=1)
        if not ric_journal:
            ric_journal = Journal.create(
                {
                    "name": "Retención IVA Compras",
                    "code": "RIC",
                    "type": "purchase",
                    "company_id": company.id,
                }
            )
        riv_journal = Journal.search([("company_id", "=", company.id), ("code", "=", "RIV")], limit=1)
        if not riv_journal:
            riv_journal = Journal.create(
                {
                    "name": "Retención IVA Ventas",
                    "code": "RIV",
                    "type": "sale",
                    "company_id": company.id,
                }
            )

        if purchase_wh_account:
            Journal.search(
                [("company_id", "=", company.id), ("type", "=", "purchase"), ("default_iva_account", "=", False)]
            ).write({"default_iva_account": purchase_wh_account.id})
        if sale_wh_account:
            Journal.search(
                [("company_id", "=", company.id), ("type", "=", "sale"), ("default_iva_account", "=", False)]
            ).write({"default_iva_account": sale_wh_account.id})

        # No se busca la cuenta de retención de ISLR por código: el plan de cuentas de `l10n_ve`
        # puede tener el código "2175020" ya ocupado por una cuenta sin relación (en la práctica,
        # una instalación real lo tenía como "Adelanto de Clientes"), y reutilizarla mezclaría las
        # retenciones de ISLR con un concepto contable completamente distinto. En vez de eso, se
        # reutiliza la cuenta ya vinculada a los diarios RISC/RISV si existen (nuestro propio
        # dato, no una coincidencia de código), y si no, se crea una cuenta nueva con un código
        # realmente libre.
        # Nota: el codigo de account.journal esta limitado a 5 caracteres en el core de Odoo (lo
        # trunca en silencio via el ORM en vez de fallar) - "RISLRC"/"RISLRV" (6 caracteres) se
        # truncaban ambos a "RISLR" y colisionaban entre si. Se usan "RISC"/"RISV" (4 caracteres).
        ric_islr_journal = Journal.search([("company_id", "=", company.id), ("code", "=", "RISC")], limit=1)
        riv_islr_journal = Journal.search([("company_id", "=", company.id), ("code", "=", "RISV")], limit=1)
        if is_fyc:
            # En el plan FYC la retención que nos hacen los clientes es un activo y la que hacemos a
            # proveedores un pasivo: cada diario lleva la suya.
            ric_account, riv_account = by_code("islr_compras"), by_code("islr_ventas")
        else:
            islr_wh_account = ric_islr_journal.default_islr_account or riv_islr_journal.default_islr_account
            if islr_wh_account and islr_wh_account.name != "Retenciones de ISLR por Pagar":
                # Dato dañado por una ejecución previa de esta misma función antes de esta corrección.
                islr_wh_account = env["account.account"]
            if not islr_wh_account:
                islr_code = _get_free_code(company, Account, "2175020")
                islr_wh_account = Account.create(
                    {
                        "name": "Retenciones de ISLR por Pagar",
                        "code": islr_code,
                        "account_type": "liability_current",
                        "company_ids": [(6, 0, [company.id])],
                    }
                )
            ric_account = riv_account = islr_wh_account

        if not ric_islr_journal:
            ric_islr_journal = Journal.create(
                {
                    "name": "Retención ISLR Compras",
                    "code": "RISC",
                    "type": "purchase",
                    "company_id": company.id,
                    "is_islr_journal": True,
                    "default_islr_account": ric_account.id,
                }
            )
        elif ric_islr_journal.default_islr_account != ric_account:
            ric_islr_journal.default_islr_account = ric_account.id

        if not riv_islr_journal:
            riv_islr_journal = Journal.create(
                {
                    "name": "Retención ISLR Ventas",
                    "code": "RISV",
                    "type": "sale",
                    "company_id": company.id,
                    "is_islr_journal": True,
                    "default_islr_account": riv_account.id,
                }
            )
        elif riv_islr_journal.default_islr_account != riv_account:
            riv_islr_journal.default_islr_account = riv_account.id

        company_partner = company.partner_id.with_company(company)
        if not company_partner.purchase_islr_journal_id:
            company_partner.purchase_islr_journal_id = ric_islr_journal.id
        if not company_partner.sale_islr_journal_id:
            company_partner.sale_islr_journal_id = riv_islr_journal.id

        if is_fyc:
            for field_name, key in (("account_wh_itf_id", "itf"), ("account_debit_wh_igtf_id", "igtf_cobrado"),
                                    ("account_credit_wh_igtf_id", "igtf_pagado")):
                if not company[field_name]:
                    company[field_name] = by_code(key).id
        elif not company.account_wh_itf_id:
            itf_code = _get_free_code(company, Account, "2175019")
            itf_account = Account.create(
                {
                    "name": "Retenciones de ITF por Pagar",
                    "code": itf_code,
                    "account_type": "liability_current",
                    "company_ids": [(6, 0, [company.id])],
                }
            )
            company.account_wh_itf_id = itf_account.id

        broken = Tax.search(
            [("company_id", "=", company.id), ("name", "in", ["0% EXEMPT", "12%", "8%", "22%"])]
        )
        if broken:
            _logger.info(
                "l10n_ve_full: desactivando %s impuestos de IVA sin configurar en %s",
                len(broken),
                company.name,
            )
            broken.active = False

        tax_group = env["account.tax.group"].search(
            [("company_id", "=", company.id), ("name", "=", "IVA")], limit=1
        )
        if not tax_group:
            tax_group = env["account.tax.group"].create(
                {
                    "name": "IVA",
                    "company_id": company.id,
                    "country_id": company.account_fiscal_country_id.id,
                }
            )

        tax_defs = [
            ("IVA 16% (Ventas)", 16.0, "sale", "general", "IVA 16%", debit_account),
            ("IVA 8% (Ventas)", 8.0, "sale", "reducido", "IVA 8%", debit_account),
            ("IVA 31% (Ventas)", 31.0, "sale", "adicional", "IVA 31%", debit_account),
            ("IVA 0% Exportación (Ventas)", 0.0, "sale", "general", "IVA 0%", False),
            ("Exento (Ventas)", 0.0, "sale", "exento", "Exento", False),
            ("IVA 16% (Compras)", 16.0, "purchase", "general", "IVA 16%", credit_account),
            ("IVA 8% (Compras)", 8.0, "purchase", "reducido", "IVA 8%", credit_account),
            ("IVA 31% (Compras)", 31.0, "purchase", "adicional", "IVA 31%", credit_account),
            ("Exento (Compras)", 0.0, "purchase", "exento", "Exento", False),
        ]
        taxes_by_name = {}
        for name, amount, use, appl_type, label, account in tax_defs:
            existing = Tax.search([("company_id", "=", company.id), ("name", "=", name)], limit=1)
            if existing:
                if existing.tax_group_id != tax_group:
                    existing.tax_group_id = tax_group.id
                taxes_by_name[name] = existing
                continue
            vals = {
                "name": name,
                "amount": amount,
                "amount_type": "percent",
                "type_tax_use": use,
                "appl_type": appl_type,
                "invoice_label": label,
                "company_id": company.id,
                "tax_group_id": tax_group.id,
            }
            if account:
                vals["invoice_repartition_line_ids"] = [
                    (0, 0, {"document_type": "invoice", "repartition_type": "base"}),
                    (0, 0, {"document_type": "invoice", "repartition_type": "tax", "account_id": account.id}),
                ]
                vals["refund_repartition_line_ids"] = [
                    (0, 0, {"document_type": "refund", "repartition_type": "base"}),
                    (0, 0, {"document_type": "refund", "repartition_type": "tax", "account_id": account.id}),
                ]
            taxes_by_name[name] = Tax.create(vals)

        # El impuesto de venta/compra por defecto de la compañía se aplica automáticamente a
        # productos nuevos. Si sigue vacío o apunta a uno de los impuestos rotos que acabamos de
        # desactivar, lo reemplazamos por el IVA 16% correcto.
        if not company.account_sale_tax_id.active:
            company.account_sale_tax_id = taxes_by_name["IVA 16% (Ventas)"].id
        if not company.account_purchase_tax_id.active:
            company.account_purchase_tax_id = taxes_by_name["IVA 16% (Compras)"].id


def fix_company_currency(env):
    """`l10n_ve` todavía asigna VEF (Bolívar Fuerte, reemplazado por la reconversión monetaria
    de 2018) como moneda por defecto de las compañías venezolanas, en vez de VES (Bolívar
    Soberano/Digital, la moneda oficial vigente). Solo se corrige si la compañía todavía no tiene
    ningún asiento contable registrado: Odoo bloquea el cambio de moneda de una compañía con
    historial contable, y forzarlo dejaría todos los montos históricos "reinterpretados" en la
    moneda nueva sin ninguna conversión real.
    """
    ves = env.ref("base.VES", raise_if_not_found=False) or env["res.currency"].search([("name", "=", "VES")], limit=1)
    if not ves:
        _logger.warning("l10n_ve_full: no se encontró la moneda VES en esta base, no se corrige la moneda de la compañía")
        return

    companies = env["res.company"].search(
        [("account_fiscal_country_id.code", "=", "VE"), ("currency_id.name", "=", "VEF")]
    )
    for company in companies:
        has_entries = env["account.move.line"].search_count([("company_id", "=", company.id)])
        if has_entries:
            _logger.warning(
                "l10n_ve_full: %s usa VEF pero ya tiene %s asientos contables; no se cambia la moneda "
                "automáticamente. Revísese manualmente si corresponde.",
                company.name,
                has_entries,
            )
            continue
        _logger.info("l10n_ve_full: corrigiendo moneda de %s de VEF a VES", company.name)
        company.currency_id = ves.id
    retire_vef(env)


def retire_vef(env):
    """El Bolívar Fuerte (VEF) ya no se usa: se archiva para que no salga en los selectores de
    moneda. Se salta si alguna compañía todavía lo tiene como moneda (Odoo no deja archivar la
    moneda de una compañía); en ese caso queda pendiente hasta que la compañía pase a VES."""
    vef = env["res.currency"].search([("name", "=", "VEF")], limit=1)
    if not vef:
        return
    if env["res.company"].sudo().search_count([("currency_id", "=", vef.id)]):
        _logger.warning("l10n_ve_full: VEF sigue siendo la moneda de una compañía; no se archiva")
        return
    vef.active = False


# Permisos que hacen visibles los menús de Contabilidad/Revisión y el de configuración fiscal.
# En una base nueva de Odoo 19 el usuario administrador solo trae facturación y el rol de asesor:
# sin "funciones de contabilidad" (readonly/user) la barra de Facturación no muestra Contabilidad.
ACCOUNTING_GROUP_XMLIDS = (
    "account.group_account_invoice",
    "account.group_account_readonly",
    "account.group_account_user",
    "account.group_account_manager",
    "l10n_ve_full.group_localizacion",
)


def grant_accounting_groups(env, users=None):
    """Da a `users` (por defecto el administrador) los permisos de contabilidad y de la
    localización. Idempotente."""
    users = users if users is not None else env.ref("base.user_admin")
    groups = [env.ref(xmlid, raise_if_not_found=False) for xmlid in ACCOUNTING_GROUP_XMLIDS]
    users.write({"group_ids": [(4, group.id) for group in groups if group]})


def rename_accounting_menu(env, name_es="Contabilidad", name_other="Accounting"):
    """El menú principal de contabilidad sale como "Facturación/Invoicing" en una base nueva;
    lo deja como Contabilidad/Accounting en cada idioma activo. Idempotente. Un cambio de
    versión del módulo `account` puede devolverle el nombre original: se vuelve a correr."""
    menu = env.ref("account.menu_finance", raise_if_not_found=False)
    if not menu:
        _logger.warning("l10n_ve_full: no se encontró el menú principal de contabilidad; no se renombra")
        return
    for code in env["res.lang"].search([("active", "=", True)]).mapped("code"):
        menu.with_context(lang=code).write({"name": name_es if code.startswith("es") else name_other})


def production_setup(env):
    """Puesta en marcha de una base NUEVA (producción) después de instalar `l10n_ve_full`, con la
    compañía ya configurada (país Venezuela). Solo hace correcciones seguras y repetibles:
    cuentas/impuestos de IVA y diarios de retención, moneda VES (si aún no hay asientos),
    permisos de contabilidad del administrador y nombre del menú. NO instala la nómina y NO carga
    datos de prueba (a diferencia de dev_seed.post_build_setup, que es solo para desarrollo).

    Uso desde el Shell:

        from odoo.addons.l10n_ve_full.hooks import production_setup
        production_setup(env)
    """
    fix_iva_accounts_and_taxes(env)
    fix_company_currency(env)
    grant_accounting_groups(env)
    rename_accounting_menu(env)
    env.cr.commit()
    print("production_setup listo: cuentas/impuestos de IVA, moneda, permisos y menú de contabilidad.")


def post_init_hook(env):
    fix_iva_accounts_and_taxes(env)
    fix_company_currency(env)
