"""5.6.129 (lot SV, SV2) : contrôle préalable du serveur minimal — DNS, ports, mémoire, disque, Docker — et réparation guidée.

Constat de l'avocat (20 décembre 2026) : l'installation serveur est jugée lourde. Le serveur minimal (``deploy/minimal56129/``) ne démarre
qu'AxiorHub derrière un mandataire HTTPS automatique ; avant de démarrer, ``installer.sh`` lance ce contrôle et propose une réparation
lisible pour chaque point en échec.

Trois couches, séparées pour être vérifiables :

1. **fonctions pures** (``controle_*``, ``evaluer``, ``rapport_texte``, ``rapport_json``, ``analyser_*``) : toutes les entrées sont
   injectées (adresses résolues, état des ports, mémoire, disque, Docker) ; aucune n'ouvre de fichier, de socket ni de processus ;
2. **relevé des faits** (``relever_faits``) : n'est appelé QUE par la ligne de commande, sur le serveur, par l'installateur lancé par
   l'administrateur ; chaque accès au système (résolution DNS, essai d'écoute sur un port, lecture de ``/proc/meminfo``, ``docker``)
   passe par une fonction injectable ;
3. **page web** (``section_html``, ``allowed``, ``api`` sous ``m56129/preflight/``) : lecture seule du DERNIER rapport écrit par
   l'installateur, réservée à l'administrateur. Le web n'exécute jamais de commande système et ne relance jamais le contrôle : il montre
   la commande à lancer sur le serveur.

Le rapport ne contient aucun secret : nom choisi, adresses du serveur, état des contrôles et réparations proposées.

Ligne de commande (depuis la racine du dépôt) :
``python3 -m agent.preflight56129 --domaine axiorhub.example.test [--mode caddy|apache] [--tls acme|interne] [--option nextcloud]
[--option onlyoffice] [--ip-publique 192.0.2.10] [--deja-installe] [--ecrire rapport.json] [--format texte|json|ids]``
Code de sortie : 0 prêt (éventuellement avec réserves), 1 au moins un point à corriger, 2 erreur d'utilisation.
"""
import ipaddress
import json
import re

PREFIXE = 'm56129/preflight/'
VERSION_RAPPORT = 1
NOM_RAPPORT = 'preflight56129.json'
TAILLE_MAX_RAPPORT = 262144
SCRIPT = 'sudo bash deploy/minimal56129/installer.sh'
AJOUT_OPTION = 'sudo bash deploy/minimal56129/ajouter-option.sh'

MODES = ('caddy', 'apache')
TLS = ('acme', 'interne')
OPTIONS = ('nextcloud', 'onlyoffice')
NIVEAUX = ('ok', 'attention', 'echec')
ETIQUETTES = {'ok': 'OK', 'attention': 'ATTENTION', 'echec': 'ÉCHEC'}
RESULTATS = {'pret': 'Serveur prêt : l’installation peut démarrer.',
             'pret_avec_reserves': 'Serveur utilisable : l’installation peut démarrer, mais lisez les points signalés.',
             'a_corriger': 'Installation suspendue : corrigez les points en échec, puis relancez le contrôle.'}

# Besoins (Mo) : (minimum, conseillé). Le minimum tient compte de la mémoire réellement visible sur une offre « 2 Go » ou « 4 Go ».
BESOINS = {
    'base': {'memoire_mo': (1900, 3800), 'disque_mo': (10000, 20000)},
    'nextcloud': {'memoire_mo': (1000, 2000), 'disque_mo': (10000, 50000)},
    'onlyoffice': {'memoire_mo': (1900, 3800), 'disque_mo': (5000, 10000)},
}
ARCHITECTURES = {'x86_64': 'amd64', 'amd64': 'amd64', 'aarch64': 'arm64', 'arm64': 'arm64'}
SYSTEMES = ('debian', 'ubuntu')
SERVEURS_WEB = {'apache2': 'Apache', 'httpd': 'Apache', 'nginx': 'nginx', 'caddy': 'Caddy', 'lighttpd': 'lighttpd',
                'traefik': 'Traefik', 'haproxy': 'HAProxy'}
APACHE = ('apache2', 'httpd')
NOTRE_MANDATAIRE = ('docker-proxy', 'rootlessport')
# Noms qu'aucune autorité publique ne certifie (RFC 2606, RFC 6761) : réservés aux essais et aux réseaux internes.
SUFFIXES_RESERVES = ('.test', '.example', '.invalid', '.localhost', '.local', '.internal', '.lan', '.home.arpa')
DOMAINES_EXEMPLE = ('example.com', 'example.net', 'example.org')
NOM_DOMAINE = re.compile(r'^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$')
MESSAGES = {'role_insuffisant': 'Réservé à l’administrateur.', 'rapport_absent': 'Aucun rapport de contrôle sur ce serveur.',
            'rapport_illisible': 'Le dernier rapport de contrôle est illisible.'}


