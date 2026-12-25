"""5.6.113 (lot 12) : parcours P113o du banc ``scripts/parcours-navigateur.py`` — Ordalie par le navigateur supervisé, contre une page
Ordalie SIMULÉE servie en local (``tests/ordalie_simule``) : jamais le vrai site. Données fictives (DOS-001, DURAND, MARTIN).

Le banc joue le « poste » (navigateur supervisé déclaré disponible dans le processus du banc) ; le navigateur supervisé est lancé sans fenêtre (``AXIORHUB_NAVIGATEUR_ESSAI``)
et l'adresse d'Ordalie est celle de la page simulée (``AXIORHUB_ORDALIE_ESSAI_URL``, essais seulement).
Vérifié : carte « Ordalie » ; dossier réservé refusé ; avec le réglage « Confirmer avant chaque envoi », envoi refusé sans « Autoriser »
(aucune requête vers la page simulée) ; sans ce réglage (défaut), envoi direct ; page de refus de Google → la main est rendue avec
« Se connecter dans une fenêtre normale » (lancement simulé : même profil, sans pilotage), fermeture détectée par le verrou du profil, puis
« Reprendre » (navigateur piloté relancé avec le même profil) ; trace de ce qui est parti ; (29/11, essai réel) note Word : question
d'Ordalie relayée dans le cadre « mission en cours » (option choisie dans AxiorHub), demande suivante mise en file puis lancée, longue
rédaction par étapes, réponse sans libellés techniques, DEUX documents rangés ; question laissée sans réponse (délai d'attente court) :
main rendue proprement, l'avocat répond lui-même dans la fenêtre d'Ordalie, puis « Récupérer la dernière réponse d'Ordalie » ; états des
« Dernières séances » en mots ; question, réponse, sources (lien Légifrance), note du
dossier ; comparaison par le modèle local ; rédaction : carte du document (« Télécharger le document », fenêtre
« Exporter le document »), fichier intercepté par le pilote et rangé dans DOS-001 (« Pièces récupérées/Ordalie »), à relire ; titre généré
de la conversation relevé ; aucune requête du navigateur de l'avocat hors du banc.
Lancement seul : ``python scripts/parcours_p113o.py [--navigateur msedge] [--sortie DOSSIER]``.
"""
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import time
import urllib.request
from parcours_delai import facteur as _facteur_delai   # noqa: E402 — 5.6.119 (lot 0, 0.9) : délais × AXIORHUB_FACTEUR_DELAI

ROOT = Path(__file__).resolve().parent.parent
NAV = None


def _nav():
    if NAV is not None:
        return NAV
    if 'parcours_navigateur' in sys.modules:   # lancé seul : banc chargé par main()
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
        raise _nav().Echec('P113o : %s' % quoi) from None


def _reponse_banc(corps):
    for message in corps.get('messages') or []:
        try:
            donnees = json.loads(message.get('content') or '')
        except (TypeError, ValueError):
            continue
        if isinstance(donnees, dict) and 'reponse_ordalie' in donnees:
            return json.dumps({'accords': ['Prescription de cinq ans (Code civil, art. 2224).'], 'divergences': ['Point de départ précisé par Ordalie seulement.'],
                               'sources_axiorhub': [], 'sources_ordalie': ['Code civil, art. 2224'], 'synthese': 'Réponses concordantes sur le délai.'})
    return 'Selon le Code civil (art. 2224), le délai est de cinq ans.'


def _demandes(banc):
    with banc.desk() as d:
        return [dict(r) for r in d.db.execute('SELECT id, genre, etat, motif, document, documents, etapes, suivi, conversation, question, reponse, comparaison, sources, titre '
                                              'FROM ordalie56113_demandes ORDER BY id')]


def _attendre_demande(banc, question, etats, delai=150, ident=None):
    """Demande attendue par son texte, ou par son numéro (``ident`` : deux demandes peuvent porter la même question)."""
    fin = time.monotonic() + delai * _facteur_delai()
    while time.monotonic() < fin:
        for x in _demandes(banc):
            if (x['id'] == ident if ident is not None else x['question'] == question) and x['etat'] in etats:
                return x
        time.sleep(0.5)
    raise _nav().Echec('P113o : demande « %s » jamais dans l’état %s : %s' % (question[:40], etats, [(x['question'][:30], x['etat'], x['motif']) for x in _demandes(banc)]))


