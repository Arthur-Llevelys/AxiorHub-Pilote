"""5.6.117 (lot F, F1 à F3, F5, F6) : explorateur de fichiers commun à la vue « Par répertoire » d'un dossier et à la page « Explorateur de
fichiers » (``/fichiers``), au-dessus des services de ``fichiers56103`` (sources, droits, dossiers réservés, idempotence, journal).

Décision : UN composant (``static/v56117-explorateur.js``) et UNE famille de routes (``/api440/m56103/fichiers/x117/…``, aiguillées par
``fichiers_web56103``). Dans un dossier, la racine affichée est le répertoire du dossier ; sur la page, c'est le répertoire des dossiers du
cabinet (racines Nextcloud réglées par l'administrateur, ou dossiers choisis sur le disque d'un poste). Les actions, les droits et les
garanties sont donc les mêmes partout ; la racine ne restreint que l'affichage, le serveur refait tous les contrôles à chaque appel.

Ce module ajoute ce qui manquait à la page « Fichiers » de la 5.6.103 :
- coller (presse-papiers de séance tenu par le navigateur : copier ou couper, d'un dossier client à un autre) avec un nom libre « (2) »,
  jamais d'écrasement ; renommer un élément ; nouveau dossier, document Word vide (modèle approuvé du cabinet s'il y en a un), fichier texte ;
- mise à la corbeille de plusieurs éléments (corbeille de Nextcloud, « Corbeille AxiorHub » d'un autre serveur WebDAV, ``.axiorhub-corbeille``
  d'un dossier local) ;
- annuler (Ctrl+Z) les dernières opérations de la personne : déplacement inverse, élément créé remis à la corbeille, élément supprimé
  restauré ; refusé, avec l'explication, si l'élément a changé depuis (ETag) ;
- convertir en PDF (Word, ODT, RTF, DOC, tableurs) ou en Word depuis un PDF (LibreOffice ; PDF scanné : reconnaissance de caractères
  d'abord), résultat écrit À CÔTÉ par création exclusive, l'original n'est jamais remplacé ; un document tiré d'un PDF porte « à relire » ;
- lien de partage Nextcloud en lecture : date d'expiration obligatoire (14 jours par défaut, 90 au plus), mot de passe facultatif, liste des
  liens du fichier et « Retirer le lien » relu ensuite ; politique des données relue avant chaque lien (correspondance confidentielle refusée) ;
- corbeille : liste (nom, emplacement d'origine, date, auteur quand il est connu, taille), restauration (dossier d'origine recréé, nom pris
  → « (restauré) », jamais d'écrasement), suppression définitive.

SUPPRESSION DÉFINITIVE — garanties (décision de l'avocat du 2026-12-04) :
- deux validations de l'utilisateur : ``preparer_suppression`` rend la liste des éléments et un jeton à usage unique valable deux minutes ;
  ``supprimer_definitivement`` exige ce jeton ET le mot « SUPPRIMER » tapé par l'utilisateur ; tout le reste est refusé ;
- administrateur seul par défaut ; l'administrateur peut ouvrir ce droit aux avocats (Paramètres › Données et conservation) ; les autres
  rôles ne voient pas le bouton et sont refusés par le serveur ;
- jamais par l'IA : ces deux fonctions ne sont appelées que par la route web (session du navigateur, origine et jeton CSRF contrôlés,
  ``interactif=True``) ; aucun outil de l'assistant, aucun agent, aucune tâche programmée ni aucune règle ne les référence ; AxiorHub ne
  vide jamais une corbeille de lui-même ;
- journal : qui, quand, le nom, la taille et l'empreinte SHA-256 (fichier lu juste avant, borné) ; le contenu n'est pas gardé.

Limites : la corbeille d'un stockage cloud (``cloud5688``) n'est pas lue d'ici (sa propre interface) ; le réglage de conservation de la
corbeille de Nextcloud n'est pas lisible par son interface de programmation : il est rappelé, jamais modifié ; la mise en page d'une
conversion PDF → Word n'est qu'approchée. Aucun modèle d'IA n'est appelé par ce module.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import subprocess
import tempfile
import urllib.parse as U

from .common import Stop, clean_path, under
from . import fichiers56103 as F

SERVICE = 'explorateur56117'
REGLAGE_AVOCATS = SERVICE + ':suppression_definitive_avocats'
MOT_CONFIRMATION = 'SUPPRIMER'
CONFIRMATION_SECONDES = 120
ANNULATION_HEURES = 12            # « dernières opérations de la séance » : au-delà, l'annulation n'est plus proposée
ANNULATIONS_GARDEES = 30
LIEN_JOURS_DEFAUT, LIEN_JOURS_MAX = 14, 90
CONVERSION_MAX = 50_000_000
OCR_PAGES_MAX = 40
CORBEILLE_WEBDAV = 'Corbeille AxiorHub'
CORBEILLE_LOCALE = F.CORBEILLE_LOCALE
CORBEILLE_DOSSIERS_MAX = 400      # dossiers parcourus pour trouver les corbeilles d'un serveur WebDAV ou d'un disque local
CORBEILLE_ENTREES_MAX = 2000
VERS_PDF = ('.docx', '.doc', '.odt', '.rtf', '.xlsx', '.xls', '.ods', '.pptx', '.ppt', '.odp', '.txt')
NOUVEAUX = {'dossier': 'Nouveau dossier', 'docx': 'Nouveau document.docx', 'txt': 'Nouveau texte.txt'}
RE_POSTE = re.compile(r'^(.+)\.(\d{8}T\d{6})\.(\d{6})Z\.([0-9a-f]{8})$')        # « nom.20261204T101010.123456Z.ab12cd34 »
RE_WEBDAV = re.compile(r'^(\d{8}T\d{6})Z (.+)$')                                 # « 20261204T101010Z nom »
SCHEMA = '''
CREATE TABLE IF NOT EXISTS explorateur56117_annulations(id INTEGER PRIMARY KEY AUTOINCREMENT, acteur TEXT NOT NULL, nature TEXT NOT NULL,
  libelle TEXT NOT NULL, elements TEXT NOT NULL, le TEXT NOT NULL, etat TEXT NOT NULL DEFAULT 'actif');
CREATE INDEX IF NOT EXISTS explorateur56117_annulations_acteur ON explorateur56117_annulations(acteur, id);
CREATE TABLE IF NOT EXISTS explorateur56117_confirmations(jeton TEXT PRIMARY KEY, acteur TEXT NOT NULL, source TEXT NOT NULL, ids TEXT NOT NULL,
  expire TEXT NOT NULL, etat TEXT NOT NULL DEFAULT 'en_attente', cree_le TEXT NOT NULL);
'''
EXPORT = ()
EXPORT_EXCLUES = (('explorateur56117_annulations', 'Suivi technique du logiciel (opérations annulables de la séance : chemins, sans contenu).'),
                  ('explorateur56117_confirmations', 'Suivi technique du logiciel (jetons de confirmation à usage unique, deux minutes).'))

MESSAGES = {
    'nom_pris_partout': 'Trop d’éléments portent déjà ce nom à cet endroit : renommez d’abord.',
    'presse_papiers_vide': 'Rien à coller : copiez ou coupez d’abord des éléments.',
    'deja_a_cet_endroit': 'Ces éléments sont déjà dans ce dossier.',
    'element_a_verifier': 'Un de ces éléments est encore « à vérifier » depuis une opération interrompue : vérifiez ses deux emplacements, '
                          'puis « J’ai vérifié » dans le bandeau, avant de recommencer.',
    'annulation_introuvable': 'Rien à annuler (opération trop ancienne, déjà annulée, ou faite par une autre personne).',
    'annulation_element_change': 'Annulation refusée : l’élément a changé depuis l’opération. Rien n’a été modifié.',
    'annulation_corbeille_absente': 'Annulation impossible : l’élément n’est plus dans la corbeille.',
    'conversion_format': 'Cette conversion n’est pas proposée pour ce type de fichier.',
    'conversion_indisponible': 'LibreOffice n’est pas installé sur ce serveur ou ce poste : la conversion n’est pas disponible.',
    'conversion_echec': 'La conversion a échoué (document protégé, abîmé ou trop complexe). L’original n’a pas été touché.',
    'ocr_indisponible': 'PDF scanné : la reconnaissance de caractères n’est pas installée, la conversion en Word n’est pas possible.',
    'partage_nextcloud_indisponible': 'Le partage par lien n’existe que pour les fichiers rangés dans Nextcloud.',
    'partage_fichier_seulement': 'Seul un fichier se partage par lien (un dossier exposerait tout son contenu).',
    'expiration_invalide': 'Durée du lien : de 1 à 90 jours.',
    'mot_de_passe_invalide': 'Mot de passe du lien : de 10 à 200 caractères, ou aucun.',
    'correspondance_confidentielle': 'Correspondance confidentielle entre avocats : elle ne se partage jamais par lien.',
    'politique_illisible': 'La politique des données est illisible : aucun lien n’a été créé.',
    'mode_local_strict': 'La politique des données du cabinet interdit ce partage.',
    'lien_inconnu': 'Ce lien n’existe plus pour ce fichier.',
    'corbeille_indisponible': 'Ce stockage n’a pas de corbeille lisible d’ici : consultez-la dans son interface.',
    'suppression_definitive_refusee': 'Votre rôle ne permet pas la suppression définitive.',
    'confirmation_requise': 'La suppression définitive demande les deux confirmations : rouvrez la boîte depuis la corbeille.',
    'confirmation_expiree': 'Confirmation expirée ou déjà utilisée : rien n’a été supprimé. Recommencez depuis la corbeille.',
    'mot_confirmation_faux': 'Tapez le mot SUPPRIMER en majuscules pour confirmer. Rien n’a été supprimé.',
    'element_corbeille_inconnu': 'Élément absent de la corbeille (déjà restauré ou supprimé).',
    'selection_vide': 'Sélectionnez au moins un élément.',
}


def ensure_schema(desk):
    desk.db.executescript(SCHEMA)
    desk.db.commit()


def _maintenant():
    return datetime.now(timezone.utc)


def _iso(d):
    return d.isoformat(timespec='seconds')


# ------------------------------------------------------------------------------------------------------------------- outils
def genre(s):
    """Nature du stockage d'une source : 'nextcloud', 'webdav' (autre serveur), 'local' (dossier local du serveur), 'poste', 'cloud'."""
    if isinstance(s, F.SourceLocale):
        return 'poste'
    if isinstance(s, F.SourceNextcloud):
        from .dav import DAV, LocalFolder
        try:
            d = s.dav
        except Stop:
            return 'injoignable'                         # stockage mal réglé : la page s'affiche et dit l'état à la lecture
        if type(d) is DAV:
            return 'webdav' if getattr(d, 'generic', False) else 'nextcloud'
        if isinstance(d, LocalFolder):
            return 'local'
        return 'cloud'
    return 'autre'


