"""5.6.122 (AD13) : complément Outlook — AxiorHub dans Outlook, sur le message ouvert, sans rien envoyer.

S'intégrer aux outils existants plutôt qu'en ajouter un (cahier § 0, AD13). Le complément Word existe depuis la 5.6.36
(``office5636``) ; celui-ci est son pendant pour la messagerie Outlook (Outlook pour Windows ou Mac, nouvel Outlook) :

- **Manifeste** (``manifeste``) : application de messagerie (``MailApp``), un bouton « AxiorHub » dans la lecture d'un message,
  permission ``ReadItem`` seulement (lire le message ouvert ; jamais ``ReadWriteMailbox`` ni envoi). Même adresse de serveur que le
  complément Word (``office5636.base_office``) : sur la version poste, l'adresse HTTPS du réseau privé (accès à distance), Office
  exigeant HTTPS.
- **Volet** (``volet``) : page autonome affichée dans Outlook (Office.js du CDN de Microsoft, comme le complément Word). Le message
  n'est lu qu'au clic de l'avocat (objet, expéditeur, destinataires, identifiant, texte) :
  * **Dossier proposé** : mêmes règles que le classement des courriels (``classement56117.determiner`` : message ou fil déjà classé,
    correspondant d'un dossier, référence dans l'objet), sans modèle d'IA ; « sûr », « probable » ou « à choisir » ;
  * **Dates relevées** : dates écrites dans le message (``banc_missions56120.dates_du_texte``) et délais exprimés en jours, avec la
    phrase qui les porte — toujours « à vérifier », jamais inscrits seuls ;
  * **Réponse préparée** : brouillon rédigé par le modèle du cabinet pour le dossier choisi (même routage et même masquage que les
    autres demandes) ; le volet l'ouvre dans le formulaire de réponse d'Outlook (``displayReplyForm``) : l'avocat relit, modifie et
    envoie lui-même. Rien n'est envoyé par AxiorHub ni par le complément.
- Rien n'est conservé du message : le texte reçu sert à la réponse demandée puis est oublié (audit : la route et le dossier, jamais
  le contenu).
"""
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr
from html import escape as e
import json
import re
import uuid

from .common import Stop, fold

VERSION = '.'.join(('1', '0', '0', '0'))
TEXTE_MAX = 60_000
ROUTES_GET = ('office/outlook-manifeste',)
ROUTES_POST = ('office/outlook-analyser', 'office/outlook-repondre')
_DELAI = re.compile(r"\b(?:dans\s+(?:un\s+)?(?:le\s+)?d[eé]lai\s+(?:de\s+)?|sous\s+(?:huitaine|quinzaine)|sous\s+)?(\d{1,3})\s+jours?\b", re.I)