# ------------------------------------------------------------------------------------------------------------ fonctions pures
def _controle(ident, titre, niveau, detail, reparation=''):
    assert niveau in NIVEAUX
    return {'id': ident, 'titre': titre, 'niveau': niveau, 'detail': detail, 'reparation': reparation}


def normaliser_domaine(nom):
    nom = str(nom or '').strip().rstrip('.').lower()
    if nom.startswith(('http://', 'https://')):
        nom = nom.split('://', 1)[1]
    return nom.split('/', 1)[0]


def domaine_valide(nom):
    return bool(NOM_DOMAINE.match(normaliser_domaine(nom)))


def domaine_reserve(nom):
    nom = normaliser_domaine(nom)
    return nom.endswith(SUFFIXES_RESERVES) or any(nom == d or nom.endswith('.' + d) for d in DOMAINES_EXEMPLE)


def _ip(valeur):
    try:
        return ipaddress.ip_address(str(valeur).strip().split('%', 1)[0])
    except ValueError:
        return None


def adresse_publique(valeur):
    ip = _ip(valeur)
    return bool(ip) and ip.is_global


def controle_systeme(systeme):
    s = dict(systeme or {})
    ident, version, arch = str(s.get('id') or '').lower(), str(s.get('version') or ''), str(s.get('arch') or '')
    nom = ('%s %s' % (ident.capitalize() or 'Système inconnu', version)).strip()
    if s.get('root') is False:
        return _controle('systeme', 'Système', 'echec', '%s : le contrôle ne dispose pas des droits d’administration.' % nom,
                         'Relancez avec les droits d’administration : %s' % SCRIPT)
    if arch and arch not in ARCHITECTURES:
        return _controle('systeme', 'Système', 'echec', '%s : processeur %s non pris en charge (AxiorHub est construit pour amd64 et '
                         'arm64).' % (nom, arch), 'Choisissez un serveur à processeur x86_64 (amd64) ou ARM 64 bits (arm64).')
    if ident not in SYSTEMES:
        return _controle('systeme', 'Système', 'attention', '%s : système non essayé ; Debian 12 ou Ubuntu 22.04/24.04 sont attendus. '
                         'Docker suffit en principe, mais l’installateur ne sait pas installer Docker ici.' % nom,
                         'Si possible, réinstallez le serveur en Debian 12 ou Ubuntu 24.04 (proposé par tous les hébergeurs).')
    return _controle('systeme', 'Système', 'ok', '%s (%s), droits d’administration.' % (nom, ARCHITECTURES.get(arch, arch or '?')))


def controle_docker(docker):
    d = dict(docker or {})
    if not d.get('present'):
        return _controle('docker', 'Docker', 'echec', 'Docker n’est pas installé sur ce serveur.',
                         'L’installateur peut l’installer pour vous depuis le dépôt officiel de Docker (il vous le propose). '
                         'Sinon : %s --installer-docker' % SCRIPT)
    if not d.get('demon'):
        return _controle('docker', 'Docker', 'echec', 'Docker est installé mais son service ne répond pas.',
                         'Démarrez-le et activez-le au démarrage : sudo systemctl enable --now docker')
    if not d.get('compose'):
        return _controle('docker', 'Docker', 'echec', 'Docker est présent, mais pas son module « docker compose ».',
                         'Installez le module : sudo apt-get install -y docker-compose-plugin (dépôt officiel de Docker), '
                         'ou laissez l’installateur réinstaller Docker : %s --installer-docker' % SCRIPT)
    return _controle('docker', 'Docker', 'ok', 'Docker %s et docker compose sont prêts.' % (d.get('version') or ''))


def controle_domaine(domaine, tls='acme'):
    nom = normaliser_domaine(domaine)
    if not nom:
        return _controle('domaine', 'Nom du serveur', 'echec', 'Aucun nom n’a été choisi pour le serveur.',
                         'Choisissez un nom dans le domaine du cabinet (par exemple axiorhub.<votre-domaine>) et relancez : '
                         '%s --domaine <nom>' % SCRIPT)
    if not domaine_valide(nom):
        return _controle('domaine', 'Nom du serveur', 'echec', '« %s » n’est pas un nom de serveur valide.' % nom,
                         'Utilisez seulement des lettres, des chiffres, des tirets et des points (pas d’adresse web complète, '
                         'pas d’espace) : %s --domaine <nom>' % SCRIPT)
    if domaine_reserve(nom) and tls == 'acme':
        return _controle('domaine', 'Nom du serveur', 'echec', '« %s » est un nom d’essai ou de réseau interne : aucune autorité ne '
                         'délivre de certificat public pour lui.' % nom,
                         'Choisissez un nom dans le domaine public du cabinet, ou, pour un serveur joignable seulement depuis le réseau '
                         'du cabinet, utilisez un certificat interne : %s --tls-interne' % SCRIPT)
    return _controle('domaine', 'Nom du serveur', 'ok', '« %s » est un nom valide.' % nom)


