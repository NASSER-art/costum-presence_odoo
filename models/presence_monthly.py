# -*- coding: utf-8 -*-

import logging
from datetime import datetime
import calendar as cal_lib
from odoo import models, fields, api
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class CustomPresenceMonthly(models.Model):
    _name = 'custom.presence.monthly'
    _description = 'Synthèse mensuelle des présences'
    _order = 'year desc, month desc, employee_id'
    _rec_name = 'display_name'

    # ─── Champs principaux ───────────────────────────────────────────────────

    employee_id = fields.Many2one(
        comodel_name='hr.employee',
        string='Employé',
        required=True,
        ondelete='cascade',
        index=True,
    )
    month = fields.Integer(
        string='Mois',
        required=True,
        index=True,
    )
    year = fields.Integer(
        string='Année',
        required=True,
        index=True,
    )
    month_name = fields.Char(
        string='Période',
        compute='_compute_month_name',
        store=True,
    )

    # ─── Champs calculés ─────────────────────────────────────────────────────

    total_hours = fields.Float(
        string='Total heures',
        compute='_compute_totals',
        store=True,
        digits=(10, 2),
    )
    total_days = fields.Integer(
        string='Jours travaillés',
        compute='_compute_totals',
        store=True,
    )
    avg_hours_per_day = fields.Float(
        string='Heures moyennes/jour',
        compute='_compute_totals',
        store=True,
        digits=(10, 2),
    )
    record_count = fields.Integer(
        string='Nb pointages',
        compute='_compute_totals',
        store=True,
    )
    theoretical_hours = fields.Float(
        string='Heures Théo.',
        compute='_compute_theoretical_hours',
        store=True,
        digits=(10, 2),
        help='Heures théoriques selon le calendrier de travail Odoo de l\'employé.',
    )
    hours_diff = fields.Float(
        string='Différence',
        compute='_compute_hours_diff',
        store=True,
        digits=(10, 2),
        help='Écart entre les heures réelles (CSV) et les heures théoriques.',
    )
    is_under_hours = fields.Boolean(
        string='Sous les heures',
        compute='_compute_hours_diff',
        store=True,
        help='Vrai si l\'employé a moins d\'heures que le théorique.',
    )
    resource_calendar_id = fields.Many2one(
        related='employee_id.resource_calendar_id',
        string='Plan de travail',
        store=True,
        readonly=True,
    )
    presence_record_ids = fields.One2many(
        comodel_name='custom.presence.record',
        inverse_name=None,
        string='Pointages',
        compute='_compute_presence_records',
    )

    # ─── SQL Constraints ─────────────────────────────────────────────────────

    _sql_constraints = [
        (
            'unique_employee_month_year',
            'UNIQUE(employee_id, month, year)',
            'Une synthèse mensuelle existe déjà pour cet employé ce mois-ci.',
        )
    ]

    # ─── Compute ─────────────────────────────────────────────────────────────

    @api.depends('month', 'year')
    def _compute_month_name(self):
        months_fr = {
            1: 'Janvier', 2: 'Février', 3: 'Mars', 4: 'Avril',
            5: 'Mai', 6: 'Juin', 7: 'Juillet', 8: 'Août',
            9: 'Septembre', 10: 'Octobre', 11: 'Novembre', 12: 'Décembre',
        }
        for rec in self:
            rec.month_name = f"{months_fr.get(rec.month, '?')} {rec.year}"

    @api.depends('employee_id', 'month', 'year')
    def _compute_totals(self):
        """
        🔴 ANOMALIE #6: Calcul des totaux mensuels
        
        Description:
            Agrège tous les pointages du mois pour calculer:
            - Total des heures travaillées
            - Nombre de jours travaillés (jours uniques)
            - Moyenne d'heures par jour
            - Nombre total de pointages
            
        Calcul détaillé:
            1. Récupère tous les records du mois (employee + month + year)
            2. Somme tous les worked_hours
            3. Compte les jours UNIQUES (pas 2 pointages = 2 jours)
            4. Moyenne = total_hours / unique_days (si > 0)
            5. Compte les records (pointages)
            
        Exemple concret:
            Employé: Pierre (mars 2024)
            - 01/03: 8 heures    │ jour unique 1
            - 02/03: 8 heures    │ jour unique 2
            - 02/03: 0.5 heures  │ même jour!
            - 03/03: 7 heures    │ jour unique 3
            
            Résultat:
            total_hours = 8 + 8 + 0.5 + 7 = 23.5h
            total_days = 3 (pas 4!)
            avg = 23.5 / 3 = 7.83h/jour
            record_count = 4 pointages
            
        Anomalies possibles:
            ❌ Plusieurs pointages le même jour (chevauchement)
            ❌ Total = 0 (pas travaillé?)
            ❌ Jours = 0 (calcul impossible)
        """
        PresenceRecord = self.env['custom.presence.record']
        for rec in self:
            records = PresenceRecord.search([
                ('employee_id', '=', rec.employee_id.id),
                ('month', '=', rec.month),
                ('year', '=', rec.year),
            ])
            total_hours = sum(records.mapped('worked_hours'))
            # Jours distincts travaillés
            unique_days = set()
            for r in records:
                if r.check_in:
                    unique_days.add(r.check_in.date())
            total_days = len(unique_days)

            rec.total_hours = total_hours
            rec.total_days = total_days
            rec.avg_hours_per_day = (
                total_hours / total_days if total_days > 0 else 0.0
            )
            rec.record_count = len(records)

    def _compute_presence_records(self):
        PresenceRecord = self.env['custom.presence.record']
        for rec in self:
            rec.presence_record_ids = PresenceRecord.search([
                ('employee_id', '=', rec.employee_id.id),
                ('month', '=', rec.month),
                ('year', '=', rec.year),
            ])

    @api.depends('employee_id', 'month', 'year')
    def _compute_theoretical_hours(self):
        """
        🔴 ANOMALIE #7: Calcul des heures théoriques (calendrier officiel)
        
        Description:
            Récupère les heures de travail ATTENDUES selon le calendrier
            de travail configuré dans Odoo pour cet employé
            
        Source de données:
            employee_id → resource_calendar_id (contrats/plannings Odoo)
            
        Calcul:
            1. Récupère le calendar de travail de l'employé
            2. Demande à Odoo le nombre d'heures du 1er au dernier jour du mois
            3. Tient compte des congés automatiquement (compute_leaves=True)
            4. Retourne le total attendu en heures
            
        Exemple:
            Employé: Marie (contrat CDI, 35h/semaine)
            Période: Mars 2024 (21 jours ouvrables, 2 jours de congé pris)
            Calcul Odoo:
            - Jours ouvrables: 21
            - Moins congés: -2
            - = 19 jours à 7h/jour = 133 heures théoriques
            
        Anomalies possibles:
            ❌ Pas de calendar configuré → 0 heures
            ❌ Erreur lors du calcul → exception capturée
            ❌ Données calendar corrompues → retry manuel
            
        Utilité:
            Permet de comparer vs heures réelles (CSV) pour détecter:
            - Absences non justifiées
            - Surtemps
            - Incohérences horaires
        """
        for rec in self:
            if not rec.employee_id or not rec.month or not rec.year:
                rec.theoretical_hours = 0.0
                continue
            try:
                calendar = rec.employee_id.resource_calendar_id
                if not calendar:
                    rec.theoretical_hours = 0.0
                    continue
                last_day = cal_lib.monthrange(rec.year, rec.month)[1]
                # Utiliser minuit UTC pour couvrir tout le mois
                start_dt = datetime(rec.year, rec.month, 1, 0, 0, 0)
                end_dt = datetime(rec.year, rec.month, last_day, 23, 59, 59)
                hours = calendar.get_work_hours_count(
                    start_dt, end_dt,
                    compute_leaves=True,
                )
                rec.theoretical_hours = hours
            except Exception as e:
                _logger.warning(
                    'Impossible de calculer les heures théoriques pour %s (%s/%s): %s',
                    rec.employee_id.name, rec.month, rec.year, e
                )
                rec.theoretical_hours = 0.0

    @api.depends('total_hours', 'theoretical_hours')
    def _compute_hours_diff(self):
        """
        🔴 ANOMALIE #8: Détection des écarts théorique vs réel
        
        Description:
            Calcule la différence entre les heures réelles (CSV) et
            les heures théoriques (calendrier Odoo). Signale si
            l'employé a MOINS travaillé que prévu.
            
        Calcul simple:
            hours_diff = total_hours - theoretical_hours
            
        Interprétation:
            hours_diff > 0  = Surtemps / Heures en plus  ✅
            hours_diff = 0  = Parfait / Pile à l'heure    ✅
            hours_diff < 0  = Manque d'heures / Sous-temps ❌ FLAG!
            
        Exemple concret:
            Employé: Jean (mars 2024)
            - Heures réelles (CSV): 152 heures
            - Heures théoriques (Odoo): 160 heures
            - Différence: 152 - 160 = -8 heures
            - is_under_hours: TRUE ← Alerte!
            
        Cas d'usage:
            ❌ Employé absent sans justification
            ❌ Contrôleur GPS défaillant (données manquantes)
            ❌ Bug d'import des données
            ❌ Congé oublié dans le calendrier Odoo
            
        Action recommandée:
            Si is_under_hours = TRUE:
            → Vérifier le justif d'absence
            → Vérifier les data CSV (manquantes?)
            → Vérifier le calendrier (congé ajouté?)
            → Contacter l'employé
        """
        for rec in self:
            rec.hours_diff = rec.total_hours - rec.theoretical_hours
            rec.is_under_hours = rec.hours_diff < 0.0

    # ─── Méthodes métier ─────────────────────────────────────────────────────

    @api.model
    def _update_or_create(self, employee_id, month, year):
        """
        Crée ou met à jour la synthèse mensuelle pour un employé/mois/année.
        Retourne l'enregistrement.
        """
        existing = self.search([
            ('employee_id', '=', employee_id),
            ('month', '=', month),
            ('year', '=', year),
        ], limit=1)
        if existing:
            existing._compute_totals()
            _logger.info(
                "Synthèse mensuelle mise à jour : employé=%s mois=%s/%s",
                employee_id, month, year
            )
            return existing
        else:
            record = self.create({
                'employee_id': employee_id,
                'month': month,
                'year': year,
            })
            _logger.info(
                "Synthèse mensuelle créée : employé=%s mois=%s/%s",
                employee_id, month, year
            )
            return record

    # ─── Display name ────────────────────────────────────────────────────────

    def name_get(self):
        result = []
        for rec in self:
            result.append((rec.id, f"{rec.employee_id.name} — {rec.month_name}"))
        return result
