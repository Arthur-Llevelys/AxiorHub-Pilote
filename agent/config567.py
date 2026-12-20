"""Configuration graphique typée : valeurs applicatives, références de secrets, plan Docker.

Les paramètres de déploiement sont exportés pour revue et redémarrage, jamais
exécutés par le processus web. Aucun secret existant n'est renvoyé au navigateur.
"""
from copy import deepcopy
from datetime import datetime, timezone
from contextlib import contextmanager
import errno
from . import portable
from .portable import fcntl   # 5.6.25 : verrous portables Linux / Windows
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import socket
import tempfile
from urllib.parse import urlsplit

from .common import Stop, load_config, private_json, read_secret

# clé, libellé, type, valeur initiale, groupe
FIELDS = (
 ('mail.enabled','Messagerie utilisée par AxiorHub (décochée : aucune lecture de courriels, les autres fonctions restent disponibles)','bool',True,'Courriels'),
 ('mail.host','Serveur IMAP','host','mail.example.com','Courriels'),
 ('mail.port','Port IMAP (993 = TLS direct, le plus courant ; 143 = STARTTLS)','port',993,'Courriels'),
 ('mail.security','Chiffrement IMAP','imap_security','','Courriels'),
 ('mail.username','Identifiant IMAP','text','','Courriels'),
 ('mail.password_file','Mot de passe IMAP / d’application','secret','','Courriels'),
 ('mail.authentification','Authentification de la messagerie : mot de passe, ou connexion Microsoft sans mot de passe (Microsoft 365, Outlook.com)','mail_authentification','mot_de_passe','Courriels'),   # 5.6.120 (lot S2)
 ('mail.inbox','Boîte de réception','text','INBOX','Courriels'),
 ('mail.drafts','Dossier Brouillons','text','INBOX.Drafts','Courriels'),
 ('mail.sent','Dossier Envoyés','text','INBOX.Sent','Courriels'),
 ('mail.from_address','Adresse du cabinet','email','','Courriels'),
 ('mail.from_name','Nom de l’expéditeur','text','Cabinet','Courriels'),
 ('mail.own_addresses','Autres adresses du cabinet (une par ligne)','lines',[],'Courriels'),
 ('orchestrator.lookback_days','Orchestrateur : antériorité maximale des courriels examinés (jours)','integer',14,'Courriels'),
 ('autonomy.lookback_days','Autonomie : antériorité maximale des courriels examinés (jours)','integer',14,'Courriels'),
 ('nextcloud.url','URL Nextcloud HTTPS','url','https://nextcloud.example.com','Nextcloud'),
 ('nextcloud.username','Identifiant Nextcloud','text','','Nextcloud'),
 ('nextcloud.password_file','Mot de passe d’application Nextcloud','secret','','Nextcloud'),
 ('nextcloud.roots','Racines autorisées (une par ligne)','paths',['/Dossiers'],'Nextcloud'),
 ('nextcloud.matter_roots','Racines des dossiers','paths',['/Dossiers'],'Nextcloud'),
 ('nextcloud.local_path','Dossier de travail local (facultatif : dossier synchronisé ou partage monté, les racines ci-dessus y sont lues ; vide = WebDAV)','local_dir','','Nextcloud'),
 ('nextcloud.webdav_url','Serveur WebDAV autre que Nextcloud (facultatif : adresse HTTPS du dossier racine des fichiers ; identifiant et mot de passe ci-dessus ; vide = Nextcloud)','url','','Nextcloud'),
 ('calendar.urls','Agendas autorisés (URLs, une par ligne)','urls',[],'Nextcloud'),
 ('calendar.task_urls','Listes de tâches autorisées','urls',[],'Nextcloud'),
 ('document_agents568.incoming_paths','Dossiers d’arrivée à surveiller, dans les racines autorisées','paths',[],'Agents documentaires'),
 ('google_calendar568.client_id','Client OAuth Google Calendar','text','','Google Calendar'),
 ('google_calendar568.client_secret_file','Secret OAuth Google Calendar','secret','','Google Calendar'),
 ('google_calendar568.redirect_uri','URI de retour OAuth (/api440/m568/google/callback) : sur un serveur, adresse HTTPS déclarée à l’identique chez Google ; sur un poste, laisser vide (adresse locale calculée par AxiorHub)','oauth_retour','https://agent.example.com/api440/m568/google/callback','Google Calendar'),   # 5.6.110 (lot G)
 ('google5697.client_id','Client OAuth Google (Gmail, agenda) : « Application Web » sur un serveur ; « Application de bureau » ou « Application Web » sur un poste','text','','Google (Gmail)'),   # 5.6.97 (lot gmail) ; 5.6.110 (lot G) : poste
 ('google5697.client_secret_file','Secret du client OAuth Google (fichier du coffre du serveur)','secret','','Google (Gmail)'),
 ('google5697.redirect_uri','URI de retour OAuth (…/api440/m5689/oauth/google/callback) : sur un serveur, adresse HTTPS déclarée à l’identique chez Google ; sur un poste, laisser vide (adresse locale calculée par AxiorHub)','oauth_retour','https://agent.example.com/api440/m5689/oauth/google/callback','Google (Gmail)'),   # 5.6.110 (lot G)
 ('microsoft56103.client_id','Application Microsoft du cabinet : ID d’application (client), client public sans secret ; vide = application intégrée d’AxiorHub','text','','Microsoft'),   # 5.6.120 (lot CX, S1)
 ('ollama.url','Adresse Ollama (locale ou réseau du cabinet, ex. http://192.168.1.10:11434)','local_url','http://127.0.0.1:11434','Intelligence artificielle'),
 ('ollama.model','Modèle Ollama','text','qwen3:8b','Intelligence artificielle'),
 ('rag.qdrant_url','Index vectoriel Qdrant, facultatif (ex. http://127.0.0.1:6333) ; vide : recherche intégrée','optional_local_url','','Intelligence artificielle'),
 ('rag.embedding_model','Modèle d’embeddings de la recherche (Ollama) ; le changer fait recalculer l’index sémantique au fil de l’indexation','text','qwen3-embedding:0.6b','Intelligence artificielle'),   # 5.6.108 (lot L) : réglé par l'assistant « Configurer l'IA locale »
 ('ollama.num_ctx','Fenêtre de contexte (tokens)','integer',32768,'Intelligence artificielle'),
 ('assistant.forcages','Permettre de forcer l’IA, les compétences ou les connecteurs depuis la zone d’instruction (tous, avocats ou aucun)','forcages_reglage','tous','Intelligence artificielle'),   # 5.6.119 (lot E4)
 # 5.6.34 (chap. 5) : profil du modèle local ; réglés depuis Paramètres › IA › Modèles locaux
 ('llm.profile','Profil du modèle','llm_profile','juridique','Profil du modèle'),
 ('llm.profile_version','Version du profil','integer',1,'Profil du modèle'),
 ('llm.temperature','Température','llm_number',0.3,'Profil du modèle'),
 ('llm.top_p','top_p','llm_number',0.9,'Profil du modèle'),
 ('llm.top_k','top_k','llm_number',40,'Profil du modèle'),
 ('llm.min_p','min_p','llm_number',0.0,'Profil du modèle'),
 ('llm.repeat_penalty','repeat_penalty','llm_number',1.0,'Profil du modèle'),
 ('llm.repeat_last_n','repeat_last_n','llm_number',64,'Profil du modèle'),
 ('llm.context_mode','Fenêtre de contexte','context_mode','auto','Profil du modèle'),
 ('audio.enabled','Activer l’ancienne passerelle de dictée d’un serveur (facultative ; inutile quand la dictée sur ce poste est active)','bool',False,'Voix'),   # 5.6.110 (lot D)
 ('audio.bridge_base_url','Adresse de l’ancienne passerelle Whisper / Vocal d’un serveur (facultative)','local_url','http://127.0.0.1:9011','Voix'),
 ('audio.bridge_token_file','Jeton de l’ancienne passerelle vocale','secret','','Voix'),
 ('speech568.provider','Synthèse vocale : brindille (dans le navigateur, par défaut), kokoro, espeak, chatterbox ou elevenlabs','voice_provider','brindille','Synthèse vocale'),
 ('speech568.fallback_provider','Voix de repli du serveur si la voix du navigateur ne démarre pas : espeak, kokoro ou chatterbox','voice_fallback','espeak','Synthèse vocale'),   # 5.6.94 (V06)
 ('speech568.url','API TTS Kokoro / Chatterbox (locale ou réseau du cabinet, base sans /v1)','local_url','http://127.0.0.1:8880','Synthèse vocale'),
 ('speech568.ma_voix_url','Serveur Chatterbox de « Ma voix » (voix clonée de la personne ; local ou réseau du cabinet, base sans /v1)','local_url','http://127.0.0.1:4123','Synthèse vocale'),   # 5.6.122
 ('speech568.voice','Identifiant de la voix (ff_siwis pour Kokoro français)','text','ff_siwis','Synthèse vocale'),
 ('speech568.model','Modèle TTS (kokoro ou eleven_multilingual_v2 par exemple)','text','kokoro','Synthèse vocale'),
 ('speech568.api_key_file','Clé API TTS / ElevenLabs','secret','','Synthèse vocale'),
 ('speech568.external_allowed','Autoriser ElevenLabs sous la politique externe globale','bool',False,'Synthèse vocale'),
 ('speech568.fallback_local','Revenir à eSpeak NG si la synthèse échoue ou est refusée','bool',True,'Synthèse vocale'),
 ('speech568.paragraph_pause_ms','Pause entre deux paragraphes lus (millisecondes, 0 à 3000 ; 500 = une respiration)','integer',500,'Synthèse vocale'),
 ('speech568.paragraph_pause_by_language','Pause entre paragraphes propre à une langue (une par ligne, par exemple fr=500 ou en=400)','lines',[],'Synthèse vocale'),
 ('speech568.usd_per_1000_chars','Prix plafond en USD pour 1 000 caractères','money',0,'Synthèse vocale'),
 ('speech568.per_request_usd','Plafond USD par lecture externe','money',0,'Synthèse vocale'),
 ('speech568.monthly_usd','Budget mensuel vocal externe USD, partagé au cabinet','money',0,'Synthèse vocale'),
 ('invoice_ninja.enabled','Activer Invoice Ninja','bool',False,'Invoice Ninja'),
 ('invoice_ninja.base_url','URL racine Invoice Ninja HTTPS','url','https://invoice.example.com','Invoice Ninja'),
 ('invoice_ninja.write_enabled','Autoriser la création de factures en brouillon et la transmission des temps validés (après votre validation ; jamais d’envoi au client)','bool',False,'Invoice Ninja'),
 ('invoice_ninja.api_token_file','Jeton de société X-API-TOKEN','secret','','Invoice Ninja'),
 ('invoice_ninja.api_secret_file','API_SECRET facultatif de login (pas APP_KEY)','secret','','Invoice Ninja'),
 ('invoice_ninja.company_id','Identifiant de société','text','','Invoice Ninja'),
 ('invoice_ninja.max_pages','Plafond de pages par synchronisation','integer',30,'Invoice Ninja'),
 ('invoice_ninja.timeout_seconds','Délai maximum des lectures (secondes)','integer',30,'Invoice Ninja'),
 ('smtp.enabled','Activer SMTP (envoi toujours explicite)','bool',False,'SMTP'),
 ('smtp.host','Serveur SMTP','host','mail.example.com','SMTP'),
 ('smtp.port','Port SMTP','port',587,'SMTP'),
 ('smtp.security','Sécurité SMTP : starttls ou ssl','smtp_security','starttls','SMTP'),
 ('smtp.username','Identifiant SMTP','text','','SMTP'),
 ('smtp.password_file','Mot de passe SMTP','secret','','SMTP'),
 ('smtp.from_address','Adresse d’envoi SMTP','email','','SMTP'),
 ('interfaces.openwebui','URL Open WebUI','url','https://ai.example.com','Interfaces'),
 ('interfaces.roundcube','URL Roundcube','url','https://mail.example.com/webmail/','Interfaces'),
 ('reception.administrative_scope_approved','Autoriser uniquement l’accueil administratif entrant','bool',False,'Accueil administratif'),
 ('reception.telephone_enabled','Activer l’accueil téléphonique entrant (Twilio Voice ou Fonoster, selon le moteur choisi)','bool',False,'Accueil administratif'),
 ('reception.telephone_speech_enabled','Accueil conversationnel : l’appelant parle (motifs fermés, deux questions au plus)','bool',False,'Accueil administratif'),
 ('reception.speech_external_approved','J’accepte que la voix de l’appelant soit transcrite par Twilio (service externe payant, ≈ 0,02 $ par 15 s)','bool',False,'Accueil administratif'),
 ('reception.speech_notice','Annonce lue à l’appelant avant la reconnaissance vocale (IA, transcription Twilio, aucun enregistrement, aucun conseil juridique, touche 0 pour le clavier) — texte sous votre responsabilité','lines',[],'Accueil administratif'),
 ('reception.twilio_callback_url','URL HTTPS exacte du webhook /reception567/twilio','url','https://agent.example.com/reception567/twilio','Accueil administratif'),
 ('reception.twilio_auth_token_file','Auth Token Twilio pour vérifier la signature','secret','','Accueil administratif'),
 ('reception.moteur','Moteur téléphonique de l’accueil (Twilio par défaut ; Fonoster sur le serveur du cabinet)','reception_moteur','twilio','Accueil administratif'),   # 5.6.119 (lot D1)
 ('reception.fonoster_adresse','Adresse locale de Fonoster sur le serveur du cabinet (état, appel d’essai)','fonoster_adresse','','Accueil administratif'),
 ('reception.fonoster_jeton_file','Jeton de liaison Fonoster ↔ AxiorHub (propre à cette installation)','secret','','Accueil administratif'),
 ('reception.fonoster_reconnaissance','Reconnaissance de la parole avec Fonoster','fonoster_reconnaissance','locale','Accueil administratif'),
 ('reception.fonoster_vocal_externe_approuve','J’accepte qu’un service vocal externe configuré dans Fonoster transcrive ou lise les appels (prestataire à admettre au registre)','bool',False,'Accueil administratif'),
 ('reception.fonoster_voix','Voix de l’accueil avec Fonoster (voix Piper installée sur le serveur)','fonoster_voix','fr-femme','Accueil administratif'),
 ('reception.sip_domaine','Ligne SIP : domaine (serveur de l’opérateur, indiqué dans votre espace client)','sip_hote','','Accueil administratif'),
 ('reception.sip_proxy','Ligne SIP : proxy sortant (facultatif, indiqué par l’opérateur)','sip_hote','','Accueil administratif'),
 ('reception.sip_identifiant_file','Ligne SIP : identifiant du compte','secret','','Accueil administratif'),
 ('reception.sip_mot_de_passe_file','Ligne SIP : mot de passe du compte','secret','','Accueil administratif'),
 ('reception.whatsapp_enabled','Activer les messages WhatsApp Business Cloud entrants','bool',False,'Accueil administratif'),
 ('reception.whatsapp_phone_number_id','Identifiant Meta du numéro Business','text','','Accueil administratif'),
 ('reception.whatsapp_app_secret_file','Secret de l’application Meta (signature)','secret','','Accueil administratif'),
 ('reception.whatsapp_verify_token_file','Jeton de vérification du webhook Meta','secret','','Accueil administratif'),
 ('reception.whatsapp_access_token_file','Jeton d’accès permanent Meta (utilisateur système) : médias et réponses WhatsApp Business','secret','','Accueil administratif'),
 ('reception.retention_days','Conservation des messages entrants en jours (90 max.)','integer',30,'Accueil administratif'),
)
INDEX = {row[0]: row for row in FIELDS}
SECRET_NAMES = re.compile(r'(PASSWORD|TOKEN|SECRET|API_KEY|APP_KEY|BOOTSTRAP)', re.I)


