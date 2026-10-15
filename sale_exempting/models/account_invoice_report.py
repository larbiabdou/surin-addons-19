from odoo import fields, models
from odoo.tools import SQL


class AccountInvoiceReport(models.Model):
    _inherit = 'account.invoice.report'

    is_real = fields.Boolean(
        string='Is real',
        required=False)

    is_fictitious = fields.Boolean(
        string='Is fictitious',
        required=False)

    def _select(self):
        return SQL("%s, move.is_real AS is_real, move.is_fictitious AS is_fictitious", super()._select())