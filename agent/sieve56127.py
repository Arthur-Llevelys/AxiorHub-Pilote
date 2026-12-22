"""5.6.127 (lot MC, points 2 et 4) : règles Sieve du serveur de messagerie et message d'absence.

**ManageSieve** (RFC 5804) : port 4190 de l'hôte IMAP (réglable), **TLS obligatoire** (STARTTLS ; un serveur qui ne le propose pas est
refusé : le mot de passe ne part jamais en clair), authentification PLAIN avec les identifiants du compte IMAP (lus au coffre). Commandes :
CAPABILITY, LISTSCRIPTS, GETSCRIPT, CHECKSCRIPT, PUTSCRIPT, SETACTIVE, LOGOUT. Serveur sans ManageSieve : la section le dit.

**Le script actif n'est jamais remplacé à l'aveugle** : AxiorHub écrit SON bloc (règles simples, message d'absence) entre deux repères
``# --- AxiorHub début ---`` / ``# --- AxiorHub fin ---`` à l'intérieur du script actif ; les ``require`` sont fusionnés ; le reste du
script est conservé tel quel. Avant tout enregistrement : le serveur vérifie le script (CHECKSCRIPT) ; une copie du script précédent est
gardée dans AxiorHub (``sieve56127_copies``) et peut être remise. Sans script actif, AxiorHub crée et active le script ``axiorhub``.
L'administrateur peut aussi modifier le script en mode texte (vérifié de même).

**Message d'absence** (point 4) : du … au …, objet, texte, une réponse par correspondant tous les N jours (7 par défaut), option « seulement
les contacts connus » (adresses fournies par AxiorHub). Mis en place SUR LE SERVEUR (extension ``vacation``, période par ``date`` /
``relational`` quand le serveur les connaît) : il répond même AxiorHub fermé. Garde-fous RFC 3834 écrits dans le script en plus de ceux de
l'extension : jamais de réponse aux listes (``List-Id``, ``List-Unsubscribe``, ``Precedence: bulk|list|junk``), aux courriels
``Auto-Submitted`` autres que ``no``, ni aux adresses « noreply » ou de robots. La date de fin est aussi celle du mode vacances existant
(``settings568.vacation_until``). Serveur sans Sieve : l'écran le dit et renvoie au message d'absence de la messagerie (Microsoft 365, Gmail).
"""
import base64
from datetime import date, datetime, timezone
from html import escape as e
import json
import re
import socket
import ssl

from .common import Stop

PORT = 4190
DELAI = 20
REGLAGES = 'sieve56127:reglages'
DEBUT, FIN = '# --- AxiorHub début ---', '# --- AxiorHub fin ---'
NOM_DEFAUT = 'axiorhub'
# 5.6.127 : export de réversibilité (``export5688.MODULES_DECLARANTS``)
EXPORT = (('cabinet', 'messages_d_absence', 'sieve56127_absences', 'desk.sqlite3', None),
          ('cabinet', 'copies_des_scripts_sieve', 'sieve56127_copies', 'desk.sqlite3', None))
SCHEMA = '''CREATE TABLE IF NOT EXISTS sieve56127_copies(id INTEGER PRIMARY KEY AUTOINCREMENT, compte TEXT NOT NULL, nom TEXT NOT NULL, contenu TEXT NOT NULL,
  par TEXT NOT NULL, le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sieve56127_absences(compte TEXT PRIMARY KEY, debut TEXT NOT NULL, fin TEXT NOT NULL, objet TEXT NOT NULL, texte TEXT NOT NULL,
  jours INTEGER NOT NULL, contacts_seuls INTEGER NOT NULL, etat TEXT NOT NULL, par TEXT NOT NULL, le TEXT NOT NULL)'''
ROLES = ('administrateur', 'avocat')
CHAMPS = {'expediteur': 'from', 'objet': 'subject', 'destinataire': 'to'}
ACTIONS = ('ranger', 'marquer', 'rediriger')
MAX_SCRIPT = 64 * 1024
MESSAGES = {
    'sieve_absent': 'Le serveur de messagerie ne propose pas ManageSieve (port %d) : réglez les règles et le message d’absence dans votre messagerie '
                    '(Microsoft 365, Gmail, webmail). AxiorHub n’envoie jamais de courriel de lui-même.' % PORT,
    'sieve_tls_absent': 'Le serveur ManageSieve ne propose pas de connexion chiffrée : AxiorHub refuse d’y envoyer le mot de passe.',
    'sieve_identifiants_refuses': 'Le serveur ManageSieve refuse les identifiants du compte.',
    'sieve_script_refuse': 'Le serveur refuse le script : %s',
    'sieve_reponse_invalide': 'Réponse inattendue du serveur ManageSieve.',
    'sieve_vacation_absente': 'Le serveur ne connaît pas l’extension « vacation » : le message d’absence ne peut pas y être mis en place.',
    'regle_invalide': 'Règle incomplète ou invalide.', 'absence_invalide': 'Message d’absence incomplet : dates, objet et texte sont requis.',
    'redirection_non_confirmee': 'Une redirection envoie des courriels hors du cabinet : cochez la confirmation.',
    'role_insuffisant': 'Votre rôle ne permet pas cette action.', 'copie_introuvable': 'Copie introuvable.',
    # 5.6.129 (lot B, étape 5) : règles ordonnées, conditions multiples, extensions annoncées, aperçu et contrôle après écriture
    'sieve_extension_absente': 'Le serveur n’annonce pas l’extension Sieve nécessaire (%s) : la règle n’est pas écrite.',
    'sieve_modifie_entre_temps': 'Le script du serveur a changé depuis l’aperçu : rien n’est écrit. Relancez l’aperçu.',
    'sieve_verification_echouee': 'Le serveur n’a pas gardé le script attendu : la version précédente est remise.',
    'regle_inconnue': 'Règle introuvable : la liste a changé, rechargez la page.',
}
OPTIONS_CHAMP = (('expediteur', 'l’expéditeur contient'), ('objet', 'l’objet contient'), ('destinataire', 'le destinataire contient'),
                 ('taille', 'la taille dépasse (Ko)'))