def _read_text(path):
    """5.6.9 : fichiers de configuration lus en UTF-8 ; un fichier hérité dans l'encodage du système reste lisible."""
    raw=Path(path).read_bytes()
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        import locale
        return raw.decode(locale.getpreferredencoding(False),errors='replace')


def _get(cfg,key,default=None):
    value=cfg
    for part in key.split('.'):
        if not isinstance(value,dict) or part not in value:return default
        value=value[part]
    return value


def _set(cfg,key,value):
    parts=key.split('.');node=cfg
    for part in parts[:-1]:node=node.setdefault(part,{})
    node[parts[-1]]=value


def _path(env):
    raw=env.get('axiorhub.config_path')
    if not raw:raise Stop('chemin_configuration_interne_absent')
    path=Path(raw)
    if path.is_symlink():
        # Seul le pont root de l’installation systemd est accepté. Le service
        # peut remplacer sa configuration dans /var/lib, jamais les fichiers /etc.
        target=path.resolve();parent=path.parent.stat()
        if path.lstat().st_uid!=0 or parent.st_uid!=0 or parent.st_mode & 0o022 or target.name!='config.json' or target.parent.name!='configuration567':
            raise Stop('configuration_lien_symbolique_refuse')
        cfg=json.loads(_read_text(target))
        if target != Path(cfg['state_dir']).resolve()/'configuration567'/'config.json':
            raise Stop('configuration_lien_symbolique_refuse')
        path=target
    return path


