{
    'name': 'Surin templates',
    'version': '19.0.1.0.0',
    'license': 'LGPL-3',
    'summary': 'Surin templates',
    'description': 'Surin templates',
    'category': 'Base',
    'author': 'Abdelhak',
    'depends': ['surin_fixed_discount', 'sale_pdf_quote_builder'],
    'data': [
        'views/external_layout.xml',
        'views/report_invoice_document.xml',
        'views/sale_order_report.xml',
        'views/report_delivery_document.xml',
        'views/privacy_policy_view.xml',
    ],
    'assets': {
        'web.report_assets_common': [
                'surin_templates/static/src/css/style.css',
            ]
    },
    'installable': True,
    'auto_install': False
}
