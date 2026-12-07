"""5.6.117 (lot C) : parcours P117ca et P117cb du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

- P117ca — Gestion › « Convention d’honoraires et lettre de mission » : profil du cabinet, prestation de conseil publiée au barème, deux
  clients dans les Parties (DURAND et KERVILAC) et trames d'exemple validées. La vue montre la valeur contradictoire (deux clients, aucun
  retenu d'office) et ne pose que les questions manquantes ; l'avocat choisit KERVILAC, répond, enregistre ; « Données retenues » montre
  chaque valeur avec sa source (barème, Paramètres › Cabinet) et « Réponse de l’avocat ». « Produire les documents » écrit le Word et le
  PDF dans le dossier (conversion LibreOffice si le poste l'a, sinon « Conversion PDF indisponible » dit tel quel) ; aucun envoi ; sans
  prestataire de signature, renvoi vers Paramètres › Connexions ; 390 px sans défilement horizontal ; aucun code interne à l'écran.
- P117cb — Docassemble facultatif (faux service en mémoire, ``connexions5652.HTTP_FACTORY`` : rien ne sort) : fiche de connexion testée ;
  Paramètres › Connexions : approbation d'un questionnaire (version du paquet relue) ; dossier : « Ouvrir le questionnaire », réponse à la
  question native, « Reprendre les réponses » (source du formulaire), « Supprimer la session sur l’instance » après confirmation.
"""
from datetime import date, timedelta
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit
import uuid

ADMIN = ('cabinet', 'administrateur')
DOSSIER = '/Dossiers/DOS-001 - DURAND c. MARTIN'
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
CODE_BRUT = r'\b(?:client_nom|client_adresse|honoraires_montant|objet_mission|convention_honoraires|lettre_mission|a_relire|verifie|manquant|contradiction|en_cours)\b'
ENTRETIEN = 'docassemble.cabinetbanc:data/questions/mission_conseil.yml'
CLE_API = 'cle-fictive-docassemble-banc-0001'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _sortie(banc):
    return Path(getattr(banc, 'sortie', '.') or '.')


def _preparer(banc):
    from agent import cabinet_profile5689 as CP, catalogue56109 as CAT, dossiers5697 as D, fiche5698 as F, modele_docx56109 as M, questionnaire56117 as Q
    with banc.desk() as d:
        D.migrer(d, ADMIN, simulation=False)
        profil = CP.lire(d)
        CP.enregistrer(d, 'cabinet', 'administrateur', {'revision': profil['revision'], 'nom_cabinet': 'Cabinet Valbrune', 'barreau': 'Valbrune',
                                                        'adresse': '3 place du Palais, Valbrune'})
        debut = (date.fromisoformat(CAT.jour_cabinet(d)) - timedelta(days=30)).isoformat()
        ident = CAT.creer(d, ADMIN, {'libelle': 'Conseil — audit de contrat', 'categorie': 'affaires', 'type_mission': 'conseil', 'mode': 'forfait',
                                     'fixe_ht': '1 500', 'tva_statut': True, 'tva_pct': '20', 'provision_pct': '30',
                                     'inclus': 'Analyse du contrat\nNote de synthèse\nUn rendez-vous', 'exclus': 'Négociation avec le cocontractant',
                                     'modalites': 'Paiement à réception de facture.'})['id']
        CAT.publier(d, ADMIN, ident, 1, debut)
        F.ajouter_partie(d, ADMIN, 'DOS-001', {'nom': 'KERVILAC', 'role': 'client', 'type_personne': 'morale', 'siren': '732829320',
                                               'adresse': '1 rue de la Paix, Valbrune', 'courriel': 'kervilac@example.test'}, uuid.uuid4().hex)
        for t in Q.TYPES_DOC:
            m = Q.importer_trame(d, ADMIN, t, uuid.uuid4().hex)['modele']
            M.valider(d, 'cabinet', 'administrateur', {'valider_modele': True}, m['id'], M.modele(d, m['id'])['sha256'], uuid.uuid4().hex)


def _vue(s):
    s.aller('/dossier?id=DOS-001&vue=mission-conseil')
    s.page.wait_for_selector('#q117', timeout=20000)