def catalog(desk,env):
    cfg=json.loads(_read_text(_path(env)))
    rows=[]
    for key,label,kind,default,group in FIELDS:
        value=_get(cfg,key,default)
        secret=kind=='secret'
        rows.append({'key':key,'label':label,'type':kind,'group':group,'value':'' if secret else value,
                     'secret_configured':bool(value and Path(str(value)).is_file()) if secret else False,
                     'source':'config.json','restart_required':False})
    return {'revision':int(cfg.get('config_revision567',0)),'fields':rows,
            'infrastructure':infrastructure(),'api_secrets_returned':False}


def infrastructure():
    """Inventaire complet des variables distribuées, sans lire les secrets du serveur."""
    root=Path(__file__).resolve().parents[1];values={}
    for filename in ('.env.example','deploy/vps/env.example'):
        path=root/filename
        if not path.is_file():continue
        for line in _read_text(path).splitlines():
            m=re.match(r'^([A-Z][A-Z0-9_]*)=(.*)$',line)
            if not m:continue
            key,default=m.groups();secret=bool(SECRET_NAMES.search(key))
            values[key]={'name':key,'example':'' if secret else default,'secret':secret,
                         'source':filename,'restart_required':True,
                         'configured':bool(os.environ.get(key)) if secret else None}
    return [values[k] for k in sorted(values)]