PARASITES = ('Réflexion', 'Répondue', '2 étapes', 'Préparer la note Word', 'Vérification du délai légal', '· 3 documents', 'Article 2224 · 2008 06 19', 'Que souhaitez-vous obtenir',
             'Rédiger une note Word', 'Créé', 'DOCX ·', 'Tâche prête', 'Exporter')


def _preparer(p, genre, dossier, question, nouvelle=False):
    """5.6.113 (refonte) : le champ unique de la page, site « Ordalie », type de demande, dossier, puis « Envoyer » ; ``nouvelle`` :
    case « Nouvelle conversation Ordalie » (sinon, même dossier dans les 2 h : la conversation précédente continue)."""
    p.select_option('#n5673-site', 'ordalie')
    p.select_option('[data-n5673-ordalie] select[name=genre]', genre)
    p.select_option('#n5673-dossier', dossier)
    p.fill('#n5673-tache', question)
    p.uncheck('form.n5673-start input[name=pseudonymiser]')
    if nouvelle:
        p.check('form.n5673-start input[name=nouvelle]')
    p.click('form.n5673-start button[type=submit]')


VISIBLES_1366 = r"""() => { const r = s => { const n = document.querySelector(s); return n ? n.getBoundingClientRect() : null; };
  const t = r('#n5673-tache'), b = r('form.n5673-start button[type=submit]'), m = r('#n5673-mission');
  return {scroll: scrollY, tache: t && [t.top, t.bottom], envoyer: b && [b.top, b.bottom], mission: m && [m.top, m.bottom], hauteur: innerHeight}; }"""