DRAPEAUX = {'suivi': '\\\\Flagged', 'lu': '\\\\Seen', 'important': '$Important'}   # 5.6.129 : imap4flags (« \\Flagged » dans le script)
MAX_CONDITIONS = 5


def message(code, detail=''):
    base = MESSAGES.get(code, code)
    return base % detail if '%s' in base else base


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def schema(desk):
    for instruction in SCHEMA.split(';'):
        if instruction.strip():
            desk.db.execute(instruction)


# ---------------------------------------------------------------------------------------------------------------- client ManageSieve
def _quote(texte):
    return '"%s"' % str(texte).replace('\\', '\\\\').replace('"', '\\"')


def _litteral(texte):
    data = texte.encode('utf-8')
    return b'{%d+}\r\n' % len(data) + data


class Client:
    """Client ManageSieve minimal (RFC 5804). ``connecteur`` et ``contexte_tls`` servent aux essais (faux serveur)."""

    def __init__(self, hote, port=PORT, delai=DELAI, connecteur=None, contexte_tls=None):
        self.hote, self.port = hote, int(port)
        try:
            self.sock = (connecteur or socket.create_connection)((hote, self.port), delai)
        except OSError:
            raise Stop('sieve_absent') from None
        self.contexte = contexte_tls or ssl.create_default_context()
        self.tampon = b''
        self.capacites = self._capacites()

    # -- lecture
    def _lire(self, n=4096):
        data = self.sock.recv(n)
        if not data:
            raise Stop('sieve_reponse_invalide')
        self.tampon += data

    def _ligne(self):
        while b'\r\n' not in self.tampon:
            if len(self.tampon) > MAX_SCRIPT * 2:
                raise Stop('sieve_reponse_invalide')
            self._lire()
        ligne, self.tampon = self.tampon.split(b'\r\n', 1)
        return ligne

    def _octets(self, n):
        while len(self.tampon) < n:
            self._lire()
        data, self.tampon = self.tampon[:n], self.tampon[n:]
        return data

    def _reponse(self):
        """(statut, texte, lignes) ; une chaîne littérale {n} est lue entière et rendue comme une ligne."""
        lignes = []
        while True:
            ligne = self._ligne()
            m = re.match(rb'^(OK|NO|BYE)\b(.*)$', ligne)
            if m:
                reste = m.group(2).decode('utf-8', 'replace').strip()
                lit = re.search(r'\{(\d+)\}$', reste)
                if lit:
                    reste = self._octets(int(lit.group(1))).decode('utf-8', 'replace')
                    self._ligne()
                texte = re.sub(r'^\([^)]*\)\s*', '', reste).strip().strip('"')
                return m.group(1).decode(), texte, lignes
            lit = re.match(rb'^\{(\d+)\+?\}$', ligne)
            if lit:
                lignes.append(self._octets(int(lit.group(1))))
                continue
            lignes.append(ligne)

    def _commande(self, brut):
        self.sock.sendall(brut if isinstance(brut, bytes) else brut.encode('utf-8') + b'\r\n')
        return self._reponse()

    def _capacites(self):
        statut, _t, lignes = self._reponse()
        if statut != 'OK':
            raise Stop('sieve_reponse_invalide')
        caps = {}
        for l in lignes:
            parts = re.findall(r'"((?:[^"\\]|\\.)*)"', l.decode('utf-8', 'replace'))
            if parts:
                caps[parts[0].upper()] = parts[1] if len(parts) > 1 else ''
        return caps

    # -- session
    def connecter(self, utilisateur, mot_de_passe):
        if 'STARTTLS' not in self.capacites:
            raise Stop('sieve_tls_absent')
        statut, _t, _l = self._commande('STARTTLS')
        if statut != 'OK':
            raise Stop('sieve_tls_absent')
        self.sock = self.contexte.wrap_socket(self.sock, server_hostname=self.hote)
        self.tampon = b''
        self.capacites = self._capacites()          # le serveur renvoie ses capacités après la négociation TLS
        jeton = base64.b64encode(('\0%s\0%s' % (utilisateur, mot_de_passe)).encode('utf-8')).decode('ascii')
        statut, _t, _l = self._commande('AUTHENTICATE "PLAIN" ' + _quote(jeton))
        if statut != 'OK':
            raise Stop('sieve_identifiants_refuses')
        return self

    def extensions(self):
        return set(self.capacites.get('SIEVE', '').lower().split())

    def lister(self):
        statut, _t, lignes = self._commande('LISTSCRIPTS')
        if statut != 'OK':
            raise Stop('sieve_reponse_invalide')
        out = []
        for l in lignes:
            m = re.match(r'^"((?:[^"\\]|\\.)*)"(\s+ACTIVE)?', l.decode('utf-8', 'replace'))
            if m:
                out.append({'nom': m.group(1), 'actif': bool(m.group(2))})
        return out

    def lire(self, nom):
        statut, texte, lignes = self._commande('GETSCRIPT ' + _quote(nom))
        if statut != 'OK':
            raise Stop('sieve_reponse_invalide')
        return (lignes[0] if lignes else b'').decode('utf-8', 'replace')

    def verifier(self, script):
        statut, texte, _l = self._commande(b'CHECKSCRIPT ' + _litteral(script) + b'\r\n')
        return statut == 'OK', texte

    def ecrire(self, nom, script):
        statut, texte, _l = self._commande(_quote(nom).encode('utf-8').join([b'PUTSCRIPT ', b' ']) + _litteral(script) + b'\r\n')
        if statut != 'OK':
            raise Stop('sieve_script_refuse:%s' % texte[:300])

    def activer(self, nom):
        statut, texte, _l = self._commande('SETACTIVE ' + _quote(nom))
        if statut != 'OK':
            raise Stop('sieve_script_refuse:%s' % texte[:300])

    def fermer(self):
        try:
            self._commande('LOGOUT')
        except (Stop, OSError):
            pass
        try:
            self.sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------------------------------------------------------- scripts