def manifeste(base):
    """Manifeste XML du complément Outlook (lecture d'un message ; permission ReadItem)."""
    ident = str(uuid.uuid5(uuid.NAMESPACE_URL, 'axiorhub-outlook|' + base))
    hote = re.match(r'https?://[^/]+', base).group(0)
    icone = base + '/static/axiorhub-icon-192.png'
    volet = base + '/complement-word/outlook'
    x = lambda s: e(s, quote=True)
    images = ''.join('<bt:Image size="%d" resid="AxiorHub.Icon"/>' % n for n in (16, 32, 80))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<OfficeApp xmlns="http://schemas.microsoft.com/office/appforoffice/1.1" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            'xmlns:bt="http://schemas.microsoft.com/office/officeappbasictypes/1.0" '
            'xmlns:mailappor="http://schemas.microsoft.com/office/mailappversionoverrides/1.0" xsi:type="MailApp">\n'
            '  <Id>%s</Id>\n  <Version>%s</Version>\n  <ProviderName>AxiorHub Pilote</ProviderName>\n  <DefaultLocale>fr-FR</DefaultLocale>\n'
            '  <DisplayName DefaultValue="AxiorHub"/>\n'
            '  <Description DefaultValue="Dossier proposé, dates relevées et réponse préparée pour le message ouvert, depuis le serveur AxiorHub du cabinet. Rien n’est envoyé."/>\n'
            '  <IconUrl DefaultValue="%s"/>\n  <HighResolutionIconUrl DefaultValue="%s"/>\n  <SupportUrl DefaultValue="%s"/>\n'
            '  <AppDomains>\n    <AppDomain>%s</AppDomain>\n  </AppDomains>\n'
            '  <Hosts>\n    <Host Name="Mailbox"/>\n  </Hosts>\n'
            '  <Requirements>\n    <Sets>\n      <Set Name="Mailbox" MinVersion="1.3"/>\n    </Sets>\n  </Requirements>\n'
            '  <FormSettings>\n    <Form xsi:type="ItemRead">\n      <DesktopSettings>\n        <SourceLocation DefaultValue="%s"/>\n'
            '        <RequestedHeight>450</RequestedHeight>\n      </DesktopSettings>\n    </Form>\n  </FormSettings>\n'
            '  <Permissions>ReadItem</Permissions>\n'
            '  <Rule xsi:type="RuleCollection" Mode="Or">\n    <Rule xsi:type="ItemIs" ItemType="Message" FormType="Read"/>\n  </Rule>\n'
            '  <DisableEntityHighlighting>false</DisableEntityHighlighting>\n'
            '  <VersionOverrides xmlns="http://schemas.microsoft.com/office/mailappversionoverrides" xsi:type="VersionOverridesV1_0">\n'
            '    <Requirements>\n      <bt:Sets DefaultMinVersion="1.3">\n        <bt:Set Name="Mailbox"/>\n      </bt:Sets>\n    </Requirements>\n'
            '    <Hosts>\n      <Host xsi:type="MailHost">\n        <DesktopFormFactor>\n'
            '          <ExtensionPoint xsi:type="MessageReadCommandSurface">\n            <OfficeTab id="TabDefault">\n'
            '              <Group id="AxiorHub.Group">\n                <Label resid="AxiorHub.Label"/>\n'
            '                <Control xsi:type="Button" id="AxiorHub.Open">\n                  <Label resid="AxiorHub.Label"/>\n'
            '                  <Supertip>\n                    <Title resid="AxiorHub.Label"/>\n                    <Description resid="AxiorHub.Tip"/>\n'
            '                  </Supertip>\n                  <Icon>%s</Icon>\n'
            '                  <Action xsi:type="ShowTaskpane">\n                    <SourceLocation resid="AxiorHub.Pane.Url"/>\n'
            '                  </Action>\n                </Control>\n              </Group>\n            </OfficeTab>\n          </ExtensionPoint>\n'
            '        </DesktopFormFactor>\n      </Host>\n    </Hosts>\n'
            '    <Resources>\n      <bt:Images>\n        <bt:Image id="AxiorHub.Icon" DefaultValue="%s"/>\n      </bt:Images>\n'
            '      <bt:Urls>\n        <bt:Url id="AxiorHub.Pane.Url" DefaultValue="%s"/>\n      </bt:Urls>\n'
            '      <bt:ShortStrings>\n        <bt:String id="AxiorHub.Label" DefaultValue="AxiorHub"/>\n      </bt:ShortStrings>\n'
            '      <bt:LongStrings>\n        <bt:String id="AxiorHub.Tip" DefaultValue="Dossier proposé, dates relevées, réponse préparée. Rien n’est envoyé."/>\n'
            '      </bt:LongStrings>\n    </Resources>\n  </VersionOverrides>\n</OfficeApp>\n') % (
        ident, VERSION, x(icone), x(icone), x(base + '/complement-word'), x(hote), x(volet), images, x(icone), x(volet))


