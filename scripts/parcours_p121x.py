"""5.6.121 (lots OT et AG) : parcours P121x et P121y du banc ``scripts/parcours-navigateur.py`` — page « Agents et outils de l'IA ».

Vrai navigateur, données fictives (DOS-001 DURAND, example.test) ; le modèle qui propose les plans et la fiche est un FAUX modèle local branché
dans le processus du banc (``assistant56121.FABRIQUE_MODELE``) ; aucun service réel ; ``Session.propre`` vérifie qu'aucune requête ne quitte
l'adresse du banc.

- **P121x — plan visible et propositions** : instruction « fais le point du dossier et propose un rendez-vous demain » ; le plan s'affiche
  avec le niveau de chaque outil (lire, lire, préparer, agir) et RIEN n'est exécuté ; « Exécuter le plan » : étapes une à une (lectures faites,
  révision après les lectures, point du jour « à relire », rendez-vous « à confirmer ») ; aucun événement inscrit tant que l'avocat n'a pas
  cliqué ; « Confirmer » : l'événement est inscrit à l'agenda du dossier ; second plan arrêté avant toute étape (« Arrêter ») ; 390 px, sombre.
- **P121y — galerie et création d'un agent** : huit agents prêts à l'emploi ; « Utiliser cet agent » remplit la fiche ; une phrase donne une
  fiche (un outil d'action proposé par le modèle est écarté et signalé) ; « Essayer maintenant » sur DOS-001 : lectures faites, préparation
  seulement décrite, rien d'enregistré ; « Enregistrer et activer » : la carte de l'agent (prochain passage) ; « Mettre en pause » ;
  « Modifier » rouvre la fiche ; 390 px, sombre.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


class Modele:
    """Faux modèle local : réponses JSON préparées, dans l'ordre (plans, révision, fiche)."""

    def __init__(self):
        self.cfg = {'provider_type': 'ollama', 'provider_id': 'ollama', 'model': 'faux-banc'}
        self.reponses = []
        self.demandes = 0

    def complete(self, messages, temperature=None, max_tokens=3500, json_schema=None):
        self.demandes += 1
        return json.dumps(self.reponses.pop(0) if self.reponses else {'etapes': []}, ensure_ascii=False)


class Branchement:
    def __init__(self, banc):
        from agent import assistant56121 as asst, web440
        self.asst, self.banc, self.modele = asst, banc, Modele()
        self.ancien = asst.FABRIQUE_MODELE
        asst.FABRIQUE_MODELE = lambda desk, dossier: self.modele
        self.statiques = [k for k in ('/static/v56121-outils.js', '/static/v56121-outils.css') if k not in web440.STATIC]
        web440.STATIC.update({'/static/v56121-outils.js': 'text/javascript', '/static/v56121-outils.css': 'text/css'})   # tant que le raccord n'est pas fait

    def remettre(self):
        from agent import web440
        self.asst.FABRIQUE_MODELE = self.ancien
        for k in self.statiques:
            web440.STATIC.pop(k, None)


def _demain_10h():
    import sys
    sys.path.insert(0, str(ROOT / 'tests'))
    from dates_relatives import jour   # jour du cabinet, jamais celui de la machine
    return jour(1).isoformat() + 'T10:00'


def ouvrir(s, chemin='/agents-ia'):
    p = s.page
    s.aller(chemin)
    p.wait_for_selector('[data-ot121-monte]', timeout=15000 * _facteur())
    verifier(p.evaluate("() => getComputedStyle(document.querySelector('.ot121')).display === 'grid'"), 'feuille v56121-outils.css non appliquée')
    return p


def petits_ecrans(s, p, nom, sortie):
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(200)
    verifier(p.evaluate(SANS_DEFILEMENT), '%s : défilement horizontal à 390 px' % nom)
    s.capture(sortie / ('%s-390.png' % nom))
    p.emulate_media(color_scheme='dark')
    verifier(p.evaluate(SANS_DEFILEMENT), '%s : défilement horizontal en sombre' % nom)
    p.emulate_media(color_scheme='light')
    p.set_viewport_size({'width': 1366, 'height': 900})


def evenements(banc):
    from agent import agenda5634
    with banc.desk() as d:
        agenda5634.schema(d)
        return [tuple(r) for r in d.db.execute("SELECT title, matter FROM agenda5634 WHERE status='actif' AND title LIKE 'Point DURAND%'")]


