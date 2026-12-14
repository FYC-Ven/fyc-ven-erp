# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .fyc_accounts import account_code
from .hr_payslip import VE_BASE_FLAGS

_logger = logging.getLogger(__name__)

# Estructuras donde viven los conceptos adicionales (Empleado y Obrero)
CONCEPT_STRUCTURES = (
    "l10n_ve_bw_payroll.structure_ve_regular",
    "l10n_ve_bw_payroll.structure_ve_obrero",
)
# Cuentas provisionales (mismas convenciones de RULE_ACCOUNTS): asignaciones como
# "Bonificaciones e Incentivos"; las deducciones llevan su pasivo en el slot de DÉBITO.
ACCOUNT_ASIGNACION = "610105"
ACCOUNT_DEDUCCION = "210704"
# Honorarios Profesionales: costo (510105) y retención de ISLR por pagar (210507)
HONORARIOS_STRUCTURE = "l10n_ve_bw_payroll.structure_ve_honorarios"
ACCOUNT_HON_ASIGNACION = "510105"
ACCOUNT_HON_DEDUCCION = "210507"
# Campos del concepto que se reflejan en su contrapartida de la 2ª quincena
COUNTERPART_FIELDS = {
    "counterpart_on", "counterpart_name", "name", "kind", "is_percent", "honorarios", "company_id",
    "amount", "amount_usd", "active", "auto_apply", "fortnight"}


