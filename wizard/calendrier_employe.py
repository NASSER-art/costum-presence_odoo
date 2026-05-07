# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import UserError
from datetime import datetime


class CalendrierEmploye(models.TransientModel):
    _name = 'employee.calendar.wizard'
    _description = 'Wizard pour voir le calendrier annuel d\'un employé'

    employee_id = fields.Many2one(
        comodel_name='hr.employee',
        string='Employé',
        required=True,
        help='Sélectionner l\'employé pour voir son calendrier',
    )
    
    year = fields.Selection(
        selection=lambda self: self._get_year_selection(),
        string='Année',
        required=True,
        default=lambda self: str(datetime.now().year),
        help='Année pour laquelle afficher le calendrier',
    )

    def _get_year_selection(self):
        """Génère la liste des années disponibles"""
        current_year = datetime.now().year
        years = [(str(y), str(y)) for y in range(current_year - 30, current_year + 30)]
        return years

    def action_view_calendar(self):
        """Ouvre le calendrier filtré pour l'employé sélectionné"""
        self.ensure_one()
        
        
        now = datetime.now()
        start_date = f"{self.year}-{now.month:02d}-{now.day:02d}"

        return {
            'name': f'Calendrier de {self.employee_id.name} - {self.year}',
            'type': 'ir.actions.act_window',
            'res_model': 'custom.presence.record',
            'view_type': 'calendar',
            'view_mode': 'calendar',
            'view_id': self.env.ref('custom_presences.view_custom_presence_record_calendar_employee').id,
            'domain': [
                ('employee_id', '=', self.employee_id.id),
                ('year', '=', int(self.year))
            ],
            'context': {
                'default_employee_id': self.employee_id.id,
                'initial_date': start_date,
            },
        }
