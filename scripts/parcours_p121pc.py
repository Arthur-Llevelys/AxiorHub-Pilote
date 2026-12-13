"""5.6.121 (lot PC) : parcours P121h2 et P121o2 du banc ``scripts/parcours-navigateur.py`` — « Prendre en charge ».

Vrai navigateur, données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test), aucun service réel : fausse messagerie IMAP du
parcours P106r (``parcours_p106r.preparer``), faux modèle LOCAL du banc (réponses de ``tests/faux_pec56121``), stockage local des dossiers.

- **P121h2 — Préparer ma réponse** : courriel de DURAND avec deux pièces jointes (l'une illisible) ; « Prendre en charge » dans la barre du
  courriel ouvert ; page commune : dossier DOS-001 retrouvé, « Préparer ma réponse » lancé d'office (5.6.121, lot SVA) ; le travail passe par la file
  (exécutée par le banc) ; résultat : projet de réponse, pièces utilisées, ce qui manque, UNE question précise ; aucun dépôt ni envoi tant que
  rien n'est demandé ; réponse à la question (le repère est remplacé, la question suivante porte sur la pièce illisible) ; « Déposer dans
  Brouillons » : un seul brouillon, rien d'envoyé. Puis un courriel d'un inconnu : aucun dossier retrouvé, préparé sans dossier d'office —
  jamais de blocage ; la création du dossier est proposée après coup (lot SVA).
- **P121o2 — Faire le point, Relire ce contrat** : depuis la fiche du dossier, « Prendre en charge » lance d'office « Faire le point sur ce
  dossier » (lot SVA) : Word écrit, relu et inscrit au registre (chronologie, prochaines actions, échéances à confirmer) ; puis « Relire ce
  contrat » (autre travail proposé) : plusieurs contrats, donc UNE question (le contrat), Word avec modifications suivies et tableau des points
  à négocier écrits dans le dossier (playbook par défaut « à adapter »).
Toute requête du navigateur vers un autre hôte que le banc fait échouer le parcours. Captures : P121h2-resultat.png, P121o2-contrat.png,
P121o2-point.png.
"""
from contextlib import contextmanager
from pathlib import Path
import io
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _chemins():
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))


@contextmanager
def _faux_modele(banc):
    from faux_pec56121 import reponse_modele
    ancien = banc.modele.reponse
    banc.modele.reponse = reponse_modele
    try:
        yield
    finally:
        banc.modele.reponse = ancien


def _travailler(banc):
    """File exécutée par le banc, sources du dossier simulées (un document), sans recherche juridique ni registre externe."""
    from unittest.mock import patch

    class Index:
        def sources(self, *a, **k):
            return ([{'id': 'doc-dossier-1', 'kind': 'document', 'path': '/Dossiers/Relance MARTIN.docx', 'title': 'Relance MARTIN',
                      'excerpt': 'Relance adressée à MARTIN le mois dernier, restée sans réponse.', 'partial': False, 'modified': '2026-11-01'}],
                    {'documents': 1})
    with patch('agent.intelligence.source_index', return_value=Index()), patch('agent.juridique5649.is_legal_question', return_value=False), \
            patch('agent.societe5688.avant', return_value={'societes': [], 'canal': 'courriel', 'propositions': []}):
        return banc.travailler()


def _etat(p):
    return p.evaluate("() => (document.querySelector('.pec121-travail[data-pec121-etat]') || {getAttribute: () => ''}).getAttribute('data-pec121-etat') || ''")


def _attendre_etat(p, etats, delai):
    p.wait_for_function("(e) => { const z = document.querySelector('.pec121-travail[data-pec121-etat]'); return z && e.indexOf(z.getAttribute('data-pec121-etat')) >= 0; }",
                        arg=list(etats), timeout=delai)


