# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .ve_currency import usd_to_company

# Flag de hr.salary.rule que define cada base legal venezolana.
VE_BASE_FLAGS = {
    "cotizable": "l10n_ve_salarial",           # IVSS / RPE / FAOV (salario, art. 104 LOTTT)
    "normal": "l10n_ve_in_salario_normal",     # vacaciones, bono vacacional, referencia general
    "inces": "l10n_ve_in_inces_base",          # INCES 2% (normal sin HE ni accidentales)
    "islr": "l10n_ve_in_islr_base",            # retención ISLR (AR-I)
    "pension": "l10n_ve_in_pension_base",      # CEPP 9% (todo pago, salarial o no)
}


class HrPayslip(models.Model):
    _inherit = "hr.payslip"

    l10n_ve_payment_date = fields.Date(
        string="Fecha de pago (VE)",
        compute="_compute_l10n_ve_payment_date", store=True, readonly=False,
        help="Fecha prevista de pago: su tasa BCV rige todos los montos "
             "legales en Bs y el contravalor del recibo.")
    l10n_ve_bcv_rate = fields.Float(
        string="Tasa BCV (Bs/moneda cía.)", digits=(16, 6),
        compute="_compute_l10n_ve_bcv_rate", store=True, readonly=False,
        help="Bolívares por unidad de la moneda de la compañía a la fecha de "
             "pago. Se congela al almacenarse; el gerente de nómina puede "
             "corregirla manualmente.")
    l10n_ve_total_ves = fields.Float(
        string="Neto en Bs", digits=(16, 2),
        compute="_compute_l10n_ve_total_ves")
    l10n_ve_run_id = fields.Many2one(
        "l10n.ve.payroll.run", string="Nómina VE", copy=False, index=True,
        ondelete="restrict", readonly=True,
        help="Corrida de nómina (prenómina/emisión/cierre) a la que pertenece este recibo.")
    l10n_ve_receipt_sent = fields.Datetime(
        string="Recibo enviado", copy=False, readonly=True,
        help="Cuándo se envió por correo el recibo de pago a su trabajador.")
    l10n_ve_adjust_ids = fields.One2many(
        "l10n.ve.payslip.adjust", "payslip_id", string="Ajustes",
        help="Conceptos agregados, modificados o quitados a mano mientras el recibo está en borrador.")

    @api.depends("date_to")
    def _compute_l10n_ve_payment_date(self):
        for slip in self:
            if not slip.l10n_ve_payment_date:
                slip.l10n_ve_payment_date = slip.date_to

    @api.depends("l10n_ve_payment_date", "company_id")
    def _compute_l10n_ve_bcv_rate(self):
        Currency = self.env["res.currency"]
        ves = self.env.ref("base.VES", raise_if_not_found=False)
        for slip in self:
            date = slip.l10n_ve_payment_date or slip.date_to
            rate = 0.0
            if ves and slip.company_id.currency_id == ves:
                # Compañía funcional en Bs: los montos ya están en Bs, la tasa
                # "Bs por unidad de moneda de la compañía" es 1 (sin depender
                # de que exista una fila de tasa para VES).
                rate = 1.0
            elif ves and date:
                # res.currency._convert cae en silencio a 1:1 sin tasa cargada;
                # aquí eso sería un recibo errado, así que solo se acepta una
                # tasa real (mismo guard que l10n.ve.ut._require_ves_rate).
                has_rate = self.env["res.currency.rate"].sudo().search_count([
                    ("currency_id", "=", ves.id),
                    ("company_id", "in", [slip.company_id.id, False]),
                    ("name", "<=", date),
                ], limit=1)
                if has_rate:
                    rate = Currency._get_conversion_rate(
                        slip.company_id.currency_id, ves, slip.company_id, date)
            slip.l10n_ve_bcv_rate = rate

    @api.depends("line_ids.total", "l10n_ve_bcv_rate")
    def _compute_l10n_ve_total_ves(self):
        for slip in self:
            net = sum(slip.line_ids.filtered(lambda l: l.code == "NET").mapped("total"))
            slip.l10n_ve_total_ves = net * (slip.l10n_ve_bcv_rate or 0.0)

    # ------------------------------------------------------------------
    # Helpers de cálculo — las reglas salariales son one-liners sobre esto.
    # Solo usan la intersección de APIs Enterprise/OCA (date_from/date_to,
    # employee, versión vía _ve_version) para portabilidad futura.
    # ------------------------------------------------------------------

    def _ve_version(self):
        """Contrato vigente del recibo (hr.version en 18/19; en un futuro
        adapter OCA sería el contract)."""
        self.ensure_one()
        return self.version_id

    def _ve_rate(self):
        self.ensure_one()
        if not self.l10n_ve_bcv_rate:
            # La tasa pudo cargarse en res.currency.rate DESPUÉS de crear el
            # recibo; el compute no depende de ese modelo, así que se reintenta
            # (nunca pisa un override manual: solo corre con el campo en 0).
            self._compute_l10n_ve_bcv_rate()
        if not self.l10n_ve_bcv_rate:
            raise UserError(_(
                "No hay tasa BCV (Bs) cargada al %s: cargue la tasa en "
                "Contabilidad > Monedas antes de "
                "calcular la nómina.", self.l10n_ve_payment_date or self.date_to))
        return self.l10n_ve_bcv_rate

    def _ve_usd_to_company(self, amount):
        """Convierte un monto indexado en USD (cesta ticket, piso IMI del CEPP)
        a la moneda de la compañía a la tasa de la fecha de pago. Con compañía
        en USD devuelve el monto tal cual (comportamiento original). Con
        compañía en Bs (u otra) exige una tasa USD cargada: res.currency._convert
        cae en silencio a 1:1 sin tasa, lo que aquí sería un recibo errado."""
        self.ensure_one()
        return usd_to_company(
            self.env, self.company_id, amount,
            self.l10n_ve_payment_date or self.date_to)

    def _ve_conv(self, rule_code, amount):
        """Monto expresado en la moneda del concepto `rule_code` (campo
        l10n_ve_currency de la regla) → moneda de la compañía, a la tasa de la
        fecha de pago. Conceptos en moneda de la compañía pasan sin cambio."""
        self.ensure_one()
        rule = self.struct_id.rule_ids.filtered(lambda r: r.code == rule_code)[:1]
        if rule and rule.l10n_ve_currency == "usd":
            return self._ve_usd_to_company(amount)
        return amount

    def _ve_wage_to_company(self, amount):
        """El sueldo se expresa en la moneda del concepto Sueldo Base DE LA
        ESTRUCTURA de este recibo (Empleado/Obrero/Honorarios pueden tener
        cada una la suya)."""
        self.ensure_one()
        basic = self.struct_id.rule_ids.filtered(lambda r: r.code == "BASIC")[:1]
        if basic and basic.l10n_ve_currency == "usd":
            return self._ve_usd_to_company(amount)
        return amount

    def _ve_param(self, code):
        """Parámetro legal vigente a la fecha del recibo (hr.rule.parameter)."""
        self.ensure_one()
        return self.env["hr.rule.parameter"]._get_parameter_from_code(
            code, self.date_to)

    def _ve_period_ratio(self):
        # Fail loud ante frecuencias no soportadas: un default silencioso
        # desmensualizaría topes y cesta (p. ej. bi-weekly son 26 pagos/año,
        # no 24 — soportarlo requiere ratio 12/26 y prorrateos documentados).
        sched = self._ve_version().schedule_pay or "monthly"
        # weekly: 52 semanas/año (LOTTT/LSS cotizan por lunes calendario, no por
        # cuota de 30 días — 12/52, misma convención que _ve_ivss_weekly). Con
        # este ratio, IVSS y RPE mensualizan y vuelven a semanalizar con el
        # mismo factor y cancelan exacto sobre la base semanal real.
        ratios = {"monthly": 1.0, "semi-monthly": 0.5, "weekly": 12.0 / 52.0}
        # El Obrero siempre se paga por semana: la estructura manda, no la
        # frecuencia que haya quedado en el contrato.
        if self.struct_id.code == "VEOBR":
            return ratios["weekly"]
        if sched not in ratios:
            raise UserError(_(
                "Frecuencia de pago '%s' no soportada por la nómina VE: use "
                "mensual o quincenal (semi-monthly).", sched))
        return ratios[sched]

    def _ve_is_quincenal_regular(self):
        """Nómina Regular de un empleado quincenal: paga el adelanto de sueldo en la 1ª quincena
        y el mes completo (menos el adelanto) en la 2ª."""
        self.ensure_one()
        return (self.struct_id.code == "VEREG"
                and (self._ve_version().schedule_pay or "monthly") == "semi-monthly")

    def _ve_half(self):
        """1 = 1ª quincena (días 1-15) de un empleado quincenal; 2 = 2ª quincena o cierre de mes
        (cualquier otra frecuencia/estructura cierra el mes en cada recibo)."""
        self.ensure_one()
        if self._ve_is_quincenal_regular() and self.date_to.day <= 15:
            return 1
        return 2

    def _ve_calc_ratio(self):
        """Ratio para MENSUALIZAR las bases del recibo. En la Nómina Regular quincenal la 2ª
        quincena ya trae el mes completo (Sueldo Base íntegro, variables y todas las
        deducciones), así que la base ya es mensual: ratio 1."""
        self.ensure_one()
        if self._ve_is_quincenal_regular():
            return 1.0
        return self._ve_period_ratio()

    def _ve_mondays(self):
        """Lunes cotizados en el recibo (semanas IVSS). Nómina Regular quincenal: 0 en la 1ª
        quincena (no cotiza) y todos los lunes del mes completo en la 2ª."""
        self.ensure_one()
        if self._ve_is_quincenal_regular():
            if self._ve_half() == 1:
                return 0
            date_from = self.date_to.replace(day=1)
        else:
            date_from = self.date_from
        first = date_from + timedelta(days=(0 - date_from.weekday()) % 7)
        if first > self.date_to:
            return 0
        return (self.date_to - first).days // 7 + 1

    # --- Adelanto de sueldo (nómina de empleados quincenal) ---

    def _ve_advance_pct(self):
        """% del adelanto sobre el sueldo base: el del contrato si lo tiene, si no el de la
        compañía (Ajustes > Nómina Venezuela)."""
        self.ensure_one()
        return (self._ve_version().l10n_ve_advance_pct
                or self.company_id.l10n_ve_advance_pct or 0.0)

    def _ve_advance_amount(self):
        """Adelanto de la 1ª quincena: % configurable del sueldo base MENSUAL."""
        self.ensure_one()
        return self._ve_monthly_wage() * self._ve_advance_pct() / 100.0

    def _ve_advance_paid(self):
        """Adelanto ya cobrado por el empleado en la 1ª quincena de este mismo mes (recibos no
        anulados): es lo que la 2ª quincena descuenta."""
        self.ensure_one()
        month_start = self.date_to.replace(day=1)
        slips = self.env["hr.payslip"].search([
            ("employee_id", "=", self.employee_id.id),
            ("struct_id.code", "=", "VEREG"),
            ("date_from", ">=", month_start),
            ("date_to", "<=", month_start + timedelta(days=14)),
            ("state", "!=", "cancel"),
            ("id", "not in", self.ids),
        ])
        return sum(line.total for slip in slips for line in slip.line_ids
                   if line.code == "VE_ADELANTO")

    # Semántica de esta localización: hr.version.wage es el SUELDO MENSUAL del empleado, sea cual
    # sea la frecuencia de pago (quincenal: 2.500 por quincena = contrato de 5.000).

    def _ve_monthly_wage(self):
        self.ensure_one()
        return self._ve_wage_to_company(self._ve_version().wage or 0.0)

    def _ve_basic_wage(self):
        """Sueldo Base: el sueldo mensual COMPLETO. FYC no controla las horas de los empleados, así
        que se paga por montos totales y el sueldo nunca se prorratea con las entradas de trabajo de
        Odoo (días trabajados, ausencias). Las horas no trabajadas (inasistencia, permiso no
        remunerado) se descuentan con el concepto «Permiso no remunerado», que es por horas; así no
        se descuentan dos veces. La 1ª quincena de un empleado quincenal no paga sueldo base: solo
        el anticipo."""
        self.ensure_one()
        if self._ve_is_quincenal_regular() and self._ve_half() == 1:
            return 0.0
        return self._ve_monthly_wage()

    def _ve_daily_wage(self):
        """Salario diario LOTTT: sueldo MENSUAL / 30 (base de HE y feriados),
        independiente de la frecuencia de pago."""
        return self._ve_monthly_wage() / 30.0

    def _ve_obrero_basic_wage(self):
        """Sueldo semanal del Obrero: el wage del contrato es MENSUAL (mismo
        criterio que Empleado); se semanaliza como salario diario × 7.
        Primera pasada sin prorrateo de ausencias dentro de la semana — known
        limit, igual que otras simplificaciones ya anotadas en el módulo."""
        self.ensure_one()
        return self._ve_daily_wage() * 7.0

    def _ve_monthly_base_from_history(self, flag, before_date):
        """Base MENSUAL real desde el último recibo regular validado antes de
        la fecha dada (suma de líneas cuyas reglas tienen `flag`, incluye
        variables); sin historial, el wage mensualizado."""
        self.ensure_one()
        slips = self.env["hr.payslip"].search([
            ("employee_id", "=", self.employee_id.id),
            ("state", "in", ("validated", "paid")),
            ("struct_id.code", "=", "VEREG"),
            ("date_to", "<=", before_date),
        ], order="date_to desc", limit=4)
        # Solo un recibo que cierra el mes trae la base mensual completa (la 1ª quincena solo
        # trae el adelanto).
        slip = slips.filtered(lambda s: s._ve_half() == 2)[:1]
        if slip:
            base = sum(line.total for line in slip.line_ids
                       if line.salary_rule_id[flag])
            # ponytail: en quincenal mensualiza dividiendo por el ratio del
            # último recibo; una comisión pagada UNA vez al mes se duplicaría
            # — aceptable mientras las variables se paguen por quincena.
            return base / slip._ve_calc_ratio()
        return self._ve_monthly_wage()

    def _ve_monthly_normal_prev(self):
        """Salario NORMAL del mes anterior al período (art. 121 LOTTT): base
        del pago de vacaciones y bono vacacional."""
        return self._ve_monthly_base_from_history(
            "l10n_ve_in_salario_normal", self.date_from)

    def _ve_util_average_daily(self):
        """Promedio diario del salario normal del ejercicio (art. 131 LOTTT):
        base del pago de utilidades. Agrupa los recibos regulares validados
        del año calendario por mes; sin historial, el sueldo del contrato."""
        self.ensure_one()
        slips = self.env["hr.payslip"].search([
            ("employee_id", "=", self.employee_id.id),
            ("state", "in", ("validated", "paid")),
            ("struct_id.code", "=", "VEREG"),
            ("date_from", ">=", self.date_to.replace(month=1, day=1)),
            ("date_to", "<=", self.date_to),
        ])
        if not slips:
            return self._ve_monthly_wage() / 30.0
        months = {}
        for slip in slips:
            key = (slip.date_to.year, slip.date_to.month)
            months[key] = months.get(key, 0.0) + sum(
                line.total for line in slip.line_ids
                if line.salary_rule_id.l10n_ve_in_salario_normal)
        return sum(months.values()) / len(months) / 30.0

    def _ve_hourly_wage(self):
        """Salario por hora: sueldo mensual / 30 = salario diario, y entre 8 horas."""
        # ponytail: jornada diurna estándar de 8 h (art. 173 LOTTT); si un
        # cliente pacta jornadas menores, leer del calendario laboral.
        return self._ve_daily_wage() / 8.0

    def _ve_base(self, kind, result_rules):
        """Suma de las líneas ya calculadas cuyas reglas integran la base
        `kind` (ver VE_BASE_FLAGS). result_rules viene del localdict."""
        self.ensure_one()
        flag = VE_BASE_FLAGS[kind]
        total = 0.0
        for rule in self.struct_id.rule_ids.filtered(lambda r: r[flag]):
            total += result_rules[rule.code]["total"]
        return total

    def _ve_monthly_base(self, kind, result_rules):
        """Base mensualizada: los topes legales son mensuales aunque el
        recibo sea quincenal."""
        ratio = self._ve_calc_ratio()
        return self._ve_base(kind, result_rules) / ratio if ratio else 0.0

    def _ve_capped_monthly_base(self, result_rules, cap_code):
        """Base cotizable mensual topada en N salarios mínimos (convertidos
        de Bs a moneda de compañía a la tasa BCV del recibo)."""
        sm_ves = self._ve_param("l10n_ve_minimum_wage_ves")
        cap_sm = self._ve_param(cap_code)
        cap = (cap_sm * sm_ves) / self._ve_rate()
        return min(self._ve_monthly_base("cotizable", result_rules), cap)

    # --- IVSS (LSS art. 66: cotización semanal por lunes del mes) ---

    def _ve_ivss_weekly(self, result_rules):
        base = self._ve_capped_monthly_base(result_rules, "l10n_ve_ivss_cap_sm")
        return base * 12.0 / 52.0

    def _ve_ivss_employee(self, result_rules):
        rate = self._ve_param("l10n_ve_ivss_emp_rate")
        return -(self._ve_ivss_weekly(result_rules) * rate * self._ve_mondays())

    def _ve_ivss_employer(self, result_rules):
        rates = self._ve_param("l10n_ve_ivss_pat_rates")
        rate = rates.get(self.company_id.l10n_ve_ivss_risk or "min")
        return self._ve_ivss_weekly(result_rules) * rate * self._ve_mondays()

    # --- RPE / Paro Forzoso (tope 10 SM): mismo esquema semanal por lunes que el IVSS ---
    # (confirmado por el contador del cliente: obreros por lunes de la semana; empleados en la
    # 2ª quincena con los lunes del mes completo, igual que el IVSS).
    # ponytail: base legal = salario normal del mes ANTERIOR; se usa el del
    # período (solo difiere el mes de un aumento y el tope Bs 1.300 hace la
    # diferencia < Bs 7). Cambiar a mes anterior si un auditor lo exige.

    def _ve_rpe_weekly(self, result_rules):
        base = self._ve_capped_monthly_base(result_rules, "l10n_ve_rpe_cap_sm")
        return base * 12.0 / 52.0

    def _ve_rpe_employee(self, result_rules):
        rate = self._ve_param("l10n_ve_rpe_emp_rate")
        return -(self._ve_rpe_weekly(result_rules) * rate * self._ve_mondays())

    def _ve_rpe_employer(self, result_rules):
        rate = self._ve_param("l10n_ve_rpe_pat_rate")
        return self._ve_rpe_weekly(result_rules) * rate * self._ve_mondays()

    # --- FAOV (LRPVH art. 30-33: 3% del salario integral, sin tope) ---

    def _ve_bono_vacacional_days(self):
        """Días de bono vacacional del año de servicio EN CURSO: 15 el primer
        año + 1 por año adicional, tope 30 (art. 192 LOTTT). El año en curso
        tras `years` cumplidos devenga 15 + years — misma fórmula que la
        fracción del finiquito (liquidacion_wizard)."""
        self.ensure_one()
        version = self._ve_version()
        start = version.contract_date_start or self.employee_id._get_first_contract_date()
        years = relativedelta(self.date_to, start).years if start else 0
        return min(15 + years, 30)

    def _ve_faov_base(self, result_rules):
        """Salario integral del período: normal + alícuotas de utilidades y
        bono vacacional (art. 122 LOTTT)."""
        normal = self._ve_base("cotizable", result_rules)
        util_days = self.company_id.l10n_ve_utilidades_days or 30
        return normal * (1 + util_days / 360.0 + self._ve_bono_vacacional_days() / 360.0)

    def _ve_faov_employee(self, result_rules):
        rate = self._ve_param("l10n_ve_faov_emp_rate")
        return -(self._ve_faov_base(result_rules) * rate)

    def _ve_faov_employer(self, result_rules):
        rate = self._ve_param("l10n_ve_faov_pat_rate")
        return self._ve_faov_base(result_rules) * rate

    # --- ISLR sobre sueldos (Decreto 1.808: % autodeterminado en el AR-I) ---

    def _ve_islr(self, result_rules):
        pct = self._ve_version().l10n_ve_ari_percentage
        if not pct:
            return 0.0
        return -(self._ve_base("islr", result_rules) * pct / 100.0)

    # --- INCES ---

    def _ve_inces_employer(self, result_rules):
        rate = self._ve_param("l10n_ve_inces_pat_rate")
        return self._ve_base("inces", result_rules) * rate

    def _ve_inces_utilidades(self, result_rules):
        """½% sobre utilidades pagadas, retenido al trabajador (art. 50
        Decreto-Ley INCES 2014). Solo en la estructura de Utilidades."""
        rate = self._ve_param("l10n_ve_inces_emp_rate")
        return -(self._ve_base("cotizable", result_rules) * rate)

    # --- Cesta ticket socialista (indexado en USD, criterio SCS 712/2024) ---

    def _ve_cesta_ticket(self):
        self.ensure_one()
        if not self._ve_version().l10n_ve_cesta_ticket:
            return 0.0
        if self._ve_half() == 1:
            return 0.0
        cesta = self._ve_usd_to_company(self._ve_param("l10n_ve_cesta_ticket_usd"))
        return cesta * self._ve_calc_ratio()

    # --- CEPP (Ley de Protección de las Pensiones 2024, 9% con piso IMI) ---

    def _ve_cepp_employer(self, result_rules):
        # ponytail: el piso IMI se aplica por recibo (prorrateado); la Forma
        # 19 DPP es por trabajador-MES, así que en un mes donde la nómina
        # regular quede bajo el piso Y se paguen utilidades, se sobre-declara
        # rate × (piso − base_regular). Dirección conservadora; la agregación
        # mensual exacta llega con el reporte Forma 19 DPP (v3).
        if self._ve_half() == 1:
            return 0.0
        rate = self._ve_param("l10n_ve_cepp_pat_rate")
        floor = self._ve_usd_to_company(self._ve_param("l10n_ve_imi_cepp_floor_usd"))
        monthly = self._ve_monthly_base("pension", result_rules)
        base = max(monthly, floor)
        return base * rate * self._ve_calc_ratio()

    # --- Ajustes manuales (conceptos adicionales) ---

    def action_ve_add_concept(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": _("Agregar concepto"),
            "res_model": "l10n.ve.adjust.wizard", "view_mode": "form", "target": "new",
            "context": {
                "default_payslip_id": self.id, "default_run_id": self.l10n_ve_run_id.id,
                "default_scope": "one"},
        }

    def _ve_concept_for(self, code):
        """Concepto adicional (catálogo de Conceptos) dueño de la regla `code`."""
        return self.env["l10n.ve.payroll.concept"].sudo().search([("code", "=", code)], limit=1)

    def _ve_fortnight(self):
        """Quincena en que cae el fin del período del recibo: '1' (días 1-15) o '2' (16-fin)."""
        self.ensure_one()
        return "1" if self.date_to.day <= 15 else "2"

    def _ve_adjust_has(self, code):
        """¿Aplica el concepto adicional `code` a este recibo? Sí si se agregó a mano; si es un
        concepto Fijo de la quincena que corresponde; o si es de una sola vez y lo tomó la corrida
        de este recibo. Un concepto por horas solo se descuenta donde se paga el sueldo (2ª
        quincena en un empleado quincenal)."""
        self.ensure_one()
        concept = self._ve_concept_for(code)
        if concept.by_hours and self._ve_half() == 1:
            return False
        if any(a.kind == "add" and a.rule_id.code == code for a in self.l10n_ve_adjust_ids):
            return True
        if not (concept and concept.active):
            return False
        if concept.company_id and concept.company_id != self.company_id:
            return False
        if concept.auto_apply:  # Fijo: en cada pago de la quincena que corresponda
            return concept.fortnight in ("both", self._ve_fortnight())
        if concept.fixed_amount:  # no fijo con monto: una sola vez, en la corrida que lo tomó
            return bool(self.l10n_ve_run_id) and concept.once_run_id == self.l10n_ve_run_id
        return False

    def _ve_concept_base(self, concept, result_rules):
        """(base, ya retenido) de un concepto porcentual con «Aplica sobre»: lo que suman en este
        recibo los conceptos base y, si se calcula sobre el acumulado del mes, también lo de los
        recibos anteriores del mismo mes del trabajador y lo que ese concepto ya descontó en ellos."""
        self.ensure_one()
        codes = concept.base_concept_ids.mapped("code")
        base = 0.0
        for code in codes:
            try:
                base += result_rules[code]["total"]
            except KeyError:
                pass
        retained = 0.0
        if concept.base_period == "month":
            domain = [
                ("employee_id", "=", self.employee_id.id), ("struct_id", "=", self.struct_id.id),
                ("state", "!=", "cancel"), ("date_to", ">=", self.date_to.replace(day=1)),
                ("date_to", "<", self.date_to)]
            if isinstance(self.id, int):
                domain.append(("id", "!=", self.id))
            for slip in self.env["hr.payslip"].sudo().search(domain):
                for line in slip.line_ids:
                    if line.code in codes:
                        base += line.total
                    elif line.code == concept.code:
                        retained -= line.total  # las deducciones vienen en negativo
        return base, retained

    def _ve_adjust_amount(self, code, base, result_rules=None):
        """Monto (con signo) del concepto adicional `code`. `base` es el Sueldo Base ya calculado
        (o, en Honorarios, el total de las asignaciones), para los conceptos porcentuales; si el
        concepto tiene «Aplica sobre», la base son esos conceptos. El valor agregado a mano en el
        recibo manda sobre el del concepto."""
        self.ensure_one()
        concept = self._ve_concept_for(code)
        retained = 0.0
        if concept and concept.is_percent and concept.base_concept_ids and result_rules is not None:
            base, retained = self._ve_concept_base(concept, result_rules)
        adj = self.l10n_ve_adjust_ids.filtered(
            lambda a: a.kind == "add" and a.rule_id.code == code)[:1]
        if adj:
            return adj._signed_value(base)
        if not concept:
            return 0.0
        amount = concept.amount
        if concept.by_hours:  # horas × salario por hora (sueldo mensual / 30 / 8)
            amount = amount * self._ve_hourly_wage()
        elif concept.is_percent:
            amount = max(base * concept._rate_at(self.date_to) / 100.0 - retained, 0.0)
        elif concept.amount_usd:
            amount = self._ve_usd_to_company(amount)
        return -amount if concept.kind == "deduccion" else amount

    # ------------------------------------------------------------------
    # Cierre de nómina (l10n.ve.payroll.run): una vez cerrada, el recibo no
    # se puede modificar. El paso a "paid" (registrar el pago) SÍ se permite.
    # ------------------------------------------------------------------

    _CLOSED_LOCKED_FIELDS = {
        "input_line_ids", "struct_id", "date_from", "date_to", "employee_id",
        "l10n_ve_payment_date", "l10n_ve_bcv_rate",
    }

    def _ve_check_run_not_closed(self):
        closed = self.filtered(lambda s: s.l10n_ve_run_id.state == "closed")
        if closed:
            raise UserError(_(
                "%s pertenece(n) a una nómina cerrada y no se puede(n) modificar.",
                ", ".join(closed.mapped("name"))))

    def write(self, vals):
        if self._CLOSED_LOCKED_FIELDS & set(vals):
            self._ve_check_run_not_closed()
        return super().write(vals)

    def unlink(self):
        self._ve_check_run_not_closed()
        return super().unlink()

    def compute_sheet(self):
        self._ve_check_run_not_closed()
        return super().compute_sheet()

    def action_payslip_cancel(self):
        self._ve_check_run_not_closed()
        return super().action_payslip_cancel()


class HrPayslipLine(models.Model):
    _inherit = "hr.payslip.line"

    def write(self, vals):
        self.slip_id._ve_check_run_not_closed()
        return super().write(vals)

    def unlink(self):
        self.slip_id._ve_check_run_not_closed()
        return super().unlink()


class HrPayslipInput(models.Model):
    _inherit = "hr.payslip.input"

    def write(self, vals):
        self.payslip_id._ve_check_run_not_closed()
        return super().write(vals)

    def unlink(self):
        self.payslip_id._ve_check_run_not_closed()
        return super().unlink()
