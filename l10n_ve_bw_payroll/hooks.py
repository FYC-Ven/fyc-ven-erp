# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
"""Mapeo de cuentas del chart ve_bw a las reglas salariales.

account_debit/account_credit son company_dependent y el template de cuentas
no permite referencias XML cross-módulo, así que el mapeo se hace por código
de cuenta al instalar. Para re-ejecutarlo (p. ej. tras crear una compañía VE
nueva) desde odoo-bin shell:

    from odoo.addons.l10n_ve_bw_payroll.hooks import map_rule_accounts
    map_rule_accounts(env, env['res.company'].browse(<id>))

Adaptado para convivir con l10n_ve_full: MISSING_ACCOUNTS incluye todas las
cuentas de RULE_ACCOUNTS (no solo las agregadas en el bump 19.0.1.1.0 del
chart ve_bw), y post_init_hook también corre en compañías VE que usan otro
plan de cuentas (p. ej. l10n_ve) - se crean las cuentas propias de la
nómina con sus códigos ve_bw sin tocar nada de la otra localización.
"""
import logging

from .models.fyc_accounts import FYC_TEMPLATE, account_code

_logger = logging.getLogger(__name__)

# XML-ID de la regla -> (código cuenta débito, código cuenta crédito)
# Convención hr_payroll_account: una regla de monto NEGATIVO (deducción) lleva
# su pasivo en el slot de DÉBITO — el core invierte el signo y lo acredita
# (ver l10n_be_hr_payroll_account: "this is a credit, but the amount is
# negative"). Ponerlo en account_credit lo DEBITARÍA.
RULE_ACCOUNTS = {
    "rule_ve_reg_basic": ("610101", None),
    "rule_ve_reg_bnoct": ("610102", None),
    "rule_ve_reg_hed": ("610103", None),
    "rule_ve_reg_hen": ("610103", None),
    "rule_ve_reg_feriado": ("610104", None),
    "rule_ve_reg_comis": ("610105", None),
    "rule_ve_reg_bono_ns": ("610105", None),
    "rule_ve_reg_cesta": ("610201", "210502"),
    "rule_ve_reg_ivss_emp": ("210503", None),
    "rule_ve_reg_rpe_emp": ("210505", None),
    "rule_ve_reg_faov_emp": ("210504", None),
    "rule_ve_reg_islr": ("210507", None),
    "rule_ve_reg_embargo": ("210704", None),
    # Adelanto de sueldo (anticipo al empleado): la 2ª quincena lo cancela (la deducción va en
    # el slot de débito, ver convención arriba).
    "rule_ve_reg_adelanto": ("110202", None),
    "rule_ve_reg_adelanto_desc": ("110202", None),
    "rule_ve_reg_net": (None, "210501"),
    "rule_ve_reg_ivss_pat": ("610301", "210503"),
    "rule_ve_reg_rpe_pat": ("610303", "210505"),
    "rule_ve_reg_faov_pat": ("610302", "210504"),
    "rule_ve_reg_inces_pat": ("610304", "210506"),
    "rule_ve_reg_cepp_pat": ("610305", "210510"),
    # v2: el pago de utilidades consume la provisión (el gasto ya se devengó
    # mensualmente vía la corrida de provisiones).
    "rule_ve_util_util": ("210601", None),
    "rule_ve_util_inces_emp": ("210506", None),
    "rule_ve_util_islr": ("210507", None),
    "rule_ve_util_net": (None, "210501"),
    "rule_ve_util_cepp_pat": ("610305", "210510"),
    # Vacaciones (pagan contra las provisiones 2106xx)
    "rule_ve_vac_vac": ("210602", None),
    "rule_ve_vac_bvac": ("210603", None),
    "rule_ve_vac_ivss_emp": ("210503", None),
    "rule_ve_vac_rpe_emp": ("210505", None),
    "rule_ve_vac_faov_emp": ("210504", None),
    "rule_ve_vac_islr": ("210507", None),
    "rule_ve_vac_net": (None, "210501"),
    "rule_ve_vac_ivss_pat": ("610301", "210503"),
    "rule_ve_vac_rpe_pat": ("610303", "210505"),
    "rule_ve_vac_faov_pat": ("610302", "210504"),
    "rule_ve_vac_inces_pat": ("610304", "210506"),
    "rule_ve_vac_cepp_pat": ("610305", "210510"),
    # Liquidación (neto a 210508 Liquidaciones por Pagar)
    "rule_ve_liq_prest_gar": ("220101", None),
    "rule_ve_liq_prest_extra": ("610401", None),
    "rule_ve_liq_prest_trim": ("610401", None),
    "rule_ve_liq_int": ("220102", None),
    "rule_ve_liq_vac": ("210602", None),
    "rule_ve_liq_bvac": ("210603", None),
    "rule_ve_liq_util": ("210601", None),
    "rule_ve_liq_inces_util": ("210506", None),
    "rule_ve_liq_islr": ("210507", None),
    "rule_ve_liq_cepp_pat": ("610305", "210510"),
    "rule_ve_liq_net": (None, "210508"),
    # Obrero (pago semanal regular, Fase 1) — mismos conceptos legales que
    # Empleado, mismas cuentas.
    "rule_ve_obr_basic": ("610101", None),
    "rule_ve_obr_ivss_emp": ("210503", None),
    "rule_ve_obr_rpe_emp": ("210505", None),
    "rule_ve_obr_faov_emp": ("210504", None),
    "rule_ve_obr_islr": ("210507", None),
    "rule_ve_obr_net": (None, "210501"),
    "rule_ve_obr_ivss_pat": ("610301", "210503"),
    "rule_ve_obr_rpe_pat": ("610303", "210505"),
    "rule_ve_obr_faov_pat": ("610302", "210504"),
    "rule_ve_obr_inces_pat": ("610304", "210506"),
    # Honorarios Profesionales — cuentas propias de costo (no de gasto
    # operativo de nómina, confirmado con el usuario).
    "rule_ve_hon_net": (None, "210511"),
}

