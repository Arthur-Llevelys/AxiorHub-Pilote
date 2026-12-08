"""5.6.119 (lot A4) : enregistrer un parcours dans le navigateur supervisé, puis en tirer un BROUILLON de profil de site.

« Enregistrer un parcours » (Paramètres › Profils de sites, administrateur) ouvre le navigateur supervisé sur l'origine choisie. Pendant que
la personne agit elle-même, AxiorHub relève PAR LE PROTOCOLE DEVTOOLS :

- les **écrans** : adresse (sans paramètres), titre, plan de page (``nav5673.outline``) réduit aux contrôles — ni texte de la page, ni
  valeur de champ ;
- les **contrôles utilisés** et leur ordre : rôle, nom accessible, sélecteur stable (``#id``, ``[name=…]``…), action (clic, champ rempli,
  choix) ;
- **jamais de contenu de champ** : la valeur saisie n'est pas lue (seulement « champ rempli ») ; un champ mot de passe, code, carte ou IBAN
  n'est même pas nommé au-delà de son rôle (« champ secret : mot de passe ») ; aucun cookie, aucune capture d'écran.

À la fin : brouillon au format de ``profils_sites56118`` (contrôlé par ``valider``), avec les **opérations interdites préremplies** pour
tout bouton classé paiement, envoi, dépôt, suppression ou modification du compte par ``nav5673.classify``. Le brouillon est montré en
comparaison avec le profil existant ; « Enregistrer comme nouvelle version » (administrateur) le garde dans la base, JAMAIS activé : les
profils actifs restent ceux livrés avec le logiciel.

Ce module ne contient aucun code tiers : l'idée (enregistrer puis rejouer) vient de l'étude d'OpenBrowser, réécrite.
"""
from datetime import datetime, timezone
import hashlib
import json
import queue
import re
import secrets
import threading
import time

from .common import Stop
from . import nav5673 as nav

TABLE = 'enregistrement56119_brouillons'
# 5.6.119 : brouillons de profils de sites (configuration du cabinet, aucune valeur saisie) : exportés avec la gouvernance
EXPORT = (('gouvernance', 'brouillons_de_profils_de_sites', TABLE, 'desk.sqlite3', None),)
EXPORT_EXCLUES = ()
MAX_ECRANS = 40
MAX_ETAPES = 200
LIAISON = '__axhEnregistrement56119'
_ROLES_SECRETS = (
    ('mot_de_passe', 'mot de passe', re.compile(r'pass|mot de passe|mdp|motdepasse', re.I), 'mot de passe|password'),
    ('code', 'code', re.compile(r'one-time-code|\bcode\b|\bpin\b|\botp\b|cvc|cvv|cryptogramme', re.I), 'code|pin|cryptogramme'),
    ('carte', 'carte bancaire', re.compile(r'cc-|\bcarte\b|\bcard\b|num[ée]ro de carte', re.I), 'carte|card'),
    ('iban', 'IBAN', re.compile(r'\biban\b|\bbic\b|\brib\b', re.I), 'iban|bic|rib'),
)
LIBELLES_SECRETS = {k: v for k, v, _rx, _m in _ROLES_SECRETS}
GENRES_CONSEQUENCE = {'pay': ('paiement', 'Payer ou engager une dépense'), 'send': ('envoi', 'Envoyer, déposer, soumettre ou signer'),
                      'delete': ('suppression', 'Supprimer'), 'account': ('compte', 'Modifier le compte'), 'book': ('reservation', 'Réserver')}

MESSAGES = {
    'role_insuffisant': 'Seul un administrateur enregistre un parcours ou une version de profil.',
    'enregistrement_en_cours': 'Un enregistrement est déjà en cours : terminez-le d’abord.',
    'aucun_enregistrement': 'Aucun enregistrement en cours.',
    'seance_en_cours': 'Une mission du navigateur supervisé est en cours : attendez sa fin pour enregistrer un parcours.',
    'origine_invalide': 'Origine invalide : indiquez l’adresse d’un site (https://…).',
    'origine_non_admise': 'Ce site n’est ni dans un profil, ni dans la liste du cabinet, ni inscrit par l’administrateur.',
    'origine_non_profilable': 'Un profil de site s’applique à un site public en https : cette page locale n’est rattachée à aucun profil.',
    'parcours_vide': 'Rien n’a été relevé : agissez dans la fenêtre du navigateur avant de terminer.',
    'brouillon_invalide': 'Le brouillon ne respecte pas le format des profils : il n’est pas enregistré.',
    'brouillon_introuvable': 'Brouillon introuvable.',
    'deja_version': 'Ce brouillon est déjà enregistré comme version.',
    'navigateur_indisponible': 'Le navigateur supervisé n’a pas pu être ouvert sur ce poste.',
}