def volet(desk, auth, prefix):
    """Volet affiché dans Outlook (page autonome, sans le menu d'AxiorHub)."""
    from .office5636 import FRAME_ANCESTORS, OFFICE_JS
    html = ('<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="axiorhub-prefix" content="%s"><meta name="axiorhub-csrf" content="%s"><title>AxiorHub</title>'
            '<link rel="icon" type="image/png" sizes="192x192" href="%s/static/axiorhub-icon-192.png">'
            '<link rel="stylesheet" href="%s/static/office5636.css"><script src="%s"></script>'
            '<script defer src="%s/static/outlook56122.js"></script></head>'
            '<body><header class="w-head"><strong>AxiorHub</strong><span id="o-status" role="status"></span></header>'
            '<p id="o-outside" class="w-note" hidden>Ce volet fonctionne dans Outlook. Ouvert dans un navigateur, il sert seulement d’aperçu.</p>'
            '<p class="w-note">Le message n’est lu qu’à votre clic ; rien n’est envoyé ni conservé par AxiorHub.</p>'
            '<button type="button" id="o-analyser" class="w-btn">Lire ce message</button>'
            '<details open><summary>Dossier</summary><div id="o-dossier"></div>'
            '<label class="w-row">Dossier<select id="o-matter"><option value="">Aucun</option></select></label></details>'
            '<details open><summary>Dates relevées (à vérifier)</summary><div id="o-dates"></div></details>'
            '<details><summary>Préparer une réponse</summary><textarea id="o-consigne" rows="3" '
            'placeholder="Ex. : accuser réception, proposer un rendez-vous la semaine prochaine"></textarea>'
            '<button type="button" id="o-repondre" class="w-btn">Préparer la réponse</button><div id="o-reponse"></div></details>'
            '<p class="w-note">La réponse s’ouvre dans le formulaire de réponse d’Outlook : relisez-la, modifiez-la, puis envoyez-la vous-même.</p>'
            '</body></html>') % (e(prefix, quote=True), e(auth['csrf'], quote=True), e(prefix, quote=True), e(prefix, quote=True), OFFICE_JS,
                                 e(prefix, quote=True))
    csp = ("default-src 'none'; script-src 'self' https://appsforoffice.microsoft.com; connect-src 'self'; img-src 'self' data:; style-src 'self'; "
           "font-src 'self' data:; form-action 'self'; frame-ancestors %s; base-uri 'none'") % FRAME_ANCESTORS
    return {'status': '200 OK', 'kind': 'text/html; charset=utf-8', 'body': html, 'csp': csp, 'frame_office': True}


def _texte(data, cle, maximum):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(data.get(cle) or ''))[:maximum]


def _adresses(valeur):
    out = []
    for a in (valeur if isinstance(valeur, list) else [])[:50]:
        a = str(a or '').strip().lower()
        if re.fullmatch(r'[^@\s<>,;]{1,64}@[^@\s<>,;]{1,253}', a):
            out.append(a)
    return out


def _message(data):
    """Message Outlook reçu du volet → objet ``mailbox.Mail`` (lecture seule) pour les règles du classement."""
    from .mailbox import Mail
    msg = EmailMessage()
    msg['Subject'] = _texte(data, 'objet', 500).replace('\n', ' ')
    expediteur = _adresses([data.get('de')])
    if expediteur:
        msg['From'] = formataddr(('', expediteur[0]))
    for entete, cle in (('To', 'a'), ('Cc', 'cc')):
        gens = _adresses(data.get(cle))
        if gens:
            msg[entete] = ', '.join(gens)
    mid = _texte(data, 'message_id', 300).strip()
    if re.fullmatch(r'<[^<>\s]{3,290}>', mid):
        msg['Message-ID'] = mid
    msg.set_content(_texte(data, 'texte', TEXTE_MAX) or ' ')
    return Mail('', '', 'Outlook', set(), datetime.now().astimezone(), msg)


def dossier_propose(desk, acteur, data):
    from . import classement56117 as C
    from .common import matter_display
    visibles = C._dossiers_visibles(desk, acteur)
    mail = _message(data)
    try:
        choix, raison, confiance, candidats = C.determiner(desk, desk.c.get('mail') or {}, mail, visibles, avec_proposition=False)
    except Stop:
        choix, raison, confiance, candidats = '', 'aucun indice de dossier', 'aucune', []
    libelle = lambda mid: matter_display(visibles[mid]) if mid in visibles else mid
    return {'dossier': choix, 'libelle': libelle(choix) if choix else '', 'raison': raison,
            'confiance': {'sure': 'sûr', 'probable': 'probable'}.get(confiance, 'à choisir'),
            'candidats': [{'id': c, 'libelle': libelle(c)} for c in candidats if c != choix]}


def dates_relevees(texte, recu=None):
    """Dates écrites et délais en jours, avec la phrase qui les porte ; toujours « à vérifier »."""
    from .banc_missions56120 import dates_du_texte
    texte = str(texte or '')[:TEXTE_MAX]
    out = []
    phrases = [p.strip() for p in re.split(r'(?<=[.!?])\s+|\n+', texte) if p.strip()]
    for phrase in phrases:
        for jour in dates_du_texte(phrase):
            if not any(d['date'] == jour for d in out):
                out.append({'date': jour, 'phrase': phrase[:240], 'nature': 'date écrite', 'a_verifier': True})
        for m in _DELAI.finditer(phrase):
            n = int(m.group(1))
            if not 1 <= n <= 365 or not re.search(r'd[eé]lai|sous|jours?\s+(?:à compter|a compter|pour|francs|calendaires|ouvrables)', fold(phrase)):
                continue
            base = recu or date.today()
            out.append({'date': (base + timedelta(days=n)).isoformat(), 'phrase': phrase[:240],
                        'nature': 'délai de %d jours compté depuis la réception (point de départ à vérifier)' % n, 'a_verifier': True})
        if len(out) >= 20:
            break
    return out[:20]


