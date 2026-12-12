"""5.6.113 (lot 12) : parcours P113m du banc ``scripts/parcours-navigateur.py`` — mission « réponses aux courriels par Ordalie ».

Trois courriels FICTIFS de clients (DURAND, MARTIN, ZORVAL ; DOS-001 à DOS-003) dans une fausse messagerie IMAP du processus du banc
(``tests/faux_imap56106.py``, APPEND ajouté pour les brouillons) ; page Ordalie SIMULÉE locale (``tests/ordalie_simule``), jamais le vrai
site ; navigateur supervisé sans fenêtre. Vérifié : la phrase de l'avocat (« vérifie mes mails et rédige une réponse aux mails de mes
clients d'aujourd'hui en utilisant Ordalie ») n'est JAMAIS envoyée telle quelle à Ordalie ; la liste des courriels sélectionnés par
AxiorHub s'affiche dans la fenêtre de l'agent ; « Lancer » ; un envoi par courriel, pseudonymisé, sans consigne de consulter une
messagerie ; trois brouillons DÉPOSÉS en réponse (In-Reply-To), rien dans « Envoyés », aucun SMTP ; récapitulatif « 3/3 ».
Lancement seul : ``python scripts/parcours_p113m.py [--navigateur msedge] [--sortie DOSSIER]``.
"""
from email import policy
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from parcours_delai import facteur as _facteur_delai   # noqa: E402 — 5.6.119 (lot 0, 0.9) : délais × AXIORHUB_FACTEUR_DELAI

ROOT = Path(__file__).resolve().parent.parent
NAV = None
PHRASE = 'vérifie mes mails et rédige une réponse aux mails de mes clients d’aujourd’hui en utilisant Ordalie'
CLIENTS = (('DOS-001', 'DURAND', 'durand@example.test', 'Délai pour agir contre le vendeur ?'),
           ('DOS-002', 'MARTIN', 'martin@example.test', 'Pièces à fournir pour l’audience'),
           ('DOS-003', 'ZORVAL', 'zorval@example.test', 'Point sur la procédure'))


def _nav():
    if NAV is not None:
        return NAV
    if 'parcours_navigateur' in sys.modules:
        return sys.modules['parcours_navigateur']
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _etape(texte):
    print('    · %s' % texte, flush=True)


def _attendre(p, expression, quoi, delai=20000):
    try:
        p.wait_for_function(expression, timeout=delai)
    except Exception:   # noqa: BLE001
        raise _nav().Echec('P113m : %s' % quoi) from None