# Script injecté dans les pages pendant l'enregistrement : il relève le contrôle utilisé, JAMAIS sa valeur (ni texte saisi, ni option
# choisie au-delà de son libellé visible quand c'est une liste). Les champs secrets ne sont décrits que par leur rôle.
SCRIPT = r'''(() => { if (window.__axhEnr119) return; window.__axhEnr119 = true;
const SECRET = /pass|mot de passe|mdp|one-time-code|\bcode\b|\bpin\b|\botp\b|cvc|cvv|cryptogramme|cc-|\bcarte\b|\bcard\b|\biban\b|\bbic\b|\brib\b/i;
const nom = (e) => { const t = (e.getAttribute && (e.getAttribute('aria-label') || '')) || '';
  if (t) return t; if (e.labels && e.labels.length) return e.labels[0].innerText || '';
  const l = e.closest && e.closest('label'); if (l) return l.innerText || '';
  if (e.tagName === 'INPUT' && /^(submit|button)$/i.test(e.type)) return e.value || '';
  return e.innerText || e.title || e.placeholder || e.getAttribute('name') || ''; };
const role = (e) => { const r = e.getAttribute && e.getAttribute('role'); if (r) return r; const t = (e.tagName || '').toLowerCase();
  const ty = (e.type || '').toLowerCase();
  if (t === 'a') return 'link'; if (t === 'button' || (t === 'input' && /^(submit|button|reset)$/.test(ty))) return 'button';
  if (t === 'select') return 'combobox'; if (t === 'textarea') return 'textbox';
  if (t === 'input') return ty === 'checkbox' ? 'checkbox' : ty === 'radio' ? 'radio' : ty === 'search' ? 'searchbox' : 'textbox';
  return t; };
const sel = (e) => { if (e.id && /^[A-Za-z][\w-]{0,60}$/.test(e.id)) return '#' + e.id;
  const n = e.getAttribute && e.getAttribute('name'); const t = (e.tagName || '').toLowerCase();
  if (n && /^[\w-]{1,60}$/.test(n)) return t + '[name=' + n + ']';
  const d = e.getAttribute && e.getAttribute('data-testid'); if (d && /^[\w-]{1,60}$/.test(d)) return t + '[data-testid=' + d + ']';
  return ''; };
const decrire = (e, action) => { const t = (e.tagName || '').toLowerCase(); const ty = (e.type || '').toLowerCase();
  const ac = ((e.getAttribute && e.getAttribute('autocomplete')) || '').toLowerCase();
  const indices = [ty, ac, e.getAttribute && e.getAttribute('name'), e.id, nom(e)].join(' ');
  const secret = ty === 'password' || SECRET.test(indices);
  return {action: action, role: role(e), nom: secret ? '' : String(nom(e)).trim().slice(0, 120), selecteur: secret ? '' : sel(e),
          secret: secret, indices: secret ? (ty === 'password' ? 'password' : indices.slice(0, 200)) : '', type: ty, balise: t,
          adresse: location.origin + location.pathname, titre: document.title.slice(0, 200)}; };
const cible = (e) => e && e.closest ? (e.closest('button,a,input,select,textarea,[role=button],[role=link],[role=menuitem],[role=tab]') || null) : null;
document.addEventListener('click', (ev) => { const e = cible(ev.target); if (!e) return;
  const t = (e.tagName || '').toLowerCase(); if (t === 'input' && !/^(submit|button|checkbox|radio|reset)$/i.test(e.type || '')) return;
  if (t === 'select' || t === 'textarea') return;
  try { window.__axhEnregistrement56119(JSON.stringify(decrire(e, 'clic'))); } catch (x) {} }, true);
document.addEventListener('change', (ev) => { const e = ev.target; if (!e || !e.tagName) return;
  const t = e.tagName.toLowerCase(); if (!/^(input|select|textarea)$/.test(t)) return;
  if (t === 'input' && /^(submit|button|checkbox|radio|reset)$/i.test(e.type || '')) return;
  try { window.__axhEnregistrement56119(JSON.stringify(decrire(e, t === 'select' ? 'choix' : 'champ_rempli'))); } catch (x) {} }, true);
})();'''


def message(code):
    return MESSAGES.get(str(code or '').split(':')[0], 'Enregistrement impossible.')


def _maintenant():
    return datetime.now(timezone.utc).isoformat()


def ensure_schema(desk):
    """Migration additive : brouillons et versions enregistrés (jamais activés)."""
    desk.db.execute('''CREATE TABLE IF NOT EXISTS %s(id TEXT PRIMARY KEY, profil TEXT NOT NULL, origine TEXT NOT NULL, etat TEXT NOT NULL,
        version TEXT NOT NULL, contenu TEXT NOT NULL, parcours TEXT NOT NULL DEFAULT '{}', empreinte TEXT NOT NULL, par TEXT NOT NULL,
        cree TEXT NOT NULL, version_le TEXT NOT NULL DEFAULT '', version_par TEXT NOT NULL DEFAULT '')''' % TABLE)
    desk.db.commit()


