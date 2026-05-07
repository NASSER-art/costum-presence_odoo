# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import ValidationError
from ..wizard.utilitaires_csv import MOIS_FR


class PointageJournalier(models.Model):
    _name = 'custom.presence.record'
    _description = 'Enregistrement de présence journalier'
    _order = 'check_in desc'

    employee_id = fields.Many2one(
        'hr.employee',
        string='Employé',
        required=True,
        ondelete='cascade',
        index=True,
    )

    check_in = fields.Datetime(
        string='Heure d\'entrée',
        required=True,
        index=True,
    )

    check_out = fields.Datetime(
        string='Heure de sortie',
    )

    pause_start = fields.Datetime(string='Début de pause')
    pause_end = fields.Datetime(string='Fin de pause')

    pause_duration = fields.Float(
        compute='_compute_pause_duration',
        store=True,
        digits=(10, 2),
        group_operator=False,
    )

    worked_hours = fields.Float(
        compute='_compute_worked_hours',
        store=True,
        digits=(10, 2),
        group_operator=False,
    )

    pause_duration_display = fields.Char(
        compute='_compute_time_displays',
        string='Pause',
    )

    worked_hours_display = fields.Char(
        compute='_compute_time_displays',
        string='Heures',
    )

    month = fields.Integer(compute='_compute_month_year', store=True, index=True)
    year = fields.Integer(compute='_compute_month_year', store=True, index=True)

    notes = fields.Text()
    imported_from = fields.Char(readonly=True)

    employee_name = fields.Char(
        related='employee_id.name',
        store=True,
        readonly=True,
    )

    month_year_display = fields.Char(
        compute='_compute_month_year_display',
        store=True,
    )

    _sql_constraints = [
        (
            'unique_employee_check_in',
            'UNIQUE(employee_id, check_in)',
            'Duplicate entry.',
        )
    ]

    # ───────── CREATE ─────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('check_in'):
                vals.setdefault('pause_start', vals['check_in'])
                vals.setdefault('pause_end', vals['check_in'])

        records = super().create(vals_list)
        records._trigger_monthly_recalc()
        return records

    # ───────── WRITE ─────────
    def write(self, vals):
        # CORRECTIF : on ne positionne les pauses par défaut que si check_in
        # est modifié ET que les pauses ne sont pas déjà fournies dans vals.
        if 'check_in' in vals:
            new_check_in = vals['check_in']
            vals.setdefault('pause_start', new_check_in)
            vals.setdefault('pause_end', new_check_in)

        res = super().write(vals)

        if any(k in vals for k in ['check_in', 'pause_start', 'pause_end', 'check_out']):
            self._trigger_monthly_recalc()

        return res

    # ───────── SYNTHÈSE ─────────
    def _trigger_monthly_recalc(self):
        Monthly = self.env['custom.presence.monthly']

        for rec in self:
            if rec.month and rec.year:
                monthly = Monthly.search([
                    ('employee_id', '=', rec.employee_id.id),
                    ('month', '=', rec.month),
                    ('year', '=', rec.year),
                ], limit=1)

                if monthly:
                    # CORRECTIF : on invalide les champs storés au lieu d'appeler
                    # _recalcul_synthese (méthode supprimée pour éviter la duplication).
                    monthly.invalidate_recordset([
                        'total_hours', 'total_days', 'avg_hours_per_day', 'record_count',
                        'theoretical_hours', 'hours_diff', 'hours_percent', 'state', 'is_under_hours',
                    ])

    # ───────── COMPUTE ─────────
    @api.depends('check_in')
    def _compute_month_year(self):
        for rec in self:
            rec.month = rec.check_in.month if rec.check_in else 0
            rec.year = rec.check_in.year if rec.check_in else 0

    @api.depends('pause_start', 'pause_end')
    def _compute_pause_duration(self):
        for rec in self:
            if rec.pause_start and rec.pause_end:
                rec.pause_duration = (rec.pause_end - rec.pause_start).total_seconds() / 3600
            else:
                rec.pause_duration = 0.0

    @api.depends('check_in', 'check_out', 'pause_duration')
    def _compute_worked_hours(self):
        for rec in self:
            if rec.check_in and rec.check_out:
                total = (rec.check_out - rec.check_in).total_seconds() / 3600
                rec.worked_hours = total - rec.pause_duration
            else:
                rec.worked_hours = 0.0

    @api.depends('pause_duration', 'worked_hours')
    def _compute_time_displays(self):
        for rec in self:
            rec.pause_duration_display = self._format_hours_to_hhmm(rec.pause_duration)
            rec.worked_hours_display = self._format_hours_to_hhmm(rec.worked_hours)

    @staticmethod
    def _format_hours_to_hhmm(value):
        hours_value = value or 0.0
        total_minutes = int(round(hours_value * 60))
        hours = total_minutes // 60
        minutes = total_minutes % 60
        return f"{hours:02d}:{minutes:02d}"

    @api.depends('month', 'year')
    def _compute_month_year_display(self):
        for rec in self:
            rec.month_year_display = f"{MOIS_FR.get(rec.month, rec.month)} {rec.year}"

    # ───────── ONCHANGE ─────────
    @api.onchange('check_in', 'check_out')
    def _onchange_check_in_out(self):
        if self.check_in:
            self.pause_start = self.pause_start or self.check_in
            self.pause_end = self.pause_end or self.check_in

    # ───────── CONSTRAINTS ─────────
    @api.constrains('check_in', 'check_out')
    def _check_dates(self):
        for rec in self:
            if rec.check_out and rec.check_out <= rec.check_in:
                raise ValidationError("Invalid date order")

    @api.constrains('pause_start', 'pause_end')
    def _check_pause_dates(self):
        for rec in self:
            if rec.pause_start and rec.pause_end:
                if rec.pause_end < rec.pause_start:
                    raise ValidationError("Invalid pause")

    @api.constrains('month')
    def _check_month(self):
        for rec in self:
            if rec.month and not (1 <= rec.month <= 12):
                raise ValidationError("Invalid month")

    # ───────── OVERLAP ─────────
    def _check_overlap(self):
        warnings = []
        for rec in self:
            if rec.check_out:
                overlap = self.search([
                    ('employee_id', '=', rec.employee_id.id),
                    ('id', '!=', rec.id),
                    ('check_in', '<', rec.check_out),
                    ('check_out', '>', rec.check_in),
                ])
                if overlap:
                    warnings.append("Overlap detected")
        return warnings

    # ───────── NAME ─────────
    def name_get(self):
        # CORRECTIF : "rec.check_in+1" (invalide) → formatage lisible de la date
        return [
            (rec.id, f"{rec.employee_id.name} — {rec.check_in.strftime('%d/%m/%Y %H:%M') if rec.check_in else '?'}")
            for rec in self
        ]