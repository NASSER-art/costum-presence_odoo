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
        'views/menu_root.xml',
        'views/presence_views.xml',
        'views/menu_presence_daily.xml',
        'views/menu_calendar.xml',
        'views/menu_synthesis.xml',
        'views/menu_import.xml',
        'views/wizard_views.xml',
    ],
    'installable': True,
    'auto_install': False,
    'application': True,
    'license': 'LGPL-3',
}
