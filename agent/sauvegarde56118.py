"""5.6.118 (lot F, F1) : sauvegarde sûre — reçus d'idempotence des enregistrements répétés (brouillon de la messagerie).

Le navigateur renvoie le MÊME numéro de commande (``cle``) tant que le contenu envoyé ne change pas (``v56118-sauvegarde.js``) : un nouvel
essai après une réponse perdue retrouve ici le résultat déjà obtenu, sans second dépôt. Une clé réutilisée pour un autre contenu est
refusée ; une demande encore en cours n'est jamais exécutée deux fois en parallèle ; une réservation abandonnée (coupure du processus)
est rendue à l'appelant, qui vérifie lui-même l'effet (en-tête de la clé sur le brouillon) avant de refaire quoi que ce soit.

Les reçus ne gardent que des identifiants (UID, génération, Message-ID, empreintes et tailles des pièces) : aucun texte, objet, adresse ni
nom de fichier ; ils sont purgés après deux jours. Ce ne sont pas des données de l'utilisateur (suivi technique des commandes).
"""
from datetime import datetime, timedelta, timezone
import json
import re

from .common import Stop

SCHEMA = '''
CREATE TABLE IF NOT EXISTS sauvegarde56118_recus(compte TEXT NOT NULL, route TEXT NOT NULL, cle TEXT NOT NULL, empreinte TEXT NOT NULL,
  etat TEXT NOT NULL DEFAULT 'en_cours', reponse TEXT NOT NULL DEFAULT '{}', cree TEXT NOT NULL, PRIMARY KEY(compte, route, cle));
'''
EXPORT = ()
EXPORT_EXCLUES = (('sauvegarde56118_recus', 'Reçus d’idempotence des enregistrements automatiques (numéro de commande, empreinte de la demande, '
                                            'identifiants du résultat ; aucun texte), purgés après deux jours.'),)
CLE = re.compile(r'[A-Za-z0-9_-]{8,80}')
GARDE = timedelta(days=2)
EN_COURS_MAX = timedelta(minutes=2)       # réservation plus ancienne : coupure probable, l'appelant vérifie l'effet avant de refaire
_PRET = set()


def _maintenant():
    return datetime.now(timezone.utc)


def _iso(d=None):
    return (d or _maintenant()).isoformat(timespec='seconds')


def ensure_schema(desk):
    cle = (str(desk.c.get('state_dir')) if isinstance(getattr(desk, 'c', None), dict) else '', id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:   # 5.6.119 (R2) : une clé par connexion ouverte (id) : ensemble borné, préparation rejouable refaite une fois
        _PRET.clear()
    _PRET.add(cle)


def cle_valide(cle):
    return bool(CLE.fullmatch(str(cle or '')))


def reserver(desk, compte, route, cle, empreinte):
    """``None`` : première demande, réservée (l'appelant fait l'effet puis ``garder``, ou ``liberer`` en cas d'échec) ;
    ``dict`` : reçu de la même demande déjà faite ; ``{'abandonnee': True}`` : réservation interrompue, effet à vérifier par l'appelant."""
    ensure_schema(desk)
    if not cle_valide(cle):
        raise Stop('cle_idempotence_invalide')
    purger(desk, commit=False)
    compte, route = str(compte or ''), str(route)
    row = desk.db.execute('SELECT empreinte, etat, reponse, cree FROM sauvegarde56118_recus WHERE compte=? AND route=? AND cle=?',
                          (compte, route, cle)).fetchone()
    if row:
        desk.db.commit()
        if row[0] != empreinte:
            raise Stop('cle_idempotence_deja_utilisee')
        if row[1] == 'fait':
            return json.loads(row[2] or '{}')
        try:
            age = _maintenant() - datetime.fromisoformat(row[3])
        except ValueError:
            age = EN_COURS_MAX
        if age < EN_COURS_MAX:
            raise Stop('enregistrement_en_cours')
        desk.db.execute('UPDATE sauvegarde56118_recus SET cree=? WHERE compte=? AND route=? AND cle=?', (_iso(), compte, route, cle))
        desk.db.commit()
        return {'abandonnee': True}
    desk.db.execute("INSERT INTO sauvegarde56118_recus(compte,route,cle,empreinte,etat,reponse,cree) VALUES(?,?,?,?,'en_cours','{}',?)",
                    (compte, route, cle, empreinte, _iso()))
    desk.db.commit()
    return None


def garder(desk, compte, route, cle, reponse):
    """Reçu de l'effet obtenu (identifiants seulement : c'est à l'appelant de n'y mettre aucun contenu)."""
    ensure_schema(desk)
    desk.db.execute("UPDATE sauvegarde56118_recus SET etat='fait', reponse=? WHERE compte=? AND route=? AND cle=?",
                    (json.dumps(reponse, ensure_ascii=False, sort_keys=True), str(compte or ''), str(route), cle))
    desk.db.commit()


def liberer(desk, compte, route, cle):
    """Échec sans effet : la même clé peut être réessayée (seule une réservation « en cours » est retirée)."""
    ensure_schema(desk)
    desk.db.execute("DELETE FROM sauvegarde56118_recus WHERE compte=? AND route=? AND cle=? AND etat='en_cours'", (str(compte or ''), str(route), cle))
    desk.db.commit()


def purger(desk, commit=True):
    ensure_schema(desk)
    n = desk.db.execute('DELETE FROM sauvegarde56118_recus WHERE cree<?', (_iso(_maintenant() - GARDE),)).rowcount
    if commit:
        desk.db.commit()
    return n
