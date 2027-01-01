"""5.6.135 : la recherche par le sens sur TOUT un code, et plus seulement sur les articles que les mots ont trouvés.

« Prescription de l'action de la banque » et « formées dans les deux ans à peine de forclusion » n'ont aucun mot commun : par les mots, l'article n'était jamais proposé, donc jamais lu.
Une empreinte par article en vigueur, calculée une fois sur ce poste avec le modèle de recherche déjà installé, en arrière-plan et par petits lots. Rien ne sort. Sans empreintes : les mots, comme avant."""
import array
import math
import sqlite3
import time

from . import droit135 as D, legi56126 as L

CODES = ('Code civil', 'Code de procédure civile', 'Code du travail', 'Code de commerce', 'Code de la consommation', "Code de l'organisation judiciaire", "Code des procédures civiles d'exécution",
         'Code de la propriété intellectuelle', 'Code pénal', 'Code de procédure pénale', 'Code monétaire et financier', 'Code général des impôts', 'Livre des procédures fiscales',
         # 2027-01-01 : sur quarante dossiers, 38 articles nécessaires étaient dans un texte jamais ouvert
         'Code de la commande publique', 'Code de justice administrative', 'Code des assurances', "Code de la construction et de l'habitation", 'Code de la route', "Code de l'urbanisme", 'Code du tourisme',
         "Code de l'artisanat", "Code des relations entre le public et l'administration", "Code de l'entrée et du séjour des étrangers et du droit d'asile", 'Code de la sécurité sociale')
LOT, PART_PRETE, TRAVAIL, VU = 24, .97, 'sens135_codes', 'sens135_vu'       # articles par appel ; part du code qui doit être prête : en dessous, un article absent serait oublié sans que rien le dise
PREFERENCE = .03                       # mesuré sur vingt dossiers : 103 articles utiles proposés sur 200, contre 89 en restant dans le code nommé et 79 par les mots
_somme = getattr(math, 'sumprod', None) or (lambda a, b: sum(x * y for x, y in zip(a, b)))


def textes(db):
    """[(identifiant, nom)] : les codes, puis les lois et décrets que tout le monde applique (logement, sous-traitance, copropriété, données personnelles…). Sans eux, « dépôt de garantie d'un
    logement meublé » ramenait le Code civil : la loi de 1989 n'était jamais proposée, et la règle du logement vide était écrite à sa place."""
    out = [(L.texte_de(db, c), c) for c in CODES[:13]]
    out += [(r[0], r[1]) for n in sorted(D.GENERAUX) for r in db.execute("SELECT id, court FROM textes WHERE num=?", (n,)).fetchall()]
    return [(i, c) for i, c in out + [(L.texte_de(db, c), c) for c in CODES[13:]] if i]


def passage(code, num, plan, texte):
    """Le texte dont l'empreinte est prise : le même que dans ``droit135.chercher``, pour partager le même cache."""
    return '%s, article %s. %s\n%s' % (code, num, plan[-300:], texte[:1500])


def _ouvrir(config):
    db = sqlite3.connect(str(L.dossier(config) / 'sens.sqlite3'), timeout=5)
    db.execute('CREATE TABLE IF NOT EXISTS sens(id TEXT NOT NULL, modele TEXT NOT NULL, v BLOB NOT NULL, PRIMARY KEY(id, modele))')
    return db


def vecteur(modele, question):
    return D._unite(modele.embed([(D.CONSIGNE_SENS if 'qwen3-embedding' in modele.model.lower() else '') + str(question)[:2000]])[0])


class Index:
    """Empreintes des articles en vigueur ce jour, chargées une fois par dossier. ``prets`` : les codes dont presque tous les articles ont la leur ; les autres se cherchent par les mots."""

    def __init__(self, config, db, modele, jour):
        self.db, self.modele, self.prets, self.ids, self.textes, blocs = db, modele, set(), [], [], []
        sens = _ouvrir(config)
        try:
            for ident, _ in textes(db):
                ids = [r[0] for r in db.execute("SELECT id FROM articles WHERE legitext=? AND debut<=? AND fin>? AND texte<>''", (ident, jour, jour))]
                connus = []
                for i in range(0, len(ids), 500):
                    lot = ids[i:i + 500]
                    connus += sens.execute('SELECT id, v FROM sens WHERE modele=? AND id IN (%s)' % ','.join('?' * len(lot)), (modele.model, *lot)).fetchall()
                if ids and len(connus) >= PART_PRETE * len(ids):
                    self.prets.add(ident)
                    self.ids += [i for i, _ in connus]
                    self.textes += [ident] * len(connus)
                    blocs += [v for _, v in connus]
        finally:
            sens.close()
        try:
            import numpy
            self.v = numpy.frombuffer(b''.join(blocs), numpy.int8).reshape(len(blocs), -1).astype(numpy.float32) if blocs else None
        except (ImportError, ValueError):
            self.v = [array.array('b', v) for v in blocs]

    def proches(self, question, legitext='', limite=12):
        """[article rendu], le plus proche d'abord, dans tous les codes prêts : l'IA se trompe parfois de code (« délais de grâce » n'est pas au Code de procédure civile). Le code nommé a un léger avantage."""
        if not self.ids:
            return []
        q = vecteur(self.modele, question)
        if hasattr(self.v, 'dot'):
            import numpy
            notes = (self.v.dot(numpy.array(q, numpy.float32)) / 127).tolist()
        else:
            notes = [_somme(q, v) / 127 if len(v) == len(q) else 0. for v in self.v]
        rangs = sorted(range(len(notes)), key=lambda k: -(notes[k] + PREFERENCE * (self.textes[k] == legitext)))[:limite]
        return [L._rendre(self.db, self.db.execute('SELECT * FROM articles WHERE id=?', (self.ids[k],)).fetchone()) for k in rangs]