# Todas las cuentas que RULE_ACCOUNTS necesita, con el mismo nombre/tipo que
# trae el propio plan de cuentas ve_bw (data/template/account.account-ve_bw.csv
# de l10n_ve_bw_chart). Se crean si faltan -no solo en compañías con el chart
# ve_bw instalado desde el inicio (ver post_init_hook), sino también en
# compañías VE que ya tengan otro plan de cuentas (p. ej. l10n_ve), para poder
# convivir con una localización de facturación distinta sin pisarla.
MISSING_ACCOUNTS = [
    ("110202", "Cuentas por Cobrar Empleados", "asset_current"),
    ("610101", "Sueldos y Salarios", "expense"),
    ("610102", "Bono Nocturno", "expense"),
    ("610103", "Horas Extras", "expense"),
    ("610104", "Días Feriados y de Descanso Trabajados", "expense"),
    ("610105", "Bonificaciones e Incentivos", "expense"),
    ("610201", "Cesta Ticket (Beneficio de Alimentación)", "expense"),
    ("210502", "Cesta Ticket por Pagar", "liability_current"),
    ("210503", "IVSS por Pagar", "liability_current"),
    ("210505", "RPE (Paro Forzoso) por Pagar", "liability_current"),
    ("210504", "FAOV por Pagar", "liability_current"),
    ("210507", "Retención ISLR Empleados (AR-I) por Pagar", "liability_current"),
    ("210704", "Otras Cuentas por Pagar", "liability_current"),
    ("210501", "Sueldos y Salarios por Pagar", "liability_current"),
    ("610301", "Aporte Patronal IVSS", "expense"),
    ("610303", "Aporte Patronal RPE (Paro Forzoso)", "expense"),
    ("610302", "Aporte Patronal FAOV", "expense"),
    ("610304", "Aporte Patronal INCES", "expense"),
    ("210506", "INCES por Pagar", "liability_current"),
    ("610305", "Aporte Contribución Especial de Pensiones", "expense"),
    ("210510", "Contribución Especial de Pensiones por Pagar", "liability_current"),
    ("210601", "Provisión para Utilidades", "liability_current"),
    ("210602", "Provisión para Vacaciones", "liability_current"),
    ("210603", "Provisión para Bono Vacacional", "liability_current"),
    ("220101", "Provisión para Prestaciones Sociales (Garantía)", "liability_non_current"),
    ("610401", "Gasto por Prestaciones Sociales", "expense"),
    ("220102", "Provisión para Intereses sobre Prestaciones Sociales", "liability_non_current"),
    ("210508", "Liquidaciones por Pagar", "liability_current"),
    ("510105", "Honorarios Profesionales", "expense_direct_cost"),
    ("210511", "Honorarios Profesionales por Pagar", "liability_current"),
    ("430105", "Ganancia por Redondeo", "income_other"),
]

