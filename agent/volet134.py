"""5.6.134 : ce que dit la ligne d'envoi de l'assistant, à côté de la roue crantée.

- Première ligne : l'IA qui recevra la prochaine demande (``modele_prevu``), telle que le routage du cabinet la choisit à cet instant.
- Deuxième ligne : les compétences et les connecteurs RÉELLEMENT employés pour la réponse affichée (``employes``) : méthodes transmises au modèle
  (``skill_envois56108``, écrit juste avant l'appel) et connecteurs dont une source est jointe à la réponse. Rien n'est déduit ni supposé.

Aucun appel à un modèle, aucune écriture. Une lecture impossible ne montre rien ; elle ne bloque jamais une carte.
"""
import sqlite3

from .common import Stop

MAXIMUM = 12


def _ajouter(liste, valeur):
    valeur = ' '.join(str(valeur or '').split())[:120]
    if valeur and valeur not in liste and len(liste) < MAXIMUM:
        liste.append(valeur)


def modele_prevu(desk):
    """``{'ia', 'acces', 'message'}`` : modèle choisi automatiquement pour une demande à l'assistant ; ``ia`` vide et motif lisible sinon."""
    from .model import routed_config
    from .moteur56118 import est_local
    try:
        r = routed_config(desk.c, 'assistant')
    except Stop as ex:
        from .erreurs5634 import explain
        code = str(ex).split(':')[0]
        return {'ia': '', 'acces': '', 'message': explain(code, getattr(ex, 'detail', None))}
    genre = r.get('provider_type', 'ollama')
    local = genre == 'ollama' or r.get('provider_id', 'ollama') == 'ollama' or (genre == 'openai_local' and est_local(r))
    nom = str((r.get('display_model') if r.get('routeur5682') else '') or r.get('model') or '')
    return {'ia': nom, 'acces': 'locale' if local else 'externe', 'message': ''}


def _competences(desk, job_id):
    out = []
    try:
        for nom, skill in desk.db.execute('SELECT nom,skill FROM skill_envois56108 WHERE job_id=? ORDER BY at LIMIT 60', (job_id,)).fetchall():
            _ajouter(out, nom or skill)
    except sqlite3.Error:   # table absente : aucune méthode transmise sur cette base
        pass
    return out


def employes(desk, mission):
    """Compétences et connecteurs employés pour cette mission, et modèles du journal ; ``None`` si rien n'est tracé."""
    if not mission.get('job_id'):
        return None
    connecteurs = []
    for s in (mission.get('result') or {}).get('sources') or []:
        if isinstance(s, dict):
            _ajouter(connecteurs, s.get('connecteur') if isinstance(s.get('connecteur'), str) else '')
            if s.get('kind') == 'connecteur_externe':
                _ajouter(connecteurs, str(s.get('title') or '').replace('Connecteur « ', '').replace(' »', ''))
    out = {'ia': list((mission.get('quelle_ia124') or {}).get('modeles') or [])[:4], 'competences': _competences(desk, mission['job_id']), 'connecteurs': connecteurs}
    return out if any(out.values()) else None
