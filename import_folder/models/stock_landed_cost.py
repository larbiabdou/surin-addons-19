from odoo import _, fields, models


class StockLandedCost(models.Model):
    _inherit = 'stock.landed.cost'

    import_folder_id = fields.Many2one('import.folder', string="Dossier d'importation", index='btree_not_null')

    def button_validate(self):
        # total_value is not stored: drop a stale cached value so the standard price is recomputed
        self._get_targeted_move_ids().product_id.invalidate_recordset(['total_value'])
        res = super().button_validate()
        self.import_folder_id._compute_cost_lines()
        return res

    def button_reset_to_draft(self):
        for cost in self.filtered(lambda c: c.state == 'done'):
            move = cost.account_move_id
            cost.write({'state': 'draft', 'account_move_id': False})
            if move:
                move._reverse_moves([{'ref': _("Annulation de %s", move.ref or move.name)}], cancel=True)
            # the landed cost is no longer posted: revalue the receipts without it
            moves = cost.valuation_adjustment_lines.move_id
            moves._set_value()
            # total_value is not stored and may still hold the value with the landed cost
            moves.product_id.invalidate_recordset(['total_value'])
            moves.product_id._update_standard_price()
        self.import_folder_id._compute_cost_lines()