def _nom_variante(nom, n, mot=''):
    p = PurePosixPath(nom)
    stem, ext = (p.stem, p.suffix) if p.suffix and p.stem else (nom, '')
    if mot:
        return '%s (%s)%s' % (stem, mot if n <= 1 else '%s %d' % (mot, n), ext)
    return '%s (%d)%s' % (stem, n, ext)


def nom_libre(s, dossier, nom, pris=None, mot=''):
    """Premier nom libre dans ``dossier`` : ``nom``, puis « nom (2) », « nom (3) »… (ou « nom (restauré) », « nom (restauré 2) »…).
    ``pris`` : noms déjà retenus pendant la même opération (insensible à la casse)."""
    existants = {x['nom'].casefold() for x in s.lister(dossier)} | {x.casefold() for x in (pris or ())}
    if nom.casefold() not in existants:
        return nom
    for n in range(1 if mot else 2, 100):
        essai = _nom_variante(nom, n, mot)
        if essai.casefold() not in existants and len(essai) <= 200:
            return essai
    raise Stop('nom_pris_partout')


def _dossiers(desk):
    from .common import load_matters
    try:
        return [m for m in load_matters(desk.c, unfiltered=True) if m.get('path')]
    except Exception:   # noqa: BLE001 — registre illisible : aucun repère (jamais un accès élargi : les droits sont ailleurs)
        return []


def dossier_de(desk, chemin, dossiers=None):
    """Dossier AxiorHub dont le répertoire contient ``chemin`` (le plus précis), ou None."""
    meilleur = None
    for m in (dossiers if dossiers is not None else _dossiers(desk)):
        try:
            p = clean_path(str(m['path']))
        except Stop:
            continue
        if under(chemin, p) and (meilleur is None or len(p) > len(clean_path(meilleur['path']))):
            meilleur = m
    return meilleur


def _libelle_dossier(m):
    nom = str(m.get('client_name') or m.get('name') or '').strip()
    return ('%s — %s' % (m['id'], nom)) if nom else str(m['id'])


def _cache_corbeille(nom, gen):
    return (gen == 'webdav' and nom == CORBEILLE_WEBDAV) or nom == CORBEILLE_LOCALE


def _effet(desk):
    F._effet(desk)


def _journal(desk, acteur, action, donnees):
    desk.audit(SERVICE + '_' + action, {'par': F._acteur(acteur)[0], **donnees})


def _source(desk, auth, acteur, ident, sources_=None):
    toutes = sources_ if sources_ is not None else F.sources(desk, auth, acteur)
    s = toutes.get(str(ident or ''))
    if s is None:
        raise Stop('introuvable')
    return s, toutes


def _elements(valeur, maxi=F.LOT_MAX):
    if not isinstance(valeur, list) or not valeur:
        raise Stop('selection_vide')
    if len(valeur) > maxi:
        raise Stop('lot_trop_grand')
    out = []
    for x in valeur:
        if not isinstance(x, dict):
            raise Stop('selection_vide')
        out.append({'s': str(x.get('s') or ''), 'p': str(x.get('p') or ''), 'etag': F._etag(x.get('etag'))})
    return out


# ------------------------------------------------------------------------------------------------------------------- lecture
def lister(desk, auth, acteur, ident, chemin, sources_=None):
    """``fichiers56103.lister`` enrichi pour l'explorateur : repère « dossier AxiorHub » (et adresse de sa fiche) sur un répertoire qui
    correspond à un dossier, dossier AxiorHub du répertoire affiché, corbeilles masquées (elles ont leur propre vue). Le champ facultatif
    ``signature`` d'une entrée vient du suivi de la signature électronique (``signature56117.etats``, lot F4)."""
    s, toutes = _source(desk, auth, acteur, ident, sources_)
    out = F.lister(desk, auth, acteur, ident, chemin, toutes)
    gen = genre(s)
    dossiers = _dossiers(desk) if isinstance(s, F.SourceNextcloud) else []
    par_chemin = {}
    for m in dossiers:
        try:
            par_chemin[clean_path(str(m['path']))] = m
        except Stop:
            continue
    entrees = []
    for x in out['entrees']:
        if x['dossier'] and _cache_corbeille(x['nom'], gen):
            continue
        m = par_chemin.get(x['chemin']) if x['dossier'] else None
        if m is not None:
            x = dict(x, dossier_axiorhub={'id': str(m['id']), 'libelle': _libelle_dossier(m)})
        entrees.append(x)
    # 5.6.117 (réunion F1/F4) : état de la dernière demande de signature de chaque PDF affiché (badge), lecture seule ; la liste a déjà
    # été filtrée par les droits. Une erreur de lecture du suivi n'empêche jamais l'affichage de la liste.
    pdfs = [x['chemin'] for x in entrees if not x['dossier'] and str(x.get('nom') or '').lower().endswith('.pdf')]
    if pdfs:
        try:
            from . import signature56117
            suivi = signature56117.etats(desk, out.get('source') or ident, pdfs)
        except Exception:   # noqa: BLE001 — le badge est facultatif
            suivi = {}
        entrees = [dict(x, signature=suivi[x['chemin']]) if x['chemin'] in suivi else x for x in entrees]
    out['entrees'] = entrees
    m = dossier_de(desk, out['chemin'], dossiers) if out['chemin'] and dossiers else None
    out['dossier'] = {'id': str(m['id']), 'libelle': _libelle_dossier(m), 'chemin': clean_path(str(m['path']))} if m else None
    out['genre'] = gen
    return out


def arbre(desk, auth, acteur, ident, chemin, sources_=None):
    """Sous-dossiers d'un dossier (un seul niveau : l'arborescence est chargée à l'ouverture de chaque nœud)."""
    out = lister(desk, auth, acteur, ident, chemin, sources_)
    return {'source': out['source'], 'chemin': out['chemin'],
            'dossiers': [{'chemin': x['chemin'], 'nom': x['nom'], 'dossier_axiorhub': x.get('dossier_axiorhub')} for x in out['entrees'] if x['dossier']]}


def lien_nextcloud(desk, auth, acteur, ident, chemin, sources_=None):
    """« Ouvrir dans Nextcloud » (version serveur) : route authentifiée du fichier, aucun partage créé."""
    s, toutes = _source(desk, auth, acteur, ident, sources_)
    s, chemin = F.ouvrir(desk, auth, acteur, ident, chemin, toutes)
    if genre(s) != 'nextcloud':
        raise Stop('non_pris_en_charge')
    try:
        return {'url': s.dav.file_web_url(chemin)}
    except Stop as ex:
        raise F._erreur_stockage(ex) from None


# ------------------------------------------------------------------------------------------------------------------- annulations
def _noter_annulation(desk, acteur, nature, libelle, elements):
    if not elements:
        return None
    cur = desk.db.execute('INSERT INTO explorateur56117_annulations(acteur, nature, libelle, elements, le) VALUES(?,?,?,?,?)',
                          (acteur[0], nature, libelle[:300], json.dumps(elements, ensure_ascii=False), _iso(_maintenant())))
    ident = cur.lastrowid
    desk.db.execute("UPDATE explorateur56117_annulations SET etat='expire' WHERE acteur=? AND etat='actif' AND id NOT IN "
                    "(SELECT id FROM explorateur56117_annulations WHERE acteur=? ORDER BY id DESC LIMIT ?)", (acteur[0], acteur[0], ANNULATIONS_GARDEES))
    desk.db.commit()
    return {'id': ident, 'libelle': libelle}


def _constat_transfert(mode, s, chemin, d, cible):
    """5.6.118 (lot B) : après une erreur de transfert, relecture des deux emplacements (existence, taille). Copie : destination de même
    taille que la source = faite ; déplacement : source partie et destination présente = fait ; source intacte et destination absente =
    non fait ; tout autre cas : indémontrable (None)."""
    src, dst = _etag_actuel(s, chemin), _etag_actuel(d, cible)
    if dst is None:
        return 'non_fait' if src is not None else None
    if mode == 'copier':
        return 'fait' if src is not None and int(src.get('taille') or 0) == int(dst.get('taille') or 0) else None
    return 'fait' if src is None else None


def _etag_actuel(s, chemin):
    try:
        return s.proprietes(chemin)
    except Stop as ex:
        if str(ex) == 'introuvable':
            return None
        raise


def annuler(desk, auth, acteur, ident, cle, sources_=None):
    """Annule une opération de la personne (la plus récente proposée par la page) : déplacement inverse, élément créé remis à la
    corbeille, élément supprimé restauré. Rien n'est fait si un élément a changé depuis (ETag relu) : refus expliqué."""
    acteur = F._acteur(acteur)
    try:
        ident = int(ident)
    except (TypeError, ValueError):
        raise Stop('annulation_introuvable') from None
    row = desk.db.execute('SELECT nature, libelle, elements, le, etat FROM explorateur56117_annulations WHERE id=? AND acteur=?',
                          (ident, acteur[0])).fetchone()
    if not row or row[4] != 'actif' or datetime.fromisoformat(row[3]) < _maintenant() - timedelta(hours=ANNULATION_HEURES):
        raise Stop('annulation_introuvable')
    nature, libelle, elements = row[0], row[1], json.loads(row[2])
    toutes = sources_ if sources_ is not None else F.sources(desk, auth, acteur)

    def faire():
        # contrôle de TOUS les éléments avant le premier effet : une annulation partielle n'arrive que sur une panne en cours de route
        prets = []
        for el in elements:
            s, _ = _source(desk, auth, acteur, el['s'], toutes)
            if nature in ('deplacer', 'renommer', 'copier', 'nouveau'):
                courant = _etag_actuel(s, s.autoriser(el['apres'], acteur))
                if courant is None or (el.get('etag') and courant.get('etag') and courant['etag'] != el['etag']):
                    raise Stop('annulation_element_change')
                if nature in ('deplacer', 'renommer'):
                    dst, _ = _source(desk, auth, acteur, el.get('s_avant') or el['s'], toutes)
                    retour = dst.autoriser(el['avant'], acteur)
                    if _etag_actuel(dst, retour) is not None:
                        raise Stop('annulation_element_change')
                prets.append((el, s, courant))
            elif nature == 'supprimer':
                prets.append((el, s, None))
        faits = 0
        for el, s, courant in prets:
            if nature in ('deplacer', 'renommer'):
                dst, _ = _source(desk, auth, acteur, el.get('s_avant') or el['s'], toutes)
                F.transfert(desk, acteur, 'deplacer', s, el['apres'], courant.get('etag') or '', dst, el['avant'])
            elif nature in ('copier', 'nouveau'):
                _mettre_a_la_corbeille(desk, acteur, s, el['apres'], courant.get('etag') or '')
            else:
                try:
                    restaurer_un(desk, acteur, s, el['corbeille'])
                except Stop as ex:
                    if str(ex) in ('element_corbeille_inconnu', 'introuvable'):
                        raise Stop('annulation_corbeille_absente') from None
                    raise
            faits += 1
        desk.db.execute("UPDATE explorateur56117_annulations SET etat='annule' WHERE id=?", (ident,))
        desk.db.commit()
        _journal(desk, acteur, 'annulation', {'nature': nature, 'elements': faits})
        return {'ok': True, 'message': 'Annulé : %s.' % libelle}
    return F.executer(desk, acteur, cle, 'x117_annuler', {'id': ident}, faire)


