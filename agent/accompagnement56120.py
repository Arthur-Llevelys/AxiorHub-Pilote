"""5.6.120 (lot G-bis) : mode ACCOMPAGNÉ dans le navigateur supervisé pour la console Google Cloud (et Microsoft Entra).

Question de l'avocat (2026-12-08) : « le logiciel peut-il créer l'application Google lui-même ? ». Réponse retenue : non, pas entièrement ;
il l'accompagne. **Désactivé par défaut** (réglage du cabinet ``accompagnement56120:actif``) tant que les pages n'ont pas été qualifiées
sur la console réelle (profils « page_locale » : essayés sur une fausse console locale seulement).

Ce que fait l'accompagnement, et seulement cela :
- l'avocat se connecte LUI-MÊME à son compte (mot de passe, double authentification : jamais saisis par AxiorHub) ;
- AxiorHub ouvre la page de l'étape de l'assistant (``assistants_connexion56120`` : mêmes liens, mêmes valeurs), **reconnaît** la page
  (adresse ET repères attendus), **remplit les seuls champs non secrets** préparés (nom du projet, nom de l'application, adresse
  d'assistance, domaine autorisé, adresse de retour) et **surligne** le bouton que l'avocat doit cliquer ;
- **aucun clic** n'est jamais envoyé par l'agent : ce module n'a pas d'action « cliquer ». Les boutons qui engagent le cabinet (accepter
  les conditions, Créer, Enregistrer, Activer, Publier, Inscrire, Accorder le consentement) sont des « opérations sensibles » du profil de
  site (``profils_accompagnement56120/*.json``, même schéma fermé que ``profils_sites56118``) : même un remplissage est refusé sur un
  élément qui leur correspond ;
- un champ secret (type ``password``, ou repère « secret » du profil) n'est jamais rempli ni lu, sauf par « Ranger au coffre » ;
- **« Ranger au coffre »** (Google : identifiant ET secret du client affichés à la création ; Microsoft : identifiant de l'application) :
  action dédiée, confirmée par l'avocat ; les valeurs lues dans la page vont directement à l'enregistrement commun des réglages
  (``config567.save`` : secret au coffre) ; elles ne sont jamais rendues à l'interface, jamais journalisées, jamais transmises à un
  modèle d'IA ; ``[À revérifier]`` Google n'affiche le secret qu'à la création : en cas d'échec, l'étape propose « Ajouter un nouveau
  secret » au client ;
- page non reconnue (la console change souvent) : « Étape non reconnue », rien n'est rempli ni surligné ; l'assistant pas à pas (G) prend
  le relais.

Transport vers la page : objet ``page`` qui exécute une expression JavaScript (``page.executer(expr)`` : onglet du navigateur supervisé
par ``Tab.evaluate``, ou page Playwright du banc d'essai). Le script ``SCRIPT`` est injecté une fois ; il n'expose que : relevé des
éléments, remplir, surligner, lire les identifiants (Ranger au coffre).
"""
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from .common import Stop

REGLAGE = 'accompagnement56120:actif'
DOSSIER = Path(__file__).resolve().parent / 'profils_accompagnement56120'
GUIDES = {'google': 'console-google-cloud', 'microsoft': 'entra-microsoft'}
# étape de l'assistant → page attendue (chemin ou fragment), repères qu'elle doit montrer, champs remplis, bouton à surligner (cliqué par l'avocat)
ETAPES = {
    'google': {
        'projet': {'adresse': r'^/projectcreate', 'reperes': ('nom-projet',), 'champs': {'nom-projet': 'nom_projet'}, 'bouton': r'cr[ée]er|create',
                   'consigne': 'Vérifiez le nom, puis cliquez vous-même « Créer ».'},
        'api': {'adresse': r'^/apis/library/(calendar-json|gmail)\.googleapis\.com', 'reperes': (), 'bouton': r'^activer$|^enable$',
                'consigne': 'Cliquez vous-même « Activer ».'},
        'consentement': {'adresse': r'^/auth/(branding|overview|audience|scopes)', 'reperes': ('nom-application',),
                         'champs': {'nom-application': 'nom_application', 'adresse-assistance': 'assistance', 'domaine': 'domaine', 'contact': 'contact'},
                         'bouton': r'enregistrer|save|suivant|next|cr[ée]er|create',
                         'consigne': 'Vérifiez les valeurs, choisissez l’audience indiquée par l’assistant, puis cliquez vous-même.'},
        'identifiant': {'adresse': r'^/(auth/clients/create|apis/credentials/oauthclient)', 'reperes': ('nom-client',),
                        'champs': {'nom-client': 'nom_application', 'uri-retour': 'adresse_retour'}, 'bouton': r'cr[ée]er|create',
                        'consigne': 'Choisissez le type indiqué par l’assistant, vérifiez l’adresse de retour, puis cliquez vous-même « Créer ».'},
    },
    'microsoft': {
        'inscription': {'adresse': r'CreateApplicationBlade', 'reperes': ('nom-application',), 'champs': {'nom-application': 'nom_application'},
                        'bouton': r'inscrire|register', 'consigne': 'Choisissez le type de comptes indiqué par l’assistant, puis cliquez vous-même « Inscrire ».'},
        'plateforme': {'adresse': r'Authentication', 'reperes': ('uri-retour',), 'champs': {'uri-retour': 'adresse_retour'}, 'bouton': r'configurer|configure|enregistrer|save',
                       'consigne': 'Vérifiez l’adresse de retour, réglez « Autoriser les flux de clients publics » sur Oui, puis cliquez vous-même.'},
    },
}
LIBELLES_LECTURE = {'google': (r'id(entifiant)? (du )?client|client id', r'code secret du client|client secret'),
                    'microsoft': (r'id d.application|application \(client\) id|id d.application \(client\)', '')}
