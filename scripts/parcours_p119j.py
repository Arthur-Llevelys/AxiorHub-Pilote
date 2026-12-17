"""5.6.119 (lot E) : parcours P119j, P119n et P119g du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun
réseau, aucun modèle réel). Roue crantée « Forcer l'IA, les compétences ou les connecteurs » à côté de « Envoyer l'instruction ».

P119j (1920 × 1080 puis 390 px) : volet de l'assistant, dossier DOS-001 ; la roue ouvre le panneau (« Automatique (recommandé) », modèles
« Connexion | modèle » groupés par connexion avec la mention local) ; choix d'un modèle et d'une compétence ; une troisième compétence
cochée affiche « Deux compétences au plus pour une demande. » ; pastille « 2 » et ligne de rappel ; Échap ferme le panneau sans fermer le
volet et rend le focus à la roue ; envoi : la demande porte les choix ; après le reçu, la pastille et le rappel disparaissent ; la carte
affiche « IA forcée : Ollama | qwen3.5:9b » et « Compétences imposées : … » ; le travail appelle le modèle forcé, le contrôle garde son modèle
(décision 8) ; portée « Pour toute la conversation » gardée après le reçu, effacée au changement de dossier.
P119n (1920 × 1080 puis 390 px) : mode local strict ; aucun modèle externe ni connecteur réseau proposé ; un modèle externe et un connecteur
réseau imposés par requête directe sont refusés avec leur message ; modèle forcé muet (pannes du faux moteur) : « En attente : le modèle
forcé ne répond pas », « Réessayer » et « Revenir au choix automatique » ; ce dernier relance la mission avec le choix automatique.
P119g (390 × 844 puis 1920 × 1080) : feuille du bas sur un écran étroit, Échap et clic hors du panneau, focus rendu ; égalité entre deux
compétences (lot C5) : « Choisir la compétence avec la roue » ouvre la rubrique Compétences.
Aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
import json
from pathlib import Path
import time
from unittest.mock import patch

import parcours_p109h as H

QUI = 'cabinet'                       # identité de l'administrateur du banc dans les requêtes
FORCE = 'qwen3.5:9b'                  # modèle local fictif ajouté à la liste d'Ollama du banc (le faux moteur répond pour tout nom)
CONCLUSIONS = {'nom': 'Conclusions MARTIN', 'objectif': 'Rédiger des conclusions en défense dans un dossier civil, moyens et pièces compris.',
               'situations': 'conclusions en défense\nréponse aux conclusions adverses', 'etapes': 'Lire les conclusions adverses'}
BAIL = {'nom': 'Bail commercial KERVILAC', 'objectif': 'Analyser un bail commercial et le renouvellement du bail, indexation du loyer comprise.',
        'situations': 'renouvellement du bail commercial\nrévision du loyer commercial\ncongé avec offre de renouvellement', 'etapes': 'Lire le bail'}
JUMELLE = dict(BAIL, nom='Baux commerciaux MARTIN')
QUESTION = 'Quels sont les délais de procédure dans le dossier DOS-001 ?'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _attendre(condition, quoi, delai=30):
    fin = time.monotonic() + delai * H._nav()._facteur_delai()
    while time.monotonic() < fin:
        if condition():
            return
        time.sleep(0.3)
    raise H._nav().Echec('attente trop longue : %s' % quoi)


def _ms(p=30000):
    return int(p * H._nav()._facteur_delai())


def _patchs():
    """Deux modèles locaux dans la liste d'Ollama du banc (lue côté serveur, dans ce processus) ; rendus à la fin du parcours."""
    from agent import forcages56119
    p = patch('agent.choix_modele56109._installes', return_value=['banc-local', FORCE])
    p.start()
    forcages56119.oublier()
    return p


def _modeles_appeles(banc):
    vus = []
    origine = banc.modele.reponse

    def reponse(corps):
        vus.append(str(corps.get('model') or ''))
        return origine(corps)
    banc.modele.reponse = reponse
    return vus


def _ouvrir_volet(p, dossier='DOS-001'):
    p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden])')
    p.wait_for_function('() => document.querySelectorAll("#ws-ai-matter option").length > 3', timeout=_ms(15000))
    if dossier:
        p.select_option('#ws-ai-matter', dossier)


