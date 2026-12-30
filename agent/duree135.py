"""5.6.135 : temps restant estimé d'un travail de l'IA.

L'estimation vient des durées réellement observées sur ce poste, pour le même travail et la même IA (médiane des derniers), étape par étape ; à défaut, de la durée prévue pour
cette IA, dite « première estimation » ; à défaut encore, rien n'est annoncé et seul le temps passé s'affiche. Un travail plus long que d'habitude est dit tel : jamais de fausse fin.
Seules des durées sont gardées : ni question, ni dossier, ni nom."""
import json
import os
import re
import statistics
import threading
import time
from pathlib import Path

DOSSIER, GARDEES, PERIME = 'duree135', 12, 2 * 86400
ETAPES = (('lecture', 'lecture des pièces et des textes'), ('pieges', 'recherche des pièges'), ('redaction', 'rédaction'), ('controle', 'contrôles'))
_RANG = {nom: i for i, (nom, _) in enumerate(ETAPES)}
_DE_FOND = ('travail133', 'equipe134')
_local = threading.local()


def _chemin(state_dir, nom):
    return Path(state_dir) / DOSSIER / ('%s.json' % nom)


def _lire(chemin):
    try:
        d = json.loads(chemin.read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _poser(chemin, objet):
    """Une écriture impossible (disque, fichier lu au même instant) ne gêne jamais le travail."""
    try:
        chemin.parent.mkdir(mode=0o700, exist_ok=True)
        tmp = chemin.with_name('%s.%d.%d.tmp' % (chemin.stem, os.getpid(), threading.get_ident()))
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
            json.dump(objet, f, ensure_ascii=False)
        os.replace(tmp, chemin)
    except OSError:
        pass


class compter:
    """``with compter(state_dir, numéro du travail, clé)`` : la durée n'est retenue que si le travail aboutit."""

    def __init__(self, state_dir, travail, cle, horloge=time.time):
        self.state_dir, self.chemin, self.horloge = state_dir, _chemin(state_dir, 'travail-%d' % int(travail)), horloge
        self.d = {'cle': str(cle), 'debut': horloge(), 'prevu': None, 'etape': '', 'depuis': 0, 'faites': {}}
        self.mesurer = True

    def __enter__(self):
        self.avant, _local.compte = getattr(_local, 'compte', None), self
        try:
            for f in self.chemin.parent.glob('travail-*'):
                if time.time() - f.stat().st_mtime > PERIME:
                    f.unlink()
        except OSError:
            pass
        _poser(self.chemin, self.d)
        return self

    def etape(self, nom):
        if nom not in _RANG or self.d['etape'] and _RANG[nom] <= _RANG[self.d['etape']]:      # une reprise revient en arrière : l'étape annoncée, elle, ne recule pas
            return
        self._clore()
        self.d.update(etape=nom, depuis=self.horloge())
        _poser(self.chemin, self.d)

    def _clore(self):
        if self.d['etape']:
            self.d['faites'][self.d['etape']] = round(self.horloge() - self.d['depuis'], 1)

    def __exit__(self, genre, *_):
        _local.compte = self.avant
        total = self.horloge() - self.d['debut']
        if genre is None and self.mesurer and total >= 1:
            self._clore()
            h = _chemin(self.state_dir, 'historique')
            tout = _lire(h)
            anciennes = tout.get(self.d['cle'])
            tout[self.d['cle']] = ((anciennes if isinstance(anciennes, list) else []) + [{'total': round(total, 1), 'etapes': self.d['faites']}])[-GARDEES:]
            _poser(h, tout)
        try:
            self.chemin.unlink(missing_ok=True)
        except OSError:
            pass


def etape(nom):
    c = getattr(_local, 'compte', None)
    if c:
        c.etape(nom)


def preciser(cle='', prevu=None):
    """L'IA et la méthode, connues une fois le travail ouvert ; ``prevu`` : secondes annoncées tant que rien n'a été mesuré ici."""
    c = getattr(_local, 'compte', None)
    if c:
        c.d.update(cle=str(cle) or c.d['cle'], prevu=prevu)
        _poser(c.chemin, c.d)


def sans_mesure():
    """Réponse faite sans l'IA (mise en file, phrase toute prête) : sa durée fausserait celle des vraies réponses."""
    c = getattr(_local, 'compte', None)
    if c:
        c.mesurer = False


def cle_travail(desk, row, args):
    """Même sorte de travail, même IA : la clé ne contient rien du dossier."""
    ia = desk.c.get('ollama') if isinstance(desk.c.get('ollama'), dict) else {}
    sorte = re.sub(r'[^\w.-]', '', str(args.get('kind') or args.get('intent') or ''))[:30]
    return '|'.join((str(row['kind']), sorte, str(ia.get('model') or '')))


def _mediane(valeurs):
    v = [float(x) for x in valeurs if isinstance(x, (int, float)) and x >= 0]
    return statistics.median(v) if v else None


def estimer(cours, passees, maintenant):
    """{'passe', 'reste' ou None, 'depasse', 'mesure', 'etape', 'rang', 'sur'} en secondes."""
    passe, nom = max(0, maintenant - cours['debut']), cours.get('etape') or ''
    passees = [x for x in passees if isinstance(x, dict)]
    total = _mediane(x.get('total') for x in passees)
    reste = None if total is None else total - passe
    if nom and total is not None:      # l'étape en cours, puis les suivantes : plus juste que la durée entière quand la lecture a été plus longue que d'habitude
        par_etape = {n: _mediane((x.get('etapes') or {}).get(n) for x in passees) for n, _ in ETAPES}
        if par_etape[nom] is not None:
            reste = max(0, par_etape[nom] - max(0, maintenant - cours['depuis'])) + sum(par_etape[n] or 0 for n, _ in ETAPES[_RANG[nom] + 1:])
    if reste is None and cours.get('prevu'):
        reste = float(cours['prevu']) - passe
    return {'etat': 'en_cours', 'passe': round(passe), 'reste': None if reste is None else max(0, round(reste)), 'depasse': reste is not None and reste <= 0, 'mesure': total is not None,
            'etape': ETAPES[_RANG[nom]][1] if nom else '', 'rang': _RANG[nom] + 1 if nom else 0, 'sur': len(ETAPES)}


def du_travail(desk, travail, statut):
    """Pour l'écran ; None quand rien n'est en cours. Les droits sont ceux de la carte ou de la discussion qui l'affiche."""
    if statut == 'pending':
        return {'etat': 'attente'}
    cours = _lire(_chemin(desk.c['state_dir'], 'travail-%d' % int(travail))) if statut == 'running' else {}
    if not isinstance(cours.get('debut'), (int, float)):
        return None
    passees = _lire(_chemin(desk.c['state_dir'], 'historique')).get(cours.get('cle'))
    return estimer(cours, passees if isinstance(passees, list) else [], time.time())


def du_fil(desk, fil):
    """Le travail de fond demandé dans cette discussion, tant qu'il n'est pas rendu."""
    r = desk.db.execute("SELECT id,status FROM jobs WHERE status IN ('pending','running') AND kind IN (?,?) AND json_valid(args) AND json_extract(args,'$.fil133')=? ORDER BY id DESC LIMIT 1",
                        (*_DE_FOND, str(fil))).fetchone() if fil else None
    return du_travail(desk, r['id'], r['status']) if r else None
