"""5.6.129 (lot DE) : déontologie et sécurité dans Paramètres — section « Déontologie » (DE1) et modèle de contrat de sous-traitance (DE2).

**DE1** — section en lecture seule : pour chaque juridiction couverte (France, Allemagne, Espagne, Canada — Québec et autres provinces —,
Angleterre et pays de Galles) et pour chaque thème (secret professionnel, conservation, sous-traitance, IA), le texte applicable et ce
qu'AxiorHub fait concrètement pour le respecter. Règles de rédaction :

- chaque référence porte la source sur laquelle elle a été vérifiée (``source``) ; une référence qui n'a pas pu l'être sur une source
  officielle porte ``verifie=False`` et s'affiche suivie de « [à vérifier] » ; aucune affirmation sans référence ;
- l'objet d'un texte est PARAPHRASÉ (jamais de citation longue) ;
- « ce que fait AxiorHub » ne décrit que des fonctions présentes dans le code (module cité entre parenthèses dans ``MESURES``) ;
- rien ici ne vaut avis juridique : aide à relire et à valider par le cabinet ;
- décision du cabinet (5.6.113) : aucune mention fondée sur une obligation de transparence du règlement européen sur l'IA.

**DE2** — modèle de contrat de sous-traitance (article 28 du RGPD) et sa variante allemande (prestataires des avocats, § 43e BRAO),
sur le modèle des documents RGPD de la 5.6.113 (``rgpd56113``) : modèles à marqueurs ``{{…}}`` dans ``agent/modeles56129/``, remplis
par ``dpa_markdown(reglages, variante)`` — fonction PURE qui ne prend qu'un dictionnaire de réglages — ; ``reglages_cabinet(desk)`` lit
les réglages réels (nom du cabinet, services externes activés, transferts, durées, mesures) sans jamais bloquer : un réglage illisible
reste « à compléter ». Markdown ou Word (générateur Word existant). Téléchargement réservé à l'administrateur, journalisé sans contenu.
"""
from datetime import datetime
from html import escape as e
import json
from pathlib import Path
import re
from urllib.parse import quote

from .common import Stop

PREFIXE = 'm56129/deontologie/'
ROLES = ('administrateur', 'avocat', 'collaborateur', 'assistant')
MODELES = Path(__file__).resolve().parent / 'modeles56129'
DPA = {'ue': ('DPA-RGPD.md', 'contrat-de-sous-traitance-rgpd', 'fr'), 'de': ('DPA-BRAO-DE.md', 'auftragsverarbeitung-43e-brao', 'de')}
A_VERIFIER = '[à vérifier]'
A_COMPLETER = {'fr': '[à compléter]', 'de': '[zu ergänzen]'}
DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
THEMES = (('secret', 'Secret professionnel'), ('conservation', 'Conservation'), ('sous_traitance', 'Sous-traitance'), ('ia', 'Intelligence artificielle'))

# Sources consultées (22 décembre 2026) — libellés réutilisés dans les références.
LEGIFRANCE = 'Légifrance, version en vigueur (lue par Justicelibre, 22/12/2026)'
RIN_CNB = 'RIN consolidé publié par le CNB au 5/11/2026 (version non officielle : font foi les décisions publiées au JO), lu par Justicelibre'
EURLEX = 'EUR-Lex, version consolidée (lue par EULEX et Justicelibre, 22/12/2026)'
CNB_SITE = 'site du CNB (cnb.avocat.fr), titre du document vérifié le 22/12/2026 ; contenu à relire par le cabinet'
GII = 'Gesetze im Internet, version consolidée (lue par EULEX, 22/12/2026)'
BOE = 'BOE, texte consolidé (lu par Fontes, 22/12/2026 ; seul le BOE publié fait foi)'
LEGISQC = 'LégisQuébec, version en vigueur (lue par LibreJustice, 22/12/2026)'
SRA = 'site de la SRA (sra.org.uk), Code of Conduct for Solicitors, lu le 22/12/2026'
LEGGOVUK = 'legislation.gov.uk, version en vigueur (lue par Fontes, 22/12/2026)'


