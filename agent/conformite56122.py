"""5.6.122 (lot RW4, cahier 5.6.122 « Rédiger à deux sur le document Word ») : contrôle daté et sourcé des CGV consommateurs.

Demande de l'avocat (2026-12-13) : « vérifie que la clause sur le délai de rétractation est conforme à ce jour au Code de la consommation »,
« vérifie que le formulaire de rétractation est bien en annexe des CGV et, le cas échéant, ajoute-le dans sa dernière version ».

- **Jamais de mémoire du modèle** : chaque contrôle s'appuie sur une copie datée d'un texte officiel (``data/sources_conso56122.json`` :
  identifiant Légifrance, entrée en vigueur, date de consultation, empreinte SHA-256). Une copie absente, altérée (empreinte) ou pas encore en
  vigueur rend le contrôle « non vérifié », jamais « conforme ». Au-delà de ``REVERIFIER_APRES`` jours depuis la consultation, le résultat
  invite à revérifier le texte avant signature.
- **Règles déterministes** pour les points binaires (délai de quatorze jours, point de départ, formulaire type présent et complet,
  fonctionnalité de rétractation en ligne depuis le 19 juin 2026, remboursement, exceptions, encadré des garanties légales, médiateur) ;
  aucun appel au modèle, le plus petit modèle local suffit donc.
- **Propositions** : le formulaire type et l'encadré des garanties légales sont proposés mot pour mot depuis la copie datée ; rien n'est
  écrit dans le document sans la décision de l'avocat (éditeur intégré, complément Word : modifications suivies).
- Le résultat dit ce qui est conforme, ce qui manque, ce qui est à vérifier par l'avocat et ce qui n'a pu être vérifié.
"""
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import unicodedata

SOURCES = Path(__file__).resolve().parent / 'data' / 'sources_conso56122.json'
REVERIFIER_APRES = 30
ETATS = ('conforme', 'non_conforme', 'incomplet', 'manquant', 'a_verifier', 'sans_objet', 'non_verifie')
LIBELLES = {'conforme': 'Conforme', 'non_conforme': 'Non conforme', 'incomplet': 'Incomplet', 'manquant': 'Manquant',
            'a_verifier': 'À vérifier par l’avocat', 'sans_objet': 'Sans objet', 'non_verifie': 'Non vérifié (texte officiel indisponible)'}
FORMULAIRE = 'C. consom., annexe à l’art. R. 221-1'
ENCADRE = 'C. consom., annexe à l’art. D. 211-2 (A)'
_CACHE = {}


def _plat(texte):
    t = unicodedata.normalize('NFKD', str(texte or '').replace('’', "'").replace(' ', ' ')).encode('ascii', 'ignore').decode('ascii').lower()
    return re.sub(r'\s+', ' ', t).strip()


def textes(chemin=None):
    """Copies datées, vérifiées par leur empreinte ; une copie altérée est écartée (elle ne sert à aucun contrôle)."""
    chemin = Path(chemin or SOURCES)
    cle = (str(chemin), chemin.stat().st_mtime if chemin.exists() else 0)
    if cle in _CACHE:
        return _CACHE[cle]
    out = {}
    try:
        doc = json.loads(chemin.read_text(encoding='utf-8'))
        for t in doc.get('textes') or []:
            if hashlib.sha256(str(t.get('text') or '').encode('utf-8')).hexdigest() == t.get('sha256'):
                out[t['id']] = t
    except (OSError, ValueError, KeyError, TypeError):
        out = {}
    _CACHE.clear()
    _CACHE[cle] = out
    return out


def _source(sources, ident, jour):
    t = sources.get(ident)
    if not t:
        return None
    try:
        if date.fromisoformat(t['from']) > jour or (t.get('until') and date.fromisoformat(t['until']) <= jour):
            return None
    except ValueError:
        return None
    return {'id': t['id'], 'titre': t.get('titre', ''), 'url': t.get('url', ''), 'en_vigueur_depuis': t['from'], 'consulte_le': t.get('consulte_le', ''),
            'relu_par': t.get('reviewed_by', '')}