def p121h2_reponse(banc, s):
    _chemins()
    from parcours_p106r import preparer, restaurer
    from faux_pec56121 import courriel
    serveur = preparer(banc)
    serveur.ajouter('INBOX', courriel(expediteur='Claire DURAND <durand@example.test>', mid='<p121h2-1@example.test>'), set())
    serveur.ajouter('INBOX', courriel(objet='Première prise de contact (fictive)', expediteur='Paul ORLANDEC <orlandec@example.test>', mid='<p121h2-2@example.test>',
                                      pieces=False, corps='Bonjour Maître,\nJe souhaite vous consulter sur un litige commercial.\nPaul ORLANDEC'), set())
    f = _facteur()
    envois = []
    try:
        with _faux_modele(banc):
            p = s.page
            p.on('request', lambda r: envois.append(r.url) if any(x in r.url for x in ('/m5628/envoyer', '/m5628/brouillon', '/m5625/boite/repondre')) else None)
            p.set_viewport_size({'width': 1366, 'height': 768})
            s.connecter()
            s.aller('/courriels')
            p.wait_for_selector('#bx5625-rows .ax-row[data-uid]', timeout=15000 * f)
            p.locator('#bx5625-rows .ax-row[data-uid]', has_text='Devis MARTIN').first.click()
            bouton = p.locator('#bx5625-panel [data-pec121-bouton]')
            bouton.wait_for(state='visible', timeout=15000 * f)     # visible dans la barre, pas caché dans « Plus ▾ »
            brouillons_avant = len(serveur.boites['Drafts']['uids'])
            with p.expect_navigation(timeout=15000 * f):
                bouton.click()
            verifier('/prendre-en-charge' in p.url, 'la page « Prendre en charge » ne s’ouvre pas : %s' % p.url)
            cible = p.locator('.pec121-cible')
            verifier('Dossier retrouvé' in cible.inner_text() and 'DOS-001' in cible.inner_text(), 'dossier DOS-001 non retrouvé : %r' % cible.inner_text()[:300])
            verifier('Devis MARTIN.txt' in cible.inner_text(), 'pièces jointes non listées')
            # 5.6.121 (lot SVA, SV1) : la cible suffit — « Préparer ma réponse » part d'office (la consigne devient une correction après coup)
            _attendre_etat(p, ['en_cours'], 15000 * f)
            verifier('?travail=pec-' in p.url, 'adresse du travail non posée : %s' % p.url)
            verifier(len(banc.travaux('prepare_draft')) == 1 and not banc.travaux('prepare_reply'), 'travail attendu : préparation sans dépôt %r' % banc.travaux())
            verifier(_travailler(banc) >= 1, 'la file n’a rien exécuté')
            _attendre_etat(p, ['a_completer'], 20000 * f)
            z = p.locator('.pec121-travail')
            texte = z.inner_text()
            verifier('devis de la société MARTIN' in p.locator('[data-pec121-projet]').inner_text(), 'projet de réponse absent')
            utilisees = p.locator('.pec121-utilisees').inner_text()
            verifier('Devis MARTIN.txt' in utilisees and 'Le courriel reçu' in utilisees, 'pièces utilisées incomplètes : %r' % utilisees)
            manque = p.locator('.pec121-manque').inner_text()
            verifier('date de livraison convenue avec MARTIN' in manque and 'Plan des locaux.pdf' in manque, 'ce qui manque incomplet : %r' % manque)
            q = p.locator('[data-pec121-question]').inner_text()
            verifier('date de livraison convenue avec MARTIN' in q, 'question précise absente : %r' % q)
            verifier('outil' not in texte.lower() and 'modèle' not in texte.lower(), 'le résultat parle d’outils ou de modèles : %r' % texte[:400])
            verifier('DOS-001' in p.locator('[data-pec121-choix]').inner_text(), 'choix du dossier non dit en une ligne')
            verifier(p.locator('[data-pec121-corriger="consigne"]').count() == 1, 'correction « Relancer avec une consigne » absente')
            verifier(len(serveur.boites['Drafts']['uids']) == brouillons_avant, 'brouillon déposé sans geste')
            verifier(not envois, 'enregistrement ou envoi sans geste : %r' % envois)
            s.capture(Path(banc.sortie) / 'P121h2-resultat.png')
            # ---------------------------------------------------------------- la question : le repère est remplacé, la suivante porte sur la pièce
            p.fill('[data-pec121-reponse]', 'le 15 du mois prochain')
            p.locator('[data-pec121-repondre]').click()
            p.wait_for_function("() => { const t = document.querySelector('[data-pec121-projet]'); return t && t.innerText.indexOf('le 15 du mois prochain') >= 0; }",
                                timeout=15000 * f)
            verifier('[À COMPLÉTER' not in p.locator('[data-pec121-projet]').inner_text(), 'repère non remplacé')
            verifier('Plan des locaux.pdf' in p.locator('[data-pec121-question]').inner_text(), 'question suivante absente')
            # ---------------------------------------------------------------- le geste : dépôt dans Brouillons, rien d'envoyé
            with p.expect_response(lambda r: '/m56121/pec/deposer' in r.url, timeout=20000 * f) as rep:
                p.locator('[data-pec121-deposer]').click()
            verifier(rep.value.ok, 'dépôt refusé : %s' % rep.value.text()[:300])
            p.wait_for_selector('.pec121-depose', timeout=10000 * f)
            verifier(len(serveur.boites['Drafts']['uids']) == brouillons_avant + 1, 'un seul brouillon attendu')
            verifier(not [u for u in envois if '/m5628/envoyer' in u], 'envoi sans geste')
            s.propre('P121h2')
            # ---------------------------------------------------------------- courriel d'un inconnu : aucun dossier, jamais de blocage
            s.aller('/courriels')
            p.wait_for_selector('#bx5625-rows .ax-row[data-uid]', timeout=15000 * f)
            p.locator('#bx5625-rows .ax-row[data-uid]', has_text='Première prise de contact').first.click()
            bouton = p.locator('#bx5625-panel [data-pec121-bouton]')
            bouton.wait_for(state='visible', timeout=15000 * f)
            with p.expect_navigation(timeout=15000 * f):
                bouton.click()
            verifier('Aucun dossier retrouvé' in p.locator('.pec121-cible').inner_text(), 'absence de dossier non dite')
            # 5.6.121 (lot SVA, SV1) : aucune question de dossier — préparée sans dossier d'office ; la création est proposée après coup
            _attendre_etat(p, ['en_cours'], 15000 * f)
            _travailler(banc)
            _attendre_etat(p, ['pret', 'a_completer'], 20000 * f)
            verifier('Aucun dossier rattaché' in p.locator('.pec121-manque').inner_text(), 'réponse sans dossier non signalée')
            verifier(p.locator('[data-pec121-corriger="dossier"]').count() == 1, 'correction du dossier non proposée après coup')
            verifier(p.locator('#pec121-client').input_value() == 'Paul ORLANDEC', 'nom du client non proposé')
            verifier(len(serveur.boites['Drafts']['uids']) == brouillons_avant + 1, 'brouillon déposé sans geste (courriel sans dossier)')
            s.propre('P121h2 (sans dossier)')
    finally:
        restaurer(banc)


