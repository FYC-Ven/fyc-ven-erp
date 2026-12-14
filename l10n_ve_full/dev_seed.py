"""Datos de prueba para retomar rápido las pruebas manuales en el ambiente de desarrollo después
de un build. NO se instala ni se ejecuta automáticamente con el módulo — es un archivo de
conveniencia para uso manual desde el Shell de Odoo.sh. Rutina completa recomendada después de
CADA build (un solo paso: actualiza el módulo si hace falta, corrige cuentas/impuestos de IVA, y
carga los datos de prueba):

    from odoo.addons.l10n_ve_full.dev_seed import post_build_setup
    post_build_setup(env)

Si en algún momento hace falta correr solo una parte (ej. cargar datos de prueba sin forzar la
actualización del módulo), las piezas siguen disponibles por separado: `seed_test_data(env)`.
"""

import time

from odoo import fields
from odoo.exceptions import UserError


def seed_test_data(env):
    company = env["res.company"].search([("name", "=", "VE Company")], limit=1)
    if not company:
        print("No se encontró 'VE Company', no se puede continuar.")
        return

    venezuela = env["res.country"].search([("code", "=", "VE")], limit=1)
    zulia = env["res.country.state"].search([("name", "=", "Zulia"), ("country_id", "=", venezuela.id)], limit=1)
    miranda = env["res.country.state"].search([("name", "=", "Miranda"), ("country_id", "=", venezuela.id)], limit=1)

    company.partner_id.write(
        {
            "rif": "J-12345678-4",
            "street": "calle 11",
            "city": "Maracaibo",
            "country_id": venezuela.id if venezuela else False,
            "state_id": zulia.id if zulia else False,
            "wh_iva_agent": True,
            "islr_withholding_agent": True,
            "contribuyente_seniat": "especial",
        }
    )

    vendor_vals = {
        "rif": "J-30000001-0",
        "street": "calle 11",
        "city": "Caracas",
        "country_id": venezuela.id if venezuela else False,
        "state_id": miranda.id if miranda else False,
        "company_type": "company",
        "wh_iva_agent": True,
        "islr_withholding_agent": True,
        "contribuyente_seniat": "especial",
        "supplier_rank": 1,
    }
    # Se busca por RIF, no por nombre, por la misma razón que el producto (evitar duplicados).
    vendor = env["res.partner"].search([("rif", "=", "J-30000001-0")], limit=1)
    if vendor:
        vendor.write(vendor_vals)
    else:
        vendor_vals["name"] = "Muebles Hervigon C.A."
        vendor = env["res.partner"].create(vendor_vals)

    concept = env["account.wh.islr.concept"].search([("name", "=", "Honorarios Profesionales No Mercantiles")], limit=1)
    # Se busca por referencia interna (default_code), no por nombre: el nombre es un campo traducible
    # y una búsqueda exacta por texto puede no encontrar el producto ya creado según el idioma activo,
    # lo que terminaba creando un producto duplicado cada vez que se corría este script.
    product = env["product.template"].search([("default_code", "=", "ISLR-TEST-01")], limit=1)
    if product:
        if concept:
            product.concept_id = concept.id
    else:
        product = env["product.template"].create(
            {
                "name": "Honorarios ISLR Prueba",
                "default_code": "ISLR-TEST-01",
                "type": "service",
                "purchase_ok": True,
                "concept_id": concept.id if concept else False,
            }
        )

    employee_vals = {
        "company_type": "person",
        "nationality": "V",
        "identification_id": "12345678",
        "people_type_individual": "pnre",
        "country_id": venezuela.id if venezuela else False,
    }
    # Se busca por nacionalidad+cédula (identification_id), no por rif: las personas naturales
    # normalmente no tienen el campo rif poblado (ver res_partner.py, create()).
    employee = env["res.partner"].search([("nationality", "=", "V"), ("identification_id", "=", "12345678")], limit=1)
    if employee:
        employee.write(employee_vals)
    else:
        employee_vals["name"] = "Empleado de Prueba"
        employee = env["res.partner"].create(employee_vals)

    if not env["account.ut"].search([], limit=1):
        env["account.ut"].create({"name": "UT 2026", "date": fields.Date.context_today(env["account.ut"]), "amount": 9.0})

    # with_company: sin esto, la factura toma la compañía activa del entorno del Shell en el
    # momento de correr el script (normalmente la compañía 1, la demo de EE.UU.), no la compañía
    # VE que este script ya validó arriba - dejaba la factura invisible al filtrar por VE Company.
    move_obj = env["account.move"].with_company(company)
    # Se busca por "ref" (marca estable), no por state=draft: una vez que el usuario confirma esta
    # factura de prueba, la búsqueda por state=draft deja de encontrarla y el script terminaba
    # creando una factura borrador nueva en cada corrida, duplicando el nro_ctrl "4545".
    existing_bill = move_obj.search(
        [("move_type", "=", "in_invoice"), ("partner_id", "=", vendor.id), ("company_id", "=", company.id), ("ref", "=", "SEED-DRAFT-BILL")],
        limit=1,
    )
    if not existing_bill:
        move_obj.create(
            {
                "move_type": "in_invoice",
                "partner_id": vendor.id,
                "company_id": company.id,
                "ref": "SEED-DRAFT-BILL",
                "invoice_date": fields.Date.context_today(env["account.move"]),
                "date": fields.Date.context_today(env["account.move"]),
                "nro_ctrl": "4545",
                "supplier_invoice_number": "123",
                "invoice_line_ids": [(0, 0, {"product_id": product.product_variant_id.id, "quantity": 1, "price_unit": 1000.0})],
            }
        )

    customer_vals = {
        "rif": "J-40000002-5",
        "street": "avenida Francisco de Miranda",
        "city": "Caracas",
        "country_id": venezuela.id if venezuela else False,
        "state_id": miranda.id if miranda else False,
        "company_type": "company",
        "wh_iva_agent": True,
        "contribuyente_seniat": "especial",
        "customer_rank": 1,
    }
    customer = env["res.partner"].search([("rif", "=", "J-40000002-5")], limit=1)
    if customer:
        customer.write(customer_vals)
    else:
        customer_vals["name"] = "Cliente Prueba C.A."
        customer = env["res.partner"].create(customer_vals)

    today = fields.Date.context_today(env["account.move"])
    tax_purchase = env["account.tax"].search([("name", "=", "IVA 16% (Compras)"), ("company_id", "=", company.id)], limit=1)
    tax_sale = env["account.tax"].search([("name", "=", "IVA 16% (Ventas)"), ("company_id", "=", company.id)], limit=1)

    # Factura de compra confirmada del período: para probar que "Vincular Facturas y Retenciones"
    # (Etapa 5.2) sí la recoge en invoice_ids/fb_id.
    confirmed_bill = move_obj.search(
        [
            ("move_type", "=", "in_invoice"),
            ("partner_id", "=", vendor.id),
            ("state", "=", "posted"),
            ("company_id", "=", company.id),
            ("ref", "=", "SEED-CONFIRMED-BILL"),
        ],
        limit=1,
    )
    if not confirmed_bill:
        confirmed_bill = move_obj.create(
            {
                "move_type": "in_invoice",
                "partner_id": vendor.id,
                "company_id": company.id,
                "ref": "SEED-CONFIRMED-BILL",
                "invoice_date": today,
                "date": today,
                "nro_ctrl": "4546",
                "supplier_invoice_number": "124",
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": product.product_variant_id.id,
                            "quantity": 1,
                            "price_unit": 500.0,
                            "tax_ids": [(6, 0, [tax_purchase.id])] if tax_purchase else False,
                        },
                    )
                ],
            }
        )
        confirmed_bill.action_post()

    # Factura de venta confirmada del período: prueba simétrica del lado de ventas.
    confirmed_sale = move_obj.search(
        [
            ("move_type", "=", "out_invoice"),
            ("partner_id", "=", customer.id),
            ("state", "=", "posted"),
            ("company_id", "=", company.id),
            ("ref", "=", "SEED-CONFIRMED-SALE"),
        ],
        limit=1,
    )
    if not confirmed_sale:
        confirmed_sale = move_obj.create(
            {
                "move_type": "out_invoice",
                "partner_id": customer.id,
                "company_id": company.id,
                "ref": "SEED-CONFIRMED-SALE",
                "invoice_date": today,
                "date": today,
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": product.product_variant_id.id,
                            "quantity": 1,
                            "price_unit": 800.0,
                            "tax_ids": [(6, 0, [tax_sale.id])] if tax_sale else False,
                        },
                    )
                ],
            }
        )
        confirmed_sale.action_post()

    # Factura de venta anulada del período: el libro de ventas (Etapa 5.2) debe mostrarla igual,
    # a diferencia del libro de compras que excluye las que no están confirmadas. Para ser un
    # documento fiscal real (con número de secuencia) debe confirmarse primero y anularse después
    # — anular directo desde borrador nunca asigna número, y ese caso se excluye a propósito del
    # libro (ver _get_invoice_domain).
    cancelled_sale = move_obj.search(
        [
            ("move_type", "=", "out_invoice"),
            ("partner_id", "=", customer.id),
            ("company_id", "=", company.id),
            ("ref", "=", "SEED-CANCELLED-SALE"),
        ],
        limit=1,
    )
    if not cancelled_sale:
        cancelled_sale = move_obj.create(
            {
                "move_type": "out_invoice",
                "partner_id": customer.id,
                "company_id": company.id,
                "ref": "SEED-CANCELLED-SALE",
                "invoice_date": today,
                "date": today,
                "invoice_line_ids": [(0, 0, {"product_id": product.product_variant_id.id, "quantity": 1, "price_unit": 300.0})],
            }
        )
    if not cancelled_sale.name:
        if cancelled_sale.state == "cancel":
            cancelled_sale.button_draft()
        cancelled_sale.action_post()
        cancelled_sale.button_cancel()

    lang = env["res.lang"].with_context(active_test=False).search([("code", "=", "es_VE")], limit=1)
    if lang and not lang.active:
        lang.active = True
    elif not lang:
        print("No se encontró el idioma es_VE en la lista de idiomas disponibles; instálalo manualmente si lo necesitas.")

    print(
        "Datos de prueba cargados: VE Company, Muebles Hervigon C.A. (proveedor), Cliente Prueba C.A. "
        "(cliente), producto de servicio, Unidad Tributaria, Empleado de Prueba (V-12345678), y 4 "
        "facturas: compra en borrador, compra confirmada, venta confirmada, venta anulada."
    )