def _envoyer(p, formulaire, route, delai=30000):
    with p.expect_response(lambda r: route in r.url, timeout=delai) as rep:
        formulaire.locator('button[type=submit]').first.click()
    verifier(rep.value.status == 200, '%s refusé : %s' % (route, rep.value.text()[:400]))
    p.wait_for_timeout(900)
    _nav().attendre_calme(p, maximum=30000)
    return rep.value


def p117ca_mission(banc, s):
    from agent.portable import which
    _preparer(banc)
    s.connecter()
    p = s.page
    s.aller('/dossier?id=DOS-001&vue=gestion')
    lien = p.locator('a', has_text='Convention d’honoraires et lettre de mission')
    verifier(lien.count() == 1, 'accès depuis Gestion absent')
    with p.expect_navigation():
        lien.click()
    p.wait_for_selector('#q117', timeout=20000)
    vue = p.locator('#q117')
    contradiction = vue.locator('fieldset.q117-contradiction', has_text='Nom ou dénomination du client')
    verifier(contradiction.count() == 1, 'valeurs contradictoires du client non signalées')
    verifier('DURAND' in contradiction.inner_text() and 'KERVILAC' in contradiction.inner_text(), 'les deux clients ne sont pas proposés')
    verifier(contradiction.locator('input[type=radio]:checked').count() == 0, 'un client a été retenu d’office')
    verifier('Barème du cabinet' in vue.inner_text(), 'source du barème absente')
    verifier('Paramètres › Cabinet' in vue.inner_text(), 'source du profil du cabinet absente')
    verifier(vue.locator('#q117-cabinet_nom').count() == 0, 'question posée alors que la valeur est connue (nom du cabinet)')
    s.capture(_sortie(banc) / 'P117ca-questions.png')
    contradiction.locator('input[value="KERVILAC"]').check()
    vue.locator('#q117-objet_mission').fill('Audit du contrat de distribution conclu avec la société ZORVAL.')
    if vue.locator('#q117-avocat_nom').count():
        vue.locator('#q117-avocat_nom').fill('Maître Claire DURAND')
    if vue.locator('#q117-date_debut').count():
        with banc.desk() as d:
            from agent.catalogue56109 import jour_cabinet
            vue.locator('#q117-date_debut').fill(jour_cabinet(d))     # jour du cabinet, jamais la date de la machine
    _envoyer(p, vue.locator('form[data-d97-api$="questionnaire/repondre"]').first, '/api440/m56117/questionnaire/repondre')
    p.wait_for_selector('#q117', timeout=20000)
    vue = p.locator('#q117')
    texte = vue.inner_text()
    verifier('Réponse de l’avocat' in texte, 'origine « Réponse de l’avocat » absente')
    verifier('source retenue : Parties du dossier' in texte, 'source retenue du client non gardée')
    verifier('(obligatoire)' not in texte and '0 obligatoire(s)' in texte, 'questions obligatoires restantes : %s' % texte[:600])
    verifier('1 500,00' in texte.replace(' ', ' '), 'montant du barème absent')
    verifier(not re.search(CODE_BRUT, texte), 'code interne à l’écran : %s' % re.findall(CODE_BRUT, texte)[:3])
    s.capture(_sortie(banc) / 'P117ca-retenues.png')
    form = vue.locator('form[data-d97-api$="questionnaire/produire"]')
    verifier(form.count() == 1, 'formulaire « Produire les documents » absent')
    verifier(form.locator('input[type=checkbox]:checked').count() == 2, 'les deux documents ne sont pas proposés')
    _envoyer(p, form, '/api440/m56117/questionnaire/produire', delai=240000)
    p.wait_for_selector('.q117-prod', timeout=20000)
    prods = p.locator('.q117-prod')
    verifier(prods.count() == 2, 'deux documents attendus : %d' % prods.count())
    liste = p.locator('.q117-prods').inner_text()
    verifier('rouvert et contrôlé' in liste, 'Word non contrôlé : %s' % liste[:500])
    if which('libreoffice'):
        verifier(liste.count('PDF vérifié') == 2, 'PDF non vérifiés : %s' % liste[:600])
        verifier('page(s), texte relu' in liste, 'pages du PDF non affichées')
    else:
        verifier('Conversion PDF indisponible' in liste, 'absence de LibreOffice non dite')
    depots = sorted(x.name for x in (banc.cloud / DOSSIER.lstrip('/')).rglob('*') if x.suffix in ('.docx', '.pdf'))
    verifier(len([x for x in depots if x.endswith('.docx')]) == 2, 'Word absents du dossier : %s' % depots)
    if which('libreoffice'):   # sans PDF produit, il n'y a rien à faire signer : le renvoi n'apparaît qu'avec le PDF
        verifier('Paramètres › Connexions' in liste, 'renvoi vers les connexions de signature absent')
    with banc.desk() as d:
        from agent import connexions5652 as CX
        CX.ensure_schema(d)
        verifier(d.db.execute('SELECT COUNT(*) FROM connexion_ops5652').fetchone()[0] == 0, 'une opération d’envoi a été créée')
    s.capture(_sortie(banc) / 'P117ca-documents.png')
    s.propre('questionnaire de mission : réponses et production')
    p.set_viewport_size({'width': 390, 'height': 844})
    _vue(s)
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px')
    s.capture(_sortie(banc) / 'P117ca-390.png')
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.propre('questionnaire de mission : 390 px')