MESSAGES = {
    'accompagnement56120_desactive': 'Le mode accompagné est désactivé (réglage du cabinet) : suivez l’assistant pas à pas.',
    'accompagnement56120_guide_inconnu': 'Console inconnue.',
    'accompagnement56120_hors_console': 'Cette page n’est pas la console attendue : rien n’est rempli.',
    'accompagnement56120_non_reconnue': 'Étape non reconnue : la console a peut-être changé. Rien n’a été rempli ni surligné ; poursuivez avec '
                                        'l’assistant pas à pas.',
    'accompagnement56120_confirmation_requise': 'Confirmez « Ranger au coffre » : l’identifiant (et le secret) seront rangés sans être affichés.',
    'accompagnement56120_identifiants_absents': 'Identifiant introuvable sur cette page. Google n’affiche le secret qu’à la création du client : '
                                                'dans la console, ouvrez le client et choisissez « Ajouter un nouveau secret », puis recommencez.',
    'accompagnement56120_operation_sensible': 'Élément réservé à l’avocat : AxiorHub ne le touche pas.',
}

SCRIPT = r'''(function () {
  if (window.__axAccomp56120) { return true; }
  var vus = [];
  function texte(n) { return (n || '').replace(/\s+/g, ' ').trim().slice(0, 160); }
  function libelle(el) {
    var l = el.getAttribute('aria-label') || '';
    if (!l && el.id) { var lab = document.querySelector('label[for="' + el.id.replace(/"/g, '') + '"]'); if (lab) { l = lab.textContent; } }
    if (!l && el.closest('label')) { l = el.closest('label').textContent; }
    if (!l && el.getAttribute('aria-labelledby')) { var r = document.getElementById(el.getAttribute('aria-labelledby')); if (r) { l = r.textContent; } }
    if (!l) { l = el.getAttribute('placeholder') || ''; }
    if (!l && /BUTTON|A/.test(el.tagName)) { l = el.textContent; }
    return texte(l);
  }
  function role(el) {
    var r = el.getAttribute('role'); if (r) { return r; }
    if (el.tagName === 'BUTTON' || (el.tagName === 'INPUT' && /submit|button/.test(el.type))) { return 'button'; }
    if (el.tagName === 'SELECT') { return 'combobox'; }
    if (el.tagName === 'A') { return 'link'; }
    return 'textbox';
  }
  function visible(el) { var b = el.getBoundingClientRect(); return b.width > 0 && b.height > 0; }
  window.__axAccomp56120 = {
    elements: function () {
      vus = Array.prototype.filter.call(document.querySelectorAll('input, textarea, select, button, [role=button], [role=textbox], [role=combobox], a[role=button]'), visible);
      return vus.map(function (el, i) { return { i: i, role: role(el), nom: libelle(el), type: (el.type || '').toLowerCase(), rempli: !!el.value }; });
    },
    remplir: function (i, v) {
      var el = vus[i]; if (!el || (el.type || '').toLowerCase() === 'password') { return false; }
      var proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      var setter = Object.getOwnPropertyDescriptor(proto, 'value').set; setter.call(el, v);
      el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true }));
      el.setAttribute('data-ax-rempli', '1'); return true;
    },
    surligner: function (i, consigne) {
      var el = vus[i]; if (!el) { return false; }
      el.setAttribute('data-ax-surligne', '1');
      el.style.outline = '3px solid #d97706'; el.style.outlineOffset = '3px';
      var b = document.getElementById('ax-accomp-bulle') || document.createElement('div');
      b.id = 'ax-accomp-bulle'; b.setAttribute('role', 'status');
      b.style.cssText = 'position:fixed;left:16px;bottom:16px;max-width:28rem;z-index:2147483647;background:#1f2937;color:#fff;padding:.75rem 1rem;border-radius:.5rem;font:14px/1.4 system-ui,sans-serif';
      b.textContent = 'AxiorHub : ' + consigne; document.body.appendChild(b);
      el.scrollIntoView({ block: 'center' }); return true;
    },
    lire: function (motifId, motifSecret) {
      function cherche(motif) {
        if (!motif) { return ''; }
        var rx = new RegExp(motif, 'i'), noeuds = document.querySelectorAll('label, dt, th, span, div, p');
        for (var k = 0; k < noeuds.length; k++) {
          var n = noeuds[k]; if (n.children.length > 2 || !rx.test(texte(n.textContent))) { continue; }
          var c = n.nextElementSibling || (n.parentElement && n.parentElement.querySelector('input, code, dd, td'));
          while (c && !texte(c.value || c.textContent)) { c = c.nextElementSibling; }
          if (c) { return texte(c.value || c.textContent); }
        }
        return '';
      }
      return { i: cherche(motifId), s: cherche(motifSecret) };
    }
  };
  return true;
})()'''