def _r(texte, objet, source='', verifie=True):
    return {'texte': texte, 'objet': objet, 'source': source, 'verifie': bool(verifie and source)}


# ------------------------------------------------------------------------------------------------ ce que fait AxiorHub (code réel)
# Chaque mesure nomme le module qui la porte ; ne rien ajouter ici qui ne soit pas dans le code.
MESURES = {
    'secret': (
        'Installé chez le cabinet (poste ou serveur) ; aucune donnée transmise à l’éditeur du logiciel, ni télémétrie ni compte en ligne '
        '(docs/CONFIDENTIALITE.md).',
        'Comptes nominatifs, rôles (administrateur, avocat, collaborateur, assistant), dossiers réservés cloisonnés (membres5650).',
        'Mots de passe et clés dans un coffre local chiffré, jamais dans les journaux (vault567).',
        'Journal d’audit chaîné par empreintes et scellé par une clé locale du cabinet : une entrée modifiée ou retirée est signalée '
        '(sceau56128).',
        'Double authentification facultative, que le cabinet peut exiger (SECURITY.md).',
    ),
    'conservation': (
        'Durées de conservation indicatives par catégorie, réglables par l’administrateur (Paramètres › Données et conservation) ; '
        'AxiorHub signale l’échéance et ne supprime rien sans décision confirmée ; les dossiers et leurs pièces ne sont jamais proposés à '
        'la suppression (conservation56113).',
        'Export intégral du cabinet en formats ouverts (JSON, CSV) avec manifeste d’empreintes SHA-256 (export5688).',
        'Sauvegarde automatique chiffrée, état affiché dans « Nos garanties » (sauvegarde5688, garanties56122).',
    ),
    'sous_traitance': (
        'Liste des services externes activés (usage, données transmises, localisation indicative) reprise dans le registre des traitements '
        '(rgpd56113).',
        'Journal des envois vers l’extérieur : date, service, volume, pseudonymisé ou non — jamais le contenu (sorties56113).',
        'Passerelle unique des appels sortants ; en mode local strict, seules passent les destinations du cabinet, les sources publiques '
        'déclarées et la mise à jour (passerelle5689).',
        'Modèle de contrat de sous-traitance rempli avec les réglages du cabinet, ci-dessous (deontologie56129).',
    ),
    'ia': (
        'Modèle d’IA local par défaut ; une IA externe ne s’active que par l’administrateur (ai_gateway, CONFIDENTIALITE.md).',
        'Pseudonymisation réversible de tout texte adressé à une IA non locale, avec aperçu de ce qui part ; la table de correspondance '
        'reste en mémoire le temps de la requête (pseudo540).',
        'Niveau de confidentialité de chaque demande calculé localement et comparé au niveau validé pour le fournisseur ; au-delà, '
        'l’envoi demande une confirmation (confidentialite56122).',
        'Rien n’est envoyé sans geste : AxiorHub dépose des brouillons que l’avocat relit et valide, sous sa responsabilité éditoriale '
        '(SECURITY.md ; seule exception décidée par le cabinet : le message d’absence, sieve56127).',
    ),
}

# Mesures propres à une juridiction (toujours adossées au code).
MESURES_PROPRES = {
    'FR': {'secret': ('Correspondances entre avocats reconnues comme confidentielles : lisibles par l’avocat, marquées « confidentiel — '
                      'usage interne », jamais citées comme source d’un document destiné à un tiers (confidentiel5664).',),
           'ia': ('Enregistrement d’une réunion ou d’une traduction en direct seulement après la case « Les participants ont été informés » '
                  '(reunions56113).',)},
    'DE': {'sous_traitance': ('Variante allemande du contrat (§ 43e BRAO) : engagement de discrétion en forme texte, rappel des suites '
                              'pénales, accès limité au nécessaire, sous-traitants ultérieurs engagés de même (deontologie56129).',),
           'conservation': ('Durée des dossiers à régler par l’administrateur sur l’obligation du § 50 BRAO (Données et conservation).',)},
    'ES': {'ia': ('La case « Les participants ont été informés » couvre l’avertissement préalable à un enregistrement ; l’accord de chaque '
                  'participant reste à recueillir par l’avocat (reunions56113).',)},
    'CA': {'sous_traitance': ('Profil québécois : fiche de gouvernance, ententes écrites avec les fournisseurs, flux non examinés fermés, '
                              'registre des incidents (loi25_56120).',),
           'ia': ('Profil québécois : IA externe fermée par défaut, ouverte seulement avec une évaluation des facteurs relatifs à la vie '
                  'privée signée et favorable (loi25_56120).',)},
    'GB': {'secret': ('Pack de droit « GB-EAW » : délais de procédure, taxes et jours fériés tirés des textes officiels, non relus par un avocat du '
                          'pays (packs56121, delais132).',)},
}