def controle_dns(domaine, resolution, adresses_serveur, tls='acme'):
    """``resolution`` : {'adresses': [...], 'erreur': ''} ; ``adresses_serveur`` : adresses locales et adresse publique connue."""
    nom = normaliser_domaine(domaine)
    if not domaine_valide(nom):
        return _controle('dns', 'DNS', 'echec', 'Non vérifié : le nom du serveur est invalide.', 'Corrigez d’abord le nom du serveur.')
    res = dict(resolution or {})
    trouvees = sorted({str(a) for a in (res.get('adresses') or []) if _ip(a)}, key=lambda a: (':' in a, a))
    serveur = {str(_ip(a)) for a in (adresses_serveur or []) if _ip(a)}
    publiques = sorted(a for a in serveur if adresse_publique(a))
    cible = ', '.join(publiques) or 'l’adresse publique de ce serveur (indiquée par votre hébergeur)'
    if tls == 'interne' and domaine_reserve(nom):
        if trouvees and serveur & set(trouvees):
            return _controle('dns', 'DNS', 'ok', '%s désigne ce serveur sur le réseau interne (%s).' % (nom, ', '.join(trouvees)))
        return _controle('dns', 'DNS', 'attention', 'Nom interne : %s ne désigne pas encore ce serveur depuis ce poste.' % nom,
                         'Ajoutez %s dans le DNS interne du cabinet (ou dans la box) vers l’adresse locale du serveur ; les postes '
                         'devront approuver le certificat interne une fois.' % nom)
    if not trouvees:
        detail = '%s n’est pas encore déclaré dans le DNS%s.' % (nom, (' (%s)' % res['erreur']) if res.get('erreur') else '')
        return _controle('dns', 'DNS', 'echec', detail,
                         'Chez le gestionnaire du domaine (registraire), créez un enregistrement A « %s » vers %s. La prise en compte '
                         'prend de quelques minutes à quelques heures ; relancez ensuite le contrôle.' % (nom, cible))
    privees = [a for a in trouvees if not adresse_publique(a)]
    if tls == 'acme' and len(privees) == len(trouvees):
        return _controle('dns', 'DNS', 'echec', '%s pointe vers une adresse privée (%s) : l’autorité de certification ne peut pas '
                         'joindre ce serveur.' % (nom, ', '.join(trouvees)),
                         'Faites pointer l’enregistrement A vers %s, ou utilisez un certificat interne : %s --tls-interne' % (cible, SCRIPT))
    justes = [a for a in trouvees if a in serveur]
    if not serveur or (not justes and not publiques and all(adresse_publique(a) for a in trouvees)):
        # serveur derrière une box ou un pare-feu (adresses locales seulement) : impossible de conclure sans l'adresse publique
        return _controle('dns', 'DNS', 'attention', '%s pointe vers %s, mais l’adresse publique de ce serveur n’a pas pu être '
                         'déterminée.' % (nom, ', '.join(trouvees)),
                         'Vérifiez dans l’espace client de l’hébergeur que l’adresse du serveur est bien %s, ou relancez avec '
                         '--ip-publique <adresse>.' % ', '.join(trouvees))
    fausses = [a for a in trouvees if a not in serveur]
    if not justes:
        return _controle('dns', 'DNS', 'echec', '%s pointe vers %s, qui n’est pas ce serveur (%s).' % (
            nom, ', '.join(trouvees), ', '.join(sorted(serveur, key=lambda a: (':' in a, a)))),
            'Chez le registraire, remplacez la valeur de l’enregistrement A de « %s » par %s et supprimez tout enregistrement AAAA '
            'qui n’est pas celui du serveur. Si le serveur est derrière une box ou un pare-feu qui redirige les ports 80 et 443, relancez '
            'avec --ip-publique <adresse de la box>.' % (nom, cible))
    if fausses:
        return _controle('dns', 'DNS', 'attention', '%s pointe vers ce serveur (%s), mais aussi vers %s.' % (
            nom, ', '.join(justes), ', '.join(fausses)),
            'Supprimez ou corrigez chez le registraire l’enregistrement qui donne %s (souvent un ancien AAAA en IPv6) : '
            'l’autorité de certification peut essayer cette adresse en premier.' % ', '.join(fausses))
    return _controle('dns', 'DNS', 'ok', '%s pointe vers ce serveur (%s).' % (nom, ', '.join(justes)))


def _qui(etat):
    par = str((etat or {}).get('par') or '').strip()
    return par, SERVEURS_WEB.get(par, par)


