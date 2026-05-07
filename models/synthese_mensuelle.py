# -*- coding: utf-8 -*-

from datetime import datetime
import calendar as cal_lib
from odoo import models, fields, api
from ..wizard.utilitaires_csv import MOIS_FR


class SyntheseMensuelle(models.Model):
    _name = 'custom.presence.monthly'
    _description = 'Synthèse mensuelle des présences'
    _order = 'year desc, month desc, employee_id'

    # ─── Champs principaux ───────────────────────────────────────────────────

    employee_id = fields.Many2one(
        'hr.employee',
        string='Employé',
        required=True,
        ondelete='cascade',
        index=True,
    )

    month = fields.Integer(string='Mois', required=True, index=True)
    year = fields.Integer(string='Année', required=True, index=True)

    month_name = fields.Char(
        string='Mois/Année',
        compute='_compute_month_name',
        store=True,
    )

    # ─── Champs calculés ─────────────────────────────────────────────────────

    total_hours = fields.Float(compute='_compute_totals', store=True, digits=(10, 2))
    total_days = fields.Integer(compute='_compute_totals', store=True)
    avg_hours_per_day = fields.Float(compute='_compute_totals', store=True, digits=(10, 2))
    # CORRECTIF : "Inlast_dayteger" → "Integer"
    record_count = fields.Integer(compute='_compute_totals', store=True)

    theoretical_hours = fields.Float(
        compute='_compute_theoretical_hours',
        store=True,
        digits=(10, 2),
    )

    hours_diff = fields.Float(compute='_compute_hours_diff', store=True, digits=(10, 2))
    hours_percent = fields.Float(compute='_compute_hours_percent', store=True, digits=(10, 2))
    state = fields.Selection(
        [('sous_heures', 'Sous-heures'),
         ('normal', 'Normal'),
         ('surtemps', 'Surtemps')],
        compute='_compute_state',
        store=True,
    )

    is_under_hours = fields.Boolean(compute='_compute_hours_diff', store=True)

    resource_calendar_id = fields.Many2one(
        related='employee_id.resource_calendar_id',
        store=True,
        readonly=True,
    )

    presence_record_ids = fields.One2many(
        'custom.presence.record',
        compute='_compute_presence_records',
    )

    _sql_constraints = [
        ('unique_employee_month_year',
         'UNIQUE(employee_id, month, year)',
         'Une synthèse mensuelle existe déjà pour cet employé ce mois-ci.')
    ]

    # ─── Compute ─────────────────────────────────────────────────────────────

    @api.depends('month', 'year')
    def _compute_month_name(self):
        for rec in self:
            rec.month_name = f"{MOIS_FR.get(rec.month, '?')} {rec.year}"

    @api.depends('employee_id', 'month', 'year')
    def _compute_totals(self):
        Presence = self.env['custom.presence.record']
        for rec in self:
            records = Presence.search([
                ('employee_id', '=', rec.employee_id.id),
                ('month', '=', rec.month),
                ('year', '=', rec.year),
            ])

            rec.total_hours = sum(records.mapped('worked_hours'))
            rec.total_days = len({r.check_in.date() for r in records if r.check_in})
            rec.record_count = len(records)
            rec.avg_hours_per_day = (
                rec.total_hours / rec.total_days if rec.total_days else 0.0
            )

    def _compute_presence_records(self):
        Presence = self.env['custom.presence.record']
        for rec in self:
            rec.presence_record_ids = Presence.search([
                ('employee_id', '=', rec.employee_id.id),
                ('month', '=', rec.month),
                ('year', '=', rec.year),
            ])

    @api.depends('employee_id', 'month', 'year')
    def _compute_theoretical_hours(self):
        for rec in self:
            if not rec.employee_id or not rec.month or not rec.year:
                rec.theoretical_hours = 0.0
                continue

            calendar = rec.employee_id.resource_calendar_id
            if not calendar:
                rec.theoretical_hours = 0.0
                continue

            last_day = cal_lib.monthrange(rec.year, rec.month)[1]
            start_dt = datetime(rec.year, rec.month, 1, 0, 0, 0)
            end_dt = datetime(rec.year, rec.month, last_day, 23, 59, 59)

            rec.theoretical_hours = calendar.get_work_hours_count(
                start_dt, end_dt,
                compute_leaves=True,
            )

    @api.depends('total_hours', 'theoretical_hours')
    def _compute_hours_diff(self):
        for rec in self:
            rec.hours_diff = rec.total_hours - rec.theoretical_hours
            rec.is_under_hours = rec.hours_diff < 0

    @api.depends('total_hours', 'theoretical_hours')
    def _compute_hours_percent(self):
        for rec in self:
            rec.hours_percent = (
                (rec.total_hours / rec.theoretical_hours) * 100
                if rec.theoretical_hours else 0.0
            )

    @api.depends('hours_diff')
    def _compute_state(self):
        for rec in self:
            if rec.hours_diff > 0.01:
                rec.state = 'surtemps'
            elif rec.hours_diff < -0.01:
                rec.state = 'sous_heures'
            else:
                rec.state = 'normal'

    # ─── Métier ─────────────────────────────────────────────────────────────

    @api.model
    def _update_or_create(self, employee_id, month, year):
        """Crée ou retrouve la synthèse mensuelle et force le recalcul des champs storés."""
        record = self.search([
            ('employee_id', '=', employee_id),
            ('month', '=', month),
            ('year', '=', year),
        ], limit=1)

        if not record:
            record = self.create({
                'employee_id': employee_id,
                'month': month,
                'year': year,
            })
        else:
            # CORRECTIF : on invalide les champs storés pour forcer leur recalcul
            # plutôt que de dupliquer la logique de calcul dans _recalcul_synthese.
            record.invalidate_recordset([
                'total_hours', 'total_days', 'avg_hours_per_day', 'record_count',
                'theoretical_hours', 'hours_diff', 'hours_percent', 'state', 'is_under_hours',
            ])

        return record

    def name_get(self):
        return [
            (rec.id, f"{rec.employee_id.name} — {rec.month_name}")
            for rec in self
        ]