# ================================================================================================ relevé (indépendant du navigateur)
def role_secret(indices):
    """Rôle d'un champ secret (mot_de_passe, code, carte, iban) d'après ses indices techniques, ou ''."""
    t = str(indices or '')
    if t == 'password':
        return 'mot_de_passe'
    for cle, _lib, rx, _m in _ROLES_SECRETS:
        if rx.search(t):
            return cle
    return ''


def _texte(v, n=120):
    return re.sub(r'\s+', ' ', str(v or '')).strip()[:n]


def _selecteur_sur(s):
    """Sélecteur stable accepté par le schéma des profils (``#id``, ``balise[name=x]``, ``balise[data-testid=x]``), sinon ''."""
    s = str(s or '')
    return s if re.fullmatch(r'#[A-Za-z][\w-]{0,60}|[a-z]{1,10}\[(?:name|data-testid)=[\w-]{1,60}\]', s) else ''


def plan_sans_contenu(plan):
    """Plan de page réduit aux contrôles : aucune ligne de texte, aucune valeur de champ, champs secrets réduits à leur rôle."""
    out = []
    for ligne in str(plan or '').splitlines():
        if re.match(r'\s*- texte :', ligne) or ligne.lstrip().startswith('…'):
            continue
        ligne = re.sub(r',? ?valeur="[^"]*"', '', ligne).replace(' ()', '')
        m = re.match(r'(\s*- \w+) "([^"]*)"(.*)$', ligne)
        if m and role_secret(m.group(2)):
            ligne = '%s "(champ secret : %s)"%s' % (m.group(1), LIBELLES_SECRETS[role_secret(m.group(2))], m.group(3))
        out.append(re.sub(r' \[ref=e\d+\]', '', ligne))
    return '\n'.join(out)[:6000]


class Releve:
    """Écrans et étapes relevés pendant l'enregistrement (données nettoyées ; rien n'est lu des valeurs)."""

    def __init__(self, origine):
        self.origine = origine
        self.ecrans = []      # {'adresse', 'titre', 'plan', 'controles': [(rôle, nom)]}
        self.etapes = []      # {'n', 'action', 'role', 'nom', 'selecteur', 'secret', 'ecran'}
        self.verrou = threading.Lock()

    def ecran(self, adresse, titre, plan):
        adresse = nav.history_url(adresse)
        if not adresse.startswith(('http://', 'https://')):
            return
        controles = []
        for role, nom in re.findall(r'-\s+(\w+)\s+"([^"]*)"', plan_sans_contenu(plan)):
            if role in ('button', 'link', 'menuitem', 'tab') and (role, nom) not in controles:
                controles.append((role, nom))
        with self.verrou:
            if self.ecrans and self.ecrans[-1]['adresse'] == adresse and self.ecrans[-1]['titre'] == _texte(titre, 200):
                self.ecrans[-1].update(plan=plan_sans_contenu(plan), controles=controles[:80])
                return
            if len(self.ecrans) < MAX_ECRANS:
                self.ecrans.append({'adresse': adresse, 'titre': _texte(titre, 200), 'plan': plan_sans_contenu(plan), 'controles': controles[:80]})

    def etape(self, brut):
        """Contrôle utilisé, d'après le message de la page (donnée NON fiable : tout est revérifié ici, aucune valeur n'est gardée)."""
        try:
            d = json.loads(brut) if isinstance(brut, str) else dict(brut or {})
        except (ValueError, TypeError):
            return None
        if not isinstance(d, dict) or d.get('action') not in ('clic', 'champ_rempli', 'choix'):
            return None
        secret = role_secret(d.get('indices')) if d.get('secret') else ''
        if not secret:
            secret = role_secret(' '.join(str(d.get(k) or '') for k in ('type', 'nom', 'selecteur'))) if d.get('action') != 'clic' else ''
        role = _texte(d.get('role'), 30).casefold()
        if not re.fullmatch(r'[a-z]{1,30}', role):
            role = 'textbox' if d.get('action') == 'champ_rempli' else 'button'
        e = {'action': d['action'], 'role': role, 'nom': '' if secret else _texte(d.get('nom')),
             'selecteur': '' if secret else _selecteur_sur(d.get('selecteur')), 'secret': secret,
             'adresse': nav.history_url(d.get('adresse') or ''), 'titre': '' if secret else _texte(d.get('titre'), 200)}
        with self.verrou:
            if len(self.etapes) >= MAX_ETAPES:
                return None
            precedent = self.etapes[-1] if self.etapes else None
            if precedent and e['action'] == 'champ_rempli' and all(precedent.get(k) == e[k] for k in ('action', 'role', 'nom', 'selecteur', 'secret')):
                return precedent                     # même champ rempli plusieurs fois : une seule étape
            e['n'] = len(self.etapes) + 1
            e['ecran'] = len(self.ecrans)
            self.etapes.append(e)
        return e

    def public(self):
        with self.verrou:
            return {'origine': self.origine, 'ecrans': [{k: v for k, v in x.items() if k != 'controles'} for x in self.ecrans],
                    'etapes': [dict(x) for x in self.etapes]}