def controle_port(port, etat, mode='caddy', deja_installe=False):
    """``etat`` : {'etat': 'libre' | 'pris' | 'inconnu', 'par': nom du programme qui écoute (facultatif)}."""
    e = dict(etat or {})
    statut = e.get('etat')
    par, nom = _qui(e)
    ident, titre = 'port_%d' % port, 'Port %d' % port
    if mode == 'apache' and port in (80, 443):
        if statut == 'pris' and par in APACHE:
            return _controle(ident, titre, 'ok', 'Tenu par l’Apache du cabinet, comme prévu.')
        if statut == 'pris':
            return _controle(ident, titre, 'attention', 'Tenu par %s et non par Apache.' % (nom or 'un autre programme'),
                             'Le mode « Apache existant » suppose qu’Apache réponde sur ce port. Sinon, revenez au mode conseillé '
                             '(HTTPS automatique) : %s --https-automatique' % SCRIPT)
        if statut == 'libre':
            return _controle(ident, titre, 'attention', 'Aucun programme n’écoute : Apache ne semble pas démarré.',
                             'Démarrez Apache (sudo systemctl enable --now apache2), ou revenez au mode conseillé : '
                             '%s --https-automatique' % SCRIPT)
        return _controle(ident, titre, 'attention', 'État du port non vérifiable.', 'Vérifiez : sudo ss -ltnp \'sport = :%d\'' % port)
    if statut == 'libre':
        return _controle(ident, titre, 'ok', 'Libre.')
    if statut == 'pris' and deja_installe and (par in NOTRE_MANDATAIRE or not par):
        return _controle(ident, titre, 'ok', 'Déjà utilisé par AxiorHub (installation existante).')
    if statut == 'pris':
        if port in (80, 443) and par in APACHE:
            return _controle(ident, titre, 'echec', 'Déjà pris par Apache, déjà installé sur ce serveur.',
                             'Deux choix : garder Apache et y brancher AxiorHub (exemple fourni, rien n’est imposé) : '
                             '%s --apache-existant ; ou, si Apache ne sert à rien d’autre : sudo systemctl disable --now apache2, puis '
                             'relancez le contrôle.' % SCRIPT)
        if port in (80, 443) and par in SERVEURS_WEB:
            return _controle(ident, titre, 'echec', 'Déjà pris par %s.' % nom,
                             'Arrêtez %s s’il ne sert plus (sudo systemctl disable --now %s), ou faites-lui transmettre le nom du '
                             'serveur vers 127.0.0.1:8626 et installez AxiorHub en mode « mandataire existant » : %s --apache-existant '
                             '(le principe est le même qu’avec Apache).' % (nom, par, SCRIPT))
        return _controle(ident, titre, 'echec', 'Déjà pris par %s.' % (nom or 'un programme non identifié'),
                         'Identifiez le programme : sudo ss -ltnp \'sport = :%d\' ; arrêtez-le, ou choisissez un autre serveur.' % port)
    return _controle(ident, titre, 'attention', 'État du port non vérifiable (droits insuffisants ou outil absent).',
                     'Relancez le contrôle avec les droits d’administration : %s --controle-seul' % SCRIPT)


def besoins(options=()):
    mem = [BESOINS['base']['memoire_mo'][0], BESOINS['base']['memoire_mo'][1]]
    dsk = [BESOINS['base']['disque_mo'][0], BESOINS['base']['disque_mo'][1]]
    for o in options or ():
        if o in BESOINS and o != 'base':
            mem = [mem[0] + BESOINS[o]['memoire_mo'][0], mem[1] + BESOINS[o]['memoire_mo'][1]]
            dsk = [dsk[0] + BESOINS[o]['disque_mo'][0], dsk[1] + BESOINS[o]['disque_mo'][1]]
    return {'memoire_mo': tuple(mem), 'disque_mo': tuple(dsk)}


def _go(mo):
    return ('%.1f' % (mo / 1024.0)).replace('.', ',') + ' Go'


def _avec(options):
    noms = {'nextcloud': 'Nextcloud', 'onlyoffice': 'OnlyOffice'}
    return (' avec ' + ' et '.join(noms[o] for o in options if o in noms)) if options else ''


def controle_memoire(memoire_mo, options=(), swap_mo=None):
    mini, conseil = besoins(options)['memoire_mo']
    if memoire_mo is None:
        return _controle('memoire', 'Mémoire', 'attention', 'Mémoire non mesurée.', 'Vérifiez l’offre : au moins %s%s.' % (
            _go(mini), _avec(options)))
    swap = '' if swap_mo is None else ' (fichier d’échange : %s)' % _go(swap_mo)
    echange = ('Ajoutez un fichier d’échange de 2 Go, qui dépanne sans remplacer la mémoire : sudo fallocate -l 2G /swapfile && sudo chmod '
               '600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile && echo \'/swapfile none swap sw 0 0\' | sudo tee -a /etc/fstab')
    if memoire_mo < mini:
        return _controle('memoire', 'Mémoire', 'echec', '%s de mémoire%s ; il faut au moins %s%s.' % (
            _go(memoire_mo), swap, _go(mini), _avec(options)),
            'Passez à une offre d’au moins %s chez l’hébergeur%s.' % (
                _go(conseil), ', ou retirez une option' if options else '') + (' ' + echange if not swap_mo else ''))
    if memoire_mo < conseil:
        return _controle('memoire', 'Mémoire', 'attention', '%s de mémoire%s : suffisant, mais %s sont conseillés%s.' % (
            _go(memoire_mo), swap, _go(conseil), _avec(options)), echange if not swap_mo else
            'Fonctionnement possible ; une offre de %s rendra l’analyse des documents plus confortable.' % _go(conseil))
    return _controle('memoire', 'Mémoire', 'ok', '%s de mémoire%s.' % (_go(memoire_mo), swap))