def docker_plan(data):
    values=data.get('values') or {}
    known={r['name']:r for r in infrastructure()}
    if not isinstance(values,dict) or any(k not in known for k in values):raise Stop('variable_docker_inconnue')
    lines=['# Plan AxiorHub 5.6.8 à relire. Aucune commande n’a été exécutée.',
           '# Secrets à configurer dans le coffre ou avec des fichiers montés privés.']
    for key,row in sorted(known.items()):
        value='__SECRET_A_CONFIGURER__' if row['secret'] else str(values.get(key,row['example']))
        if len(value)>1000 or any(c in value for c in ('\n','\r','\0')):raise Stop('valeur_docker_invalide')
        if key.endswith('_PORT'):
            try:
                if not 1<=int(value)<=65535:raise ValueError()
            except ValueError:raise Stop('port_docker_invalide') from None
        lines.append(key+'='+shlex.quote(value))
    return {'env_example':'\n'.join(lines)+'\n','applied':False,'restart_required':True,
            'steps':['Sauvegarder le volume et les clés du coffre','Relire le plan et les ports/volumes du Compose','Appliquer la configuration dans le dossier de déploiement','Redémarrer les services concernés et contrôler leur état']}


def _validate(kind,value,key):
    if kind in ('reception_moteur','fonoster_reconnaissance','fonoster_voix','fonoster_adresse','sip_hote'):   # 5.6.119 (lot D1) : accueil Fonoster
        from .fonoster56119 import valider_reglage
        return valider_reglage(kind,value)
    if kind=='mail_authentification':   # 5.6.120 (lot S2) : mot_de_passe (défaut) ou microsoft (jeton XOAUTH2 de la connexion « messagerie »)
        from .messagerie_microsoft56120 import valider_reglage
        return valider_reglage(value)
    if kind=='forcages_reglage':   # 5.6.119 (lot E4) : tous (défaut), avocats ou aucun
        from .forcages56119 import valider_reglage
        return valider_reglage(value)
    if kind=='local_dir':   # 5.6.22 : chemin absolu d'un répertoire existant, jamais la racine du système ; vide = WebDAV
        from pathlib import Path as _Path
        value=str(value or '').strip()
        if not value:return ''
        if len(value)>600 or any(ord(c)<32 for c in value):raise Stop('reglage_texte_invalide')
        candidate=_Path(value).expanduser()
        if not candidate.is_absolute():raise Stop('dossier_local_invalide')
        resolved=candidate.resolve()
        if str(resolved)==resolved.anchor or not resolved.is_dir():raise Stop('dossier_local_invalide')
        return str(candidate)
    if kind=='voice_provider':
        from .voix5694 import FOURNISSEURS   # 5.6.94 : brindille ajoutée
        if value not in FOURNISSEURS:raise Stop('fournisseur_voix_invalide')
        return value
    if kind=='voice_fallback':
        from .voix5694 import REPLIS   # 5.6.94 (V06) : repli toujours local, jamais ElevenLabs
        if value not in REPLIS:raise Stop('voix_repli_invalide')
        return value
    if kind=='money':
        from .budget567 import money
        amount=money(value)
        if amount>10000:raise Stop('budget_voix_invalide')
        return str(amount)
    if kind=='llm_profile':   # 5.6.34
        if value not in ('juridique','personnalise'):raise Stop('profil_modele_invalide')
        return value
    if kind=='llm_number':
        from .profil5634 import number
        return number(value,key.split('.',1)[1])
    if kind=='context_mode':
        if value not in ('auto','fixe'):raise Stop('mode_contexte_invalide')
        return value
    if kind=='bool':
        if not isinstance(value,bool):raise Stop('reglage_booleen_invalide')
        return value
    if kind in ('port','integer'):
        try:
            if isinstance(value,bool):raise ValueError()
            n=int(value)
            lo,hi=(1,65535) if kind=='port' else ((2048,262144) if key=='ollama.num_ctx' else ((0,3000) if key=='speech568.paragraph_pause_ms' else (1,90 if key=='reception.retention_days' else (100 if key.endswith('max_pages') else 300))))
            if not lo<=n<=hi:raise ValueError()
            return n
        except (TypeError,ValueError):raise Stop('reglage_nombre_invalide') from None
    if kind in ('lines','paths','urls'):
        values=value.splitlines() if isinstance(value,str) else value
        if not isinstance(values,list) or len(values)>100:raise Stop('reglage_liste_invalide')
        out=[str(v).strip() for v in values if str(v).strip()]
        if kind=='paths':
            from .common import clean_path
            out=[clean_path(v) for v in out]
        elif kind=='urls':out=[_validate('url',v,key) for v in out]
        return list(dict.fromkeys(out))
    value=str(value).strip()
    if len(value)>600 or any(ord(c)<32 for c in value):raise Stop('reglage_texte_invalide')
    if key=='nextcloud.webdav_url' and not value:return ''   # 5.6.50 : facultatif (vide = Nextcloud)
    if kind=='host' and (not value or any(c in value for c in '/@?# ')):raise Stop('hote_connexion_invalide')
    if kind=='email' and value and not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+',value):raise Stop('adresse_connexion_invalide')
    if kind=='smtp_security' and value not in ('starttls','ssl'):raise Stop('smtp_securite_invalide')
    if kind=='imap_security' and value not in ('','ssl','starttls'):raise Stop('imap_securite_invalide')   # 5.6.30
    if kind=='optional_local_url':   # 5.6.80 : service local facultatif (Qdrant) : vide = non utilisé
        if not value:return ''
        kind='local_url'
    if kind=='oauth_retour':   # 5.6.110 (lot G) : retour OAuth Google : vide (poste : adresse calculée), HTTPS, ou bouclage http (127.0.0.1 / [::1]) ;
        if not value:return ''   # port et chemin exacts revérifiés à l'usage contre le poste (google5697.adresse_retour), jamais admis sur un serveur
        p=urlsplit(value)
        if not p.netloc or p.username or p.password or p.query or p.fragment:raise Stop('url_connexion_invalide')
        if p.scheme!='https' and not (p.scheme=='http' and p.hostname in ('127.0.0.1','::1')):raise Stop('https_obligatoire')
        return value.rstrip('/')
    if kind in ('url','local_url'):
        p=urlsplit(value)
        if not p.netloc or p.username or p.password or p.query or p.fragment:raise Stop('url_connexion_invalide')
        if kind=='url' and p.scheme!='https':raise Stop('https_obligatoire')
        if kind=='local_url':
            from .common import HTTP
            hosts=('ollama','vocal','whisper','kokoro','chatterbox','qdrant')
            HTTP(value,local_only=True,local_hosts=hosts,timeout=5)
        value=value.rstrip('/')
    return value


