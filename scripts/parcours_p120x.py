"""5.6.120 (lot MM) : parcours P120xa et P120xc du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Messagerie simulée (faux serveur IMAP de ``tests/fake_imap440`` derrière la vraie ``Mailbox`` : aucune connexion, SMTP interdit pendant le
parcours) ; stockage local du banc ; trames d'exemple validées pour le parcours ; aucun modèle de langage n'est appelé par les missions.

- **P120xa — Prospect** : courriel fictif d'un prospect (page Missions ouverte sur ce courriel), volet de l'assistant, dossier DOS-001,
  « Prépare la lettre de mission de ce prospect et joins le PDF au brouillon » → UNE carte de mission guidée à quatre éléments (Objectif,
  Ce qui manque, Travaux prêts, Prochaine action) ; l'adresse proposée est sourcée (« Trouvé dans : Courriel reçu »), jamais retenue sans
  clic ; prestation et niveau choisis en boutons → proposition d'honoraires du barème ; « Retenir les valeurs proposées » ; derniers champs →
  lettre de mission (Word du modèle du cabinet, PDF relu) et brouillon de réponse déposé dans « Drafts » avec CE PDF (même empreinte que le
  fichier du dossier), rien d'envoyé. Même objet dans Missions (« #mission-mm120-… ») et dans la fiche du dossier ; « Valider l'ensemble » ;
  aucun second dépôt ; 390 px sans défilement horizontal.
- **P120xc — Contentieux** : deux écritures adverses fictives et notre projet de conclusions (proposé par AxiorHub puis corrigé par
  l'avocat) ; fiche du dossier › Travail › « Missions guidées » : documents cochés, « Contentieux » → carte dans Missions : nouveautés
  sourcées, dates à vérifier, arguments et preuves, projet mis à jour (correction de l'avocat conservée, vérifiée dans le fichier du
  dossier), bordereau ; « Déclarer la version remise » avec sa preuve → compte rendu au client déposé dans « Drafts », rien d'envoyé ; 390 px.
Captures : P120xa-manque-1920.png, P120xa-travaux-1920.png, P120xa-missions-1920.png, P120xa-390.png, P120xc-carte-1920.png, P120xc-remis-1920.png,
P120xc-390.png.
"""
import hashlib
import json
from pathlib import Path
import sys
import uuid
from unittest.mock import patch

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
ADMIN = ('cabinet', 'administrateur')
DOSSIER = '/Dossiers/DOS-001 - DURAND c. MARTIN'
DEMANDE = 'Prépare la lettre de mission de ce prospect et joins le PDF au brouillon'
CARTE_VOLET = '#ws-ai-current .mission567-card .mm120-carte'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _reponse_ok(rep, lieu):
    if rep.ok:
        return
    try:
        corps = rep.text()[:300]
    except Exception:   # noqa: BLE001 — corps déjà sorti du cache du navigateur
        corps = ''
    verifier(False, '%s refusée (HTTP %d) : %s' % (lieu, rep.status, corps))


class Messagerie:
    """Messagerie simulée du banc (faux IMAP, SMTP interdit), installée puis retirée ; la configuration du banc est rendue à la fin."""

    def __init__(self, banc):
        self.banc = banc

    def __enter__(self):
        import smtplib
        sys.path.insert(0, str(ROOT / 'tests'))
        from fake_imap440 import FakeIMAP
        self.FakeIMAP = FakeIMAP
        self.avant = self.banc.config_path.read_text(encoding='utf-8')
        secret = Path(self.banc.base) / 'imap-p120x.secret'
        secret.write_text('mot-de-passe-fictif', encoding='utf-8')
        secret.chmod(0o600)   # sous Linux, un secret lisible par d'autres est refusé (comme en production)
        cfg = json.loads(self.avant)
        cfg['mail'] = {**cfg['mail'], 'enabled': True, 'username': 'cabinet', 'password_file': str(secret)}
        self.smtp = smtplib.SMTP.connect, smtplib.SMTP.send_message

        def interdit(*_a, **_k):
            raise AssertionError('P120x : envoi SMTP tenté')
        FakeIMAP.reset()
        self.rustines = [patch('agent.mailbox.imaplib.IMAP4_SSL', FakeIMAP)]
        for r in self.rustines:
            r.start()
        smtplib.SMTP.connect = smtplib.SMTP.send_message = interdit
        self.banc.config_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
        return self

    def __exit__(self, *exc):
        import smtplib
        for r in self.rustines:
            try:
                r.stop()
            except RuntimeError:
                pass
        smtplib.SMTP.connect, smtplib.SMTP.send_message = self.smtp
        self.banc.config_path.write_text(self.avant, encoding='utf-8')
        return False

    def brouillons(self):
        from email import policy
        from email.parser import BytesParser
        return [(item['flags'], BytesParser(policy=policy.default).parsebytes(item['raw'])) for _u, item in sorted(self.FakeIMAP.folders['Drafts'].items())]

    def depots(self):
        return len([x for x in self.FakeIMAP.log if x[0] == 'APPEND'])