# ------------------------------------------------------------------------------------------------------------------- écritures
def coller(desk, auth, acteur, mode, elements, dst_ident, dossier, cle, sources_=None):
    """Colle des éléments copiés ou coupés (presse-papiers de la séance, tenu par le navigateur) dans ``dossier``. Un nom pris donne
    « nom (2) » ; jamais d'écrasement. Couper entre deux sources n'est pas proposé (rien n'est supprimé d'une source parce qu'il a été
    écrit dans une autre). Sert aussi au glisser-déposer et à « Déplacer vers… »."""
    acteur = F._acteur(acteur)
    if mode not in ('copier', 'deplacer'):
        raise Stop('action_invalide')
    els = _elements(elements)
    toutes = sources_ if sources_ is not None else F.sources(desk, auth, acteur)
    d, dossier = F.ouvrir(desk, auth, acteur, dst_ident, dossier, toutes)
    prepares = []
    for el in els:
        s, chemin = F.ouvrir(desk, auth, acteur, el['s'], el['p'], toutes)
        if chemin in [r['chemin'] for r in s.racines()]:
            raise Stop('racine_non_modifiable')
        if s.ident == d.ident and (dossier == chemin or under(dossier, chemin)):
            raise Stop('destination_dans_la_source')
        prepares.append((s, chemin, el['etag']))
    if mode == 'deplacer' and all(s.ident == d.ident and F._parent(c) == dossier for s, c, _ in prepares):
        raise Stop('deja_a_cet_endroit')

    def faire():
        from . import intentions56118 as I
        faits, pris, annulables = [], set(), []
        interruption = ''
        # 5.6.118 (lot B) : journal d'intentions par élément ; un élément encore « à vérifier » d'une opération précédente bloque la relance
        cles_el = ['%s:%s' % (s.ident, c) for s, c, _ in prepares]
        I.exiger_libres(desk, acteur[0], cles_el)
        op = I.ouvrir(desk, acteur[0], 'x117_coller', 'x117:%s:%s' % (acteur[0], cle),
                      [(k, {'source': s.ident, 'avant': c, 'destination': d.ident, 'dossier': dossier, 'mode': mode})
                       for k, (s, c, _) in zip(cles_el, prepares)])
        try:   # 5.6.118 (audit B07) : un arrêt en cours de lot rend ce qui a été fait, avec son annulation ; jamais un échec global muet
            for rang, (s, chemin, etag) in enumerate(prepares):
                if mode == 'deplacer' and s.ident == d.ident and F._parent(chemin) == dossier:
                    I.noter(desk, op, rang, 'non_fait', 'déjà à cet endroit')
                    continue                                  # couper puis coller au même endroit : rien à faire
                nom = nom_libre(d, dossier, F._nom(chemin), pris)
                pris.add(nom)
                cible = d.autoriser(F._joindre(dossier, F.nom_valide(nom)), acteur)
                I.noter(desk, op, rang, 'commence', apres=cible)   # écrit et validé avant l'effet
                try:
                    F.transfert(desk, acteur, mode, s, chemin, etag, d, cible)
                except Exception:   # noqa: BLE001 — constat sans nouvel appel d'écriture, puis l'erreur suit son cours
                    if I.conclure(desk, op, rang, lambda: _constat_transfert(mode, s, chemin, d, cible)) == 'confirme':
                        apres = _etag_actuel(d, cible)
                        faits.append({'avant': chemin, 'apres': cible, 'nom': nom})
                        annulables.append({'s': d.ident, 's_avant': s.ident, 'avant': chemin, 'apres': cible, 'etag': (apres or {}).get('etag', '')})
                    raise
                apres = _etag_actuel(d, cible)
                I.noter(desk, op, rang, 'confirme')
                faits.append({'avant': chemin, 'apres': cible, 'nom': nom})
                annulables.append({'s': d.ident, 's_avant': s.ident, 'avant': chemin, 'apres': cible, 'etag': (apres or {}).get('etag', '')})
        except Exception as ex:   # noqa: BLE001 — rien de fait : l'erreur d'origine remonte telle quelle
            if not faits:
                I.clore(desk, op)
                raise
            interruption = str(ex).split(':')[0] if isinstance(ex, Stop) else 'erreur_inattendue'
        I.clore(desk, op)
        n = len(faits)
        libelle = ('%s %d élément%s' % ('copie de' if mode == 'copier' else 'déplacement de', n, 's' if n > 1 else '')) if n != 1 else (
            '%s « %s »' % ('copie de' if mode == 'copier' else 'déplacement de', faits[0]['nom']))
        annulation = _noter_annulation(desk, acteur, mode, libelle, annulables)
        renommes = [f for f in faits if f['nom'] != F._nom(f['avant'])]
        message = '%d élément%s %s dans « %s ».' % (n, 's' if n > 1 else '', ('copié' if mode == 'copier' else 'déplacé') + ('s' if n > 1 else ''),
                                                   F._nom(dossier) or dossier)
        if renommes:
            message += ' Nom déjà pris : %s.' % ', '.join('« %s »' % f['nom'] for f in renommes[:5])
        if interruption:
            reste = len(prepares) - n
            message += (' Opération interrompue : seuls ces éléments sont confirmés ; %d autre%s non traité%s. Vous pouvez annuler ce qui a été fait ; '
                        'vérifiez les éléments restants avant de relancer.' % (reste, 's' if reste > 1 else '', 's' if reste > 1 else ''))
        return {'ok': not interruption, 'partiel': bool(interruption), 'erreur_code': interruption, 'faits': faits, 'annulation': annulation,
                'message': message}
    return F.executer(desk, acteur, cle, 'x117_coller', {'m': mode, 'e': [(s.ident, c, e) for s, c, e in prepares], 'd': d.ident, 'v': dossier}, faire)


def renommer(desk, auth, acteur, ident, chemin, etag, nom, cle, sources_=None):
    """Renomme UN élément (F2) ; plusieurs passent par le renommage par lot avec aperçu (``fichiers56103``). Jamais d'écrasement."""
    acteur = F._acteur(acteur)
    s, chemin = F.ouvrir(desk, auth, acteur, ident, chemin, sources_)
    if chemin in [r['chemin'] for r in s.racines()]:
        raise Stop('racine_non_modifiable')
    nom = F.nom_valide(nom)
    if nom == F._nom(chemin):
        raise Stop('rien_a_renommer')
    cible = s.autoriser(F._joindre(F._parent(chemin), nom), acteur)
    etag = F._etag(etag)

    def faire():
        F.transfert(desk, acteur, 'deplacer', s, chemin, etag, s, cible)
        apres = _etag_actuel(s, cible)
        annulation = _noter_annulation(desk, acteur, 'renommer', 'renommage en « %s »' % nom,
                                       [{'s': s.ident, 'avant': chemin, 'apres': cible, 'etag': (apres or {}).get('etag', '')}])
        return {'ok': True, 'chemin': cible, 'annulation': annulation, 'message': '« %s » renommé en « %s ».' % (F._nom(chemin), nom)}
    return F.executer(desk, acteur, cle, 'x117_renommer', {'s': s.ident, 'c': chemin, 'e': etag, 'n': nom}, faire)


def _docx_vide(desk):
    """Document Word vide : le dernier modèle APPROUVÉ du cabinet (toutes ses balises vides, la date du jour remplie) s'il y en a un, sinon
    un document A4 vierge. Le modèle n'est jamais modifié (copie remplie en mémoire)."""
    try:
        from . import cabinet_docs33 as C
        modeles = [m for m in C.templates(desk) if m.get('status') == 'approved']
        if modeles:
            m = modeles[0]
            brut = (C._root(desk) / 'templates' / (m['id'] + '.docx')).read_bytes()
            if hashlib.sha256(brut).hexdigest() == m['sha256']:
                info = C.inspect_template(brut)
                from .pieces510 import fr_date
                valeurs = {k: '' for k in info['placeholders']}
                if 'date' in valeurs:
                    valeurs['date'] = fr_date(datetime.now(F._zone(desk)).date().isoformat())
                return C.fill_template(brut, valeurs), m['label']
    except Exception:   # noqa: BLE001 — modèle illisible : document vierge
        pass
    from .document_projects import _blank_docx
    return _blank_docx(), ''


def nouveau(desk, auth, acteur, ident, dossier, sorte, nom, cle, sources_=None):
    """Nouveau dossier, document Word vide (modèle du cabinet) ou fichier texte, créé exclusivement ; nom pris → « (2) »."""
    acteur = F._acteur(acteur)
    if sorte not in NOUVEAUX:
        raise Stop('action_invalide')
    s, dossier = F.ouvrir(desk, auth, acteur, ident, dossier, sources_)
    nom = str(nom or '').strip() or NOUVEAUX[sorte]
    if sorte == 'docx' and not nom.lower().endswith('.docx'):
        nom += '.docx'
    if sorte == 'txt' and not nom.lower().endswith('.txt'):
        nom += '.txt'
    nom = F.nom_valide(nom)

    def faire():
        libre = nom_libre(s, dossier, nom)
        cible = s.autoriser(F._joindre(dossier, libre), acteur)
        _effet(desk)
        modele = ''
        if sorte == 'dossier':
            s.creer_dossier(cible)
        elif sorte == 'docx':
            brut, modele = _docx_vide(desk)
            s.ecrire(cible, brut)
        else:
            s.ecrire(cible, b'\xef\xbb\xbf')               # fichier texte vide (UTF-8) : certains stockages refusent un contenu nul
        apres = _etag_actuel(s, cible)
        _journal(desk, acteur, 'nouveau', {'source': s.ident, 'chemin': cible, 'sorte': sorte})
        annulation = _noter_annulation(desk, acteur, 'nouveau', 'création de « %s »' % libre,
                                       [{'s': s.ident, 'avant': '', 'apres': cible, 'etag': (apres or {}).get('etag', '')}])
        message = '« %s » créé%s.' % (libre, (' à partir du modèle « %s »' % modele) if modele else '')
        return {'ok': True, 'chemin': cible, 'annulation': annulation, 'message': message}
    return F.executer(desk, acteur, cle, 'x117_nouveau', {'s': s.ident, 'd': dossier, 't': sorte, 'n': nom}, faire)