JURIDICTIONS = (
    {'code': 'FR', 'nom': 'France', 'refs': {
        'secret': (
            _r('Loi n° 71-1130 du 31 décembre 1971, art. 66-5', 'consultations, correspondances avec le client et entre confrères (hors mention '
               '« officielle »), notes d’entretien et pièces du dossier sont couvertes par le secret', LEGIFRANCE),
            _r('Décret n° 2023-552 du 30 juin 2023 (code de déontologie des avocats), art. 4', 'secret d’ordre public, général, absolu et '
               'illimité dans le temps', LEGIFRANCE),
            _r('Règlement intérieur national (RIN), art. 2.1 à 2.3', 'le secret vaut sur tout support, y compris électronique, couvre le nom '
               'des clients et l’agenda ; l’avocat le fait respecter par son personnel et par toute personne qui coopère avec lui', RIN_CNB),
            _r('Code pénal, art. 226-13', 'la révélation d’une information secrète par son dépositaire est un délit', LEGIFRANCE)),
        'conservation': (
            _r('Code civil, art. 2225', 'l’action en responsabilité contre l’avocat, y compris pour perte des pièces, se prescrit par cinq ans '
               'à compter de la fin de sa mission', LEGIFRANCE),
            _r('RGPD, art. 5, § 1, e)', 'données conservées sous forme identifiante pas plus longtemps que nécessaire', EURLEX)),
        'sous_traitance': (
            _r('RGPD, art. 28', 'contrat écrit avec le sous-traitant : instructions documentées, confidentialité, sécurité, sous-traitants '
               'ultérieurs autorisés, restitution ou suppression, audits', EURLEX),
            _r('RIN, art. 2.3', 'le secret s’impose à toute personne qui coopère avec l’avocat ; il répond des violations', RIN_CNB),
            _r('CNB, guide pratique RGPD à destination des avocats (2023)', 'repères du CNB sur la conformité RGPD du cabinet', verifie=False)),
        'ia': (
            _r('RGPD, art. 32', 'mesures de sécurité adaptées au risque, dont la pseudonymisation et le chiffrement', EURLEX),
            _r('CNB, guide pratique « La déontologie et l’intelligence artificielle »', 'repères déontologiques du CNB pour l’usage de l’IA',
               CNB_SITE),
            _r('CNB, guide pratique « Utilisation des systèmes d’intelligence artificielle générative » (2024)', 'cas d’usage, risques et '
               'précautions pour l’IA générative en cabinet', CNB_SITE))}},
    {'code': 'DE', 'nom': 'Allemagne', 'refs': {
        'secret': (
            _r('BRAO, § 43a, al. 2', 'devoir de discrétion sur tout ce qui est connu dans l’exercice ; le personnel s’y engage en forme texte, '
               'informé des suites pénales', GII),
            _r('StGB, § 203 (al. 1, n° 3 ; al. 3 et 4)', 'révélation punissable d’un secret confié à l’avocat ; communication permise aux '
               'personnes qui concourent à son activité, si nécessaire ; défaut d’engagement de ces personnes punissable', GII),
            _r('BORA, § 2', 'règles professionnelles de la discrétion', verifie=False)),
        'conservation': (
            _r('BRAO, § 50, al. 1', 'dossiers (Handakten) conservés six ans à compter de la fin de l’année où le mandat a pris fin, y compris '
               'sous forme électronique (al. 4)', GII),
            _r('DSGVO (RGPD), art. 5, § 1, e)', 'limitation de la conservation', EURLEX)),
        'sous_traitance': (
            _r('BRAO, § 43e', 'accès d’un prestataire aux secrets seulement si nécessaire ; contrat en forme texte avec engagement de discrétion '
               'et rappel des suites pénales ; prestataire à l’étranger : protection comparable ; service lié à un seul mandat : accord du client',
               GII),
            _r('DSGVO (RGPD), art. 28', 'contrat de sous-traitance', EURLEX)),
        'ia': (
            _r('BRAO, § 43e, appliqué à un fournisseur d’IA externe', 'qualification d’un fournisseur d’IA comme prestataire au sens du § 43e',
               verifie=False),
            _r('BRAK, indications sur l’usage de l’IA par les avocats', 'repères de la chambre fédérale des avocats', verifie=False),
            _r('DSGVO (RGPD), art. 32', 'pseudonymisation et chiffrement parmi les mesures de sécurité', EURLEX))}},
    {'code': 'ES', 'nom': 'Espagne', 'refs': {
        'secret': (
            _r('Ley Orgánica 6/1985 del Poder Judicial (LOPJ), art. 542.3', 'l’avocat garde le secret de tout ce qu’il apprend dans son activité '
               'et ne peut être contraint d’en témoigner', BOE),
            _r('Estatuto General de la Abogacía Española (Real Decreto 135/2021), art. 21 et 22', 'secret, devoir et droit ; il couvre faits, '
               'communications, données et documents, s’impose aux collaborateurs et au personnel, sans limite de temps ; un enregistrement '
               'suppose l’avertissement et l’accord de tous', BOE),
            _r('Código Penal, art. 199.2', 'divulgation par un professionnel des secrets d’autrui punie', BOE)),
        'conservation': (
            _r('RGPD, art. 5, § 1, e)', 'limitation de la conservation', EURLEX),
            _r('Ley 10/2010 (prévention du blanchiment), art. 25', 'conservation des documents de vigilance', verifie=False)),
        'sous_traitance': (
            _r('RGPD, art. 28', 'contrat de sous-traitance (encargado del tratamiento)', EURLEX),
            _r('Ley Orgánica 3/2018 (LOPDGDD), art. 5', 'devoir de confidentialité de tous les intervenants, en complément du secret '
               'professionnel, maintenu après la fin de la relation', BOE)),
        'ia': (
            _r('RGPD, art. 32', 'pseudonymisation et chiffrement parmi les mesures de sécurité', EURLEX),
            _r('Consejo General de la Abogacía Española, orientations sur l’usage de l’IA', 'repères de la profession', verifie=False))}},
    {'code': 'CA', 'nom': 'Canada (Québec et autres provinces)', 'refs': {
        'secret': (
            _r('Québec — Charte des droits et libertés de la personne (RLRQ, c. C-12), art. 9', 'droit au respect du secret professionnel',
               LEGISQC),
            _r('Québec — Code des professions (RLRQ, c. C-26), art. 60.4', 'secret de tout renseignement confidentiel ; levée seulement avec '
               'l’autorisation du client ou par la loi', LEGISQC),
            _r('Québec — Code de déontologie des avocats (RLRQ, c. B-1, r. 3.1), art. 60 et 61', 'confidentialité de tous les renseignements du '
               'client ; moyens raisonnables pour qu’elle soit assurée par toute personne qui coopère avec l’avocat', LEGISQC),
            _r('Autres provinces — Code type de déontologie professionnelle de la Fédération des ordres professionnels de juristes du Canada, '
               'règle 3.3-1', 'devoir de confidentialité', verifie=False),
            _r('Ontario — Rules of Professional Conduct du Barreau de l’Ontario, règle 3.3-1', 'devoir de confidentialité', verifie=False)),
        'conservation': (
            _r('Québec — Loi sur la protection des renseignements personnels dans le secteur privé (RLRQ, c. P-39.1), destruction ou '
               'anonymisation à la fin de la finalité', 'limitation de la conservation', verifie=False),
            _r('Québec — règles du Barreau sur la tenue et la conservation des dossiers', 'durée de conservation des dossiers', verifie=False)),
        'sous_traitance': (
            _r('Québec — RLRQ, c. P-39.1, art. 18.3', 'communication à un mandataire ou prestataire : contrat écrit précisant les mesures de '
               'confidentialité, l’usage limité au mandat et la non-conservation après son terme', LEGISQC),
            _r('Québec — RLRQ, c. P-39.1, art. 10', 'mesures de sécurité raisonnables selon la sensibilité des renseignements', LEGISQC),
            _r('Fédéral — Loi sur la protection des renseignements personnels et les documents électroniques (L.C. 2000, ch. 5), annexe 1, '
               'principe 4.1.3', 'responsabilité de l’organisation pour les renseignements confiés à un tiers', verifie=False)),
        'ia': (
            _r('Québec — RLRQ, c. P-39.1, art. 3.3 et 17', 'évaluation des facteurs relatifs à la vie privée avant un projet ou une communication '
               'hors Québec', verifie=False),
            _r('Barreau du Québec, guide sur l’intelligence artificielle', 'repères de la profession', verifie=False))}},
    {'code': 'GB', 'nom': 'Angleterre et pays de Galles', 'refs': {
        'secret': (
            _r('SRA Code of Conduct for Solicitors, RELs, RFLs and RSLs, para. 6.3', 'confidentialité des affaires des clients actuels et '
               'anciens, sauf obligation ou permission légale ou accord du client', SRA),),
        'conservation': (
            _r('UK GDPR, art. 5(1)(e)', 'limitation de la conservation', verifie=False),
            _r('Limitation Act 1980, s. 5', 'prescription de six ans des actions contractuelles, repère usuel pour la conservation des dossiers '
               '(usage à confirmer par le cabinet)', LEGGOVUK)),
        'sous_traitance': (
            _r('UK GDPR, art. 28', 'contrat écrit avec le sous-traitant (processor)', LEGGOVUK),
            _r('Data Protection Act 2018 (c. 12)', 'loi britannique de protection des données qui complète l’UK GDPR', LEGGOVUK)),
        'ia': (
            _r('UK GDPR, art. 32', 'pseudonymisation et chiffrement parmi les mesures de sécurité', LEGGOVUK),
            _r('SRA et Law Society, guides sur l’IA générative', 'repères de la profession', verifie=False))}},
)