def _preparer_cabinet(d):
    from agent import cabinet_profile5689 as CP, dossiers5697 as D
    D.migrer(d, ADMIN, simulation=False)
    profil = CP.lire(d)
    CP.enregistrer(d, 'cabinet', 'administrateur', {'revision': profil['revision'], 'nom_cabinet': 'Cabinet Valbrune', 'barreau': 'Valbrune',
                                                    'adresse': '3 place du Palais, Valbrune'})


def _mission(banc, ident):
    from agent import modeles_mission56120 as MM
    with banc.desk() as d:
        row = MM._row(d, ident)
        verifier(row is not None, 'mission %s absente de la base' % ident)
        return MM._charger(row)


def _texte(p, sel):
    return p.evaluate('(s) => (document.querySelector(s) || {}).innerText || ""', sel)


def _poster(p, selecteur, route, delai):
    with p.expect_response(lambda r: route in r.url, timeout=delai) as rep:
        p.locator(selecteur).first.click()
    _reponse_ok(rep.value, route)
    p.wait_for_timeout(300)
    return rep.value.json()


# ======================================================================================== P120xa : Prospect
def p120xa_prospect(banc, s):
    from agent import modele_docx56109 as M, questionnaire56117 as Q
    p = s.page
    sortie = Path(banc.sortie)
    delai = int(30000 * _facteur())
    with Messagerie(banc) as mel:
        with banc.desk() as d:
            _preparer_cabinet(d)
            m = Q.importer_trame(d, ADMIN, 'lettre_mission', uuid.uuid4().hex)['modele']
            M.valider(d, 'cabinet', 'administrateur', {'valider_modele': True}, m['id'], M.modele(d, m['id'])['sha256'], uuid.uuid4().hex)
            cle = hashlib.sha256(b'courriel-prospect-p120xa').hexdigest()
            rapports = Path(d.c['state_dir']) / 'reports'
            rapports.mkdir(exist_ok=True)
            (rapports / (cle + '.json')).write_text(json.dumps({'sender': 'prospect@example.test', 'subject': 'Analyse de nos conditions générales de vente',
                                                                'message_id': '<demande-p120xa@example.test>'}), encoding='utf-8')
        # ------------------------------------------------------------------ 1. instruction libre depuis le courriel, carte à quatre éléments
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/missions?key=' + cle)
        p.click('#ws-ai-launcher')
        p.wait_for_selector('#ws-ai-dock:not([hidden])')
        p.wait_for_function('() => document.querySelectorAll("#ws-ai-matter option").length > 3', timeout=delai)
        p.select_option('#ws-ai-matter', 'DOS-001')
        p.fill('#ws-ai-question', DEMANDE)
        with p.expect_response(lambda r: '/m567/mission/create' in r.url, timeout=delai * 2) as rep:
            p.click('#ws-ai-send')
        _reponse_ok(rep.value, 'demande')
        cree = rep.value.json()
        verifier(cree.get('kind') == 'modele_mission56120' and cree.get('modele120'), 'la demande n’a pas lancé la mission guidée : %s' % str(cree)[:400])
        ident = cree['id']
        p.wait_for_selector(CARTE_VOLET + ' .mm120-manque', timeout=delai)
        texte = _texte(p, CARTE_VOLET)
        for morceau in ('Objectif', 'Ce qui manque', 'Travaux prêts', 'Prochaine action', 'Prospect : de la demande à la lettre de mission',
                        'Proposé : prospect@example.test', 'Trouvé dans : Courriel reçu', 'Retenir', 'Je ne sais pas', 'Plus tard'):
            verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:1500]))
        arb = p.locator(CARTE_VOLET + ' .mm122-arbitrages li')   # 5.6.122 (CJ6, R21) : arbitrages prioritaires en tête de « Ce qui manque »
        verifier(1 <= arb.count() <= 3, 'arbitrages prioritaires absents ou trop nombreux : %d' % arb.count())
        texte_arb = p.locator(CARTE_VOLET + ' .mm122-arbitrages').inner_text()
        verifier(('Source :' in texte_arb or 'Aucune source' in texte_arb) and ('Débloque' in texte_arb or 'Précise' in texte_arb),
                 'arbitrage sans source ou sans effet : %r' % texte_arb[:400])
        verifier(not mel.FakeIMAP.log, 'messagerie touchée avant tout geste : %s' % mel.FakeIMAP.log[:3])
        verifier('client_courriel' not in _mission(banc, ident)['reponses'], 'une valeur proposée a été retenue sans geste')
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
        s.capture(sortie / 'P120xa-manque-1920.png')
        s.propre('Carte de la mission guidée : ce qui manque (1920 × 1080)')

        # ------------------------------------------------------------------ 2. prestation et niveau en boutons → barème
        q = CARTE_VOLET + ' .mm120-question[data-champ="%s"]'
        p.locator(q % 'prestation' + ' .mm120-option', has_text='Conditions générales de vente').first.click()
        p.locator(q % 'niveau' + ' .mm120-option', has_text='Standard').first.click()
        out = _poster(p, CARTE_VOLET + ' .mm120-enregistrer', '/m56120/mm/repondre', delai)
        verifier(out['modele120']['etat'] == 'a_completer', 'état après la prestation : %s' % out['modele120']['etat'])
        p.wait_for_function('(s) => /Barème du cabinet/.test((document.querySelector(s) || {}).innerText || "")', arg=CARTE_VOLET, timeout=delai)
        # ------------------------------------------------------------------ 3. « Retenir les valeurs proposées », puis les derniers champs
        _poster(p, CARTE_VOLET + ' .mm120-retenir-tout', '/m56120/mm/repondre', delai)
        p.wait_for_timeout(400)
        for champ, valeur in (('client_adresse', '12 rue des Lilas, Valbrune'), ('avocat_nom', 'Maître Claire DURAND'), ('client_nom', 'SAS KERVILAC'),
                              ('cabinet_nom', 'Cabinet Valbrune')):
            champ_ = p.locator((q % champ) + ' .mm120-entree')
            if champ_.count():
                champ_.first.fill(valeur)
        out = _poster(p, CARTE_VOLET + ' .mm120-enregistrer', '/m56120/mm/repondre', delai * 12)
        v = out['modele120']
        verifier(v['etat'] == 'a_valider', 'état final : %s — %s' % (v['etat'], [(x['id'], x['etat'], x['message']) for x in v['etapes']]))
        # ------------------------------------------------------------------ 4. stockage et Brouillons : le PDF exact, un seul dépôt, rien d'envoyé
        mission = _mission(banc, ident)
        pdf = mission['livrables']['lettre_pdf']
        fichier = banc.cloud / pdf['chemin'].lstrip('/')
        verifier(fichier.is_file() and fichier.read_bytes().startswith(b'%PDF-'), 'PDF absent du dossier : %s' % pdf['chemin'])
        verifier(hashlib.sha256(fichier.read_bytes()).hexdigest() == pdf['sha256'], 'PDF du dossier différent du PDF contrôlé')
        verifier((banc.cloud / mission['livrables']['lettre_word']['chemin'].lstrip('/')).is_file(), 'Word absent du dossier')
        b = mel.brouillons()
        verifier(len(b) == 1 and not mel.FakeIMAP.folders['Sent'], 'messagerie : %d brouillon(s), %d envoyé(s)' % (len(b), len(mel.FakeIMAP.folders['Sent'])))
        flags, msg = b[0]
        pieces = list(msg.iter_attachments())
        verifier('\\Draft' in flags and str(msg['To']) == 'prospect@example.test', 'brouillon non conforme : %s' % msg['To'])
        verifier(len(pieces) == 1 and hashlib.sha256(pieces[0].get_payload(decode=True)).hexdigest() == pdf['sha256'], 'pièce jointe différente du PDF contrôlé')
        p.wait_for_function('(s) => /Déposé dans « Drafts » et relu/.test((document.querySelector(s) || {}).innerText || "")', arg=CARTE_VOLET, timeout=delai)
        lien = p.locator(CARTE_VOLET + ' .mm120-travail[data-livrable="lettre_pdf"] a.mm120-ouvrir')
        verifier(lien.count() == 1 and '/livrables/' in (lien.get_attribute('href') or ''), 'lien du lecteur commun absent pour le PDF')
        p.evaluate('(s) => document.querySelector(s)?.scrollIntoView({block: "start"})', CARTE_VOLET + ' .mm120-travaux')
        s.capture(sortie / 'P120xa-travaux-1920.png')
        s.propre('Travaux prêts : lettre, PDF, brouillon déposé (1920 × 1080)')
        depots = mel.depots()

        # ------------------------------------------------------------------ 5. même objet : Missions et fiche du dossier ; valider l'ensemble
        s.aller('/missions#mission-' + ident)
        detail = '#mission115-detail .mission567-card[data-mission-id="%s"] .mm120-carte' % ident
        p.wait_for_selector(detail, timeout=delai)
        verifier('Travaux prêts (3 sur 3)' in _texte(p, detail), 'Missions ne montre pas les mêmes travaux : %r' % _texte(p, detail)[:800])
        s.capture(sortie / 'P120xa-missions-1920.png')
        out = _poster(p, detail + ' .mm120-valider', '/m56120/mm/valider', delai)
        verifier(out['modele120']['etat'] == 'validee', 'validation : %s' % out['modele120']['etat'])
        verifier(mel.depots() == depots, 'un second dépôt a eu lieu (%d)' % mel.depots())
        s.propre('Même mission dans Missions, validée (1920 × 1080)')
        s.aller('/dossier?id=DOS-001&vue=travail')
        bloc = p.locator('.mm120-dossier')
        verifier(bloc.count() == 1, 'bloc « Missions guidées » absent de la fiche du dossier')
        verifier(bloc.locator('a[href$="#mission-%s"]' % ident).count() == 1, 'la mission n’est pas reliée depuis la fiche du dossier')
        s.propre('Fiche du dossier : même mission')
        # ------------------------------------------------------------------ 6. 390 px
        p.set_viewport_size({'width': 390, 'height': 1600})
        s.aller('/missions#mission-' + ident)
        p.wait_for_selector(detail, timeout=delai)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        s.capture(sortie / 'P120xa-390.png')
        s.propre('Carte à 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})


# ======================================================================================== P120xc : Contentieux
def _docx(paragraphes):
    from agent import trames56117 as T
    return T.paquet(T._document([T._p(x) for x in paragraphes]))


def _corriger(raw, avant, apres):
    import io
    import zipfile
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        xml = z.read('word/document.xml').decode('utf-8')
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as w:
            for n in z.namelist():
                w.writestr(n, xml.replace(avant, apres) if n == 'word/document.xml' else z.read(n))
    return out.getvalue()


V1 = ['CONCLUSIONS EN DÉFENSE', 'Pour : SAS ZORVAL', 'Contre : Monsieur DURAND', 'Le contrat du 2 janvier 2026 a été exécuté par la société ZORVAL.',
      'La demande de Monsieur DURAND est infondée.', 'PAR CES MOTIFS', 'Débouter Monsieur DURAND de toutes ses demandes.']
V2 = V1[:5] + ['En outre, la clause de non-concurrence invoquée est nulle faute de contrepartie (pièce adverse n° 4).'] + V1[5:] + [
    'Condamner Monsieur DURAND à payer 5 000 euros au titre de l’article 700 du code de procédure civile.']
PROPOSE = ['CONCLUSIONS EN RÉPONSE', 'Pour : Monsieur DURAND', 'Le contrat du 2 janvier 2026 lie les parties.', 'La société ZORVAL a manqué à ses obligations.',
           'PAR CES MOTIFS', 'Condamner la SAS ZORVAL à payer 10 000 euros.', 'BORDEREAU DE PIÈCES COMMUNIQUÉES', 'Pièce n° 1 : Contrat du 2 janvier 2026',
           'Pièce n° 2 : Mise en demeure du 3 mars 2026']


def p120xc_contentieux(banc, s):
    from agent import corrections56119, livrables5689 as liv
    p = s.page
    sortie = Path(banc.sortie)
    delai = int(30000 * _facteur())
    adv1, adv2 = DOSSIER + '/30_Procedure/Conclusions adverses n1.docx', DOSSIER + '/30_Procedure/Conclusions adverses n2.docx'
    projet = DOSSIER + '/20_Actes_et_conclusions/90_AxiorHub_Brouillons/Projet de conclusions DURAND.docx'
    with Messagerie(banc) as mel:
        propose = _docx(PROPOSE)
        for chemin, raw in ((adv1, _docx(V1)), (adv2, _docx(V2)), (projet, propose)):
            f = banc.cloud / chemin.lstrip('/')
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(raw)
        with banc.desk() as d:
            _preparer_cabinet(d)
            sha = hashlib.sha256(propose).hexdigest()
            liv.ensure_schema(d)
            liv.observe(d, {'service': 'banc_p120xc', 'object': 'projet-1', 'version': sha, 'matter': 'DOS-001', 'kind': 'conclusions', 'path': projet,
                            'sha256': sha, 'title': 'Projet de conclusions DURAND', 'state': 'verified'})
            r = d.db.execute('SELECT document_id, version_id FROM prepared_items5689 WHERE path=?', (projet,)).fetchone()
            corrections56119.garder_version(d, r['document_id'], r['version_id'], '\n'.join(PROPOSE))
            from agent import modele5651
            modele5651.ensure_schema(d)
            for chemin in (adv1, adv2):
                d.db.execute("INSERT OR IGNORE INTO d51_documents(matter,path,name,nature,updated) VALUES('DOS-001',?,?,'conclusions',?)",
                             (chemin, Path(chemin).name, '2026-12-0%s' % ('1' if chemin == adv1 else '2')))
            d.db.commit()
        # l'avocat a corrigé le projet proposé par AxiorHub
        (banc.cloud / projet.lstrip('/')).write_bytes(_corriger(propose, 'a manqué à ses obligations', 'a gravement manqué à ses obligations contractuelles'))

        # ------------------------------------------------------------------ 1. fiche du dossier : documents cochés, « Contentieux »
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/dossier?id=DOS-001&vue=travail')
        ligne = p.locator('.mm120-dossier li.mm120-modele[data-modele="contentieux"]')
        verifier(ligne.count() == 1, 'modèle « Contentieux » absent de la fiche du dossier')
        ligne.locator('summary').click()
        for chemin in (adv1, adv2, projet):
            case = ligne.locator('input[data-mm120-document="%s"]' % chemin)
            verifier(case.count() == 1, 'document non proposé : %s' % chemin)
            case.check()
        with p.expect_response(lambda r: '/m56120/mm/lancer' in r.url, timeout=delai * 12) as rep:   # LibreOffice du poste : PDF du bordereau
            with p.expect_navigation(timeout=delai * 12):
                ligne.locator('button[data-mm120-lancer]').click()
        verifier(rep.value.ok, 'lancement refusé (HTTP %d)' % rep.value.status)   # corps de la réponse non relu : la page a déjà changé
        with banc.desk() as d:
            r = d.db.execute("SELECT id FROM modeles_mission56120 WHERE modele='contentieux' ORDER BY cree_le DESC LIMIT 1").fetchone()
        verifier(r is not None, 'mission « Contentieux » absente de la base')
        ident = 'mm120-' + r['id']
        detail = '#mission115-detail .mission567-card[data-mission-id="%s"] .mm120-carte' % ident
        p.wait_for_selector(detail, timeout=delai)
        texte = _texte(p, detail)
        for morceau in ('Contentieux : de nouvelles conclusions adverses au compte rendu client', 'Nouveautés sourcées', 'Dates à vérifier',
                        'Arguments et preuves', 'Projet de conclusions mis à jour', 'Bordereau de communication de pièces', 'Déclarer la version remise'):
            verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:1800]))
        mission = _mission(banc, ident)
        from agent.modeles_mission56120 import _texte_docx
        maj = ' '.join(_texte_docx((banc.cloud / mission['livrables']['projet_maj']['chemin'].lstrip('/')).read_bytes()))
        verifier('gravement manqué à ses obligations contractuelles' in maj, 'la correction de l’avocat n’est pas conservée dans le projet mis à jour')
        verifier('non-concurrence' in maj, 'la nouveauté adverse n’est pas reprise dans le projet mis à jour')
        verifier(not mel.brouillons(), 'un brouillon a été déposé avant la version remise')
        p.evaluate('(s) => document.querySelector(s)?.scrollIntoView({block: "start"})', detail)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
        s.capture(sortie / 'P120xc-carte-1920.png')
        s.propre('Contentieux : nouveautés, dates, arguments, projet mis à jour, bordereau (1920 × 1080)')

        # ------------------------------------------------------------------ 2. version remise et sa preuve → compte rendu au client (brouillon)
        p.locator(detail + ' .mm120-remise input').fill('Accusé RPVA fictif n° 2026-0001')
        out = _poster(p, detail + ' .mm120-declarer', '/m56120/mm/remise', delai * 6)
        verifier(out['modele120']['etat'] == 'a_valider', 'état après la remise : %s — %s' % (out['modele120']['etat'],
                                                                                            [(x['id'], x['etat'], x['message']) for x in out['modele120']['etapes']]))
        b = mel.brouillons()
        verifier(len(b) == 1 and str(b[0][1]['To']) == 'durand@example.test' and not mel.FakeIMAP.folders['Sent'], 'compte rendu non déposé au client')
        corps = b[0][1].get_body(preferencelist=('plain',)).get_content()
        verifier('non-concurrence' in corps and 'remises le' in corps, 'compte rendu incomplet : %r' % corps[:400])
        mission = _mission(banc, ident)
        remise = mission['livrables']['version_remise']
        verifier(remise['remis']['preuve'] == 'Accusé RPVA fictif n° 2026-0001', 'preuve de remise non conservée')
        p.wait_for_function('(s) => /Accusé RPVA fictif/.test((document.querySelector(s) || {}).innerText || "")', arg=detail, timeout=delai)
        s.capture(sortie / 'P120xc-remis-1920.png')
        s.propre('Version remise, preuve, compte rendu déposé (1920 × 1080)')
        # ------------------------------------------------------------------ 3. 390 px
        p.set_viewport_size({'width': 390, 'height': 1600})
        s.aller('/missions#mission-' + ident)
        p.wait_for_selector(detail, timeout=delai)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        s.capture(sortie / 'P120xc-390.png')
        s.propre('Carte à 390 px')
        p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P120xa', 'Mission guidée Prospect : courriel → carte à quatre éléments → barème → valeurs sourcées retenues → lettre de mission (Word, PDF) → '
             'brouillon avec le PDF exact (faux IMAP), même objet dans Missions et le dossier, validé, rien d’envoyé (1920, 390 px)', p120xa_prospect),
            ('P120xc', 'Mission guidée Contentieux : documents cochés dans le dossier → nouveautés sourcées, dates, arguments, projet mis à jour (corrections '
             'conservées), bordereau → version remise et preuve → compte rendu au client en brouillon (1920, 390 px)', p120xc_contentieux))