def _chaine(texte):
    """Chaîne Sieve : guillemets et barres obliques inverses échappés ; texte sur plusieurs lignes en « text: … . »."""
    texte = str(texte)
    if '\n' in texte:
        lignes = texte.replace('\r\n', '\n').split('\n')
        return 'text:\r\n%s\r\n.\r\n' % '\r\n'.join(('.' + l) if l.startswith('.') else l for l in lignes)
    return '"%s"' % texte.replace('\\', '\\\\').replace('"', '\\"')


def _condition(c):
    """5.6.129 : une condition → test Sieve ; « taille » : taille du courriel au-delà de N Ko (test ``size`` du cœur de Sieve)."""
    if str(c.get('champ') or '') == 'taille':
        try:
            ko = int(str(c.get('contient') or '').strip())
        except ValueError:
            raise Stop('regle_invalide') from None
        if not 1 <= ko <= 1_000_000:
            raise Stop('regle_invalide')
        return 'size :over %dK' % ko
    champ = CHAMPS.get(str(c.get('champ') or ''))
    valeur = ' '.join(str(c.get('contient') or '').split())[:200]
    if not champ or not valeur:
        raise Stop('regle_invalide')
    return 'address :contains "%s" %s' % (champ, _chaine(valeur)) if champ in ('from', 'to') else 'header :contains "subject" %s' % _chaine(valeur)


def conditions_de(r):
    """Conditions d'une règle : liste ``conditions`` (5.6.129) ou la condition simple historique (``champ``, ``contient``)."""
    liste = r.get('conditions') if isinstance(r.get('conditions'), list) else [{'champ': r.get('champ'), 'contient': r.get('contient')}]
    if not 1 <= len(liste) <= MAX_CONDITIONS or not all(isinstance(c, dict) for c in liste):
        raise Stop('regle_invalide')
    return liste


def regle_sieve(r):
    """Une règle → (extensions requises, texte Sieve). 5.6.129 : plusieurs conditions (toutes : ``allof`` ; l'une : ``anyof``), taille,
    drapeau au choix (suivi, lu, important)."""
    tests = [_condition(c) for c in conditions_de(r)]
    action = str(r.get('action') or '')
    cible = ' '.join(str(r.get('cible') or '').split())[:200]
    if action not in ACTIONS:
        raise Stop('regle_invalide')
    test = tests[0] if len(tests) == 1 else '%s (%s)' % ('anyof' if r.get('mode') == 'une' else 'allof', ', '.join(tests))
    if action == 'ranger':
        if not cible:
            raise Stop('regle_invalide')
        return {'fileinto'}, 'if %s {\r\n  fileinto %s;\r\n  stop;\r\n}\r\n' % (test, _chaine(cible))
    if action == 'marquer':
        drapeau = DRAPEAUX.get(str(r.get('drapeau') or 'suivi'))
        if not drapeau:
            raise Stop('regle_invalide')
        return {'imap4flags'}, 'if %s {\r\n  addflag "%s";\r\n}\r\n' % (test, drapeau)
    if not re.fullmatch(r'[^@\s"]+@[^@\s"]+\.[^@\s"]+', cible):
        raise Stop('regle_invalide')
    if not r.get('confirme'):
        raise Stop('redirection_non_confirmee')
    return set(), 'if %s {\r\n  redirect %s;\r\n  keep;\r\n}\r\n' % (test, _chaine(cible))   # une copie reste toujours au cabinet


GARDE_FOUS = ('not exists "list-id"', 'not exists "list-unsubscribe"', 'not header :matches "precedence" ["bulk", "list", "junk"]',
              'anyof (not exists "auto-submitted", header :is "auto-submitted" "no")',
              'not address :localpart :matches "from" ["noreply*", "no-reply*", "ne-pas-repondre*", "nepasrepondre*", "mailer-daemon", "postmaster", "bounce*"]')


def absence_sieve(a, extensions):
    """Bloc ``vacation`` avec la période et les garde-fous. ``extensions`` : celles du serveur (``date`` et ``relational`` pour la période)."""
    if 'vacation' not in extensions:
        raise Stop('sieve_vacation_absente')
    requis = {'vacation'}
    conditions = list(GARDE_FOUS)
    if 'date' in extensions and 'relational' in extensions:
        requis |= {'date', 'relational'}
        conditions = ['currentdate :value "ge" "date" %s' % _chaine(a['debut']), 'currentdate :value "le" "date" %s' % _chaine(a['fin'])] + conditions
    if a.get('contacts'):
        conditions.append('address :is "from" [%s]' % ', '.join(_chaine(x) for x in a['contacts'][:500]))
    texte = _chaine(a['texte'])           # « text: … . » se termine par CRLF : le point-virgule suit sur sa propre ligne
    corps = 'vacation :days %d :subject %s %s;' % (int(a['jours']), _chaine(a['objet']), texte)
    return requis, 'if allof (%s) {\r\n  %s\r\n}\r\n' % (',\r\n          '.join(conditions), corps)


_REQUIRE = re.compile(r'^\s*require\s+(\[[^\]]*\]|"[^"]*")\s*;\s*$', re.M)