def _ouvrir_roue(p, attendre=True):
    """Ouvre le panneau ; ``attendre`` : la liste des choix permis est relue (première ouverture ou dossier changé), sinon elle est gardée."""
    if attendre:
        with p.expect_response(lambda r: '/api440/m567/forcages?' in r.url, timeout=_ms()) as rep:
            p.click('#ws-ai-forcer')
        verifier(rep.value.ok, 'choix permis illisibles (HTTP %d)' % rep.value.status)
    else:
        p.click('#ws-ai-forcer')
    p.wait_for_selector('#ws-ai-forcages:not([hidden]) [data-ax119f-rubrique="ia"]', timeout=_ms())
    verifier(p.get_attribute('#ws-ai-forcer', 'aria-expanded') == 'true', 'aria-expanded de la roue non mis à jour')
    return rep.value.json() if attendre else None


def _api(p, chemin, corps=None):
    """Requête directe depuis la page (même session, jeton CSRF du volet) : rend (statut, JSON)."""
    return p.evaluate('''async ([chemin, corps]) => {
        const cfg = JSON.parse(document.querySelector('#ws-ai-config').textContent);
        const r = await fetch(cfg.prefix + '/api440/' + chemin, corps === null ? {credentials: 'same-origin'} :
          {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': cfg.csrf}, body: JSON.stringify(corps)});
        let d = null; try { d = await r.json(); } catch (e) {}
        return [r.status, d]; }''', [chemin, corps])


def _voir(p, sel):
    """Fait défiler jusqu'à l'élément (relu au moment du défilement : la carte peut être redessinée par le suivi de la mission)."""
    p.evaluate('(s) => { const n = document.querySelector(s); if (n) n.scrollIntoView({block: "nearest"}); }', sel)
    p.wait_for_timeout(200)


def _focus(p):
    return p.evaluate('() => document.activeElement && document.activeElement.id')


