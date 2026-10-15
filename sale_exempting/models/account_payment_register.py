from odoo import models, fields, api, _


class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    is_real = fields.Boolean(
        string='Is real',
        compute="compute_payment_type",
        store=True,
        required=False)

    is_fictitious = fields.Boolean(
        string='Is fictitious',
        compute="compute_payment_type",
        store=True,
        required=False)

    check_number = fields.Char(string='Numéro de chèque')

    @api.depends('line_ids')
    def compute_payment_type(self):
        ''' Load initial values from the account.moves passed through the context. '''
        for wizard in self:
            line = wizard.line_ids[:1]
            wizard.is_real = line.is_real
            wizard.is_fictitious = line.is_fictitious

    def _exempting_payment_vals(self, payment_vals, lines):
        payment_vals['is_real'] = lines[:1].is_real if lines else self.is_real
        payment_vals['is_fictitious'] = lines[:1].is_fictitious if lines else self.is_fictitious
        payment_vals['is_invisible'] = True
        payment_vals['check_number'] = self.check_number
        return payment_vals

    def _create_payment_vals_from_wizard(self, batch_result):
        payment_vals = super()._create_payment_vals_from_wizard(batch_result)
        return self._exempting_payment_vals(payment_vals, batch_result['lines'])

    def _create_payment_vals_from_batch(self, batch_result):
        payment_vals = super()._create_payment_vals_from_batch(batch_result)
        return self._exempting_payment_vals(payment_vals, batch_result['lines'])