def controle_disque(disque_libre_mo, options=(), chemin=''):
    mini, conseil = besoins(options)['disque_mo']
    lieu = (' (%s)' % chemin) if chemin else ''
    if disque_libre_mo is None:
        return _controle('disque', 'Disque', 'attention', 'Espace libre non mesuré%s.' % lieu, 'Il faut au moins %s libres%s.' % (
            _go(mini), _avec(options)))
    if disque_libre_mo < mini:
        return _controle('disque', 'Disque', 'echec', '%s libres%s ; il faut au moins %s%s.' % (
            _go(disque_libre_mo), lieu, _go(mini), _avec(options)),
            'Libérez de la place (sudo docker system prune retire les images inutilisées ; vérifiez /var/log) ou agrandissez le disque '
            'chez l’hébergeur (%s conseillés).' % _go(conseil))
    if disque_libre_mo < conseil:
        return _controle('disque', 'Disque', 'attention', '%s libres%s : suffisant pour démarrer ; %s conseillés pour les documents et '
                         'les sauvegardes%s.' % (_go(disque_libre_mo), lieu, _go(conseil), _avec(options)),
                         'Prévoyez un disque plus grand avant que les dossiers ne grossissent, et une copie des sauvegardes hors du serveur.')
    return _controle('disque', 'Disque', 'ok', '%s libres%s.' % (_go(disque_libre_mo), lieu))


def evaluer(faits, maintenant=''):
    """Rapport complet à partir des faits relevés (dictionnaire) ; fonction pure."""
    f = dict(faits or {})
    mode = f.get('mode') if f.get('mode') in MODES else 'caddy'
    tls = f.get('tls') if f.get('tls') in TLS else 'acme'
    options = [o for o in OPTIONS if o in (f.get('options') or ())]
    domaine = normaliser_domaine(f.get('domaine'))
    ports = {int(k): v for k, v in dict(f.get('ports') or {}).items() if str(k).isdigit()}
    port_axiorhub = int(f.get('port_axiorhub') or 8626)
    deja = bool(f.get('deja_installe'))
    adresses = list(f.get('adresses_serveur') or [])
    if f.get('ip_publique'):
        adresses.append(f['ip_publique'])
    controles = [controle_systeme(f.get('systeme')), controle_docker(f.get('docker')), controle_domaine(domaine, tls),
                 controle_dns(domaine, f.get('dns'), adresses, tls)]
    controles += [controle_port(p, ports.get(p), mode, deja) for p in (80, 443)]
    if mode == 'apache':
        controles.append(controle_port(port_axiorhub, ports.get(port_axiorhub), 'caddy', deja))
    controles += [controle_memoire(f.get('memoire_mo'), options, f.get('swap_mo')),
                  controle_disque(f.get('disque_libre_mo'), options, f.get('disque_chemin') or '')]
    echecs = sum(1 for c in controles if c['niveau'] == 'echec')
    attentions = sum(1 for c in controles if c['niveau'] == 'attention')
    resultat = 'a_corriger' if echecs else ('pret_avec_reserves' if attentions else 'pret')
    return {'version': VERSION_RAPPORT, 'genere_le': str(maintenant or ''), 'domaine': domaine, 'mode': mode, 'tls': tls,
            'options': options, 'controles': controles, 'echecs': echecs, 'attentions': attentions, 'resultat': resultat,
            'message': RESULTATS[resultat]}


def rapport_json(rapport):
    return json.dumps(rapport, ensure_ascii=False, indent=2, sort_keys=True)


def _mode_txt(r):
    mode = 'Apache existant du cabinet' if r.get('mode') == 'apache' else 'HTTPS automatique (Caddy)'
    if r.get('mode') != 'apache' and r.get('tls') == 'interne':
        mode += ', certificat interne'
    return mode


def rapport_texte(rapport):
    r = dict(rapport or {})
    noms = {'nextcloud': 'Nextcloud', 'onlyoffice': 'OnlyOffice'}
    lignes = ['Contrôle préalable du serveur AxiorHub%s' % ((' — ' + r['genere_le']) if r.get('genere_le') else ''),
              'Nom choisi : %s · Mode : %s · Options : %s' % (r.get('domaine') or '(aucun)', _mode_txt(r),
                                                              ', '.join(noms.get(o, o) for o in r.get('options') or ()) or 'aucune'), '']
    for c in r.get('controles') or ():
        lignes.append('[%s] %s : %s' % (ETIQUETTES.get(c.get('niveau'), '?'), c.get('titre'), c.get('detail')))
        if c.get('niveau') != 'ok' and c.get('reparation'):
            lignes.append('    Réparation : %s' % c['reparation'])
    lignes += ['', 'Résultat : %s' % (r.get('message') or ''),
               '%d point(s) en échec, %d point(s) à surveiller.' % (int(r.get('echecs') or 0), int(r.get('attentions') or 0))]
    return '\n'.join(lignes) + '\n'


