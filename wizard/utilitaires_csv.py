# -*- coding: utf-8 -*-
"""
Utilitaires pour l'import CSV des présences
- Constantes de configuration
- Fonctions de parsing et normalisation
"""

import logging
from datetime import datetime

_logger = logging.getLogger(__name__)

# ════════════════════════════════════════════════════════════════════════════
# CONSTANTES DE CONFIGURATION
# ════════════════════════════════════════════════════════════════════════════

# Formats de date seule (sans heure)
DATE_SEULE_FORMATS = [
    '%d/%m/%Y',   # FR  : 02/02/2026
    '%d.%m.%Y',   # EU  : 02.02.2026
    '%Y-%m-%d',   # ISO : 2026-02-02
]

# Formats d'heure seule (HH:MM ou HH:MM:SS)
HEURE_FORMATS = [
    '%H:%M:%S',
    '%H:%M',
]

# Mois français
MOIS_FR = {
    1: 'Janvier', 2: 'Février', 3: 'Mars', 4: 'Avril',
    5: 'Mai', 6: 'Juin', 7: 'Juillet', 8: 'Août',
    9: 'Septembre', 10: 'Octobre', 11: 'Novembre', 12: 'Décembre',
}

# Colonnes CSV reconnues
COLONNES_MATRICULE = ['matricule', 'mat', 'badge', 'id', 'code']
COLONNES_NOM = ['nom', 'name', 'employé', 'employe', 'employee']
COLONNES_DATE = ['date']
COLONNES_TIME_IN = ['entrée', 'entree', 'heure entrée', 'heure entree', 'h entrée', 'in']
COLONNES_TIME_OUT = ['sortie', 'heure sortie', 'h sortie', 'out']


# ════════════════════════════════════════════════════════════════════════════
# FONCTIONS UTILITAIRES
# ════════════════════════════════════════════════════════════════════════════

def normaliser_colonne(nom_colonne: str) -> str:
    """
    Normalise le nom d'une colonne CSV pour comparaison.
    
    - Minuscules
    - Supprime les espaces inutiles
    - Supprime les BOM et caractères spéciaux
    
    Args:
        nom_colonne: Nom brut de la colonne
        
    Returns:
        Nom normalisé
    """
    return (nom_colonne
            .strip()
            .rstrip('.')
            .strip()
            .lower()
            .replace('\ufeff', '')
            .replace('\xa0', ' '))


def parser_date_seule(valeur: str):
    """
    Parse une date sans heure (ex: 02/02/2026).

    Returns:
        datetime.date ou None
    """
    if not valeur or not valeur.strip():
        return None
    
    valeur = valeur.strip()
    for fmt in DATE_SEULE_FORMATS:
        try:
            return datetime.strptime(valeur, fmt).date()
        except ValueError:
            continue
    
    _logger.warning("Impossible de parser la date : '%s'", valeur)
    return None


def parser_heure(valeur: str):
    """
    Parse une heure seule (ex: 7:38 ou 16:18).

    Returns:
        datetime.time ou None
    """
    if not valeur or not valeur.strip():
        return None
    
    valeur = valeur.strip()
    
    # Normalise "7:38" → "07:38"
    if len(valeur) == 4 and valeur[1] == ':':
        valeur = '0' + valeur
    
    for fmt in HEURE_FORMATS:
        try:
            return datetime.strptime(valeur, fmt).time()
        except ValueError:
            continue
    
    _logger.warning("Impossible de parser l'heure : '%s'", valeur)
    return None