def actif(desk):
    return bool((desk.settings(REGLAGE, {}) or {}).get('actif', True))   # 5.6.123 : activé par défaut (décision de l’avocat du 17 décembre 2026)


def regler(desk, acteur, valeur):
    if not isinstance(valeur, bool):
        raise Stop('valeur_invalide')
    desk.setting(REGLAGE, {'actif': valeur})
    desk.audit('accompagnement56120_reglage', {'actif': valeur, 'par': str(acteur)[:80]})
    return {'actif': valeur}


def profil(guide, dossier=None):
    from .profils_sites56118 import valider
    if guide not in GUIDES:
        raise Stop('accompagnement56120_guide_inconnu')
    chemin = Path(dossier or DOSSIER) / (GUIDES[guide] + '.json')
    return valider(json.loads(chemin.read_text(encoding='utf-8')), GUIDES[guide])


def _norme(texte):
    from .profils_sites56118 import _norme as n
    return n(texte)


def _repere(p, ident):
    return next((r for r in p.reperes if r['id'] == ident), None)


def _correspond(p, ident, element):
    r = _repere(p, ident)
    if r is None or r['libelle'] is None:
        return False
    if r['role'] and element.get('role') not in r['role']:
        return False
    return bool(r['libelle'].search(_norme(element.get('nom'))))


def _secret(p, element):
    from .profils_sites56118 import champ_secret
    return str(element.get('type') or '') == 'password' or champ_secret(p, element.get('nom'), element.get('role'))


def _sensible(p, element):
    from .profils_sites56118 import operation_interdite
    return element.get('role') in ('button', 'link') and operation_interdite(p, element.get('nom')) is not None


def _origine_admise(p, adresse, essais=None):
    """Origine de la page = origine du profil ; banc d'essai : origine de bouclage déclarée par ``essais`` (jamais un réglage)."""
    from .profils_sites56118 import _origine
    s = urlsplit(str(adresse or ''))
    try:
        origine = _origine(str(adresse or ''))
    except (Stop, ValueError):
        return False
    if origine in p.origines:
        return True
    return bool(essais) and s.hostname in ('127.0.0.1', 'localhost') and origine in {_origine(x) for x in essais}


def reconnaitre(guide, p, adresse, elements):
    """Étape reconnue (adresse ET repères attendus présents), ou None."""
    s = urlsplit(str(adresse or ''))
    cible = s.path + ('#' + s.fragment if s.fragment else '')
    for etape, d in ETAPES[guide].items():
        if not re.search(d['adresse'], cible):
            continue
        if all(any(_correspond(p, r, el) for el in elements) for r in d['reperes']):
            return etape
    return None


def plan(guide, p, etape, valeurs, elements):
    """Actions (jamais un clic) : ``('remplir', i, clé)`` pour un champ non secret, non sensible, encore vide ; ``('surligner', i, consigne)``."""
    d = ETAPES[guide][etape]
    actions, pris = [], set()
    for repere, cle in (d.get('champs') or {}).items():
        valeur = str(valeurs.get(cle) or '')
        if not valeur:
            continue
        for el in elements:
            if el['i'] in pris or el.get('role') not in ('textbox', 'combobox') or not _correspond(p, repere, el):
                continue
            if _secret(p, el) or _sensible(p, el):
                continue
            pris.add(el['i'])
            if not el.get('rempli'):
                actions.append(('remplir', el['i'], cle))
            break
    motif = re.compile(d['bouton'], re.I)
    bouton = next((el for el in elements if el.get('role') in ('button', 'link') and motif.search(_norme(el.get('nom')))), None)
    if bouton is not None:
        actions.append(('surligner', bouton['i'], d['consigne']))
    return actions


