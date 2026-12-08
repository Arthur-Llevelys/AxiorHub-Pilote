"""5.6.119 (R2) : mémoire de chaque service du serveur, affichée dans Paramètres › Confort et maintenance › Charge du serveur.

Constat (serveur d'un cabinet, 5.6.116) : après quatre jours, l'interface ``axiorhub-mail-ui`` avait dépassé son seuil de freinage
(``MemoryHigh=450M``), l'échange était plein, les pages mettaient 30 à 38 s et la connexion échouait (« database is locked ») ;
``axiorhub-mail-watch`` était à 510 Mo pour un plafond de 512 Mo. Personne ne le voyait avant la panne.

Décision :
- la page « Charge du serveur » montre, pour chaque service présent, la mémoire utilisée, le plafond et la part du plafond ;
- **plafond retenu** : le seuil de freinage ``MemoryHigh`` s'il est fixé (au-delà, systemd ralentit le service et l'envoie dans l'échange :
  c'est là que les lenteurs commencent), sinon ``MemoryMax`` (au-delà, le service est arrêté) ;
- **alerte à 80 %** de ce plafond (``SEUIL``) : bandeau en tête de la section, avec la marche à suivre pour l'administrateur ;
  ``signaler`` inscrit aussi l'alerte dans le fil d'activité (une fois par service et par jour) pour qui l'appelle (surveillance).

Garanties : lecture seule de fichiers du noyau (cgroup v2 : ``memory.current``, ``memory.high``, ``memory.max``, ``memory.swap.current``,
``memory.swap.max`` sous ``/sys/fs/cgroup/system.slice/<unité>``), aucun appel réseau, aucune commande lancée, aucun contenu de dossier.
Les unités durcies (``ProtectControlGroups=true``) gardent ces fichiers lisibles.

Limites : hors systemd (poste Windows, conteneur Docker, système sans cgroup v2), la mesure par service est indisponible et la page le dit
(jamais un faux zéro) ; sous Linux, la mémoire du processus de l'interface est alors donnée seule, sans plafond. ``memory.current`` compte
aussi le cache de fichiers du service, que le noyau reprend en priorité : c'est la valeur que systemd compare aux plafonds.
"""
from datetime import datetime, timezone
from pathlib import Path
import re

SERVICES = (('axiorhub-mail-ui', 'Interface du cabinet'),
            ('axiorhub-mail-watch', 'Surveillance (courriels, agenda, documents)'),
            ('axiorhub-mail-desk-worker', 'Travailleur des tâches de fond'),
            ('axiorhub-mail-agent', 'Relève périodique des courriels'))
SEUIL = 0.80
RACINE = Path('/sys/fs/cgroup')
PROC_CGROUP = Path('/proc/self/cgroup')
PROC_STATUS = Path('/proc/self/status')

MESSAGES = {
    'memoire_indisponible': 'Mémoire par service non mesurée sur ce système (poste, conteneur ou système sans cgroup v2) : aucun chiffre n’est affiché plutôt qu’un faux zéro.',
    'memoire_alerte': '%(service)s utilise %(part)s %% de son plafond (%(actuel)s sur %(plafond)s).',
    'memoire_conseil_admin': 'Au-delà du plafond, le service ralentit puis s’arrête. Redémarrez-le en dehors des heures de travail '
                             '(sudo systemctl restart %(unite)s) : les travaux en cours reprennent ensuite. Si l’alerte revient vite, '
                             'signalez-la avec le relevé de cette page.',
    'memoire_conseil': 'Prévenez l’administrateur du cabinet : il peut redémarrer le service.',
}


def _entier(texte):
    """Valeur d'un fichier cgroup : nombre d'octets, ou None (« max » = sans plafond, fichier absent ou illisible)."""
    texte = str(texte or '').strip()
    return int(texte) if texte.isdigit() else None


def _lire(chemin):
    try:
        return _entier(Path(chemin).read_text(encoding='ascii', errors='replace'))
    except OSError:
        return None


def _tranche(racine, proc):
    """Répertoire qui contient les groupes des unités : celui du processus courant (``0::/system.slice/…``), sinon ``system.slice``."""
    try:
        for ligne in Path(proc).read_text(encoding='utf-8', errors='replace').splitlines():
            if ligne.startswith('0::/'):
                propre = Path(racine) / ligne[4:].strip()
                if re.search(r'\.service$', propre.name) and propre.parent.is_dir():
                    return propre.parent
    except OSError:
        pass
    defaut = Path(racine) / 'system.slice'
    return defaut if defaut.is_dir() else None