def fusionner(existant, extensions, bloc):
    """Script final : ``require`` fusionnés en tête, bloc AxiorHub (remplacé s'il existait), reste du script inchangé. Le bloc note les
    ``require`` d'origine du script : quand le bloc est retiré, la ligne ``require`` redevient exactement celle d'avant."""
    existant = (existant or '').replace('\r\n', '\n')
    debut, fin = existant.find(DEBUT), existant.find(FIN)
    origine = None
    if debut != -1 and fin != -1 and fin > debut:
        m = re.search(r'^# require d.origine : (.*)$', existant[debut:fin], re.M)
        if m:
            origine = set(x for x in m.group(1).split(',') if x)
        existant = existant[:debut] + existant[fin + len(FIN):].lstrip('\n')
    propres = set()
    for m in _REQUIRE.finditer(existant):
        propres |= set(re.findall(r'"([^"]+)"', m.group(1)))
    if origine is not None:
        propres = origine
    requis = propres | set(extensions) if bloc else propres
    reste = _REQUIRE.sub('', existant).strip('\n')
    tete = ('require [%s];\n' % ', '.join('"%s"' % x for x in sorted(requis))) if requis else ''
    marque = '# require d’origine : %s\n' % ','.join(sorted(propres))
    script = tete + (('%s\n%s%s%s\n' % (DEBUT, marque, bloc.replace('\r\n', '\n'), FIN)) if bloc else '') + (reste + '\n' if reste else '')
    return script.replace('\n', '\r\n')


def bloc_axiorhub(regles, absence, extensions):
    requis, morceaux = set(), []
    if absence:
        r, b = absence_sieve(absence, extensions)
        requis |= r
        morceaux.append(b)
    for regle in regles or ():
        r, b = regle_sieve(regle)
        requis |= r
        morceaux.append(b)
    return requis, ''.join(morceaux)


# ---------------------------------------------------------------------------------------------------------------- service
def _suffixe(desk):
    """5.6.129 (lot B, étape 5) : réglages et règles PAR COMPTE ; le compte historique garde exactement ses clés de la 5.6.127."""
    try:
        from .comptes56129 import compte_de_vue
        c = compte_de_vue(desk)
    except Exception:   # noqa: BLE001
        c = ''
    return (':' + c) if c else ''


def reglages(desk):
    r = desk.settings(REGLAGES + _suffixe(desk), {}) or {}
    r = r if isinstance(r, dict) else {}
    try:
        port = int(r.get('port') or PORT)
    except (TypeError, ValueError):
        port = PORT
    return {'hote': str(r.get('hote') or '').strip(), 'port': port}


def ouvrir(desk, connecteur=None, contexte_tls=None):
    from .common import read_secret
    cfg = desk.c.get('mail') or {}
    r = reglages(desk)
    hote = r['hote'] or str(cfg.get('host') or '')
    if not hote:
        raise Stop('sieve_absent')
    client = Client(hote, r['port'], connecteur=connecteur, contexte_tls=contexte_tls)
    try:
        return client.connecter(str(cfg.get('username') or ''), read_secret(cfg['password_file']))
    except Exception:
        client.fermer()
        raise


def compte(desk):
    cfg = desk.c.get('mail') or {}
    return '%s@%s' % (cfg.get('username') or '', cfg.get('host') or '')


def _absence_courante(desk):
    schema(desk)
    row = desk.db.execute("SELECT * FROM sieve56127_absences WHERE compte=? AND etat='active'", (compte(desk),)).fetchone()
    return dict(row) if row else None


def _regles(desk):
    r = desk.settings('sieve56127:regles' + _suffixe(desk), []) or []
    return r if isinstance(r, list) else []


def empreinte_script(texte):
    import hashlib
    return hashlib.sha256((texte or '').replace('\r\n', '\n').encode('utf-8')).hexdigest()


def _preparer(desk, client, regles, absence, effacer_absence):
    """Script proposé : (nom du script actif, script existant, script proposé). 5.6.129 : une extension que le serveur n'annonce pas est
    refusée avant tout envoi (le serveur ne reçoit jamais un script qu'il ne sait pas exécuter)."""
    if absence is None and not effacer_absence:
        absence = _absence_courante(desk)
        if absence:
            absence = dict(absence, contacts=json.loads(desk.settings('sieve56127:contacts', '[]') or '[]') if absence['contacts_seuls'] else [])
    scripts = client.lister()
    actif = next((s['nom'] for s in scripts if s['actif']), '')
    existant = client.lire(actif) if actif else ''
    annoncees = client.extensions()
    requis, bloc = bloc_axiorhub(regles, absence, annoncees)
    manquantes = sorted(x for x in requis if x not in annoncees)
    if manquantes:
        raise Stop('sieve_extension_absente:%s' % ', '.join(manquantes))
    return actif, existant, fusionner(existant, requis, bloc)


def apercu(desk, acteur, regles=None, absence=None, client=None, effacer_absence=False):
    """5.6.129 (lot B, étape 5) : ce qui changerait sur le serveur, SANS rien écrire — différences ligne à ligne et empreinte du script
    actuel, renvoyée à la confirmation (un script modifié entre-temps n'est jamais écrasé)."""
    import difflib
    if acteur[1] not in ROLES:
        raise Stop('role_insuffisant')
    schema(desk)
    regles = _regles(desk) if regles is None else regles
    propre = client is None
    client = client or ouvrir(desk)
    try:
        actif, existant, script = _preparer(desk, client, regles, absence, effacer_absence)
        ok, motif = client.verifier(script)
        if not ok:
            raise Stop('sieve_script_refuse:%s' % motif[:300])
        avant, apres = existant.replace('\r\n', '\n').split('\n'), script.replace('\r\n', '\n').split('\n')
        diff = [l for l in difflib.unified_diff(avant, apres, 'serveur', 'propose', lineterm='', n=1)][2:]
        return {'script': actif or NOM_DEFAUT, 'nouveau': not actif, 'empreinte': empreinte_script(existant), 'diff': diff[:400],
                'ajoutees': sum(1 for l in diff if l.startswith('+')), 'retirees': sum(1 for l in diff if l.startswith('-')),
                'message': 'Aperçu : rien n’est encore écrit sur le serveur.'}
    finally:
        if propre:
            client.fermer()