def _messagerie(banc):
    """Fausse messagerie IMAP (APPEND pour les brouillons) et trois courriels fictifs de clients reçus aujourd'hui, relevés comme le fait
    le collecteur (rapport, état, ligne de travail) ; correspondants ajoutés aux dossiers du banc."""
    from datetime import datetime, timedelta, timezone
    sys.path.insert(0, str(ROOT / 'tests'))
    import faux_imap56106 as fi
    from agent import integration, mailbox as mbx
    from agent.common import digest, private_json
    from agent.mailbox import Mail
    from agent.state import State

    def append(self, boite, drapeaux, quand, brut):
        nom = self._nom(boite)
        if nom not in self.s.boites:
            return 'NO', [b'[TRYCREATE]']
        uid = self.s.ajouter(nom, brut, set(str(drapeaux or '').strip('()').split()))
        return 'OK', [('[APPENDUID %s %d] ok' % (self.s.boites[nom]['validite'], uid)).encode()]
    if not hasattr(fi.FauxIMAP, 'append'):
        fi.FauxIMAP.append = append
    serveur = fi.Serveur(separateur='/')
    secret = Path(banc.base) / 'donnees' / 'imap.secret'
    secret.write_text('mot-de-passe-fictif-du-banc', encoding='utf-8')
    secret.chmod(0o600)
    banc.config['mail'].update({'enabled': True, 'username': 'cabinet', 'host': 'mail.example.test', 'password_file': str(secret), 'trash': 'Trash',
                                'inbox': 'INBOX', 'drafts': 'Drafts', 'sent': 'Sent', 'from_address': 'cabinet@example.test', 'from_name': 'Cabinet VALBRUNE',
                                'own_addresses': ['cabinet@example.test']})
    private_json(banc.config_path, banc.config)
    matieres = json.loads(Path(banc.config['matters_file']).read_text(encoding='utf-8'))
    for m in matieres:
        for dossier, _client, adresse, _objet in CLIENTS:
            if m['id'] == dossier:
                m['correspondents'] = [{'email': adresse, 'role': 'client'}]
    private_json(Path(banc.config['matters_file']), matieres)
    banc._connect_origine = mbx.connect
    mbx.connect = serveur.connexion
    compte = '%s@%s' % (banc.config['mail']['username'], banc.config['mail']['host'])
    maintenant = datetime.now(timezone.utc)
    # 5.6.120 : les trois courriels restent « reçus aujourd'hui » (jour du cabinet) même juste après minuit : répartis entre minuit et maintenant
    import dates_relatives
    minuit = dates_relatives.maintenant_cabinet().replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    pas = min(timedelta(minutes=10), (maintenant - minuit) / (len(CLIENTS) + 1))
    mids = {}
    with banc.desk() as d:
        etat = State(d.c['state_dir'])
        for n, (dossier, client, adresse, objet) in enumerate(CLIENTS):
            mid = '<p113m-%d@example.test>' % n
            brut = ('From: %s <%s>\r\nTo: cabinet@example.test\r\nSubject: %s\r\nMessage-ID: %s\r\nDate: %s\r\nMIME-Version: 1.0\r\n'
                    'Content-Type: text/plain; charset=utf-8\r\n\r\nBonjour Maître,\r\nJe suis %s (dossier %s). %s Merci de me répondre.\r\n') % (
                client.title(), adresse, objet, mid, maintenant.strftime('%a, %d %b %Y %H:%M:%S +0000'), client, dossier, objet)
            uid = serveur.ajouter('INBOX', brut.encode('utf-8'), set(), maintenant - pas * (n + 1))
            mail = Mail(str(uid), serveur.boites['INBOX']['validite'], 'INBOX', set(), maintenant - pas * (n + 1),
                        BytesParser(policy=policy.default).parsebytes(brut.encode('utf-8')))
            cle = mail.key(compte)
            etat.set(cle, digest(compte + mail.mid), digest(compte + mail.root), 'observed', '')
            etat.report(cle, {'key': cle, 'subject': objet, 'sender': adresse, 'source_uid': str(uid), 'source_mailbox': 'INBOX',
                              'received_at': mail.timestamp.isoformat(), 'matter': dossier, 'account_key': digest(compte), 'recipient_role': 'client',
                              'reply_recipients': [adresse], 'triage': {'exclude_category': 'none'}})
            mids[cle] = mid
        etat.db.close()
        integration.sync_work_items(d)
    return serveur, mids


def _demandes(banc):
    with banc.desk() as d:
        return [dict(r) for r in d.db.execute('SELECT id, etat, motif, envoye, question, dossier FROM ordalie56113_demandes ORDER BY id')]