def analyser(desk, data, acteur):
    texte = _texte(data, 'texte', TEXTE_MAX)
    if not texte.strip() and not _texte(data, 'objet', 500).strip():
        raise Stop('message_outlook_vide')
    recu = None
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', str(data.get('recu') or ''))
    if m:
        try:
            recu = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            recu = None
    out = dossier_propose(desk, acteur, data)
    out['dates'] = dates_relevees(texte, recu)
    desk.audit('outlook56122_analyser', {'dossier': out['dossier'], 'confiance': out['confiance'], 'dates': len(out['dates'])})
    return out


def repondre(desk, data, acteur, model=None):
    texte = _texte(data, 'texte', TEXTE_MAX)
    if not texte.strip():
        raise Stop('message_outlook_vide')
    consigne = re.sub(r'\s+', ' ', _texte(data, 'consigne', 600)).strip() or 'Réponse courte et courtoise, sans engagement nouveau.'
    dossier = _texte(data, 'matter', 120).strip()
    if dossier:
        from . import classement56117 as C
        if dossier not in C._dossiers_visibles(desk, acteur):
            raise Stop('dossier_introuvable')
    if model is None:
        from .docrequest520 import _model
        model = _model(desk, dossier)
    from . import fiabilite135 as F135
    lois135 = F135.lois_du_dossier(desk, consigne + ' ' + texte[:4000], dossier)
    brut = model.complete([
        {'role': 'system', 'content': F135.CONSIGNE_ECRIT + ' Tu prépares, pour un avocat français, le brouillon de réponse à un courriel reçu. Tu suis la consigne de '
                                      'l’avocat ; tu n’inventes aucun fait, aucune date, aucun montant ni aucun engagement ; ce qui manque est '
                                      'écrit entre crochets [à compléter]. Pas de signature (Outlook l’ajoute). JSON {"texte", "points_a_verifier"}.'},
        {'role': 'user', 'content': json.dumps({'consigne': consigne, 'objet': _texte(data, 'objet', 500), 'message': texte, 'textes_de_loi': F135.pour_ia(lois135)}, ensure_ascii=False)}],
        temperature=0.2, max_tokens=3000,
        json_schema={'type': 'object', 'additionalProperties': False, 'required': ['texte', 'points_a_verifier'],
                     'properties': {'texte': {'type': 'string', 'maxLength': 12000},
                                    'points_a_verifier': {'type': 'array', 'maxItems': 8, 'items': {'type': 'string', 'maxLength': 300}}}})
    sortie = json.loads(brut) if isinstance(brut, str) else dict(brut)
    reponse = str(sortie.get('texte') or '').strip()
    if not reponse:
        raise Stop('reponse_vide')
    from . import fiabilite135 as F135   # 5.6.135 (LOI-4)
    relu = F135.ecrit(desk, reponse, consigne, [{'titre': _texte(data, 'objet', 500), 'texte': texte}], lois135, dossier)
    if relu['vide'] or not relu['texte']:
        raise Stop('source_juridique_non_verifiee')
    reponse = relu['texte']
    points = (relu['lignes'] + [str(p) for p in (sortie.get('points_a_verifier') or []) if str(p).strip()])[:8]
    desk.audit('outlook56122_repondre', {'dossier': dossier})
    return {'texte': reponse, 'points': points, 'envoye': False}


def api_get(desk, route, env, prefix, base):
    if route == 'office/outlook-manifeste':
        return {'download': {'filename': 'manifest-outlook.xml', 'mime': 'application/xml', 'text': manifeste(base)}}
    return None


def api_post(desk, route, data, acteur):
    """``acteur`` : (compte, rôle) — mêmes dossiers visibles que le classement des courriels."""
    if route == 'office/outlook-analyser':
        return analyser(desk, data, acteur)
    if route == 'office/outlook-repondre':
        return repondre(desk, data, acteur)
    return None