def p113o_ordalie(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from ordalie_simule.serveur import ServeurOrdalie
    from agent import membres5650, navigateur5673 as nv, ordalie56113 as od
    import threading
    ordalie = ServeurOrdalie(connecte=False, refuse=True)
    import tempfile
    anciens = {k: os.environ.get(k) for k in (od.ESSAI_ENV, 'AXIORHUB_NAVIGATEUR_ESSAI', 'AXIORHUB_TELECHARGEMENTS')}
    os.environ[od.ESSAI_ENV] = ordalie.url
    telechargements = Path(tempfile.mkdtemp(prefix='p113o-telechargements-'))   # « Téléchargements » SIMULÉ (jamais celui de l'utilisateur)
    os.environ['AXIORHUB_TELECHARGEMENTS'] = str(telechargements)
    os.environ['AXIORHUB_NAVIGATEUR_ESSAI'] = '1'
    nv._MANAGER = None
    disponible = nv.available
    try:
        nv.available = lambda auth=None: True                      # le banc joue le poste de l'avocat (navigateur supervisé disponible)
        # fil du SERVICE qui consomme la file des demandes à Ordalie, démarré comme ``web.serve`` le fait au lancement du service ;
        # le parcours ne lance plus jamais la file lui-même (aucun ``lancer_en_attente`` ici)
        od.demarrer_lanceur(str(banc.config_path), str(banc.auth_path))
        banc.modele.reponse = _reponse_banc
        with banc.desk() as d:
            d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True})
        membres5650.set_reserve(banc.config['state_dir'], 'DOS-002', ['cabinet'])
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 900})
        s.connecter()
        s.aller('/navigateur')
        verifier(p.locator('#n5673-site option[value=ordalie]').count() == 1, 'P113o : Ordalie absent du choix du site')
        verifier(p.locator('#ordalie, [data-o113-preparer]').count() == 0, 'P113o : ancienne carte « Ordalie » encore affichée')
        s.propre('Navigateur supervisé')

        _etape('à 1366 × 768 : champ d’instruction, « Envoyer » et carte de mission visibles sans défiler ; Ordalie choisi par la phrase')
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.aller('/navigateur')
        p.fill('#n5673-tache', 'Demande à Ordalie le délai de prescription.')
        verifier(p.input_value('#n5673-site') == 'ordalie' and p.is_visible('[data-n5673-ordalie] input[name=pseudonymiser]'),
                 'P113o : la phrase n’a pas choisi Ordalie')
        v = p.evaluate(VISIBLES_1366)
        verifier(v['scroll'] == 0 and v['tache'][0] >= 0 and v['envoyer'][1] <= v['hauteur'] and v['mission'][0] < v['hauteur'] - 40,
                 'P113o : à 1366 × 768, champ, « Envoyer » ou carte de mission hors de l’écran : %s' % v)
        case = p.evaluate("() => { const c = document.querySelector('form.n5673-start input[name=pseudonymiser]').getBoundingClientRect(),"
                          " l = document.querySelector('form.n5673-start input[name=pseudonymiser] + span').getBoundingClientRect();"
                          " return [Math.abs((c.top + c.bottom) / 2 - (l.top + l.bottom) / 2), l.left - c.right]; }")
        verifier(case[0] < 6 and 0 <= case[1] < 20, 'P113o : case « Pseudonymiser » mal placée par rapport à son libellé : %s' % case)
        p.fill('#n5673-tache', '')
        p.set_viewport_size({'width': 1366, 'height': 900})

        _etape('dossier réservé : jamais choisi pour Ordalie, refusé par le serveur')
        p.select_option('#n5673-site', 'ordalie')
        inactifs = p.eval_on_selector_all('#n5673-dossier option', 'os => os.filter(o => o.disabled).map(o => o.value)')
        options = p.eval_on_selector_all('#n5673-dossier option', 'os => os.map(o => o.value)')
        verifier('DOS-001' in options and ('DOS-002' not in options or 'DOS-002' in inactifs), 'P113o : dossier réservé proposé pour Ordalie : %s %s' % (options, inactifs))
        refus = p.evaluate("""async () => { const r = await fetch(document.querySelector('script[data-o113-config]') && JSON.parse(document.querySelector('script[data-o113-config]').textContent).api + 'preparer',
            {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': document.querySelector('meta[name="axiorhub-csrf"]').content},
             body: JSON.stringify({question: 'Délai de prescription ?', dossier: 'DOS-002', cle: 'o113-' + 'r'.repeat(32)})}); return [r.status, (await r.json()).error]; }""")
        verifier(refus == [403, 'ordalie_dossier_reserve'], 'P113o : dossier réservé non refusé : %s' % refus)
        p.wait_for_timeout(300)
        s.erreurs[:] = [x for x in s.erreurs if 'status of 403' not in x]   # refus attendu (journal du navigateur), pas une erreur de la page

        _etape('confirmation réglée : envoi préparé puis refusé, rien ne part')
        with banc.desk() as d:
            d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True, 'confirmer': True})
        s.aller('/navigateur')
        _preparer(p, 'question', 'DOS-001', 'Quel est le délai de prescription de l’action en paiement ?')
        _attendre(p, "() => document.querySelector('.o113-demande[data-etat=a_autoriser] .o113-texte')", 'liste de ce qui part non affichée')
        texte = p.text_content('.o113-demande[data-etat=a_autoriser] .o113-texte')
        verifier('délai de prescription' in texte, 'P113o : texte exact non montré : %s' % texte)
        p.click('.o113-demande[data-etat=a_autoriser] button:has-text("Refuser")')
        _attendre(p, "() => document.querySelector('.o113-demande[data-etat=refusee]')", 'refus non pris en compte')
        verifier(ordalie.requetes == [], 'P113o : une requête est partie vers Ordalie sans « Autoriser » : %s' % ordalie.requetes)
        with banc.desk() as d:
            d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True})              # défaut : une instruction explicite part directement

        _etape('envoi direct (sans confirmation) : refus de Google, main rendue avec « Se connecter dans une fenêtre normale »')
        mgr = nv.manager(banc.config)
        lancements = []

        def lanceur(profil, adresse):                                      # fenêtre normale SIMULÉE : l'avocat s'y connecte puis la ferme
            lancements.append((str(profil), adresse))
            (Path(profil) / 'lockfile').write_text('fenetre normale simulee', encoding='utf-8')
            ordalie.refuse, ordalie.connecte = False, True
            threading.Timer(2.0, lambda: (Path(profil) / 'lockfile').unlink()).start()

            class Processus:
                def poll(self):
                    return 0
            return Processus()
        mgr.lanceur_normal = lanceur
        s.aller('/navigateur')
        _preparer(p, 'comparaison', 'DOS-001', 'Quel est le délai de prescription de l’action en paiement ?')
        p.wait_for_load_state('load')
        _attendre(p, "() => /Google refuse/.test((document.getElementById('n5673-live') || {}).textContent || '')", 'main non rendue sur le refus de Google', 120000)   # deux démarrages possibles du navigateur sur une machine chargée
        verifier(any(r.startswith('/os') for r in ordalie.requetes), 'P113o : la page simulée n’a pas été ouverte')
        verifier(not any(x['etat'] == 'a_autoriser' for x in _demandes(banc) if x['genre'] == 'comparaison'), 'P113o : une confirmation a été demandée')
        p.click('#n5673-live button:has-text("Se connecter dans une fenêtre normale")')
        _attendre(p, "() => /Fenêtre normale fermée/.test((document.getElementById('n5673-live') || {}).textContent || '')", 'fermeture de la fenêtre normale non détectée', 30000)
        verifier(len(lancements) == 1 and lancements[0][0].endswith('profil') and lancements[0][1].startswith(ordalie.url.split('/os/')[0]),
                 'P113o : fenêtre normale mal lancée : %s' % lancements)
        p.click('#n5673-live button:has-text("Reprendre")')
        _etape('question, réponse et sources lues dans la page, note du dossier')
        fin = time.monotonic() + 90 * _facteur_delai()
        while time.monotonic() < fin and not any(x['genre'] == 'comparaison' and x['etat'] in ('pret', 'partielle', 'echec') for x in _demandes(banc)):
            time.sleep(0.5)
        cmp = next(x for x in _demandes(banc) if x['genre'] == 'comparaison')
        verifier(cmp['etat'] == 'pret', 'P113o : demande non aboutie : %s (%s)' % (cmp['etat'], cmp['motif']))
        verifier('cinq ans' in cmp['reponse'], 'P113o : réponse non lue')
        verifier(cmp['titre'] == 'Prescription quinquennale civile', 'P113o : titre de la conversation non relevé : %r' % cmp['titre'])
        with banc.desk() as d:
            trace = json.loads(d.db.execute("SELECT trace FROM ordalie56113_demandes WHERE genre='comparaison'").fetchone()[0] or '{}')
        verifier(trace.get('texte', '').startswith('Quel est le délai') and trace.get('heure') and trace.get('conversation'), 'P113o : trace de l’envoi absente : %s' % trace)
        verifier('legifrance.gouv.fr/codes/article_lc/LEGIARTI000019017112' in cmp['sources'], 'P113o : lien Légifrance absent : %s' % cmp['sources'])
        banc.travailler()                                          # comparaison par le modèle local (faux modèle du banc)
        s.aller('/navigateur')
        _attendre(p, "() => document.querySelector('.o113-comparaison') && document.querySelector('.o113-sources a[href*=\"legifrance.gouv.fr\"]')",
                  'comparaison ou sources non affichées', 30000)
        s.propre('P113o (comparaison)')

        _etape('rédaction : document téléchargé par le pilote et rangé dans DOS-001')
        _preparer(p, 'redaction', 'DOS-001', 'Génère un courrier de mise en demeure en Word pour le client.')
        p.wait_for_load_state('load')
        fin = time.monotonic() + 120 * _facteur_delai()
        while time.monotonic() < fin and not any(x['genre'] == 'redaction' and x['etat'] in ('pret', 'partielle', 'echec') for x in _demandes(banc)):
            time.sleep(0.5)
        red = next(x for x in _demandes(banc) if x['genre'] == 'redaction')
        doc = json.loads(red['document'] or '{}')
        verifier(red['etat'] == 'pret' and doc.get('chemin', '').endswith('/Pièces récupérées/Ordalie/Courrier de mise en demeure.docx'),
                 'P113o : document non rangé : %s %s %s' % (red['etat'], red['motif'], doc))
        verifier(not [x for x in PARASITES if x in red['reponse']], 'P113o : réponse de la rédaction polluée : %s' % [x for x in PARASITES if x in red['reponse']])
        with banc.desk() as d:
            pas = d.db.execute('SELECT steps FROM nav5673_sessions ORDER BY updated DESC LIMIT 1').fetchone()[0]
        verifier('Télécharger le document' in pas, 'P113o : la carte du document n’a pas servi : %s' % pas[-400:])
        fichier = banc.cloud / doc['chemin'].lstrip('/')
        verifier(fichier.is_file() and fichier.read_bytes()[:2] == b'PK', 'P113o : fichier absent du dossier : %s' % fichier)
        s.aller('/navigateur')
        _attendre(p, "() => /Pièces récupérées/.test((document.querySelector('.o113-doc-lieu') || {}).textContent || '') && document.querySelector('.o113-doc a[href*=\"/dossier/fichier\"]')",
                  'document non signalé dans la carte (nom, emplacement, « Ouvrir »)')
        s.propre('P113o (rédaction)')

        _etape('sans dossier : fichiers dans Téléchargements/AxiorHub/Ordalie (simulé), téléchargement de l’avocat renommé, aucun GUID')
        onglet = nv.Tab(mgr.browser.cdp)                            # l'avocat télécharge lui-même un fichier dans la fenêtre d'Ordalie
        onglet.evaluate("(() => { const a = document.createElement('a'); a.download = 'Annexe manuelle.pdf';"
                        " a.href = URL.createObjectURL(new Blob(['%PDF-1.4 annexe fictive'], {type: 'application/pdf'}));"
                        " document.body.appendChild(a); a.click(); a.remove(); return true; })()")
        SANS = 'Génère un courrier de mise en demeure en Word, sans dossier.'
        s.aller('/navigateur')
        _preparer(p, 'redaction', '', SANS)
        sans = _attendre_demande(banc, SANS, ('pret', 'partielle', 'echec'), 120)
        visible = telechargements / 'AxiorHub' / 'Ordalie'
        ranges = sorted(x.name for x in visible.iterdir()) if visible.is_dir() else []
        verifier(sans['etat'] == 'pret' and 'Courrier de mise en demeure.docx' in ranges and 'Annexe manuelle.pdf' in ranges,
                 'P113o : rangement sans dossier : %s (%s) %s' % (sans['etat'], sans['motif'], ranges))
        guid = [x.name for x in mgr.browser.downloads.iterdir() if re.fullmatch(r'[0-9a-fA-F-]{36}', x.name)]
        verifier(not guid, 'P113o : téléchargements restés sous un nom GUID : %s' % guid)
        verifier(not (Path(banc.config['state_dir']) / 'navigateur5673' / 'recuperes').exists(), 'P113o : fichier rangé dans l’état interne')
        empreintes = {x.name: hashlib.sha256(x.read_bytes()).hexdigest()[:16] for x in visible.iterdir()}
        print('      empreintes : %s' % empreintes, flush=True)

        _etape('note Word : question d’Ordalie relayée dans AxiorHub, demande suivante en file, longue rédaction, deux documents rangés')
        ordalie.duree = 4000                                        # travail par étapes (« Annuler », « Tâche en cours », « n étapes »)
        NOTE = 'Rédige une note sur la prescription de l’action en paiement.'
        _preparer(p, 'question', 'DOS-001', NOTE, nouvelle=True)   # nouvelle conversation : Ordalie demande de quoi il s'agit
        p.wait_for_load_state('load')
        _attendre(p, "() => document.querySelector('[data-o113-question] .o113-q-option')", 'question d’Ordalie non relayée au-dessus du champ', 90000)
        cadre = p.text_content('[data-o113-question]')
        verifier('Que souhaitez-vous obtenir ?' in cadre and 'Rédiger une note Word' in cadre and 'Reformuler la phrase' in cadre, 'P113o : question mal relayée : %s' % cadre[:300])
        if p.locator('#ws-ai-dock .o113-mission[data-lieu=pilote]').count():   # fenêtre de l'agent : même état de mission
            verifier(p.locator('#ws-ai-dock .o113-mission[data-lieu=pilote] .o113-q-option').count() == 2, 'P113o : question absente de la fenêtre de l’agent')
        SUITE = 'Délai de forclusion de l’action en garantie ?'
        _preparer(p, 'question', 'DOS-001', SUITE)                  # pendant la mission : en file, pas « une demande à la fois »
        _attendre_demande(banc, SUITE, ('a_lancer',), 20)
        p.click('[data-o113-question] .o113-q-option >> nth=0')
        note = _attendre_demande(banc, NOTE, ('pret', 'partielle', 'echec', 'a_reprendre'), 150)
        verifier(note['etat'] == 'pret', 'P113o : note non aboutie : %s (%s)' % (note['etat'], note['motif']))
        verifier(not [x for x in PARASITES if x in note['reponse']] and 'cinq ans' in note['reponse'],
                 'P113o : réponse polluée : %s' % [x for x in PARASITES if x in note['reponse']])
        verifier('Vérification du délai légal' in note['etapes'], 'P113o : étapes d’Ordalie non gardées à part : %s' % note['etapes'][:200])
        docs = json.loads(note['documents'] or '[]')
        verifier([x.get('titre') for x in docs] == ['Note sur la prescription', 'Annexe – chronologie des faits'], 'P113o : documents : %s' % docs)
        verifier(all((banc.cloud / x['chemin'].lstrip('/')).is_file() for x in docs), 'P113o : un document n’est pas rangé dans DOS-001 : %s' % docs)
        verifier(json.loads(note['suivi'] or '{}').get('etapes', 0) >= 3, 'P113o : progression non suivie : %s' % note['suivi'])
        suite = _attendre_demande(banc, SUITE, ('pret', 'partielle', 'echec'), 90)   # la file repart d'elle-même à la fin de la mission
        verifier(suite['etat'] == 'pret', 'P113o : demande en file non aboutie : %s (%s)' % (suite['etat'], suite['motif']))

        _etape('question sans réponse : main rendue proprement ; l’avocat répond dans Ordalie, puis « Récupérer la dernière réponse d’Ordalie »')
        with banc.desk() as d:
            d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True, 'attente': 4})   # délai d'attente court (essai)
        MANUELLE = 'Rédige une note sur le point de départ de la prescription.'
        s.aller('/navigateur')
        _preparer(p, 'question', 'DOS-001', MANUELLE, nouvelle=True)
        attente = _attendre_demande(banc, MANUELLE, ('a_reprendre', 'echec', 'pret'), 90)
        verifier((attente['etat'], attente['motif']) == ('a_reprendre', 'question_sans_reponse') and attente['conversation'],
                 'P113o : main non rendue proprement : %s (%s)' % (attente['etat'], attente['motif']))
        for _ in range(60):      # la demande est close un instant avant la séance du navigateur : 15 s au plus
            if mgr.session is not None and mgr.session.state in nv.FINALS:
                break
            p.wait_for_timeout(250)
        verifier(mgr.session is not None and mgr.session.state in nv.FINALS, 'P113o : séance restée bloquée : %s' % (mgr.session.state if mgr.session else None))
        onglet = nv.Tab(mgr.browser.cdp)                            # l'avocat agit lui-même dans la fenêtre d'Ordalie (aucun geste de l'agent)
        onglet.evaluate("(() => { const b = [...document.querySelectorAll('button')].find(x => /Répondre/.test(x.textContent)); if (b) b.click();"
                        " const r = document.querySelector('input[name=choix-ordalie]'); r.checked = true; r.dispatchEvent(new Event('change')); return true; })()")
        with banc.desk() as d:
            d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True})
        p.wait_for_timeout(5000)                                     # Ordalie finit la note et ses documents après la fin de la mission
        s.aller('/navigateur?ordalie=%d' % attente['id'])                # lien « Voir la réponse » : « Tout l’historique » ouvert sur la demande
        _attendre(p, "() => document.querySelector('#o113-d%d button') && document.querySelector('#n5673-historique').open" % attente['id'],
                  'demande à reprendre absente de l’historique')
        p.click('#o113-d%d button:has-text("Récupérer la dernière réponse")' % attente['id'])
        recup = _attendre_demande(banc, MANUELLE, ('pret', 'partielle', 'echec'), 120)
        with banc.desk() as d:
            trace = json.loads(d.db.execute('SELECT trace FROM ordalie56113_demandes WHERE id=?', (attente['id'],)).fetchone()[0] or '{}')
        verifier(trace.get('conversation') == recup['conversation'], 'P113o : conversation absente de la trace : %s' % trace)
        verifier(recup['etat'] == 'pret' and len(json.loads(recup['documents'] or '[]')) == 2, 'P113o : récupération : %s (%s) %s' % (recup['etat'], recup['motif'], recup['documents']))
        verifier(not [x for x in PARASITES if x in recup['reponse']], 'P113o : réponse récupérée polluée : %s' % [x for x in PARASITES if x in recup['reponse']])
        _etape('fenêtre de l’agent : « demande à Ordalie… » suivie jusqu’au résultat depuis la page du dossier, sans aller sur la page du navigateur')
        QUESTION_AGENT = 'Demande à Ordalie quel est le délai de prescription de l’action en paiement ?'
        avant = {x['id'] for x in _demandes(banc)}
        s.aller('/dossier?id=DOS-001')
        p.click('#ws-ai-launcher')
        p.wait_for_selector('#ws-ai-question', state='visible')
        verifier(p.input_value('#ws-ai-matter') == 'DOS-001', 'P113o : le dossier ouvert n’est pas repris par la fenêtre de l’agent : %r' % p.input_value('#ws-ai-matter'))
        p.fill('#ws-ai-question', QUESTION_AGENT)
        p.click('#ws-ai-send')
        fin = time.monotonic() + 30 * _facteur_delai()
        nouvelle = None
        while time.monotonic() < fin and nouvelle is None:
            banc.travailler()
            nouvelle = next((x for x in _demandes(banc) if x['id'] not in avant), None)
            time.sleep(0.3)
        verifier(nouvelle is not None, 'P113o : aucune demande à Ordalie créée depuis la fenêtre de l’agent')
        with banc.desk() as d:
            dossier = d.db.execute('SELECT dossier FROM ordalie56113_demandes WHERE id=?', (nouvelle['id'],)).fetchone()[0]
        verifier(dossier == 'DOS-001', 'P113o : demande partie sans le dossier ouvert : %r' % dossier)
        _attendre(p, "() => document.querySelector('#ws-ai-dock .o113-mission[data-lieu=pilote]:not([hidden])')", 'carte de mission absente de la fenêtre de l’agent', 30000)
        etat = p.text_content('#ws-ai-current .mission567-state') or ''
        encore = next(x for x in _demandes(banc) if x['id'] == nouvelle['id'])
        if encore['etat'] in ('a_lancer', 'en_cours'):
            verifier('Réponse prête' not in etat, 'P113o : « Réponse prête » affiché alors que rien n’est revenu d’Ordalie : %r' % etat)
        fini = _attendre_demande(banc, encore['question'], ('pret', 'partielle', 'echec'), 150, ident=nouvelle['id'])
        verifier(fini['etat'] == 'pret', 'P113o : demande de la fenêtre de l’agent non aboutie : %s (%s)' % (fini['etat'], fini['motif']))
        _attendre(p, "() => /cinq ans/.test((document.querySelector('#ws-ai-dock .o113-mission[data-lieu=pilote] .o113-mission-extrait') || {}).textContent || '')",
                  'réponse d’Ordalie absente de la carte de la fenêtre de l’agent', 30000)
        verifier(p.locator('#ws-ai-dock .o113-mission[data-lieu=pilote] .o113-sources a[href^="https://"]').count() >= 1, 'P113o : sources sans lien dans la fenêtre de l’agent')
        verifier(p.locator('#ws-ai-dock .o113-mission[data-lieu=pilote] a.o113-mission-lien').count() == 1, 'P113o : lien « Voir dans le navigateur supervisé » absent')
        s.capture(Path(getattr(banc, 'sortie', '.')) / 'P113o-fenetre-agent.png')
        # 2nd essai réel : seconde demande dans la même discussion, SANS renvoi à l'échange : même conversation Ordalie
        SECONDE = 'Demande à Ordalie de rédiger une note Word d’une page sur ce délai'
        avant = {x['id'] for x in _demandes(banc)}
        p.fill('#ws-ai-question', SECONDE)
        p.click('#ws-ai-send')
        fin = time.monotonic() + 90 * _facteur_delai()
        seconde = None
        while time.monotonic() < fin and seconde is None:
            banc.travailler()
            seconde = next((x for x in _demandes(banc) if x['id'] not in avant), None)
            time.sleep(0.3)
        verifier(seconde is not None, 'P113o : seconde demande à Ordalie non créée')
        with banc.desk() as d:
            suite = d.db.execute('SELECT suite FROM ordalie56113_demandes WHERE id=?', (seconde['id'],)).fetchone()[0]
        with banc.desk() as d:
            lignes = [tuple(r) for r in d.db.execute('SELECT id, fil, dossier, suite, conversation, etat, nouvelle FROM ordalie56113_demandes ORDER BY id')]
        verifier(suite == fini['conversation'], 'P113o : seconde demande hors de la conversation précédente : %r au lieu de %r ; %s' % (suite, fini['conversation'], lignes))
        seconde = _attendre_demande(banc, seconde['question'], ('pret', 'partielle', 'echec', 'a_reprendre'), 150, ident=seconde['id'])
        verifier(seconde['etat'] == 'pret' and 'relayees' not in json.loads(seconde['suivi'] or '{}'),     # contexte connu : pas de question d'Ordalie
                 'P113o : seconde demande : %s (%s) ; suivi : %s' % (seconde['etat'], seconde['motif'], seconde['suivi'][:200]))
        s.aller('/dossier?id=DOS-001')                                  # fenêtre rouverte après coup : la réponse est dans la discussion
        p.click('#ws-ai-launcher')
        _attendre(p, "() => /cinq ans/.test((document.querySelector('#ws-ai-current') || {}).textContent || '') && "
                     "/Réponse d’Ordalie prête/.test((document.querySelector('#ws-ai-current .mission567-state') || {}).textContent || '')",
                  'réponse d’Ordalie absente de la carte de mission après réouverture', 30000)
        p.click('#ws-ai-close')
        s.aller('/navigateur')
        historique = p.text_content('#n5673 table')
        verifier('en_cours' not in historique and 'terminé' in historique, 'P113o : états bruts dans « Dernières séances » : %s' % historique[:300])
        s.capture(Path(getattr(banc, 'sortie', '.')) / 'P113o-ordalie.png')
        s.propre('P113o (note, question, récupération)')
        verifier(not s.externes, 'P113o : requête hors du banc : %s' % s.externes[:2])
    finally:
        od.arreter_lanceur()
        try:
            nv.manager(banc.config).close_browser()
        except Exception:   # noqa: BLE001
            pass
        nv._MANAGER = None
        nv.available = disponible
        ordalie.arreter()
        import shutil
        shutil.rmtree(telechargements, ignore_errors=True)
        for k, v in anciens.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