def _upgrade_module(env, name="l10n_ve_full", retries=3, wait_seconds=10):
    """Fuerza la actualización real del módulo (ver lección operativa en el plan: los builds
    normales de esta rama de desarrollo no corren _auto_init() solos, así que un cambio de
    esquema -campo nuevo, restricción SQL- no se aplica sin esto). Reintenta si Odoo está
    procesando un cron y bloquea la operación (error transitorio ya visto en este ambiente)."""
    mod = env["ir.module.module"].search([("name", "=", name)], limit=1)
    if not mod:
        print("No se encontró el módulo %s instalado; nada que actualizar." % name)
        return
    for attempt in range(1, retries + 1):
        try:
            mod.button_immediate_upgrade()
            print("Módulo %s actualizado (estado: %s)." % (name, mod.state))
            return
        except UserError as exc:
            if "scheduled action" not in str(exc) or attempt == retries:
                raise
            print("Actualización bloqueada por un cron en curso, reintentando en %ss (intento %s/%s)..." % (wait_seconds, attempt, retries))
            env.cr.rollback()
            time.sleep(wait_seconds)


def _ensure_payroll_bw(env):
    """Instala l10n_ve_bw_chart/l10n_ve_bw_payroll si hace falta y mapea las cuentas de la
    nómina a VE Company (ver l10n_ve_bw_payroll/hooks.py) - sin esto, las reglas salariales
    quedan sin cuenta contable asignada. No hace nada si el módulo no está en esta rama (varias
    ramas de l10n_ve_full no traen la nómina), para no romper post_build_setup en ellas."""
    module_names = ["l10n_ve_bw_chart", "l10n_ve_bw_payroll"]
    modules = env["ir.module.module"].search([("name", "in", module_names)])
    if len(modules) < len(module_names):
        env["ir.module.module"].update_list()
        modules = env["ir.module.module"].search([("name", "in", module_names)])
    if not modules:
        return

    to_install = modules.filtered(lambda m: m.state != "installed")
    if to_install:
        to_install.button_immediate_install()
    else:
        # Ya instalados: aplica campos/vistas nuevos de la nómina (un build normal no lo hace)
        _upgrade_module(env, "l10n_ve_bw_payroll")

    company = env["res.company"].search([("name", "=", "VE Company")], limit=1)
    if not company:
        return
    try:
        from odoo.addons.l10n_ve_bw_payroll.hooks import map_rule_accounts
    except ImportError:
        return
    map_rule_accounts(env, company)