# ================================================================================================ brouillon de profil
def _ident(texte, deja):
    import unicodedata
    plat = unicodedata.normalize('NFKD', str(texte or '')).encode('ascii', 'ignore').decode('ascii').lower()
    base = re.sub(r'[^a-z0-9]+', '-', plat).strip('-')[:30] or 'operation'
    base = base if re.fullmatch(r'[a-z0-9][a-z0-9-]{1,39}', base) else ('op-' + base)[:30]
    ident, n = base, 2
    while ident in deja:
        ident, n = ('%s-%d' % (base, n))[:40], n + 1
    deja.add(ident)
    return ident


def _version_suivante(v):
    m = re.fullmatch(r'(\d{1,3})\.(\d{1,3})\.(\d{1,4})', str(v or ''))
    if not m:
        return '0.1.0'
    return '%s.%d.0' % (m.group(1), int(m.group(2)) + 1)


def _motif_exact(nom):
    return re.escape(_texte(nom, 80).casefold()).replace('\\ ', ' ')


def operations_sensibles(releve):
    """Boutons et liens classés paiement, envoi, suppression, compte ou réservation par ``nav5673.classify`` (écrans et étapes)."""
    vus, out = set(), []
    candidats = [(role, nom, ecran['adresse'], ecran['titre']) for ecran in releve.ecrans for role, nom in ecran['controles']]
    candidats += [(e['role'], e['nom'], e['adresse'], e['titre']) for e in releve.etapes if e['action'] == 'clic' and e['nom']]
    for role, nom, adresse, titre in candidats:
        cle = _texte(nom, 80).casefold()
        if not cle or cle in vus:
            continue
        c = nav.classify('click', nom, role, nav.PageFacts(url=adresse, title=titre, shows_price=True))
        if c is not None:
            vus.add(cle)
            out.append({'genre': c.kind, 'nom': _texte(nom, 80), 'role': role})
    return out