def _sur(f, defaut):
    try:
        return f()
    except Exception:   # noqa: BLE001 — un réglage illisible ne bloque jamais l'écran ni le document
        return defaut


def references(code=None):
    """Toutes les références (ou celles d'une juridiction) : liste de dict (juridiction, thème, texte, objet, source, vérifiée)."""
    out = []
    for j in JURIDICTIONS:
        if code and j['code'] != code:
            continue
        for theme, _ in THEMES:
            for r in j['refs'].get(theme, ()):
                out.append(dict(r, juridiction=j['code'], theme=theme))
    return out


def libelle(ref):
    """Texte affiché d'une référence : suivi de « [à vérifier] » tant qu'elle n'a pas été confirmée sur une source officielle."""
    return ref['texte'] + ('' if ref['verifie'] else ' ' + A_VERIFIER)


def mesures(code, theme):
    return tuple(MESURES[theme]) + tuple(MESURES_PROPRES.get(code, {}).get(theme, ()))


# ------------------------------------------------------------------------------------------------------------- DE1 : section HTML
def _services_actifs(desk):
    from .rgpd56113 import services
    return [s['nom'] for s in services(desk)]


def section_html(desk, prefix, role):
    """Section « Déontologie » de Paramètres : lecture seule ; les liens de téléchargement du contrat sont réservés à l'administrateur."""
    if role not in ROLES:
        return ''
    actifs = _sur(lambda: _services_actifs(desk), None)
    if actifs is None:
        etat = '<p class="ax-muted" role="status">Services externes activés : état non disponible.</p>'
    elif actifs:
        etat = '<p role="status">Services externes activés dans ce cabinet : %s.</p>' % e(', '.join(actifs))
    else:
        etat = '<p role="status">Aucun service externe (IA, stockage, connecteurs juridiques, téléphonie) n’est activé dans les réglages.</p>'
    blocs = []
    for j in JURIDICTIONS:
        lignes = []
        for theme, titre in THEMES:
            refs = ''.join('<li>%s — %s%s</li>' % (
                e(libelle(r)), e(r['objet']), (' <span class="ax-muted">(source : %s)</span>' % e(r['source'])) if r['verifie'] else '')
                for r in j['refs'].get(theme, ()))
            faits = ''.join('<li>%s</li>' % e(m) for m in mesures(j['code'], theme))
            lignes.append('<tr><th scope="row">%s</th><td><ul>%s</ul></td><td><ul>%s</ul></td></tr>' % (e(titre), refs, faits))
        a_verifier = sum(1 for r in references(j['code']) if not r['verifie'])
        blocs.append('<details class="de129-juridiction" data-juridiction="%s"><summary>%s%s</summary><table class="vf-table"><thead><tr>'
                     '<th>Thème</th><th>Texte applicable</th><th>Ce que fait AxiorHub</th></tr></thead><tbody>%s</tbody></table></details>' % (
                         e(j['code'], quote=True), e(j['nom']),
                         (' <span class="ax-badge">%d référence(s) à vérifier</span>' % a_verifier) if a_verifier else '', ''.join(lignes)))
    dpa = ''
    if role == 'administrateur':
        lien = lambda v, f: e(prefix + '/api440/' + PREFIXE + 'dpa?variante=%s&format=%s' % (v, f), quote=True)   # noqa: E731
        dpa = ('<h3>Contrat de sous-traitance</h3><p>Rempli avec les réglages actuels du cabinet (services activés, transferts, durées, '
               'mesures) ; à adapter et à signer avec chaque prestataire.</p><ul class="de129-dpa"><li>Article 28 du RGPD : <a href="%s">Markdown'
               '</a> · <a href="%s">Word</a></li><li>Variante allemande (§ 43e BRAO, prestataires des avocats) : <a href="%s">Markdown</a> · '
               '<a href="%s">Word</a></li></ul>') % (lien('ue', 'md'), lien('ue', 'docx'), lien('de', 'md'), lien('de', 'docx'))
    return ('<section class="ax-card" id="deontologie56129"><h2>Déontologie</h2><p class="ax-muted">Pour chaque juridiction : le texte '
            'applicable et ce qu’AxiorHub fait pour le respecter. Aide à relire et à valider par le cabinet, pas un avis juridique ; les '
            'objets des textes sont résumés. Une référence suivie de « %s » n’a pas pu être confirmée sur une source officielle : '
            'vérifiez-la avant de vous en prévaloir.</p>%s%s%s</section>') % (e(A_VERIFIER), etat, ''.join(blocs), dpa)