def p121x_plan(banc, s):
    b = Branchement(banc)
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    try:
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 900})
        s.connecter()
        ouvrir(s, '/agents-ia?dossier=DOS-001')
        verifier(p.locator('[data-ot121-dossier]').input_value() == 'DOS-001', 'dossier non présélectionné')
        b.modele.reponses += [
            {'explication': 'Je lis le dossier et l’agenda, je prépare le point du jour, puis je propose le rendez-vous.', 'etapes': [
                {'outil': 'fiche_dossier', 'arguments': {'dossier': 'DOS-001'}, 'pourquoi': 'Connaître le dossier'},
                {'outil': 'echeances', 'arguments': {'jours': 14}, 'pourquoi': 'Dates utiles'},
                {'outil': 'preparer_briefing', 'arguments': {}, 'pourquoi': 'Point à relire'},
                {'outil': 'inscrire_agenda', 'arguments': {'titre': 'à fixer', 'debut': 'à fixer'}, 'pourquoi': 'Rendez-vous'}]},
            {'etapes': [{'outil': 'preparer_briefing', 'arguments': {}},
                        {'outil': 'inscrire_agenda', 'arguments': {'titre': 'Point DURAND', 'debut': _demain_10h(), 'dossier': 'DOS-001'}}]}]
        p.fill('[data-ot121-instruction]', 'Fais le point du dossier et propose un rendez-vous demain à 10 h')
        with p.expect_response(lambda r: '/m56121/outils/planifier' in r.url, timeout=20000 * _facteur()) as rep:
            p.locator('[data-ot121="planifier"]').click()
        verifier(rep.value.ok, 'plan refusé : %s' % rep.value.text()[:300])
        p.wait_for_selector('[data-ot121-plan]:not([hidden]) [data-ot121-etape]', timeout=10000 * _facteur())
        niveaux = p.evaluate("() => Array.from(document.querySelectorAll('[data-ot121-etape]')).map(n => [n.getAttribute('data-niveau'), n.getAttribute('data-etat')])")
        verifier(niveaux == [['lire', 'a_faire'], ['lire', 'a_faire'], ['preparer', 'a_faire'], ['agir', 'a_faire']], 'plan affiché : %r' % niveaux)
        verifier('Agir' in p.locator('[data-ot121-etapes]').inner_text(), 'niveau « Agir » non affiché')
        with banc.desk() as d:
            from agent import outils56121
            outils56121.ensure_schema(d)
            avant = d.db.execute('SELECT COUNT(*) FROM outils56121_journal').fetchone()[0]
        verifier(avant == 0, 'un outil a été appelé avant « Exécuter le plan »')
        s.capture(sortie / 'P121x-plan.png')
        s.propre('P121x : plan affiché')
        # ------------------------------------------------------------ exécution étape par étape
        p.locator('[data-ot121="executer"]').click()
        p.wait_for_selector('[data-ot121-plan][data-etat="termine"]', timeout=30000 * _facteur())
        etats = p.evaluate("() => Array.from(document.querySelectorAll('[data-ot121-etape]')).map(n => n.getAttribute('data-etat'))")
        verifier(etats == ['fait', 'fait', 'propose', 'propose'], 'états des étapes : %r' % etats)
        verifier(b.modele.demandes == 2, 'révision après les lectures absente (%d demande(s) au modèle)' % b.modele.demandes)
        verifier(evenements(banc) == [], 'rendez-vous inscrit sans le clic de l’avocat')
        p.wait_for_selector('[data-ot121-props] [data-ot121-confirmer]', timeout=10000 * _facteur())
        props = p.locator('[data-ot121-props] li[data-ot121-prop]')
        verifier(props.count() == 2, 'propositions attendues : 2, vues : %d' % props.count())
        verifier(p.locator('[data-ot121-props] [data-ot121-relu]').count() == 1, 'point du jour « à relire » absent')
        s.capture(sortie / 'P121x-propositions.png')
        # ------------------------------------------------------------ clic de l'avocat
        with p.expect_response(lambda r: '/m56121/outils/confirmer' in r.url and r.request.post_data and '"clic":true' in r.request.post_data,
                               timeout=15000 * _facteur()) as rep:
            p.locator('[data-ot121-props] [data-ot121-confirmer]').first.click()
        verifier(rep.value.ok and rep.value.json().get('fait'), 'confirmation refusée : %s' % rep.value.text()[:300])
        p.wait_for_selector('[data-ot121-resultat="confirmer"]', timeout=5000 * _facteur())
        verifier(evenements(banc) == [('Point DURAND', 'DOS-001')], 'événement absent de l’agenda du dossier : %r' % evenements(banc))
        s.propre('P121x : exécution et confirmation')
        # ------------------------------------------------------------ second plan, arrêté avant toute étape
        b.modele.reponses.append({'etapes': [{'outil': 'point_du_jour', 'arguments': {}}] * 3})
        p.fill('[data-ot121-instruction]', 'Fais le point de la journée')
        with p.expect_response(lambda r: '/m56121/outils/planifier' in r.url, timeout=20000 * _facteur()) as rep:
            p.locator('[data-ot121="planifier"]').click()
        verifier(rep.value.ok, 'second plan refusé')
        p.wait_for_function("() => document.querySelectorAll('[data-ot121-etape]').length === 3", timeout=10000 * _facteur())
        with p.expect_response(lambda r: '/m56121/outils/arreter' in r.url, timeout=10000 * _facteur()):
            p.locator('[data-ot121="arreter"]').click()
        p.wait_for_selector('[data-ot121-plan][data-etat="arrete"]', timeout=10000 * _facteur())
        etats = p.evaluate("() => Array.from(document.querySelectorAll('[data-ot121-etape]')).map(n => n.getAttribute('data-etat'))")
        verifier(etats == ['arrete'] * 3, 'arrêt : %r' % etats)
        verifier(p.locator('[data-ot121="executer"]').is_disabled(), '« Exécuter » encore possible après l’arrêt')
        s.propre('P121x : arrêt')
        petits_ecrans(s, p, 'P121x', sortie)
        s.propre('P121x : 390 px et sombre')
    finally:
        b.remettre()


