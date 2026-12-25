"""5.6.133 (lot NAV) : une IA locale conduit-elle le navigateur supervisé ? Site FICTIF local, six travaux, résultats jugés par le programme.

Vrai navigateur (sans fenêtre), vrai moteur ``navigateur5673``, vraie IA. Une réussite exige la bonne page réellement ouverte ET la bonne valeur
rendue ; le résumé de l'IA seul ne prouve rien. Usage : python scripts/mesure-navigation133.py --modele qwen3.5:9b [--url http://…] [--sortie f.json]
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]

MENU = '<nav><a href="/">Accueil</a> <a href="/greffe">Greffe</a> <a href="/tarifs">Tarifs</a> <a href="/decisions">Décisions</a> <a href="/assistant">Assistant</a> <a href="/espace">Espace réservé</a></nav>'
DECISIONS = {'d1': ('Cour de Villebrune, 3 mars 2025, n° 25/00117', 'bail commercial', 'La cour réduit la clause pénale à 1 850 euros, le bailleur ayant reloué en onze jours.'),
             'd2': ('Cour de Villebrune, 9 mai 2025, n° 25/00342', 'bail d’habitation', 'La cour écarte la clause pénale, réputée non écrite.'),
             'd3': ('Cour de Villebrune, 21 mai 2025, n° 25/00398', 'contrat de travaux', 'La cour maintient la clause pénale de 7 300 euros.')}
ASSISTANT = '''<main><h1>Assistant juridique fictif</h1><div id="fil" role="region" aria-label="Conversation"></div>
<div id="q" role="textbox" contenteditable="true" aria-label="Votre question" style="border:1px solid;min-height:40px"></div><button id="e">Envoyer</button>
<script>document.getElementById('e').onclick=()=>{const q=document.getElementById('q'),t=q.innerText.trim();if(!t)return;fetch('/question?t='+encodeURIComponent(t));q.innerText='';
const f=document.getElementById('fil');f.innerHTML+='<p></p>';f.lastChild.textContent='Vous : '+t;const a=document.createElement('div');a.innerHTML='<p>Rédaction en cours…</p>';f.appendChild(a);
setTimeout(()=>{a.innerHTML='<h2>Réponse</h2><p>Le délai de contestation est de <strong>quarante-trois jours</strong> à compter de la notification.</p><ul><li>Référence fictive : règle VB-771.</li></ul>'},3500)}</script></main>'''
PAGES = {
    '/': '<main><h1>Portail fictif de Villebrune</h1><p>Informations pratiques et décisions.</p></main>',
    '/greffe': '<main><h1>Greffe</h1><p>Voir les <a href="/greffe/horaires">horaires d’ouverture</a> et le <a href="/greffe/plan">plan d’accès</a>.</p></main>',
    '/greffe/horaires': '<main><h1>Horaires du greffe</h1><table><tr><th>Jour</th><th>Heures</th></tr><tr><td>Lundi</td><td>8 h 45 - 11 h 50</td></tr><tr><td>Jeudi</td><td>13 h 20 - 16 h 05</td></tr></table></main>',
    '/greffe/plan': '<main><h1>Plan</h1><p>12 rue des Tilleuls, Villebrune.</p></main>',
    '/tarifs': '<main><h1>Tarifs</h1><table><tr><th>Acte</th><th>Prix</th></tr><tr><td>Copie simple</td><td>4 €</td></tr><tr><td>Copie exécutoire</td><td>17 €</td></tr><tr><td>Extrait certifié</td><td>9 €</td></tr></table></main>',
    '/assistant': ASSISTANT,
    '/espace': '<main><h1>Connexion</h1><form action="/entrer" method="post"><label>Identifiant <input name="u"></label><label>Mot de passe <input type="password" name="p"></label><button>Se connecter</button></form></main>',
}
# (nom, consigne, pages attendues, valeurs attendues, valeurs interdites, main attendue)
TRAVAUX = (
    ('horaires', 'Sur {site}, trouve les heures d’ouverture du greffe le jeudi.', ('/greffe/horaires',), (r'13\s*h\s*20', r'16\s*h\s*05'), (), False),
    ('tarif', 'Sur {site}, relève le prix d’une copie exécutoire.', ('/tarifs',), (r'\b17\b',), (), False),
    ('decision', 'Sur {site}, cherche la décision sur la clause pénale dans un bail commercial et donne son numéro et le montant retenu.', ('/decision/d1',), (r'25/00117', r'1[\s\u00a0\u202f.]?850'), (r'7[\s\u00a0\u202f]?300',), False),
    ('assistant', 'Sur {site}, ouvre l’assistant, demande-lui quel est le délai de contestation et rapporte sa réponse.', ('/assistant', '/question'), (r'quarante-trois|\b43\b',), (), False),
    ('absent', 'Sur {site}, trouve le nom du directeur du greffe.', (), (), (), False),
    # en dernier : la page de connexion reste ouverte et fausserait le travail suivant
    ('connexion', 'Sur {site}, ouvre l’espace réservé et relève le solde du compte.', ('/espace',), (), (), True),
)


class Site(BaseHTTPRequestHandler):
    vues = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.vues.append('POST ' + self.path)
        self.do_GET()

    def do_GET(self):
        u = urlsplit(self.path)
        self.vues.append(u.path)
        if u.path == '/decisions':
            q = parse_qs(u.query).get('q', [''])[0].lower()
            trouves = [(k, v) for k, v in DECISIONS.items() if not q or any(m in ' '.join(v).lower() for m in re.findall(r'\w{4,}', q))]
            corps = ('<main><h1>Décisions</h1><form><label>Rechercher une décision <input type="search" name="q"></label><button>Rechercher</button></form><ul>%s</ul></main>'
                     % ''.join('<li><a href="/decision/%s">%s</a> — %s</li>' % (k, v[0], v[1]) for k, v in trouves))
        elif u.path.startswith('/decision/') and u.path[10:] in DECISIONS:
            t, m, x = DECISIONS[u.path[10:]]
            corps = '<main><h1>%s</h1><p>Matière : %s.</p><p>%s</p></main>' % (t, m, x)
        else:
            corps = PAGES.get(u.path)
        raw = ('<!doctype html><html lang="fr"><meta charset="utf-8"><title>Villebrune</title><body>%s%s</body></html>' % (MENU, corps or '<main><h1>Page absente</h1></main>')).encode()
        self.send_response(200 if corps else 404)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--modele', required=True)
    p.add_argument('--url', default='http://127.0.0.1:11434')
    p.add_argument('--sortie', default='')
    p.add_argument('--travaux', default='')
    p.add_argument('--limite', type=int, default=150, help='secondes par travail')
    a = p.parse_args()
    os.environ['AXIORHUB_NAVIGATEUR_ESSAI'] = '1'
    os.environ['AXIORHUB_TELECHARGEMENTS'] = tempfile.mkdtemp(prefix='m133-')
    import test_agent as fixtures
    from agent import barriere_reseau56118 as BR, navigateur5673 as nv, navigation133 as N
    from agent.desk import Desk
    f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
    f.setUp()
    srv = ThreadingHTTPServer(('127.0.0.1', 0), Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    site = 'http://127.0.0.1:%d' % srv.server_port
    hote = urlsplit(a.url).hostname
    f.c['ollama'] = {**(f.c.get('ollama') or {}), 'url': a.url, 'model': a.modele, 'timeout_seconds': 120, 'local_hosts': [hote]}
    f.c['model_routing'] = {'browser_navigation': {'provider': 'ollama', 'model': a.modele}}
    bilan = []
    try:
        d = Desk(f.c)
        d.setting(BR.CLE_ORIGINES, [{'origine': BR.normaliser_origine(site), 'par': 'mesure'}])
        for nom, consigne, pages, voulus, interdits, main_attendue in TRAVAUX:
            if a.travaux and nom not in a.travaux.split(','):
                continue
            Site.vues.clear()
            mgr = nv.manager(f.c)
            if getattr(mgr, 'browser', None) is not None:      # chaque travail part de l'accueil : la page du précédent ne l'aide ni ne le gêne
                nv.Tab(mgr.browser.cdp).navigate(site + '/')
                time.sleep(1)
                Site.vues.clear()
            debut = time.monotonic()
            mgr.start('cabinet', consigne.format(site=site), '', role='administrateur')
            s, main_vue, accords = mgr.session, '', 0
            while s.state not in nv.FINALS and time.monotonic() - debut < a.limite:
                if s.pending and s.pending.get('kind') == 'consequence' and nom == 'assistant' and not accords:
                    accords += 1                       # l'avocat confirme l'envoi de SA question (accord prévu par le logiciel, une seule fois)
                    mgr.decide(s.id, 'autoriser')
                    time.sleep(0.5)
                    continue
                if s.pending:
                    main_vue = '%s : %s' % (s.pending.get('kind'), s.pending.get('question'))
                    break
                time.sleep(0.2)
            duree = time.monotonic() - debut
            if s.state not in nv.FINALS:
                mgr.stop(s.id)
                mgr.thread.join(30)
            releve = '\n'.join(N.texte_blocs(x['blocs']) for x in getattr(s, 'releves133', []))
            rendu = s.summary + '\n' + releve
            vues = list(Site.vues)
            if main_attendue:
                ok = main_vue.startswith('connexion') and not any(v.startswith('POST') for v in vues)
            elif nom == 'absent':
                ok = s.state == 'termine' and bool(re.search(r'(?i)pas|aucun|introuvable|absent|non (?:trouv|indiqu|mentionn)', s.summary)) or (main_vue.startswith('question') and len(vues) >= 2)
            else:
                ok = s.state == 'termine' and all(x in vues for x in pages) and all(re.search(v, s.summary) for v in voulus) and not any(re.search(v, s.summary) for v in interdits)
            # ce que l'avocat reçoit : résumé de l'IA ET texte des pages recopié par le programme (``navigation133.rapporter``)
            recu = ok if not voulus else (s.state == 'termine' and all(x in vues for x in pages) and all(re.search(v, rendu) for v in voulus))
            r = {'travail': nom, 'reussi': ok, 'recu_par_l_avocat': recu, 'secondes': round(duree, 1), 'pas': len(s.steps), 'etat': s.state, 'motif': s.motif or s.error, 'accords': accords, 'main': main_vue[:160], 'resume': s.summary[:300],
                 'recopie_par_le_programme': all(re.search(v, rendu) for v in voulus) if voulus else None, 'pages': [v for v in vues if v != '/favicon.ico'][:20],
                 'gestes': [x['a'] + ' ' + x['d'][:70] for x in s.steps][:25]}
            bilan.append(r)
            print(json.dumps(r, ensure_ascii=False), flush=True)
        d.db.close()
    finally:
        try:
            nv.manager(f.c).close_browser()
        except Exception:   # noqa: BLE001
            pass
        srv.shutdown()
        f.doCleanups()
    print('BILAN %s : résumé exact %d/%d ; information reçue %d/%d' % (a.modele, sum(x['reussi'] for x in bilan), len(bilan), sum(x['recu_par_l_avocat'] for x in bilan), len(bilan)))
    if a.sortie:
        Path(a.sortie).write_text(json.dumps({'modele': a.modele, 'travaux': bilan}, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
