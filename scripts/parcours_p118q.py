"""5.6.118 (lot O, cas 3, recette O3) : parcours P118q du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun
service réel).

Dossier fictif DOS-003, société fictive ZORVAL SAS (fiche Corporate du banc), opération « Transfert de siège » fictive et pièces PDF fictives
(procès-verbal, statuts, attestation de domiciliation, annonce légale). Assistant de la page Missions, dossier DOS-003 :
« Prépare le transfert de siège de ZORVAL » →
1. mission complexe (parcours « Formalité ») exécutée par le banc, sans aucun appel au modèle ;
2. questions REGROUPÉES : représentant, signataire (indispensables), mandataire (facultatif) ; réponses en un seul envoi ;
3. carte « Résultat à valider » SANS poste : « En attente d'un poste connecté », données de la formalité, quatre pièces jointes (empreintes
   relues sur le disque), étape du navigateur ; signature, soumission et paiement à l'avocat ;
4. poste fictif appairé (seconde identité, transport direct vers ``/compagnon56118/`` du banc) : l'étape lui est confiée, la personne accepte,
   le navigateur simulé du poste remplit le faux Guichet unique (``tests/profils_simule/serveur.py``) — brouillon seulement, jamais
   « Payer et soumettre » ni « Signer » — et enregistre le récapitulatif dans le dossier ; le reçu relance le contrôle du récapitulatif ;
5. carte mise à jour : récapitulatif contrôlé (synthèse conforme), « Guichet unique rempli par le poste » ; validation de l'ensemble.
Captures 1920 × 1080 et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
import urllib.request

import parcours_p109h as H
import parcours_p118d as K2
import parcours_p118o as O

ROOT = Path(__file__).resolve().parent.parent
DOSSIER_ID = 'DOS-003'
DEMANDE = 'Prépare le transfert de siège de ZORVAL'
ANCIEN, NOUVEAU = '10 rue du Test, 69002 Lyon', '5 place Fictive, 69003 Lyon'
REPONSES = {'Représentant': 'Mme Lucie ZORVAL, présidente (fictive)', 'Signataire': 'Mme Lucie ZORVAL (fictive)', 'Mandat': 'Aucun mandataire (déclarante)'}


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _pdf(*lignes):
    from agent import pieces56117 as P
    return P.pdf_texte([(False, 11.0, l) for l in lignes])


def _racine(banc):
    return Path(banc.cloud) / _chemin_dossier(banc).lstrip('/')


def _chemin_dossier(banc):
    with banc.desk() as d:
        from agent.common import load_matters
        return next(m['path'] for m in load_matters(d.c) if m['id'] == DOSSIER_ID)


def preparer(banc):
    from agent import corporate5636 as co
    with banc.desk() as d:
        co.schema(d)
        now = d.now()
        d.db.execute('INSERT OR IGNORE INTO companies5636(id,denomination,forme,capital,nominal,siege,rcs,siren,objet,matter,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                     ('banc-zorval', 'ZORVAL', 'SAS', '5000', '1', ANCIEN, 'Lyon', '900000002', 'Conseil (fictif)', DOSSIER_ID, now, now))
        d.db.execute('INSERT OR IGNORE INTO operations5636(id,company,kind,data,docs,state,owner,created,updated) VALUES(?,?,?,?,?,?,?,?,?)',
                     ('banc-siege-zorval', 'banc-zorval', 'siege', json.dumps({'nouveau_siege': NOUVEAU, 'date_effet': '2026-11-02', 'organe': 'assemblee',
                                                                               'date_decision': '2026-10-20', 'ancien_siege': ANCIEN}), '[]', 'actes_prets', '', now, now))
        d.db.commit()
    racine = _racine(banc)
    fichiers = {
        'Corporate/PV AGE transfert de siège ZORVAL.pdf': _pdf('PROCÈS-VERBAL fictif — ZORVAL SAS, SIREN 900000002', 'Assemblée générale extraordinaire du 20 octobre 2026',
                                                               'Le siège est transféré du ' + ANCIEN + ' au ' + NOUVEAU + ' à compter du 2 novembre 2026.'),
        'Corporate/Statuts ZORVAL à jour.pdf': _pdf('STATUTS fictifs de ZORVAL SAS mis à jour', 'Siège : ' + NOUVEAU),
        'Corporate/Attestation de domiciliation.pdf': _pdf('Attestation fictive de domiciliation au ' + NOUVEAU),
        'Corporate/Attestation de parution annonce légale.pdf': _pdf('Annonce légale fictive : transfert du siège de ZORVAL SAS'),
    }
    for rel, data in fichiers.items():
        f = racine / rel
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
    return racine


class _NavigateurGuichet:
    """Navigateur supervisé simulé du poste : sur le faux Guichet unique, la personne s'est connectée elle-même ; l'agent enregistre le
    brouillon (bouton permis) puis la page du récapitulatif dans « Pièces récupérées » du dossier. Il ne touche jamais aux boutons interdits."""

    def __init__(self, banc, site):
        self.banc, self.site, self.etats, self.rangés = banc, site, {}, {}

    def lancer(self, desk, entree, acteur, autorisation):
        sid = 'seance-%d' % len(self.etats)
        urllib.request.urlopen(self.site.origine + '/essai/connecte?valeur=1', timeout=5).read()     # la personne se connecte (FranceConnect+)
        denomination = 'ZORVAL SAS'
        req = urllib.request.Request(self.site.origine + '/brouillon', data=json.dumps({'denomination': denomination}).encode('utf-8'), method='POST')
        brouillon = json.loads(urllib.request.urlopen(req, timeout=5).read().decode('utf-8'))['id']
        consigne = entree['tache']
        champs = consigne.split('Remplir : ', 1)[1].split('. Téléverser : ', 1)[0].split(' ; ')
        pieces = consigne.split('. Téléverser : ', 1)[1].split('. Enregistrer le brouillon', 1)[0].split(' ; ')
        lignes = ['Source : ' + self.site.url, 'Formalité de modification — Récapitulatif', 'Brouillon enregistré : ' + brouillon] + champs + \
                 ['Pièce jointe : ' + x.rsplit('(', 1)[-1].rstrip(')') for x in pieces]
        nom = '%s - Formalité de modification — Récapitulatif.txt' % datetime.now().strftime('%Y-%m-%d %Hh%M')
        chemin = _chemin_dossier(self.banc).rstrip('/') + '/Pièces récupérées/' + nom
        f = Path(self.banc.cloud) / chemin.lstrip('/')
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('\n'.join(lignes), encoding='utf-8')
        self.etats[sid], self.rangés[sid] = 'en_cours', [chemin]
        return sid

    def etat(self, desk, seance):
        return self.etats.get(seance, 'erreur')

    def fichiers(self, desk, seance):
        return self.rangés.get(seance, [])


def _repondre(p, carte):
    repliees = carte.locator('details.r118-repliees')
    if repliees.count():
        repliees.locator('summary').click()
    for q in carte.locator('fieldset.r118-question').all():
        legende = q.locator('legend').inner_text()
        for debut, valeur in REPONSES.items():
            if legende.startswith(debut) and q.locator('input[type="text"]').count():
                q.locator('input[type="text"]').fill(valeur)
    with p.expect_response(lambda r: '/m56118/resultat/repondre' in r.url) as rep:
        carte.locator('form.r118-questions button[type="submit"]').click()
    verifier(rep.value.ok, 'réponses refusées (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))


def _carte_api(p, banc, mission):
    rep = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); return [r.status, await r.json()]; }',
                     banc.url + '/api440/m56118/resultat/carte?mission=' + mission)
    verifier(rep[0] == 200, 'carte illisible (HTTP %s)' % rep[0])
    return rep[1]


def p118q_formalite(banc, s):
    from agent import delegation56118 as D, poste56109 as P
    p = s.page
    sortie = Path(banc.sortie)
    preparer(banc)
    sys.path.insert(0, str(ROOT / 'tests'))
    from profils_simule.serveur import ServeurSite
    site = ServeurSite('guichet-unique-inpi')
    poste = None
    try:
        # ------------------------------------------------------------------ 1. mission confiée depuis l'assistant
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/missions')
        p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
        p.click('#ws-ai-launcher')
        p.wait_for_selector('#ws-ai-dock:not([hidden])')
        p.wait_for_function('() => document.querySelectorAll("#ws-ai-matter option").length > 3', timeout=15000)
        p.select_option('#ws-ai-matter', DOSSIER_ID)
        p.fill('#ws-ai-question', DEMANDE)
        with p.expect_response(lambda r: '/m567/mission/create' in r.url) as rep:
            p.click('#ws-ai-send')
        verifier(rep.value.ok, 'demande refusée (HTTP %d)' % rep.value.status)
        cree = rep.value.json()
        verifier(cree.get('kind') == 'mission5614' and cree.get('resultat118'), 'la demande n’a pas créé une mission complète : %s' % str(cree)[:300])
        mission = cree['resultat118']['mission']
        with banc.desk() as d:
            row = d.db.execute('SELECT parcours, owner FROM missions5614 WHERE id=?', (mission,)).fetchone()
            verifier(row['parcours'] == 'formalite', 'parcours « formalite » attendu')
            from agent.missions567 import _role
            compte = (row['owner'], _role(d, row['owner']))
        p.wait_for_selector('#ws-ai-current .mission567-card .r118-carte', timeout=20000)
        appels = banc.modele.nombre()

        # ------------------------------------------------------------------ 2. questions regroupées
        verifier(O._travailler(banc) >= 3, 'les tâches de la mission n’ont pas été exécutées')
        for _ in range(3):
            p.wait_for_function('() => { const c = document.querySelector("#ws-ai-current .r118-carte .r118-etat"); return c && ["questions", "a_valider"].includes(c.dataset.etat); }',
                                timeout=60000)
            if O._etat(p) == 'a_valider' and not p.locator('#ws-ai-current .r118-carte form.r118-questions').count():
                break
            p.wait_for_selector('#ws-ai-current .r118-carte form.r118-questions fieldset', timeout=20000)
            p.wait_for_timeout(600)
            texte = O._texte(p)
            for morceau in ('Questions à trancher', 'Représentant', 'Signataire (déclarant)'):
                verifier(morceau in texte, '« %s » absent des questions : %r' % (morceau, texte[:900]))
            verifier('Nouveau siège' not in texte.split('Questions à trancher', 1)[-1].split('Fichiers produits', 1)[0],
                     'le nouveau siège (retrouvé dans le PV) est redemandé')
            O._voir(p, 'form.r118-questions')
            s.capture(sortie / 'P118q-questions-1920.png')
            _repondre(p, O._carte(p))
            O._travailler(banc)
        O._attendre_etat(p, 'a_valider')
        verifier(banc.modele.nombre() == appels, 'la formalité a appelé le modèle (%d)' % (banc.modele.nombre() - appels))
        s.propre('Mission « formalité » et questions regroupées (1920 × 1080)')

        # ------------------------------------------------------------------ 3. carte sans poste : « En attente d'un poste connecté »
        p.wait_for_selector('#ws-ai-current .r118-carte .r118-elements', timeout=20000)
        p.wait_for_timeout(600)
        texte = O._texte(p)
        for morceau in ('Résultat à valider', 'En attente d’un poste connecté', 'Données de la formalité', 'Pièce jointe à la formalité',
                        'Étape du navigateur confiée au poste', 'restent à faire par vous sur le Guichet unique', 'J’ai tout relu : valider l’ensemble'):
            verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:1500]))
        donnees = _carte_api(p, banc, mission)
        pieces = [e for e in donnees['elements'] if e['role_libelle'] == 'Pièce jointe à la formalité']
        verifier(len(pieces) == 4, 'pièces jointes : %s' % [e['nom'] for e in pieces])
        for e in pieces:
            f = Path(banc.cloud) / e['chemin'].lstrip('/')
            verifier(f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() == e['sha256'], 'pièce absente ou différente : %s' % e['chemin'])
        with banc.desk() as d:
            etape = d.db.execute('SELECT id, etat, site FROM delegation56118_etapes WHERE mission=?', (mission,)).fetchone()
            verifier(etape and etape['etat'] == 'attente_poste' and etape['site'] == 'procedures.inpi.fr', 'étape : %s' % (dict(etape) if etape else None))
            verifier(not d.db.execute('SELECT COUNT(*) FROM formalites_effets56109').fetchone()[0], 'un effet (signature, paiement, transmission) a été préparé')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, formalité (1920 × 1080)')
        O._voir(p, '.r118-elements')
        s.capture(sortie / 'P118q-attente-1920.png')
        s.propre('Formalité prête, en attente d’un poste connecté (1920 × 1080)')
        p.set_viewport_size({'width': 390, 'height': 1800})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        deborde = p.evaluate('() => { const c = document.querySelector("#ws-ai-current .r118-carte"); return c ? c.scrollWidth - c.clientWidth : -1; }')
        verifier(0 <= deborde <= 1, 'la carte déborde à 390 px (%s px)' % deborde)
        O._carte(p).locator('.r118-tete').scroll_into_view_if_needed()
        O._capture_390(p, sortie / 'P118q-attente-390.png')
        s.propre('Formalité en attente d’un poste à 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})
        p.wait_for_timeout(300)

        # ------------------------------------------------------------------ 4. poste appairé : remplit le faux Guichet unique, enregistre le récapitulatif
        poste = K2._Poste(banc)
        poste.nav = _NavigateurGuichet(banc, site)
        with banc.desk() as d:
            code = P.appairer(d, compte, 'Poste fictif ZORVAL')
        lie = D.relier(poste.desk, compte, K2.SERVEUR, code['code'], code['empreinte_serveur'], transport=poste.transport)
        with banc.desk() as d:
            P.approuver(d, compte, D.lien(poste.desk)['poste'], lie['empreinte_poste'])
        poste.tirer()
        poste.tirer()
        [a] = [dict(r) for r in poste.desk.db.execute('SELECT nonce, tache FROM delegation56118_a_executer')]
        verifier('Ne jamais signer, soumettre ni payer' in a['tache'] and NOUVEAU in a['tache'], 'consigne du poste : %r' % a['tache'][:400])
        D.consentir(poste.desk, compte, a['nonce'], True)                     # la personne accepte sur le poste
        poste.tirer()
        seance = next(iter(poste.nav.etats))
        poste.nav.etats[seance] = 'termine'
        poste.tirer()                                                          # reçu « confirmé » avec le chemin du récapitulatif
        verifier(site.brouillons == ['/brouillon'], 'brouillons sur le faux Guichet unique : %s' % site.brouillons)
        verifier(not [c for c in site.envois() if c in ('/soumission', '/signature', '/paiement')], 'envoi interdit reçu : %s' % site.envois())
        with banc.desk() as d:
            verifier(d.db.execute('SELECT etat FROM delegation56118_etapes WHERE id=?', (etape['id'],)).fetchone()['etat'] == 'confirme', 'reçu non enregistré')
        O._travailler(banc)

        # ------------------------------------------------------------------ 5. récapitulatif contrôlé, validation de l'ensemble
        p.wait_for_function('() => (document.querySelector("#ws-ai-current .r118-carte") || {}).innerText.includes("Récapitulatif de la formalité")', timeout=60000)
        O._attendre_etat(p, 'a_valider')
        p.wait_for_timeout(600)
        texte = O._texte(p)
        for morceau in ('Récapitulatif de la formalité', 'Guichet unique rempli par le poste', 'restent à faire par vous sur le Guichet unique'):
            verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:1500]))
        apres = _carte_api(p, banc, mission)
        verifier(apres['empreinte'] != donnees['empreinte'], 'la carte n’a pas changé après le reçu du poste')
        recap = next(e for e in apres['elements'] if e['role_libelle'] == 'Récapitulatif de la formalité')
        verifier(recap['etat'] == 'pret', 'récapitulatif non conforme : %s / %s' % (recap['motif'], apres['reste_a_verifier'][:6]))
        with banc.desk() as d:
            f = d.db.execute('SELECT etat, synthese_ecarts FROM formalites56109 WHERE op_id=?', ('banc-siege-zorval',)).fetchone()
            verifier(f['etat'] == 'synthese_conforme', 'synthèse : %s %s' % (f['etat'], f['synthese_ecarts'][:300]))
        O._voir(p, '.r118-elements')
        s.capture(sortie / 'P118q-recapitulatif-1920.png')
        s.propre('Récapitulatif contrôlé après le passage du poste (1920 × 1080)')
        with p.expect_response(lambda r: '/m56118/resultat/valider' in r.url) as rep:
            O._carte(p).locator('button.r118-valider').click()
        verifier(rep.value.ok, 'validation refusée (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        valide = rep.value.json()
        verifier(valide['etat'] == 'validee' and valide['envoye'] is False, 'validation : %s' % str(valide)[:300])
        O._attendre_etat(p, 'validee', 20000)
        verifier(not [c for c in site.envois() if c in ('/soumission', '/signature', '/paiement')], 'envoi interdit reçu après validation')
        s.propre('Formalité validée : rien n’est soumis ni payé (1920 × 1080)')
    finally:
        if poste is not None:
            poste.fermer()
        site.arreter()


PARCOURS = (('P118q', 'Mission « Prépare le transfert de siège de ZORVAL » → questions regroupées → formalité prête « En attente d’un poste connecté » → '
             'poste appairé (simulé) qui remplit le faux Guichet unique sans soumettre ni payer → récapitulatif contrôlé → validation (1920, 390 px)',
             p118q_formalite),)