def _save(desk,data,env):
    path=_path(env);incoming=data.get('values') or {}
    if not isinstance(incoming,dict) or any(k not in INDEX for k in incoming):raise Stop('champ_configuration_inconnu')
    if not incoming:raise Stop('configuration_vide')
    with path.with_suffix('.lock').open('a') as lock:
        os.chmod(path.with_suffix('.lock'),0o600);fcntl.flock(lock,fcntl.LOCK_EX)
        current=json.loads(_read_text(path));revision=int(current.get('config_revision567',0))
        if int(data.get('revision',-1))!=revision:raise Stop('configuration_modifiee_recharger')
        candidate=deepcopy(current);secrets_to_write=[]
        for key,value in incoming.items():
            kind=INDEX[key][2]
            if kind=='secret':
                if value:
                    value=str(value).strip()
                    if len(value)>4096 or any(c in value for c in ('\n','\r','\0')):raise Stop('secret_invalide')
                    secrets_to_write.append((key,value))
                continue
            _set(candidate,key,_validate(kind,value,key))
        if 'ollama.model' in incoming:
            old_model=current.get('ollama',{}).get('model')
            for role in ('fast','complex','control'):
                if candidate.get('model_routing',{}).get(role+'_model')==old_model:
                    candidate['model_routing'][role+'_model']=candidate['ollama']['model']
        if _get(candidate,'mail.drafts') in (_get(candidate,'mail.inbox'),_get(candidate,'mail.sent')):raise Stop('dossiers_imap_confondus')
        own=_get(candidate,'mail.own_addresses',[]) or []
        if _get(candidate,'mail.from_address') not in own and _get(candidate,'mail.from_address'):own.append(_get(candidate,'mail.from_address'))
        for address in own:_validate('email',address,'mail.own_addresses')
        _set(candidate,'mail.own_addresses',own)
        for name,urlkey in (('ollama','url'),('audio','bridge_base_url')):
            host=urlsplit(candidate.get(name,{}).get(urlkey,'')).hostname
            if host in ('ollama','vocal','whisper'):candidate[name]['local_hosts']=[host]
        candidate['config_revision567']=revision+1
        # 5.6.31 (R02) : plus d'effacement global des tests ; les preuves sont ciblées par connexion (guide5631.fingerprint).
        # Validation structurelle avant toute rotation de secret.
        fd,temp=tempfile.mkstemp(dir=path.parent,prefix='.config-candidate-')
        try:
            with os.fdopen(fd,'w', encoding='utf-8') as stream:json.dump(candidate,stream)
            load_config(temp)
        finally:os.unlink(temp)
        from .vault567 import write
        for key,value in secrets_to_write:
            import secrets
            secret=Path(desk.c['state_dir'])/'vault'/'connectors567'/(key.replace('.','-')+'-'+secrets.token_hex(8)+'.secret')
            _set(candidate,key,write(secret,value))
        stat=path.stat()
        fd,temp=tempfile.mkstemp(dir=path.parent,prefix='.config-applied-')
        try:
            with os.fdopen(fd,'w', encoding='utf-8') as stream:
                json.dump(candidate,stream,ensure_ascii=False,indent=2);stream.write('\n');stream.flush();os.fsync(stream.fileno())
            os.chmod(temp,stat.st_mode & 0o777)
            if portable.geteuid()==0:portable.chown(temp,stat.st_uid,stat.st_gid)
            os.replace(temp,path)
        finally:
            if os.path.exists(temp):os.unlink(temp)
    desk.audit('configuration567_appliquee',{'revision':revision+1,'fields':sorted(incoming),'secrets_replaced':len(secrets_to_write)})
    return {'revision':revision+1,'applied':True,'restart_required':False,'message':'Réglages enregistrés. Les nouveaux traitements les reprendront ; les traitements en cours conservent leur instantané.'}