# --- corbeille : mise à la corbeille
def _apres_corbeille(desk, s, chemin, avant_ids):
    """Identifiant de l'élément dans la corbeille juste après sa mise à la corbeille (pour l'annulation), '' s'il n'est pas retrouvé."""
    try:
        entrees = Corbeille(desk, s).lister(F._parent(chemin) if genre(s) != 'nextcloud' else None, profondeur=0)
    except Stop:
        return ''
    candidats = [x for x in entrees if x['origine'] == chemin and x['id'] not in avant_ids]
    candidats.sort(key=lambda x: x['supprime_le'], reverse=True)
    return candidats[0]['id'] if candidats else ''


def _mettre_a_la_corbeille(desk, acteur, s, chemin, etag):
    """Effet d'une mise à la corbeille (contrôles d'arborescence réservée sous verrou, pause de l'IA, journal) ; rend l'identifiant dans
    la corbeille quand il est connu."""
    gen = genre(s)
    avant = set()
    if gen in ('nextcloud', 'webdav', 'local'):
        try:
            avant = {x['id'] for x in Corbeille(desk, s).lister(F._parent(chemin) if gen != 'nextcloud' else None, profondeur=0) if x['origine'] == chemin}
        except Stop:
            avant = set()
    _effet(desk)
    with F._GardeReserves(s) as reserves:
        F._exiger_arborescence(chemin, reserves)
        ident = s.corbeille(chemin, etag)
    desk.db.execute('DELETE FROM fichiers56103_verrous WHERE source=? AND chemin=?', (s.ident, chemin))
    desk.db.commit()
    F._journal(desk, acteur, 'corbeille', {'source': s.ident, 'chemin': chemin})
    if gen == 'poste':
        return ident or ''
    return _apres_corbeille(desk, s, chemin, avant) if gen in ('nextcloud', 'webdav', 'local') else ''


def supprimer(desk, auth, acteur, elements, cle, sources_=None):
    """Met plusieurs éléments à la corbeille (jamais une suppression définitive) ; la page a confirmé en listant les éléments."""
    acteur = F._acteur(acteur)
    els = _elements(elements)
    toutes = sources_ if sources_ is not None else F.sources(desk, auth, acteur)
    prepares = []
    for el in els:
        s, chemin = F.ouvrir(desk, auth, acteur, el['s'], el['p'], toutes)
        if 'corbeille' not in s.capacites():
            raise Stop('corbeille_indisponible')
        if chemin in [r['chemin'] for r in s.racines()]:
            raise Stop('racine_non_modifiable')
        prepares.append((s, chemin, el['etag']))

    def faire():
        faits, echec, annulables = [], None, []
        for s, chemin, etag in prepares:
            try:
                ident = _mettre_a_la_corbeille(desk, acteur, s, chemin, etag)
            except Stop as ex:
                echec = {'nom': F._nom(chemin), 'raison': str(ex).split(':')[0]}
                break
            faits.append(F._nom(chemin))
            if ident:
                annulables.append({'s': s.ident, 'avant': chemin, 'apres': '', 'corbeille': ident})
        if echec and not faits:
            raise Stop(echec['raison'])
        n = len(faits)
        libelle = ('mise à la corbeille de « %s »' % faits[0]) if n == 1 else 'mise à la corbeille de %d éléments' % n
        annulation = _noter_annulation(desk, acteur, 'supprimer', libelle, annulables)
        message = ('« %s » est dans la corbeille.' % faits[0]) if n == 1 else '%d éléments sont dans la corbeille.' % n
        if echec:
            message += ' Arrêt sur « %s » : les suivants n’ont pas été touchés.' % echec['nom']
        return {'ok': not echec, 'faits': faits, 'annulation': annulation, 'message': message + ' Ils se restaurent depuis la corbeille.'}
    return F.executer(desk, acteur, cle, 'x117_supprimer', {'e': [(s.ident, c, e) for s, c, e in prepares]}, faire)