# Empleados de prueba de la nómina (cédula, cargo, sueldo por período quincenal, % AR-I, etc.).
PAYROLL_TEST_EMPLOYEES = [
    {"name": "Juan Alvarez", "identification_id": "65651652", "job_title": "Consultor",
     "job": "hr.job_consultant", "start": "2026-02-01", "wage": 5000.0, "ari": 3.0},
    {"name": "María Rodriguez", "identification_id": "6847817", "job_title": "Desarrollador con experiencia",
     "job": "hr.job_developer", "start": "2010-02-15", "wage": 500.0, "ari": 4.0, "birthday": "1965-08-07"},
    {"name": "Pedro Perez", "identification_id": "16098463", "job_title": "Consultor",
     "job": "hr.job_consultant", "start": "2020-02-01", "wage": 5000.0, "ari": 2.0},
]


def _ensure_single_department(env, company, name):
    """Deja UN solo departamento `name` para la compañía: si hay duplicados, conserva el más
    antiguo, mueve a él a sus empleados/versiones y archiva los sobrantes."""
    Department = env["hr.department"].with_context(active_test=False)
    departments = Department.search(
        [("name", "=", name), ("company_id", "in", [company.id, False])], order="id")
    if not departments:
        return env["hr.department"].with_company(company).create({"name": name, "company_id": company.id})
    keep, extras = departments[0], departments[1:]
    if not keep.active:
        keep.active = True
    if extras:
        for model in ("hr.employee", "hr.version"):
            Model = env[model].with_context(active_test=False)
            if "department_id" in Model._fields:
                Model.search([("department_id", "in", extras.ids)]).write({"department_id": keep.id})
        extras.write({"active": False})
        print("Departamento %s: se unificaron %s duplicado(s) en el id %s." % (name, len(extras), keep.id))
    return keep