def ids_a_reparer(rapport):
    """Lignes « id niveau » des contrôles qui ne sont pas OK (lues par installer.sh pour proposer les réparations)."""
    return '\n'.join('%s %s' % (c['id'], c['niveau']) for c in (rapport or {}).get('controles') or () if c.get('niveau') != 'ok')


def analyser_meminfo(texte):
    """Mémoire totale et fichier d'échange (Mo) depuis le texte de /proc/meminfo."""
    valeurs = {}
    for ligne in str(texte or '').splitlines():
        m = re.match(r'^(MemTotal|SwapTotal):\s+(\d+)\s*kB', ligne.strip())
        if m:
            valeurs[m.group(1)] = int(m.group(2)) // 1024
    return valeurs.get('MemTotal'), valeurs.get('SwapTotal')


def analyser_os_release(texte):
    out = {}
    for ligne in str(texte or '').splitlines():
        if '=' in ligne and not ligne.lstrip().startswith('#'):
            cle, valeur = ligne.split('=', 1)
            out[cle.strip()] = valeur.strip().strip('"').strip("'")
    return {'id': out.get('ID', '').lower(), 'version': out.get('VERSION_ID', '')}


def analyser_ss(texte, port):
    """Programme qui écoute sur ``port`` d'après la sortie de « ss -ltnpH » (vide si inconnu)."""
    for ligne in str(texte or '').splitlines():
        champs = ligne.split()
        locales = [c for c in champs if re.search(r':%d$' % int(port), c)]
        if not locales:
            continue
        m = re.search(r'users:\(\("([^"]+)"', ligne)
        return m.group(1) if m else ''
    return None


def analyser_adresses(texte):
    """Adresses de la sortie de « hostname -I » (ou toute liste séparée par des blancs) ; boucle locale et lien local écartés."""
    out = []
    for mot in str(texte or '').split():
        ip = _ip(mot)
        if ip and not ip.is_loopback and not ip.is_link_local and str(ip) not in out:
            out.append(str(ip))
    return out


# ------------------------------------------------------------------------------------------- relevé des faits (serveur, CLI)
def _resoudre(domaine, getaddrinfo):
    import socket
    try:
        infos = getaddrinfo(domaine, None, 0, socket.SOCK_STREAM)
    except (OSError, UnicodeError) as ex:
        return {'adresses': [], 'erreur': 'nom inconnu' if isinstance(ex, socket.gaierror) else 'résolution impossible'}
    return {'adresses': sorted({str(i[4][0]).split('%', 1)[0] for i in infos}), 'erreur': ''}


def _essai_port(port):
    import errno
    import socket
    for famille, hote in ((socket.AF_INET, '0.0.0.0'), (socket.AF_INET6, '::')):
        s = None
        try:
            s = socket.socket(famille, socket.SOCK_STREAM)
            s.bind((hote, port))
        except OSError as ex:
            if ex.errno == errno.EADDRINUSE:
                return 'pris'
            if ex.errno in (errno.EACCES, errno.EPERM):
                return 'inconnu'
            if famille == socket.AF_INET:
                return 'inconnu'
        finally:
            if s is not None:
                s.close()
    return 'libre'


