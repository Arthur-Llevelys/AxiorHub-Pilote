"""5.6.9 : mise en service — un seul écran (et une commande) qui contrôle les services réels du cabinet et dit quoi corriger.

Chaque contrôle est local au serveur ou lit un service déjà configuré (IMAP, Nextcloud, Ollama, Invoice Ninja, Talk, synthèse
vocale) sans rien écrire ni envoyer. Le micro et le HTTPS sont vérifiés dans le navigateur, sans transmission d'audio.
"""
from html import escape as e
import time

from .common import HTTP, Stop


LEVELS = {True: 'fonctionnel', False: 'en échec', None: 'non testé'}


def _item(key, label, ok, message, fix='', level=''):
    """ok : True (vérifié), False (échec), None (non activé ou non testé). level précise : configuré, accessible, authentifié, fonctionnel."""
    return {'key': key, 'label': label, 'ok': ok, 'message': str(message)[:400], 'fix': fix, 'level': level or LEVELS[ok]}


def _connector(desk, kind):
    from .config567 import test
    out = test(desk, {'connector': kind})
    return bool(out.get('ok')), str(out.get('message') or out.get('code') or '')


def run(desk):
    """Exécute tous les contrôles (jusqu'à une minute) et mémorise le rapport. ok : True, False, ou None (non activé)."""
    checks = []
    # 1. services systemd et workers
    import shutil
    from .diagnostic5634 import install_mode
    if install_mode(desk.c) != 'serveur':   # 5.6.34 : poste Linux ou Windows — processus du superviseur, pas systemd
        try:
            from .reliability393 import service_health
            s = service_health(desk)
            failed = [x for x in s['services'] if x['required'] and not x['verified']]
            checks.append(_item('services', 'Services du poste (superviseur)', not failed,
                                'Interface, moteur et veille actifs.' if not failed else ' ; '.join(x.get('cause') or x['label'] for x in failed),
                                failed[0].get('action', '') if failed else ''))
        except Exception as ex:
            checks.append(_item('services', 'Services du poste (superviseur)', None, 'État des processus non lisible (%s).' % str(ex)[:80], level='non testé'))
    elif shutil.which('systemctl'):
        try:
            from .reliability393 import service_health
            s = service_health(desk)
            failed = [x['label'] for x in s['services'] if x['required'] and not x['verified']]
            checks.append(_item('services', 'Services AxiorHub (systemd)', not failed,
                                'Tous les services requis sont actifs.' if not failed else 'Inactifs : ' + ', '.join(failed),
                                'sudo systemctl restart axiorhub-mail-ui axiorhub-mail-desk-worker axiorhub-mail-watch' if failed else ''))
        except Exception as ex:
            checks.append(_item('services', 'Services AxiorHub (systemd)', None, 'État systemd non lisible (%s).' % str(ex)[:80], level='non testé'))
    else:
        checks.append(_item('services', 'Services AxiorHub (systemd)', None, 'Sans systemd (Docker) : l’état des services se lit au signe de vie du moteur ci-dessous.',
                            level='non applicable'))
    try:
        rows = desk.db.execute("SELECT name,heartbeat FROM live_services_v430 WHERE name LIKE 'worker-%'").fetchall()
        alive = any(time.time() - float(r[1]) < 90 for r in rows)
        checks.append(_item('workers', 'Moteur de traitements', alive, 'Un worker a donné signe de vie depuis moins de 90 s.' if alive else
                            'Aucun worker récent : les demandes resteront en attente.', '' if alive else 'Pourquoi rien n’est produit ? › Services'))
    except Exception:
        checks.append(_item('workers', 'Moteur de traitements', None, 'Table de surveillance absente (première installation).'))
    # 2. connecteurs réels
    for kind, label, fix in (('imap', 'Messagerie IMAP', 'Paramètres › Connexions › IMAP'), ('nextcloud', 'Nextcloud et agendas', 'Paramètres › Connexions › Nextcloud'),
                             ('ollama', 'Modèle local Ollama', 'Paramètres › Connexions › Ollama')):
        try:
            ok, message = _connector(desk, kind)
            checks.append(_item(kind, label, ok, message, '' if ok else fix))
        except Stop as ex:
            checks.append(_item(kind, label, False, str(ex), fix))
    sent = str(desk.c.get('mail', {}).get('sent') or '')
    checks.append(_item('sent', 'Dossier Envoyés (engagements)', bool(sent), ('Dossier « %s » configuré.' % sent) if sent else
                        'Non configuré : le suivi des promesses lit le dossier Envoyés réel.', '' if sent else 'Paramètres › Connexions › IMAP › dossier Envoyés'))
    # 3. voix
    audio = desk.c.get('audio', {})
    from . import dictee56110 as _d110
    _r110 = _d110.reglages_de(desk.c.get('state_dir'))
    if _r110['moteur'] == 'poste':   # 5.6.110 (lot D) : dictée sur ce poste : moteur et modèle contrôlés sur place (aucun service à joindre)
        _exe110 = _d110.executable()
        _modele110 = _d110.MODELES[_r110['modele']]
        if _exe110 is None:
            checks.append(_item('dictation', 'Transcription locale (dictée, conversation)', False,
                                _d110.TEXTES[_d110.raison_absence(desk.c)],
                                'Paramètres › Voix › Dictée sur ce poste', level='en échec'))
        elif not _d110.modele_installe(desk.c.get('state_dir'), _r110['modele']):
            checks.append(_item('dictation', 'Transcription locale (dictée, conversation)', False,
                                'Dictée sur ce poste : moteur présent, modèle %s non installé.' % _modele110['nom'],
                                'Paramètres › Voix › Dictée sur ce poste › Installer la dictée sur ce poste', level='configuré'))
        else:
            _err110 = _d110._DERNIERE['erreur']
            checks.append(_item('dictation', 'Transcription locale (dictée, conversation)', None if not _err110 else False,
                                ('Dictée sur ce poste : moteur et modèle %s présents (essai : « Vérifier le moteur »).' % _modele110['nom']) if not _err110
                                else _d110.MESSAGES.get(_err110, _err110),
                                'Paramètres › Voix › Dictée sur ce poste › Vérifier le moteur', level='configuré, non testé' if not _err110 else 'en échec'))
    elif audio.get('enabled'):
        try:
            HTTP(str(audio.get('bridge_base_url') or 'http://127.0.0.1:9011'), local_only=True, local_hosts=audio.get('local_hosts', ()), timeout=4).request('GET', str(audio.get('bridge_base_url') or 'http://127.0.0.1:9011').rstrip('/') + '/', limit=20000)
            checks.append(_item('dictation', 'Transcription locale (dictée, conversation)', True, 'Passerelle vocale joignable (réponse HTTP valide).', level='accessible'))
        except Stop as ex:
            code = str(ex)
            if code in ('http_401', 'http_403'):
                checks.append(_item('dictation', 'Transcription locale (dictée, conversation)', None,
                                    'Passerelle joignable mais authentification refusée (%s) : vérifier le jeton de la passerelle.' % code,
                                    'Paramètres › Connexions › Voix (jeton de la passerelle)', level='accessible, non authentifié'))
            elif code.startswith('http_') and code not in ('http_502', 'http_503', 'http_504'):
                checks.append(_item('dictation', 'Transcription locale (dictée, conversation)', None, 'Passerelle joignable (réponse %s) ; transcription non testée ici.' % code,
                                    '', level='accessible, non testé'))
            else:
                checks.append(_item('dictation', 'Transcription locale (dictée, conversation)', False, 'Passerelle injoignable : ' + code,
                                    'Paramètres › Voix : vérifier l’adresse de l’ancienne passerelle, ou installer la dictée sur ce poste'))   # 5.6.110 (lot D) : aucun paquet ne fournit ce service
    elif __import__('agent.tinyasr135', fromlist=['langue']).langue(desk.c):   # 5.6.135 : fourni avec le logiciel, dans le navigateur
        checks.append(_item('dictation', 'Transcription locale (dictée, conversation)', True, 'TinyASR, fourni avec AxiorHub : la voix est transcrite dans la page. Les réunions demandent Whisper (Paramètres › Voix).', level='configuré'))
    else:
        checks.append(_item('dictation', 'Transcription locale (dictée, conversation)', None, 'Non activée : installez la dictée sur ce poste (Paramètres › Voix › Dictée sur ce poste).',
                            'Paramètres › Voix › Dictée sur ce poste'))
    try:
        from .voice568 import diagnostic
        d = diagnostic(desk)
        ok = bool(d.get('ok', d.get('local_available', True)))
        checks.append(_item('tts', 'Synthèse vocale (lecture)', ok, str(d.get('message') or d.get('provider') or d)[:300], '' if ok else 'sudo apt-get install -y espeak-ng'))
    except Exception as ex:
        ok = False
        checks.append(_item('tts', 'Synthèse vocale (lecture)', False, str(ex)[:200], 'sudo apt-get install -y espeak-ng'))
    try:
        # 5.6.14 (section 32) : repli local effectif, distinct du moteur configuré ; capture = navigateur, transcription = passerelle
        sp = dict(desk.c.get('speech568', {}))
        from .voix5694 import fournisseur as _voix94
        sp['provider'] = _voix94(desk.c)   # 5.6.94 : Brindille par défaut (navigateur), repli serveur eSpeak
        fallback_ok = bool(__import__('agent.portable',fromlist=['which']).which('espeak-ng'))
        if sp.get('provider', 'espeak') != 'espeak':
            checks.append(_item('tts_fallback', 'Repli de synthèse (eSpeak NG local)', fallback_ok if sp.get('fallback_local', True) else None,
                                'eSpeak NG présent : lecture possible si %s est indisponible.' % sp.get('provider') if fallback_ok else 'eSpeak NG absent : aucune lecture si le moteur configuré ne répond pas.',
                                '' if fallback_ok else 'sudo apt-get install -y espeak-ng', level='fonctionnel' if fallback_ok else 'en échec'))
        checks.append(_item('voice_summary', 'Voix : capture / transcription / synthèse', None,
                            'Capture : testée dans le navigateur (bouton Tester le micro) · Transcription : %s · Synthèse : %s (moteur %s%s).' % (
                                'dictée sur ce poste' if _r110['moteur'] == 'poste' else ('passerelle activée' if audio.get('enabled') else 'désactivée'), 'opérationnelle' if ok else 'indisponible', sp.get('provider', 'espeak'),
                                ', repli eSpeak' if sp.get('fallback_local', True) and sp.get('provider', 'espeak') != 'espeak' else ''), level='informatif'))
    except Exception as ex:
        checks.append(_item('voice_summary', 'Voix : capture / transcription / synthèse', None, 'Résumé indisponible : ' + str(ex)[:120], level='informatif'))
    # 4. intégrations facultatives
    invoice = desk.c.get('invoice_ninja', {})
    if invoice.get('enabled'):
        try:
            ok, message = _connector(desk, 'invoice_ninja')
            checks.append(_item('invoice_ninja', 'Invoice Ninja', ok, message + (' Écriture activée (brouillons, temps).' if invoice.get('write_enabled') else ' Lecture seule.'),
                                '' if ok else 'Paramètres › Connexions › Invoice Ninja'))
        except Stop as ex:
            checks.append(_item('invoice_ninja', 'Invoice Ninja', False, str(ex), 'Paramètres › Connexions › Invoice Ninja'))
    else:
        checks.append(_item('invoice_ninja', 'Invoice Ninja', None, 'Non activé.'))
    g = desk.c.get('google_calendar568', {})
    configured = bool(g.get('client_id') and g.get('client_secret_file') and str(g.get('redirect_uri') or '').startswith('https://'))
    authorized = False
    if configured:
        try:
            authorized = bool(desk.db.execute("SELECT 1 FROM google_tokens568 LIMIT 1").fetchone())
        except Exception:
            authorized = False
    checks.append(_item('google', 'Google Calendar (OAuth)', None,
                        ('Client OAuth configuré et compte autorisé ; écriture non testée ici (Agendas et procédure › Tester).' if authorized else
                         'Client OAuth configuré, mais aucun compte autorisé : Agendas et procédure › Autoriser Google Calendar.') if configured
                        else 'Non configuré (facultatif).',
                        '' if authorized else ('Agendas et procédure › Autoriser Google Calendar' if configured else 'Paramètres › Connexions › Google Calendar'),
                        level=('configuré, autorisé, non testé' if authorized else 'configuré, non autorisé') if configured else 'non activé'))
    try:
        from .settings568 import profile
        from .web567 import actor
        talk = profile(desk, 'cabinet').get('talk_enabled')
    except Exception:
        talk = False
    if talk:
        try:
            from .talk568 import diagnostic as talk_diag
            d = talk_diag(desk)
            ok = bool(d.get('ok', True))
            checks.append(_item('talk', 'Nextcloud Talk', ok, str(d.get('message') or d)[:300], '' if ok else 'Initiatives et voix › Rendez-vous Nextcloud Talk'))
        except Exception as ex:
            checks.append(_item('talk', 'Nextcloud Talk', False, str(ex)[:200], 'Initiatives et voix › Rendez-vous Nextcloud Talk'))
    else:
        checks.append(_item('talk', 'Nextcloud Talk', None, 'Non activé (facultatif).'))
    try:
        from .reception567 import capabilities
        cap = capabilities(desk)
        if cap['telephone'] or cap['whatsapp']:
            mode = 'conversationnel' if cap['phone_conversation'] == 'administrative_speech' else 'par touches'
            checks.append(_item('reception', 'Accueil téléphonique / WhatsApp', True, 'Téléphone %s · WhatsApp %s (accueil %s).' % (
                'prêt' if cap['telephone'] else 'non activé', 'prêt' if cap['whatsapp'] else 'non activé', mode)))
        else:
            checks.append(_item('reception', 'Accueil téléphonique / WhatsApp', None, 'Non activé (facultatif).', 'Paramètres › Connexions › Accueil administratif'))
    except Exception as ex:
        checks.append(_item('reception', 'Accueil téléphonique / WhatsApp', False, str(ex)[:200]))
    # 5. régime économe
    try:
        from . import economie569
        checks.append(_item('economy', 'Régime économe', True, 'Activé : %d analyses automatiques par jour au plus.' % economie569.quota(desk)
                            if economie569.enabled(desk) else 'Désactivé : régime complet.'))
    except Exception:
        pass
    report = {'at': desk.now(), 'checks': checks, 'ok': all(x['ok'] is not False for x in checks)}
    desk.setting('readiness569:last', report)
    desk.audit('mise_en_service569', {'ok': report['ok'], 'failed': [x['key'] for x in checks if x['ok'] is False], 'writes': 0})
    return report