def _unites(tranche, nom):
    """Unité simple et instances d'un modèle (``axiorhub-mail-desk-worker@1.service``…), dans cet ordre, présentes seulement."""
    out = []
    simple = tranche / (nom + '.service')
    if simple.is_dir():
        out.append((nom, simple))
    try:
        out += sorted(((p.name[:-len('.service')], p) for p in tranche.glob(nom + '@*.service') if p.is_dir()), key=lambda x: x[0])
    except OSError:
        pass
    return out


def releve(racine=None, proc=None):
    """Mémoire des services AxiorHub présents : {'disponible', 'services': [...], 'processus': octets|None}. Lecture seule."""
    tranche = _tranche(racine or RACINE, proc or PROC_CGROUP)
    services = []
    if tranche is not None:
        for nom, libelle in SERVICES:
            for unite, dossier in _unites(tranche, nom):
                actuel = _lire(dossier / 'memory.current')
                if actuel is None:
                    continue
                haut, maxi = _lire(dossier / 'memory.high'), _lire(dossier / 'memory.max')
                plafond, genre = (haut, 'MemoryHigh') if haut else ((maxi, 'MemoryMax') if maxi else (None, ''))
                part = (actuel / plafond) if plafond else None
                services.append({'unite': unite, 'libelle': libelle + ('' if unite == nom else ' (%s)' % unite.split('@', 1)[1]),
                                 'actuel': actuel, 'haut': haut, 'max': maxi, 'plafond': plafond, 'plafond_genre': genre,
                                 'echange': _lire(dossier / 'memory.swap.current'), 'echange_max': _lire(dossier / 'memory.swap.max'),
                                 'part': part, 'alerte': part is not None and part >= SEUIL})
    return {'disponible': bool(services), 'services': services, 'processus': None if services else processus(), 'seuil': SEUIL}


def processus(status=None):
    """Mémoire résidente du processus courant (Linux, ``VmRSS``), ou None."""
    try:
        for ligne in Path(status or PROC_STATUS).read_text(encoding='utf-8', errors='replace').splitlines():
            if ligne.startswith('VmRSS:'):
                valeur = ligne.split()[1:3]
                return int(valeur[0]) * 1024 if valeur and valeur[0].isdigit() else None
    except OSError:
        pass
    return None


def taille(octets):
    """« 365 Mo », « 1,5 Go » (unités binaires, comme systemd)."""
    if octets is None:
        return '—'
    mo = octets / (1024 * 1024)
    if mo < 1024:
        return '%d Mo' % round(mo)
    return ('%.1f Go' % (mo / 1024)).replace('.', ',').replace(',0 Go', ' Go')


def pourcentage(part):
    return '—' if part is None else '%d' % round(part * 100)


def alertes(donnees, administrateur=False):
    """Phrases d'alerte (service à 80 % ou plus de son plafond) : constat, puis marche à suivre selon le rôle."""
    out = []
    for s in (donnees or {}).get('services') or []:
        if not s.get('alerte'):
            continue
        valeurs = {'service': s['libelle'], 'part': pourcentage(s['part']), 'actuel': taille(s['actuel']), 'plafond': taille(s['plafond']),
                   'unite': s['unite']}
        conseil = MESSAGES['memoire_conseil_admin' if administrateur else 'memoire_conseil'] % valeurs
        out.append({'unite': s['unite'], 'constat': MESSAGES['memoire_alerte'] % valeurs, 'conseil': conseil})
    return out


def signaler(desk, donnees=None, maintenant=None):
    """Alerte inscrite au fil d'activité (une fois par service et par jour, clé de déduplication). Rend le nombre d'alertes vues.
    À appeler depuis la surveillance (aucune écriture pendant l'affichage d'une page)."""
    from .live430 import emit
    donnees = releve() if donnees is None else donnees
    jour = (maintenant or datetime.now(timezone.utc)).strftime('%Y-%m-%d')
    vues = alertes(donnees, administrateur=True)
    for a in vues:
        emit(desk, 'blocked', 'Mémoire du serveur : ' + a['constat'] + ' ' + a['conseil'], dedupe='memoire56119-%s-%s' % (a['unite'], jour))
    return len(vues)
