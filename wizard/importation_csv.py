# -*- coding: utf-8 -*-
"""
Wizard pour l'import de fichier CSV de présences

Supporte le format CSV suivant :

  Nouveau : Matricule. | Nom. | Date. | Entrée. | Sortie.
            180        | Dabbebi Mouna | 02/02/2026 | 7:38 | 16:18

Le Matricule est l'ID réel de l'employé (hr.employee.id).
"""

import logging

from odoo import models, fields
from .services_csv import ServicesImportCsv

_logger = logging.getLogger(__name__)


class ImportationCsv(models.TransientModel):
    _name = 'custom.presence.import.wizard'
    _description = 'Wizard import CSV des présences'

    # ═════════════════════════════════════════════════════════════════════════
    # CHAMPS
    # ═════════════════════════════════════════════════════════════════════════

    csv_file = fields.Binary(
        string='Fichier CSV à importer',
        required=True,
    )

    csv_filename = fields.Char(string='Nom du fichier')

    delimiter = fields.Selection(
        selection=[(',', 'Virgule  ( , )'), (';', 'Point-virgule  ( ; )'), ('\t', 'Tabulation  (Tab)')],
        string='Délimiteur CSV',
        default='\t',
        required=True,
    )

    encoding = fields.Selection(
        selection=[
            ('utf-8', 'UTF-8'),
            ('utf-8-sig', 'UTF-8 BOM'),
            ('latin-1', 'Latin-1'),
            ('cp1252', 'Windows-1252'),
        ],
        string='Encodage',
        default='utf-8-sig',
        required=True,
    )

    update_monthly = fields.Boolean(string='Mettre à jour synthèses', default=True)

    import_result_html = fields.Html(string='Rapport d\'import', readonly=True, sanitize=False)

    # ═════════════════════════════════════════════════════════════════════════
    # ACTIONS
    # ═════════════════════════════════════════════════════════════════════════

    def action_import(self):
        """Lance l'import CSV et recharge le formulaire avec le rapport."""
        self.ensure_one()

        # Réinitialise le rapport
        self.write({'import_result_html': False})

        # 1. Décode et parse le CSV
        stats = ServicesImportCsv.decoder_et_parser_csv(
            csv_file=self.csv_file,
            csv_filename=self.csv_filename,
            encoding=self.encoding,
            delimiter=self.delimiter
        )

        col_map = stats.get('col_map')
        rows = stats.get('rows')

        _logger.info(
            "Import CSV — colonnes: %s | lignes: %d",
            list(col_map.keys()), len(rows)
        )

        # 2. Traite les lignes
        ServicesImportCsv.traiter_lignes_csv(
            env=self.env,
            rows=rows,
            col_map=col_map,
            stats=stats,
            csv_filename=self.csv_filename
        )

        # 3. Met à jour les synthèses mensuelles
        employees_to_update = stats.pop('employees_updated', set())
        if self.update_monthly and employees_to_update:
            ServicesImportCsv.mettre_a_jour_syntheses(self.env, employees_to_update)

        # 4. Génère le rapport HTML
        result_html = ServicesImportCsv.build_result_html(stats, self.csv_filename)

        # 5. Affiche le rapport
        self.write({'import_result_html': result_html})

        # Recharge le formulaire
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'custom.presence.import.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'view_type': 'form',
            'target': 'new',
        }

    def action_reset(self):
        """Remet le wizard à zéro pour un nouvel import."""
        self.ensure_one()
        self.write({
            'import_result_html': False,
            'csv_file': False,
            'csv_filename': False,
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'custom.presence.import.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'view_type': 'form',
            'target': 'new',
        }