def save(desk,data,env):
    """5.6.15 : le service confiné (ProtectSystem=strict) devant un fichier ordinaire dans /etc, ou une cible appartenant
    à root, reçoit un refus explicite ; la commande de réparation est donnée par le message (install-interface.py)."""
    try:
        return _save(desk,data,env)
    except PermissionError:
        raise Stop('configuration_non_inscriptible') from None
    except OSError as error:
        if error.errno in (errno.EROFS,errno.EACCES,errno.EPERM):raise Stop('configuration_non_inscriptible') from None
        raise


VOIX_SECOURS={   # 5.6.110 (lot D) : ce que teste « Tester la voix de secours » ; la dictée se vérifie dans sa propre carte
    True:'Voix de secours présente (eSpeak NG) : elle lit le texte à voix haute si la voix choisie ne démarre pas. Ce test ne concerne pas la dictée : voir la carte « Dictée sur ce poste ».',
    False:'Voix de secours absente (eSpeak NG) : la lecture à voix haute dépend de la seule voix choisie. Ce test ne concerne pas la dictée : voir la carte « Dictée sur ce poste ».'}


def test(desk,data):
    kind=str(data.get('connector') or '')
    try:
        if kind=='imap':
            from .web520 import check_imap
            out=check_imap(desk)
            return {'ok':True,'connector':kind,'message':out['message'],'writes':0}
        if kind=='nextcloud':
            from .dav import DAV
            c=deepcopy(desk.c['nextcloud']);client=DAV(c)
            remote=getattr(client,'http',None) is not None
            if remote:client.http.timeout=10
            items=client.list_folder(c['roots'][0])
            calendars=client.calendars() if remote else []   # 5.6.24 (F20) : le dossier local se teste sans CalDAV
            message=('Dossier local lu (%d élément(s) dans %s)%s.'%(len(items),c['roots'][0],' ; agendas Nextcloud lus' if remote else ' ; agendas non configurés (facultatif)')) if c.get('local_path') else 'Nextcloud lu ; aucun agenda n’a été sélectionné automatiquement.'
            return {'ok':True,'connector':kind,'message':message,'entries':len(items),'calendars':calendars,'writes':0}
        if kind=='ollama':
            from .common import HTTP
            cfg=desk.c['ollama'];client=HTTP(cfg['url'],local_only=True,local_hosts=cfg.get('local_hosts',()),timeout=8)
            payload=client.json('GET','/api/tags');names=[m.get('name','') for m in payload.get('models',[])]
            if cfg['model'] not in names:raise Stop('modele_ollama_selectionne_non_installe')
            return {'ok':True,'connector':kind,'message':'Modèle local installé et serveur joignable.','models':names,'writes':0}
        if kind=='invoice_ninja':
            from .workstation import refresh_unpaid_invoices
            out=refresh_unpaid_invoices(desk)
            return {'ok':bool(out.get('complete',True)),'connector':kind,'message':'Factures lues ; aucune facture créée ni envoyée.','result':out,'writes':0}
        if kind=='voice':   # 5.6.110 (lot D) : ce test porte sur la voix de secours de la lecture à voix haute (eSpeak NG), pas sur la dictée
            from .dictee56110 import active as _poste56110
            present=bool(portable.which('espeak-ng'))
            return {'ok':present,'connector':kind,'message':VOIX_SECOURS[present],'dictation_configured':bool(desk.c.get('audio',{}).get('enabled')),
                    'dictation_poste':_poste56110(desk.c),'writes':0}
        raise Stop('connecteur_test_inconnu')
    except (Stop,OSError,ValueError) as error:
        code=str(error) if isinstance(error,Stop) else 'connexion_indisponible'
        from .web440 import human   # 5.6.30 : cause lisible, sans répéter « Test non validé » (ajouté par la page)
        message=human(code)
        if code=='http_404' and kind=='nextcloud':
            message=('Dossier introuvable (erreur 404). Avec un dossier de travail local, indiquez le dossier synchronisé principal (par exemple '
                     'C:\\Users\\vous\\Nextcloud) et gardez la racine des dossiers telle qu’elle apparaît dans Nextcloud (par exemple /CABINET). '
                     'Sans dossier local : vérifiez l’adresse Nextcloud (https://cloud.exemple.fr, sans /remote.php) et la racine.') if desk.c.get('nextcloud',{}).get('local_path') else (
                     'Adresse Nextcloud ou racine des dossiers introuvable (erreur 404) : indiquez l’adresse de base (https://cloud.exemple.fr, sans /remote.php) '
                     'et une racine qui existe dans vos fichiers Nextcloud.')
        elif message==code.replace('_',' '):
            message+=' — vérifiez l’adresse, les autorisations et le service.'
        return {'ok':False,'connector':kind,'code':code,'message':message,'writes':0}


