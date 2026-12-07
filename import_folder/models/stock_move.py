from odoo import models


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _get_landed_cost(self, at_date=None):
        # used by the cost price summary to get the purchase value of a receipt alone
        if self.env.context.get('import_folder_without_landed_cost'):
            return {}
        return super()._get_landed_cost(at_date=at_date)