class FauxDocassemble:
    """Instance Docassemble simulée en mémoire (formes de la documentation officielle) ; branchée par ``connexions5652.HTTP_FACTORY``."""

    def __init__(self):
        self.version, self.sessions, self.appels = '2.0.0', {}, []

    def __call__(self, origine):
        return self

    def request(self, methode, url, data=None, headers=None, limit=0):
        from agent.common import Stop
        u = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        corps = json.loads(data) if data else {}
        self.appels.append((methode, u.path))
        if (headers or {}).get('X-API-Key') != CLE_API:
            raise Stop('http_403')

        def rendre(v):
            return json.dumps(v).encode()

        def question(s):
            if 'client_representant' not in s['v']:
                return {'questionType': 'fields', 'questionText': 'Qui représente le client ?', 'questionName': 'q_representant',
                        'fields': [{'variable_name': 'client_representant', 'label': 'Représentant (nom et qualité)', 'datatype': 'text'}]}
            return {'questionType': 'deadend', 'questionText': 'Questionnaire terminé.'}
        if u.path == '/api/user':
            return rendre({'email': 'instance@example.test', 'privileges': ['developer']})
        if u.path == '/api/package':
            return rendre([{'name': 'docassemble.cabinetbanc', 'version': self.version, 'type': 'pip'}])
        if u.path == '/api/session/new':
            sid = 'B%d' % (len(self.sessions) + 1)
            self.sessions[sid] = {'v': {}, 'secret': 'secret-banc-' + sid}
            return rendre({'i': q.get('i'), 'session': sid, 'encrypted': True, 'secret': 'secret-banc-' + sid})
        src = corps if methode == 'POST' else q
        s = self.sessions.get(src.get('session'))
        if methode == 'DELETE' and u.path == '/api/session':
            self.sessions.pop(q.get('session'), None)
            return b''
        if not s or src.get('secret') != s['secret']:
            raise Stop('http_400')
        if u.path == '/api/session/question':
            return rendre(question(s))
        if u.path == '/api/session' and methode == 'POST':
            s['v'].update(corps.get('variables') or {})
            return rendre(question(s))
        if u.path == '/api/session':
            return rendre(dict(s['v']))
        raise Stop('http_404')


def _ouvrir(p, *ancres):
    """Sections repliées des Paramètres : ouvertes comme le ferait l'utilisateur (clic sur leur intitulé)."""
    for ancre in ancres:
        repli = p.locator('details.p5621-section:has(%s)' % ancre).first
        if repli.count() and repli.get_attribute('open') is None:
            repli.locator('summary').first.click()