# -------------------------------------------------------------------------------------------------------- DE2 : contrat (DPA)
def _table(entetes, lignes):
    def cellule(x):
        return str(x).replace('|', '/').replace('\n', ' ')
    return '\n'.join(['| ' + ' | '.join(entetes) + ' |', '|' + '---|' * len(entetes)] + ['| ' + ' | '.join(cellule(x) for x in l) + ' |' for l in lignes])


def reglages_cabinet(desk, prestataire=None, maintenant=None):
    """Réglages réels du cabinet pour le contrat (jamais bloquant : un réglage illisible reste à compléter)."""
    from . import rgpd56113 as G
    nom, barreau = _sur(lambda: G.cabinet(desk), ('', ''))
    liste = _sur(lambda: G.services(desk), [])
    return {'cabinet': '' if nom.startswith('[') else nom, 'barreau': '' if barreau.startswith('[') else barreau,
            'date': (maintenant or datetime.now()).strftime('%d/%m/%Y'), 'services': liste,
            'transferts': _sur(lambda: G._transferts(liste), ''), 'durees': _sur(lambda: G._durees(desk), ''),
            'mesures': _sur(lambda: G._mesures(desk), ''), 'prestataire': dict(prestataire or {})}


def _valeurs(reglages, langue):
    vide = A_COMPLETER[langue]
    r = dict(reglages or {})
    p = dict(r.get('prestataire') or {})

    def v(x):
        x = str(x or '').strip()
        return x or vide
    services = list(r.get('services') or [])
    if langue == 'de':
        tableau = _table(['Dienst', 'Zweck', 'Daten', 'Ort (Angabe)'], [[s.get('nom'), s.get('usage'), s.get('donnees'), s.get('lieu')]
                                                                       for s in services]) if services else \
            'In den Einstellungen ist kein externer Dienst aktiviert.'
    else:
        tableau = _table(['Service', 'Usage', 'Données transmises', 'Localisation (indicative)'],
                         [[s.get('nom'), s.get('usage'), s.get('donnees'), s.get('lieu')] for s in services]) if services else \
            'Aucun service externe n’est activé dans les réglages actuels.'
    return {'cabinet': v(r.get('cabinet')), 'barreau': v(r.get('barreau')), 'date': v(r.get('date')),
            'prestataire': v(p.get('nom')), 'prestataire_adresse': v(p.get('adresse')), 'prestation': v(p.get('prestation')),
            'duree': v(p.get('duree')), 'lieu': v(p.get('lieu')), 'contact': v(p.get('contact')),
            'services': tableau, 'transferts': v(r.get('transferts')), 'durees': v(r.get('durees')), 'mesures': v(r.get('mesures'))}