def last(desk):
    return desk.settings('readiness569:last', None)


def text(report):
    lines = ['Mise en service AxiorHub — ' + str(report.get('at', ''))[:19]]
    for x in report['checks']:
        mark = {True: 'OK', False: 'KO', None: '--'}[x['ok']]
        lines.append('[%s] %s (%s) — %s' % (mark, x['label'], x.get('level', ''), x['message']) + ((' → ' + x['fix']) if x['fix'] and x['ok'] is not True else ''))
    lines.append('Résultat : ' + ('prêt' if report['ok'] else 'des corrections sont nécessaires'))
    return '\n'.join(lines)


def recette_html(desk):
    from .recette5613 import section_html   # 5.6.13
    return section_html(desk)


def page(desk, auth, prefix, env):
    from .web440 import shell
    report = last(desk)
    rows = ''
    if report:
        for x in report['checks']:
            cls = {True: 'ok', False: 'bad', None: 'muted'}[x['ok']]
            rows += ('<li class="r569-%s"><strong>%s</strong> <span class="vf-badge muted">%s</span> — %s%s</li>' % (
                cls, e(x['label']), e(x.get('level', '')), e(x['message']), (' <em>Correctif : %s</em>' % e(x['fix'])) if x['fix'] and x['ok'] is not True else ''))
    body = ('<h1>Mise en service</h1><p>Un seul écran pour vérifier les services réels du cabinet, le micro et le démarrage. '
            'Les contrôles lisent les services configurés ; ils n’écrivent rien et n’envoient rien.</p>'
            '<div class="actions"><button type="button" class="ax-btn" data-readiness569-run>Lancer les contrôles (jusqu’à une minute)</button>'
            '<a class="ax-btn ghost" href="%s/parametres/connexions">Connexions et secrets</a><a class="ax-btn ghost" href="%s/diagnostic">Pourquoi rien n’est produit ?</a></div>'
            '<p id="readiness569-status" role="status"></p>'
            '<section class="ax-card"><h2>Dernier rapport%s</h2>%s</section>'
            '<section class="ax-card" id="readiness569-mic"><h2>Micro et HTTPS (ce navigateur)</h2>'
            '<p>Le test écoute le micro deux secondes et mesure le niveau sur place ; aucun son n’est transmis.</p>'
            '<button type="button" class="ax-btn ghost" data-mic-test>Tester le micro</button><p data-mic-result role="status"></p></section>'
            '%s<section class="ax-card"><h2>Docker</h2><p>Installation Docker : <code>docker compose ps</code> doit montrer le service <code>axiorhub</code> '
            '« healthy » ; <code>docker compose exec axiorhub python3 docker/health.py</code> affiche la raison si ce n’est pas le cas, et '
            '<code>docker compose exec axiorhub python3 manage.py readiness</code> imprime ce rapport. Option vocale : '
            '<code>docker compose -f docker-compose.yml -f docker-compose.voice568.yml up -d --build</code>.</p></section>'
            '<script defer src="%s/static/v569.js"></script>') % (
        e(prefix), e(prefix), (' (%s)' % e(str(report['at'])[:16].replace('T', ' '))) if report else '',
        ('<ul class="r569-list">%s</ul>' % rows) if report else '<p class="vf-note">Aucun contrôle lancé pour l’instant.</p>', recette_html(desk), e(prefix))
    return shell('Mise en service', body, prefix, auth['csrf'], '/parametres')