def seed_employees(env):
    """Crea/actualiza (por cédula, idempotente) los empleados de prueba de la nómina de VE Company.
    No hace nada si la nómina (l10n_ve_bw_payroll) no está instalada en esta base."""
    struct_type = env.ref("l10n_ve_bw_payroll.structure_type_employee_ve", raise_if_not_found=False)
    company = env["res.company"].search([("name", "=", "VE Company")], limit=1)
    if not struct_type or not company:
        return

    Employee = env["hr.employee"].with_company(company).with_context(
        active_test=False, allowed_company_ids=[company.id])
    department = _ensure_single_department(env, company, "Desarrollo")
    calendar = env["resource.calendar"].search([("name", "=", "Standard 40 hours/week")], limit=1)         or env.ref("resource.resource_calendar_std", raise_if_not_found=False)
    contract_type = env.ref("hr.contract_type_permanent", raise_if_not_found=False)
    venezuela = env.ref("base.ve")

    for data in PAYROLL_TEST_EMPLOYEES:
        job = env.ref(data["job"], raise_if_not_found=False)
        values = {
            "identification_id": data["identification_id"], "job_title": data["job_title"],
            "marital": "single", "children": 0, "country_id": venezuela.id,
            "department_id": department.id, "job_id": job.id if job else False,
            "birthday": data.get("birthday", False),
            "wage": data["wage"], "schedule_pay": "semi-monthly", "structure_type_id": struct_type.id,
            "contract_date_start": data["start"], "contract_type_id": contract_type.id if contract_type else False,
            "resource_calendar_id": calendar.id if calendar else False,
            "l10n_ve_ari_percentage": data["ari"], "l10n_ve_ivss_contributor": True, "l10n_ve_cesta_ticket": True,
        }
        employee = Employee.search(
            [("identification_id", "=", data["identification_id"]), ("company_id", "=", company.id)], limit=1)
        if not employee:
            employee = Employee.create({"name": data["name"], "company_id": company.id})
        # Los campos viven en el empleado o en su versión (hr.version, Odoo 19): se escribe donde existan.
        version = employee.version_id
        employee_vals = {k: v for k, v in values.items() if k in employee._fields and k not in version._fields}
        version_vals = {k: v for k, v in values.items() if k in version._fields}
        if employee_vals:
            employee.write(employee_vals)
        if version_vals:
            version.write(version_vals)
    cedulas = [d["identification_id"] for d in PAYROLL_TEST_EMPLOYEES]
    found = Employee.search([("identification_id", "in", cedulas), ("company_id", "=", company.id)])
    missing = [d["name"] for d in PAYROLL_TEST_EMPLOYEES if d["identification_id"] not in found.mapped("identification_id")]
    if missing:
        raise UserError("No se pudieron crear todos los empleados de prueba de nómina; faltan: %s." % ", ".join(missing))
    print("Empleados de prueba de nómina listos (%s/%s): %s." % (
        len(found), len(cedulas), ", ".join(found.mapped("name"))))


