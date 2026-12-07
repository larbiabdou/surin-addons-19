{
    'name': "Dossier d'importation",
    'version': '19.0.1.0.0',
    'summary': "Suivi des dossiers d'importation : domiciliation, transit, dédouanement, frais d'approche",
    'description': "Dossiers d'importation avec workflow (brouillon, domiciliation, en transit, "
                   "en dédouanement, réceptionné, clôturé) et calcul des coûts de revient.",
    'category': 'Supply Chain/Purchase',
    'license': 'LGPL-3',
    'depends': ['purchase', 'stock_landed_costs', 'mail'],
    'data': [
        'security/import_folder_security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'views/import_folder_views.xml',
        'views/import_port_views.xml',
        'views/purchase_order_views.xml',
        'views/account_move_views.xml',
        'views/stock_landed_cost_views.xml',
    ],
    'installable': True,
    'auto_install': False,
}
