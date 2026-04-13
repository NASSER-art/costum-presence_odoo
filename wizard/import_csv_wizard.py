# -*- coding: utf-8 -*-

import base64
import csv
import io
import logging
from datetime import datetime

from odoo import models, fields, api
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

# Formats de date acceptés
DATE_FORMATS = [
    '%Y-%m-%d %H:%M:%S',   # ISO : 2026-02-25 03:30:46
    '%d.%m.%Y %H:%M:%S',   # EU  : 25.02.2026 03:30:46
    '%d/%m/%Y %H:%M:%S',   # FR  : 25/02/2026 03:30:46
    '%Y-%m-%dT%H:%M:%S',   # ISO avec T
    '%d.%m.%Y %H:%M',      # sans secondes
    '%d/%m/%Y %H:%M',
    '%Y-%m-%d %H:%M',
]

MONTHS_FR = {
    1: 'Janvier', 2: 'Février', 3: 'Mars', 4: 'Avril',
    5: 'Mai', 6: 'Juin', 7: 'Juillet', 8: 'Août',
    9: 'Septembre', 10: 'Octobre', 11: 'Novembre', 12: 'Décembre',
}

# Colonnes CSV attendues (insensible à la casse + espaces)
COL_EMPLOYEE = ['nom employé', 'employee', 'nom', 'name', 'employe', 'employé']
COL_CHECK_IN = ['date entrée', 'date entree', 'check_in', 'checkin', 'entrée', 'entree', 'in']
COL_CHECK_OUT = ['date sortie', 'check_out', 'checkout', 'sortie', 'out']


def _parse_date(value: str):
    """
    Tente de parser une chaîne de date avec les formats connus.
    Retourne un objet datetime ou None si vide/non parsable.
    """
    if not value or not value.strip():
        return None
    value = value.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    _logger.warning("Impossible de parser la date : '%s'", value)
    return None


def _normalize_col(col: str) -> str:
    return col.strip().lower().replace('\ufeff', '').replace('\xa0', ' ')