def appliquer(desk, acteur, regles=None, absence=None, client=None, effacer_absence=False, empreinte=None):
    """Écrit le bloc AxiorHub dans le script actif (ou crée ``axiorhub``) après CHECKSCRIPT ; copie du script précédent gardée.

    5.6.129 (lot B, étape 5) : ``empreinte`` (de l'aperçu) — script du serveur modifié entre-temps : rien n'est écrit ; après l'écriture,
    le script est relu et le script actif contrôlé ; écart : la version précédente est remise (ou le nouveau script désactivé)."""
    if acteur[1] not in ROLES:
        raise Stop('role_insuffisant')
    schema(desk)
    regles = _regles(desk) if regles is None else regles
    propre = client is None
    client = client or ouvrir(desk)
    try:
        actif, existant, script = _preparer(desk, client, regles, absence, effacer_absence)
        if empreinte and empreinte != empreinte_script(existant):
            raise Stop('sieve_modifie_entre_temps')
        ok, motif = client.verifier(script)
        if not ok:
            raise Stop('sieve_script_refuse:%s' % motif[:300])
        nom = actif or NOM_DEFAUT
        if existant:
            desk.db.execute('INSERT INTO sieve56127_copies(compte,nom,contenu,par,le) VALUES (?,?,?,?,?)', (compte(desk), nom, existant, str(acteur[0])[:120], _now()))
            desk.db.commit()
        client.ecrire(nom, script)
        if not actif:
            client.activer(nom)
        _verifier_ecrit(client, nom, script, existant, actif)
        desk.setting('sieve56127:regles' + _suffixe(desk), list(regles))
        desk.audit('sieve56127_ecrit', {'script': nom, 'regles': len(regles), 'absence': bool(absence)})
        return {'ok': True, 'script': nom, 'message': 'Règles enregistrées sur le serveur (script « %s »).' % nom}
    finally:
        if propre:
            client.fermer()


def _verifier_ecrit(client, nom, script, existant, actif):
    """Relit le script écrit et contrôle qu'il est actif ; sinon remet la version précédente (ou désactive le nouveau script)."""
    try:
        relu = client.lire(nom)
        bon = empreinte_script(relu) == empreinte_script(script) and any(x['nom'] == nom and x['actif'] for x in client.lister())
    except (Stop, OSError):
        bon = False
    if bon:
        return
    try:
        if existant:
            client.ecrire(nom, existant)
            client.activer(actif or nom)
        else:
            client.activer('')   # SETACTIVE "" : aucun script actif, comme avant
    except (Stop, OSError):
        pass
    raise Stop('sieve_verification_echouee')


def ordonner(desk, acteur, ordre, client=None, empreinte=None):
    """5.6.129 : règles ordonnées — ``ordre`` = nouvelle position de chaque règle (permutation des indices actuels)."""
    regles = _regles(desk)
    try:
        ordre = [int(x) for x in ordre]
    except (TypeError, ValueError):
        raise Stop('regle_invalide') from None
    if sorted(ordre) != list(range(len(regles))):
        raise Stop('regle_inconnue')
    recu = appliquer(desk, acteur, regles=[regles[i] for i in ordre], client=client, empreinte=empreinte)
    return dict(recu, message='Ordre des règles enregistré sur le serveur.')


def retirer_regle(desk, acteur, index, client=None, empreinte=None):
    regles = _regles(desk)
    try:
        index = int(index)
    except (TypeError, ValueError):
        raise Stop('regle_inconnue') from None
    if not 0 <= index < len(regles):
        raise Stop('regle_inconnue')
    recu = appliquer(desk, acteur, regles=regles[:index] + regles[index + 1:], client=client, empreinte=empreinte)
    return dict(recu, message='Règle retirée du serveur.')


def regle_du_formulaire(data):
    """Règle reçue de l'écran : une ou deux conditions (``champ``/``contient``, ``champ2``/``contient2``), mode « toutes » ou « une »."""
    regle = {k: data.get(k) for k in ('action', 'cible', 'confirme', 'drapeau')}
    conditions = [{'champ': data.get('champ'), 'contient': data.get('contient')}]
    if str(data.get('contient2') or '').strip():
        conditions.append({'champ': data.get('champ2'), 'contient': data.get('contient2')})
    if isinstance(data.get('conditions'), list):
        conditions = data['conditions']
    if len(conditions) == 1:
        regle.update(conditions[0])
    else:
        regle.update(conditions=conditions, mode='une' if data.get('mode') == 'une' else 'toutes')
    return {k: v for k, v in regle.items() if v not in (None, '')}


def valider_absence(data, aujourdhui=None):
    try:
        debut, fin = date.fromisoformat(str(data.get('debut') or '')), date.fromisoformat(str(data.get('fin') or ''))
    except ValueError:
        raise Stop('absence_invalide') from None
    objet = ' '.join(str(data.get('objet') or '').split())[:200]
    texte = str(data.get('texte') or '').strip()[:4000]
    try:
        jours = max(1, min(int(data.get('jours') or 7), 30))
    except (TypeError, ValueError):
        raise Stop('absence_invalide') from None
    if fin < debut or fin < (aujourdhui or date.today()) or not objet or not texte:
        raise Stop('absence_invalide')
    return {'debut': debut.isoformat(), 'fin': fin.isoformat(), 'objet': objet, 'texte': texte, 'jours': jours,
            'contacts_seuls': 1 if str(data.get('contacts_seuls') or '').lower() in ('1', 'on', 'true', 'oui') else 0}


def contacts_connus(desk):
    """Adresses des correspondants des dossiers et des parties du registre (option « seulement les contacts connus »)."""
    adresses = set()
    try:
        from .common import load_matters
        for m in load_matters(desk.c):
            adresses |= {str(c.get('email') or '').lower() for c in (m.get('correspondents') or []) if isinstance(c, dict)}
    except Exception:   # noqa: BLE001
        pass
    try:
        adresses |= {str(r[0]).lower() for r in desk.db.execute("SELECT courriel FROM dossier_parties5697 WHERE courriel<>''")}
    except Exception:   # noqa: BLE001
        pass
    return sorted(a for a in adresses if '@' in a)


def _jour(desk):
    from .catalogue56109 import jour_cabinet
    return date.fromisoformat(jour_cabinet(desk))