# ------------------------------------------------------------------------------------------------------------------- corbeille
class Corbeille:
    """Corbeille d'une source, selon le stockage. Entrée : {'id', 'nom', 'origine', 'supprime_le', 'auteur', 'taille', 'dossier'}.
    - Nextcloud : ``remote.php/dav/trashbin/<compte>/trash`` (PROPFIND ; MOVE vers ``…/restore/<élément>`` ; DELETE) ;
    - autre serveur WebDAV : sous-dossiers « Corbeille AxiorHub » (« horodatage nom ») ;
    - dossier local du serveur et disque d'un poste : dossiers ``.axiorhub-corbeille`` (« nom.horodatage.jeton »).
    L'identifiant d'une entrée est relu et revalidé à chaque appel ; l'emplacement d'origine repasse par ``autoriser`` (dossier réservé :
    l'entrée n'apparaît pas, même 404 neutre qu'une entrée absente)."""
    NC = '{http://nextcloud.org/ns}'

    def __init__(self, desk, s):
        self.desk, self.s, self.genre = desk, s, genre(s)
        if self.genre == 'injoignable':
            raise Stop('stockage_injoignable')
        if self.genre not in ('nextcloud', 'webdav', 'local', 'poste'):
            raise Stop('corbeille_indisponible')

    # ----------------------------------------------------------------------------- Nextcloud
    def _base_nc(self):
        dav = self.s.dav
        return dav.http.base + '/remote.php/dav/trashbin/' + U.quote(dav.cfg['username'], safe='')

    def _lister_nc(self):
        from .dav import D, OC
        NC = self.NC
        corps = ('<d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns" xmlns:nc="http://nextcloud.org/ns"><d:prop><nc:trashbin-filename/>'
                 '<nc:trashbin-original-location/><nc:trashbin-deletion-time/><nc:trashbin-deleted-by-display-name/><d:getcontentlength/>'
                 '<oc:size/><d:resourcetype/></d:prop></d:propfind>')
        base = self._base_nc() + '/trash'
        racine = self.s._appel(self.s.dav.request_xml, 'PROPFIND', base, corps, depth='1')
        origine = U.urlsplit(base)
        out = []
        for rep in racine.findall(D + 'response'):
            href = U.urlsplit(U.urljoin(self.s.dav.http.base + '/', rep.findtext(D + 'href', '')))
            chemin = U.unquote(href.path).rstrip('/')
            if (href.scheme, href.netloc) != (origine.scheme, origine.netloc) or not chemin.startswith(U.unquote(origine.path).rstrip('/') + '/'):
                continue                                   # la collection elle-même, ou une réponse hors corbeille : ignorée
            ident = chemin.rsplit('/', 1)[-1]
            prop = next((ps.find(D + 'prop') for ps in rep.findall(D + 'propstat') if ' 200 ' in ps.findtext(D + 'status', '')), None)
            if prop is None or not ident or '/' in ident or ident in ('.', '..'):
                continue
            nom = prop.findtext(NC + 'trashbin-filename', '') or ident
            lieu = prop.findtext(NC + 'trashbin-original-location', '') or ''
            try:
                orig = clean_path('/' + lieu.lstrip('/'))
            except Stop:
                continue
            quand = prop.findtext(NC + 'trashbin-deletion-time', '') or ''
            try:
                quand = _iso(datetime.fromtimestamp(int(quand), timezone.utc))
            except (TypeError, ValueError, OSError):
                quand = ''
            taille = prop.findtext(D + 'getcontentlength', '') or prop.findtext(OC + 'size', '') or '0'
            out.append({'id': ident, 'nom': nom, 'origine': orig, 'supprime_le': quand,
                        'auteur': (prop.findtext(NC + 'trashbin-deleted-by-display-name', '') or '')[:200],
                        'taille': int(taille) if str(taille).isdigit() else 0, 'dossier': prop.find('.//' + D + 'collection') is not None})
        return out

    # ----------------------------------------------------------------------------- corbeilles par dossier
    def _poubelle(self, dossier):
        """Chemin réel (disque) ou logique (WebDAV) de la corbeille d'un dossier, None s'il n'y en a pas."""
        if self.genre == 'webdav':
            return F._joindre(dossier, CORBEILLE_WEBDAV)
        if self.genre == 'local':
            reel = self.s.dav._fs(dossier)[1] / CORBEILLE_LOCALE
        else:
            reel = Path(self.s.reel(dossier)) / CORBEILLE_LOCALE
        if reel.is_symlink() or not reel.is_dir():
            return None
        return reel

    def _entrees_poubelle(self, dossier):
        out = []
        if self.genre == 'webdav':
            try:
                lignes = self.s.lister(F._joindre(dossier, CORBEILLE_WEBDAV))
            except Stop as ex:
                if str(ex) == 'introuvable':
                    return []
                raise
            for x in lignes:
                m = RE_WEBDAV.match(x['nom'])
                if not m:
                    continue
                quand = datetime.strptime(m.group(1), '%Y%m%dT%H%M%S').replace(tzinfo=timezone.utc)
                out.append({'id': x['chemin'], 'nom': m.group(2), 'origine': F._joindre(dossier, m.group(2)), 'supprime_le': _iso(quand),
                            'auteur': '', 'taille': x['taille'], 'dossier': x['dossier']})
            return out
        reel = self._poubelle(dossier)
        if reel is None:
            return []
        try:
            enfants = list(os.scandir(reel))
        except OSError:
            return []
        for x in enfants:
            m = RE_POSTE.match(x.name)
            if not m or x.is_symlink():
                continue
            try:
                st = x.stat(follow_symlinks=False)
                origine = F._joindre(dossier, m.group(1))
            except (OSError, Stop):
                continue
            quand = datetime.strptime(m.group(2), '%Y%m%dT%H%M%S').replace(tzinfo=timezone.utc)
            out.append({'id': dossier.rstrip('/') + '/' + CORBEILLE_LOCALE + '/' + x.name, 'nom': m.group(1), 'origine': origine,
                        'supprime_le': _iso(quand), 'auteur': '', 'taille': 0 if x.is_dir(follow_symlinks=False) else st.st_size,
                        'dossier': x.is_dir(follow_symlinks=False)})
        return out

    def _parcourir(self, departs, profondeur):
        """Dossiers à examiner (largeur d'abord, borné) à partir de ``departs`` ; ``partiel`` dit si la borne a été atteinte."""
        attente, vus, partiel = [(d, 0) for d in departs], [], False
        while attente:
            if len(vus) >= CORBEILLE_DOSSIERS_MAX:
                partiel = True
                break
            d, prof = attente.pop(0)
            vus.append(d)
            if prof >= profondeur:
                continue
            try:
                enfants = self.s.lister(d)
            except Stop as ex:
                if str(ex) == 'stockage_injoignable':
                    raise
                continue
            attente.extend((x['chemin'], prof + 1) for x in enfants if x['dossier'] and not _cache_corbeille(x['nom'], self.genre)
                           and under(x['chemin'], d) and x['chemin'] != d)
        return vus, partiel

    def lister(self, sous=None, profondeur=F.RECHERCHE_PROFONDEUR):
        if self.genre == 'nextcloud':
            entrees = self._lister_nc()
            if sous:
                entrees = [x for x in entrees if under(x['origine'], sous)]
            self.partiel = False
            return entrees
        departs = [sous] if sous else [r['chemin'] for r in self.s.racines()]
        dossiers, self.partiel = self._parcourir(departs, profondeur)
        out = []
        for d in dossiers:
            out.extend(self._entrees_poubelle(d))
            if len(out) >= CORBEILLE_ENTREES_MAX:
                self.partiel = True
                break
        return out[:CORBEILLE_ENTREES_MAX]

    def trouver(self, ident):
        """Entrée désignée par ``ident`` (relue dans le stockage), ou ``Stop('element_corbeille_inconnu')``."""
        ident = str(ident or '')
        if not ident or len(ident) > 1200:
            raise Stop('element_corbeille_inconnu')
        if self.genre == 'nextcloud':
            if '/' in ident or ident in ('.', '..') or any(ord(c) < 32 for c in ident):
                raise Stop('element_corbeille_inconnu')
            trouve = [x for x in self._lister_nc() if x['id'] == ident]
        else:
            if '\\' in ident or any(ord(c) < 32 for c in ident) or '/../' in ident + '/' or '/./' in ident + '/':
                raise Stop('element_corbeille_inconnu')
            parent, poubelle, nom = ident.rsplit('/', 2) if ident.count('/') >= 2 else ('', '', '')
            attendu = CORBEILLE_WEBDAV if self.genre == 'webdav' else CORBEILLE_LOCALE
            if poubelle != attendu or not parent:
                raise Stop('element_corbeille_inconnu')
            try:
                parent = clean_path(parent)
            except Stop:
                raise Stop('element_corbeille_inconnu') from None
            trouve = [x for x in self._entrees_poubelle(parent) if x['id'] == ident]
        if not trouve:
            raise Stop('element_corbeille_inconnu')
        return trouve[0]

    def _reel(self, entree):
        """Chemin réel (disque) d'une entrée de corbeille locale, relu sans suivre de lien."""
        parent = F._parent(F._parent(entree['id']))
        poubelle = self._poubelle(parent)
        if poubelle is None:
            raise Stop('element_corbeille_inconnu')
        cible = Path(poubelle) / entree['id'].rsplit('/', 1)[-1]
        if cible.is_symlink() or not cible.exists():
            raise Stop('element_corbeille_inconnu')
        return cible

    # ----------------------------------------------------------------------------- restauration et suppression
    def _assurer_parent(self, dossier, acteur):
        """Dossier d'origine recréé s'il n'existe plus (chaque niveau manquant, sous la racine, création exclusive)."""
        racine = next((r['chemin'] for r in self.s.racines() if under(dossier, r['chemin'])), None)
        if racine is None:
            raise Stop('introuvable')
        courant = racine
        for morceau in [p for p in dossier[len(racine):].split('/') if p]:
            courant = F._joindre(courant, morceau)
            if _etag_actuel(self.s, self.s.autoriser(courant, acteur)) is None:
                _effet(self.desk)
                try:
                    self.s.creer_dossier(courant)
                except Stop as ex:
                    if str(ex) != 'deja_existant':
                        raise

    def restaurer(self, entree, acteur):
        """Remet l'élément à son emplacement d'origine ; nom pris → « nom (restauré) » ; jamais d'écrasement. Rend le chemin final."""
        origine = self.s.autoriser(entree['origine'], acteur)
        parent = F._parent(origine)
        self._assurer_parent(parent, acteur)
        _effet(self.desk)
        if self.genre == 'nextcloud':
            avant = {x['nom'] for x in self.s.lister(parent)}
            libre = nom_libre(self.s, parent, F._nom(origine), mot='restauré')
            base = self._base_nc()
            http = self.s.dav.http
            try:
                http.request('MOVE', base + '/trash/' + U.quote(entree['id'], safe=''), None,
                             {'Destination': base + '/restore/' + U.quote(entree['id'], safe=''), 'Overwrite': 'F'}, 100_000)
            except Stop as ex:
                raise F._erreur_stockage(ex) from None
            nouveaux = [x for x in self.s.lister(parent) if x['nom'] not in avant]
            final = F._joindre(parent, nouveaux[0]['nom']) if len(nouveaux) == 1 else origine
            if len(nouveaux) == 1 and nouveaux[0]['nom'] != libre:
                # Nextcloud a choisi lui-même un autre nom (« (restored) ») : renommé en « (restauré) », sans écrasement
                cible = self.s.autoriser(F._joindre(parent, nom_libre(self.s, parent, libre)), acteur)
                try:
                    self.s.deplacer(final, cible, '')
                    final = cible
                except Stop:
                    pass
            return final
        libre = nom_libre(self.s, parent, F._nom(origine), mot='restauré')
        cible = self.s.autoriser(F._joindre(parent, libre), acteur)
        if self.genre == 'webdav':
            dav = self.s.dav
            try:
                dav.http.request('MOVE', dav.file_url(entree['id']), None, {'Destination': dav.file_url(cible), 'Overwrite': 'F'}, 100_000)
            except Stop as ex:
                if str(ex).split(':')[0] == 'http_412':
                    raise Stop('deja_existant') from None
                raise F._erreur_stockage(ex) from None
            return cible
        reel = self._reel(entree)
        dest = (self.s.dav._fs(parent)[1] if self.genre == 'local' else Path(self.s.reel(parent))) / libre
        if dest.exists() or dest.is_symlink():
            raise Stop('deja_existant')
        os.rename(str(reel), str(dest))
        return cible

    def empreinte(self, entree):
        """SHA-256 d'un fichier de la corbeille (lecture bornée, juste avant la suppression définitive) ; '' pour un dossier ou au-delà."""
        if entree['dossier'] or entree['taille'] > F.EMPREINTE_MAX:
            return ''
        try:
            if self.genre == 'nextcloud':
                brut = self.s.dav.http.request('GET', self._base_nc() + '/trash/' + U.quote(entree['id'], safe=''), None, {}, F.EMPREINTE_MAX)
            elif self.genre == 'webdav':
                brut = self.s.dav.http.request('GET', self.s.dav.file_url(entree['id']), None, {}, F.EMPREINTE_MAX)
            else:
                reel = self._reel(entree)
                if F._base_sqlite(reel.name):
                    return ''
                h = hashlib.sha256()
                with open(reel, 'rb') as f:
                    for bloc in iter(lambda: f.read(1 << 20), b''):
                        h.update(bloc)
                return h.hexdigest()
            return hashlib.sha256(brut).hexdigest()
        except (Stop, OSError):
            return ''

    def supprimer(self, entree):
        _effet(self.desk)
        if self.genre == 'nextcloud':
            try:
                self.s.dav.http.request('DELETE', self._base_nc() + '/trash/' + U.quote(entree['id'], safe=''), None, {}, 100_000)
            except Stop as ex:
                if str(ex).split(':')[0] == 'http_404':
                    raise Stop('element_corbeille_inconnu') from None
                raise F._erreur_stockage(ex) from None
            return
        if self.genre == 'webdav':
            try:
                self.s.dav.http.request('DELETE', self.s.dav.file_url(entree['id']), None, {}, 100_000)
            except Stop as ex:
                raise F._erreur_stockage(ex) from None
            return
        reel = self._reel(entree)
        if reel.is_dir():
            for d, sous, noms in os.walk(reel):
                if any(os.path.islink(os.path.join(d, n)) for n in sous + noms):
                    raise Stop('lien_symbolique_refuse')
            shutil.rmtree(reel)
        else:
            reel.unlink()


def _visible(s, entree, acteur):
    try:
        s.autoriser(entree['origine'], acteur)
        return True
    except Stop as ex:
        if str(ex) == 'controle_acces_indisponible':
            raise
        return False


def corbeille_lister(desk, auth, acteur, ident, sous='', sources_=None):
    """Contenu de la corbeille visible par l'acteur (dossiers réservés exclus), trié du plus récent au plus ancien ; ``sous`` limite la
    liste à un dossier (vue « Corbeille de ce dossier »). Chaque entrée porte son dossier AxiorHub (filtre par dossier client)."""
    acteur = F._acteur(acteur)
    s, _ = _source(desk, auth, acteur, ident, sources_)
    if sous:
        s, sous = F.ouvrir(desk, auth, acteur, ident, sous, sources_)
    c = Corbeille(desk, s)
    entrees = [x for x in c.lister(sous or None) if _visible(s, x, acteur)]
    dossiers = _dossiers(desk) if isinstance(s, F.SourceNextcloud) else []
    for x in entrees:
        m = dossier_de(desk, x['origine'], dossiers) if dossiers else None
        x['dossier_axiorhub'] = {'id': str(m['id']), 'libelle': _libelle_dossier(m)} if m else None
    entrees.sort(key=lambda x: x['supprime_le'], reverse=True)
    note = {'nextcloud': 'Nextcloud peut vider sa corbeille de lui-même selon son réglage de conservation (fixé par l’administrateur de '
                         'Nextcloud, non lisible ni modifiable d’ici). AxiorHub ne la vide jamais.',
            'webdav': 'Corbeilles « Corbeille AxiorHub » des dossiers de ce serveur WebDAV. AxiorHub ne les vide jamais.',
            'local': 'Corbeilles des dossiers de ce stockage local. AxiorHub ne les vide jamais.',
            'poste': 'Corbeilles des dossiers choisis sur ce poste. AxiorHub ne les vide jamais.'}[c.genre]
    return {'source': s.ident, 'genre': c.genre, 'sous': sous or '', 'entrees': entrees, 'partiel': bool(getattr(c, 'partiel', False)),
            'note': note, 'suppression_definitive': peut_supprimer_definitivement(desk, acteur[1])}


def restaurer_un(desk, acteur, s, ident):
    c = Corbeille(desk, s)
    entree = c.trouver(ident)
    if not _visible(s, entree, acteur):
        raise Stop('element_corbeille_inconnu')
    final = c.restaurer(entree, acteur)
    F._journal(desk, acteur, 'restauration_corbeille', {'source': s.ident, 'origine': entree['origine'], 'vers': final})
    return final