def p117cb_docassemble(banc, s):
    from agent import connexions5652 as CX, docassemble56117 as DA, dossiers5697 as D
    faux = FauxDocassemble()
    ancien = CX.HTTP_FACTORY
    CX.HTTP_FACTORY = faux
    try:
        with banc.desk() as d:
            D.migrer(d, ADMIN, simulation=False)
            vue = CX.save(d, 'cabinet', 'administrateur', {'provider': DA.PROVIDER, 'portee': 'cabinet', 'base_url': 'https://docassemble.example.test',
                                                           'api_key': CLE_API, 'cap_questionnaire_session': True})
            verifier(CX.test(d, 'cabinet', 'administrateur', vue['id'])['ok'], 'test de la connexion Docassemble en échec')
        s.connecter()
        p = s.page
        s.aller('/parametres?rubrique=connexions')
        _ouvrir(p, '#cx52-docassemble', '#docassemble56117')
        carte = p.locator('#cx52-docassemble')
        verifier(carte.count() == 1, 'fiche de connexion Docassemble absente')
        verifier('À qualifier' in carte.inner_text(), 'mention « à qualifier » absente : %s' % carte.inner_text()[:300])
        verifier(CLE_API not in p.content(), 'clé API visible dans la page')
        section = p.locator('#docassemble56117')
        verifier(section.count() == 1, 'section des questionnaires approuvés absente')
        section.locator('details > summary').first.click()
        section.locator('[name=entretien]').fill(ENTRETIEN)
        section.locator('[name=titre]').fill('Mission de conseil (questionnaire long)')
        section.locator('[name=var_client_representant]').check()
        section.locator('[name=relu]').check()
        _envoyer(p, section.locator('form[data-d97-api$="docassemble/approuver"]'), '/api440/m56117/docassemble/approuver')
        _ouvrir(p, '#docassemble56117')
        texte = p.locator('#docassemble56117').inner_text()
        verifier('paquet docassemble.cabinetbanc, version 2.0.0' in texte, 'version approuvée non affichée : %s' % texte[:400])
        s.capture(_sortie(banc) / 'P117cb-parametres.png')
        _vue(s)
        panneau = p.locator('.q117-da')
        verifier(panneau.count() == 1, 'panneau Docassemble absent du dossier')
        _envoyer(p, panneau.locator('form[data-d97-api$="docassemble/lancer"]'), '/api440/m56117/docassemble/lancer')
        p.wait_for_selector('.q117-da-session', timeout=20000)
        session = p.locator('.q117-da-session').first
        verifier('Qui représente le client ?' in session.inner_text(), 'question de l’instance non affichée')
        verifier('secret-banc' not in p.content(), 'secret de session visible dans la page')
        session.locator('input[name="reponses.client_representant"]').fill('Mme Alice MARTIN, présidente')
        _envoyer(p, session.locator('form[data-d97-api$="docassemble/repondre"]'), '/api440/m56117/docassemble/repondre')
        session = p.locator('.q117-da-session').first
        verifier('Terminé sur l’instance' in session.inner_text(), 'fin du questionnaire non dite : %s' % session.inner_text()[:300])
        _envoyer(p, session.locator('form[data-d97-api$="docassemble/reprendre"]'), '/api440/m56117/docassemble/reprendre')
        texte = p.locator('#q117').inner_text()
        verifier('Mme Alice MARTIN, présidente' in texte and 'Questionnaire Docassemble' in texte, 'réponse reprise non montrée comme source')
        s.capture(_sortie(banc) / 'P117cb-reprise.png')
        p.once('dialog', lambda dlg: dlg.accept())
        _envoyer(p, p.locator('.q117-da-session').first.locator('form[data-d97-api$="docassemble/supprimer"]'), '/api440/m56117/docassemble/supprimer')
        verifier(('DELETE', '/api/session') in faux.appels, 'session non supprimée sur l’instance')
        verifier('Session supprimée sur l’instance' in p.locator('.q117-da').inner_text(), 'état « session supprimée » absent')
        s.propre('Docassemble : approbation, questionnaire, reprise, suppression')
    finally:
        CX.HTTP_FACTORY = ancien


PARCOURS = (('P117ca', 'Convention d’honoraires et lettre de mission : préremplissage sourcé, contradiction, réponses, Word et PDF, 390 px', p117ca_mission),
            ('P117cb', 'Docassemble facultatif : connexion, questionnaire approuvé, réponse native, reprise comme source, suppression', p117cb_docassemble))
