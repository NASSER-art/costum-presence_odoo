# -*- coding: utf-8 -*-
{
    'name': 'Presence - Moderne Métale',
    'version': '16.0.1.2.0',
    'category': 'Human Resources',
    'summary': 'Gestion des présences : import CSV mensuel, calcul heures, statistiques RH',
    'description': """
Presences Moderne Metal - Module HR Autonome
==============================================
Module indépendant de gestion des présences RH :
- Menu principal autonome (non-intégré à RH)
- Import de fichiers CSV mensuels de présences
- Calcul automatique des heures travaillées par employé
- Synthèse mensuelle par employé
- Vues liste et statistiques complètes
    """,
    'author': 'Nasser Letaif',
    'website': '',
    'depends': ['hr', 'hr_attendance'],
    'external_dependencies': {},
    'data': [
        'security/ir.model.access.csv',
        'views/menu_principal.xml',
        'views/importation_vues.xml',    # Load first (contains action definitions)
        'views/pointage_vues.xml',
        'views/synthese_vues.xml',
        'views/calendrier_vues.xml',    # Load after importation_vues
    ],
    'installable': True,
    'auto_install': False,
    'application': True,
    'license': 'LGPL-3',
    'assets': {
        'web.assets_backend': [
            'custom_presences/static/src/css/import_wizard.css',
        ],
    },
}