def _texte_docx(raw):
    import re
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        xml = z.read('word/document.xml').decode('utf-8')
    return xml, ' '.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', xml))


def p121o2_contrat_point(banc, s):
    _chemins()
    from faux_pec56121 import CLAUSES, docx_paragraphes
    dossier = banc.cloud / 'Dossiers' / 'DOS-001 - DURAND c. MARTIN'
    (dossier / 'Contrat de prestation MARTIN.docx').write_bytes(docx_paragraphes(CLAUSES))
    f = _facteur()
    with _faux_modele(banc):
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.connecter()
        s.aller('/dossier?id=DOS-001')
        bouton = p.locator('[data-pec121-bouton]').first
        bouton.wait_for(state='visible', timeout=15000 * f)
        with p.expect_navigation(timeout=15000 * f):
            bouton.click()
        # 5.6.121 (lot SVA, SV1) : depuis le dossier, « Faire le point » part d'office ; « Relire ce contrat » reste proposé (replié)
        verifier(p.locator('[data-pec121-lancer="point"]').count() == 1 and p.locator('[data-pec121-lancer="contrat"]').count() == 1,
                 'travaux proposés pour le dossier absents')
        # ---------------------------------------------------------------- Faire le point sur ce dossier
        _attendre_etat(p, ['pret', 'a_completer'], 30000 * f)
        point = next(dossier.rglob('Point sur le dossier*.docx'), None)
        verifier(point is not None, 'point du dossier absent du dossier')
        _xml, texte = _texte_docx(point.read_bytes())
        verifier('Chronologie sourcée' in texte and 'Prochaines actions' in texte and 'Échéances à confirmer' in texte, 'point incomplet : %r' % texte[:300])
        with banc.desk() as d:
            row = d.db.execute("SELECT production_state FROM prepared_items5689 WHERE path LIKE ? ORDER BY version_number DESC LIMIT 1",
                               ('%Point sur le dossier%',)).fetchone()
        verifier(row and row[0] == 'verified', 'point non constaté au registre : %r' % (tuple(row) if row else None))
        s.capture(Path(banc.sortie) / 'P121o2-point.png')
        s.propre('P121o2 (point)')
        # ---------------------------------------------------------------- Relire ce contrat (plusieurs contrats : une question, le choix)
        lien = p.locator('[data-pec121-autre="contrat"]')
        verifier(lien.count() == 1, 'autre travail « Relire ce contrat » non proposé après le point')
        with p.expect_navigation(timeout=15000 * f):
            lien.click()
        if p.locator('[data-pec121-auto]').count() == 0:
            options = p.evaluate("() => Array.from(document.querySelectorAll('[data-pec121-document] option')).map(o => o.textContent)")
            verifier('Contrat de prestation MARTIN.docx' in options, 'contrat Word non proposé : %r' % options)
            p.select_option('[data-pec121-document]', label='Contrat de prestation MARTIN.docx')
            p.locator('[data-pec121-lancer="contrat"]').click()
        _attendre_etat(p, ['pret', 'a_completer'], 30000 * f)
        fichiers = p.evaluate("() => Array.from(document.querySelectorAll('[data-pec121-fichier]')).map(a => [a.textContent, a.getAttribute('href') || ''])")
        verifier(len(fichiers) == 2, 'deux fichiers attendus : %r' % fichiers)
        verifier(all('/livrables/' in h for _, h in fichiers), 'liens « ouvrir » des fichiers absents : %r' % fichiers)
        verifier('à adapter' in p.locator('.pec121-mention').inner_text(), 'playbook par défaut non signalé')
        verifier(p.locator('.pec121-table tbody tr').count() >= 3, 'tableau des points à négocier absent')
        suivi = next(dossier.rglob('*modifications proposées*.docx'), None)
        verifier(suivi is not None, 'Word des modifications suivies absent du dossier')
        xml, texte = _texte_docx(suivi.read_bytes())
        verifier('<w:ins' in xml and '<w:del' in xml and 'douze derniers mois' in texte, 'modifications suivies absentes')
        verifier(next(dossier.rglob('*points à négocier*.docx'), None) is not None, 'tableau Word absent du dossier')
        s.capture(Path(banc.sortie) / 'P121o2-contrat.png')
        s.propre('P121o2 (contrat)')


PARCOURS = (('P121h2', 'Prendre en charge : « Préparer ma réponse » depuis un courriel et ses pièces — dossier retrouvé, projet, pièces utilisées, ce qui '
                       'manque, une question précise, dépôt dans Brouillons sur geste seulement ; courriel d’un inconnu préparé sans dossier', p121h2_reponse),
            ('P121o2', 'Prendre en charge depuis le dossier : « Relire ce contrat » (Word en modifications suivies, tableau des points à négocier, playbook par '
                       'défaut) et « Faire le point sur ce dossier » (Word constaté au registre)', p121o2_contrat_point))