# ====================================================================================================== P119j
def p119j_roue(banc, s):
    from agent import competences5632 as c32, competences56109 as C
    p = s.page
    sortie = Path(banc.sortie)
    correctif = _patchs()
    try:
        with banc.desk() as d:
            sid = c32.create(d, QUI, CONCLUSIONS, scope='cabinet')['id']
            C.approuver(d, QUI, sid)
        appeles = _modeles_appeles(banc)
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/missions')
        _ouvrir_volet(p)
        verifier(p.is_visible('#ws-ai-forcer'), 'roue crantée absente de la ligne d’envoi')
        voisins = p.evaluate('() => [...document.querySelector("#ws-ai-forcer").parentElement.children].map(x => x.id || x.className)')
        suite = [v for v in voisins[voisins.index('ws-ai-forcer') + 1:] if v != 'ws-ai-forcages']   # 5.6.121 (lot RR) : « Réponse rapide » collée à gauche d'« Envoyer »
        verifier(suite[:1] == ['ws-ai-send'] or suite[:2] == ['ws-ai-rapide', 'ws-ai-send'], 'la roue n’est pas juste avant « Envoyer l’instruction » (ou « Réponse rapide » + « Envoyer ») : %r' % voisins)
        verifier(p.get_attribute('#ws-ai-forcer', 'title') == 'Forcer l’IA, les compétences ou les connecteurs', 'title de la roue')
        p.fill('#ws-ai-question', QUESTION)

        # ------------------------------------------------------------------ 1. panneau : modèle et compétence
        opts = _ouvrir_roue(p)
        verifier(opts.get('actif') is True, 'fonction inactive : %r' % opts)
        texte = p.evaluate('() => document.querySelector("#ws-ai-forcages").textContent')   # rubriques repliées comprises
        for morceau in ('Automatique (recommandé)', 'Ollama | banc-local', 'Ollama | ' + FORCE, 'local', 'Compétences', 'Connecteurs',
                        'Choix automatique des sources', 'Pour cette demande', 'Pour toute la conversation', 'Rétablir le choix automatique'):
            verifier(morceau in texte, '« %s » absent du panneau : %r' % (morceau, texte[:1500]))
        verifier(p.is_checked('#ws-ai-forcages input[name="ax119f-portee"][value="demande"]'), '« Pour cette demande » non cochée par défaut')
        p.check('#ws-ai-forcages input[name="ax119f-modele"][value="ollama|%s"]' % FORCE)
        p.click('#ws-ai-forcages [data-ax119f-rubrique="competences"] > summary')
        p.fill('#ws-ai-forcages [data-ax119f-recherche]', 'conclusions')
        verifier(p.locator('#ws-ai-forcages label[data-nom]:visible').count() == 1, 'la recherche ne filtre pas les compétences')
        p.check('#ws-ai-forcages input[name="ax119f-competence"][value="%s"]' % sid)
        p.fill('#ws-ai-forcages [data-ax119f-recherche]', '')
        autres = p.locator('#ws-ai-forcages input[name="ax119f-competence"]:not(:checked)')
        verifier(autres.count() >= 2, 'pas assez de compétences pour l’essai de la limite')
        autres.nth(0).check()
        autres = p.locator('#ws-ai-forcages input[name="ax119f-competence"]:not(:checked)')
        autres.nth(0).click()
        verifier(p.inner_text('#ws-ai-forcages [data-ax119f-message]') == 'Deux compétences au plus pour une demande.',
                 'message de la troisième compétence absent')
        verifier(p.locator('#ws-ai-forcages input[name="ax119f-competence"]:checked').count() == 2, 'trois compétences cochées')
        seconde = p.eval_on_selector_all('#ws-ai-forcages input[name="ax119f-competence"]:checked', 'l => l.map(x => x.value)')
        p.uncheck('#ws-ai-forcages input[name="ax119f-competence"][value="%s"]' % [x for x in seconde if x != sid][0])
        verifier(p.inner_text('#ws-ai-forcer .ax119f-pastille') == '2', 'pastille : %r' % p.inner_text('#ws-ai-forcer'))
        rappel = p.inner_text('#ws-ai-forcages-rappel')
        for morceau in ('IA :', 'Ollama | ' + FORCE, 'Compétence :', 'Conclusions MARTIN'):
            verifier(morceau in rappel, '« %s » absent de la ligne de rappel : %r' % (morceau, rappel))
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (panneau ouvert, 1920 × 1080)')
        H._visible(p, '#ws-ai-forcages [data-ax119f-retablir]', 'panneau 1920')
        s.capture(sortie / 'P119j-panneau-1920.png')

        # Échap : panneau fermé, volet ouvert, focus rendu à la roue
        p.keyboard.press('Escape')
        p.wait_for_selector('#ws-ai-forcages', state='hidden')
        verifier(p.is_visible('#ws-ai-dock'), 'Échap a fermé le volet au lieu du panneau')
        verifier(_focus(p) == 'ws-ai-forcer', 'focus non rendu à la roue (%r)' % _focus(p))
        verifier(p.get_attribute('#ws-ai-forcer', 'aria-expanded') == 'false', 'aria-expanded resté à true')
        s.propre('Roue crantée : modèle et compétence choisis (1920 × 1080)')

        # ------------------------------------------------------------------ 2. envoi : les choix partent, puis s'effacent au reçu
        with p.expect_response(lambda r: '/m567/mission/create' in r.url, timeout=_ms()) as rep:
            p.click('#ws-ai-send')
        verifier(rep.value.ok, 'demande refusée (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        envoye = json.loads(rep.value.request.post_data or '{}').get('forcages')
        verifier(envoye == {'modele': {'connexion': 'ollama', 'modele': FORCE}, 'competences': [sid], 'connecteurs': [], 'portee': 'demande'},
                 'choix envoyés : %r' % envoye)
        mission = rep.value.json()['id']
        p.wait_for_function('() => document.querySelector("#ws-ai-forcer .ax119f-pastille").hidden', timeout=_ms())
        verifier(p.is_hidden('#ws-ai-forcages-rappel'), 'la ligne de rappel est restée après le reçu')
        verifier(p.evaluate('() => window.AX119F.lire()') is None, 'choix « Pour cette demande » gardés après le reçu')
        p.wait_for_selector('#ws-ai-current .mission567-card [data-ax119f-trace]', timeout=_ms())
        trace = p.inner_text('#ws-ai-current .mission567-card [data-ax119f-trace]')
        for morceau in ('IA forcée : Ollama | ' + FORCE, 'Compétences imposées : Conclusions MARTIN'):
            verifier(morceau in trace, '« %s » absent de la carte : %r' % (morceau, trace))

        # le travail : modèle forcé pour la réponse, modèle de contrôle inchangé (décision 8)
        banc.travailler()
        verifier(FORCE in appeles, 'le modèle forcé n’a pas été appelé : %r' % appeles)
        verifier(all(m in (FORCE, 'banc-local') for m in appeles), 'modèle inattendu : %r' % appeles)
        with banc.desk() as d:
            row = d.db.execute('SELECT forcages,etat FROM missions_forcages56119 WHERE mission=?', (mission,)).fetchone()
            usage = d.db.execute("SELECT mode FROM skill_usage5632 WHERE skill=? ORDER BY id DESC LIMIT 1", (sid,)).fetchone()
        verifier(row and row[1] == 'actif' and json.loads(row[0])['modele']['modele'] == FORCE, 'choix non enregistrés avec la mission')
        verifier(usage and usage[0] == 'manuel', 'la compétence imposée n’a pas été utilisée par le travail')
        p.wait_for_function('() => { const c = document.querySelector("#ws-ai-current .mission567-card"); return c && !["recue", "attente", "en_cours"].includes(c.dataset.etat); }',
                            timeout=_ms(60000))
        p.wait_for_selector('#ws-ai-current .mission567-card [data-ax119f-trace]', timeout=_ms())
        _voir(p, '#ws-ai-current .mission567-card')
        s.capture(sortie / 'P119j-carte-1920.png')
        s.propre('Envoi, reçu, carte « IA forcée » (1920 × 1080)')

        # ------------------------------------------------------------------ 3. portée « Pour toute la conversation »
        p.fill('#ws-ai-question', 'Et pour le dossier DOS-001, quelles pièces manquent ?')
        _ouvrir_roue(p, False)
        p.check('#ws-ai-forcages input[name="ax119f-modele"][value="ollama|%s"]' % FORCE)
        p.check('#ws-ai-forcages input[name="ax119f-portee"][value="conversation"]')
        p.keyboard.press('Escape')
        verifier('pour toute la conversation' in p.inner_text('#ws-ai-forcages-rappel'), 'portée absente du rappel')
        with p.expect_response(lambda r: '/m567/mission/create' in r.url, timeout=_ms()) as rep:
            p.click('#ws-ai-send')
        verifier(rep.value.ok, 'deuxième demande refusée (HTTP %d)' % rep.value.status)
        verifier(json.loads(rep.value.request.post_data or '{}')['forcages']['portee'] == 'conversation', 'portée non envoyée')
        p.wait_for_function('() => document.querySelector("#ws-ai-question").value === ""', timeout=_ms())
        p.wait_for_timeout(300)
        verifier(p.inner_text('#ws-ai-forcer .ax119f-pastille') == '1', 'choix « Pour toute la conversation » effacé au reçu')
        p.select_option('#ws-ai-matter', '')
        p.wait_for_function('() => document.querySelector("#ws-ai-forcer .ax119f-pastille").hidden', timeout=_ms())
        verifier(p.evaluate('() => window.AX119F.lire()') is None, 'choix gardés après le changement de dossier')
        s.propre('Portée « Pour toute la conversation » gardée, effacée au changement de dossier')

        # ------------------------------------------------------------------ 4. 390 px
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(300)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (volet, 390 px)')
        _ouvrir_roue(p)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (panneau, 390 px)')
        p.screenshot(path=str(sortie / 'P119j-panneau-390.png'))
        p.keyboard.press('Escape')
        s.propre('Panneau à 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
    finally:
        correctif.stop()


# ====================================================================================================== P119n
def p119n_local_strict(banc, s):
    from agent import data_policy5689 as dp, forcages56119
    from agent.common import load_config, private_json
    p = s.page
    sortie = Path(banc.sortie)
    correctif = _patchs()
    catalogue = patch('agent.modeles_catalogue56109.connus', side_effect=lambda state_dir, pid: ['mistral-medium'] if pid == 'mistral' else None)
    catalogue.start()
    try:
        cfg = load_config(str(banc.config_path))
        cfg['ai_providers'] = {'mistral': {'type': 'mistral', 'enabled': True, 'external_data_allowed': True, 'url': 'https://api.mistral.example.test/v1',
                                           'model': 'mistral-medium', 'secret_file': ''}}
        cfg['hybrid_routing'] = {'mode': 'manual', 'external_client_data_approved': True}
        private_json(banc.config_path, cfg)
        with banc.desk() as d:
            o = forcages56119.options(d, QUI, 'administrateur', 'DOS-001')
            verifier(any(g['connexion'] == 'mistral' for g in o['groupes']), 'Mistral absent hors local strict (préparation du parcours)')
            dp.enregistrer(d, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'version': 0}, 'admin@example.test')
            d.setting('lawve:item:connector-axiorhub-justicelibre', {'id': 'connector-axiorhub-justicelibre', 'kind': 'connector', 'provider': 'justicelibre',
                                                                     'enabled': True, 'external_data_allowed': True, 'purposes': ['legal_analysis', 'hearing'],
                                                                     'last_test': {'status': 'ok', 'tool_specs': [{'name': 'search'}]}})
            # 5.6.123 : en local strict, les bases de droit public (JusticeLibre…) restent admises par défaut (requête générique seulement) ;
            # ce parcours éprouve le local strict SANS elles (case décochée par le cabinet) : aucun connecteur réseau
            dp.enregistrer(d, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'bases_juridiques': False,
                               'version': dp.charger(d.c['state_dir'])['revision']}, 'admin@example.test')
        appeles = _modeles_appeles(banc)
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/missions')
        _ouvrir_volet(p)
        opts = _ouvrir_roue(p)
        verifier(opts['local_strict'] is True, 'mode local strict non vu par le serveur')
        verifier([g['connexion'] for g in opts['groupes']] == ['ollama'], 'modèle externe proposé en local strict : %r' % opts['groupes'])
        verifier(all(c['acces'] == 'local' for c in opts['connecteurs']), 'connecteur réseau proposé en local strict : %r' % opts['connecteurs'])
        texte = p.inner_text('#ws-ai-forcages')
        verifier('Mistral' not in texte, 'Mistral visible dans le panneau en local strict')
        verifier('Mode local strict : aucun modèle externe n’est proposé.' in texte, 'mention du local strict absente')
        s.capture(sortie / 'P119n-local-strict-1920.png')
        p.keyboard.press('Escape')

        # requêtes directes : refus avec leur message, rien d'enregistré
        base = {'instruction': QUESTION, 'matter': 'DOS-001', 'attachments': [], 'intent': 'question', 'autonomy': 'prepare', 'due': '',
                'context': {'page': '/missions'}, 'channel': 'text'}
        statut, rep = _api(p, 'm567/mission/create', dict(base, request_key='p119n-0000000000000001', forcages={'modele': {'connexion': 'mistral', 'modele': 'mistral-medium'}}))
        verifier(statut == 400 and rep and rep.get('error') == 'forcage_modele_non_permis', 'modèle externe accepté en local strict : %s %r' % (statut, rep))
        verifier(rep.get('message') == 'Ce modèle n’est pas permis pour ce dossier (règles de confidentialité du cabinet).', 'message : %r' % rep)
        statut, rep = _api(p, 'm567/mission/create', dict(base, request_key='p119n-0000000000000002', forcages={'connecteurs': ['justicelibre']}))
        verifier(statut == 400 and rep and rep.get('error') == 'forcage_connecteur_refuse', 'connecteur réseau accepté en local strict : %s %r' % (statut, rep))
        verifier(rep.get('message', '').startswith('Ce connecteur ne peut pas être imposé'), 'message : %r' % rep)
        with banc.desk() as d:
            n = d.db.execute('SELECT COUNT(*) FROM missions_v567').fetchone()[0]
        verifier(n == 0, 'une mission a été enregistrée malgré le refus')
        p.wait_for_timeout(300)
        # les deux refus voulus (400) sont notés par la console du navigateur : seuls eux sont retirés, toute autre erreur reste comptée
        refus = [x for x in s.erreurs if 'status of 400' in x]
        verifier(len(refus) <= 2, 'refus inattendus : %r' % refus)
        s.erreurs[:] = [x for x in s.erreurs if 'status of 400' not in x]
        s.propre('Local strict : aucun choix externe, requêtes directes refusées (1920 × 1080)')

        # ------------------------------------------------------------------ modèle forcé muet : en attente, Réessayer, Revenir au choix automatique
        p.fill('#ws-ai-question', QUESTION)
        _ouvrir_roue(p, False)
        p.check('#ws-ai-forcages input[name="ax119f-modele"][value="ollama|%s"]' % FORCE)
        p.keyboard.press('Escape')
        with p.expect_response(lambda r: '/m567/mission/create' in r.url, timeout=_ms()) as rep:
            p.click('#ws-ai-send')
        verifier(rep.value.ok, 'demande refusée (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        mission = rep.value.json()['id']
        banc.modele.pannes = 50
        banc.travailler()
        with banc.desk() as d:
            job = d.db.execute('SELECT status,result FROM jobs WHERE kind="assistant_answer" ORDER BY id DESC LIMIT 1').fetchone()
        verifier(job and job[0] == 'error' and json.loads(job[1]).get('erreur') == 'forcage_modele_sans_reponse', 'travail : %r' % (tuple(job) if job else None,))
        verifier(set(appeles) <= {FORCE}, 'un autre modèle a été appelé à la place du modèle forcé : %r' % appeles)
        p.evaluate('(id) => window.axh567Relire && window.axh567Relire(id)', mission)
        p.wait_for_selector('#ws-ai-current .mission567-card [data-ax119f-attente]', timeout=_ms(40000))
        attente = p.inner_text('#ws-ai-current .mission567-card [data-ax119f-attente]')
        for morceau in ('En attente : le modèle forcé ne répond pas.', 'Réessayer', 'Revenir au choix automatique'):
            verifier(morceau in attente, '« %s » absent : %r' % (morceau, attente))
        verifier('Le modèle forcé ne répond pas' in p.inner_text('#ws-ai-current .mission567-card'), 'motif absent de la carte')
        _voir(p, '#ws-ai-current .mission567-card')
        s.capture(sortie / 'P119n-attente-1920.png')
        banc.modele.pannes = 0
        del appeles[:]
        with p.expect_response(lambda r: '/m567/forcages/automatique' in r.url, timeout=_ms()) as rep:
            p.click('#ws-ai-current .mission567-card [data-ax119f-automatique]')
        verifier(rep.value.ok, '« Revenir au choix automatique » refusé (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        with banc.desk() as d:
            etat = d.db.execute('SELECT etat FROM missions_forcages56119 WHERE mission=?', (mission,)).fetchone()[0]
        verifier(etat == 'abandonne', 'choix non abandonnés : %r' % etat)
        _attendre(lambda: any(t['kind'] == 'assistant_answer' and t['status'] == 'pending' for t in banc.travaux()), 'reprise de la mission')
        banc.travailler()
        verifier(appeles and FORCE not in appeles, 'la reprise automatique a encore appelé le modèle forcé : %r' % appeles)
        p.evaluate('(id) => window.axh567Relire && window.axh567Relire(id)', mission)
        p.wait_for_function('() => { const t = document.querySelector("#ws-ai-current .mission567-card [data-ax119f-trace]"); return t && t.innerText.includes("Choix automatique rétabli"); }',
                            timeout=_ms(40000))
        verifier(p.locator('#ws-ai-current .mission567-card [data-ax119f-attente]').count() == 0, 'bandeau « En attente » resté après la reprise')
        s.propre('Modèle forcé muet : en attente, retour au choix automatique (1920 × 1080)')

        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(300)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (carte, 390 px)')
        p.screenshot(path=str(sortie / 'P119n-carte-390.png'))
        s.propre('Carte à 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
    finally:
        catalogue.stop()
        correctif.stop()


# ====================================================================================================== P119g
def p119g_feuille_et_egalite(banc, s):
    from agent import competences5632 as c32, competences56109 as C
    p = s.page
    sortie = Path(banc.sortie)
    correctif = _patchs()
    try:
        with banc.desk() as d:
            premiere = c32.create(d, QUI, BAIL, scope='cabinet')['id']
            C.approuver(d, QUI, premiere)
            seconde = c32.create(d, QUI, JUMELLE, scope='cabinet')['id']
            C.approuver(d, QUI, seconde)
        p.set_viewport_size({'width': 390, 'height': 844})
        s.connecter()
        s.aller('/missions')
        _ouvrir_volet(p)
        _ouvrir_roue(p)
        g = p.evaluate('''() => { const n = document.querySelector('#ws-ai-forcages'), r = n.getBoundingClientRect(), c = getComputedStyle(n);
                          return {pos: c.position, bas: Math.round(innerHeight - r.bottom), gauche: Math.round(r.left), large: Math.round(r.width), vw: document.documentElement.clientWidth}; }''')
        verifier(g['pos'] == 'fixed' and abs(g['bas']) <= 1 and abs(g['gauche']) <= 1 and abs(g['large'] - g['vw']) <= 1, 'feuille du bas attendue : %r' % g)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (feuille du bas, 390 px)')
        p.screenshot(path=str(sortie / 'P119g-feuille-390.png'))
        p.keyboard.press('Escape')
        p.wait_for_selector('#ws-ai-forcages', state='hidden')
        verifier(p.is_visible('#ws-ai-dock'), 'Échap a fermé le volet')
        verifier(_focus(p) == 'ws-ai-forcer', 'focus non rendu à la roue après Échap (%r)' % _focus(p))
        p.click('#ws-ai-forcer')
        p.wait_for_selector('#ws-ai-forcages:not([hidden])')
        p.mouse.click(195, 60)            # clic hors du panneau (en-tête du volet)
        p.wait_for_selector('#ws-ai-forcages', state='hidden')
        verifier(p.is_visible('#ws-ai-dock'), 'le clic hors du panneau a fermé le volet')
        s.propre('Feuille du bas, Échap et clic hors du panneau (390 px)')

        # ------------------------------------------------------------------ égalité entre deux compétences : choisir avec la roue
        p.set_viewport_size({'width': 1920, 'height': 1080})
        p.fill('#ws-ai-question', 'Que faut-il vérifier pour le renouvellement du bail commercial ?')
        with p.expect_response(lambda r: '/m567/mission/create' in r.url, timeout=_ms()) as rep:
            p.click('#ws-ai-send')
        verifier(rep.value.ok, 'demande refusée (HTTP %d)' % rep.value.status)
        mission = rep.value.json()['id']
        banc.travailler()
        p.evaluate('(id) => window.axh567Relire && window.axh567Relire(id)', mission)
        p.wait_for_selector('#ws-ai-current .mission567-card [data-ax119f-egalite]', timeout=_ms(40000))
        p.click('#ws-ai-current .mission567-card [data-ax119f-egalite]')
        p.wait_for_selector('#ws-ai-forcages:not([hidden]) [data-ax119f-rubrique="competences"][open]', timeout=_ms())
        verifier(_focus(p) == '' or p.evaluate('() => document.activeElement.matches("[data-ax119f-recherche]")'), 'focus hors de la recherche des compétences')
        noms = p.inner_text('#ws-ai-forcages [data-ax119f-rubrique="competences"]')
        for nom in ('Bail commercial KERVILAC', 'Baux commerciaux MARTIN'):
            verifier(nom in noms, '« %s » absent de la rubrique Compétences' % nom)
        p.check('#ws-ai-forcages input[name="ax119f-competence"][value="%s"]' % premiere)
        p.keyboard.press('Escape')
        verifier('Bail commercial KERVILAC' in p.inner_text('#ws-ai-forcages-rappel'), 'compétence choisie absente du rappel')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (égalité, 1920 × 1080)')
        s.capture(sortie / 'P119g-egalite-1920.png')
        s.propre('Égalité : la compétence se choisit avec la roue (1920 × 1080)')
    finally:
        correctif.stop()


PARCOURS = (
    ('P119j', 'Roue crantée de la zone d’instruction : modèle et compétence imposés, pastille et rappel, Échap, envoi, « IA forcée » sur la carte, '
              'choix effacés au reçu, contrôle inchangé, portée « Pour toute la conversation » (1920, 390 px)', p119j_roue),
    ('P119n', 'Choix forcés en mode local strict : aucun modèle externe ni connecteur réseau proposé, requêtes directes refusées avec leur message ; '
              'modèle forcé muet → en attente, « Revenir au choix automatique » (1920, 390 px)', p119n_local_strict),
    ('P119g', 'Roue crantée sur un écran étroit : feuille du bas, Échap et clic hors du panneau, focus rendu ; égalité de deux compétences → '
              'choix avec la roue (390, 1920 px)', p119g_feuille_et_egalite),
)