def brouillon(releve, existant=None, ident='', nom=''):
    """Brouillon au format des profils (dict JSON) ; ``valider`` le contrôle. Origines : celles du profil existant ; sinon l'origine
    enregistrée si c'est un site public en https ; sinon ``Stop('origine_non_profilable')``."""
    from . import profils_sites56118 as PS
    from .barriere_reseau56118 import origine, origine_texte
    base = dict(existant.brut) if existant is not None else {}
    o = origine(releve.origine)
    if existant is not None:
        origines = list(base['origines'])
    elif o is not None and o[0] == 'https' and nav.host_kind(o[1]) == 'public':
        origines = [origine_texte(o).replace(':443', '')]
    else:
        raise Stop('origine_non_profilable')
    if not releve.etapes and not releve.ecrans:
        raise Stop('parcours_vide')
    ident = (existant.id if existant is not None else '') or re.sub(r'[^a-z0-9-]+', '-', str(ident or (o[1] if o else 'site')).lower()).strip('-')[:40]
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,39}', ident):
        ident = 'site-enregistre'
    reperes, deja_rep = [], set()
    for e in releve.etapes:
        if e['secret']:
            cle = ('secret', e['secret'])
            if cle in deja_rep:
                continue
            deja_rep.add(cle)
            reperes.append({'id': 'secret-' + e['secret'].replace('_', '-'), 'genre': 'secret', 'role': '',
                            'libelle': dict((k, m) for k, _l, _r, m in _ROLES_SECRETS)[e['secret']], 'selecteur': ''})
            continue
        genre = 'champ' if e['action'] in ('champ_rempli', 'choix') else 'bouton'
        cle = (genre, e['nom'], e['selecteur'])
        if cle in deja_rep or not (e['nom'] or e['selecteur']) or len(reperes) >= 30:
            continue
        deja_rep.add(cle)
        role = e['role'] if re.fullmatch(r'[a-z]+', e['role']) else ''
        reperes.append({'id': _ident('%s-%s' % (genre, e['nom'] or e['selecteur']), {r['id'] for r in reperes}), 'genre': genre, 'role': role,
                        'libelle': _motif_exact(e['nom']) if e['nom'] else '', 'selecteur': e['selecteur']})
    interdites = [dict(x) for x in base.get('interdites') or []]
    deja_op = {x['id'] for x in interdites}
    couverts = ' '.join(m for x in interdites for m in x.get('motifs') or [])
    for op in operations_sensibles(releve):
        if len(interdites) >= 12:
            break
        if existant is not None and PS.operation_interdite(existant, nom=op['nom']) is not None:
            continue                                   # déjà couverte par une opération du profil
        if _motif_exact(op['nom']) in couverts:
            continue
        code, libelle = GENRES_CONSEQUENCE[op['genre']]
        interdites.append({'id': _ident('%s-%s' % (code, op['nom']), deja_op), 'libelle': ('%s : « %s »' % (libelle, op['nom']))[:120],
                           'motifs': [_motif_exact(op['nom'])], 'selecteurs': [], 'requetes': [],
                           'message': '« %s » relevé pendant l’enregistrement : opération réservée à l’avocat (%s).' % (op['nom'][:80], libelle.lower())})
    if not interdites:
        interdites.append({'id': 'envoi', 'libelle': 'Envoyer, déposer, soumettre ou payer', 'motifs': ['envoyer|d[ée]poser|soumettre|payer|signer'],
                           'selecteurs': [], 'requetes': [], 'message': 'Aucune opération sensible relevée : l’envoi reste réservé à l’avocat par prudence.'})
    agent_peut = []
    for e in releve.etapes:
        if e['secret'] or not e['nom']:
            continue
        ligne = {'clic': 'Cliquer « %s ».', 'champ_rempli': 'Remplir « %s ».', 'choix': 'Choisir dans « %s ».'}[e['action']] % e['nom'][:80]
        if ligne not in agent_peut and not any(PS.operation_interdite(_profil_min(interdites), nom=e['nom']) for _ in (0,)):
            agent_peut.append(ligne)
    d = {
        'schema': PS.SCHEMA, 'id': ident, 'version': _version_suivante(base.get('version')) if existant is not None else '0.1.0',
        'nom': _texte(nom or base.get('nom') or (o[1] if o else ident), 80), 'etat': 'a_qualifier', 'origines': origines,
        'origine_reglage': base.get('origine_reglage', ''), 'ressources': list(base.get('ressources') or []),
        'ressources_relevees': bool(base.get('ressources_relevees', False)),
        'parcours': ('Parcours enregistré le %s : %d écran(s), %d étape(s).' % (_maintenant()[:10], len(releve.ecrans), len(releve.etapes)))[:400],
        'agent_peut': agent_peut[:12] or ['Lire les pages du parcours enregistré.'],
        'reserve_avocat': list(dict.fromkeys([x['libelle'] for x in interdites] + list(base.get('reserve_avocat') or [])))[:12],
        'reperes': (reperes + [r for r in base.get('reperes') or [] if r.get('id') not in {x['id'] for x in reperes}])[:30],
        'connexion': list(base.get('connexion') or [{'etape': 'Connexion au site, s’il en faut une : faite par la personne.', 'indice': ''}]),
        'preuves': list(base.get('preuves') or []), 'erreurs': list(base.get('erreurs') or []), 'interdites': interdites[:12],
        'controle': base.get('controle') or 'À qualifier : brouillon tiré d’un parcours enregistré, à relire avant toute version.',
        'regles': list(base.get('regles') or ['sans_doublon']),
        'avertissements': list(dict.fromkeys(list(base.get('avertissements') or []) +
                                             ['Brouillon tiré d’un parcours enregistré : à relire ; jamais activé automatiquement.']))[:12],
        'etranger': base.get('etranger', ''), 'api': base.get('api') or 'Aucune API annoncée.',
    }
    for cle in ('delais', 'leger', 'lecture_http', 'navigateur'):
        if cle in base:
            d[cle] = base[cle]
    PS.valider(d, ident)                       # format contrôlé : ProfilInvalide si le brouillon sort du schéma
    return d


def _profil_min(interdites):
    """Profil minimal pour tester un libellé contre les opérations interdites du brouillon (mêmes règles que ``operation_interdite``)."""
    class P:
        pass
    p = P()
    p.interdites = [type('I', (), {'motifs': tuple(re.compile(r'(?<!\w)(?:%s)' % m, re.I) for m in x['motifs']), 'selecteurs': ()})()
                    for x in interdites]
    return p


def comparer(brouillon_, existant=None):
    """Différences lisibles entre le brouillon et le profil existant : [{'cle', 'avant', 'apres'}] (listes en texte)."""
    avant = dict(existant.brut) if existant is not None else {}
    out = []
    for cle in ('version', 'nom', 'etat', 'origines', 'agent_peut', 'reserve_avocat', 'reperes', 'interdites', 'connexion', 'preuves',
                'avertissements', 'controle', 'parcours'):
        a, b = avant.get(cle), brouillon_.get(cle)
        if a == b:
            continue
        out.append({'cle': cle, 'avant': _lisible(cle, a), 'apres': _lisible(cle, b)})
    return out


