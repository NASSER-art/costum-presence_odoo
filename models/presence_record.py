# -*- coding: utf-8 -*-

import logging
from odoo import models, fields, api
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class CustomPresenceRecord(models.Model):
    _name = 'custom.presence.record'
    _description = 'Enregistrement de présence journalier'
    _order = 'check_in desc'

    # ─── Champs principaux ───────────────────────────────────────────────────

    employee_id = fields.Many2one(
        comodel_name='hr.employee',
        string='Employé',
        required=True,
        ondelete='cascade',
        index=True,
    )
    check_in = fields.Datetime(
        string='Entrée',
        required=True,
        index=True,
    )
    check_out = fields.Datetime(
        string='Sortie',
    )
    pause_start = fields.Datetime(
        string='Début de pause',
        help='Heure de début de la pause',
    )
    pause_end = fields.Datetime(
        string='Fin de pause',
        help='Heure de fin de la pause',
    )
    pause_duration = fields.Float(
        string='Durée de pause',
        compute='_compute_pause_duration',
        store=True,
        digits=(10, 2),
        help='Durée totale de la pause en heures',
    )
    worked_hours = fields.Float(
        string='Heures travaillées',
        compute='_compute_worked_hours',
        store=True,
        digits=(10, 2),
    )
    month = fields.Integer(
        string='Mois',
        index=True,
        compute='_compute_month_year',
        store=True,
    )
    year = fields.Integer(
        string='Année',
        index=True,
        compute='_compute_month_year',
        store=True,
    )
    notes = fields.Text(
        string='Notes',
    )
    imported_from = fields.Char(
        string='Fichier source',
        help='Nom du fichier CSV source de cet enregistrement',
    )

    # ─── Champs calculés ─────────────────────────────────────────────────────

    employee_name = fields.Char(
        related='employee_id.name',
        string='Nom employé',
        store=True,
        readonly=True,
    )
    month_year_display = fields.Char(
        string='Mois / Année',
        compute='_compute_month_year_display',
        store=True,
        index=True,
    )

    # ─── SQL Constraints ─────────────────────────────────────────────────────

    _sql_constraints = [
        (
            'unique_employee_check_in',
            'UNIQUE(employee_id, check_in)',
            'Une entrée en double existe déjà pour cet employé à cette heure.',
        )
    ]

    # ─── Méthodes de création/modification ────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        """Initialiser pause_start et pause_end à check_in lors de la création"""
        for vals in vals_list:
            # Initialiser pause_start et pause_end à check_in si non fournis
            if vals.get('check_in'):
                if not vals.get('pause_start'):
                    vals['pause_start'] = vals['check_in']
                if not vals.get('pause_end'):
                    vals['pause_end'] = vals['check_in']
        return super().create(vals_list)

    def write(self, vals):
        """Si check_in change et pause non encore défini, mettre à jour"""
        if vals.get('check_in'):
            for record in self:
                if not record.pause_start and not vals.get('pause_start'):
                    vals['pause_start'] = vals['check_in']
                if not record.pause_end and not vals.get('pause_end'):
                    vals['pause_end'] = vals['check_in']
        return super().write(vals)

    # ─── Compute ─────────────────────────────────────────────────────────────
    @api.depends('check_in')
    def _compute_month_year(self):
        """Extrait automatiquement le mois et l'année de la date d'entrée"""
        for record in self:
            if record.check_in:
                record.month = record.check_in.month
                record.year = record.check_in.year
            else:
                record.month = 0
                record.year = 0

    @api.depends('pause_start', 'pause_end')
    def _compute_pause_duration(self):
        """Calcule la durée totale de la pause"""
        for record in self:
            if record.pause_start and record.pause_end:
                delta = record.pause_end - record.pause_start
                record.pause_duration = delta.total_seconds() / 3600.0
            else:
                record.pause_duration = 0.0

    @api.depends('check_in', 'check_out', 'pause_start', 'pause_end')
    def _compute_worked_hours(self):
        """
        Calcule automatiquement les heures travaillées
        
        Formule: Heures travaillées = (sortie - entrée) - durée_pause
        
        Exemple:
            Entrée:        09:00
            Sortie:        17:30
            Pause début:   12:00
            Pause fin:     13:00
            
            Total brut:    8.5 heures
            Durée pause:   1.0 heure
            Heures réelles: 7.5 heures ✅
        """
        for record in self:
            if record.check_in and record.check_out:
                delta = record.check_out - record.check_in
                total_hours = delta.total_seconds() / 3600.0
                # Soustraire la durée de la pause
                record.worked_hours = total_hours - record.pause_duration
            else:
                record.worked_hours = 0.0

    @api.depends('month', 'year')
    def _compute_month_year_display(self):
        """Affiche le nom du mois et l'année (ex: Mars 2026)"""
        MONTHS = {
            1: 'Janvier', 2: 'Février', 3: 'Mars', 4: 'Avril',
            5: 'Mai', 6: 'Juin', 7: 'Juillet', 8: 'Août',
            9: 'Septembre', 10: 'Octobre', 11: 'Novembre', 12: 'Décembre',
        }
        for record in self:
            month_name = MONTHS.get(record.month, str(record.month))
            record.month_year_display = f"{month_name} {record.year}"

    @api.onchange('check_in', 'check_out')
    def _onchange_check_in_out(self):
        """Initialise pause_start et pause_end à check_in par défaut"""
        if self.check_in:
            from datetime import timedelta
            # Initialiser pause_start à check_in si pas encore rempli
            if not self.pause_start:
                self.pause_start = self.check_in
            # Initialiser pause_end à check_in si pas encore rempli
            if not self.pause_end:
                self.pause_end = self.check_in
            
            # Suggestion intelligente au milieu de la journée si sortie est remplie
            if self.check_out and not self.pause_start and not self.pause_end:
                total_duration = self.check_out - self.check_in
                mid_time = self.check_in + total_duration / 2
                self.pause_start = mid_time.replace(hour=int(mid_time.hour), minute=0, second=0)
                self.pause_end = self.pause_start + timedelta(hours=1)

    # ─── Contraintes Python ──────────────────────────────────────────────────

    @api.constrains('check_in', 'check_out')
    def _check_dates(self):
        """
        🔴 ANOMALIE #2: Validation de l'ordre des dates
        
        Description:
            Vérifie que la date de sortie est APRÈS la date d'entrée
            
        Anomalie détectée:
            ❌ check_out < check_in  → ERREUR (heures négatives)
            ❌ check_out = check_in  → ERREUR (durée = 0)
            ✅ check_out > check_in  → OK
            
        Exemple d'anomalie:
            Entrée:  2026-03-27 17:30
            Sortie:  2026-03-27 09:00
            ❌ Sortie avant entrée! (impossible)
            
        Solution:
            Correction manuelle dans le formulaire
        """
        for record in self:
            if record.check_out and record.check_in:
                if record.check_out <= record.check_in:
                    raise ValidationError(
                        f"La date de sortie doit être postérieure à la date d'entrée "
                        f"pour l'employé {record.employee_id.name}."
                    )

    @api.constrains('pause_start', 'pause_end')
    def _check_pause_dates(self):
        """Vérifie que la fin de pause est APRÈS le début de pause"""
        for record in self:
            if record.pause_start and record.pause_end:
                if record.pause_end <= record.pause_start:
                    raise ValidationError(
                        f"La fin de pause doit être postérieure au début de pause "
                        f"pour l'employé {record.employee_id.name}."
                    )

    @api.constrains('check_in', 'check_out', 'pause_start', 'pause_end')
    def _check_pause_within_shift(self):
        """Vérifie que la pause est bien comprise entre l'entrée et la sortie"""
        for record in self:
            if record.pause_start and record.pause_end:
                if record.check_in and record.check_out:
                    if record.pause_start < record.check_in or record.pause_end > record.check_out:
                        raise ValidationError(
                            f"La pause doit être comprise entre l'entrée et la sortie "
                            f"pour l'employé {record.employee_id.name}."
                        )

    @api.constrains('month')
    def _check_month(self):
        """
        🔴 ANOMALIE #3: Validation du mois (1-12)
        
        Description:
            Vérifie que le mois est valide (compris entre 1 et 12)
            
        Anomalie détectée:
            ❌ month = 0   → ERREUR
            ❌ month = 13  → ERREUR
            ❌ month = -1  → ERREUR
            ✅ month = 1-12 → OK
            
        Exemple d'anomalie:
            Mois saisi: 15 (novembre n'existe pas à 15)
            ❌ Impossible
            
        Cause:
            Erreur lors de l'import CSV
            Ou saisie manuelle erronée
        """
        for record in self:
            if record.month and not (1 <= record.month <= 12):
                raise ValidationError("Le mois doit être compris entre 1 et 12.")

    @api.constrains('year')
    def _check_year(self):
        """
        🔴 ANOMALIE #4: Validation de l'année (2000-2100)
        
        Description:
            Vérifie que l'année est dans la plage autorisée
            
        Anomalie détectée:
            ❌ year < 2000  → ERREUR (données prédiluvienne)
            ❌ year > 2100  → ERREUR (données futuristes)
            ✅ year 2000-2100 → OK
            
        Exemple d'anomalie:
            Année saisie: 1999 (avant 2000)
            ❌ Rejeté
            
            Année saisie: 2150 (après 2100)
            ❌ Rejeté
            
        Cause:
            Erreur de saisie dans le CSV
            Bug de parsing de date
        """
        for record in self:
            if record.year and not (2000 <= record.year <= 2100):
                raise ValidationError("L'année doit être comprise entre 2000 et 2100.")

    # ─── Méthodes métier ─────────────────────────────────────────────────────

    def _check_overlap(self):
        """
        🔴 ANOMALIE #5: Détection des chevauchements de présences
        
        Description:
            Vérifie qu'un employé ne peut pas être présent à deux endroits différents
            ou avoir deux présences qui se chevauchent. Recherche les conflits et 
            retourne des messages d'avertissement.
            
        Anomalie détectée:
            ❌ Créneaux qui se chevauchent pour un même employé
            ❌ Présences en double au même moment
            ✅ Créneaux sans chevauchement → OK (retourne liste vide)
            
        Exemple d'anomalie:
            Employé Pierre:
            - Créneau 1: 09:00-12:00 (Atelier A)
            - Créneau 2: 11:30-14:00 (Atelier B)  ← Chevauchement 11:30-12:00!
            ❌ Impossible: impossible d'être aux 2 endroits
            → Retourne: ["Chevauchement détecté pour Pierre le 2024-01-10 09:00.."]
            
        Logic de détection:
            Pour chaque nouvelle présence (check_in, check_out)
            Chercher si existe:
            existing.check_in < new.check_out  ET
            existing.check_out > new.check_in
            → Ces deux conditions ensemble = chevauchement certifié
        
        Causes courantes:
            - Erreur d'import CSV (doublon)
            - Mauvaise saisie manuelle d'horaires
            - Bug système (2 pointages simultanés ou GPS erroné)
            
        Retour:
            [] si OK
            ["Avertissement: ..."] si chevauchement trouvé
        """
        warnings = []
        for record in self.filtered(lambda r: r.check_out):
            domain = [
                ('employee_id', '=', record.employee_id.id),
                ('id', '!=', record.id),
                ('check_in', '<', record.check_out),
                ('check_out', '>', record.check_in),
                ('check_out', '!=', False),
            ]
            overlapping = self.search(domain)
            if overlapping:
                warnings.append(
                    f"Chevauchement détecté pour {record.employee_id.name} "
                    f"le {record.check_in} → {record.check_out}"
                )
        return warnings

    # ─── Display name ────────────────────────────────────────────────────────

    def name_get(self):
        result = []
        for rec in self:
            date_str = rec.check_in.strftime('%d/%m/%Y %H:%M') if rec.check_in else '?'
            result.append((rec.id, f"{rec.employee_id.name} — {date_str}"))
        return result
