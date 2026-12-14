from odoo import api, models
from odoo.exceptions import UserError

from . import invoice_preprinted_layout as layout


class ReportInvoicePreprinted(models.AbstractModel):
    """Factura de cliente para imprimir sobre el formato preimpreso (papel carta).

    Hay dos formas: la de bolívares y la de otra moneda (dólares). El encabezado (logo, datos de la
    empresa, «Forma libre» y «N° de control») y el pie (imprenta y «Original») ya vienen impresos
    en el papel, por eso aquí no se dibujan.
    """

    _name = "report.l10n_ve_full.report_invoice_preprinted"
    _description = "Factura preimpresa (carta)"

    @api.model
    def _get_report_values(self, docids, data=None):
        moves = self.env["account.move"].browse(docids)
        return {
            "doc_ids": docids,
            "doc_model": "account.move",
            "docs": moves,
            "forms": {move.id: self._form_data(move) for move in moves},
        }

    # ------------------------------------------------------------------ datos de una factura
    @api.model
    def _form_data(self, move):
        if move.move_type != "out_invoice":
            raise UserError(
                "La factura preimpresa es solo para facturas de clientes. Para notas de crédito, "
                "notas de débito u otros documentos use «PDF de la factura» o «PDF sin pago».")
        currency = move.currency_id
        is_bs = currency == move.company_currency_id or currency.name in ("VES", "VEF")

        rows = self._item_rows(move)
        if layout.row_count(rows) > layout.MAX_ROWS:
            raise UserError(
                "La factura %s ocupa %s renglones y en el formato preimpreso caben %s. Acorte las "
                "descripciones o divida la factura en dos." % (
                    move.name, layout.row_count(rows), layout.MAX_ROWS))

        iva_rows = self._iva_rows(move)
        totals = layout.totals_layout([{"rate": r["rate"], "amount": r["amount"]} for r in iva_rows])

        commercial = move.partner_id.commercial_partner_id
        contact = move.partner_id if move.partner_id != commercial else self.env["res.partner"]
        address = ", ".join(
            part for part in (commercial.street, commercial.street2, commercial.city, commercial.state_id.name)
            if part)
        company = move.company_id
        invoice_date = move.invoice_date or move.date

        form = {
            "is_bs": is_bs,
            "number": move.name if move.name and move.name != "/" else "Borrador",
            "date": invoice_date.strftime("%d/%m/%Y") if invoice_date else "",
            "payment_term": move.invoice_payment_term_id.name or "Contado",
            "customer": commercial.name or "",
            "rif": commercial.rif or commercial.vat or "",
            "address_lines": layout.address_lines(address),
            "attention": contact.name or "",
            "phone": contact.phone or commercial.phone or "",
            "items": layout.item_lines(rows),
            "subtotal": layout.fmt_amount(move.amount_untaxed),
            "total": layout.fmt_amount(move.amount_total),
            "total_label": "TOTAL BS" if is_bs else "TOTAL %s." % (currency.symbol or currency.name),
            "totals": {
                **totals,
                "iva_rows": [
                    {**row, "rate": self._fmt_rate(row["rate"]), "amount": layout.fmt_amount(row["amount"])}
                    for row in totals["iva_rows"]
                ],
            },
            "offset_x": company.ve_invoice_offset_x or 0.0,
            "offset_y": company.ve_invoice_offset_y or 0.0,
        }
        if not is_bs:
            form["foreign"] = self._foreign_block(move, currency, iva_rows)
        return form

    @staticmethod
    def _fmt_rate(rate):
        return ("%g" % rate) if rate is not None else "0"

    @api.model
    def _item_rows(self, move):
        rows = []
        for line in move.invoice_line_ids.sorted(lambda l: (l.sequence, l.id)):
            if line.display_type == "product":
                price = line.price_unit * (1 - (line.discount or 0.0) / 100.0)
                rows.append({
                    "kind": "product",
                    "text_lines": layout.wrap_text(line.name, layout.DESCRIPTION_CHARS),
                    "qty": layout.fmt_amount(line.quantity),
                    "price": layout.fmt_amount(price),
                    "subtotal": layout.fmt_amount(line.price_subtotal),
                })
            elif line.display_type in ("line_section", "line_subsection", "line_note"):
                rows.append({
                    "kind": "note",
                    "text_lines": layout.wrap_text(line.name, layout.DESCRIPTION_CHARS),
                })
        return rows

    @api.model
    def _iva_rows(self, move):
        """IVA por alícuota, en la moneda de la factura y en la de la compañía."""
        groups = {}
        for tax_line in move.line_ids.filtered(lambda l: l.display_type == "tax"):
            rate = tax_line.tax_line_id.amount if tax_line.tax_line_id else 0.0
            group = groups.setdefault(rate, {"rate": rate, "amount": 0.0, "balance": 0.0})
            group["amount"] += -tax_line.amount_currency
            group["balance"] += -tax_line.balance
        if not groups:
            groups[0.0] = {"rate": 0.0, "amount": 0.0, "balance": 0.0}
        return sorted(groups.values(), key=lambda g: -g["rate"])

    @api.model
    def _foreign_block(self, move, currency, iva_rows):
        """Cuenta, tasa del BCV y equivalencias en bolívares (solo facturas en otra moneda)."""
        total_bs = move.amount_total_signed
        untaxed_bs = move.amount_untaxed_signed
        exempt_bs = not_subject_bs = 0.0
        for line in move.invoice_line_ids.filtered(lambda l: l.display_type == "product"):
            amount_bs = -line.balance
            if not line.tax_ids:
                not_subject_bs += amount_bs
            elif all(tax.appl_type == "exento" for tax in line.tax_ids):
                exempt_bs += amount_bs
        iva_bs = sum(group["balance"] for group in iva_rows)
        if move.invoice_currency_rate:
            rate = 1.0 / move.invoice_currency_rate
        else:
            rate = total_bs / move.amount_total if move.amount_total else 0.0
        return {
            "bank_note": move.company_id.ve_invoice_bank_note or "",
            "rate_label": "TASA DE CAMBIO (%s x Bs) según tasa del BCV: %s" % (
                currency.name, layout.fmt_amount(rate, 4)),
            "base": layout.fmt_amount(untaxed_bs - exempt_bs - not_subject_bs),
            "exempt": layout.fmt_amount(exempt_bs),
            "not_subject": layout.fmt_amount(not_subject_bs),
            "iva": layout.fmt_amount(iva_bs),
            "total": layout.fmt_amount(total_bs),
        }