def _lisible(cle, v):
    if v is None:
        return '—'
    if cle == 'reperes':
        return ['%s : %s' % (x.get('genre'), x.get('selecteur') or x.get('libelle') or x.get('id')) for x in v]
    if cle == 'interdites':
        return [str(x.get('libelle')) for x in v]
    if cle == 'connexion':
        return [str(x.get('etape')) for x in v]
    if cle == 'preuves':
        return [str(x.get('libelle')) for x in v]
    if isinstance(v, list):
        return [str(x) for x in v]
    return str(v)


# ================================================================================================ enregistreur (navigateur supervisé)
class Enregistreur:
    """Relevé par le protocole DevTools sur l'onglet piloté : liaison ``Runtime.addBinding`` (contrôle utilisé, sans valeur), script
    ajouté à chaque nouveau document, écran relevé à chaque chargement (plan de page sans contenu). Les événements sont traités dans un fil
    à part (jamais dans le fil de la barrière réseau)."""

    def __init__(self, tab, origine):
        self.tab = tab
        self.releve = Releve(origine)
        self.file = queue.Queue()
        self.actif = True
        self._retirer = None
        self._fil = threading.Thread(target=self._boucle, name='enregistrement56119', daemon=True)

    def demarrer(self, url):
        cdp, sid = self.tab.cdp, self.tab.session
        cdp.send('Runtime.addBinding', {'name': LIAISON}, session=sid)
        cdp.send('Page.addScriptToEvaluateOnNewDocument', {'source': SCRIPT}, session=sid)
        self._retirer = cdp.ecouter(('Runtime.bindingCalled', 'Page.loadEventFired'), self._evenement)
        self._fil.start()
        self.tab.aller(url, 'charge')
        self.file.put(('ecran', None))
        return self

    def _evenement(self, msg):
        if not self.actif or msg.get('sessionId') != self.tab.session:
            return
        p = msg.get('params') or {}
        if msg.get('method') == 'Runtime.bindingCalled' and p.get('name') == LIAISON:
            self.file.put(('etape', str(p.get('payload') or '')[:4000]))
        elif msg.get('method') == 'Page.loadEventFired':
            self.file.put(('ecran', None))

    def _boucle(self):
        while True:
            genre, donnee = self.file.get()
            if genre == 'fin':
                return
            try:
                if genre == 'etape':
                    self.releve.etape(donnee)
                else:
                    self._ecran()
            except Exception:   # noqa: BLE001 — une page qui change pendant le relevé : écran ignoré, l'enregistrement continue
                pass

    def _ecran(self):
        url, titre = self.tab.info()
        plan, _n = self.tab.plan()
        self.releve.ecran(url, titre, plan)

    def arreter(self, delai=5):
        try:
            self.file.put(('ecran', None))
            fin = time.monotonic() + delai
            while not self.file.empty() and time.monotonic() < fin:
                time.sleep(0.05)
        finally:
            self.actif = False
            self.file.put(('fin', None))
            if self._retirer is not None:
                self._retirer()
            try:
                self.tab.cdp.send('Runtime.removeBinding', {'name': LIAISON}, session=self.tab.session, timeout=5)
            except Stop:
                pass
        return self.releve


_COURANT = {'enr': None, 'par': '', 'debut': 0.0}
_VERROU = threading.Lock()


def _admin(role):
    if role != 'administrateur':
        raise Stop('role_insuffisant')


def _origine_admise(desk, url):
    from .lecture_http56119 import origine_admise
    return origine_admise(desk, url)


def demarrer(desk, cfg, acteur, role, origine_texte):
    """« Enregistrer un parcours » : navigateur supervisé ouvert sur l'origine (politique de base : la personne agit)."""
    _admin(role)
    from .barriere_reseau56118 import normaliser_origine
    from . import navigateur5673 as N
    try:
        o = normaliser_origine(origine_texte)
    except Stop:
        raise Stop('origine_invalide') from None
    if not _origine_admise(desk, o + '/'):
        raise Stop('origine_non_admise')
    with _VERROU:
        if _COURANT['enr'] is not None:
            raise Stop('enregistrement_en_cours')
        mgr = N.manager(cfg)
        if mgr.session is not None and mgr.session.state not in N.FINALS:
            raise Stop('seance_en_cours')
        try:
            browser = mgr._browser()
            tab = N.Tab(browser.cdp)
        except Stop as ex:
            raise Stop('navigateur_indisponible') from ex
        enr = Enregistreur(tab, o)
        _COURANT.update(enr=enr, par=str(acteur)[:120], debut=time.monotonic())
    try:
        enr.demarrer(o + '/')
    except Stop:
        pass                                      # page lente : l'enregistrement continue, la personne agit dans la fenêtre
    desk.audit('enregistrement56119_debut', {'origine': o, 'par': str(acteur)[:80]})
    return {'ok': True, 'origine': o, 'message': 'Enregistrement en cours : agissez dans la fenêtre du navigateur, puis « Terminer '
                                                 'l’enregistrement ». Rien de ce que vous tapez n’est lu.'}


