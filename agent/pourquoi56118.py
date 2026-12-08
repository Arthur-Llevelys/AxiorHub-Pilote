"""5.6.118 (lot H, H3) : « Pourquoi cette proposition ? » dans le lecteur commun.

Décision (cahier 5.6.118, lot H, H3, validée par l'avocat le 2026-12-04) : sous l'action principale de l'élément ouvert, une phrase donne la
raison immédiate ; le détail replié montre au plus cinq éléments déterminants, les passages sources ouvrables, la règle retenue, ce qui manque
et la décision attendue. Aucun nouvel écran : le bloc est rendu par le lecteur commun (``v56100-lecteur.js``).

``construire(desk, acteur, item)`` est appelée à chaque ``detail()`` du lecteur ; son résultat n'est jamais mis en cache ni gardé dans un
reçu. Contrat de sortie fermé (``CONTRAT``) :

- ``raison`` : une phrase de la table ``RAISONS``, choisie par le type et l'état de l'élément (jamais un texte libre du modèle) ;
- ``elements`` : au plus cinq ``{libelle, passage}`` ; ``passage`` (ou ``None``) = ``{texte, emplacement, ouvrir}`` où ``ouvrir`` désigne la
  route existante de lecture d'un passage (``m56117/citations/passage``), qui relit les droits à l'ouverture ;
- ``regle`` : consigne ou argument retenu par le cabinet pour ce dossier (``memoire5651``), sinon vide ;
- ``manque`` : libellés des informations indispensables encore absentes (carte H1) et des pièces jointes non lues ;
- ``decision_attendue`` : phrase de la table ``DECISIONS`` ;
- ``refusees`` : nombre de sources retirées de l'explication.

Chaque passage est recontrôlé à chaque appel : droits du dossier d'abord (``acces5697.exiger``, dossiers réservés), puis selon sa forme —
citation ancrée dans l'index (``citations56117.relire`` : pièce écartée, présence, version, passage ; page refusée sur un Word et page qui
n'est pas celle du passage), référence de la mémoire typée (``assertions5689.controler_ref`` : version du dossier, empreinte, page refusée
sur un Word, emplacement réel, passage ; version retirée ou pièce écartée refusées), élément préparé (``artefacts56109.source_visible`` :
même dossier, droit requis). Un passage refusé est retiré et compté, son texte n'est jamais rendu. Une source d'un autre dossier, une page
inventée ou une pièce écartée depuis le rendu précédent disparaissent donc au détail suivant.

Gardes : les clés ``thinking``, ``confidence``, ``score``, ``probabilite``… des données reçues sont ignorées (``_nettoyer``) ; aucun
pourcentage n'entre dans ``raison`` ni dans un libellé, et un passage qui annonce une confiance chiffrée est écarté (``_chiffre_confiance``).
Pas de chaîne de raisonnement du modèle, pas de pourcentage inventé.
"""
from pathlib import PurePosixPath
import re
import sqlite3

from .common import Stop

CONTRAT = ('raison', 'elements', 'regle', 'manque', 'decision_attendue', 'refusees')
ELEMENTS_MAX = 5
PASSAGE_MAX = 320
CLES_INTERDITES = re.compile(r'^(thinking|reasoning|raisonnement|pensee|chain_of_thought|confidence|confiance|score|scores|probabilit[ey]s?|'
                             r'probabilites?|logprobs?|certitude)$', re.I)
POURCENT = re.compile(r'\d\s*(%|pour\s*cent\b)', re.I)
_CONFIANCE = re.compile(r'(confian|probab|certitu|fiabilit|score)[^\d]{0,40}\d{1,3}(?:[.,]\d+)?\s*(%|pour\s*cent)|'
                        r'\d{1,3}(?:[.,]\d+)?\s*(%|pour\s*cent)[^\d]{0,30}(confian|probab|certitu|fiabilit)', re.I)