def programmer_absence(desk, acteur, data, client=None):
    a = valider_absence(data, _jour(desk))
    contacts = contacts_connus(desk) if a['contacts_seuls'] else []
    if a['contacts_seuls'] and not contacts:
        raise Stop('absence_invalide')
    recu = appliquer(desk, acteur, absence=dict(a, contacts=contacts), client=client)
    schema(desk)
    desk.db.execute('INSERT OR REPLACE INTO sieve56127_absences VALUES (?,?,?,?,?,?,?,?,?,?)',
                    (compte(desk), a['debut'], a['fin'], a['objet'], a['texte'], a['jours'], a['contacts_seuls'], 'active', str(acteur[0])[:120], _now()))
    desk.setting('sieve56127:contacts', json.dumps(contacts))
    from .settings568 import save as _garder568
    try:   # une seule date de fin : celle du mode vacances des suggestions (profil du cabinet)
        _garder568(desk, {'vacation_until': a['fin']})
    except Exception:   # noqa: BLE001 — le message d'absence est en place même si le mode vacances n'a pas pu suivre
        pass
    desk.db.commit()
    return dict(recu, message='Message d’absence en place sur le serveur du %s au %s.' % (_fr(a['debut']), _fr(a['fin'])))


def retirer_absence(desk, acteur, client=None):
    recu = appliquer(desk, acteur, effacer_absence=True, client=client)
    schema(desk)
    desk.db.execute("UPDATE sieve56127_absences SET etat='retiree', le=? WHERE compte=?", (_now(), compte(desk)))
    desk.db.commit()
    return dict(recu, message='Message d’absence retiré du serveur.')


def restaurer(desk, acteur, ident, client=None):
    if acteur[1] != 'administrateur':
        raise Stop('role_insuffisant')
    schema(desk)
    row = desk.db.execute('SELECT * FROM sieve56127_copies WHERE id=? AND compte=?', (int(ident), compte(desk))).fetchone()
    if not row:
        raise Stop('copie_introuvable')
    propre = client is None
    client = client or ouvrir(desk)
    try:
        ok, motif = client.verifier(row['contenu'])
        if not ok:
            raise Stop('sieve_script_refuse:%s' % motif[:300])
        client.ecrire(row['nom'], row['contenu'])
        desk.audit('sieve56127_restaure', {'copie': row['id']})
        return {'ok': True, 'message': 'Script « %s » remis tel qu’il était le %s.' % (row['nom'], row['le'][:10])}
    finally:
        if propre:
            client.fermer()


def ecrire_texte(desk, acteur, nom, script, client=None):
    """Mode texte (administrateur) : vérifié par le serveur avant d'être écrit ; copie de la version précédente gardée."""
    if acteur[1] != 'administrateur':
        raise Stop('role_insuffisant')
    if len(script.encode('utf-8')) > MAX_SCRIPT or not re.fullmatch(r'[A-Za-z0-9 ._-]{1,64}', str(nom or '')):
        raise Stop('regle_invalide')
    propre = client is None
    client = client or ouvrir(desk)
    try:
        ok, motif = client.verifier(script)
        if not ok:
            raise Stop('sieve_script_refuse:%s' % motif[:300])
        if any(s['nom'] == nom for s in client.lister()):
            schema(desk)
            desk.db.execute('INSERT INTO sieve56127_copies(compte,nom,contenu,par,le) VALUES (?,?,?,?,?)',
                            (compte(desk), nom, client.lire(nom), str(acteur[0])[:120], _now()))
            desk.db.commit()
        client.ecrire(nom, script)
        desk.audit('sieve56127_texte', {'script': nom})
        return {'ok': True, 'message': 'Script « %s » vérifié et enregistré.' % nom}
    finally:
        if propre:
            client.fermer()


def fin_automatique(desk, aujourdhui=None):
    """Boucle des automatismes : absence terminée → bloc retiré du serveur (le script reste correct après la date de fin)."""
    try:
        a = _absence_courante(desk)
        if not a or a['fin'] >= (aujourdhui or _jour(desk)).isoformat():
            return False
        retirer_absence(desk, (a['par'], 'avocat'))
        return True
    except Exception:   # noqa: BLE001 — nouvel essai au tour suivant
        return False


def _fr(iso):
    try:
        return date.fromisoformat(iso).strftime('%d/%m/%Y')
    except ValueError:
        return iso


def _vues_des_comptes(desk):
    """5.6.129 (lot B, étape 5) : (identifiant, libellé, vue) de chaque compte inscrit ; un seul compte : le bureau seul."""
    try:
        from . import comptes56129 as C
        lignes = [c for c in C.comptes(desk, migration_automatique=False) if c['actif'] or c['historique']]
        if len(lignes) > 1:
            return [(c['id'], c['libelle'], C.vue(desk, c['id'], lecture=True)) for c in lignes]
    except Exception:   # noqa: BLE001 — registre illisible : la section du compte du cabinet reste entière
        pass
    return [('', '', desk)]


