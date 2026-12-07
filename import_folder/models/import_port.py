from odoo import fields, models


class ImportPort(models.Model):
    _name = 'import.port'
    _description = 'Port / aéroport'
    _order = 'name'

    name = fields.Char(string="Nom", required=True)
    port_type = fields.Selection([('port', 'Port'), ('airport', 'Aéroport'), ('other', 'Autre')],
                                 string="Type", default='port')
    country_id = fields.Many2one('res.country', string="Pays")
    active = fields.Boolean(default=True)