def restaurer(desk, auth, acteur, ident, ids, cle, sources_=None):
    """Restaure un ou plusieurs éléments de la corbeille à leur emplacement d'origine (dossier recréé ; nom pris → « (restauré) »)."""
    acteur = F._acteur(acteur)
    s, _ = _source(desk, auth, acteur, ident, sources_)
    if not isinstance(ids, list) or not ids:
        raise Stop('selection_vide')
    if len(ids) > F.LOT_MAX:
        raise Stop('lot_trop_grand')
    ids = [str(x) for x in ids]

    def faire():
        faits, echec = [], None
        for i in ids:
            try:
                faits.append(restaurer_un(desk, acteur, s, i))
            except Stop as ex:
                echec = str(ex).split(':')[0]
                break
        if echec and not faits:
            raise Stop(echec)
        n = len(faits)
        message = ('« %s » restauré dans « %s ».' % (F._nom(faits[0]), F._nom(F._parent(faits[0])))) if n == 1 else '%d éléments restaurés.' % n
        if echec:
            message += ' Arrêt : %s' % MESSAGES.get(echec, 'élément suivant non restauré.')
        return {'ok': not echec, 'chemins': faits, 'message': message}
    return F.executer(desk, acteur, cle, 'x117_restaurer', {'s': s.ident, 'i': ids}, faire)


# --- suppression définitive (deux validations, interface seulement)
def peut_supprimer_definitivement(desk, role):
    if role == 'administrateur':
        return True
    return role == 'avocat' and bool(desk.settings(REGLAGE_AVOCATS, False))


def regler(desk, acteur, avocats, cle):
    """Paramètres › Données et conservation : ouvrir (ou refermer) la suppression définitive aux avocats. Administrateur seulement."""
    acteur = F._acteur(acteur)
    if acteur[1] != 'administrateur':
        raise Stop('role_insuffisant')
    valeur = avocats is True

    def faire():
        desk.setting(REGLAGE_AVOCATS, valeur)
        _journal(desk, acteur, 'reglage_suppression_definitive', {'avocats': valeur})
        return {'ok': True, 'message': 'Les avocats peuvent supprimer définitivement.' if valeur else 'Suppression définitive réservée à l’administrateur.'}
    return F.executer(desk, acteur, cle, 'x117_reglage', {'a': valeur}, faire)


def _hash(jeton):
    return hashlib.sha256(str(jeton).encode()).hexdigest()


def preparer_suppression(desk, auth, acteur, ident, ids, interactif=False, sources_=None):
    """PREMIÈRE validation : liste les éléments (nom, emplacement, taille) et rend un jeton à usage unique valable deux minutes. Aucun
    effet sur les fichiers. ``interactif`` n'est vrai que pour la route web (session, origine et CSRF contrôlés)."""
    acteur = F._acteur(acteur)
    if not interactif:
        raise Stop('confirmation_requise')
    if not peut_supprimer_definitivement(desk, acteur[1]):
        raise Stop('suppression_definitive_refusee')
    s, _ = _source(desk, auth, acteur, ident, sources_)
    if not isinstance(ids, list) or not ids:
        raise Stop('selection_vide')
    if len(ids) > F.LOT_MAX:
        raise Stop('lot_trop_grand')
    c = Corbeille(desk, s)
    elements = []
    for i in ids:
        x = c.trouver(str(i))
        if not _visible(s, x, acteur):
            raise Stop('element_corbeille_inconnu')
        elements.append({'id': x['id'], 'nom': x['nom'], 'origine': x['origine'], 'taille': x['taille'], 'dossier': x['dossier']})
    jeton = secrets.token_urlsafe(24)
    maintenant = _maintenant()
    desk.db.execute("DELETE FROM explorateur56117_confirmations WHERE expire<? OR etat!='en_attente'", (_iso(maintenant - timedelta(days=1)),))
    desk.db.execute('INSERT INTO explorateur56117_confirmations(jeton, acteur, source, ids, expire, cree_le) VALUES(?,?,?,?,?,?)',
                    (_hash(jeton), acteur[0], s.ident, json.dumps([e['id'] for e in elements], ensure_ascii=False),
                     _iso(maintenant + timedelta(seconds=CONFIRMATION_SECONDES)), _iso(maintenant)))
    desk.db.commit()
    return {'jeton': jeton, 'elements': elements, 'total': sum(e['taille'] for e in elements), 'secondes': CONFIRMATION_SECONDES,
            'mot': MOT_CONFIRMATION, 'avertissement': 'Cette suppression est définitive et ne pourra pas être annulée.'}


def supprimer_definitivement(desk, auth, acteur, ident, jeton, mot, cle, interactif=False, sources_=None):
    """SECONDE validation : jeton de ``preparer_suppression`` (même personne, même source, non expiré, jamais réutilisé) ET mot
    « SUPPRIMER » tapé. Puis, pour chaque élément relu dans la corbeille : empreinte, suppression, journal (qui, quand, nom, taille,
    empreinte ; jamais le contenu)."""
    acteur = F._acteur(acteur)
    if not interactif:
        raise Stop('confirmation_requise')
    if not peut_supprimer_definitivement(desk, acteur[1]):
        raise Stop('suppression_definitive_refusee')
    if str(mot or '').strip() != MOT_CONFIRMATION:
        raise Stop('mot_confirmation_faux')
    if not isinstance(jeton, str) or not re.fullmatch(r'[A-Za-z0-9_-]{20,64}', jeton):
        raise Stop('confirmation_requise')
    s, _ = _source(desk, auth, acteur, ident, sources_)
    h = _hash(jeton)

    def faire():
        row = desk.db.execute('SELECT ids, expire, etat, source FROM explorateur56117_confirmations WHERE jeton=? AND acteur=?', (h, acteur[0])).fetchone()
        if not row or row[2] != 'en_attente' or row[3] != s.ident or datetime.fromisoformat(row[1]) < _maintenant():
            raise Stop('confirmation_expiree')
        pris = desk.db.execute("UPDATE explorateur56117_confirmations SET etat='utilise' WHERE jeton=? AND etat='en_attente'", (h,)).rowcount
        desk.db.commit()
        if pris != 1:
            raise Stop('confirmation_expiree')
        c = Corbeille(desk, s)
        faits, echec = [], None
        for i in json.loads(row[0]):
            try:
                x = c.trouver(i)
                if not _visible(s, x, acteur):
                    raise Stop('element_corbeille_inconnu')
                empreinte = c.empreinte(x)
                c.supprimer(x)
            except Stop as ex:
                echec = str(ex).split(':')[0]
                break
            faits.append(x['nom'])
            _journal(desk, acteur, 'suppression_definitive', {'source': s.ident, 'nom': x['nom'], 'origine': x['origine'], 'taille': x['taille'],
                                                             'dossier': x['dossier'], 'sha256': empreinte, 'le': _iso(_maintenant())})
        if echec and not faits:
            raise Stop(echec)
        n = len(faits)
        message = ('« %s » supprimé définitivement.' % faits[0]) if n == 1 else '%d éléments supprimés définitivement.' % n
        if echec:
            message += ' Arrêt : %s' % MESSAGES.get(echec, 'les suivants n’ont pas été supprimés.')
        return {'ok': not echec, 'supprimes': n, 'message': message}
    return F.executer(desk, acteur, cle, 'x117_definitif', {'s': s.ident, 'j': h}, faire)


# ------------------------------------------------------------------------------------------------------------------- conversion
def _office():
    from .portable import which
    return which('libreoffice') or which('soffice')


def _libreoffice(raw, ext_source, cible, filtre_entree='', timeout=180):
    """Conversion par LibreOffice sans affichage, dans un dossier temporaire privé ; rend les octets produits ou None."""
    office = _office()
    if not office:
        raise Stop('conversion_indisponible')
    from . import portable
    with tempfile.TemporaryDirectory(prefix='axiorhub-conversion-', ignore_cleanup_errors=(os.name == 'nt')) as td:
        source = Path(td) / ('document' + ext_source)
        source.write_bytes(raw)
        env = portable.tool_env(HOME=td) if portable.WINDOWS else {'PATH': '/usr/bin:/bin', 'HOME': td, 'LANG': 'C.UTF-8'}
        args = [office, '-env:UserInstallation=' + (Path(td) / 'profil').as_uri(), '--headless']
        if filtre_entree:
            args.append('--infilter=' + filtre_entree)
        args += ['--convert-to', cible, '--outdir', str(Path(td) / 'sortie'), str(source)]
        sortie = Path(td) / 'sortie' / ('document.' + cible.split(':', 1)[0])
        for _essai in (1, 2):                       # profil neuf sous Windows : premier lancement parfois sans conversion
            try:
                proc = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout, check=False, env=env)
            except (OSError, subprocess.TimeoutExpired):
                return None
            if proc.returncode or sortie.is_file():
                break
        try:
            return portable.read_output(sortie) if sortie.is_file() else None
        except PermissionError:
            return None


def _pdf_sans_texte(raw):
    from . import vision56106 as V
    try:
        pages = V.nombre_pages(raw)
    except Stop:
        return False
    return not any(V._texte_pdf(raw, n) for n in range(1, min(pages, 5) + 1))


def _ocr_docx(raw):
    """PDF scanné → Word : chaque page rendue (pdftoppm) puis lue (Tesseract), texte rangé dans un document « à relire »."""
    from . import vision56106 as V
    if not V.outils().get('ocr') or not V.outils().get('rendu'):
        raise Stop('ocr_indisponible')
    pages = min(V.nombre_pages(raw), OCR_PAGES_MAX)
    paras = [('Document tiré d’un PDF scanné par reconnaissance de caractères — à relire', 'titre')]
    for n in range(1, pages + 1):
        largeur, hauteur, canaux, pixels = V.pnm(V._rendu_outil(raw, n, 2000, True))
        texte = V.texte_des_mots(V.mots_ocr(V._tesseract_tsv(V.png(largeur, hauteur, canaux, pixels))))
        paras.append(('Page %d' % n, 'titre'))
        paras.extend((ligne, 'texte') for ligne in (texte.splitlines() or ['']))
    from . import bibliotheque5639
    return bibliotheque5639.build_docx(paras, 'fr', notice=False)


def convertir_octets(raw, nom, vers):
    """(octets, nom du résultat, à relire) ; ``Stop`` si la conversion n'est pas proposée ou échoue."""
    ext = PurePosixPath(nom).suffix.lower()
    stem = PurePosixPath(nom).stem
    if vers == 'pdf':
        if ext not in VERS_PDF:
            raise Stop('conversion_format')
        out = _libreoffice(raw, ext, 'pdf')
        if not out or not out.startswith(b'%PDF'):
            raise Stop('conversion_echec')
        return out, stem + '.pdf', False
    if vers == 'docx':
        if ext != '.pdf':
            raise Stop('conversion_format')
        if _pdf_sans_texte(raw):
            out = _ocr_docx(raw)
        else:
            out = _libreoffice(raw, ext, 'docx:MS Word 2007 XML', filtre_entree='writer_pdf_import')
        if not out or not out.startswith(b'PK'):
            raise Stop('conversion_echec')
        return out, stem + ' (à relire).docx', True
    raise Stop('action_invalide')