RAISONS = {
    'proposition': 'Un courriel reçu attend une réponse : ce projet a été préparé à partir du message et du dossier.',
    'imap': 'Ce brouillon attend dans votre messagerie : rien n’est envoyé sans votre décision.',
    'gmail': 'Ce brouillon Gmail répond au message reçu : rien n’est envoyé sans votre décision.',
    'document': 'Une nouvelle version de ce document attend votre relecture.',
    'note_ia': 'De nouvelles écritures sont arrivées : la note compare la pièce reçue au dossier.',
    'manque': 'Des informations indispensables manquent pour cette étape : complétez-les avant de valider.',
    'refusees': 'Certaines sources ne sont plus vérifiables : elles ont été retirées de l’explication.',
    'traite': 'Cet élément a déjà été traité : l’explication reste consultable.',
}
DECISIONS = {
    'proposition': 'Valider, modifier ou écarter ce projet de réponse.',
    'imap': 'Valider, modifier ou écarter ce brouillon.',
    'gmail': 'Valider, modifier ou écarter ce brouillon.',
    'document': 'Valider cette version ou l’écarter.',
    'note_ia': 'Valider la note ou la rejeter avec un motif.',
    'aucune': 'Aucune décision attendue.',
}
LIBELLE_MESSAGE = 'Message reçu'
LIBELLE_VERSION = 'Version %s du document'


# ------------------------------------------------------------------------------------------------ gardes
def _nettoyer(valeur, profondeur=0):
    """Copie des données reçues sans les clés de raisonnement ni de score (jamais lues, jamais rendues)."""
    if profondeur > 6:
        return None
    if isinstance(valeur, dict):
        return {k: _nettoyer(v, profondeur + 1) for k, v in valeur.items() if not CLES_INTERDITES.match(str(k))}
    if isinstance(valeur, (list, tuple)):
        return [_nettoyer(v, profondeur + 1) for v in list(valeur)[:200]]
    return valeur


def _chiffre_confiance(texte):
    return bool(_CONFIANCE.search(str(texte or '')))


def _sans_pourcent(texte):
    return not POURCENT.search(str(texte or ''))


def garde(sortie):
    """Contrat fermé, appliqué en dernier : clés exactes, au plus cinq éléments, aucun pourcentage dans la raison ni les libellés."""
    if not isinstance(sortie, dict):
        return None
    elements = []
    for x in (sortie.get('elements') or [])[:60]:
        if len(elements) >= ELEMENTS_MAX:
            break
        if not isinstance(x, dict) or not _sans_pourcent(x.get('libelle')):
            continue
        p = x.get('passage') if isinstance(x.get('passage'), dict) else None
        if p and _chiffre_confiance(p.get('texte')):
            continue
        elements.append({'libelle': str(x.get('libelle') or '')[:200],
                         'passage': {'texte': str(p.get('texte') or '')[:PASSAGE_MAX], 'emplacement': str(p.get('emplacement') or '')[:80],
                                     'ouvrir': p.get('ouvrir') if isinstance(p.get('ouvrir'), dict) else None} if p else None})
    raison = str(sortie.get('raison') or '')
    if raison not in RAISONS.values() or not _sans_pourcent(raison):
        raison = RAISONS['traite']
    decision = str(sortie.get('decision_attendue') or '')
    if decision not in DECISIONS.values():
        decision = DECISIONS['aucune']
    manque = [str(x)[:200] for x in (sortie.get('manque') or []) if _sans_pourcent(x)][:ELEMENTS_MAX]
    regle = str(sortie.get('regle') or '')[:300]
    return {'raison': raison, 'elements': elements, 'regle': regle if _sans_pourcent(regle) else '', 'manque': manque,
            'decision_attendue': decision, 'refusees': max(0, int(sortie.get('refusees') or 0))}


