from odoo import api, fields, models
from odoo.tools.float_utils import float_is_zero


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    discount_amount = fields.Monetary(string='Discount Amount', compute='compute_discount_amount')
    total_without_discount = fields.Monetary(string='Total without discount', compute='compute_discount_amount')

    @api.depends('quantity', 'price_unit', 'discount', 'price_subtotal')
    def compute_discount_amount(self):
        for record in self:
            record.discount_amount = record.quantity * record.price_unit - record.price_subtotal if record.discount else 0
            record.total_without_discount = record.quantity * record.price_unit

    def _get_discount_from_fixed_discount(self):
        """The fixed discount is the discount of the whole line, not of one unit."""
        self.ensure_one()
        currency = self.currency_id or self.company_id.currency_id
        base = self.quantity * self.price_unit
        if float_is_zero(self.discount_fixed, precision_rounding=currency.rounding) \
                or float_is_zero(base, precision_rounding=currency.rounding):
            return 0.0
        return (self.discount_fixed / base) * 100

    @api.onchange('quantity')
    def _onchange_quantity_discount_fixed(self):
        if self.discount_fixed:
            self.with_context(ignore_discount_onchange=True).discount = self._get_discount_from_fixed_discount()


class AccountMove(models.Model):
    _inherit = 'account.move'

    discount_amount = fields.Monetary(string='Discount Amount', compute='compute_discount_amount')
    total_without_discount = fields.Monetary(string='Total without discount', compute='compute_discount_amount')

    def compute_discount_amount(self):
        for record in self:
            lines = record.invoice_line_ids
            record.discount_amount = sum(lines.mapped('discount_amount'))
            record.total_without_discount = sum(lines.mapped('total_without_discount'))
            # global discount entered as a negative line
            global_lines = lines.filtered(lambda line: line.price_unit < 0 and line.discount == 0)
            if global_lines:
                record.discount_amount = abs(sum(global_lines.mapped('price_subtotal')))
                record.total_without_discount = record.amount_untaxed + record.discount_amount