class L10nVePayrollConcept(models.Model):
    """Concepto adicional de nómina (bono, viático, descuento...) creado por el usuario.

    Cada concepto genera una regla salarial (en Empleado y Obrero, o solo en Honorarios), de modo
    que sale como una línea propia en el recibo, en el asiento y en la prenómina.

    Tres formas de uso:
    - Fijo: se aplica solo, en cada pago que corresponda (por tipo de trabajador y quincena).
    - No fijo, con monto fijo: se aplica UNA SOLA VEZ, en la próxima corrida que se genere (del
      tipo que corresponda); esa corrida lo "consume" y no se vuelve a aplicar.
    - No fijo, sin monto fijo: se agrega a un recibo con su monto (ajuste, l10n.ve.payslip.adjust).

    Un concepto Fijo de la 1ª quincena puede llevar su "contrapartida" en la 2ª quincena (p. ej. un
    adelanto que se paga en la 1ª y se descuenta en la 2ª): es otro concepto, del tipo contrario y
    con el mismo valor, que se crea y mantiene solo y no aparece en la lista de conceptos."""
    _name = "l10n.ve.payroll.concept"
    _description = "Concepto adicional de nómina"
    _order = "name"

    name = fields.Char(string="Concepto", required=True)
    code = fields.Char(string="Código", readonly=True, copy=False, index=True)
    kind = fields.Selection(
        [("asignacion", "Asignación"), ("deduccion", "Deducción")],
        string="Tipo", required=True, default="asignacion")
    is_salary = fields.Boolean(
        string="Parte del salario",
        help="Sí: el concepto integra las bases legales igual que el sueldo base (cotiza "
             "IVSS/RPE/FAOV, grava ISLR, cuenta para INCES, CEPP, vacaciones, utilidades y "
             "prestaciones). No: sin ningún efecto legal (viáticos, gastos de representación).")
    by_hours = fields.Boolean(
        string="Por horas",
        help="Solo para una deducción: el valor son HORAS y el monto es horas × salario por hora "
             "(sueldo mensual / 30 = salario diario, entre 8 horas). Se descuenta en el recibo "
             "donde se paga el sueldo (en un empleado quincenal, la 2ª quincena). Ej.: "
             "«Permiso no remunerado».")
    is_percent = fields.Boolean(
        string="Porcentaje del sueldo base",
        help="Sí: el valor es un % del Sueldo Base del período (en Honorarios, del total de las "
             "asignaciones). No: es un monto.")
    company_id = fields.Many2one(
        "res.company", string="Compañía", default=lambda self: self.env.company,
        help="Compañía a la que aplica el concepto. Vacío = todas las compañías.")
    once_run_id = fields.Many2one(
        "l10n.ve.payroll.run", string="Aplicado en la corrida", readonly=True, copy=False,
        ondelete="set null",
        help="Para un concepto de una sola vez (no fijo, con monto fijo): la corrida que lo tomó. "
             "Si esa corrida se cancela, el concepto queda libre para la siguiente.")
    auto_apply = fields.Boolean(
        string="Fijo",
        help="Se aplica automáticamente a todos los pagos que correspondan, sin agregarlo recibo "
             "por recibo, según la quincena que se indique. Si NO es fijo y tiene monto fijo, se "
             "aplica una sola vez, en la próxima corrida.")
    fortnight = fields.Selection(
        [("both", "Ambas quincenas"), ("1", "1ª quincena"), ("2", "2ª quincena")],
        string="Quincena", default="both",
        help="En cuál quincena se aplica el concepto fijo (para las nóminas semanales cuenta la "
             "quincena en que cae el fin de la semana).")
    fixed_amount = fields.Boolean(
        string="Monto fijo",
        help="El monto vive en el concepto y es siempre el mismo. Si no se marca, el monto se "
             "indica recibo por recibo.")
    amount = fields.Float(
        string="Monto", digits=(16, 2),
        help="Monto del concepto en bolívares (o en dólares si marca \"Monto en $\"). Si el "
             "concepto es porcentual, es el porcentaje (p. ej. 10 = 10 % del sueldo base). En el "
             "asistente \"Agregar concepto\" se propone como valor, y se puede cambiar por recibo.")
    amount_usd = fields.Boolean(
        string="Monto en $",
        help="El monto está en dólares: se convierte a bolívares con la tasa de la fecha de pago "
             "del recibo, y siempre se paga en bolívares. Ej.: 40 $ con la tasa a 100 = 4.000 Bs.")
    honorarios = fields.Boolean(
        string="Honorarios",
        help="El concepto aplica solo a los trabajadores de la nómina de Honorarios Profesionales. "
             "Si no se marca, aplica a Empleados y Obreros.")
    base_concept_ids = fields.Many2many(
        "l10n.ve.payroll.concept", "l10n_ve_payroll_concept_base_rel", "concept_id", "base_id",
        string="Aplica sobre", domain="[('kind', '=', 'asignacion')]",
        help="Solo para una deducción porcentual (p. ej. una retención de impuesto): los "
             "conceptos sobre cuyo monto se calcula el porcentaje. Si queda vacío, se calcula "
             "sobre el sueldo base (en Honorarios, sobre todas las asignaciones).")
    base_period = fields.Selection(
        [("month", "Acumulado del mes"), ("slip", "Solo este recibo")],
        string="Calcular sobre", default="month",
        help="Acumulado del mes: suma lo pagado de esos conceptos en todo el mes y descuenta lo "
             "ya retenido en recibos anteriores del mismo mes (así se puede retener en la 2ª "
             "quincena sobre todo el mes). Solo este recibo: únicamente lo pagado en el recibo.")
    rate_ids = fields.One2many(
        "l10n.ve.payroll.concept.rate", "concept_id", string="Cambios de tasa", copy=False)
    counterpart_on = fields.Boolean(
        string="Aplicable en 2da quincena",
        help="Solo para un concepto Fijo de la 1ª quincena. Crea automáticamente, para la 2ª "
             "quincena, un concepto del tipo contrario (si este es una asignación, una deducción) "
             "con el mismo valor, que se resta de lo que se va a pagar.")
    counterpart_name = fields.Char(
        string="Concepto 2ª quincena",
        help="Nombre con el que sale en el recibo el concepto de la 2ª quincena.")
    counterpart_of_id = fields.Many2one(
        "l10n.ve.payroll.concept", string="Contrapartida de", readonly=True, copy=False,
        index=True, ondelete="cascade")
    counterpart_ids = fields.One2many(
        "l10n.ve.payroll.concept", "counterpart_of_id", string="Contrapartida", copy=False,
        context={"active_test": False})
    active = fields.Boolean(string="Activo", default=True)
    rule_ids = fields.One2many("hr.salary.rule", "l10n_ve_concept_id", string="Reglas")

    _name_uniq = models.Constraint("unique(name)", "Ya existe un concepto con ese nombre.")

    # --- generación de las reglas salariales -------------------------------------------------

    def _structures(self):
        self.ensure_one()
        if self.honorarios:
            return [self.env.ref(HONORARIOS_STRUCTURE)]
        return [self.env.ref(xmlid) for xmlid in CONCEPT_STRUCTURES]

    def _rule_vals(self, struct):
        self.ensure_one()
        is_asig = self.kind == "asignacion"
        salary = self.is_salary and is_asig and not self.honorarios
        # El % se calcula sobre el sueldo base; en Honorarios (sin sueldo base) sobre el total de
        # las asignaciones ya calculadas.
        base = "categories['ALW']" if self.honorarios else "categories['BASIC']"
        vals = {
            "name": self.name,
            "code": self.code,
            "struct_id": struct.id,
            "l10n_ve_concept_id": self.id,
            "category_id": self.env.ref("hr_payroll.ALW" if is_asig else "hr_payroll.DED").id,
            # Asignaciones antes de IVSS/RPE/FAOV (110+) y del GROSS (100); deducciones antes del NET (200)
            "sequence": 16 if is_asig else 116,
            "condition_select": "python",
            "condition_python": "result = payslip._ve_adjust_has('%s')" % self.code,
            "amount_select": "code",
            "amount_python_compute":
                "result = payslip._ve_adjust_amount('%s', %s, result_rules)" % (self.code, base),
        }
        for flag in VE_BASE_FLAGS.values():
            vals[flag] = salary
        return vals

    def _sync_rules(self):
        for concept in self.sudo():
            for struct in concept._structures():
                rule = concept.rule_ids.filtered(lambda r, s=struct: r.struct_id == s)[:1]
                vals = concept._rule_vals(struct)
                if rule:
                    vals.pop("struct_id")
                    rule.write(vals)
                else:
                    self.env["hr.salary.rule"].sudo().create(vals)
            for company in self.env["res.company"].sudo().search(
                    [("account_fiscal_country_id.code", "=", "VE")]):
                concept._map_accounts(company)

    def _map_accounts(self, company):
        Account = self.env["account.account"].sudo().with_company(company)
        for concept in self.sudo():
            if concept.honorarios:
                code = (ACCOUNT_HON_ASIGNACION if concept.kind == "asignacion"
                        else ACCOUNT_HON_DEDUCCION)
            else:
                code = ACCOUNT_ASIGNACION if concept.kind == "asignacion" else ACCOUNT_DEDUCCION
            code = account_code(company, code)
            account = Account.search(
                [("code", "=", code), ("company_ids", "in", company.id)], limit=1)
            if not account:
                _logger.warning("Concepto %s: cuenta %s inexistente en %s",
                                concept.name, code, company.name)
            for rule in concept.rule_ids:
                rule = rule.with_company(company)
                rule.account_debit = account
                rule.account_credit = False

    @api.constrains("auto_apply", "fixed_amount", "amount")
    def _check_auto_amount(self):
        for concept in self:
            if concept.auto_apply and not concept.fixed_amount:
                raise UserError(_(
                    "Un concepto «Fijo» (de aplicación automática) debe tener «Monto fijo»: "
                    "indique su monto."))
            if concept.fixed_amount and concept.amount < 0:
                raise UserError(_("El monto del concepto no puede ser negativo."))
            if concept.auto_apply and not concept.amount:
                raise UserError(_("Un concepto «Fijo» necesita un monto mayor que cero."))

    @api.constrains("by_hours", "kind", "honorarios", "is_percent", "amount_usd", "counterpart_on")
    def _check_by_hours(self):
        for concept in self.filtered("by_hours"):
            if (concept.kind != "deduccion" or concept.honorarios or concept.is_percent
                    or concept.amount_usd or concept.counterpart_on):
                raise UserError(_(
                    "«Por horas» solo se usa en una deducción de Empleados u Obreros que no sea "
                    "porcentaje, ni en dólares, ni lleve contrapartida en la 2ª quincena."))

    @api.constrains("base_concept_ids", "kind", "is_percent", "honorarios")
    def _check_base_concepts(self):
        for concept in self.filtered("base_concept_ids"):
            if concept.kind != "deduccion" or not concept.is_percent:
                raise UserError(_(
                    "«Aplica sobre» solo se usa en una deducción porcentual (por ejemplo, una "
                    "retención)."))
            for base in concept.base_concept_ids:
                if base == concept or base.kind != "asignacion" or base.honorarios != concept.honorarios:
                    raise UserError(_(
                        "«%(base)s» no sirve como base: debe ser una asignación, distinta de este "
                        "concepto y del mismo grupo (Honorarios o Empleados/Obreros).",
                        base=base.name))

    def _rate_at(self, date):
        """Porcentaje vigente en `date`: la última tasa con fecha anterior o igual; si no hay
        ninguna, el porcentaje del propio concepto."""
        self.ensure_one()
        lines = self.rate_ids.filtered(lambda r: r.date_from <= date).sorted("date_from", reverse=True)
        return lines[:1].rate if lines else self.amount

    @api.constrains("counterpart_on", "counterpart_name", "auto_apply", "fortnight")
    def _check_counterpart(self):
        for concept in self:
            if not concept.counterpart_on:
                continue
            if not (concept.auto_apply and concept.fortnight == "1"):
                raise UserError(_(
                    "«Aplicable en 2da quincena» solo se usa en un concepto «Fijo» de la "
                    "1ª quincena."))
            if not (concept.counterpart_name or "").strip():
                raise UserError(_("Indique el nombre del concepto de la 2ª quincena."))
            if (concept.counterpart_name or "").strip().lower() == (concept.name or "").strip().lower():
                raise UserError(_(
                    "El concepto de la 2ª quincena debe llamarse distinto al concepto original."))

    @api.onchange("auto_apply")
    def _onchange_auto_apply(self):
        if self.auto_apply:
            self.fixed_amount = True

    @api.onchange("auto_apply", "fortnight")
    def _onchange_counterpart_allowed(self):
        if not (self.auto_apply and self.fortnight == "1"):
            self.counterpart_on = False

    @api.onchange("counterpart_on")
    def _onchange_counterpart_on(self):
        if self.counterpart_on and not self.counterpart_name and self.name:
            prefix = _("Descuento") if self.kind == "asignacion" else _("Reintegro")
            self.counterpart_name = "%s %s" % (prefix, self.name)

    @api.onchange("kind", "honorarios")
    def _onchange_no_salary(self):
        if self.kind == "deduccion" or self.honorarios:
            self.is_salary = False

    @api.onchange("kind", "honorarios", "is_percent", "amount_usd")
    def _onchange_by_hours_allowed(self):
        if self.kind != "deduccion" or self.honorarios or self.is_percent or self.amount_usd:
            self.by_hours = False

    # --- ciclo de vida -----------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("auto_apply"):  # un concepto Fijo siempre lleva monto fijo
                vals["fixed_amount"] = True
        concepts = super().create(vals_list)
        for concept in concepts:
            concept.code = "VE_AJ_%03d" % concept.id
        concepts._sync_rules()
        concepts._sync_counterpart()
        return concepts

    def write(self, vals):
        if vals.get("auto_apply"):
            vals = dict(vals, fixed_amount=True)
        watched = {"kind", "is_salary", "is_percent", "honorarios", "by_hours"} & set(vals)
        if watched and self._is_used():
            raise UserError(_(
                "El concepto ya se usó en recibos: no se puede cambiar su tipo, si es parte del "
                "salario, si es porcentaje ni si es de Honorarios. Cree otro concepto con las "
                "características nuevas."))
        res = super().write(vals)
        if watched or "name" in vals or "base_concept_ids" in vals:
            self._sync_rules()
        if COUNTERPART_FIELDS & set(vals):
            self._sync_counterpart()
        return res

    def _sync_counterpart(self):
        """Mantiene el concepto de la 2ª quincena: lo crea o actualiza mientras el check esté
        encendido, y lo archiva cuando se apaga (o si se archiva el concepto)."""
        for concept in self.sudo().filtered(lambda c: not c.counterpart_of_id):
            child = concept.counterpart_ids[:1]
            if not concept.counterpart_on:
                if child and child.active:
                    child.write({"active": False})
                continue
            vals = {
                "name": concept.counterpart_name.strip(),
                "kind": "deduccion" if concept.kind == "asignacion" else "asignacion",
                "is_salary": False,
                "is_percent": concept.is_percent,
                "honorarios": concept.honorarios,
                "company_id": concept.company_id.id,
                "auto_apply": True,
                "fortnight": "2",
                "fixed_amount": True,
                "amount": concept.amount,
                "amount_usd": concept.amount_usd,
                "active": concept.active,
                "counterpart_on": False,
            }
            if child:
                # kind/is_salary/is_percent/honorarios solo se envían si cambian: si el concepto ya
                # se usó en recibos, escribirlos (aunque igual) sería rechazado
                for key in ("kind", "is_salary", "is_percent", "honorarios"):
                    if child[key] == vals[key]:
                        vals.pop(key)
                child.write(vals)
            else:
                vals["counterpart_of_id"] = concept.id
                self.env["l10n.ve.payroll.concept"].sudo().create(vals)
                concept.invalidate_recordset(["counterpart_ids"])

    def _is_used(self):
        rules = self.sudo().rule_ids
        return bool(
            self.env["l10n.ve.payslip.adjust"].sudo().search_count([("rule_id", "in", rules.ids)])
            or self.env["hr.payslip.line"].sudo().search_count([("salary_rule_id", "in", rules.ids)]))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_used(self):
        if self._is_used():
            raise UserError(_("El concepto ya se usó en recibos: archívelo en lugar de borrarlo."))
        self.sudo().counterpart_ids.unlink()
        self.sudo().rule_ids.unlink()
