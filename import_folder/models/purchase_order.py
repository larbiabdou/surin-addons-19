from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    import_folder_id = fields.Many2one(
        'import.folder', string="Dossier d'importation", index='btree_not_null', copy=False,
        domain="[('state', '!=', 'closed'), ('partner_id', '=', commercial_partner_id)]")
    commercial_partner_id = fields.Many2one(related='partner_id.commercial_partner_id')

    @api.constrains('import_folder_id', 'partner_id')
    def _check_import_folder_partner(self):
        for order in self.filtered('import_folder_id'):
            if order.partner_id.commercial_partner_id != order.import_folder_id.partner_id:
                raise ValidationError(_(
                    "La commande %(order)s doit être passée auprès du fournisseur du dossier %(folder)s (%(partner)s).",
                    order=order.name, folder=order.import_folder_id.name, partner=order.import_folder_id.partner_id.name))

    def _prepare_invoice(self):
        invoice_vals = super()._prepare_invoice()
        if self.import_folder_id:
            invoice_vals['import_folder_id'] = self.import_folder_id.id
            invoice_vals['import_type'] = 'foreign'
        return invoice_vals
