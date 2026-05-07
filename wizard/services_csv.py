# -*- coding: utf-8 -*-
"""
Services pour l'import CSV des présences
Regroupe TOUTE la logique métier d'import
"""

import base64
import csv
import io
import logging
from datetime import datetime

from odoo.exceptions import UserError

from .utilitaires_csv import (
    COLONNES_MATRICULE, COLONNES_NOM, COLONNES_DATE,
    COLONNES_TIME_IN, COLONNES_TIME_OUT, MOIS_FR,
    normaliser_colonne, parser_date_seule, parser_heure
)

_logger = logging.getLogger(__name__)


class ServicesImportCsv:
    """Services métier pour l'import CSV - Ordre logique d'exécution"""
    
    # ═════════════════════════════════════════════════════════════════════════
    # 1. DÉCODAGE ET PARSING DU CSV
    # ═════════════════════════════════════════════════════════════════════════
    
    @staticmethod
    def decoder_et_parser_csv(csv_file, csv_filename, encoding, delimiter):
        """
        Décode le fichier CSV et parse son contenu.
        
        Args:
            csv_file: Fichier CSV encodé en base64
            csv_filename: Nom du fichier
            encoding: Encodage du fichier (utf-8, utf-8-sig, latin-1, etc.)
            delimiter: Délimiteur CSV (,  ;  \t)
            
        Returns:
            dict avec:
                - col_map: Mapping des colonnes
                - rows: Liste des lignes
                - created: 0
                - skipped_duplicate: 0
                - skipped_no_employee: 0
                - skipped_invalid_date: 0
                - open_presences: 0
                - errors: []
                - employees_updated: set()
                - periods_detected: set()
        """
        if not csv_file:
            raise UserError("Veuillez sélectionner un fichier CSV.")

        if not csv_filename or not csv_filename.lower().endswith('.csv'):
            raise UserError("Format de fichier invalide. Veuillez importer un fichier au format .csv uniquement.")

        try:
            raw_bytes = base64.b64decode(csv_file)
            content = raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            raise UserError("Erreur d'encodage. Essayez UTF-8 BOM ou Latin-1.")

        reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)
        rows = list(reader)

        if not rows:
            raise UserError("Le fichier CSV est vide ou le délimiteur est incorrect.")

        raw_fieldnames = reader.fieldnames or []
        col_map = ServicesImportCsv.detecter_colonnes(raw_fieldnames)

        if not col_map.get('matricule'):
            raise UserError("Colonne Matricule introuvable.")
        if not col_map.get('date'):
            raise UserError("Colonne Date introuvable.")
        if not col_map.get('time_in'):
            raise UserError("Colonne Entrée (heure) introuvable.")

        return {
            'col_map': col_map,
            'rows': rows,
            'created': 0,
            'skipped_duplicate': 0,
            'skipped_no_employee': 0,
            'skipped_invalid_date': 0,
            'open_presences': 0,
            'errors': [],
            'employees_updated': set(),
            'periods_detected': set(),
        }
    
    # ═════════════════════════════════════════════════════════════════════════
    # 2. DÉTECTION DES COLONNES
    # ═════════════════════════════════════════════════════════════════════════
    
    @staticmethod
    def detecter_colonnes(noms_colonnes):
        """
        Détection flexible du mapping CSV → Odoo.

        Supporte le format :

        **Nouveau format** (5 colonnes) :
            Matricule | Nom | Date | Entrée | Sortie
            180       | Dabbebi Mouna | 02/02/2026 | 7:38 | 16:18

        Returns:
            dict avec les clés trouvées + 'format': 'new' | 'invalid'
        """
        resultat = {}
        normalises = {normaliser_colonne(f): f for f in noms_colonnes}

        for cle_norm, valeur_brute in normalises.items():
            # ── Nouveau format ──────────────────────────────────────────────
            if any(cle_norm == c for c in COLONNES_MATRICULE):
                resultat.setdefault('matricule', valeur_brute)
            elif cle_norm == 'date':
                resultat.setdefault('date', valeur_brute)
            elif any(cle_norm == c for c in COLONNES_TIME_IN):
                resultat.setdefault('time_in', valeur_brute)
            elif any(cle_norm == c for c in COLONNES_TIME_OUT):
                resultat.setdefault('time_out', valeur_brute)
            elif any(cle_norm == c for c in COLONNES_NOM):
                resultat.setdefault('nom', valeur_brute)

        # Détermine le format détecté (doit avoir matricule et date)
        if 'matricule' in resultat and 'date' in resultat:
            resultat['format'] = 'new'
        else:
            resultat['format'] = 'invalid'

        return resultat
    
    # ═════════════════════════════════════════════════════════════════════════
    # 3. TRAITEMENT DES LIGNES
    # ═════════════════════════════════════════════════════════════════════════
    
    @staticmethod
    def traiter_lignes_csv(env, rows, col_map, stats, csv_filename):
        """
        Traite toutes les lignes du CSV.
        
        Args:
            env: Environnement Odoo
            rows: Liste des lignes CSV
            col_map: Mapping des colonnes
            stats: Dictionnaire de statistiques
            csv_filename: Nom du fichier CSV
        """
        for line_no, row in enumerate(rows, start=2):
            ServicesImportCsv.traiter_ligne_nouveau_format(
                env, row, col_map, stats, line_no, csv_filename
            )
    
    @staticmethod
    def traiter_ligne_nouveau_format(env, row, col_map, stats, line_no, csv_filename):
        """
        Traite une ligne du CSV au format nouveau.
        
        Args:
            env: Environnement Odoo
            row: Ligne CSV (dict)
            col_map: Mapping des colonnes
            stats: Statistiques d'import
            line_no: Numéro de ligne (pour les erreurs)
            csv_filename: Nom du fichier source
        """
        Employee = env['hr.employee']
        PresenceRecord = env['custom.presence.record']

        # Extraction des valeurs
        matricule_raw = (row.get(col_map.get('matricule', '')) or '').strip()
        date_raw = (row.get(col_map.get('date', '')) or '').strip()
        time_in_raw = (row.get(col_map.get('time_in', '')) or '').strip()
        time_out_raw = (row.get(col_map.get('time_out', '')) or '').strip()

        if not matricule_raw:
            return

        # Validation du matricule
        try:
            emp_id = int(matricule_raw)
        except ValueError:
            stats['skipped_no_employee'] += 1
            stats['errors'].append(f"Ligne {line_no}: matricule non numérique — '{matricule_raw}'")
            return

        # Vérification de l'existence de l'employé
        employee = Employee.browse(emp_id)
        if not employee.exists():
            stats['skipped_no_employee'] += 1
            stats['errors'].append(f"Ligne {line_no}: aucun employé avec l'ID {emp_id}")
            return

        # Validation de la date
        jour = parser_date_seule(date_raw)
        if not jour:
            stats['skipped_invalid_date'] += 1
            stats['errors'].append(f"Ligne {line_no}: date invalide — '{date_raw}'")
            return

        stats['periods_detected'].add((jour.month, jour.year))

        # Validation de l'heure d'entrée
        heure_in = parser_heure(time_in_raw)
        if not heure_in:
            stats['skipped_invalid_date'] += 1
            stats['errors'].append(f"Ligne {line_no}: heure entrée invalide — '{time_in_raw}'")
            return

        check_in = datetime.combine(jour, heure_in)
        check_out = None

        # Validation de l'heure de sortie (optionnelle)
        if time_out_raw:
            heure_out = parser_heure(time_out_raw)
            if heure_out:
                check_out = datetime.combine(jour, heure_out)
            else:
                stats['errors'].append(
                    f"Ligne {line_no}: heure sortie invalide '{time_out_raw}' — présence ouverte"
                )
                stats['open_presences'] += 1
        else:
            stats['open_presences'] += 1

        # Vérification des doublons (toujours active pour éviter les erreurs SQL)
        existing = PresenceRecord.search([
            ('employee_id', '=', employee.id),
            ('check_in', '=', check_in),
        ], limit=1)
        if existing:
            stats['skipped_duplicate'] += 1
            return

        # Création de la présence
        PresenceRecord.with_context(skip_monthly_recalc=True).create({
            'employee_id': employee.id,
            'check_in': check_in,
            'check_out': check_out,
            'imported_from': csv_filename or 'import_csv',
        })
        
        stats['created'] += 1
        stats['employees_updated'].add((employee.id, check_in.month, check_in.year))
    
    # ═════════════════════════════════════════════════════════════════════════
    # 4. MISE À JOUR DES SYNTHÈSES
    # ═════════════════════════════════════════════════════════════════════════
    
    @staticmethod
    def mettre_a_jour_syntheses(env, employees_updated):
        """
        Met à jour les synthèses mensuelles pour les employés modifiés.
        
        Args:
            env: Environnement Odoo
            employees_updated: Set de tuples (employee_id, month, year)
        """
        Monthly = env['custom.presence.monthly']
        for emp_id, month, year in employees_updated:
            Monthly._update_or_create(emp_id, month, year)
    
    # ═════════════════════════════════════════════════════════════════════════
    # 5. GÉNÉRATION DU RAPPORT HTML
    # ═════════════════════════════════════════════════════════════════════════
    
    @staticmethod
    def build_result_html(stats, csv_filename):
        """
        Construit le rapport HTML affiché directement dans le formulaire.
        
        Args:
            stats: Dictionnaire de statistiques
            csv_filename: Nom du fichier CSV
            
        Returns:
            str: HTML du rapport
        """
        periods = sorted(list(stats.get('periods_detected', set())))
        period_strings = [f"{MOIS_FR.get(m, m)} {y}" for m, y in periods]
        period_label = ", ".join(period_strings) if period_strings else "Inconnue"

        has_errors = bool(stats.get('errors', []))
        all_good = stats['created'] > 0 and not has_errors

        header_color = '#16a34a' if all_good else '#d97706'
        header_icon = '✓' if all_good else '⚠'

        errors_html = ''
        if has_errors:
            items = ''.join(
                f'<li style="padding:3px 0;color:#7f1d1d;">{e}</li>'
                for e in stats['errors']
            )
            errors_html = f'''
            <div style="margin-top:16px;padding:12px 16px;background:#fef2f2;
                        border-left:4px solid #ef4444;border-radius:6px;">
                <strong style="color:#dc2626;font-size:13px;">Avertissements / Erreurs :</strong>
                <ul style="margin:8px 0 0 16px;padding:0;font-size:12px;">{items}</ul>
            </div>'''

        return f'''
<div style="font-family:'Inter',sans-serif;margin:8px 0;">

  <!-- En-tête du rapport -->
  <div style="background:{header_color};color:#fff;border-radius:10px 10px 0 0;
              padding:14px 20px;display:flex;align-items:center;gap:10px;">
    <span style="font-size:22px;">{header_icon}</span>
    <div>
      <div style="font-size:15px;font-weight:700;">Rapport d'import — {period_label}</div>
      <div style="font-size:12px;opacity:.85;">{csv_filename or "fichier CSV"}</div>
    </div>
  </div>

  <!-- Statistiques -->
  <div style="display:flex;flex-wrap:wrap;gap:0;border:1px solid #e5e7eb;
              border-top:none;border-radius:0 0 10px 10px;overflow:hidden;">

    <div style="flex:1;min-width:110px;padding:16px 12px;text-align:center;
                border-right:1px solid #e5e7eb;background:#f0fdf4;">
      <div style="font-size:28px;font-weight:800;color:#16a34a;">{stats['created']}</div>
      <div style="font-size:11px;color:#166534;font-weight:600;margin-top:2px;">Créés</div>
    </div>

    <div style="flex:1;min-width:110px;padding:16px 12px;text-align:center;
                border-right:1px solid #e5e7eb;background:#f8fafc;">
      <div style="font-size:28px;font-weight:800;color:#64748b;">{stats['skipped_duplicate']}</div>
      <div style="font-size:11px;color:#475569;font-weight:600;margin-top:2px;">Doublons</div>
    </div>

    <div style="flex:1;min-width:110px;padding:16px 12px;text-align:center;
                border-right:1px solid #e5e7eb;
                background:{'#fff7ed' if stats['skipped_no_employee'] else '#f8fafc'};">
      <div style="font-size:28px;font-weight:800;
                  color:{'#ea580c' if stats['skipped_no_employee'] else '#94a3b8'};">
        {stats['skipped_no_employee']}
      </div>
      <div style="font-size:11px;font-weight:600;margin-top:2px;
                  color:{'#9a3412' if stats['skipped_no_employee'] else '#94a3b8'};">
        Employés introuvables
      </div>
    </div>

    <div style="flex:1;min-width:110px;padding:16px 12px;text-align:center;
                border-right:1px solid #e5e7eb;
                background:{'#fff7ed' if stats['skipped_invalid_date'] else '#f8fafc'};">
      <div style="font-size:28px;font-weight:800;
                  color:{'#ea580c' if stats['skipped_invalid_date'] else '#94a3b8'};">
        {stats['skipped_invalid_date']}
      </div>
      <div style="font-size:11px;font-weight:600;margin-top:2px;
                  color:{'#9a3412' if stats['skipped_invalid_date'] else '#94a3b8'};">
        Dates invalides
      </div>
    </div>

    <div style="flex:1;min-width:110px;padding:16px 12px;text-align:center;background:#f8fafc;">
      <div style="font-size:28px;font-weight:800;color:#94a3b8;">{stats['open_presences']}</div>
      <div style="font-size:11px;color:#94a3b8;font-weight:600;margin-top:2px;">Présences ouvertes</div>
    </div>

  </div>

  {errors_html}

</div>'''