# Estructura -> (código, nombre) del diario de nómina. Los diarios se crean a mano
# en la instancia y se pierden cuando Odoo.sh reinicia la base de una rama de
# desarrollo; aquí se recrean y se asignan solos (sin pisar uno ya configurado).
SALARY_JOURNAL = ("SUEL", "Sueldos y Salarios")
HONORARIOS_JOURNAL = ("HONO", "Honorarios Profesionales")
STRUCTURE_JOURNALS = {
    "structure_ve_regular": SALARY_JOURNAL,
    "structure_ve_utilidades": SALARY_JOURNAL,
    "structure_ve_vacaciones": SALARY_JOURNAL,
    "structure_ve_liquidacion": SALARY_JOURNAL,
    "structure_ve_obrero": SALARY_JOURNAL,
    "structure_ve_honorarios": HONORARIOS_JOURNAL,
}


def _ensure_accounts(env, company):
    if company.chart_template == FYC_TEMPLATE:
        return  # las cuentas vienen en el plan de FYC: crear las de aquí duplicaría códigos
    Account = env["account.account"].with_company(company)
    for code, name, account_type in MISSING_ACCOUNTS:
        if not Account.search_count([
                ("code", "=", code), ("company_ids", "in", company.id)], limit=1):
            Account.create({
                "code": code,
                "name": name,
                "account_type": account_type,
                "company_ids": [(6, 0, [company.id])],
            })
            _logger.info("l10n_ve_bw_payroll: cuenta %s creada en %s", code, company.name)


def _ensure_journals(env, company):
    Journal = env["account.journal"].with_company(company)
    rounding = env["account.account"].with_company(company).search([
        ("code", "=", account_code(company, "430105")), ("company_ids", "in", company.id)], limit=1)
    structs = []
    for xmlid, (code, name) in STRUCTURE_JOURNALS.items():
        struct = env.ref("l10n_ve_bw_payroll.%s" % xmlid, raise_if_not_found=False)
        if struct:
            structs.append((struct.with_company(company), code, name))
    # Un diario ya configurado en alguna estructura del grupo se reutiliza.
    journals = {}
    for struct, code, _name in structs:
        if struct.journal_id:
            journals.setdefault(code, struct.journal_id)
    for struct, code, name in structs:
        if struct.journal_id:
            continue
        journal = journals.get(code) or Journal.search([
            ("code", "=", code), ("company_id", "=", company.id)], limit=1)
        if not journal:
            journal = Journal.create({
                "name": name, "code": code, "type": "general",
                "company_id": company.id,
                "default_account_id": rounding.id if rounding else False,
            })
            _logger.info("l10n_ve_bw_payroll: diario %s creado en %s", code, company.name)
        journals[code] = journal
        struct.journal_id = journal


