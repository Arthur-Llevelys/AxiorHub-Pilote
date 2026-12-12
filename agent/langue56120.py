"""5.6.120 (lot QD, Q9 ; cahier Québec § 11, § 15.2) : langue — variantes québécoises, formats fr-CA et en-CA, Charte de la langue française.

- **Variantes québécoises** (``VARIANTES``) : quelques termes de l'INTERFACE qui diffèrent au Québec (« fin de semaine », « cellulaire »,
  « télécopieur », « pourriel »…). Ils ne s'appliquent qu'avec la locale ``fr-CA`` et seulement à des libellés d'écran. **Aucun terme de
  procédure n'est renommé** (``PROCEDURE`` : « conclusions », « assignation », « requête »… restent tels quels ; le terme d'un acte se
  choisit selon l'acte réel, § 15.2) : un catalogue qui en contiendrait un est refusé (``controler_catalogue``).
- **Formats** : ``fr-CA`` (``2026-12-09``, ``1 234,56 $``, ``14 h 30``) et ``en-CA`` (``2026-12-09``, ``$1,234.56``, ``2:30 p.m.``), à partir
  de ``identites56120`` ; ``fr-FR`` inchangé pour un cabinet français. La locale vient du profil du cabinet (``profil56120.locale``), jamais
  de l'adresse.
- **Charte de la langue française** (RLRQ c C-11, modifiée par la loi 96) : logiciel disponible en français (art. 52.1), documentation
  (art. 51), contrats d'adhésion (art. 55, date d'entrée en vigueur **à revérifier**), factures, reçus et quittances (art. 57).
  ``controle_document`` signale une facture ou un contrat d'adhésion d'un cabinet québécois rédigé dans une autre langue sans version
  française accessible : avertissement lisible, jamais un blocage silencieux.
"""
from html import escape as e
import re

# Terme de France (minuscules) → variante québécoise, pour des libellés d'interface seulement.
VARIANTES = {
    'week-end': 'fin de semaine', 'week-ends': 'fins de semaine', 'téléphone portable': 'cellulaire', 'portable': 'cellulaire',
    'fax': 'télécopieur', 'e-mail': 'courriel', 'mail': 'courriel', 'spam': 'pourriel', 'spams': 'pourriels',
    'messagerie vocale': 'boîte vocale', 'parking': 'stationnement', 'chat': 'clavardage', 'note d’honoraires': 'compte d’honoraires',
    'notes d’honoraires': 'comptes d’honoraires', 'appli': 'application',
}
# Termes de procédure et d'actes : jamais renommés par un catalogue (cahier § 11 et § 15.2 ; recette § 15.12).
PROCEDURE = ('conclusions', 'assignation', 'requête', 'requete', 'mise en demeure', 'signification', 'notification', 'commissaire de justice',
             'huissier', 'huissier de justice', 'protocole de l’instance', 'demande introductive d’instance', 'référé', 'pourvoi', 'appel', 'défense',
             'mémoire', 'bordereau', 'interrogatoire préalable', 'déclaration sous serment', 'jugement', 'ordonnance', 'greffe', 'acte de procédure')
LOCALES = ('fr-CA', 'en-CA', 'fr-FR')
CHARTE = (
    {'article': '52.1', 'objet': 'Logiciel disponible en français, avec des caractéristiques techniques au moins équivalentes',
     'etat': 'respecte', 'precision': 'Interface, messages, aide et modèles en français ; l’anglais est offert dans des conditions qui ne sont pas plus favorables.'},
    {'article': '51', 'objet': 'Documentation et mode d’emploi en français', 'etat': 'respecte', 'precision': 'Guides et aide en français.'},
    {'article': '55', 'objet': 'Contrats d’adhésion (licence, conditions générales) rédigés en français ; autre langue seulement après remise de la version '
                               'française et à la demande expresse de l’adhérent', 'etat': 'a_reverifier',
     'precision': 'Date d’entrée en vigueur du texte modifié par la loi 96 à revérifier ; contrats du cabinet avec ses clients : à faire valider.'},
    {'article': '57', 'objet': 'Factures, reçus et quittances en français (autre langue seulement si la version française est accessible dans des '
                               'conditions au moins aussi favorables)', 'etat': 'controle',
     'precision': 'Avertissement à l’émission d’une facture d’un cabinet québécois dans une autre langue sans version française.'},
)
TYPES_CHARTE = {'facture': '57', 'recu': '57', 'quittance': '57', 'contrat_adhesion': '55'}


def controler_catalogue(variantes=None):
    """Lève ``ValueError`` si un terme de procédure figure dans le catalogue (en source ou en variante)."""
    for k, v in (variantes or VARIANTES).items():
        for t in (k, v):
            if t.lower() in PROCEDURE:
                raise ValueError('terme de procédure dans le catalogue des variantes : %s' % t)
    return True


controler_catalogue()


def variante(terme, locale='fr-CA'):
    """Variante québécoise d'un libellé d'interface (casse de la première lettre conservée) ; inchangé hors ``fr-CA`` ou pour un terme de
    procédure ou inconnu."""
    t = str(terme or '')
    if locale != 'fr-CA' or t.lower() in PROCEDURE:
        return t
    v = VARIANTES.get(t.lower())
    if not v:
        return t
    return v[:1].upper() + v[1:] if t[:1].isupper() else v


