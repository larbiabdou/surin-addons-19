from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestImportFolder(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids += cls.env.ref('import_folder.group_import_folder')
        cls.category = cls.env['product.category'].create({
            'name': 'Import', 'property_cost_method': 'fifo', 'property_valuation': 'real_time'})
        cls.product = cls.env['product.product'].create({
            'name': 'Pigment', 'is_storable': True, 'categ_id': cls.category.id,
            'uom_id': cls.env.ref('uom.product_uom_kgm').id})
        cls.freight = cls.env['product.product'].create({
            'name': 'Fret', 'type': 'service', 'landed_cost_ok': True, 'split_method_landed_cost': 'by_quantity'})
        cls.supplier = cls.env['res.partner'].create({'name': 'Supplier', 'is_company': True})
        cls.other_supplier = cls.env['res.partner'].create({'name': 'Other supplier', 'is_company': True})
        cls.forwarder = cls.env['res.partner'].create({'name': 'Forwarder'})
        cls.bank = cls.env['res.bank'].create({'name': 'BNA'})

    def _create_folder(self, **vals):
        return self.env['import.folder'].create(dict({'partner_id': self.supplier.id}, **vals))

    def _create_po(self, folder, lines):
        po = self.env['purchase.order'].create({
            'partner_id': self.supplier.id, 'import_folder_id': folder.id,
            'order_line': [(0, 0, dict({'product_id': self.product.id}, **line)) for line in lines],
        })
        po.button_confirm()
        return po

    def _receive(self, po):
        for move in po.picking_ids.move_ids:
            move.quantity = move.product_uom_qty
        po.picking_ids.button_validate()

    def _bill(self, po):
        po.action_create_invoice()
        bill = po.invoice_ids
        bill.invoice_date = fields.Date.today()
        bill.action_post()
        return bill

    def _transit_invoice(self, folder, amount):
        folder.forwarder_id = folder.forwarder_id or self.forwarder
        ctx = folder.action_view_transit_invoices()['context']
        invoice = self.env['account.move'].with_context(**ctx).create({
            'invoice_date': fields.Date.today(),
            'invoice_line_ids': [(0, 0, {'product_id': self.freight.id, 'quantity': 1, 'price_unit': amount,
                                         'tax_ids': False, 'is_landed_costs_line': True})],
        })
        invoice.action_post()
        return invoice

    def _advance_to_customs(self, folder):
        folder.action_domiciliation()
        folder.write({'domiciliation_bank_id': self.bank.id, 'domiciliation_number': 'DOM-1'})
        folder.action_in_transit()
        folder.write({'bill_of_lading': 'BL-1', 'arrival_date': fields.Date.today()})
        folder.action_customs()

    def test_workflow_checks(self):
        folder = self._create_folder()
        self.assertTrue(folder.name.startswith('IMP/'))
        with self.assertRaises(UserError):
            folder.action_domiciliation()
        po = self._create_po(folder, [{'product_qty': 10, 'price_unit': 5}])
        folder.action_domiciliation()
        with self.assertRaises(UserError):
            folder.action_in_transit()
        folder.write({'domiciliation_bank_id': self.bank.id, 'domiciliation_number': 'DOM-1'})
        folder.action_in_transit()
        folder.bill_of_lading = 'BL-1'
        with self.assertRaises(UserError, msg="the arrival date is required"):
            folder.action_customs()
        folder.arrival_date = fields.Date.today()
        folder.action_customs()
        with self.assertRaises(UserError):
            folder.action_received()
        self._receive(po)
        folder.action_received()
        self.assertEqual(folder.state, 'received')
        folder.action_close()
        self.assertEqual(folder.state, 'closed')
        folder.action_reopen()
        folder.action_previous_step()
        self.assertEqual(folder.state, 'customs')
        self.assertFalse(folder.reception_date)

    def test_state_only_changes_through_buttons(self):
        folder = self._create_folder()
        with self.assertRaises(UserError):
            folder.write({'state': 'received'})
        with self.assertRaises(UserError):
            self._create_folder(state='closed')

    def test_dates(self):
        with self.assertRaises(ValidationError):
            self._create_folder(etd='2026-05-10', eta='2026-05-01')
        folder = self._create_folder(etd='2026-05-01', eta='2026-05-10')
        with self.assertRaises(ValidationError):
            folder.arrival_date = '2026-04-20'

    def test_one_supplier_per_folder(self):
        folder = self._create_folder()
        with self.assertRaises(ValidationError):
            self.env['purchase.order'].create({'partner_id': self.other_supplier.id, 'import_folder_id': folder.id})
        self._create_po(folder, [{'product_qty': 1, 'price_unit': 1}])
        with self.assertRaises(UserError):
            folder.partner_id = self.other_supplier
        with self.assertRaises(ValidationError):
            self.env['account.move'].create({
                'move_type': 'in_invoice', 'partner_id': self.other_supplier.id,
                'import_folder_id': folder.id, 'import_type': 'foreign'})

    def test_transit_invoice_defaults(self):
        folder = self._create_folder(forwarder_id=self.forwarder.id)
        invoice = self._transit_invoice(folder, 100)
        self.assertEqual(invoice.partner_id, self.forwarder)
        self.assertEqual(invoice.import_type, 'transit')
        self.assertEqual(folder.count_transit_invoice, 1)

    def test_cost_lines(self):
        folder = self._create_folder()
        ton = self.env.ref('uom.product_uom_ton')
        # same product on two lines at different prices, one of them bought per ton
        po = self._create_po(folder, [
            {'product_qty': 100, 'price_unit': 2},
            {'product_qty': 0.5, 'price_unit': 3000, 'product_uom_id': ton.id},
        ])
        self._advance_to_customs(folder)
        self._receive(po)
        self._transit_invoice(folder, 600)
        folder.action_received()
        landed_cost = self.env['stock.landed.cost'].browse(folder.button_create_landed_costs()['res_id'])
        landed_cost.button_validate()

        lines = folder.cost_line_ids.sorted('quantity')
        self.assertEqual(len(lines), 2, "one line per purchase order line")
        kg_line, ton_line = lines
        self.assertAlmostEqual(kg_line.quantity, 100)
        self.assertAlmostEqual(kg_line.purchase_price_unit, 2)
        self.assertAlmostEqual(ton_line.quantity, 500, msg="quantity in the product unit (kg)")
        self.assertAlmostEqual(ton_line.purchase_price_unit, 3, msg="price converted from ton to kg")
        self.assertAlmostEqual(kg_line.base_cost_unit, 2)
        self.assertAlmostEqual(ton_line.base_cost_unit, 3)
        # 600 split by quantity on 600 kg
        self.assertAlmostEqual(kg_line.landed_cost_unit, 1)
        self.assertAlmostEqual(ton_line.final_cost_unit, 4)

        # a bill posted after the landed cost at a different price is taken into account
        po.order_line[0].price_unit = 2.5
        self._bill(po)
        folder.action_compute_cost_lines()
        kg_line = folder.cost_line_ids.sorted('quantity')[0]
        self.assertAlmostEqual(kg_line.base_cost_unit, 2.5)
        self.assertAlmostEqual(kg_line.final_cost_unit, 3.5)

    def test_landed_cost_reset_to_draft(self):
        folder = self._create_folder()
        po = self._create_po(folder, [{'product_qty': 100, 'price_unit': 20}])
        self._advance_to_customs(folder)
        self._receive(po)
        self._bill(po)
        self._transit_invoice(folder, 500)
        landed_cost = self.env['stock.landed.cost'].browse(folder.button_create_landed_costs()['res_id'])
        landed_cost.button_validate()
        move = po.picking_ids.move_ids
        self.assertAlmostEqual(move.value, 2500)
        self.assertAlmostEqual(self.product.standard_price, 25)

        entry = landed_cost.account_move_id
        landed_cost.button_reset_to_draft()
        self.assertEqual(landed_cost.state, 'draft')
        self.assertTrue(entry.reversal_move_ids, "the journal entry is reversed, not deleted")
        self.assertAlmostEqual(move.value, 2000)
        self.assertAlmostEqual(self.product.standard_price, 20)
        self.assertFalse(sum(folder.cost_line_ids.mapped('landed_cost')))

        landed_cost.button_validate()
        self.assertAlmostEqual(self.product.standard_price, 25)
        with self.assertRaises(UserError):
            folder.action_close()  # still in customs
        folder.action_received()
        folder.action_close()
        self.assertEqual(folder.state, 'closed')