def etat():
    enr = _COURANT['enr']
    if enr is None:
        return {'en_cours': False}
    r = enr.releve.public()
    return {'en_cours': True, 'origine': r['origine'], 'ecrans': len(r['ecrans']), 'etapes': len(r['etapes']),
            'duree': round(time.monotonic() - _COURANT['debut'])}


def terminer(desk, acteur, role, nom=''):
    """Fin de l'enregistrement : brouillon de profil validé, enregistré (état « brouillon »), comparé au profil existant."""
    _admin(role)
    from . import profils_sites56118 as PS
    with _VERROU:
        enr = _COURANT['enr']
        if enr is None:
            raise Stop('aucun_enregistrement')
        _COURANT['enr'] = None
    releve = enr.arreter()
    return enregistrer_brouillon(desk, releve, acteur, nom, existant=PS.profil_pour(releve.origine + '/', desk))


def enregistrer_brouillon(desk, releve, acteur, nom='', existant=None):
    from . import profils_sites56118 as PS
    try:
        d = brouillon(releve, existant, nom=nom)
    except PS.ProfilInvalide:
        raise Stop('brouillon_invalide') from None
    ensure_schema(desk)
    ident = secrets.token_hex(8)
    contenu = json.dumps(d, ensure_ascii=False, indent=1)
    desk.db.execute('INSERT INTO %s(id, profil, origine, etat, version, contenu, parcours, empreinte, par, cree) VALUES(?,?,?,?,?,?,?,?,?,?)' % TABLE,
                    (ident, d['id'], releve.origine, 'brouillon', d['version'], contenu, json.dumps(releve.public(), ensure_ascii=False),
                     hashlib.sha256(contenu.encode('utf-8')).hexdigest(), str(acteur)[:120], _maintenant()))
    desk.db.commit()
    desk.audit('enregistrement56119_brouillon', {'profil': d['id'], 'version': d['version'], 'etapes': len(releve.etapes), 'par': str(acteur)[:80]})
    return {'ok': True, 'id': ident, 'brouillon': d, 'comparaison': comparer(d, existant), 'existant': existant.marque if existant else '',
            'releve': releve.public(), 'message': 'Brouillon de profil prêt : comparez-le au profil existant. Il n’est pas activé.'}


def lire_brouillon(desk, ident):
    from . import profils_sites56118 as PS
    ensure_schema(desk)
    r = desk.db.execute('SELECT id, profil, origine, etat, version, contenu, parcours, par, cree, version_le, version_par FROM %s WHERE id=?' % TABLE,
                        (str(ident)[:32],)).fetchone()
    if r is None:
        raise Stop('brouillon_introuvable')
    d = json.loads(r[5])
    existant = PS.par_id(r[1])
    return {'id': r[0], 'profil': r[1], 'origine': r[2], 'etat': r[3], 'version': r[4], 'brouillon': d, 'releve': json.loads(r[6] or '{}'),
            'par': r[7], 'cree': r[8], 'version_le': r[9], 'comparaison': comparer(d, existant), 'existant': existant.marque if existant else ''}


def liste(desk, limite=20):
    ensure_schema(desk)
    return [{'id': r[0], 'profil': r[1], 'origine': r[2], 'etat': r[3], 'version': r[4], 'cree': r[5]}
            for r in desk.db.execute('SELECT id, profil, origine, etat, version, cree FROM %s ORDER BY cree DESC LIMIT ?' % TABLE, (int(limite),))]


def nouvelle_version(desk, acteur, role, ident):
    """« Enregistrer comme nouvelle version » (administrateur) : le brouillon devient une version gardée dans la base, contrôlée de nouveau
    par ``valider`` ; JAMAIS activée (les profils actifs restent ceux livrés avec le logiciel)."""
    _admin(role)
    from . import profils_sites56118 as PS
    b = lire_brouillon(desk, ident)
    if b['etat'] == 'version':
        raise Stop('deja_version')
    try:
        PS.valider(b['brouillon'], b['profil'])
    except PS.ProfilInvalide:
        raise Stop('brouillon_invalide') from None
    desk.db.execute("UPDATE %s SET etat='version', version_le=?, version_par=? WHERE id=? AND etat='brouillon'" % TABLE,
                    (_maintenant(), str(acteur)[:120], b['id']))
    desk.db.commit()
    desk.audit('enregistrement56119_version', {'profil': b['profil'], 'version': b['version'], 'par': str(acteur)[:80]})
    return {'ok': True, 'id': b['id'], 'version': b['version'], 'profil': b['profil'], 'active': False,
            'message': 'Version %s du profil « %s » enregistrée. Elle n’est pas activée : les profils en service restent ceux livrés avec '
                       'AxiorHub.' % (b['version'], b['brouillon']['nom'])}