class CustomPresenceImportWizard(models.TransientModel):
    _name = 'custom.presence.import.wizard'
    _description = 'Wizard import CSV des présences'

    # ─── Champs du formulaire ────────────────────────────────────────────────

    month = fields.Selection(
        selection=[
            ('1', 'Janvier'), ('2', 'Février'), ('3', 'Mars'),
            ('4', 'Avril'), ('5', 'Mai'), ('6', 'Juin'),
            ('7', 'Juillet'), ('8', 'Août'), ('9', 'Septembre'),
            ('10', 'Octobre'), ('11', 'Novembre'), ('12', 'Décembre'),
        ],
        string='Mois',
        required=True,
        default=lambda self: str(fields.Date.today().month),
    )
    year = fields.Integer(
        string='Année',
        required=True,
        default=lambda self: fields.Date.today().year,
    )
    csv_file = fields.Binary(
        string='Fichier CSV',
        required=True,
    )
    csv_filename = fields.Char(
        string='Nom du fichier',
    )
    delimiter = fields.Selection(
        selection=[(',', 'Virgule (,)'), (';', 'Point-virgule (;)'), ('\t', 'Tabulation')],
        string='Délimiteur',
        default=',',
        required=True,
    )
    encoding = fields.Selection(
        selection=[('utf-8', 'UTF-8'), ('utf-8-sig', 'UTF-8 BOM'), ('latin-1', 'Latin-1 / ISO-8859-1')],
        string='Encodage',
        default='utf-8-sig',
        required=True,
    )
    skip_existing = fields.Boolean(
        string='Ignorer les doublons',
        default=True,
        help='Si coché, les lignes dont (employé, check_in) existe déjà seront ignorées.',
    )
    update_monthly = fields.Boolean(
        string='Mettre à jour la synthèse mensuelle',
        default=True,
    )

    # ─── Action principale ───────────────────────────────────────────────────

    def action_import(self):
        """
        🔴 ANOMALIE #9-11: Détection d'anomalies lors de l'import CSV
        
        Description GÉNÉRALE:
            Lit un fichier CSV contenant des presences (nom, check_in, check_out)
            et les importe dans Odoo avec détection automatique d'anomalies.
            
        Étapes du processus:
            1. Décodage du fichier (UTF-8, Latin-1, ...)
            2. Parsing CSV (délimiteur: virgule, point-virgule, tab)
            3. Détection des colonnes (employee, check_in, check_out)
            4. Traitement ligne par ligne avec anomaly-detection
            5. Création dans la base de données
            6. Mise à jour des synthèses mensuelles
            7. Rapport/statut final
            
        ══════════════════════════════════════════════════════════════════════════
        ANOMALIES DÉTECTÉES (#9-11):
        ══════════════════════════════════════════════════════════════════════════
        
        🔴 ANOMALIE #9: EMPLOYÉ INTROUVABLE
        ─────────────────────────────────────────
        Cause:
            Le nom d'employé dans le CSV n'existe pas dans Odoo
            
        Exemple:
            CSV: "Jean Dupont"
            Odoo: Pas de correspondance
            Résultat: ❌ Ligne ignorée, compteur skipped_no_employee++
            
        Detection logic (lignes 181-195):
            Employee.search([('name', 'ilike', emp_name)], limit=1)
            → Si vide = anomalie
            
        Action requise:
            - Vérifier l'orthographe dans le CSV
            - Créer l'employé dans Odoo si nouveau
            - Mettre à jour le CSV
        
        ─────────────────────────────────────────────────────────────────────────
        
        🔴 ANOMALIE #10: DATE D'ENTRÉE INVALIDE
        ─────────────────────────────────────────
        Cause:
            Date d'entrée (check_in) ne peut pas être parsée dans les
            formats attendus (ISO, EU, FR, etc.)
            
        Exemple:
            CSV: "25-02-2026 03:30"  (format inacceptable)
            Formats acceptés:
            - '2026-02-25 03:30:46'  (ISO)
            - '25.02.2026 03:30:46'  (EU)
            - '25/02/2026 03:30:46'  (FR)
            - '2026-02-25T03:30:46'  (ISO avec T)
            
        Résultat: ❌ Ligne ignorée, compteur skipped_invalid_date++
        
        Detection logic (lignes 197-205):
            check_in = _parse_date(check_in_raw)
            if not check_in: → anomalie
            
        Action requise:
            - Formater les dates correctement
            - Ou ajouter le format dans DATE_FORMATS[] si manquant
        
        ─────────────────────────────────────────────────────────────────────────
        
        🔴 ANOMALIE #11: DOUBLON (SAME CHECK-IN)
        ─────────────────────────────────────────
        Cause:
            Même employé + même check_in_time existe déjà dans Odoo
            (probablement d'un import antérieur)
            
        Exemple:
            Employé: Pierre
            Check-in 1: 2026-03-27 09:00:00 → créé hier
            Check-in 2: 2026-03-27 09:00:00 → dans CSV d'aujourd'hui
            ❌ Doublon!
            
        Résultat:
            Si skip_existing=TRUE: Ligne ignorée, compteur skipped_duplicate++
            Si skip_existing=FALSE: Tentative création → ValidationError
            
        Detection logic (lignes 207-218):
            PresenceRecord.search([
                ('employee_id', '=', employee.id),
                ('check_in', '=', check_in),
            ], limit=1)
            if existing → anomalie
            
        Action requise:
            - Dédupliquer le CSV (Excel, pandas)
            - Ou cocher "Ignorer les doublons" et re-importer
        
        ─────────────────────────────────────────────────────────────────────────
        
        AUTRES ANOMALIES TRACKÉES:
        
        🟡 PRÉSENCE OUVERTE (open_presences)
            Si check_out est vide/invalide
            → Enregistrement valide mais incomplet
            → Ne bloque pas l'import
            → Compteur informatif
            
        🔥 ERREURS CRÉATION
            Si exception lors de PresenceRecord.create()
            → Anomalie ajoutée à stats['errors']
            → Import continue (pas bloquant)
        
        ══════════════════════════════════════════════════════════════════════════
        
        Résumé des compteurs retournés:
            - created: Nombre de présences créées
            - skipped_duplicate: Doublons ignorés (#11)
            - skipped_no_employee: Employés introuvables (#9)
            - skipped_invalid_date: Dates invalides (#10)
            - open_presences: Presences sans check_out (info)
            - errors: Liste détaillée des problèmes
        """
        self.ensure_one()

        month_int = int(self.month)
        year_int = self.year

        if not self.csv_file:
            raise UserError("Veuillez sélectionner un fichier CSV.")

        # --- Décodage du fichier ---
        try:
            raw_bytes = base64.b64decode(self.csv_file)
            content = raw_bytes.decode(self.encoding)
        except Exception as exc:
            raise UserError(
                f"Impossible de décoder le fichier. Vérifiez l'encodage sélectionné.\n{exc}"
            )

        # --- Parsing CSV ---
        try:
            reader = csv.DictReader(
                io.StringIO(content),
                delimiter=self.delimiter,
            )
            rows = list(reader)
        except Exception as exc:
            raise UserError(f"Erreur lors de la lecture du CSV : {exc}")

        if not rows:
            raise UserError("Le fichier CSV est vide ou ne contient pas d'entêtes valides.")

        # --- Normalisation des colonnes ---
        raw_fieldnames = reader.fieldnames or []
        col_map = self._detect_columns(raw_fieldnames)

        if not col_map.get('employee'):
            raise UserError(
                f"Colonne 'Nom Employé' introuvable dans le CSV.\n"
                f"Colonnes détectécustom_module_grh/custom_presences/examples/presences_2026-03.csv 0,
            'skipped_invalid_date': 0,
            'open_presences': 0,
            'errors': [],
        }
        employees_updated = set()

        for line_no, row in enumerate(rows, start=2):
            emp_name = (row.get(col_map['employee']) or '').strip()
            check_in_raw = (row.get(col_map['check_in']) or '').strip()
            check_out_raw = ''
            if col_map.get('check_out'):
                check_out_raw = (row.get(col_map['check_out']) or '').strip()

            # Employé vide → ignorer
            if not emp_name:
                _logger.debug("Ligne %d : nom employé vide, ignorée.", line_no)
                continue

            # Recherche employé
            employee = Employee.search(
                [('name', 'ilike', emp_name)], limit=1
            )
            if not employee:
                # Essai avec variantes (sans accents)
                employee = Employee.search([('name', '=', emp_name)], limit=1)
            if not employee:
                msg = f"Ligne {line_no} : employé '{emp_name}' introuvable dans Odoo."
                _logger.warning(msg)
                stats['skipped_no_employee'] += 1
                stats['errors'].append(msg)
                continue

            # Parse check_in
            check_in = _parse_date(check_in_raw)
            if not check_in:
                msg = f"Ligne {line_no} ({emp_name}) : date d'entrée invalide ou vide '{check_in_raw}'."
                _logger.warning(msg)
                stats['skipped_invalid_date'] += 1
                stats['errors'].append(msg)
                continue

            # Parse check_out (optionnel)
            check_out = _parse_date(check_out_raw)
            if not check_out:
                stats['open_presences'] += 1
                _logger.info(
                    "Ligne %d (%s) : présence ouverte (pas de check_out).",
                    line_no, emp_name,
                )

            # Calcul mois/année depuis check_in
            record_month = check_in.month
            record_year = check_in.year

            # Doublon ?
            if self.skip_existing:
                existing = PresenceRecord.search([
                    ('employee_id', '=', employee.id),
                    ('check_in', '=', check_in),
                ], limit=1)
                if existing:
                    stats['skipped_duplicate'] += 1
                    _logger.debug(
                        "Ligne %d (%s) : doublon ignoré.", line_no, emp_name
                    )
                    continue

            # Création de l'enregistrement
            vals = {
                'employee_id': employee.id,
                'check_in': check_in,
                'check_out': check_out,
                'month': record_month,
                'year': record_year,
                'imported_from': self.csv_filename or 'import_csv',
            }

            try:
                PresenceRecord.create(vals)
                stats['created'] += 1
                employees_updated.add((employee.id, record_month, record_year))
                _logger.info(
                    "Enregistrement créé : %s %s → %s",
                    emp_name, check_in, check_out or 'ouvert'
                )
            except Exception as exc:
                msg = f"Ligne {line_no} ({emp_name}) : erreur création — {exc}"
                _logger.error(msg)
                stats['errors'].append(msg)

        # --- Mise à jour synthèse mensuelle ---
        if self.update_monthly and employees_updated:
            Monthly = self.env['custom.presence.monthly']
            for emp_id, rec_month, rec_year in employees_updated:
                Monthly._update_or_create(emp_id, rec_month, rec_year)

        # --- Rapport final ---
        _logger.info(
            "Import terminé : créés=%d, doublons=%d, employés intro=%d, "
            "dates inv=%d, présences ouvertes=%d",
            stats['created'], stats['skipped_duplicate'],
            stats['skipped_no_employee'], stats['skipped_invalid_date'],
            stats['open_presences'],
        )

        return self._build_result_action(stats, month_int, year_int)

    # ─── Helpers ─────────────────────────────────────────────────────────────

    def _detect_columns(self, fieldnames):
        """
        🟡 DÉTECTION DE COLONNES: Reconnaissance flexible du mapping CSV
        
        Description:
            Le CSV peut avoir des colonnes avec différents noms.
            Cette fonction détecte les colonnes employee / check_in / check_out
            même si leurs noms varient (avec/sans accents, espaces, casse, etc.)
            
        Stratégie de détection:
            1. Normalise chaque nom du CSV
               "  Nom Employé  " → "nom employé"
               "Check_In"       → "check_in"
               "DATE SORTIE"    → "date sortie"
            
            2. Compare contre les listes de variantes connues:
               COL_EMPLOYEE = ["nom employé", "employee", "nom", ...]
               COL_CHECK_IN = ["date entrée", "check_in", "checkin", ...]
               COL_CHECK_OUT = ["date sortie", "check_out", "sortie", ...]
            
            3. Retourne le premier match trouvé
            
        Exemple:
            Fichier CSV colonnes brutes:
            ["Nom Employé", "Date/Heure Entrée", "Date/Heure Sortie"]
            
            Normalisation:
            {"nom employé": "Nom Employé", "date/heure entrée": "Date/Heure Entrée", ...}
            
            Résultat:
            {
                'employee': 'Nom Employé',      (trouvé dans COL_EMPLOYEE)
                'check_in': 'Date/Heure Entrée', (trouvé dans COL_CHECK_IN)
                'check_out': 'Date/Heure Sortie' (trouvé dans COL_CHECK_OUT)
            }
            
        Variantes acceptées:
            Employé: "nom employé", "employee", "nom", "name", "employe", "employé"
            Check-in: "date entrée", "date entree", "check_in", "checkin", "entrée", etc.
            Check-out: "date sortie", "check_out", "checkout", "sortie", etc.
            
        Note: Si une colonne n'est pas trouvée, elle n'apareît pas dans le dict
        (check_out est optionnel)
        """
        result = {}
        normalized = {_normalize_col(f): f for f in fieldnames}

        for key_norm, raw in normalized.items():
            if any(key_norm == c or key_norm.startswith(c) for c in COL_EMPLOYEE):
                result.setdefault('employee', raw)
            elif any(key_norm == c or c in key_norm for c in COL_CHECK_IN):
                result.setdefault('check_in', raw)
            elif any(key_norm == c or c in key_norm for c in COL_CHECK_OUT):
                result.setdefault('check_out', raw)

        return result

    def _build_result_action(self, stats, month, year):
        """
        Génère un message de synthèse avec les résultats de l'import
        et retourne une action Odoo pour afficher le rapport et rediriger.
        
        Synthèse affichée:
            ✅ Enregistrements créés     : N
            • Doublons ignorés           : N (ANOMALIE #11)
            • Employés introuvables      : N (ANOMALIE #9)
            • Dates invalides            : N (ANOMALIE #10)
            • Présences ouvertes         : N (sans check_out)
            
        Détails d'erreurs:
            Les premières 20 erreurs affichées avec contexte
            (ligne, employé, raison)
        """
        lines = [
            f"✅ Import terminé — {MONTHS_FR.get(month, month)} {year}",
            "",
            f"• Enregistrements créés    : {stats['created']}",
            f"• Doublons ignorés         : {stats['skipped_duplicate']}",
            f"• Employés introuvables    : {stats['skipped_no_employee']}",
            f"• Dates invalides          : {stats['skipped_invalid_date']}",
            f"• Présences ouvertes       : {stats['open_presences']}",
        ]
        if stats['errors']:
            lines.append("")
            lines.append("⚠️ Avertissements / Erreurs :")
            for err in stats['errors'][:20]:
                lines.append(f"  - {err}")
            if len(stats['errors']) > 20:
                lines.append(f"  ... et {len(stats['errors']) - 20} autre(s).")

        message = '\n'.join(lines)
        _logger.info(message)

        # Redirection vers la liste des présences journalières
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Import CSV Présences',
                'message': f"Créés: {stats['created']} | Doublons: {stats['skipped_duplicate']} "
                           f"| Intro: {stats['skipped_no_employee']}",
                'type': 'success' if stats['created'] > 0 else 'warning',
                'sticky': True,
                'next': {
                    'type': 'ir.actions.act_window',
                    'name': 'Présences journalières',
                    'res_model': 'custom.presence.record',
                    'view_mode': 'tree,form',
                    'views': [(False, 'tree'), (False, 'form')],
                    'domain': [],
                    'context': {},
                    'target': 'current',
                },
            },
        }
