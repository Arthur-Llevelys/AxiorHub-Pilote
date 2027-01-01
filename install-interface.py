#!/usr/bin/env python3
"""Install the dedicated UI on an existing HTTPS hostname, without editing vhosts."""
import getpass
from datetime import datetime,timezone
import grp
import hashlib
import json
import os
try:
    import pwd
except ImportError:   # 5.6.9 : module POSIX ; le script reste importable ailleurs (tests), l'installation reste Linux
    pwd=None
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys

from upgrade import verify, atomic

BASE=Path('/opt/axiorhub-mail-agent/current')
AUTH=Path('/etc/axiorhub-mail-agent/ui-auth.json')
API_TOKEN=Path('/etc/axiorhub-mail-agent/openwebui-api-token')
CONF=Path('/etc/apache2/conf-available/axiorhub-mail-ui.conf')
UNITS=('axiorhub-mail-ui.service','axiorhub-mail-desk-worker.service','axiorhub-mail-watch.service','axiorhub-mail-desk-worker@2.service')
VENV=Path('/opt/axiorhub-mail-agent/ui-venv')


def apache_config(host,errors=True):
    if not re.fullmatch(r'[a-z0-9]+(?:[.-][a-z0-9]+)*\.[a-z]{2,}',host):
        raise RuntimeError('Nom de domaine invalide.')
    from agent.erreurs_pages5639 import apache_directives
    errors=apache_directives() if errors else ''
    return f'''# AxiorHub Mail Agent — dédié à ce chemin et ce nom HTTPS.
RedirectMatch 302 ^/agent-courriel$ /agent-courriel/
<Location "/agent-courriel/">
    Require expr "%{{HTTPS}} == 'on' && %{{HTTP_HOST}} == '{host}'"
    ProxyPreserveHost On
    ProxyPass "http://127.0.0.1:8769/" connectiontimeout=5 timeout=240
    ProxyPassReverse "http://127.0.0.1:8769/"
    RequestHeader set X-Forwarded-Proto "https"
    Header always unset Permissions-Policy
    Header always set Permissions-Policy "camera=(), microphone=(self), geolocation=()"
    # 5.6.39 : moteur arrêté ou en cours de redémarrage : page qui se recharge seule (au lieu de « Service Unavailable »)
{errors}</Location>
# Flux d'activité (SSE) : transmis événement par événement, jamais compressé ni retenu par Apache.
<Location "/agent-courriel/live/events">
    Require expr "%{{HTTPS}} == 'on' && %{{HTTP_HOST}} == '{host}'"
    ProxyPass "http://127.0.0.1:8769/live/events" connectiontimeout=5 timeout=60 flushpackets=on
    SetEnv no-gzip 1
    RequestHeader set X-Forwarded-Proto "https"
</Location>
'''


def apache_config_151(host):
    return f'''# AxiorHub Mail Agent — dédié à ce chemin et ce nom HTTPS.
RedirectMatch 302 ^/agent-courriel$ /agent-courriel/
<Location "/agent-courriel/">
    Require expr "%{{HTTPS}} == 'on' && %{{HTTP_HOST}} == '{host}'"
    ProxyPreserveHost On
    ProxyPass "http://127.0.0.1:8769/" connectiontimeout=5 timeout=60
    ProxyPassReverse "http://127.0.0.1:8769/"
    RequestHeader set X-Forwarded-Proto "https"
</Location>
'''


def run(*args):
    subprocess.run(args,check=True)