def dpa_markdown(reglages, variante='ue'):
    """Fonction pure : modèle de contrat rempli avec un dictionnaire de réglages (aucune lecture de la base)."""
    if variante not in DPA:
        raise Stop('document_inconnu')
    fichier, _, langue = DPA[variante]
    texte = (MODELES / fichier).read_text(encoding='utf-8')
    v = _valeurs(reglages, langue)
    return re.sub(r'[ \t]+\n', '\n', re.sub(r'\{\{(\w+)\}\}', lambda m: v.get(m.group(1), m.group(0)), texte))


def dpa_docx(reglages, variante='ue'):
    from .bibliotheque5639 import build_docx
    from .rgpd56113 import paragraphes
    return build_docx(paragraphes(dpa_markdown(reglages, variante)), DPA[variante][2] if variante in DPA else 'fr', notice=False)


def telecharger_dpa(desk, variante, fmt, prestataire=None):
    if variante not in DPA or fmt not in ('md', 'docx'):
        raise Stop('document_inconnu')
    reglages = reglages_cabinet(desk, prestataire)
    corps = dpa_docx(reglages, variante) if fmt == 'docx' else dpa_markdown(reglages, variante).encode('utf-8')
    audit = getattr(desk, 'audit', None)
    if callable(audit):
        audit('deontologie56129_dpa', {'variante': variante, 'format': fmt})
    nom = DPA[variante][1] + ('.docx' if fmt == 'docx' else '.md')
    return {'status': '200 OK', 'kind': DOCX_MIME if fmt == 'docx' else 'text/markdown; charset=utf-8', 'body': corps,
            'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', "attachment; filename*=UTF-8''" + quote(nom))]}


# -------------------------------------------------------------------------------------------------------------------- route
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    return method in ('GET', 'HEAD') and reste == 'dpa' and role == 'administrateur'


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    role = actor(env)[1]
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        return telecharger_dpa(desk, str(args.get('variante') or 'ue'), str(args.get('format') or 'md'))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return {'status': '403 Forbidden' if code == 'role_insuffisant' else '404 Not Found', 'kind': 'application/json; charset=utf-8',
                'body': json.dumps({'error': code, 'message': {'role_insuffisant': 'Réservé à l’administrateur du cabinet.',
                                                               'document_inconnu': 'Document inconnu.'}.get(code, 'Demande refusée.')},
                                   ensure_ascii=False), 'headers': [('Cache-Control', 'private, no-store')]}
