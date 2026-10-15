from odoo import api, fields, models, Command


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    tax_stamp_amount = fields.Float(
        string='Tax_stamp_amount',
        compute="compute_tax_stamp",
        store=True,
        required=False)
    is_stamp_tax = fields.Boolean(
        string='Tax stamp',
        required=False)

    total_ttc_without_stamp = fields.Float(
        string='Total_ttc_without_stamp',
        compute="compute_tax_stamp",
        store=True,
        required=False)

    @api.onchange('payment_mode')
    def _onchange_payment_mode(self):
        for order in self:
            if order.payment_mode == 'cash':
                order.is_stamp_tax = True
            else:
                order.is_stamp_tax = False

    def _get_order_lines_to_report(self):
        down_payment_lines = self.order_line.filtered(lambda line:
            line.is_downpayment
            and not line.display_type
            and not line._get_downpayment_state()
        )
        product_stamp = self.env.ref('surin_l10n_dz.product_product_service_stamp', raise_if_not_found=False)
        def show_line(line):
            if line.product_id.id == product_stamp.id or line.price_unit < 0:
                return False
            elif not line.is_downpayment:
                return True
            elif line.display_type and down_payment_lines:
                return True  # Only show the down payment section if down payments were posted
            elif line in down_payment_lines:
                return True  # Only show posted down payments
            else:
                return False

        return self.order_line.filtered(show_line)

    def _prepare_invoice(self):
        invoice_vals = super(SaleOrder, self)._prepare_invoice()
        invoice_vals['is_stamp_tax'] = self.is_stamp_tax
        return invoice_vals

    @api.depends('order_line.price_subtotal', 'order_line.price_tax', 'order_line.price_total', 'is_stamp_tax')
    def compute_tax_stamp(self):
        product_stamp = self.env.ref('surin_l10n_dz.product_product_service_stamp', raise_if_not_found=False)
        for order in self:
            if order.is_stamp_tax and order.amount_total > 0:
                amount_subtotal = 0
                for line in order.order_line.filtered(lambda l: l.product_id.id != product_stamp.id):
                    if not line.product_uom_qty or not line.price_unit:
                        continue

                    amount_subtotal += line.price_total if line.product_id != product_stamp else 0
                amount = amount_subtotal
                if amount <= 300:
                    tax_stamp_amount = 0
                elif amount <= 30000:
                    tax_stamp_amount = amount * 0.01  # 1%
                elif amount <= 100000:
                    tax_stamp_amount = amount * 0.015  # 1.5%
                else:
                    tax_stamp_amount = amount * 0.02
                order.tax_stamp_amount = tax_stamp_amount
                order.total_ttc_without_stamp = order.amount_total - order.tax_stamp_amount
                if not any(line.product_id.id == product_stamp.id for line in order.order_line):
                    vals = {
                        'order_id': order._origin.id,
                        'product_id': product_stamp.id,
                        'sequence': 999,
                        'tax_ids': False,
                        'price_unit': tax_stamp_amount
                    }
                    self.env['sale.order.line'].create(vals)
                else:
                    lines = order.order_line.filtered(lambda l: l.product_id.id == product_stamp.id)
                    lines.update({
                        'price_unit': tax_stamp_amount
                    })

            elif not order.is_stamp_tax:
                order.tax_stamp_amount = 0
                order.total_ttc_without_stamp = order.amount_total
                if any(line.product_id.id == product_stamp.id for line in order.order_line):
                    lines = order.order_line.filtered(lambda l: l.product_id.id == product_stamp.id)
                    order.order_line = [(3, line.id) for line in lines]
            else:  # stamp enabled on an empty order
                order.tax_stamp_amount = 0
                order.total_ttc_without_stamp = order.amount_total

    @api.depends('order_line.price_subtotal', 'currency_id', 'company_id', 'payment_term_id', 'is_stamp_tax')
    def _compute_amounts(self):
        super()._compute_amounts()
        for order in self:
            if order.is_stamp_tax and order.amount_total > 0:
                order.amount_untaxed -= order.tax_stamp_amount
            else:
                order.tax_stamp_amount = 0

    @api.depends_context('lang')
    @api.depends('order_line.price_subtotal', 'currency_id', 'company_id', 'payment_term_id', 'is_stamp_tax', 'tax_stamp_amount')
    def _compute_tax_totals(self):
        super()._compute_tax_totals()
        for order in self:
            totals = order.tax_totals
            if not totals or not order.is_stamp_tax or not order.tax_stamp_amount:
                continue
            totals['stamp_amount_currency'] = order.tax_stamp_amount
            totals['base_amount_currency'] -= order.tax_stamp_amount
            if totals.get('subtotals'):
                totals['subtotals'][0]['base_amount_currency'] -= order.tax_stamp_amount
            order.tax_totals = totals


class SaleOrderDiscount(models.TransientModel):
    _inherit = 'sale.order.discount'

    def _stamp_product(self):
        return self.env.ref('surin_l10n_dz.product_product_service_stamp', raise_if_not_found=False)

    def action_apply_discount(self):
        self.ensure_one()
        self = self.with_company(self.company_id)
        if self.discount_type == 'sol_discount':
            stamp = self._stamp_product()
            self.sale_order_id.order_line.filtered(lambda l: l.product_id != stamp).write(
                {'discount': self.discount_percentage * 100})
        else:
            self._create_discount_lines()
        self.sale_order_id.compute_tax_stamp()

    def _create_discount_lines(self):
        """Same as sale.order.discount in 19.0, without the stamp line in the discount base."""
        self.ensure_one()
        self = self.with_context(lang=self.sale_order_id._get_lang())
        discount_product = self._get_discount_product()
        if self.discount_type == 'so_discount':
            amount_type, amount = 'percent', self.discount_percentage * 100.0
        else:
            amount_type, amount = 'fixed', self.discount_amount

        order = self.sale_order_id
        stamp = self._stamp_product()
        AccountTax = self.env['account.tax']
        order_lines = order.order_line.filtered(lambda x: not x.display_type and x.product_id != stamp)
        base_lines = [line._prepare_base_line_for_taxes_computation() for line in order_lines]
        AccountTax._add_tax_details_in_base_lines(base_lines, order.company_id)
        AccountTax._round_base_lines_tax_details(base_lines, order.company_id)

        global_discount_base_lines = AccountTax._prepare_global_discount_lines(
            base_lines=base_lines,
            company=self.company_id,
            amount_type=amount_type,
            amount=amount,
            computation_key=f'global_discount,{self.id}',
            grouping_function=lambda base_line: {'product_id': discount_product},
        )
        order.order_line = [
            Command.create(values)
            for values in self._prepare_global_discount_so_lines(global_discount_base_lines)
        ]