# ------------------------------------------------------------------------------------------------ contrôles par forme de passage
class _Controle:
    """Droits relus une fois par appel (jamais gardés entre deux appels) ; index ouvert à la demande et refermé."""

    def __init__(self, desk, a, mid):
        self.desk, self.a, self.mid = desk, a, str(mid or '')
        self.index, self._ferme, self._ecartees, self._hidden, self._droits = None, False, None, None, None
        self.lisible = self._dossier_lisible()

    def _dossier_lisible(self):
        if not self.mid:
            return False
        from . import acces5697
        from .recherche5695 import dossiers_masques
        try:
            acces5697.exiger(self.desk, self.a, dossier_id=self.mid)
            return self.mid not in dossiers_masques(self.desk, self.a.compte, self.a.role)
        except (Stop, OSError, ValueError, sqlite3.Error):
            return False

    def ecartees(self):
        if self._ecartees is None:
            from .recherche5695 import pieces_ecartees
            self._ecartees = pieces_ecartees(self.desk, self.mid)
        return self._ecartees

    def hidden(self):
        if self._hidden is None:
            from .membres5650 import hidden_for
            self._hidden = set(hidden_for(self.desk.c['state_dir'], self.a.compte, self.a.role))
        return self._hidden

    def droits(self):
        if self._droits is None:
            from .membres5650 import effective_rights
            try:
                self._droits = effective_rights(self.desk.c['state_dir'], self.a.compte, self.a.role)
            except Stop:
                self._droits = {}
        return self._droits

    def ouvrir_index(self):
        if self.index is None:
            from .citations56117 import _index
            self.index, self._ferme = _index(self.desk)
        return self.index

    def fermer(self):
        if self.index is not None:
            from .citations56117 import _fermer
            _fermer(self.index, self._ferme)
            self.index = None

    # -------------------------------------------------------------------------------------------- formes
    def citation(self, c, libelle=''):
        """Citation ancrée dans la version indexée (document, version, extrait, page facultative). Rend un élément ou ``None``."""
        from . import citations56117 as C
        document = str(c.get('document') or '')
        if not document or not str(c.get('extrait') or '').strip():
            return None
        page = C._entier(c.get('page')) if c.get('page') not in (None, '') else None
        if page is not None and PurePosixPath(document).suffix.lower() != '.pdf':
            return None                               # un Word, un texte ou un courriel n'a pas de page : page inventée refusée
        r = C.relire(self.desk, self.mid, [c], self.a.compte, self.a.role, self.ouvrir_index())[0]
        if r.get('etat') != 'retrouvee' or document in self.ecartees():
            return None
        if page is not None and r.get('page') != page:
            return None                               # la page annoncée n'est pas celle du passage
        emplacement = ('p. %d' % r['page']) if isinstance(r.get('page'), int) else ''
        citation = {k: r.get(k) for k in ('document', 'version', 'page', 'debut', 'fin', 'extrait')}
        return {'libelle': libelle or r.get('nom') or PurePosixPath(document).name,
                'passage': {'texte': str(r.get('extrait') or '')[:PASSAGE_MAX], 'emplacement': emplacement,
                            'ouvrir': {'route': 'm56117/citations/passage', 'd': self.mid, 'c': citation}}}

    def document(self, chemin, libelle=''):
        """Document cité sans extrait : présent dans l'index de CE dossier et non écarté ; rien d'autre n'est montré."""
        from . import citations56117 as C
        chemin = str(chemin or '')
        if not chemin or chemin in self.ecartees():
            return None
        if C.document_indexe(self.ouvrir_index(), self.mid, chemin) is None:
            return None
        return {'libelle': libelle or PurePosixPath(chemin).name, 'passage': None}

    def reference(self, ref, passage='', libelle=''):
        """Référence de la mémoire typée : version de CE dossier, empreinte, emplacement réel ; version retirée ou pièce écartée refusées."""
        from . import assertions5689 as A
        try:
            row, texte = A.controler_ref(self.desk, self.mid, ref, passage)
        except (Stop, sqlite3.Error):
            return None
        if row.get('etat') == 'retiree' or (row.get('path') and row['path'] in self.ecartees()):
            return None
        loc_kind, loc = str(ref.get('locator_kind') or ''), str(ref.get('locator') or '')
        emplacement = ('p. %s' % loc) if loc_kind == 'pdf_page' else (('§ %s' % loc) if loc_kind in ('paragraph', 'bookmark') else '')
        nom = libelle or row.get('piece_titre') or (PurePosixPath(row['path']).name if row.get('path') else '') or 'Saisie de l’avocat'
        ouvrir = None
        if row.get('path') and texte:
            ouvrir = {'route': 'm56117/citations/passage', 'd': self.mid,
                      'c': {'document': row['path'], 'version': row.get('etag') or '', 'extrait': str(texte)[:2000],
                            'page': int(loc) if loc_kind == 'pdf_page' and loc.isdigit() else None}}
        return {'libelle': nom, 'passage': {'texte': str(texte or '')[:PASSAGE_MAX], 'emplacement': emplacement, 'ouvrir': ouvrir}}

    def preparee(self, ident, libelle=''):
        """Élément préparé du registre des livrables : même dossier, visible, droit requis présent."""
        from .artefacts56109 import source_visible
        try:
            if not source_visible(self.desk, self.mid, self.hidden(), self.droits())(ident):
                return None
            row = self.desk.db.execute('SELECT title, version_number FROM prepared_items5689 WHERE id=?', (str(ident),)).fetchone()
        except (Stop, sqlite3.Error):
            return None
        return {'libelle': libelle or (row['title'] if row else str(ident)), 'passage': None}

    def source(self, s):
        """Une source enregistrée, quelle que soit sa forme ; ``None`` si elle ne passe pas le contrôle (ou si sa forme est inconnue)."""
        if not isinstance(s, dict):
            return None
        kind = str(s.get('kind') or s.get('type') or '')
        titre = _titre(s)
        if s.get('id') == 'incoming' or kind in ('email', 'courriel', 'message', 'incoming'):
            return {'libelle': titre or LIBELLE_MESSAGE, 'passage': None}   # le message de l'élément lui-même : droits de l'élément
        if kind == 'email_attachment':
            return {'libelle': titre or 'pièce jointe', 'passage': None}
        if not self.lisible:
            return None
        if isinstance(s.get('citation'), dict):
            return self.citation(s['citation'], titre)
        if isinstance(s.get('ancre'), dict):
            return self.citation(s['ancre'], titre)
        if s.get('document') and s.get('extrait'):
            return self.citation(s, titre)
        if s.get('version_id') and s.get('locator_kind'):
            return self.reference(s, str(s.get('extrait') or s.get('passage') or ''), titre)
        if kind in ('prepared_item', 'livrable', 'artefact') or s.get('artefact_id'):
            return self.preparee(s.get('artefact_id') or s.get('id'), titre)
        if kind == 'document' and s.get('path'):
            if str(s.get('excerpt') or '').strip():
                return self.citation({'document': s['path'], 'version': s.get('etag') or s.get('version') or '', 'extrait': s['excerpt'],
                                      'page': s.get('page')}, titre)
            return self.document(s['path'], titre)
        return None