def p113m_courriels(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from ordalie_simule.serveur import ServeurOrdalie
    from agent import mailbox as mbx, navigateur5673 as nv, ordalie56113 as od, ordalie_courriels56113 as oc
    import smtplib
    ordalie = ServeurOrdalie(connecte=True, duree=1200)
    anciens = {k: os.environ.get(k) for k in (od.ESSAI_ENV, 'AXIORHUB_NAVIGATEUR_ESSAI')}
    os.environ[od.ESSAI_ENV] = ordalie.url
    os.environ['AXIORHUB_NAVIGATEUR_ESSAI'] = '1'
    nv._MANAGER = None
    disponible = nv.available
    smtp = smtplib.SMTP, smtplib.SMTP_SSL

    def interdit(*_a, **_k):
        raise AssertionError('P113m : envoi SMTP tenté')
    try:
        smtplib.SMTP = smtplib.SMTP_SSL = interdit                 # aucun envoi : le moindre SMTP fait échouer le parcours
        nv.available = lambda auth=None: True
        with banc.desk() as d:
            d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True})
        serveur, mids = _messagerie(banc)
        # comme sur le poste : fil du SERVICE (file des demandes à Ordalie, départ des missions) démarré comme ``web.serve`` le fait,
        # et un worker qui prend la file des travaux comme le processus « worker » ; le parcours ne fait plus qu'observer
        od.demarrer_lanceur(str(banc.config_path), str(banc.auth_path))
        import threading
        arret_worker = threading.Event()

        def worker():
            while not arret_worker.is_set():
                try:
                    if not banc.travailler():
                        arret_worker.wait(0.3)
                except Exception:   # noqa: BLE001 — un travail en erreur garde son motif ; le worker continue
                    arret_worker.wait(0.3)
        threading.Thread(target=worker, daemon=True, name='p113m-worker').start()
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 900})
        s.connecter()

        _etape('fenêtre de l’agent : la phrase devient la mission composée ; rien n’est parti vers Ordalie')
        s.aller('/dossier?id=DOS-001')
        p.click('#ws-ai-launcher')
        p.wait_for_selector('#ws-ai-question', state='visible')
        p.fill('#ws-ai-question', PHRASE)
        p.click('#ws-ai-send')
        fin = time.monotonic() + 60 * _facteur_delai()
        mission = None
        while time.monotonic() < fin and mission is None:
            with banc.desk() as d:
                oc.ensure_schema(d)
                r = d.db.execute('SELECT id FROM ordalie56113_courriels ORDER BY id DESC LIMIT 1').fetchone()
                mission = r[0] if r else None
            time.sleep(0.3)
        verifier(mission is not None, 'P113m : mission « réponses aux courriels » non créée')
        verifier(not _demandes(banc), 'P113m : une demande est partie vers Ordalie avant la sélection : %s' % _demandes(banc))
        _attendre(p, "() => document.querySelectorAll('#ws-ai-dock .o113-courriels .o113-courriel').length === 3", 'liste des courriels absente de la fenêtre de l’agent', 30000)
        liste = p.text_content('#ws-ai-dock .o113-courriels')
        verifier(all(x[3] in liste for x in CLIENTS) and '@' not in liste, 'P113m : liste mal affichée (objets, expéditeurs pseudonymisés) : %s' % liste[:300])

        _etape('« Lancer » : un courriel à la fois, pseudonymisé, réponse d’Ordalie déposée en brouillon (jamais envoyée)')
        with banc.desk() as d:
            depart = oc.vue(d, mission)['etat']
        if depart == 'selection':                                     # sinon : départ seul après le délai d'affichage (aussi prévu)
            p.click('#ws-ai-dock .o113-courriels button:has-text("Lancer")')
        print('      départ : %s' % ('« Lancer »' if depart == 'selection' else 'automatique après le délai d’affichage'), flush=True)
        fin = time.monotonic() + 240 * _facteur_delai()
        etat = ''
        while time.monotonic() < fin and etat not in ('terminee', 'arretee'):   # rien n'est lancé par le parcours : il observe
            with banc.desk() as d:
                etat = oc.vue(d, mission)['etat']
            time.sleep(0.5)
        with banc.desk() as d:
            v = oc.vue(d, mission)
        verifier((v['etat'], v['brouillons'], v['avancement']) == ('terminee', 3, '3/3'),
                 'P113m : mission : %s, %s brouillon(s), %s ; %s' % (v['etat'], v['brouillons'], v['avancement'], [(i['objet'], i['etat'], i['motif']) for i in v['items']]))
        demandes = _demandes(banc)
        verifier(len(demandes) == 3, 'P113m : une demande à Ordalie par courriel attendue : %d' % len(demandes))
        for x in demandes:
            verifier(PHRASE not in x['envoye'] and 'vérifie mes mails' not in x['envoye'], 'P113m : la phrase de l’avocat est partie')
            verifier(x['envoye'].startswith('Rédige une réponse au courriel suivant de mon client') and not oc.consigne_interdite(x['envoye']),
                     'P113m : consigne envoyée : %s' % x['envoye'][:120])
            verifier(not any(c[1] in x['envoye'] for c in CLIENTS), 'P113m : nom de client en clair dans l’envoi : %s' % x['envoye'][:200])
        brouillons = [BytesParser(policy=policy.default).parsebytes(b[1]) for b in serveur.boites['Drafts']['uids'].values()]
        verifier(len(brouillons) == 3, 'P113m : %d brouillon(s) déposé(s) au lieu de 3' % len(brouillons))
        verifier(sorted(str(b['In-Reply-To']) for b in brouillons) == sorted(mids.values()), 'P113m : brouillons hors du fil : %s' % [b['In-Reply-To'] for b in brouillons])
        verifier(all('Re: ' in str(b['Subject']) for b in brouillons), 'P113m : objet « Re: » absent')
        verifier(not serveur.boites['Sent']['uids'], 'P113m : un message est dans « Envoyés »')
        print('      empreintes des brouillons : %s' % [hashlib.sha256(b.get_content().encode('utf-8')).hexdigest()[:16] for b in brouillons], flush=True)

        _etape('récapitulatif dans la fenêtre de l’agent : 3/3, brouillons prêts, rien d’envoyé')
        _attendre(p, "() => /3\\/3/.test((document.querySelector('#ws-ai-dock .o113-courriels') || {}).textContent || '')", 'récapitulatif absent', 30000)
        recap = p.text_content('#ws-ai-dock .o113-courriels')
        verifier(recap.count('brouillon prêt') == 3 and 'jamais envoyés' in recap, 'P113m : récapitulatif : %s' % recap[:300])
        s.capture(Path(getattr(banc, 'sortie', '.')) / 'P113m-courriels.png')
        s.propre('P113m (réponses aux courriels par Ordalie)')
        verifier(not s.externes, 'P113m : requête hors du banc : %s' % s.externes[:2])
    finally:
        try:
            arret_worker.set()
        except NameError:
            pass
        od.arreter_lanceur()
        smtplib.SMTP, smtplib.SMTP_SSL = smtp
        try:
            nv.manager(banc.config).close_browser()
        except Exception:   # noqa: BLE001
            pass
        nv._MANAGER = None
        nv.available = disponible
        if getattr(banc, '_connect_origine', None) is not None:
            mbx.connect = banc._connect_origine
        ordalie.arreter()
        for k, v in anciens.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