PARCOURS_113O = (('P113o-ordalie', 'Ordalie par le navigateur supervisé (page simulée) : refus sans autorisation, connexion à l’avocat, réponse, sources, '
                  'comparaison, document rangé dans DOS-001, question relayée, file, deux documents, récupération', p113o_ordalie),)


def main(argv=None):
    global NAV
    import argparse
    import importlib.util
    import tempfile
    parser = argparse.ArgumentParser()
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axiorhub-parcours-p113o'))
    parser.add_argument('--navigateur', default='msedge' if os.name == 'nt' else 'chromium')
    parser.add_argument('--parcours', default='P113o-ordalie')
    args = parser.parse_args(argv)
    Path(args.sortie).mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts'))
    spec = importlib.util.spec_from_file_location('parcours_navigateur', str(ROOT / 'scripts' / 'parcours-navigateur.py'))
    NAV = importlib.util.module_from_spec(spec)
    sys.modules['parcours_navigateur'] = NAV
    spec.loader.exec_module(NAV)
    connus = {ident for ident, _, _ in NAV.PARCOURS}
    NAV.PARCOURS = NAV.PARCOURS + tuple(x for x in PARCOURS_113O if x[0] not in connus)
    return NAV.lancer(args.navigateur, args.sortie, tuple(x for x in args.parcours.split(',') if x), continuer=True)


if __name__ == '__main__':
    sys.exit(main())