def reunir(par_mots, par_sens, limite):
    """Les deux classements en un : un article bien placé dans l'un des deux est gardé, bien placé dans les deux il passe devant."""
    notes, articles = {}, {}
    for liste in (par_mots, par_sens or ()):
        for rang, a in enumerate(liste):
            cle = (a['legitext'], a['num'])
            articles.setdefault(cle, a)
            notes[cle] = notes.get(cle, 0.) + 1 / (10 + rang)
    return [articles[k] for k in sorted(notes, key=lambda k: -notes[k])[:limite]]


def manquantes(config, modele_nom, jour):
    """[(id, texte)] à calculer, code après code dans l'ordre de ``CODES``."""
    if not L.etat(config)['cherchable']:
        return []
    db, sens, out = L.ouvrir(config), _ouvrir(config), []
    try:
        faits = {r[0] for r in sens.execute('SELECT id FROM sens WHERE modele=?', (modele_nom,))}
        for ident, code in textes(db):
            for r in db.execute("SELECT a.id, a.num, a.texte, f.plan FROM articles a JOIN fiches f ON f.id=a.id WHERE a.legitext=? AND a.debut<=? AND a.fin>? AND a.texte<>''", (ident, jour, jour)):
                if r['id'] not in faits:
                    out.append((r['id'], passage(code, r['num'], r['plan'], r['texte'])))
        return out
    finally:
        db.close()
        sens.close()


def calculer(desk, modele=None, minutes=20, arret=None):
    """Travail d'arrière-plan : ce qui manque, par petits lots gardés au fur et à mesure. S'arrête au bout de ``minutes`` : le passage suivant reprend où il en était."""
    modele = modele or D.Sens(desk.c)._modele()
    if modele is None:
        return {'calculees': 0, 'reste': 0, 'modele': ''}
    from .fiabilite135 import _aujourdhui
    a_faire, fin, n = manquantes(desk.c, modele.model, _aujourdhui()), time.monotonic() + minutes * 60, 0
    sens = _ouvrir(desk.c)
    try:
        for i in range(0, len(a_faire), LOT):
            if time.monotonic() >= fin:
                break
            if arret:
                arret()
            lot = a_faire[i:i + LOT]
            for (ident, _), v in zip(lot, modele.embed([t for _, t in lot])):
                sens.execute('INSERT OR REPLACE INTO sens VALUES(?,?,?)', (ident, modele.model, array.array('b', [max(-127, min(127, round(127 * x))) for x in D._unite(v)]).tobytes()))
            sens.commit()
            n += len(lot)
    finally:
        sens.close()
    return {'calculees': n, 'reste': len(a_faire) - n, 'modele': modele.model}


def job(desk, args=None):
    from . import pause5629
    return calculer(desk, arret=lambda: pause5629.checkpoint(desk))


def tick(desk, maintenant=None):
    """Une fois par heure au plus, quand la file est vide : prépare ce qui manque. Rien sans les codes officiels."""
    from datetime import datetime, timedelta, timezone
    maintenant = maintenant or datetime.now(timezone.utc)
    if str(desk.settings(VU, '') or '') > (maintenant - timedelta(hours=1)).isoformat() or not L.etat(desk.c)['cherchable']:
        return False
    if desk.db.execute("SELECT 1 FROM jobs WHERE status IN ('pending','running') LIMIT 1").fetchone():
        return False
    desk.setting(VU, maintenant.isoformat())
    from .fiabilite135 import _aujourdhui
    try:
        modele = D.Sens(desk.c)._modele()
    except Exception:   # noqa: BLE001 — pas de modèle de recherche : les mots suffisent
        modele = None
    if modele is None or not manquantes(desk.c, modele.model, _aujourdhui()):
        return False
    desk.enqueue(TRAVAIL, {}, priority=9, origin='auto')
    return True