def _titre(s):
    for k in ('title', 'titre', 'name', 'filename', 'nom'):
        if str(s.get(k) or '').strip():
            return str(s[k]).strip()[:200]
    chemin = str(s.get('path') or s.get('document') or '').strip().rstrip('/')
    return PurePosixPath(chemin).name if chemin else ''


def verifier_sources(desk, acteur, mid, sources):
    """Sources enregistrées recontrôlées une à une : (éléments acceptés dans l'ordre, nombre de refusées). Sert au bloc « Pourquoi » et à
    l'onglet Sources du lecteur (même contrôle, mêmes refus)."""
    from .acces5697 import acteur_de
    a = acteur_de(acteur)
    sources = _nettoyer([s for s in (sources or []) if isinstance(s, dict)][:60])
    ctl = _Controle(desk, a, mid)
    acceptes, refusees = [], 0
    try:
        for s in sources:
            try:
                x = ctl.source(s)
            except (Stop, sqlite3.Error, OSError, ValueError, KeyError, TypeError):
                x = None
            if x is None:
                refusees += 1
            else:
                acceptes.append((s, x))
    finally:
        ctl.fermer()
    return acceptes, refusees


def passage_verifie(desk, acteur, mid, ref):
    """Une référence de la mémoire typée relue (droits du dossier, version, emplacement, passage) : l'élément, ou ``None`` si refusée."""
    from .acces5697 import acteur_de
    ctl = _Controle(desk, acteur_de(acteur), mid)
    try:
        if not ctl.lisible or not isinstance(ref, dict):
            return None
        return ctl.reference(_nettoyer(ref), str(ref.get('extrait') or ''))
    except (Stop, sqlite3.Error, KeyError, TypeError, ValueError):
        return None
    finally:
        ctl.fermer()


def _regle(desk, mid):
    """Consigne ou argument retenu par le cabinet pour ce dossier (texte saisi par l'avocat, jamais par le modèle)."""
    if not mid:
        return ''
    from . import memoire5651
    try:
        for d in memoire5651.decisions(desk, mid):
            if d['kind'] in ('consigne', 'argument_retenu', 'choix'):
                return '%s : %s' % (memoire5651.DECISION_KINDS[d['kind']], str(d['text'])[:240])
    except (Stop, sqlite3.Error, KeyError):
        return ''
    return ''


