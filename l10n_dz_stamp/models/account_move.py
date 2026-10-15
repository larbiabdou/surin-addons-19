from odoo import api, fields, models, Command

from .stamp import dz_stamp_amount, stamp_product


class AccountMove(models.Model):
    _inherit = 'account.move'

    tax_stamp_amount = fields.Float(
        string='Tax_stamp_amount',
        compute="compute_tax_stamp",
        store=True,
        required=False)

    total_ttc_without_stamp = fields.Float(
        string='Total_ttc_without_stamp',
        compute="compute_tax_stamp",
        store=True,
        required=False)

    is_stamp_tax = fields.Boolean(
        string='Tax stamp',
        required=False)

    discount_amount = fields.Monetary(string='Discount Amount', compute="compute_discount_amount")
    total_without_discount = fields.Monetary(string='Total without discount', compute="compute_discount_amount")

    @api.onchange('payment_mode')
    def _onchange_payment_mode(self):
        for move in self:
            if move.payment_mode == 'cash':
                move.is_stamp_tax = True
            else:
                move.is_stamp_tax = False

    def compute_discount_amount(self):
        for record in self:
            record.discount_amount = sum(line.discount_amount for line in record.invoice_line_ids)
            record.total_without_discount = sum(line.total_without_discount for line in record.invoice_line_ids)
            if any(line.price_unit < 0 and line.discount == 0 for line in record.invoice_line_ids):
                record.discount_amount = abs(sum(line.price_subtotal for line in record.invoice_line_ids.filtered(lambda line: line.price_unit < 0 and line.discount == 0)))
                record.total_without_discount = record.amount_untaxed + record.discount_amount
                if record.is_stamp_tax:
                    record.total_without_discount -= record.tax_stamp_amount

    @api.depends('is_stamp_tax', 'invoice_line_ids.price_total', 'invoice_line_ids.product_id')
    def compute_tax_stamp(self):
        product_stamp = stamp_product(self.env)
        for move in self:
            lines = move.invoice_line_ids.filtered(
                lambda l: l.product_id != product_stamp and l.quantity and l.price_unit)
            base = sum(lines.mapped('price_total'))
            move.total_ttc_without_stamp = base
            move.tax_stamp_amount = dz_stamp_amount(base) if move.is_stamp_tax and base > 0 else 0.0

    def _stamp_lines(self):
        product_stamp = stamp_product(self.env)
        return self.invoice_line_ids.filtered(lambda l: l.product_id == product_stamp)

    def _sync_stamp_line(self):
        """Keep one untaxed "Stamp Tax" line equal to tax_stamp_amount on draft invoices.

        In 19.0 invoice lines must go through the move's write (dynamic lines sync)
        to get their accounting amounts: they can no longer be created from a compute.
        """
        product_stamp = stamp_product(self.env)
        for move in self.filtered(lambda m: m.state == 'draft' and m.is_invoice(include_receipts=True)):
            lines = move._stamp_lines()
            amount = move.currency_id.round(move.tax_stamp_amount)
            commands = []
            if amount:
                if not lines:
                    commands.append(Command.create({
                        'product_id': product_stamp.id, 'sequence': 999, 'quantity': 1,
                        'price_unit': amount, 'tax_ids': [Command.clear()],
                    }))
                elif move.currency_id.compare_amounts(lines[0].price_unit, amount) or lines[0].quantity != 1:
                    commands.append(Command.update(lines[0].id, {'price_unit': amount, 'quantity': 1}))
                commands += [Command.delete(line.id) for line in lines[1:]]
            else:
                commands += [Command.delete(line.id) for line in lines]
            if commands:
                move.with_context(dz_stamp_sync=True).write({'invoice_line_ids': commands})

    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)
        if not self.env.context.get('dz_stamp_sync'):
            moves._sync_stamp_line()
        return moves

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get('dz_stamp_sync') and {'is_stamp_tax', 'invoice_line_ids', 'line_ids'} & set(vals):
            self._sync_stamp_line()
        return res

    @api.depends_context('lang')
    @api.depends(
        'invoice_line_ids.currency_rate',
        'invoice_line_ids.tax_base_amount',
        'invoice_line_ids.tax_line_id',
        'invoice_line_ids.price_total',
        'invoice_line_ids.price_subtotal',
        'invoice_payment_term_id',
        'partner_id',
        'currency_id', 'is_stamp_tax', 'tax_stamp_amount',
    )
    def _compute_tax_totals(self):
        super()._compute_tax_totals()
        for move in self:
            totals = move.tax_totals
            stamp = sum(move._stamp_lines().mapped('price_subtotal'))
            if not totals or not stamp:
                continue
            # the stamp is an untaxed invoice line: show it on its own row, not in the untaxed amount
            totals['stamp_amount_currency'] = stamp
            totals['base_amount_currency'] -= stamp
            if totals.get('subtotals'):
                totals['subtotals'][0]['base_amount_currency'] -= stamp
            move.tax_totals = totals

    # @api.depends(
    #     'line_ids.matched_debit_ids.debit_move_id.move_id.payment_id.is_matched',
    #     'line_ids.matched_debit_ids.debit_move_id.move_id.line_ids.amount_residual',
    #     'line_ids.matched_debit_ids.debit_move_id.move_id.line_ids.amount_residual_currency',
    #     'line_ids.matched_credit_ids.credit_move_id.move_id.payment_id.is_matched',
    #     'line_ids.matched_credit_ids.credit_move_id.move_id.line_ids.amount_residual',
    #     'line_ids.matched_credit_ids.credit_move_id.move_id.line_ids.amount_residual_currency',
    #     'line_ids.balance',
    #     'line_ids.currency_id',
    #     'line_ids.amount_currency',
    #     'line_ids.amount_residual',
    #     'line_ids.amount_residual_currency',
    #     'line_ids.payment_id.state',
    #     'line_ids.full_reconcile_id',
    #     'state', 'is_stamp_tax')
    # def _compute_amount(self):
    #     super(AccountMove, self)._compute_amount()
    #     for move in self:
    #         total_untaxed, total_untaxed_currency = 0.0, 0.0
    #         total_tax, total_tax_currency = 0.0, 0.0
    #         total_residual, total_residual_currency = 0.0, 0.0
    #         total, total_currency = 0.0, 0.0
    #         product_stamp = self.env.ref('surin_l10n_dz.product_product_service_stamp', raise_if_not_found=False)
    #         for line in move.line_ids:
    #             if move.is_invoice(True):
    #                 # === Invoices ===
    #                 if line.display_type == 'tax' or (line.display_type == 'rounding' and line.tax_repartition_line_id):
    #                     # Tax amount.
    #                     total_tax += line.balance
    #                     total_tax_currency += line.amount_currency
    #                     total += line.balance
    #                     total_currency += line.amount_currency
    #                 elif line.display_type in ('product', 'rounding'):
    #                     # Untaxed amount.
    #                     total_untaxed += line.balance if line.product_id.id != product_stamp.id else 0
    #                     total_untaxed_currency += line.amount_currency if line.product_id.id != product_stamp.id else 0
    #                     total += line.balance
    #                     total_currency += line.amount_currency
    #                 elif line.display_type == 'payment_term':
    #                     # Residual amount.
    #                     total_residual += line.amount_residual
    #                     total_residual_currency += line.amount_residual_currency
    #             else:
    #                 # === Miscellaneous journal entry ===
    #                 if line.debit:
    #                     total += line.balance
    #                     total_currency += line.amount_currency
    #
    #         sign = move.direction_sign
    #         move.amount_untaxed = sign * total_untaxed_currency
    #         move.amount_tax = sign * total_tax_currency
    #         move.amount_total = sign * total_currency
    #         move.amount_residual = -sign * total_residual_currency
    #         move.amount_untaxed_signed = -total_untaxed
    #         move.amount_tax_signed = -total_tax
    #         move.amount_total_signed = abs(total) if move.move_type == 'entry' else -total
    #         move.amount_residual_signed = total_residual
    #         move.amount_total_in_currency_signed = abs(move.amount_total) if move.move_type == 'entry' else -(sign * move.amount_total)