PARCOURS_113M = (('P113m-courriels', 'Réponses aux courriels par Ordalie (messagerie et page simulées) : sélection par AxiorHub, un envoi pseudonymisé par '
                  'courriel, trois brouillons déposés, récapitulatif', p113m_courriels),)


def main(argv=None):
    global NAV
    import argparse
    import importlib.util
    import tempfile
    parser = argparse.ArgumentParser()
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axiorhub-parcours-p113m'))
    parser.add_argument('--navigateur', default='msedge' if os.name == 'nt' else 'chromium')
    parser.add_argument('--parcours', default='P113m-courriels')
    args = parser.parse_args(argv)
    Path(args.sortie).mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts'))
    spec = importlib.util.spec_from_file_location('parcours_navigateur', str(ROOT / 'scripts' / 'parcours-navigateur.py'))
    NAV = importlib.util.module_from_spec(spec)
    sys.modules['parcours_navigateur'] = NAV
    spec.loader.exec_module(NAV)
    connus = {ident for ident, _, _ in NAV.PARCOURS}
    NAV.PARCOURS = NAV.PARCOURS + tuple(x for x in PARCOURS_113M if x[0] not in connus)
    return NAV.lancer(args.navigateur, args.sortie, tuple(x for x in args.parcours.split(',') if x), continuer=True)


if __name__ == '__main__':
    sys.exit(main())