# ================================================================================================ écran et routes (administrateur)
PREFIXE = 'm56119/enregistrement'
MESSAGES['poste_requis'] = 'L’enregistrement d’un parcours se fait sur le poste (navigateur supervisé), pas sur le serveur.'
MESSAGES['methode_refusee'] = 'Action non permise ici.'
MESSAGES['introuvable'] = 'Introuvable.'
STATUTS = {'role_insuffisant': '403 Forbidden', 'brouillon_introuvable': '404 Not Found', 'introuvable': '404 Not Found',
           'methode_refusee': '405 Method Not Allowed', 'enregistrement_en_cours': '409 Conflict', 'seance_en_cours': '409 Conflict',
           'deja_version': '409 Conflict', 'aucun_enregistrement': '409 Conflict'}


def allowed(role, method, api):
    """Administrateur seulement (lecture et écriture)."""
    reste = str(api or '').split('?', 1)[0]
    return (reste == PREFIXE or reste.startswith(PREFIXE + '/')) and role == 'administrateur' and method in ('GET', 'HEAD', 'POST')


def _sortie(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    route = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            if route in ('', 'etat'):
                return _sortie({'enregistrement': etat(), 'brouillons': liste(desk)})
            if route.startswith('brouillon/') and re.fullmatch(r'[0-9a-f]{16}', route[len('brouillon/'):]):
                return _sortie(lire_brouillon(desk, route[len('brouillon/'):]))
            raise Stop('introuvable')
        from .web5634 import _post
        data = _post(env, auth, 20_000)
        if route == 'demarrer':
            from .navigateur5673 import available
            if not available(auth):
                raise Stop('poste_requis')
            return _sortie(demarrer(desk, desk.c, owner, role, str(data.get('origine') or '')))
        if route == 'terminer':
            return _sortie(terminer(desk, owner, role, str(data.get('nom') or '')[:80]))
        if route == 'version':
            return _sortie(nouvelle_version(desk, owner, role, str(data.get('id') or '')[:32]))
        raise Stop('introuvable')
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code not in MESSAGES:
            code = 'navigateur_indisponible' if code.startswith('navigateur') else code
        return _sortie({'error': code, 'message': message(code)}, STATUTS.get(code, '400 Bad Request'))


def section_html(desk, prefix, role=''):
    """Paramètres › IA et automatisations › « Enregistrer un parcours » (sous « Profils de sites ») : administrateur seulement."""
    from html import escape as e
    intro = ('<p class="ax-muted">Ouvrez le navigateur supervisé sur un site et faites vous-même le parcours : AxiorHub relève les écrans, '
             'les contrôles utilisés et leur ordre, jamais ce que vous tapez (un champ rempli est noté « rempli » ; un mot de passe, un code, '
             'une carte ou un IBAN n’est même pas nommé). Il en tire un brouillon de profil, comparé au profil existant. Un brouillon n’est '
             'jamais activé : « Enregistrer comme nouvelle version » le garde pour la relecture.</p>')
    if role != 'administrateur':
        return ('<section class="ax-card n119e" id="enregistrement-parcours"><h2>Enregistrer un parcours</h2>%s<p class="ax-alert" role="status">'
                'Réservé à l’administrateur.</p></section>' % intro)
    lignes = ''.join('<tr><td>%s</td><td><code>%s</code></td><td>%s</td><td>%s</td><td><button class="ax-btn ghost" type="button" '
                     'data-n119e-ouvrir="%s">Voir</button></td></tr>' % (e(x['cree'][:16].replace('T', ' ')), e(x['profil']), e(x['version']),
                                                                         'version (non activée)' if x['etat'] == 'version' else 'brouillon',
                                                                         e(x['id'], quote=True)) for x in liste(desk))
    return ('<section class="ax-card n119e" id="enregistrement-parcours"><h2>Enregistrer un parcours</h2>%s'
            '<form class="n119e-form" data-n119e="demarrer"><label for="n119e-origine">Site à enregistrer</label>'
            '<div class="n119e-ligne"><input id="n119e-origine" name="origine" type="url" required placeholder="https://" autocomplete="off">'
            '<button class="ax-btn" type="submit">Enregistrer un parcours</button></div></form>'
            '<div class="n119e-etat" id="n119e-etat" aria-live="polite"></div><div class="n119e-brouillon" id="n119e-brouillon"></div>'
            '<details class="n119e-liste"><summary>Brouillons et versions</summary><div class="table"><table class="n119e-table"><thead><tr>'
            '<th>Date</th><th>Profil</th><th>Version</th><th>État</th><th></th></tr></thead><tbody>%s</tbody></table></div></details>'
            '<script defer src="%s"></script></section>') % (intro, lignes or '<tr><td colspan="5">Aucun brouillon.</td></tr>',
                                                              e(prefix + '/static/v56119-enregistrement.js', quote=True))
