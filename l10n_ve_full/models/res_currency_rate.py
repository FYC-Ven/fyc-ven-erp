from odoo import _, api, fields, models

from . import bcv

# Si la tasa del BCV se aparta más de esto de la última almacenada, se considera sospechosa
# (error de lectura de la página) y no se aplica sola.
MAX_VARIATION = 0.25


def _fmt(value):
    return "{:,.4f}".format(value).translate({44: 46, 46: 44})


class ResCurrencyRate(models.Model):
    _inherit = "res.currency.rate"

    bcv_can_fetch = fields.Boolean(
        string="Admite tasa BCV", compute="_compute_bcv_can_fetch",
        help="Solo las tasas de hoy o de fechas futuras pueden tomar la tasa del BCV; las de días "
             "anteriores no se tocan.")

    @api.depends("name")
    def _compute_bcv_can_fetch(self):
        today = fields.Date.context_today(self)
        for rate in self:
            rate.bcv_can_fetch = bool(rate.name) and rate.name >= today

    def _bcv_notify(self, message, kind):
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"title": _("Tasa BCV"), "message": message, "type": kind,
                       "sticky": kind != "success",
                       "next": {"type": "ir.actions.client", "tag": "soft_reload"}},
        }

    def _bcv_previous_rate(self):
        """Última tasa (Bs por unidad) almacenada ANTES de esta, de la misma moneda y compañía."""
        self.ensure_one()
        previous = self.search([
            ("currency_id", "=", self.currency_id.id), ("company_id", "=", self.company_id.id),
            ("name", "<", self.name)], order="name desc", limit=1)
        return previous.inverse_company_rate if previous else 0.0

    def action_fetch_bcv_rate(self):
        """Pone en esta línea la tasa oficial del BCV. Si no se puede obtener (sin conexión, la
        página cambió, tasa sospechosa), avisa y deja la última tasa almacenada, que es el valor
        con el que Odoo ya crea la línea."""
        self.ensure_one()
        if not self.bcv_can_fetch:
            return self._bcv_notify(
                _("La tasa del BCV solo se aplica a las tasas de hoy o de fechas futuras; las de días "
                  "anteriores no se modifican con el BCV."), "warning")
        code = self.currency_id.name
        kept = _fmt(self.inverse_company_rate) if self.inverse_company_rate else "—"
        if code not in bcv.BCV_BLOCKS:
            return self._bcv_notify(_("El BCV solo se consulta para USD y EUR."), "warning")
        if self.company_id.currency_id.name != "VES":
            return self._bcv_notify(
                _("La moneda de la compañía no es el bolívar (VES); no se puede aplicar la tasa del BCV."),
                "warning")
        try:
            rates, value_date = bcv.fetch_bcv_rates()
            new_rate = rates.get(code)
            if not new_rate:
                raise bcv.BcvError(_("el BCV no publica %s en este momento", code))
        except bcv.BcvError as exc:
            return self._bcv_notify(
                _("No se pudo obtener la tasa del BCV: %(why)s. Se mantiene la última tasa "
                  "almacenada (%(rate)s).", why=exc, rate=kept), "warning")
        previous = self._bcv_previous_rate()
        if previous and abs(new_rate / previous - 1) > MAX_VARIATION:
            return self._bcv_notify(
                _("La tasa leída del BCV (%(new)s) difiere más de %(pct)s %% de la anterior "
                  "(%(old)s); no se aplicó. Revise y, si es correcta, escríbala a mano.",
                  new=_fmt(new_rate), pct=int(MAX_VARIATION * 100), old=_fmt(previous)), "warning")
        self.inverse_company_rate = new_rate
        message = _("Tasa BCV aplicada: %(rate)s Bs por %(code)s.", rate=_fmt(new_rate), code=code)
        if value_date:
            message += " " + _("Fecha valor publicada por el BCV: %s.", value_date)
        return self._bcv_notify(message, "success")