def _etat_du_compte(vue):
    """Absence en place et règles d'un compte (lecture locale seulement, aucune connexion au serveur)."""
    a = _absence_courante(vue)
    locale = vue.db.execute("SELECT * FROM sieve56127_absences WHERE compte=? AND etat='locale'", (compte(vue),)).fetchone()
    absence = ('<p><strong>Absence en place sur le serveur</strong> du %s au %s : « %s ». <button type="button" class="ax-btn ghost" '
               'data-sieve127="retirer_absence">Retirer</button></p>' % (e(_fr(a['debut'])), e(_fr(a['fin'])), e(a['objet']))) if a else ''
    if locale:
        absence += ('<p><strong>Absence confiée à AxiorHub</strong> du %s au %s : « %s » — votre serveur ne permet pas de l’installer ; '
                    'AxiorHub répond tant qu’il tourne (poste éteint ou AxiorHub fermé : pas de réponse). <button type="button" class="ax-btn ghost" '
                    'data-sieve127="retirer_absence">Retirer</button></p>' % (e(_fr(locale['debut'])), e(_fr(locale['fin'])), e(locale['objet'])))
    regles = _regles(vue)
    items = []
    for i, r in enumerate(regles):
        conds = ' %s ' % ('ou' if r.get('mode') == 'une' else 'et')
        texte = conds.join('%s %s « %s »' % (e(c.get('champ', '')), 'dépasse (Ko)' if c.get('champ') == 'taille' else 'contient', e(str(c.get('contient', ''))))
                           for c in conditions_de(r))
        gestes = ('<button type="button" class="ax-btn ghost" data-sieve129="monter" data-index="%d" title="Monter cette règle (elle s’applique '
                  'avant les suivantes)" aria-label="Monter la règle %d">↑</button>' % (i, i + 1) if i else '')
        gestes += ('<button type="button" class="ax-btn ghost" data-sieve129="retirer" data-index="%d" aria-label="Retirer la règle %d">✕</button>' % (i, i + 1))
        items.append('<li>%d. %s → %s %s%s %s</li>' % (i + 1, texte, e(r.get('action', '')), e(r.get('drapeau', '') if r.get('action') == 'marquer' else ''),
                                                      e(r.get('cible', '')), gestes))
    return absence, ''.join(items) or '<li class="ax-muted">Aucune règle enregistrée par AxiorHub.</li>'


def section_html(desk, prefix, role):
    if role not in ROLES:
        return ''
    schema(desk)
    comptes_ = _vues_des_comptes(desk)
    blocs, choix = [], ''
    for n, (cid, libelle, vue) in enumerate(comptes_):
        absence_c, regles_c = _etat_du_compte(vue)
        blocs.append('<div data-sieve129-pour="%s"%s>%s<details><summary>Règles de tri (dans l’ordre où le serveur les applique)</summary>'
                     '<ol class="sv129-regles">%s</ol></details></div>' % (e(cid, quote=True), ' hidden' if n else '', absence_c, regles_c))
    if len(comptes_) > 1:
        choix = ('<p><label>Compte <select data-sieve129-compte aria-label="Compte dont on règle le serveur">%s</select></label></p>' %
                 ''.join('<option value="%s">%s</option>' % (e(cid, quote=True), e(libelle)) for cid, libelle, _v in comptes_))
    admin = ('<details><summary>Mode texte (administrateur)</summary><p>Le script est vérifié par le serveur avant d’être enregistré ; '
             'la version précédente est gardée.</p><form data-sieve127-texte><p><label>Script <input name="nom" value="axiorhub" maxlength="64"></label></p>'
             '<textarea name="script" aria-label="Texte du script Sieve" rows="10" cols="80" spellcheck="false"></textarea><p><button type="button" class="ax-btn ghost" data-sieve127="charger">'
             'Lire le script actif</button> <button type="submit" class="ax-btn">Vérifier et enregistrer</button></p></form></details>') if role == 'administrateur' else ''
    return ('<section class="ax-card" id="sieve56127" data-sieve127-zone><h2>Message d’absence et règles du serveur (Sieve)</h2>'
            '<p>Le message d’absence et les règles sont installés <strong>sur le serveur de messagerie</strong> : ils fonctionnent même AxiorHub fermé. '
            'Si votre serveur ne propose pas Sieve, AxiorHub envoie lui-même le message d’absence tant qu’il tourne (seule exception à la '
            'règle « AxiorHub n’envoie jamais seul », décidée par le cabinet) ; c’est alors dit ici. '
            'Jamais de réponse aux listes de diffusion, aux réponses automatiques ni aux adresses « noreply ». Le serveur vérifie chaque script '
            'avant son enregistrement ; vos autres règles sont conservées.</p>%s%s'
            '<details><summary>Programmer un message d’absence</summary><form data-sieve127-absence>'
            '<p><label>Du <input type="date" name="debut" required></label> <label>au <input type="date" name="fin" required></label></p>'
            '<p><label>Objet <input name="objet" maxlength="200" required value="Absence du cabinet"></label></p>'
            '<p><label>Texte<br><textarea name="texte" rows="5" cols="70" required></textarea></label></p>'
            '<p><label>Une réponse par correspondant tous les <input type="number" name="jours" min="1" max="30" value="7"> jours</label> '
            '<label><input type="checkbox" name="contacts_seuls" value="on"> Seulement les contacts connus des dossiers</label></p>'
            '<p><button type="submit" class="ax-btn">Mettre en place sur le serveur</button></p></form></details>'
            '<details><summary>Ajouter une règle de tri</summary><form data-sieve127-regle><p>Si <select name="champ" aria-label="Partie du courriel examinée">%s</select> '
            '<input name="contient" maxlength="200" required aria-label="Valeur cherchée (ou taille en Ko)"></p>'
            '<p><select name="mode" aria-label="Combinaison des conditions"><option value="toutes">et</option><option value="une">ou</option></select> '
            '<select name="champ2" aria-label="Seconde condition (facultative)">%s</select> <input name="contient2" maxlength="200" '
            'aria-label="Valeur de la seconde condition (facultative)" placeholder="facultatif"></p>'
            '<p>alors <select name="action" aria-label="Ce que fait la règle"><option value="ranger">ranger dans le dossier</option>'
            '<option value="marquer">marquer</option><option value="rediriger">rediriger vers</option></select> '
            '<select name="drapeau" aria-label="Marque posée"><option value="suivi">pour suivi</option><option value="lu">comme lu</option>'
            '<option value="important">comme important</option></select> '
            '<input name="cible" maxlength="200" placeholder="dossier ou adresse"> <label><input type="checkbox" name="confirme" value="on"> '
            'je confirme la redirection hors du cabinet</label> <button type="submit" class="ax-btn ghost">Voir les changements</button></p>'
            '<div data-sieve129-apercu hidden><pre class="sv129-diff"></pre><p><button type="button" class="ax-btn" data-sieve129="confirmer">'
            'Confirmer et écrire sur le serveur</button> <button type="button" class="ax-btn ghost" data-sieve129="annuler">Annuler</button></p></div>'
            '</form></details>%s'
            '<p role="status" data-sieve127-statut></p></section><script defer src="%s/static/v56127-sieve.js"></script>') % (
        choix, ''.join(blocs), ''.join('<option value="%s">%s</option>' % x for x in OPTIONS_CHAMP),
        ''.join('<option value="%s">%s</option>' % x for x in OPTIONS_CHAMP), admin, e(prefix, quote=True))