def p121y_agents(banc, s):
    b = Branchement(banc)
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    try:
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 900})
        s.connecter()
        ouvrir(s)
        verifier(p.locator('[data-ag121-modele]').count() == 8, 'galerie : %d agent(s)' % p.locator('[data-ag121-modele]').count())
        # ------------------------------------------------------------ galerie
        with p.expect_response(lambda r: '/m56121/outils/galerie/utiliser' in r.url, timeout=10000 * _facteur()):
            p.locator('[data-ag121-utiliser="veille_dossier"]').click()
        p.wait_for_selector('[data-ag121-fiche][data-ag121-pret="1"]:not([hidden])', timeout=5000 * _facteur())
        verifier(p.locator('[data-ag121-fiche] input[name="nom"]').input_value() == 'Veille d’un dossier', 'fiche de la galerie non remplie')
        coches = p.evaluate("() => Array.from(document.querySelectorAll('[data-ag121-fiche] input[name=outil]:checked')).map(c => c.value)")
        verifier(sorted(coches) == sorted(['fiche_dossier', 'memoire_dossier', 'echeances', 'veille_juridique']), 'outils de la galerie : %r' % coches)
        # ------------------------------------------------------------ une phrase → une fiche
        b.modele.reponses.append({'nom': 'Point hebdomadaire DURAND', 'frequence': 'hebdomadaire', 'jours': '1', 'heure': '08:15',
                                  'sources': 'Fiche et échéances du dossier', 'resultat': 'Un projet de courriel au client',
                                  'outils': ['fiche_dossier', 'echeances', 'preparer_brouillon', 'envoyer_courriel'],
                                  'consigne': 'Chaque lundi, fais le point du dossier et prépare un courriel au client, à relire.'})
        p.fill('[data-ag121-phrase]', 'Chaque lundi, fais le point du dossier DURAND et prépare un courriel au client')
        with p.expect_response(lambda r: '/m56121/outils/fiche' in r.url, timeout=20000 * _facteur()) as rep:
            p.locator('[data-ag121="fiche"]').click()
        verifier(rep.value.ok, 'fiche refusée : %s' % rep.value.text()[:300])
        p.wait_for_function("() => document.querySelector('[data-ag121-fiche] input[name=nom]').value === 'Point hebdomadaire DURAND'", timeout=5000 * _facteur())
        verifier('envoyer_courriel' in p.locator('[data-ag121-ecartes]').inner_text(), 'outil d’action non signalé comme écarté')
        coches = p.evaluate("() => Array.from(document.querySelectorAll('[data-ag121-fiche] input[name=outil]:checked')).map(c => c.value)")
        verifier(sorted(coches) == ['echeances', 'fiche_dossier', 'preparer_brouillon'], 'outils de la fiche : %r' % coches)
        verifier('À valider' in p.locator('[data-ag121-validation]').inner_text(), 'ce qui demande la validation n’est pas dit')
        s.capture(sortie / 'P121y-fiche.png')
        # ------------------------------------------------------------ essai sans effet
        b.modele.reponses.append({'etapes': [{'outil': 'fiche_dossier', 'arguments': {}}, {'outil': 'preparer_brouillon',
                                                                                         'arguments': {'corps': 'Bonjour, voici le point de la semaine.'}}]})
        p.select_option('[data-ag121-fiche] select[name="essai_dossier"]', 'DOS-001')
        with p.expect_response(lambda r: '/m56121/outils/essayer' in r.url, timeout=20000 * _facteur()) as rep:
            p.locator('[data-ag121="essayer"]').click()
        verifier(rep.value.ok, 'essai refusé : %s' % rep.value.text()[:300])
        p.wait_for_selector('[data-ag121-essai-fait="1"]', timeout=10000 * _facteur())
        essai = p.evaluate("() => Array.from(document.querySelectorAll('[data-ag121-essai-etape]')).map(n => [n.getAttribute('data-ag121-essai-etape'), n.getAttribute('data-etat')])")
        verifier(essai == [['fiche_dossier', 'fait'], ['preparer_brouillon', 'essai']], 'essai : %r' % essai)
        with banc.desk() as d:
            from agent import routines5652
            routines5652.ensure_schema(d)
            n = d.db.execute("SELECT COUNT(*) FROM routines5652 WHERE task_type='agent'").fetchone()[0]
        verifier(n == 0, 'l’essai a enregistré un agent')
        s.propre('P121y : fiche et essai')
        # ------------------------------------------------------------ enregistrer et activer
        p.evaluate('() => { window.__bancAvantEnvoi = true; }')
        with p.expect_response(lambda r: '/m56121/outils/enregistrer' in r.url, timeout=15000 * _facteur()) as rep:
            p.locator('[data-ag121="enregistrer"]').click()
        verifier(rep.value.ok, 'enregistrement refusé : %s' % rep.value.text()[:300])
        p.wait_for_function('() => !window.__bancAvantEnvoi', timeout=15000 * _facteur())
        p.wait_for_selector('[data-ot121-monte]', timeout=15000 * _facteur())
        carte = p.locator('[data-ag121-agent]')
        verifier(carte.count() == 1, 'carte de l’agent absente : %d' % carte.count())
        texte = carte.inner_text()
        verifier('Activé' in texte and 'Prochain passage' in texte and 'Point hebdomadaire DURAND' in texte, 'carte : %r' % texte[:300])
        with banc.desk() as d:
            ligne = d.db.execute("SELECT id, enabled, permissions_json FROM routines5652 WHERE task_type='agent'").fetchone()
        verifier(ligne and ligne['enabled'] == 1 and json.loads(ligne['permissions_json'])['outils'] == ['echeances', 'fiche_dossier', 'preparer_brouillon'],
                 'agent enregistré : %r' % (dict(ligne) if ligne else None))
        s.capture(sortie / 'P121y-agent.png')
        # ------------------------------------------------------------ pause
        _nav().envoyer(p, '/m5652/routine/activer', lambda: p.locator('[data-ag121-pause]').click(), 'Mettre en pause')
        p.wait_for_selector('[data-ag121-agent]', timeout=10000 * _facteur())
        verifier('En pause' in p.locator('[data-ag121-agent]').inner_text(), 'agent non mis en pause')
        s.propre('P121y : enregistrement et pause')
        # ------------------------------------------------------------ « Modifier » rouvre la fiche de l'agent
        p.locator('[data-ag121-modifier]').click()
        p.wait_for_selector('[data-ag121-fiche][data-ag121-pret="1"]:not([hidden])', timeout=10000 * _facteur())
        verifier(p.locator('[data-ag121-fiche] input[name="nom"]').input_value() == 'Point hebdomadaire DURAND', '« Modifier » n’a pas rouvert la fiche')
        s.propre('P121y : modifier')
        petits_ecrans(s, p, 'P121y', sortie)
        s.propre('P121y : 390 px et sombre')
    finally:
        b.remettre()


PARCOURS = (('P121x', 'Agents et outils de l’IA : instruction en plusieurs étapes — plan affiché avec le niveau de chaque outil, rien d’exécuté avant '
                      '« Exécuter le plan », lectures puis révision, point du jour à relire, rendez-vous proposé puis inscrit au clic de l’avocat, '
                      'plan arrêté, 390 px, sombre', p121x_plan),
            ('P121y', 'Agents et outils de l’IA : galerie de huit agents, fiche d’après une phrase (outil d’action écarté), essai sans effet, '
                      'agent enregistré et activé, mis en pause, fiche rouverte par « Modifier », 390 px, sombre', p121y_agents))