def main():
    if os.geteuid()!=0:raise RuntimeError('Exécuter avec sudo python3 install-interface.py')
    os.umask(0o077)
    verify(BASE.resolve())
    supported={'3.5.0','3.5.1','3.6.0','3.6.1','3.6.2','3.6.3','3.6.4','3.6.5','3.7.0','3.8.0','3.8.1','3.9.0','3.9.1','3.9.2','3.9.3','4.0.0','4.1.0','4.1.1','4.2.0','4.3.0','4.3.1','4.4.0','4.5.0','4.6.0','4.7.0','4.8.0','4.9.0','5.0.0','5.0.1','5.1.0','5.2.0','5.2.1','5.3.0','5.4.0','5.5.0','5.6.0','5.6.1','5.6.2','5.6.3','5.6.4','5.6.5','5.6.6','5.6.7','5.6.8','5.6.9','5.6.10','5.6.11','5.6.12','5.6.13','5.6.14','5.6.15','5.6.16','5.6.17','5.6.18','5.6.19','5.6.20','5.6.21','5.6.22','5.6.23','5.6.24','5.6.25','5.6.26','5.6.27','5.6.28','5.6.29','5.6.30','5.6.31','5.6.32','5.6.33','5.6.34','5.6.35','5.6.36','5.6.37','5.6.38','5.6.39','5.6.40','5.6.41','5.6.42','5.6.43','5.6.44','5.6.45','5.6.46','5.6.47','5.6.48','5.6.49','5.6.50','5.6.51','5.6.52','5.6.53','5.6.54','5.6.55','5.6.56','5.6.57','5.6.58','5.6.59','5.6.60','5.6.61','5.6.62','5.6.63','5.6.64','5.6.65','5.6.66','5.6.67','5.6.68','5.6.69','5.6.70','5.6.71','5.6.72','5.6.73','5.6.74','5.6.75','5.6.76','5.6.77','5.6.78','5.6.79','5.6.80','5.6.81','5.6.82','5.6.83','5.6.84','5.6.85','5.6.86','5.6.87','5.6.88','5.6.89','5.6.90','5.6.91','5.6.92','5.6.93','5.6.94','5.6.95','5.6.96','5.6.97','5.6.98','5.6.99','5.6.100','5.6.101','5.6.102','5.6.103','5.6.104','5.6.105','5.6.106','5.6.107','5.6.108','5.6.109','5.6.110','5.6.111','5.6.112','5.6.113','5.6.114','5.6.115','5.6.116','5.6.117','5.6.118','5.6.119','5.6.120','5.6.121','5.6.122','5.6.123','5.6.124','5.6.125','5.6.126','5.6.127','5.6.128','5.6.129','5.6.130','5.6.131','5.6.132','5.6.133','5.6.134'}
    from agent import __version__ as active_version   # 5.6.16 : la version active (celle de ce script) est toujours admise
    if BASE.resolve().name not in supported|{active_version}:
        raise RuntimeError('Version active non prise en charge par l’installateur d’interface.')
    existing=json.loads(AUTH.read_text()) if AUTH.exists() else None
    first_account=False
    if existing:
        host=existing['origin'].removeprefix('https://')
    else:
        host=input('Nom HTTPS existant pour ouvrir l’interface [courriel.example.com] : ').strip().lower() or 'courriel.example.com'
    config=apache_config(host).encode()
    dump=subprocess.run(['apache2ctl','-S'],capture_output=True,text=True,check=True)
    if host not in dump.stdout+dump.stderr:
        raise RuntimeError('Ce nom ne figure pas dans les hôtes Apache. Choisir un nom HTTPS déjà configuré.')
    run('apache2ctl','configtest')
    old_conf=CONF.read_bytes() if CONF.exists() else None
    before=apache_config(host,errors=False).replace('    # 5.6.39 : moteur arrêté ou en cours de redémarrage : page qui se recharge seule (au lieu de « Service Unavailable »)\n','').encode()
    if old_conf not in (None,config,before,apache_config_151(host).encode(),before.replace(b'microphone=(self)',b'microphone=()').replace(b'timeout=240',b'timeout=60')):
        raise RuntimeError('La configuration dédiée a été modifiée : arrêt sans écrasement.')
    for unit in UNITS:
        bundled=unit.replace('@2.','@.')
        target=Path('/etc/systemd/system')/bundled
        if target.exists() and target.read_bytes()!=(BASE/'deploy'/bundled).read_bytes():
            raise RuntimeError('Une unité dédiée existe avec un autre contenu : '+unit)
    if not existing:
        with socket.socket() as s:
            try:s.bind(('127.0.0.1',8769))
            except OSError:raise RuntimeError('Le port local 8769 est déjà utilisé.') from None
        # 5.6.48 : le compte administrateur se crée au premier accès dans le navigateur (page « Premier lancement »), avec le code
        # privé écrit dans le dossier d'état ; aucun mot de passe n'est saisi dans le terminal.
        existing={'username':'admin','csrf':secrets.token_urlsafe(32),'origin':'https://'+host,'prefix':'/agent-courriel'}
        first_account=True
    # Runtime code must be readable/executable by the unprivileged service user.
    os.umask(0o022)
    from agent.runtime_config567 import enable as enable_runtime_configuration
    account=pwd.getpwnam('axiorhub-mail')
    enable_runtime_configuration(Path('/etc/axiorhub-mail-agent/config.json'),Path('/var/lib/axiorhub-mail-agent'),account.pw_uid,account.pw_gid)
    system_crypto=subprocess.run(['/usr/bin/python3','-c','import cryptography'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if system_crypto.returncode:
        run('apt-get','update')
        run('apt-get','install','-y','--no-install-recommends','python3-cryptography')
    if not (VENV/'bin/python').exists():
        run('apt-get','update')
        run('apt-get','install','-y','--no-install-recommends','python3-venv')
        run('/usr/bin/python3','-m','venv',str(VENV))
    check=subprocess.run([str(VENV/'bin/python'),'-c',
        "from importlib.metadata import version; assert version('waitress')=='3.0.2'; import cryptography"],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if check.returncode:
        run(str(VENV/'bin/python'),'-m','pip','install','waitress==3.0.2','cryptography==44.0.0')
    # 5.6.118 (lot N2) : moteur des voix naturelles Piper (facultatif : un échec garde la voix par défaut, l'installation continue)
    # 5.6.134 (lot AZ) : pilote PostgreSQL de la conduite des dossiers ; jamais bloquant, l'écran « Base de la conduite » dit s'il manque
    if subprocess.run([str(VENV/'bin/python'),'-c',"from importlib.metadata import version; assert version('psycopg')=='3.3.11'"],stderr=subprocess.DEVNULL).returncode:
        if subprocess.run([str(VENV/'bin/python'),'-m','pip','install','psycopg==3.3.11','psycopg-binary==3.3.11']).returncode:
            print('Pilote PostgreSQL non installé : la conduite des dossiers proposera la base intégrée.')
    piper=subprocess.run([str(VENV/'bin/python'),'-c',"from importlib.metadata import version; assert version('piper-tts')=='1.9.0'"],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if piper.returncode:
        moteur=subprocess.run([str(VENV/'bin/python'),'-m','pip','install','piper-tts==1.9.0','onnxruntime==1.32.0','numpy==2.5.5','flatbuffers==25.12.19','packaging==26.4','protobuf==7.36.2','pathvalidate==3.3.1'])
        if moteur.returncode:print('Voix naturelles : moteur Piper non installé (la voix par défaut reste utilisée).')
    # 5.6.118 (lot P2) : MarkItDown, lecture des fichiers des archives ZIP (facultatif : un échec garde les lecteurs existants, l'installation continue)
    markitdown=subprocess.run([str(VENV/'bin/python'),'-c',"from importlib.metadata import version; assert version('markitdown')=='0.1.10'"],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if markitdown.returncode:
        lecteurs=subprocess.run([str(VENV/'bin/python'),'-m','pip','install','onnxruntime==1.32.0','numpy==2.5.5','flatbuffers==25.12.19','packaging==26.4','protobuf==7.36.2',
                                 'markitdown==0.1.10','magika==1.0.3','click==8.5.1','beautifulsoup4==4.15.0','soupsieve==4.1.4','typing-extensions==4.16.0','markdownify==1.2.4','defusedxml==0.7.1','charset-normalizer==3.5.3','requests==2.34.2','idna==3.21','urllib3==2.8.0','certifi==2026.11.20','mammoth==1.13.1','cobble==0.1.4','lxml==6.2.1','python-pptx==1.0.2','xlsxwriter==3.3.5','olefile==0.47'])
        if lecteurs.returncode:print('Archives ZIP : MarkItDown non installé (les lecteurs existants restent utilisés).')
    os.umask(0o077)
    run('a2enmod','proxy','proxy_http','headers','alias')
    api_created=False
    if not API_TOKEN.exists():
        token=secrets.token_urlsafe(48);atomic(API_TOKEN,(token+'\n').encode(),0,0,0o600);api_created=True
    else:
        token=API_TOKEN.read_text().strip()
        if len(token)<40:raise RuntimeError('Jeton API local invalide : arrêt sans remplacement.')
    expected_hash=hashlib.sha256(token.encode()).hexdigest()
    if existing.get('api_token_sha256')!=expected_hash:
        existing['api_token_sha256']=expected_hash
        atomic(AUTH,(json.dumps(existing)+'\n').encode(),0,grp.getgrnam('axiorhub-mail').gr_gid,0o640)
    elif not AUTH.exists():
        atomic(AUTH,(json.dumps(existing)+'\n').encode(),0,grp.getgrnam('axiorhub-mail').gr_gid,0o640)
    changed_conf=old_conf!=config
    conf_backup=None
    if old_conf is not None and changed_conf:
        backups=Path('/etc/axiorhub-mail-agent/upgrade-backups');backups.mkdir(mode=0o700,exist_ok=True)
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        conf_backup=backups/('apache-ui-before-3.2.0-'+stamp+'.conf')
        atomic(conf_backup,old_conf,0,0,0o600)
    if changed_conf:atomic(CONF,config,0,0,0o644)
    enabled=Path('/etc/apache2/conf-enabled/axiorhub-mail-ui.conf').exists()
    try:
        run('a2enconf','axiorhub-mail-ui')
        run('apache2ctl','configtest')
    except subprocess.CalledProcessError:
        if not enabled:subprocess.run(['a2disconf','axiorhub-mail-ui'],check=False)
        if changed_conf:
            if old_conf is None:CONF.unlink()
            else:atomic(CONF,old_conf,0,0,0o644)
        raise RuntimeError('Test Apache échoué. Nouvelle configuration retirée ; Apache non rechargé.') from None
    for unit in UNITS:
        bundled=unit.replace('@2.','@.')
        target=Path('/etc/systemd/system')/bundled
        if not target.exists():atomic(target,(BASE/'deploy'/bundled).read_bytes(),0,0,0o644)
    run('systemctl','daemon-reload')
    run('systemctl','enable','--now',*UNITS)
    run('systemctl','is-active',*UNITS)
    # 5.6.1 : les minuteries d'analyse et de nettoyage périodiques sont réactivées à chaque installation (elles restaient arrêtées si la
    # commande de redémarrage n'avait pas été lancée après la mise à jour).
    timers=[t for t in ('axiorhub-mail-agent.timer','axiorhub-mail-agent-cleanup.timer') if Path('/etc/systemd/system/'+t).exists()]
    if timers:subprocess.run(['systemctl','enable','--now',*timers],check=False)
    run('systemctl','reload','apache2')
    print('Interface installée : https://'+host+'/agent-courriel/')
    if first_account:   # 5.6.48 : compte administrateur créé dans le navigateur
        print('Premier lancement : ouvrez cette adresse ; la page « Premier lancement » crée le compte administrateur avec le code privé')
        print('affiché par : sudo cat /var/lib/axiorhub-mail-agent/premier-compte.code (code créé à la première visite de la page).')
    else:
        print('Connexion : page de connexion d’AxiorHub, compte administrateur inchangé (Paramètres › Comptes pour le modifier).')
    print('La découverte démarre en arrière-plan. Les associations proposées restent à confirmer.')
    print('API AxiorHub : https://'+host+'/agent-courriel/api/v1/openapi.json')
    print('Jeton Open WebUI conservé dans '+str(API_TOKEN)+' (lecture root uniquement).')
    if api_created:print('Nouveau jeton créé : l’outil AxiorHub d’Open WebUI le reçoit par sudo axiorhub-mail openwebui (fait aussi par l’installation d’Open WebUI).')
    # 5.6.112 : Open WebUI installé et réglé d'après AxiorHub (outil, connexions IA, MCP, compétences, modèle, invites)
    if conf_backup:print('Ancienne configuration Apache sauvegardée : '+str(conf_backup))
    proposer_openwebui(host)


def proposer_openwebui(host, entree=input, lancer=subprocess.run, interactif=None):
    """5.6.112 (clé en main) : à la fin de la mise en service, Open WebUI installé, réglé d'après AxiorHub et relié, en une question."""
    if Path('/etc/axiorhub-mail-agent/openwebui.json').exists():
        print('Open WebUI déjà installé par AxiorHub : réglages reportés automatiquement.')
        return
    if not (sys.stdin.isatty() if interactif is None else interactif):
        print('Open WebUI : sudo python3 '+str(BASE/'install-openwebui.py')+' --nom ia.<votre-domaine> (installation, réglage et liaison), '
              'ou sudo axiorhub-mail openwebui pour une instance déjà en place.')
        return
    domaine=host.split('.',1)[1] if '.' in host else host
    reponse=entree('Installer maintenant Open WebUI (conversations IA du cabinet), réglé et relié à AxiorHub ? [O/n] ').strip().lower()
    if reponse not in ('','o','oui','y','yes'):
        print('Plus tard : sudo python3 '+str(BASE/'install-openwebui.py')+' --nom ia.'+domaine)
        return
    nom=entree('Nom HTTPS d’Open WebUI [ia.'+domaine+'] : ').strip().lower() or 'ia.'+domaine
    lancer(['/usr/bin/python3',str(BASE/'install-openwebui.py'),'--nom',nom],check=False)


if __name__=='__main__':
    try:main()
    except (RuntimeError,subprocess.CalledProcessError) as ex:
        sys.exit(str(ex))