def _executer(commande):
    import subprocess
    try:
        r = subprocess.run(commande, capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def _lire(chemin):
    try:
        with open(chemin, encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return None


def _libre_mo(chemin):
    import os
    import shutil
    while chemin and not os.path.exists(chemin):
        chemin = os.path.dirname(chemin.rstrip('/')) or '/'
    try:
        return shutil.disk_usage(chemin or '/').free // (1024 * 1024)
    except OSError:
        return None


def relever_faits(domaine, mode='caddy', tls='acme', options=(), ip_publique='', deja_installe=False, port_axiorhub=8626,
                  disque='/var/lib/docker', getaddrinfo=None, essai_port=None, executer=None, lire=None, libre_mo=None, machine=None,
                  est_root=None):
    """Relevé réel sur le serveur. Chaque accès au système est injectable (essais sans réseau ni droits)."""
    import os
    import platform
    import socket
    getaddrinfo = getaddrinfo or socket.getaddrinfo
    essai_port = essai_port or _essai_port
    executer = executer or _executer
    lire = lire or _lire
    libre_mo = libre_mo or _libre_mo
    machine = machine or platform.machine
    if est_root is None:
        est_root = (lambda: hasattr(os, 'geteuid') and os.geteuid() == 0)
    nom = normaliser_domaine(domaine)
    systeme = analyser_os_release(lire('/etc/os-release'))
    systeme.update(arch=machine(), root=bool(est_root()))
    memoire, swap = analyser_meminfo(lire('/proc/meminfo'))
    ss = executer(['ss', '-ltnpH'])
    ports = {}
    for p in sorted({80, 443, int(port_axiorhub)}):
        etat = essai_port(p)
        ports[p] = {'etat': etat, 'par': (analyser_ss(ss, p) or '') if etat == 'pris' else ''}
    version = (executer(['docker', 'version', '--format', '{{.Server.Version}}']) or '').strip()
    docker = {'present': executer(['docker', '--version']) is not None, 'demon': bool(version), 'version': version,
              'compose': executer(['docker', 'compose', 'version']) is not None}
    return {'domaine': nom, 'mode': mode, 'tls': tls, 'options': list(options or ()), 'systeme': systeme, 'docker': docker,
            'dns': _resoudre(nom, getaddrinfo) if domaine_valide(nom) else {'adresses': [], 'erreur': 'nom invalide'},
            'adresses_serveur': analyser_adresses(executer(['hostname', '-I'])), 'ip_publique': str(ip_publique or '').strip(),
            'ports': ports, 'port_axiorhub': int(port_axiorhub), 'deja_installe': bool(deja_installe), 'memoire_mo': memoire,
            'swap_mo': swap, 'disque_libre_mo': libre_mo(disque), 'disque_chemin': disque}


def maintenant_iso():
    from datetime import datetime
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def ecrire_rapport(rapport, chemin):
    """Écriture atomique du rapport (fichier lisible par le seul propriétaire)."""
    import os
    import tempfile
    dossier = os.path.dirname(os.path.abspath(chemin))
    os.makedirs(dossier, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.preflight56129-', dir=dossier)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(rapport_json(rapport) + '\n')
        os.chmod(temp, 0o600)
        os.replace(temp, chemin)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def main(argv=None):
    import argparse
    import sys
    p = argparse.ArgumentParser(prog='preflight56129', description='Contrôle préalable du serveur minimal AxiorHub (lecture seule).')
    p.add_argument('--domaine', required=True)
    p.add_argument('--mode', choices=MODES, default='caddy')
    p.add_argument('--tls', choices=TLS, default='acme')
    p.add_argument('--option', action='append', choices=OPTIONS, default=[])
    p.add_argument('--ip-publique', default='')
    p.add_argument('--deja-installe', action='store_true')
    p.add_argument('--port-axiorhub', type=int, default=8626)
    p.add_argument('--disque', default='/var/lib/docker')
    p.add_argument('--ecrire', default='')
    p.add_argument('--format', choices=('texte', 'json', 'ids'), default='texte')
    a = p.parse_args(argv)
    if a.ip_publique and not _ip(a.ip_publique):
        p.error('adresse publique invalide')
    faits = relever_faits(a.domaine, a.mode, a.tls, a.option, a.ip_publique, a.deja_installe, a.port_axiorhub, a.disque)
    rapport = evaluer(faits, maintenant_iso())
    if a.ecrire:
        ecrire_rapport(rapport, a.ecrire)
    sortie = {'texte': rapport_texte, 'json': lambda r: rapport_json(r) + '\n', 'ids': lambda r: ids_a_reparer(r) + '\n'}[a.format]
    sys.stdout.write(sortie(rapport))
    return 1 if rapport['echecs'] else 0


# ------------------------------------------------------------------------------------------------------- page web (lecture)
def chemin_rapport(config, environ=None):
    """Emplacement du dernier rapport : AXIORHUB_PREFLIGHT_REPORT, sinon à côté du dossier d'état (/data/preflight56129.json en
    conteneur, soit deploy/minimal56129/data/axiorhub/preflight56129.json sur le serveur)."""
    from pathlib import Path
    environ = environ if environ is not None else __import__('os').environ
    if environ.get('AXIORHUB_PREFLIGHT_REPORT'):
        return Path(environ['AXIORHUB_PREFLIGHT_REPORT'])
    etat = (config or {}).get('state_dir')
    return Path(etat).parent / NOM_RAPPORT if etat else None


def valider_rapport(donnees):
    """Le fichier est une donnée : seuls les champs attendus, de types attendus, sont gardés."""
    if not isinstance(donnees, dict) or donnees.get('version') != VERSION_RAPPORT or not isinstance(donnees.get('controles'), list):
        return None
    controles = []
    for c in donnees['controles'][:40]:
        if not isinstance(c, dict) or c.get('niveau') not in NIVEAUX:
            return None
        controles.append({k: str(c.get(k) or '')[:2000] for k in ('id', 'titre', 'niveau', 'detail', 'reparation')})
    resultat = donnees.get('resultat') if donnees.get('resultat') in RESULTATS else 'a_corriger'
    return {'version': VERSION_RAPPORT, 'genere_le': str(donnees.get('genere_le') or '')[:40],
            'domaine': str(donnees.get('domaine') or '')[:253], 'mode': donnees.get('mode') if donnees.get('mode') in MODES else 'caddy',
            'tls': donnees.get('tls') if donnees.get('tls') in TLS else 'acme',
            'options': [o for o in OPTIONS if o in (donnees.get('options') or ())], 'controles': controles,
            'echecs': sum(1 for c in controles if c['niveau'] == 'echec'),
            'attentions': sum(1 for c in controles if c['niveau'] == 'attention'), 'resultat': resultat, 'message': RESULTATS[resultat]}


def lire_rapport(chemin):
    """None si absent ; {'erreur': 'rapport_illisible'} si invalide ; sinon le rapport validé."""
    if chemin is None:
        return None
    try:
        if not chemin.is_file():
            return None
        if chemin.stat().st_size > TAILLE_MAX_RAPPORT:
            return {'erreur': 'rapport_illisible'}
        donnees = json.loads(chemin.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'erreur': 'rapport_illisible'}
    return valider_rapport(donnees) or {'erreur': 'rapport_illisible'}


def _config(desk):
    return getattr(desk, 'c', None) or {}


def section_html(desk, prefix, role):
    if role != 'administrateur':
        return ''
    from html import escape as e
    r = lire_rapport(chemin_rapport(_config(desk)))
    relancer = ('<p class="ax-muted">Le contrôle se lance sur le serveur, jamais depuis cette page : <code>%s --controle-seul</code>. '
                'Options ajoutables plus tard : <code>%s nextcloud</code>, <code>%s onlyoffice</code>. Un prestataire reste une '
                'précaution utile pour l’exploitation, pas un prérequis.</p>') % (e(SCRIPT), e(AJOUT_OPTION), e(AJOUT_OPTION))
    if r is None:
        corps = '<p>%s</p>' % e(MESSAGES['rapport_absent'])
    elif r.get('erreur'):
        corps = '<p class="ax-alert" role="status">%s</p>' % e(MESSAGES['rapport_illisible'])
    else:
        badge = {'ok': 'OK', 'attention': 'À surveiller', 'echec': 'Échec'}
        lignes = ''.join('<tr><th scope="row">%s</th><td><span class="ax-badge pf129-%s">%s</span></td><td>%s%s</td></tr>' % (
            e(c['titre']), e(c['niveau'], quote=True), e(badge[c['niveau']]), e(c['detail']),
            ('<br><strong>Réparation :</strong> %s' % e(c['reparation'])) if c['niveau'] != 'ok' and c['reparation'] else '')
            for c in r['controles'])
        corps = ('<p><strong>%s</strong></p><p class="ax-muted">Dernier contrôle : %s · nom : %s · mode : %s · options : %s</p>'
                 '<table class="vf-table"><thead><tr><th>Contrôle</th><th>État</th><th>Détail</th></tr></thead><tbody>%s</tbody></table>'
                 '<p><a href="%s">Rapport complet (JSON)</a></p>') % (
            e(r['message']), e(r['genere_le'] or '—'), e(r['domaine'] or '—'), e(_mode_txt(r)),
            e(', '.join(r['options']) or 'aucune'), lignes, e(str(prefix or '') + '/api440/' + PREFIXE + 'rapport', quote=True))
    return '<section class="ax-card" id="preflight56129"><h2>Serveur : contrôle préalable</h2>%s%s</section>' % (corps, relancer)


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    return method in ('GET', 'HEAD') and reste in ('rapport', 'rapport.txt') and role == 'administrateur'


def api(env, desk, auth, prefix, name, args, method):
    """Lecture seule du dernier rapport (JSON ou texte). Aucune commande n'est exécutée, aucun contrôle n'est relancé."""
    from .web567 import actor
    role = actor(env)[1]
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    entetes = [('Cache-Control', 'private, no-store')]
    if not allowed(role, method, name):
        return {'status': '403 Forbidden', 'kind': 'application/json; charset=utf-8', 'headers': entetes,
                'body': json.dumps({'error': 'role_insuffisant', 'message': MESSAGES['role_insuffisant']}, ensure_ascii=False)}
    r = lire_rapport(chemin_rapport(_config(desk)))
    if r is None or r.get('erreur'):
        code = 'rapport_absent' if r is None else 'rapport_illisible'
        return {'status': '404 Not Found' if r is None else '422 Unprocessable Entity', 'kind': 'application/json; charset=utf-8',
                'headers': entetes, 'body': json.dumps({'error': code, 'message': MESSAGES[code]}, ensure_ascii=False)}
    if reste == 'rapport.txt':
        return {'status': '200 OK', 'kind': 'text/plain; charset=utf-8', 'body': rapport_texte(r).encode('utf-8'), 'headers': entetes}
    return {'status': '200 OK', 'kind': 'application/json; charset=utf-8', 'body': rapport_json(r), 'headers': entetes}


if __name__ == '__main__':
    raise SystemExit(main())