# ------------------------------------------------------------------------------------------------ repérages dans le document
NOMBRES = {'sept': 7, 'huit': 8, 'dix': 10, 'quinze': 15, 'trente': 30, 'quatorze': 14, 'vingt': 20}
JOURS = re.compile(r'\b(\d{1,3}|sept|huit|dix|quatorze|quinze|vingt|trente)\s*\(?\d{0,3}\)?\s*jours?\b')
FRAGMENTS_FORMULAIRE = (('titre', 'formulaire de retractation'), ('notification', 'vous notifie/notifions (*) par la presente ma/notre (*) retractation'),
                        ('objet', 'portant sur la vente du bien (*)/pour la prestation de services (*)'), ('dates', 'commande le (*)/recu le (*)'),
                        ('nom', 'nom du (des) consommateur(s)'), ('adresse', 'adresse du (des) consommateur(s)'),
                        ('signature', 'signature du (des) consommateur(s)'), ('rayez', 'rayez la mention inutile'))
FRAGMENTS_ENCADRE = ('deux ans a compter de la delivrance du bien', 'garantie legale de conformite', 'vices caches', 'l. 217-1 a l. 217-32')


def _phrases_retractation(texte):
    """Paragraphes qui traitent de la rétractation (le délai et le remboursement peuvent être dans des phrases voisines)."""
    return [p for p in (_plat(x) for x in str(texte or '').split('\n')) if 'retract' in p]


def nature(plat):
    """(biens, services) devinés du texte ; l'appelant peut les imposer."""
    biens = bool(re.search(r'\b(livraison|livre[rs]?|biens?|produits?|marchandises?|colis)\b', plat))
    services = bool(re.search(r'\b(prestations? de services?|fourniture de services?|abonnements?)\b', plat))   # « service client » n'en est pas
    return biens, services


