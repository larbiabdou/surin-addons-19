from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class AccountMove(models.Model):
    _inherit = 'account.move'

    import_folder_id = fields.Many2one('import.folder', string="Dossier d'importation", index='btree_not_null', copy=False)
    import_type = fields.Selection(
        string="Type de facture import",
        selection=[('foreign', 'Facture étrangère'),
                   ('transit', 'Facture transitaire'),
                   ('customs', 'Facture douane'),
                   ('local', 'Facture locale')])

    @api.onchange('import_folder_id')
    def _onchange_import_folder_id(self):
        if not self.import_folder_id:
            self.import_type = False
        elif not self.import_type:
            self.import_type = 'local'

    @api.constrains('import_folder_id', 'import_type', 'partner_id')
    def _check_import_type(self):
        for move in self.filtered('import_folder_id'):
            if not move.import_type:
                raise ValidationError(_("Précisez le type de facture du dossier d'importation %s.", move.import_folder_id.name))
            if move.import_type == 'foreign' and move.partner_id.commercial_partner_id != move.import_folder_id.partner_id:
                raise ValidationError(_("Une facture étrangère doit venir du fournisseur du dossier %s.", move.import_folder_id.name))

    def action_open_import_folder(self):
        self.ensure_one()
        return {
            'name': _("Dossier d'importation"),
            'type': 'ir.actions.act_window',
            'res_model': 'import.folder',
            'view_mode': 'form',
            'res_id': self.import_folder_id.id,
        }