def construire(desk, acteur, item):
    """Bloc « Pourquoi cette proposition ? » d'un élément du lecteur. ``item`` : ``type``, ``etat``, ``dossier``, ``actions``, et selon le
    type ``sources`` (sources enregistrées), ``passages`` (références de la mémoire typée), ``preparees`` (éléments préparés),
    ``version`` (numéro de version d'un document), ``pieces_non_lues``, ``manque`` (libellés de la carte H1). Jamais mis en cache."""
    from .acces5697 import acteur_de
    a = acteur_de(acteur)
    item = _nettoyer(item if isinstance(item, dict) else {})
    type_ = str(item.get('type') or '')
    mid = str(item.get('dossier') or '')
    elements, refusees = [], 0
    if item.get('version'):
        elements.append({'libelle': LIBELLE_VERSION % item['version'], 'passage': None})
    acceptes, n = verifier_sources(desk, a, mid, item.get('sources'))
    elements += [x for _s, x in acceptes]
    refusees += n
    ctl = _Controle(desk, a, mid)
    try:
        for p in (item.get('passages') or [])[:40]:
            x = None
            if ctl.lisible and isinstance(p, dict):
                try:
                    x = ctl.reference(p, str(p.get('extrait') or ''), str(p.get('libelle') or ''))
                except (Stop, sqlite3.Error, KeyError, TypeError, ValueError):
                    x = None
            if x is None:
                refusees += 1
            else:
                elements.append(x)
        for ident in (item.get('preparees') or [])[:40]:
            x = ctl.preparee(ident) if ctl.lisible else None
            if x is None:
                refusees += 1
            else:
                elements.append(x)
    finally:
        ctl.fermer()
    vus, uniques = set(), []
    for x in elements:   # un même passage cité deux fois n'occupe qu'une place
        cle = (x['libelle'], (x['passage'] or {}).get('texte', ''))
        if cle not in vus:
            vus.add(cle)
            uniques.append(x)
    manque = [str(x) for x in (item.get('manque') or []) if str(x).strip()]
    manque += ['Pièce jointe non lue : %s' % str(p) for p in (item.get('pieces_non_lues') or []) if str(p).strip()]
    etat = str(item.get('etat') or '')
    actions = item.get('actions') or []
    if etat not in ('a_relire', 'retenu'):
        raison = RAISONS['traite']
    elif item.get('manque'):
        raison = RAISONS['manque']
    elif refusees:
        raison = RAISONS['refusees']
    else:
        raison = RAISONS.get(type_, RAISONS['traite'])
    decision = DECISIONS.get(type_, DECISIONS['aucune']) if etat == 'a_relire' and actions else DECISIONS['aucune']
    return garde({'raison': raison, 'elements': uniques, 'regle': _regle(desk, mid) if ctl.lisible else '', 'manque': manque,
                  'decision_attendue': decision, 'refusees': refusees})


def pour_lecteur(desk, acteur, item, etape='', mission=''):
    """Les deux blocs du lecteur commun pour un élément : (carte « Informations à compléter », « Pourquoi cette proposition ? »).
    Une panne d'un bloc n'empêche jamais l'ouverture de l'élément : le bloc est alors absent (``None``)."""
    from . import completer56118
    carte = None
    mid = str(item.get('dossier') or '')
    if mid:
        try:
            carte = completer56118.carte(desk, acteur, mid, etape or completer56118.etape_de(item.get('type'), item.get('nature', '')), mission)
        except (Stop, sqlite3.Error, OSError, ValueError, KeyError, TypeError):
            carte = None
    manque = []
    if carte:
        manque = [c['libelle'] for c in carte['champs'] + carte['autres'] if c['niveau'] == 'indispensable'][:ELEMENTS_MAX]
    try:
        pourquoi = construire(desk, acteur, {**item, 'manque': manque})
    except (Stop, sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        pourquoi = None
    if pourquoi and mission:   # 5.6.119 (lot E3) : compétence, source ou IA imposée par l'utilisateur (roue crantée), dite en premier
        try:
            from .forcages56119 import elements_pourquoi
            pourquoi['elements'] = (elements_pourquoi(desk, mission) + pourquoi['elements'])[:ELEMENTS_MAX]
        except (Stop, sqlite3.Error, ValueError, KeyError, TypeError):
            pass
    return carte, pourquoi