def controler_cgv(texte, aujourd_hui=None, biens=None, services=None, en_ligne=None, sources=None):
    """Contrôle des CGV consommateurs (vente à distance ou hors établissement). Aucun effet, aucun modèle."""
    jour = aujourd_hui or date.today()
    src = textes() if sources is None else sources
    plat = _plat(texte)
    sans_officiel = plat
    for ident in (FORMULAIRE, ENCADRE):   # les textes officiels repris parlent de biens ET de services : ils ne disent rien du contrat
        for ligne in str((src.get(ident) or {}).get('text') or '').split('\n'):
            ligne = _plat(ligne)
            if len(ligne) > 12:
                sans_officiel = sans_officiel.replace(ligne, ' ')
    devine_b, devine_s = nature(sans_officiel)
    biens = devine_b if biens is None else bool(biens)
    services = devine_s if services is None else bool(services)
    retr = _phrases_retractation(texte)
    retr_txt = ' '.join(retr)
    out = []

    def controle(ident, intitule, etat, detail, refs, proposition=None):
        sources_ok = [s for s in (_source(src, r, jour) for r in refs) if s]
        if len(sources_ok) < len(refs) and etat not in ('sans_objet',):
            etat, detail = 'non_verifie', detail + ' Texte officiel de référence indisponible ou pas en vigueur à cette date : rien n’est affirmé.'
        item = {'id': ident, 'intitule': intitule, 'etat': etat, 'libelle': LIBELLES[etat], 'detail': detail, 'sources': sources_ok}
        if proposition and etat in ('manquant', 'incomplet'):
            item['proposition'] = proposition
        out.append(item)

    # 1. existence et délai de quatorze jours (L. 221-18), conséquence d'une information absente (L. 221-20)
    if not retr:
        controle('delai', 'Droit de rétractation et délai de quatorze jours', 'manquant',
                 'Aucune clause ne traite du droit de rétractation. Sans cette information, le délai est prolongé de douze mois (L. 221-20).',
                 ['C. consom., art. L. 221-18', 'C. consom., art. L. 221-20'])
    else:
        delais = [m.group(1) for m in JOURS.finditer(retr_txt)]
        valeurs = {int(d) if d.isdigit() else NOMBRES.get(d, 0) for d in delais}
        if 14 in valeurs and not (valeurs - {14, 30}):
            controle('delai', 'Délai de rétractation de quatorze jours', 'conforme', 'La clause prévoit un délai de quatorze jours.',
                     ['C. consom., art. L. 221-18'])
        elif valeurs - {14, 30}:
            controle('delai', 'Délai de rétractation de quatorze jours', 'non_conforme',
                     'Délai lu dans la clause : %s jours ; la loi prévoit quatorze jours.' % ', '.join(str(v) for v in sorted(valeurs - {14, 30})),
                     ['C. consom., art. L. 221-18'])
        else:
            controle('delai', 'Délai de rétractation de quatorze jours', 'a_verifier', 'La clause parle de rétractation sans délai chiffré lisible.',
                     ['C. consom., art. L. 221-18'])
    # 2. point de départ du délai (L. 221-18, 1° et 2°)
    if retr:
        manque = []
        if biens and not re.search(r'reception|recoit|prend physiquement possession|livraison', retr_txt):
            manque.append('pour les biens : la réception du bien')
        if services and not re.search(r'conclusion du contrat', retr_txt):
            manque.append('pour les services : la conclusion du contrat')
        controle('depart', 'Point de départ du délai', 'incomplet' if manque else 'conforme',
                 ('Point de départ à préciser — ' + ' ; '.join(manque) + '.') if manque else 'Le point de départ du délai est indiqué.',
                 ['C. consom., art. L. 221-18'])
    # 3. formulaire type (L. 221-5, 7° ; R. 221-1 et son annexe)
    presents = [k for k, f in FRAGMENTS_FORMULAIRE if f in plat and k != 'titre']     # un simple renvoi « au formulaire » n'est pas le formulaire
    absents = [k for k, f in FRAGMENTS_FORMULAIRE if f not in plat]
    officiel = (src.get(FORMULAIRE) or {}).get('text', '')
    prop = {'type': 'annexe', 'titre': 'Annexe — Modèle de formulaire de rétractation', 'texte': officiel, 'source': FORMULAIRE} if officiel else None
    if not presents:
        controle('formulaire', 'Formulaire type de rétractation en annexe', 'manquant',
                 ('Les CGV renvoient à un formulaire de rétractation qui n’y figure pas' if 'titre' not in absents else
                  'Le formulaire type de rétractation ne figure pas dans le document') + ' : il doit être fourni (L. 221-5, 7°).',
                 ['C. consom., art. L. 221-5', 'C. consom., art. R. 221-1', FORMULAIRE], prop)
    elif absents:
        controle('formulaire', 'Formulaire type de rétractation en annexe', 'incomplet',
                 'Formulaire présent mais incomplet par rapport au modèle officiel (mentions absentes : %s).' % ', '.join(absents),
                 ['C. consom., art. L. 221-5', 'C. consom., art. R. 221-1', FORMULAIRE], prop)
    else:
        en_annexe = bool(re.search(r'annexe[^.]{0,80}formulaire|formulaire[^.]{0,80}annexe', plat))
        controle('formulaire', 'Formulaire type de rétractation en annexe', 'conforme' if en_annexe else 'a_verifier',
                 'Toutes les mentions du modèle officiel sont présentes' + ('' if en_annexe else ' ; vérifiez qu’il figure bien en annexe et que les CGV y renvoient') + '.',
                 ['C. consom., art. L. 221-5', 'C. consom., art. R. 221-1', FORMULAIRE])
    # 4. fonctionnalité de rétractation en ligne (L. 221-21, troisième alinéa, depuis le 19 juin 2026)
    mention = bool(re.search(r'fonctionnalite[^.]{0,120}retract|retract[^.]{0,120}(fonctionnalite|en ligne)', plat))
    if en_ligne is False:
        controle('fonctionnalite', 'Fonctionnalité de rétractation en ligne', 'sans_objet', 'Contrat non conclu au moyen d’une interface en ligne.',
                 ['C. consom., art. L. 221-21'])
    elif mention:
        controle('fonctionnalite', 'Fonctionnalité de rétractation en ligne', 'conforme',
                 'Les CGV mentionnent la rétractation en ligne. Vérifiez sur le site son accès facile, direct et permanent.', ['C. consom., art. L. 221-21'])
    else:
        controle('fonctionnalite', 'Fonctionnalité de rétractation en ligne', 'manquant' if en_ligne else 'a_verifier',
                 'Pour un contrat conclu au moyen d’une interface en ligne, une fonctionnalité gratuite de rétractation est obligatoire depuis le 19 juin '
                 '2026 et son existence et son emplacement font partie de l’information précontractuelle (L. 221-5, 7°). Les contrats en cours au '
                 '19 juin 2026 restent régis par les textes antérieurs.', ['C. consom., art. L. 221-21', 'C. consom., art. L. 221-5'])
    # 5. remboursement sous quatorze jours (L. 221-24)
    remb = [p for p in retr if 'rembours' in p]
    if retr:
        ok = any(re.search(r'quatorze|\b14\b', p) for p in remb)
        controle('remboursement', 'Remboursement sous quatorze jours', 'conforme' if ok else ('a_verifier' if remb else 'manquant'),
                 'Le remboursement sous quatorze jours est prévu.' if ok else ('La clause parle du remboursement sans délai de quatorze jours lisible.'
                                                                                 if remb else 'Les effets de la rétractation (remboursement) ne sont pas décrits.'),
                 ['C. consom., art. L. 221-24'])
    # 6. exceptions (L. 221-5, 10° ; L. 221-28)
    exc = bool(re.search(r'l\.? ?221-28|ne (beneficie|peut) pas[^.]{0,60}retractation|exclu[^.]{0,60}retractation|droit de retractation ne (peut|s.applique)', plat))
    controle('exceptions', 'Cas où le droit de rétractation n’existe pas', 'conforme' if exc else 'a_verifier',
             'Les exceptions sont mentionnées ; vérifiez qu’elles correspondent aux produits vendus.' if exc else
             'Aucune exception mentionnée : à vérifier selon les produits ou services (biens personnalisés, denrées périssables, contenus numériques…).',
             ['C. consom., art. L. 221-28', 'C. consom., art. L. 221-5'])
    # 7. encadré des garanties légales (D. 211-2 et son annexe), pour la vente de biens
    if biens:
        n = sum(1 for f in FRAGMENTS_ENCADRE if f in plat)
        enc = (src.get(ENCADRE) or {}).get('text', '')
        p7 = {'type': 'encadre', 'titre': 'Garanties légales', 'texte': enc, 'source': ENCADRE} if enc else None
        controle('encadre', 'Encadré des garanties légales', 'conforme' if n == len(FRAGMENTS_ENCADRE) else ('incomplet' if n else 'manquant'),
                 'Encadré conforme au modèle annexé.' if n == len(FRAGMENTS_ENCADRE) else 'Les CGV de vente de biens doivent comporter l’encadré du modèle annexé à '
                 'l’article D. 211-2 (garantie légale de conformité, vices cachés).', ['C. consom., art. D. 211-2', ENCADRE], p7)
    # 8. médiateur de la consommation (L. 221-5, 6°)
    controle('mediateur', 'Médiateur de la consommation', 'conforme' if 'mediat' in plat else 'manquant',
             'Le recours au médiateur est mentionné ; vérifiez ses coordonnées.' if 'mediat' in plat else 'La possibilité de recourir à un médiateur de la consommation n’est pas mentionnée.',
             ['C. consom., art. L. 221-5'])
    consultes = sorted({s['consulte_le'] for c in out for s in c['sources'] if s.get('consulte_le')})
    vieux = [c for c in consultes if (jour - date.fromisoformat(c)).days > REVERIFIER_APRES]
    compte = {e: sum(1 for c in out if c['etat'] == e) for e in ETATS}
    return {'controles': out, 'compte': compte, 'biens': biens, 'services': services, 'date_du_controle': jour.isoformat(),
            'textes_consultes_le': consultes,
            'reverifier': ('Textes officiels consultés le %s : revérifiez-les sur Légifrance avant signature.' % ', '.join(vieux)) if vieux else '',
            'mention': 'Contrôle automatique de points précis, à relire par l’avocat ; il ne remplace pas l’analyse juridique des CGV.'}


def resume(resultat):
    c = resultat['compte']
    morceaux = ['%d %s' % (c[e], LIBELLES[e].lower()) for e in ETATS if c.get(e)]
    return 'Contrôle des CGV consommateurs : ' + ', '.join(morceaux) + '.'


# ------------------------------------------------------------------------------------------------ reconnaître la demande
VERIFIER = re.compile(r'\b(verifi\w*|control\w*|conform\w*|check\w*)\b')
SUJET = re.compile(r'retract|formulaire|cgv|conditions generales|garantie legale|code de la consommation|consommat')


def demande_de_controle(instruction):
    """Vrai pour « vérifie que la clause de rétractation est conforme… », « vérifie que le formulaire est en annexe… »."""
    p = _plat(instruction)
    return bool(VERIFIER.search(p) and SUJET.search(p))


def demande_ajout_formulaire(instruction):
    p = _plat(instruction)
    return 'formulaire' in p and bool(re.search(r'\b(ajoute\w*|insere\w*|annex\w*|le cas echeant)\b', p))
