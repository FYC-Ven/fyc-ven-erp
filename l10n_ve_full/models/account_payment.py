from odoo import api, fields, models
from odoo.exceptions import UserError


class AccountPayment(models.Model):
    _inherit = "account.payment"

    move_itf_id = fields.Many2one("account.move", "Asiento ITF")
    move_igtf_id = fields.Many2one("account.move", "Asiento IGTF Divisa")

    def action_post(self):
        """Genera la retención del % ITF y, si aplica, el % de IGTF Divisa, después de realizar el pago."""
        res = super().action_post()
        for payment in self:
            if not payment.move_itf_id:
                if payment._check_itf_partner() and payment.company_id.calculate_wh_itf and payment._check_itf_payment_type():
                    payment._register_itf_move()
            elif payment.move_itf_id.state == "draft":
                payment.move_itf_id.action_post()

            if not payment.move_igtf_id:
                if payment._check_igtf_divisa():
                    payment._register_igtf_move()
            elif payment.move_igtf_id.state == "draft":
                payment.move_igtf_id.action_post()
        return res

    def _register_itf_move(self):
        """Genera el asiento contable de la comisión ITF según el porcentaje configurado en la compañía."""
        move = self.env["account.move"].create(
            {
                "date": self.date,
                "journal_id": self.journal_id.id,
                "move_type": "entry",
            }
        )

        porcentage_itf = self.company_id.wh_porcentage
        company_currency = self.company_id.currency_id
        if self.currency_id == company_currency:
            amount_currency = 0.0
            amount_itf = round(float(self.amount) * (porcentage_itf / 100.0), 2)
        else:
            amount_currency = self.amount
            amount_bs = self.currency_id._convert(self.amount, company_currency, self.company_id, self.date)
            amount_itf = round(amount_bs * (porcentage_itf / 100.0), 2)

        base_line = {
            "account_id": self.journal_id.default_account_id.id,
            "company_id": self.company_id.id,
            "currency_id": self.currency_id.id,
            "ref": "Comisión ITF del %s%% del pago %s" % (porcentage_itf, self.name),
            "name": "Comisión ITF del %s%% del pago %s" % (porcentage_itf, self.name),
            "date": self.date,
            "partner_id": self.partner_id.id,
            "move_id": move.id,
            "journal_id": self.journal_id.id,
        }

        move_line_obj = self.env["account.move.line"]
        line1 = move_line_obj.with_context(check_move_validity=False).create(
            {**base_line, "credit": amount_itf, "debit": 0.0, "amount_currency": -amount_currency}
        )
        line2 = move_line_obj.create(
            {
                **base_line,
                "account_id": self.company_id.account_wh_itf_id.id,
                "credit": 0.0,
                "debit": amount_itf,
                "amount_currency": amount_currency,
            }
        )

        if line1 and line2:
            self.move_itf_id = move
            move.action_post()

    def _check_itf_payment_type(self):
        return self.payment_type == "outbound"

    def _check_itf_partner(self):
        """Verifica si el RIF del socio y el de la compañía son distintos (aplica ITF)."""
        if not self.journal_id.permitir_itf:
            return False
        if self.partner_id.company_type == "company":
            return self.partner_id.vat != self.company_id.partner_id.vat
        if self.partner_id.company_type == "person":
            return self.partner_id.identification_id != self.company_id.partner_id.vat
        return False

    def _check_igtf_divisa(self):
        """Aplica IGTF Divisa (Providencia SNAT/2022/000013) si la compañía lo tiene activo y el
        pago está en una moneda distinta a la de la compañía, sin importar si es cobro o pago."""
        return bool(self.company_id.aplicar_igtf_divisa) and self.currency_id != self.company_id.currency_id

    def _register_igtf_move(self):
        """Genera el asiento contable del IGTF Divisa (% configurado en la compañía sobre el
        monto del pago en moneda extranjera, convertido a Bs a la tasa vigente).

        Al COBRAR a un cliente en divisas (inbound), el 3% percibido no es ingreso de la
        compañía: es un pasivo que se le debe enterar al SENIAT (Cuenta Recibos IGTF).
        Al PAGAR a un proveedor en divisas (outbound), el 3% ya lo retuvo el banco al procesar
        el pago: es un costo real para la compañía (Cuenta Pagos IGTF), no algo que ella declare.
        """
        move = self.env["account.move"].create(
            {
                "date": self.date,
                "journal_id": self.journal_id.id,
                "move_type": "entry",
            }
        )

        porcentage_igtf = self.company_id.igtf_divisa_porcentage
        amount_bs = self.currency_id._convert(self.amount, self.company_id.currency_id, self.company_id, self.date)
        amount_igtf_currency = round(float(self.amount) * (porcentage_igtf / 100.0), 2)
        amount_igtf = round(amount_bs * (porcentage_igtf / 100.0), 2)

        is_inbound = self.payment_type == "inbound"
        igtf_account = self.company_id.account_debit_wh_igtf_id if is_inbound else self.company_id.account_credit_wh_igtf_id
        if not igtf_account:
            raise UserError("Configure la cuenta de IGTF Divisa correspondiente en Ajustes antes de continuar.")
        concept = "percibido" if is_inbound else "pagado"

        base_line = {
            "account_id": self.journal_id.default_account_id.id,
            "company_id": self.company_id.id,
            "currency_id": self.currency_id.id,
            "ref": "IGTF Divisa (%s%%) %s en el pago %s" % (porcentage_igtf, concept, self.name),
            "name": "IGTF Divisa (%s%%) %s en el pago %s" % (porcentage_igtf, concept, self.name),
            "date": self.date,
            "partner_id": self.partner_id.id,
            "move_id": move.id,
            "journal_id": self.journal_id.id,
        }

        if is_inbound:
            # Entra mas dinero del que corresponde al pago base (se le cobro de mas al cliente);
            # la contrapartida es el pasivo con el SENIAT, no un ingreso.
            bank_vals = {"debit": amount_igtf, "credit": 0.0, "amount_currency": amount_igtf_currency}
            igtf_vals = {"account_id": igtf_account.id, "debit": 0.0, "credit": amount_igtf, "amount_currency": -amount_igtf_currency}
        else:
            # Sale mas dinero del que corresponde al pago base (el banco retuvo el IGTF);
            # la contrapartida es un costo para la compañía.
            bank_vals = {"credit": amount_igtf, "debit": 0.0, "amount_currency": -amount_igtf_currency}
            igtf_vals = {"account_id": igtf_account.id, "debit": amount_igtf, "credit": 0.0, "amount_currency": amount_igtf_currency}

        move_line_obj = self.env["account.move.line"]
        line1 = move_line_obj.with_context(check_move_validity=False).create({**base_line, **bank_vals})
        line2 = move_line_obj.create({**base_line, **igtf_vals})

        if line1 and line2:
            self.move_igtf_id = move
            move.action_post()

    def action_draft(self):
        res = super().action_draft()
        if self.move_itf_id:
            self.move_itf_id.button_draft()
        if self.move_igtf_id:
            self.move_igtf_id.button_draft()
        return res

    def action_cancel(self):
        res = super().action_cancel()
        if self.move_itf_id:
            self.move_itf_id.button_cancel()
        if self.move_igtf_id:
            self.move_igtf_id.button_cancel()
        return res
