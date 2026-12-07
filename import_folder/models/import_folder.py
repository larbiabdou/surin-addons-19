from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

WORKFLOW = ['draft', 'domiciliation', 'in_transit', 'customs', 'received', 'closed']


class ImportFolder(models.Model):
    _name = "import.folder"
    _description = "Dossier d'importation"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'opening_date desc, id desc'

    name = fields.Char(string="N° dossier", required=True, copy=False, default=lambda self: _('New'), tracking=True)
    reference = fields.Char(string="Référence (proforma)", tracking=True)
    partner_id = fields.Many2one('res.partner', string="Fournisseur", required=True, tracking=True,
                                 domain="[('parent_id', '=', False)]")
    comment = fields.Text(string="Notes")
    company_id = fields.Many2one('res.company', string="Société", default=lambda self: self.env.company)
    company_currency_id = fields.Many2one(related='company_id.currency_id', string="Devise société")
    state = fields.Selection([
        ('draft', 'Brouillon'),
        ('domiciliation', 'Domiciliation'),
        ('in_transit', 'En transit'),
        ('customs', 'En dédouanement'),
        ('received', 'Réceptionné'),
        ('closed', 'Clôturé'),
    ], string="État", default='draft', required=True, copy=False, tracking=True, group_expand=True)

    # Expédition
    shipping_mode = fields.Selection([
        ('sea', 'Maritime'),
        ('air', 'Aérien'),
        ('road', 'Routier'),
    ], string="Mode d'expédition", default='sea', tracking=True)
    port_of_embarkation_id = fields.Many2one('import.port', string="Port d'embarquement")
    port_of_arrival_id = fields.Many2one('import.port', string="Port / aéroport d'arrivée")
    shipping_company = fields.Char(string="Compagnie de transport")
    opening_date = fields.Date(string="Date d'ouverture", default=fields.Date.context_today)
    etd = fields.Date(string="Départ prévu (ETD)", tracking=True)
    eta = fields.Date(string="Arrivée prévue (ETA)", tracking=True)
    arrival_date = fields.Date(string="Date d'arrivée réelle", tracking=True)
    bill_of_lading = fields.Char(string="N° connaissement / LTA", tracking=True)
    tracking_number = fields.Char(string="N° de suivi documents", tracking=True)
    is_late = fields.Boolean(string="En retard", compute='_compute_is_late')

    # Domiciliation bancaire
    domiciliation_bank_id = fields.Many2one('res.bank', string="Banque domiciliataire", tracking=True)
    domiciliation_number = fields.Char(string="N° domiciliation", tracking=True)
    domiciliation_date = fields.Date(string="Date de domiciliation", tracking=True)

    # Dédouanement
    forwarder_id = fields.Many2one('res.partner', string="Transitaire", tracking=True)
    customs_declaration = fields.Char(string="N° déclaration (D10)", tracking=True)
    customs_date = fields.Date(string="Date de dédouanement", tracking=True)

    reception_date = fields.Date(string="Date de réception", readonly=True, copy=False)
    closing_date = fields.Date(string="Date de clôture", readonly=True, copy=False)

    purchase_order_ids = fields.One2many('purchase.order', 'import_folder_id', string="Commandes d'achat")
    invoice_ids = fields.One2many('account.move', 'import_folder_id', string="Factures")
    landed_cost_ids = fields.One2many('stock.landed.cost', 'import_folder_id', string="Frais d'approche")
    landed_cost_visible = fields.Boolean(compute="_compute_landed_cost_visible")
    cost_line_ids = fields.One2many('import.folder.cost.line', 'folder_id', string="Coûts de revient", readonly=True)

    count_reception = fields.Integer(compute="_compute_counts")
    count_purchases = fields.Integer(compute="_compute_counts")
    count_landed_costs = fields.Integer(compute="_compute_counts")
    count_customs_invoice = fields.Integer(compute="_compute_invoice_counts")
    count_transit_invoice = fields.Integer(compute="_compute_invoice_counts")
    count_local_invoice = fields.Integer(compute="_compute_invoice_counts")
    count_foreign_invoice = fields.Integer(compute="_compute_invoice_counts")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('state', 'draft') != 'draft':
                raise UserError(_("Un dossier d'importation est toujours créé en brouillon."))
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('import.folder') or _('New')
        return super().create(vals_list)

    def write(self, vals):
        # the state only moves through the workflow buttons, which run the checks
        # (prevents e.g. a kanban drag & drop or an import from skipping them)
        if 'state' in vals and not self.env.context.get('import_folder_workflow'):
            raise UserError(_("Utilisez les boutons du dossier pour changer d'étape."))
        if 'partner_id' in vals:
            for record in self:
                if record.purchase_order_ids.filtered(
                        lambda po: po.partner_id.commercial_partner_id.id != vals['partner_id']):
                    raise UserError(_("Le dossier %s a déjà des commandes d'un autre fournisseur.", record.name))
        return super().write(vals)

    def unlink(self):
        if any(record.state != 'draft' for record in self):
            raise ValidationError(_("Seuls les dossiers en brouillon peuvent être supprimés."))
        return super().unlink()

    @api.constrains('etd', 'eta', 'arrival_date', 'opening_date')
    def _check_dates(self):
        for record in self:
            if record.etd and record.eta and record.eta < record.etd:
                raise ValidationError(_("L'arrivée prévue (ETA) ne peut pas précéder le départ prévu (ETD)."))
            if record.etd and record.arrival_date and record.arrival_date < record.etd:
                raise ValidationError(_("La date d'arrivée réelle ne peut pas précéder le départ prévu (ETD)."))

    # -------------------------------------------------------------------------
    # Computes
    # -------------------------------------------------------------------------

    @api.depends('eta', 'state')
    def _compute_is_late(self):
        today = fields.Date.context_today(self)
        for record in self:
            record.is_late = bool(record.eta) and record.eta < today and record.state in ('domiciliation', 'in_transit')

    @api.depends('purchase_order_ids.picking_ids', 'landed_cost_ids')
    def _compute_counts(self):
        for record in self:
            record.count_reception = len(record.purchase_order_ids.picking_ids)
            record.count_purchases = len(record.purchase_order_ids)
            record.count_landed_costs = len(record.landed_cost_ids)

    @api.depends('invoice_ids.import_type')
    def _compute_invoice_counts(self):
        for record in self:
            for import_type in ('customs', 'transit', 'local', 'foreign'):
                record[f'count_{import_type}_invoice'] = len(
                    record.invoice_ids.filtered(lambda m: m.import_type == import_type))

    @api.depends('landed_cost_ids.state', 'purchase_order_ids.picking_ids', 'invoice_ids.line_ids.is_landed_costs_line')
    def _compute_landed_cost_visible(self):
        for record in self:
            if record.landed_cost_ids.filtered(lambda c: c.state != 'cancel'):
                record.landed_cost_visible = False
            else:
                record.landed_cost_visible = bool(record._get_landed_cost_lines()) and bool(record._get_done_receptions())

    def _get_landed_cost_lines(self):
        return self.invoice_ids.filtered(lambda m: m.state != 'cancel').line_ids.filtered('is_landed_costs_line')

    def _get_done_receptions(self):
        return self.purchase_order_ids.picking_ids.filtered(
            lambda p: p.state == 'done' and p.picking_type_code == 'incoming')

    # -------------------------------------------------------------------------
    # Workflow
    # -------------------------------------------------------------------------

    def _set_state(self, vals):
        return self.with_context(import_folder_workflow=True).write(vals)

    def _check_state(self, *states):
        for record in self:
            if record.state not in states:
                raise UserError(_("Le dossier %s n'est pas à la bonne étape pour cette action.", record.name))

    def action_domiciliation(self):
        self._check_state('draft')
        for record in self:
            if not record.purchase_order_ids:
                raise UserError(_("Liez au moins une commande d'achat au dossier %s avant la domiciliation.", record.name))
        self._set_state({'state': 'domiciliation'})

    def action_in_transit(self):
        self._check_state('domiciliation')
        for record in self:
            if not (record.domiciliation_bank_id and record.domiciliation_number):
                raise UserError(_("Renseignez la banque et le n° de domiciliation du dossier %s.", record.name))
        self._set_state({'state': 'in_transit'})

    def action_customs(self):
        self._check_state('in_transit')
        for record in self:
            if not record.bill_of_lading:
                raise UserError(_("Renseignez le n° de connaissement / LTA du dossier %s.", record.name))
            if not record.arrival_date:
                raise UserError(_("Renseignez la date d'arrivée réelle du dossier %s.", record.name))
        self._set_state({'state': 'customs'})

    def action_received(self):
        self._check_state('customs')
        for record in self:
            pickings = record.purchase_order_ids.picking_ids.filtered(lambda p: p.picking_type_code == 'incoming')
            if not pickings.filtered(lambda p: p.state == 'done') or pickings.filtered(lambda p: p.state not in ('done', 'cancel')):
                raise UserError(_("Toutes les réceptions du dossier %s doivent être validées.", record.name))
        self._set_state({'state': 'received', 'reception_date': fields.Date.context_today(self)})

    def action_close(self):
        self._check_state('received')
        for record in self:
            if record.landed_cost_ids.filtered(lambda c: c.state == 'draft'):
                raise UserError(_("Validez ou annulez les frais d'approche en brouillon du dossier %s.", record.name))
        self._set_state({'state': 'closed', 'closing_date': fields.Date.context_today(self)})
        self._compute_cost_lines()

    def action_reopen(self):
        self._check_state('closed')
        self._set_state({'state': 'received', 'closing_date': False})

    def action_previous_step(self):
        for record in self:
            if record.state in ('draft', 'closed'):
                raise UserError(_("Impossible de revenir en arrière depuis cette étape."))
            vals = {'state': WORKFLOW[WORKFLOW.index(record.state) - 1]}
            if record.state == 'received':
                vals['reception_date'] = False
            record._set_state(vals)

    # -------------------------------------------------------------------------
    # Actions
    # -------------------------------------------------------------------------

    def action_view_landed_costs(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("stock_landed_costs.action_stock_landed_cost")
        views = [(self.env.ref('stock_landed_costs.view_stock_landed_cost_tree2').id, 'list'), (False, 'form'), (False, 'kanban')]
        return dict(action, domain=[('id', 'in', self.landed_cost_ids.ids)],
                    context=dict(self.env.context, default_import_folder_id=self.id), views=views)

    def action_view_receptions(self):
        self.ensure_one()
        return {
            'name': _("Réceptions"),
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'view_mode': 'list,form',
            'context': {'create': False},
            'domain': [('id', 'in', self.purchase_order_ids.picking_ids.ids)],
        }

    def action_view_purchases(self):
        self.ensure_one()
        return {
            'name': _("Commandes d'achat"),
            'type': 'ir.actions.act_window',
            'res_model': 'purchase.order',
            'view_mode': 'list,form',
            'context': {'default_import_folder_id': self.id, 'default_partner_id': self.partner_id.id},
            'domain': [('import_folder_id', '=', self.id)],
        }

    def _action_view_invoices(self, import_type, name, partner=None, create=True):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("account.action_move_in_invoice_type")
        context = {'create': create}
        if create:
            context.update({
                'default_import_type': import_type,
                'default_import_folder_id': self.id,
                'default_move_type': 'in_invoice',
            })
            if partner:
                context['default_partner_id'] = partner.id
        return dict(action, name=name, context=context, domain=[
            ('import_type', '=', import_type),
            ('import_folder_id', '=', self.id),
        ])

    def action_view_transit_invoices(self):
        return self._action_view_invoices('transit', _("Factures transitaire"), partner=self.forwarder_id)

    def action_view_customs_invoices(self):
        return self._action_view_invoices('customs', _("Factures douane"))

    def action_view_local_invoices(self):
        return self._action_view_invoices('local', _("Factures locales"))

    def action_view_foreign_invoices(self):
        return self._action_view_invoices('foreign', _("Factures étrangères"), create=False)

    def button_create_landed_costs(self):
        """Create a `stock.landed.cost` on the done receptions of the folder, each cost line
        mirroring a landed cost line of the folder invoices."""
        self.ensure_one()
        landed_costs_lines = self._get_landed_cost_lines()
        pickings = self._get_done_receptions()
        if not landed_costs_lines or not pickings:
            raise UserError(_("Il faut au moins une réception validée et une ligne de frais d'approche sur les factures du dossier."))
        landed_cost = self.env['stock.landed.cost'].with_company(self.company_id).create({
            'import_folder_id': self.id,
            'picking_ids': pickings.ids,
            'cost_lines': [(0, 0, {
                'product_id': line.product_id.id,
                'name': line.product_id.name,
                'account_id': line.product_id.product_tmpl_id.get_product_accounts()['stock_valuation'].id,
                'price_unit': (-1 if line.move_id.move_type == 'in_refund' else 1) * line.currency_id._convert(
                    line.price_subtotal, line.company_currency_id, line.company_id,
                    line.move_id.invoice_date or fields.Date.context_today(line)),
                'split_method': line.product_id.split_method_landed_cost or 'equal',
            }) for line in landed_costs_lines],
        })
        action = self.env["ir.actions.actions"]._for_xml_id("stock_landed_costs.action_stock_landed_cost")
        return dict(action, view_mode='form', res_id=landed_cost.id, views=[(False, 'form')])

    def action_compute_cost_lines(self):
        self._compute_cost_lines()

    def _compute_cost_lines(self):
        """Rebuild the cost price summary: one line per purchase order line received.
        The purchase value is the current stock value of the receipt without the landed costs,
        so a vendor bill posted after the landed costs is taken into account."""
        CostLine = self.env['import.folder.cost.line'].sudo()
        for record in self:
            CostLine.search([('folder_id', '=', record.id)]).unlink()
            moves = record._get_done_receptions().move_ids.filtered(lambda m: m.state == 'done' and m.purchase_line_id)
            adjustments = record.landed_cost_ids.filtered(lambda c: c.state == 'done').valuation_adjustment_lines
            by_line = {}
            for move in moves:
                data = by_line.setdefault(move.purchase_line_id, {'quantity': 0.0, 'base_cost': 0.0, 'landed_cost': 0.0})
                data['quantity'] += move._get_valued_qty()
                data['base_cost'] += move.sudo().with_context(import_folder_without_landed_cost=True)._get_value()
                data['landed_cost'] += sum(adjustments.filtered(lambda l: l.move_id == move).mapped('additional_landed_cost'))
            CostLine.create([{
                'folder_id': record.id,
                'purchase_line_id': po_line.id,
                'product_id': po_line.product_id.id,
                'quantity': data['quantity'],
                # purchase price expressed in the product unit, like the quantity
                'purchase_price_unit': po_line.product_uom_id._compute_price(po_line.price_unit, po_line.product_id.uom_id),
                'purchase_currency_id': po_line.currency_id.id,
                'base_cost': data['base_cost'],
                'landed_cost': data['landed_cost'],
            } for po_line, data in by_line.items()])


class ImportFolderCostLine(models.Model):
    _name = 'import.folder.cost.line'
    _description = "Coût de revient d'un article importé"
    _order = 'folder_id, id'

    folder_id = fields.Many2one('import.folder', string="Dossier", required=True, ondelete='cascade', index=True)
    company_currency_id = fields.Many2one(related='folder_id.company_currency_id')
    purchase_line_id = fields.Many2one('purchase.order.line', string="Ligne de commande")
    product_id = fields.Many2one('product.product', string="Article", required=True)
    uom_id = fields.Many2one(related='product_id.uom_id', string="Unité")
    quantity = fields.Float(string="Quantité", digits='Product Unit')
    purchase_currency_id = fields.Many2one('res.currency', string="Devise d'achat")
    purchase_price_unit = fields.Monetary(string="Prix d'achat (devise)", currency_field='purchase_currency_id')
    base_cost = fields.Monetary(string="Valeur d'achat", currency_field='company_currency_id')
    landed_cost = fields.Monetary(string="Frais d'approche", currency_field='company_currency_id')
    final_cost = fields.Monetary(string="Coût de revient total", currency_field='company_currency_id',
                                 compute='_compute_unit_costs', store=True)
    base_cost_unit = fields.Monetary(string="Prix d'achat unitaire", currency_field='company_currency_id',
                                     compute='_compute_unit_costs', store=True)
    landed_cost_unit = fields.Monetary(string="Frais unitaires", currency_field='company_currency_id',
                                       compute='_compute_unit_costs', store=True)
    final_cost_unit = fields.Monetary(string="Coût de revient unitaire", currency_field='company_currency_id',
                                      compute='_compute_unit_costs', store=True)
    landed_cost_rate = fields.Float(string="Coefficient d'approche", compute='_compute_unit_costs', store=True,
                                    help="Coût de revient / valeur d'achat")

    @api.depends('quantity', 'base_cost', 'landed_cost')
    def _compute_unit_costs(self):
        for line in self:
            line.final_cost = line.base_cost + line.landed_cost
            qty = line.quantity or 1.0
            line.base_cost_unit = line.base_cost / qty
            line.landed_cost_unit = line.landed_cost / qty
            line.final_cost_unit = line.final_cost / qty
            line.landed_cost_rate = line.final_cost / line.base_cost if line.base_cost else 0.0