def _ensure_admin_localizacion_group(env):
    """El usuario admin por defecto de una base de desarrollo nueva no pertenece al grupo
    l10n_ve_full.group_localizacion, así que no ve menús como "Actualizar Unidad Tributaria"
    aunque el módulo esté instalado (Odoo oculta un menú si no tienes acceso a su modelo).
    Idempotente: agregar un grupo ya presente no hace nada."""
    admin = env.ref("base.user_admin", raise_if_not_found=False)
    group = env.ref("l10n_ve_full.group_localizacion", raise_if_not_found=False)
    if not admin or not group:
        return
    admin.group_ids = [(4, group.id)]


def post_build_setup(env):
    """Rutina única a correr en el Shell después de cada build: actualiza el módulo si hace
    falta, corrige cuentas/impuestos de IVA y la moneda de la compañía, da acceso al usuario admin
    a la configuración fiscal, instala/mapea la nómina de BWEALTHICS si está presente en esta
    rama, y carga los datos de prueba. Reemplaza tener que correr por separado
    button_immediate_upgrade / fix_iva_accounts_and_taxes / fix_company_currency / seed_test_data.
    fix_company_currency() no toca nada si la compañía ya tiene asientos contables (ver
    dev_reset_currency.py para ese caso)."""
    from odoo.addons.l10n_ve_full.hooks import fix_company_currency, fix_iva_accounts_and_taxes

    _upgrade_module(env)
    fix_iva_accounts_and_taxes(env)
    fix_company_currency(env)
    _ensure_admin_localizacion_group(env)
    _ensure_payroll_bw(env)
    seed_employees(env)
    seed_test_data(env)
    env.cr.commit()
    print("Listo: módulo actualizado, cuentas/impuestos de IVA corregidos, y datos de prueba cargados.")
