import time

from odoo import fields, models


class AccountUT(models.Model):
    _name = "account.ut"
    _description = "Unidad Tributaria"
    _order = "date desc, id desc"

    name = fields.Char(string="Número de referencia", required=True, help="Número de referencia según la ley")
    date = fields.Date(string="Fecha", required=True, help="Fecha en la que entra en vigor la nueva Unidad Tributaria")
    amount = fields.Float(string="Monto", digits="Amount Bs per UT", required=True, help="Monto de la unidad tributaria en Bs")

    def get_amount_ut(self, date=False):
        """Retorna el valor de la unidad tributaria vigente a la fecha indicada
        (o a la fecha actual si no se especifica ninguna)."""
        date = date or time.strftime("%Y-%m-%d")
        self.env.cr.execute(
            "SELECT amount FROM account_ut WHERE date <= %s ORDER BY date DESC, id DESC LIMIT 1",
            (date,),
        )
        row = self.env.cr.fetchone()
        return row[0] if row else 0

    def compute(self, from_amount, date=False):
        """Retorna la cantidad de unidades tributarias equivalentes a un monto en Bs."""
        ut = self.get_amount_ut(date=date)
        return from_amount / ut if ut else 0.0

    def compute_ut_to_money(self, amount_ut, date=False):
        """Convierte unidades tributarias a Bs."""
        ut = self.get_amount_ut(date)
        return amount_ut * ut if ut else 0.0

    def exchange(self, from_amount, from_currency_id, to_currency_id, exchange_date, company=None):
        if from_currency_id == to_currency_id:
            return from_amount
        currency_obj = self.env["res.currency"]
        from_currency = currency_obj.browse(from_currency_id)
        to_currency = currency_obj.browse(to_currency_id)
        date = exchange_date or fields.Date.context_today(self)
        # Las tasas de cambio (res.currency.rate) están asociadas a una compañía específica: si no
        # se indica cuál, self.env.company puede no ser la compañía real del documento que se está
        # convirtiendo (p. ej. en un Shell o cron cuya compañía activa por defecto es otra), y
        # _convert() no encuentra tasa y devuelve el monto sin convertir, sin avisar del error.
        return from_currency._convert(from_amount, to_currency, company or self.env.company, date)

    def sxc(self, from_currency_id, to_currency_id, exchange_date, company=None):
        """Cierre (closure) que permite reutilizar la conversión de moneda de forma abreviada."""

        def _xc(from_amount):
            return self.exchange(from_amount, from_currency_id, to_currency_id, exchange_date, company=company)

        return _xc