def map_rule_accounts(env, company):
    _ensure_accounts(env, company)
    _ensure_journals(env, company)
    Account = env["account.account"].with_company(company)

    def _account(code):
        account = Account.search([
            ("code", "=", code), ("company_ids", "in", company.id)], limit=1)
        if not account:
            _logger.warning(
                "l10n_ve_bw_payroll: cuenta %s inexistente en %s — la regla "
                "quedará sin mapear", code, company.name)
        return account

    for xmlid, (debit, credit) in RULE_ACCOUNTS.items():
        rule = env.ref("l10n_ve_bw_payroll.%s" % xmlid, raise_if_not_found=False)
        if not rule:
            continue
        rule = rule.with_company(company)
        # Escribir SIEMPRE ambos slots: un re-run debe limpiar mapeos viejos
        # (dos slots poblados generan líneas espejo que netean el pasivo a 0).
        employer = xmlid.endswith("_pat")
        rule.account_debit = _account(account_code(company, debit, employer)) if debit else False
        rule.account_credit = _account(account_code(company, credit, employer)) if credit else False

    # Conceptos adicionales creados por el usuario (ajustes de la prenómina)
    env["l10n.ve.payroll.concept"].with_context(active_test=False).search([])._map_accounts(company)

    # Las cuentas crédito de las reglas NET deben ser conciliables para poder
    # registrar el pago desde el payslip (exigencia de hr_payroll_account).
    for net_code in ("210501", "210508", "210511"):
        net_account = _account(account_code(company, net_code))
        if net_account and not net_account.reconcile:
            net_account.reconcile = True


# Conceptos que la compañía necesita desde el primer día. Se crean solo si no existe ya uno con ese
# nombre (puede haberlo creado el usuario a mano: ese no se toca).
DEFAULT_CONCEPTS = (
    {"name": "Permiso no remunerado", "kind": "deduccion", "by_hours": True, "company_id": False},
)


def ensure_default_concepts(env):
    Concept = env["l10n.ve.payroll.concept"].sudo().with_context(active_test=False)
    for vals in DEFAULT_CONCEPTS:
        if Concept.search_count([("name", "=ilike", vals["name"])]):
            continue
        Concept.create(vals)


# Estructuras que se pagan por montos totales: sin la tabla «Días trabajados» (la fila «Asistencia»).
NO_WORKED_DAYS_STRUCTURES = ("VEREG", "VEOBR", "VEHON")


def disable_worked_days(env):
    """Apaga las líneas de «Días trabajados» (Asistencia) en las nóminas de empleados, obreros y
    honorarios y quita las que ya tengan los recibos en borrador. Se paga por montos totales: esa
    fila sale con el sueldo mensual completo aunque en la 1ª quincena solo se pague el adelanto, y
    confunde. Si esta versión de hr_payroll no tiene el campo, avisa y no hace nada."""
    Structure = env["hr.payroll.structure"].sudo()
    if "use_worked_day_lines" not in Structure._fields:
        _logger.warning(
            "l10n_ve_bw_payroll: hr.payroll.structure no tiene use_worked_day_lines; "
            "«Días trabajados» (Asistencia) se sigue mostrando.")
        return False
    structures = Structure.search([("code", "in", NO_WORKED_DAYS_STRUCTURES)])
    structures.write({"use_worked_day_lines": False})
    drafts = env["hr.payslip"].sudo().search(
        [("struct_id", "in", structures.ids), ("state", "=", "draft")])
    drafts.worked_days_line_ids.unlink()
    return True


def post_init_hook(env):
    # Compañías con el chart ve_bw (el caso original del módulo) más cualquier otra compañía
    # fiscalmente venezolana que use un plan de cuentas distinto (p. ej. l10n_ve, via
    # l10n_ve_full) - MISSING_ACCOUNTS ya trae todo lo que RULE_ACCOUNTS necesita, así que
    # conviven sin pisar las cuentas ni los impuestos que ya tenga esa otra localización.
    companies = env["res.company"].search(
        ["|", ("chart_template", "=", "ve_bw"), ("account_fiscal_country_id.code", "=", "VE")]
    )
    if not companies:
        _logger.warning(
            "l10n_ve_bw_payroll: no se encontró ninguna compañía VE; "
            "las cuentas de las reglas quedaron sin mapear.")
    for company in companies:
        map_rule_accounts(env, company)
    ensure_default_concepts(env)
    disable_worked_days(env)