def convertir(desk, auth, acteur, ident, chemin, vers, cle, sources_=None, convertisseur=None):
    """Convertit un fichier et écrit le résultat À CÔTÉ (création exclusive, nom libre) : l'original n'est jamais remplacé."""
    acteur = F._acteur(acteur)
    s, chemin = F.ouvrir(desk, auth, acteur, ident, chemin, sources_)
    from . import conversion56118 as C118   # 5.6.118 (lot P1) : Word, ODT, Markdown, HTML, RTF (Pandoc), PDF rouvert et texte contrôlé
    if vers not in ('pdf', 'docx') + C118.CIBLES_EXPLORATEUR:
        raise Stop('action_invalide')
    ext = PurePosixPath(chemin).suffix.lower()
    nouveau118 = convertisseur is None and C118.pour_explorateur(vers, ext)
    if not nouveau118 and ((vers == 'pdf' and ext not in VERS_PDF) or (vers == 'docx' and ext != '.pdf') or vers in C118.CIBLES_EXPLORATEUR):
        raise Stop('conversion_format')
    fabrique = convertisseur or (C118.fabrique(desk) if nouveau118 else convertir_octets)

    def faire():
        raw = s.lire(chemin, CONVERSION_MAX)
        out, nom, a_relire, *details118 = fabrique(raw, F._nom(chemin), vers)
        parent = F._parent(chemin)
        cible = s.autoriser(F._joindre(parent, nom_libre(s, parent, F.nom_valide(nom))), acteur)
        _effet(desk)
        s.ecrire(cible, out)
        apres = _etag_actuel(s, cible)
        _journal(desk, acteur, 'conversion', {'source': s.ident, 'chemin': chemin, 'vers': cible, 'format': vers,
                                             'sha256_original': hashlib.sha256(raw).hexdigest(), 'sha256_resultat': hashlib.sha256(out).hexdigest()})
        annulation = _noter_annulation(desk, acteur, 'nouveau', 'conversion en « %s »' % F._nom(cible),
                                       [{'s': s.ident, 'avant': '', 'apres': cible, 'etag': (apres or {}).get('etag', '')}])
        message = '« %s » enregistré à côté de l’original (inchangé).' % F._nom(cible)
        if details118:   # 5.6.118 (lot P1) : fichier rouvert, texte comparé à l'original ; pièce à valider
            message += ' ' + details118[0]['message']
            return {'ok': True, 'chemin': cible, 'a_relire': a_relire, 'annulation': annulation, 'message': message,
                    'controle': details118[0]['controle'], 'outil': details118[0]['outil']}
        if a_relire:
            message += ' Mise en page approchée : document à relire.'
        return {'ok': True, 'chemin': cible, 'a_relire': a_relire, 'annulation': annulation, 'message': message}
    return F.executer(desk, acteur, cle, 'x117_convertir', {'s': s.ident, 'c': chemin, 'v': vers}, faire)


# ------------------------------------------------------------------------------------------------------------------- partage par lien
def _ocs(desk):
    from .remises5697 import ocs_client
    return ocs_client(desk)


def _partage_possible(desk, auth, acteur, ident, chemin, sources_):
    s, chemin = F.ouvrir(desk, auth, acteur, ident, chemin, sources_)
    if genre(s) != 'nextcloud':
        raise Stop('partage_nextcloud_indisponible')
    p = s.proprietes(chemin)
    if p['dossier']:
        raise Stop('partage_fichier_seulement')
    return s, chemin


def _lien(x):
    return {'id': str(x.get('id') or ''), 'url': str(x.get('url') or ''), 'expiration': str(x.get('expiration') or '')[:10],
            'mot_de_passe': bool(x.get('password') or x.get('share_with')), 'par': str(x.get('displayname_owner') or x.get('uid_owner') or '')[:120]}


def liens(desk, auth, acteur, ident, chemin, sources_=None, ocs=None):
    """Liens publics actifs d'un fichier (lus dans Nextcloud à chaque affichage : état réel, jamais une liste supposée)."""
    acteur = F._acteur(acteur)
    s, chemin = _partage_possible(desk, auth, acteur, ident, chemin, sources_)
    client = ocs or _ocs(desk)
    try:
        partages = client.chercher(chemin)
    except Stop as ex:
        raise F._erreur_stockage(ex) from None
    return {'chemin': chemin, 'liens': [_lien(x) for x in partages if str(x.get('share_type')) == '3'],
            'defaut_jours': LIEN_JOURS_DEFAUT, 'max_jours': LIEN_JOURS_MAX}


def _politique(desk, chemin, acteur):
    from . import data_policy5689 as dp
    from .confidentiel5664 import is_confidential
    confidentiel = is_confidential(F._nom(chemin))
    if confidentiel:
        raise Stop('correspondance_confidentielle')
    m = dossier_de(desk, chemin)
    labels = ('dossier', 'documents') if m else ('documents',)
    dp.exiger(desk.c, 'partage_lien', 'serveur_cabinet', finalite='document_tiers', dossiers=(str(m['id']),) if m else (), labels=labels,
              acteur=acteur[0], role=acteur[1], local=True)


def partager(desk, auth, acteur, ident, chemin, jours, mot_de_passe, cle, sources_=None, ocs=None):
    """Lien Nextcloud en lecture et téléchargement, expiration obligatoire (14 jours par défaut, 90 au plus), mot de passe facultatif.
    Politique des données relue juste avant. Le lien est rendu pour être copié ; il n'est jamais écrit au journal."""
    acteur = F._acteur(acteur)
    s, chemin = _partage_possible(desk, auth, acteur, ident, chemin, sources_)
    try:
        jours = int(jours if jours not in (None, '') else LIEN_JOURS_DEFAUT)
    except (TypeError, ValueError):
        raise Stop('expiration_invalide') from None
    if not 1 <= jours <= LIEN_JOURS_MAX:
        raise Stop('expiration_invalide')
    mot_de_passe = str(mot_de_passe or '')
    if mot_de_passe and not (10 <= len(mot_de_passe) <= 200) or any(ord(c) < 32 for c in mot_de_passe):
        raise Stop('mot_de_passe_invalide')
    expiration = (datetime.now(F._zone(desk)).date() + timedelta(days=jours)).isoformat()
    client = ocs or _ocs(desk)
    empreinte_mdp = hashlib.sha256(mot_de_passe.encode()).hexdigest() if mot_de_passe else ''

    def faire():
        _politique(desk, chemin, acteur)
        _effet(desk)
        from .remises5697 import LECTURE
        try:
            data = client.creer(chemin, 3, permissions=LECTURE, mot_de_passe=mot_de_passe, expiration=expiration)
        except Stop as ex:
            raise F._erreur_stockage(ex) from None
        lien = _lien(data if isinstance(data, dict) else {})
        _journal(desk, acteur, 'lien_cree', {'source': s.ident, 'chemin': chemin, 'partage': lien['id'], 'expiration': expiration,
                                            'mot_de_passe': bool(mot_de_passe)})
        return {'ok': True, 'lien': lien, 'message': 'Lien créé, valable jusqu’au %s%s. Copiez-le pour l’envoyer : AxiorHub ne l’envoie à personne.' % (
            datetime.fromisoformat(expiration).strftime('%d/%m/%Y'), ', protégé par mot de passe' if mot_de_passe else '')}
    return F.executer(desk, acteur, cle, 'x117_partager', {'s': s.ident, 'c': chemin, 'j': jours, 'm': empreinte_mdp}, faire)


def retirer_lien(desk, auth, acteur, ident, chemin, partage, cle, sources_=None, ocs=None):
    """Retire un lien du fichier (identifiant relu parmi les liens du fichier), puis relit Nextcloud pour dire l'état réel."""
    acteur = F._acteur(acteur)
    s, chemin = _partage_possible(desk, auth, acteur, ident, chemin, sources_)
    partage = str(partage or '')
    client = ocs or _ocs(desk)

    def faire():
        try:
            connus = {str(x.get('id')) for x in client.chercher(chemin) if str(x.get('share_type')) == '3'}
        except Stop as ex:
            raise F._erreur_stockage(ex) from None
        if partage not in connus:
            raise Stop('lien_inconnu')
        _effet(desk)
        client.supprimer(partage)
        verifie = client.lire(partage) is None
        _journal(desk, acteur, 'lien_retire', {'source': s.ident, 'chemin': chemin, 'partage': partage, 'verifie': verifie})
        return {'ok': verifie, 'message': 'Lien retiré (vérifié dans Nextcloud).' if verifie else 'Retrait demandé, mais Nextcloud montre encore le lien : vérifiez plus tard.'}
    return F.executer(desk, acteur, cle, 'x117_retirer_lien', {'s': s.ident, 'c': chemin, 'i': partage}, faire)


# ------------------------------------------------------------------------------------------------------------------- routes
LECTURES = ('x117/lister', 'x117/arbre', 'x117/corbeille', 'x117/liens', 'x117/nextcloud', 'x117/a-verifier')
ECRITURES = ('x117/coller', 'x117/renommer', 'x117/supprimer', 'x117/annuler', 'x117/nouveau', 'x117/convertir', 'x117/partager',
             'x117/retirer-lien', 'x117/restaurer', 'x117/preparer-suppression', 'x117/supprimer-definitivement', 'x117/reglage',
             'x117/verifie')
ROLES_DEFINITIF = ('administrateur', 'avocat')     # affinés par le service (avocat : seulement si l'administrateur l'a ouvert)


def allowed(role, method, reste):
    if method in ('GET', 'HEAD'):
        return reste in LECTURES
    if method != 'POST' or reste not in ECRITURES:
        return False
    if reste == 'x117/reglage':
        return role == 'administrateur'
    if reste in ('x117/preparer-suppression', 'x117/supprimer-definitivement'):
        return role in ROLES_DEFINITIF
    return role in ('administrateur', 'avocat', 'assistant')


def lire(desk, auth, acteur, reste, args):
    s, p = str(args.get('s') or ''), str(args.get('p') or '')
    if reste == 'x117/lister':
        return lister(desk, auth, acteur, s, p)
    if reste == 'x117/arbre':
        return arbre(desk, auth, acteur, s, p)
    if reste == 'x117/corbeille':
        return corbeille_lister(desk, auth, acteur, s, p)
    if reste == 'x117/liens':
        return liens(desk, auth, acteur, s, p)
    if reste == 'x117/a-verifier':   # 5.6.118 (lot B) : éléments d'opérations interrompues, à vérifier par la personne
        from . import intentions56118 as I
        return {'elements': [{'id': x['id'], 'libelle': x['libelle'], 'source': x['element'].get('source', ''), 'avant': x['element'].get('avant', ''),
                              'destination': x['element'].get('destination', ''), 'apres': x['element'].get('apres', ''),
                              'mode': x['element'].get('mode', ''), 'le': x['maj_le']}
                             for x in I.a_verifier(desk, F._acteur(acteur)[0], 'x117_coller')]}
    return lien_nextcloud(desk, auth, acteur, s, p)