def accompagner(desk, page, guide, etape_attendue, valeurs, essais=None):
    """Un pas d'accompagnement sur la page courante. Rend ``{'etape', 'rempli': [clés], 'surligne': libellé, 'message'}``. Aucun clic."""
    if not actif(desk):
        raise Stop('accompagnement56120_desactive')
    p = profil(guide)
    if not _origine_admise(p, page.adresse(), essais):
        raise Stop('accompagnement56120_hors_console')
    page.executer(SCRIPT)
    elements = page.executer('window.__axAccomp56120.elements()') or []
    etape = reconnaitre(guide, p, page.adresse(), elements)
    if etape is None or (etape_attendue and etape != etape_attendue):
        desk.audit('accompagnement56120_non_reconnue', {'guide': guide, 'attendue': str(etape_attendue or '')[:40]})
        return {'etape': None, 'rempli': [], 'surligne': '', 'message': MESSAGES['accompagnement56120_non_reconnue']}
    rempli, surligne = [], ''
    for action, i, arg in plan(guide, p, etape, valeurs, elements):
        if action == 'remplir':
            if page.executer('window.__axAccomp56120.remplir(%d, %s)' % (int(i), json.dumps(str(valeurs[arg])))):
                rempli.append(arg)
        elif action == 'surligner':
            page.executer('window.__axAccomp56120.surligner(%d, %s)' % (int(i), json.dumps(arg)))
            surligne = next((el.get('nom') for el in elements if el['i'] == i), '')
    desk.audit('accompagnement56120_pas', {'guide': guide, 'etape': etape, 'rempli': rempli})
    consigne = ETAPES[guide][etape]['consigne']
    return {'etape': etape, 'rempli': rempli, 'surligne': surligne, 'message': consigne}


def ranger_au_coffre(desk, env, page, guide, confirme, essais=None):
    """« Ranger au coffre », confirmé par l'avocat : identifiant (et secret Google) lus dans la page, enregistrés directement par
    ``config567.save`` (secret au coffre). Rien n'est rendu, journalisé ni transmis à un modèle : la réponse dit seulement ce qui est rangé."""
    if not actif(desk):
        raise Stop('accompagnement56120_desactive')
    if confirme is not True:
        raise Stop('accompagnement56120_confirmation_requise')
    p = profil(guide)
    if not _origine_admise(p, page.adresse(), essais):
        raise Stop('accompagnement56120_hors_console')
    from .assistants_connexion56120 import CLIENT_GOOGLE, GUID
    page.executer(SCRIPT)
    motif_id, motif_secret = LIBELLES_LECTURE[guide]
    lu = page.executer('window.__axAccomp56120.lire(%s, %s)' % (json.dumps(motif_id), json.dumps(motif_secret))) or {}
    ident, secret = str(lu.get('i') or '').strip(), str(lu.get('s') or '').strip()
    lu = None
    if guide == 'google':
        if not CLIENT_GOOGLE.match(ident) or not 10 <= len(secret) <= 200 or any(ord(c) < 33 for c in secret):
            raise Stop('accompagnement56120_identifiants_absents')
        valeurs = {'google5697.client_id': ident, 'google5697.client_secret_file': secret}
    else:
        if not GUID.match(ident):
            raise Stop('accompagnement56120_identifiants_absents')
        valeurs = {'microsoft56103.client_id': ident.lower()}
    from .config567 import catalog, save
    save(desk, {'values': valeurs, 'revision': int(catalog(desk, env)['revision'])}, env)
    secret = ''
    desk.audit('accompagnement56120_coffre', {'guide': guide, 'champs': sorted(valeurs)})
    return {'range': sorted(k.split('.', 1)[1].replace('_file', '') for k in valeurs), 'message': 'Rangé au coffre ; rien n’est affiché.'}


class PageOnglet:
    """Adaptateur d'un onglet du navigateur supervisé (``navigateur5673.Tab``) : adresse courante et exécution d'une expression."""

    def __init__(self, tab):
        self.tab = tab

    def adresse(self):
        return str(self.tab.info()[0] or '')

    def executer(self, expression):
        return self.tab.evaluate(expression)