# ---------------------------------------------------------------------------------------------------------------- API
PREFIXE = 'm56127/sieve/'
ROUTES_GET = ('script',)
REPLI_LOCAL = ('sieve_absent', 'sieve_vacation_absente')
ROUTES_POST = ('absence', 'retirer_absence', 'regle', 'texte', 'apercu', 'regles/ordre', 'regles/retirer')   # 5.6.129 : aperçu, ordre, retrait
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
           'sieve_absent': '409 Conflict', 'sieve_tls_absent': '409 Conflict', 'sieve_vacation_absente': '409 Conflict'}


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return route in ROUTES_GET and role == 'administrateur'
    if method != 'POST' or route not in ROUTES_POST:
        return False
    return role == 'administrateur' if route == 'texte' else role in ROLES


def script_actif(desk, acteur, client=None):
    if acteur[1] != 'administrateur':
        raise Stop('role_insuffisant')
    propre = client is None
    client = client or ouvrir(desk)
    try:
        nom = next((s['nom'] for s in client.lister() if s['actif']), '')
        return {'nom': nom, 'script': client.lire(nom) if nom else ''}
    finally:
        if propre:
            client.fermer()


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        owner, role = actor(env)
        if not allowed(role, method, name):
            raise Stop('introuvable')
        route = name.split('?', 1)[0][len(PREFIXE):]
        acteur = (owner, role)
        if args.get('compte'):   # 5.6.129 (lot B, étape 5) : règles et absence du compte choisi
            from .comptes56129 import vue_demandee
            desk = vue_demandee(desk, args.get('compte'))
        if route == 'script':
            return _out(script_actif(desk, acteur))
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'absence':
            valider_absence(data, _jour(desk))   # refus clair avant toute connexion
            try:
                return _out(programmer_absence(desk, acteur, data))
            except Stop as ex:
                if str(ex).split(':')[0] not in REPLI_LOCAL:
                    raise
                return _out(programmer_absence_locale(desk, acteur, data))   # D10 : serveur sans Sieve ou sans « vacation » : AxiorHub répond
        if route == 'retirer_absence':
            schema(desk)
            if desk.db.execute("SELECT 1 FROM sieve56127_absences WHERE compte=? AND etat='locale'", (compte(desk),)).fetchone():
                return _out(retirer_absence_locale(desk, acteur))
            return _out(retirer_absence(desk, acteur))
        if route == 'texte':
            return _out(ecrire_texte(desk, acteur, str(data.get('nom') or ''), str(data.get('script') or '').replace('\r\n', '\n').replace('\n', '\r\n')))
        empreinte = str(data.get('empreinte') or '') or None
        if route == 'regles/ordre':
            return _out(ordonner(desk, acteur, data.get('ordre') if isinstance(data.get('ordre'), list) else str(data.get('ordre') or '').split(','),
                                 empreinte=empreinte))
        if route == 'regles/retirer':
            return _out(retirer_regle(desk, acteur, data.get('index'), empreinte=empreinte))
        regle = regle_du_formulaire(data)
        regle_sieve(regle)                       # refus clair avant toute connexion
        if route == 'apercu':
            return _out(apercu(desk, acteur, regles=_regles(desk) + [regle]))
        return _out(appliquer(desk, acteur, regles=_regles(desk) + [regle], empreinte=empreinte))
    except Stop as ex:
        brut = str(ex)
        code, _, detail = brut.partition(':')
        return _out({'error': code, 'message': message(code, detail)}, STATUTS.get(code, '400 Bad Request'))


def programmer_absence_locale(desk, acteur, data):
    """D10 : serveur sans Sieve (ou sans « vacation ») : l'absence est confiée à AxiorHub (``absence_locale56127``), qui répond tant qu'il
    tourne. Seule exception à la règle « AxiorHub n'envoie jamais seul », décidée par l'avocat le 19 décembre 2026."""
    if acteur[1] not in ROLES:
        raise Stop('role_insuffisant')
    a = valider_absence(data, _jour(desk))
    contacts = contacts_connus(desk) if a['contacts_seuls'] else []
    if a['contacts_seuls'] and not contacts:
        raise Stop('absence_invalide')
    schema(desk)
    desk.db.execute('INSERT OR REPLACE INTO sieve56127_absences VALUES (?,?,?,?,?,?,?,?,?,?)',
                    (compte(desk), a['debut'], a['fin'], a['objet'], a['texte'], a['jours'], a['contacts_seuls'], 'locale', str(acteur[0])[:120], _now()))
    desk.setting('sieve56127:contacts', json.dumps(contacts))
    desk.db.commit()
    try:
        from .settings568 import save as _garder568
        _garder568(desk, {'vacation_until': a['fin']})
    except Exception:   # noqa: BLE001
        pass
    desk.audit('absence56127_locale', {'fin': a['fin']})
    return {'ok': True, 'mode': 'locale', 'message': 'Votre serveur ne permet pas de l’installer : AxiorHub répondra lui-même du %s au %s, '
            'tant qu’il tourne (poste éteint ou AxiorHub fermé : pas de réponse).' % (_fr(a['debut']), _fr(a['fin']))}


def retirer_absence_locale(desk, acteur):
    if acteur[1] not in ROLES:
        raise Stop('role_insuffisant')
    schema(desk)
    desk.db.execute("UPDATE sieve56127_absences SET etat='retiree', le=? WHERE compte=? AND etat='locale'", (_now(), compte(desk)))
    desk.db.commit()
    desk.audit('absence56127_locale_retiree', {})
    return {'ok': True, 'message': 'Message d’absence retiré.'}
