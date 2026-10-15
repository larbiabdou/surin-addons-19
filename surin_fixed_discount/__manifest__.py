{
    'name': 'Remise fixe par ligne (règles Surin)',
    'version': '19.0.1.0.0',
    'license': 'LGPL-3',
    'summary': "Remise fixe = montant total de la ligne, montants de remise sur factures et commandes",
    'description': """
Reprend les adaptations faites en 17.0 directement dans les modules OCA
account_invoice_fixed_discount et sale_fixed_discount, pour garder ces
derniers identiques à OCA :

* la remise fixe porte sur la ligne entière (et non sur l'unité) :
  pourcentage = remise / (quantité x prix unitaire) ;
* champs « Montant de remise » et « Total sans remise » sur les lignes,
  les factures et les commandes (utilisés par les rapports imprimés).
""",
    'category': 'Accounting',
    'author': 'Abdelhak',
    'depends': ['account_invoice_fixed_discount', 'sale_fixed_discount'],
    'data': [
        'views/account_move_views.xml',
    ],
    'installable': True,
}