def ecrire(desk, auth, acteur, reste, d):
    """Écritures : appelées par la route web seulement, après ``check_post`` (session, origine, jeton CSRF)."""
    s, p, cle = str(d.get('s') or ''), str(d.get('p') or ''), d.get('cle')
    if reste == 'x117/coller':
        return coller(desk, auth, acteur, str(d.get('mode') or ''), d.get('elements'), s, p, cle)
    if reste == 'x117/renommer':
        return renommer(desk, auth, acteur, s, p, d.get('etag'), d.get('nom'), cle)
    if reste == 'x117/supprimer':
        return supprimer(desk, auth, acteur, d.get('elements'), cle)
    if reste == 'x117/annuler':
        return annuler(desk, auth, acteur, d.get('id'), cle)
    if reste == 'x117/nouveau':
        return nouveau(desk, auth, acteur, s, p, str(d.get('sorte') or ''), d.get('nom'), cle)
    if reste == 'x117/convertir':
        return convertir(desk, auth, acteur, s, p, str(d.get('vers') or ''), cle)
    if reste == 'x117/partager':
        return partager(desk, auth, acteur, s, p, d.get('jours'), d.get('mot_de_passe'), cle)
    if reste == 'x117/retirer-lien':
        return retirer_lien(desk, auth, acteur, s, p, d.get('partage'), cle)
    if reste == 'x117/restaurer':
        return restaurer(desk, auth, acteur, s, d.get('ids'), cle)
    if reste == 'x117/preparer-suppression':
        return preparer_suppression(desk, auth, acteur, s, d.get('ids'), interactif=True)
    if reste == 'x117/supprimer-definitivement':
        return supprimer_definitivement(desk, auth, acteur, s, d.get('jeton'), d.get('mot'), cle, interactif=True)
    if reste == 'x117/verifie':
        from . import intentions56118 as I
        return I.verifie(desk, F._acteur(acteur)[0], d.get('id'), cle)
    return regler(desk, acteur, d.get('avocats'), cle)


# ------------------------------------------------------------------------------------------------------------------- composant et pages
def config(desk, auth, acteur, prefix, mode, racine='', chemin='', dossier=None, sources_=None):
    """Réglages du composant (rendus dans ``data-x117-config``) : routes, sources, racine affichée, droits utiles à l'affichage (le serveur
    les refait tous), adresses des éditeurs existants (WordCraft, Word du poste, éditeurs Craft)."""
    toutes = sources_ if sources_ is not None else F.sources(desk, auth, acteur)
    out = {'api': prefix + '/api440/' + 'm56103/fichiers/', 'prefix': prefix, 'mode': mode,
           'sources': [{'id': i, 'libelle': s.libelle, 'genre': genre(s)} for i, s in toutes.items()],
           'source': 'nextcloud' if 'nextcloud' in toutes else (next(iter(toutes), '')), 'racine': racine, 'chemin': chemin or racine,
           'dossier': dossier or None, 'poste': bool(F.poste(auth)), 'role': acteur[1],
           'suppression_definitive': peut_supprimer_definitivement(desk, acteur[1]),
           'explorateur': prefix + '/fichiers', 'fiche': prefix + '/dossier?vue=fichiers&sous=repertoire&id=', 'document': prefix + '/documents/edit',
           'apercu': prefix + '/dossier/apercu', 'deux_volets': prefix + '/fichiers?volets=2', 'signature': prefix + '/static/v56117-signature.js',
           'lien_jours': LIEN_JOURS_DEFAUT, 'lien_max': LIEN_JOURS_MAX,
           'm5689': prefix + '/api440/m5689/'}   # 5.6.122 (CJ6, R29) : « Ajouter au bordereau » (registre des pièces du dossier)
    try:   # 5.6.118 (lot P) : formats de conversion possibles maintenant (Pandoc, LibreOffice) et analyse des archives ZIP
        from . import conversion56118
        out['conversion118'] = conversion56118.capacites(desk)
        out['archives118'] = prefix + '/api440/m56118/archives/'
    except Exception:   # noqa: BLE001 — sans ces capacités, le menu garde les conversions de la 5.6.117
        pass
    try:
        from . import wordcraft56108
        l = wordcraft56108.liens(desk, auth, prefix, 'nextcloud', 'x.docx', acteur[1])
        out['editeur'] = {'wordcraft': prefix + '/editeur/wordcraft' if l.get('wordcraft_url') else '',
                          'traitement': prefix + '/editeur/traitement' if l.get('traitement_url') else ''}
    except Exception:   # noqa: BLE001 — sans éditeur : « Ouvrir avec » propose le reste
        out['editeur'] = {}
    try:
        from . import craft56109
        out['craft'] = craft56109.config_fichiers(desk, prefix, acteur[1]) or {}
    except Exception:   # noqa: BLE001
        out['craft'] = {}
    return out


def statiques(prefix):
    return ('<link rel="stylesheet" href="%s/static/v56117-explorateur.css"><script defer src="%s/static/v56117-explorateur.js"></script>') % (
        _e(prefix), _e(prefix))


def _e(v):
    from html import escape
    return escape(str(v), quote=True)


def composant_html(cfg, repli='', titre='Explorateur de fichiers', titre_niveau=0):
    """Emplacement du composant. ``repli`` : contenu lisible sans script (le tableau du répertoire dans un dossier), remplacé au chargement."""
    entete = ('<h1 class="x117-titre" id="x117-titre">%s</h1>' % _e(titre)) if titre_niveau == 1 else ''
    return ('<section class="x117 x117-%s" data-x117-config="%s" aria-label="%s">%s<div class="x117-repli" data-x117-repli>%s</div></section>') % (
        _e(cfg['mode']), _e(json.dumps(cfg, ensure_ascii=False)), _e(titre), entete, repli)


def page_html(desk, auth, acteur, prefix):
    """Page « Explorateur de fichiers » (``/fichiers``) : le composant sur tout le répertoire des dossiers du cabinet. La présentation à
    deux volets de la 5.6.103 reste à ``/fichiers?volets=2`` (« Afficher deux volets »)."""
    from . import fichiers_web56103 as W
    toutes = F.sources(desk, auth, acteur)
    cfg = config(desk, auth, acteur, prefix, 'cabinet', sources_=toutes)
    if not toutes:
        repli = ('<p class="x117-alerte" role="status">Aucun stockage de fichiers n’est configuré : renseignez Nextcloud dans '
                 '<a href="%s/guide-installation?etape=stockage">le guide d’installation</a>.</p>') % _e(prefix)
    else:
        repli = '<p class="x117-attente" role="status">Chargement de l’explorateur… (cette page demande JavaScript ; ' \
                '<a href="%s">présentation à deux volets</a>)</p>' % _e(cfg['deux_volets'])
    poste = W._poste_html(desk) if 'local' in toutes else ''
    return ('<div class="x117-page">%s%s%s</div>') % (composant_html(cfg, repli, titre_niveau=1), AIDE_PAGE % _e(cfg['deux_volets']), poste)


AIDE_PAGE = ('<details class="x117-aide-page"><summary>Aide de l’explorateur</summary><ul>'
             '<li>Barre d’actions, clic droit et raccourcis : Ouvrir (Entrée), Ouvrir avec, Nouveau, Renommer (F2), Copier (Ctrl+C), Couper (Ctrl+X), '
             'Coller (Ctrl+V), Déplacer vers…, Supprimer (Suppr, vers la corbeille), Annuler (Ctrl+Z), Compresser en .zip, Extraire, Convertir, '
             'Partager par lien, Signer électroniquement, Propriétés.</li>'
             '<li>Cochez les éléments, ou Maj+clic pour une plage et Ctrl+clic pour en ajouter ; glissez-les sur un dossier pour les déplacer.</li>'
             '<li>Chercher : dans le dossier affiché et ses sous-dossiers. Retour arrière remonte d’un niveau.</li>'
             '<li>Corbeille (en bas de l’arborescence) : Restaurer ; la suppression définitive demande deux confirmations.</li>'
             '<li><a href="%s">Afficher deux volets</a> : présentation à deux volets, utile pour copier d’un dossier à l’autre.</li></ul></details>')


def vue_dossier_html(desk, auth, acteur, prefix, m, base, rel, table_html):
    """Vue « Par répertoire » d'un dossier : le composant limité au répertoire du dossier ; sans script, ``table_html`` (tableau trié par le
    serveur) reste affiché tel quel."""
    try:
        toutes = F.sources(desk, auth, acteur)
        if 'nextcloud' not in toutes or not base:
            return table_html
        racine = clean_path(base)
        chemin = clean_path(racine + ('/' + rel if rel else ''))
        cfg = config(desk, auth, acteur, prefix, 'dossier', racine=racine, chemin=chemin,
                     dossier={'id': str(m['id']), 'libelle': _libelle_dossier(m)}, sources_=toutes)
        cfg['source'] = 'nextcloud'
    except Exception:   # noqa: BLE001 — l'explorateur ne bloque jamais la vue : tableau du serveur
        return table_html
    return statiques(prefix) + composant_html(cfg, table_html, titre='Fichiers du dossier')


def carte_html(desk, prefix):
    """Paramètres › Données et conservation (administrateur) : suppression définitive depuis la corbeille de l'explorateur."""
    actif = bool(desk.settings(REGLAGE_AVOCATS, False))
    return ('<section class="ax-card" id="x117-reglage"><h3>Corbeille de l’explorateur de fichiers</h3>'
            '<p class="ax-muted">Supprimer depuis l’explorateur envoie toujours à la corbeille. La suppression définitive se fait seulement depuis '
            'la corbeille, avec deux confirmations (liste des éléments, puis le mot SUPPRIMER). Elle n’est jamais proposée à l’IA, aux agents, aux '
            'tâches programmées ni aux règles, et AxiorHub ne vide jamais une corbeille de lui-même.</p>'
            '<form class="d97-form" data-d97-api="m56103/fichiers/x117/reglage"><input type="hidden" name="cle" value="%s">'
            '<label class="d97-case"><input type="checkbox" name="avocats"%s> Les avocats peuvent aussi supprimer définitivement '
            '(par défaut : l’administrateur seul)</label> <button class="ax-btn ghost" type="submit">Enregistrer</button>'
            '<span class="d97-statut" role="status" aria-live="polite"></span></form></section>') % (secrets.token_hex(16), ' checked' if actif else '')


def statiques_types():
    return {'/static/v56117-explorateur.js': 'text/javascript', '/static/v56117-explorateur.css': 'text/css'}