def adapter_libelle(texte, locale='fr-CA'):
    """Remplace, mot entier, les termes du catalogue dans un LIBELLÉ d'écran (``fr-CA`` seulement). Les termes de procédure ne sont jamais
    touchés (ils ne figurent pas au catalogue, ce que ``controler_catalogue`` garantit)."""
    texte = str(texte or '')
    if locale != 'fr-CA':
        return texte
    for source in sorted(VARIANTES, key=len, reverse=True):
        motif = re.compile(r'(?<![\w’\'-])(%s)(?![\w-])' % re.escape(source), re.IGNORECASE)
        texte = motif.sub(lambda m: variante(m.group(1), locale), texte)
    return texte


# ------------------------------------------------------------------------------------------------ formats
def locale_cabinet(desk):
    try:
        from .profil56120 import locale
        loc = locale(desk)
        return loc if loc in LOCALES else 'fr-FR'
    except Exception:   # noqa: BLE001
        return 'fr-FR'


def montant(centimes, devise='CAD', locale='fr-CA'):
    from .identites56120 import montant as m
    return m(centimes, devise, locale)


def date_courte(iso, locale='fr-CA'):
    from .identites56120 import date_affichee
    return date_affichee(iso, locale)


def heure(hh, mm, locale='fr-CA'):
    """``fr-CA`` et ``fr-FR`` : ``14 h 30`` (``14 h`` à l'heure juste) ; ``en-CA`` : ``2:30 p.m.``."""
    hh, mm = int(hh), int(mm)
    if not (0 <= hh < 24 and 0 <= mm < 60):
        raise ValueError('heure invalide')
    if locale == 'en-CA':
        h12 = hh % 12 or 12
        return '%d:%02d %s' % (h12, mm, 'a.m.' if hh < 12 else 'p.m.')
    return ('%d h %02d' % (hh, mm)) if mm else '%d h' % hh


def nombre(valeur, decimales=2, locale='fr-CA'):
    """``fr-CA`` et ``fr-FR`` : espace insécable fine et virgule ; ``en-CA`` : virgule des milliers et point."""
    s = '%.*f' % (decimales, float(valeur))
    entier, _, frac = s.partition('.')
    signe = '-' if entier.startswith('-') else ''
    entier = entier.lstrip('-')
    groupes = []
    while entier:
        groupes.insert(0, entier[-3:])
        entier = entier[:-3]
    if locale == 'en-CA':
        return signe + ','.join(groupes) + ('.' + frac if frac else '')
    return signe + ' '.join(groupes) + (',' + frac if frac else '')


# ------------------------------------------------------------------------------------------------ Charte de la langue française
def controle_document(desk, type_document, langue, version_francaise=False):
    """Avertissement de la Charte pour un document d'un cabinet québécois (facture, reçu, quittance, contrat d'adhésion) rédigé dans une autre
    langue sans version française accessible. ``None`` si rien à signaler (cabinet d'un autre droit, document en français, version française
    accessible). Jamais bloquant : l'avocat décide."""
    article = TYPES_CHARTE.get(str(type_document or ''))
    if not article or str(langue or 'fr').lower().startswith('fr') or version_francaise:
        return None
    try:
        from .juridiction56120 import droit_cabinet
        if droit_cabinet(desk) != 'CA-QC':
            return None
    except Exception:   # noqa: BLE001
        return None
    ligne = next(c for c in CHARTE if c['article'] == article)
    return {'article': article, 'a_reverifier': ligne['etat'] == 'a_reverifier',
            'message': ('Charte de la langue française, art. %s : ce document doit être offert en français (une autre langue seulement si la version '
                        'française est accessible dans des conditions au moins aussi favorables).%s') % (
                article, ' Point à revérifier (entrée en vigueur du texte modifié).' if ligne['etat'] == 'a_reverifier' else '')}


def section_html(desk, role='administrateur'):
    """Carte « Langue (Québec) » de Paramètres › Cabinet : locale et exemples de formats, variantes, Charte avec les points à revérifier."""
    loc = locale_cabinet(desk)
    exemples = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        e(l), e(date_courte('2026-12-09', l)), e(montant(123456, 'CAD' if l != 'fr-FR' else 'EUR', l)), e(heure(14, 30, l))) for l in LOCALES)
    variantes = ', '.join('%s → %s' % (k, v) for k, v in sorted(VARIANTES.items()) if k != v)
    charte = ''.join('<li data-l9-article="%s"%s><strong>Art. %s</strong> : %s. <span class="ax-muted">%s</span>%s</li>' % (
        e(c['article'], quote=True), ' class="l9-a-reverifier"' if c['etat'] == 'a_reverifier' else '', e(c['article']), e(c['objet']), e(c['precision']),
        ' <strong>À revérifier.</strong>' if c['etat'] == 'a_reverifier' else '') for c in CHARTE)
    return ('<section class="ax-card l9" id="langue56120" aria-labelledby="l9-titre"><h2 id="l9-titre">Langue et formats</h2>'
            '<p class="ax-muted">Locale du cabinet : <strong data-l9-locale="%s">%s</strong> (profil du cabinet). Les termes de procédure ne sont jamais '
            'renommés ; seules quelques étiquettes d’écran suivent l’usage québécois avec la locale fr-CA.</p>'
            '<div class="l25-table-zone"><table class="vf-table"><caption>Formats</caption><thead><tr><th scope="col">Locale</th><th scope="col">Date</th>'
            '<th scope="col">Montant</th><th scope="col">Heure</th></tr></thead><tbody>%s</tbody></table></div>'
            '<details class="l25-bloc"><summary>Variantes québécoises de l’interface</summary><p>%s</p></details>'
            '<h3>Charte de la langue française</h3><ul class="l9-charte">%s</ul></section>') % (
        e(loc, quote=True), e(loc), exemples, e(variantes), charte)