SYSTEM_DIRS=('/proc','/sys','/dev','/run','/boot','/etc','/bin','/sbin','/lib','/lib64','/usr','/var/lib','/snap',
             '/System','/Library','/private','/cores')   # 5.6.117 (lot M) : dossiers système de macOS


def browse(data):
    """5.6.24 : navigation dans les dossiers du poste ou du serveur pour choisir le dossier de travail local (répertoires seulement, jamais de
    contenu de fichier ; dossiers système refusés). Réservé à l'administrateur comme toute la configuration."""
    raw=str(data.get('path') or '').strip()
    if len(raw)>600 or any(ord(c)<32 for c in raw):raise Stop('dossier_local_invalide')
    base=Path(raw).expanduser() if raw else Path.home()
    if not base.is_absolute():raise Stop('dossier_local_invalide')
    base=base.resolve()
    if not base.is_dir():raise Stop('dossier_local_introuvable')
    text=str(base).replace('\\','/')
    if any(text==x or text.startswith(x+'/') for x in SYSTEM_DIRS):raise Stop('dossier_systeme_refuse')
    try:children=sorted(base.iterdir(),key=lambda c:c.name.lower())
    except OSError:raise Stop('dossier_illisible') from None
    dirs=[]
    for child in children:
        if child.name.startswith('.'):continue
        try:
            if child.is_dir():dirs.append({'name':child.name[:200],'path':str(child)})
        except OSError:continue
        if len(dirs)>=500:break
    roots=[{'label':'Dossier personnel','path':str(Path.home())}]+[{'label':x,'path':x} for x in ('/mnt','/media','/srv','/Volumes') if Path(x).is_dir()]   # 5.6.117 (lot M) : /Volumes, disques et partages réseau sous macOS
    return {'path':str(base),'parent':str(base.parent) if base.parent!=base else '','dirs':dirs,'roots':roots,'truncated':len(dirs)>=500}


def handle(desk,name,data,env,method):
    if name=='m567/config/catalog' and method=='GET':return catalog(desk,env)
    if name=='m567/config/browse' and method=='GET':return browse(data)
    if name=='m567/config/save':return save(desk,data,env)
    if name=='m567/config/test':return test(desk,data)
    if name=='m567/config/docker-plan':return docker_plan(data)
    if name=='m567/config/export' and method=='GET':
        c=catalog(desk,env)
        return {'schema':'axiorhub.config567.redacted.v1','revision':c['revision'],
                'values':{r['key']:r['value'] for r in c['fields'] if r['type']!='secret'},'secrets_exported':False}
    raise Stop('route_inconnue')
