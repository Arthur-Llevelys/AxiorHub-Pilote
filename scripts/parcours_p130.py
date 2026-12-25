"""5.6.130 : parcours P130a et P130n du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, aucun calcul).

Paramètres › « Mon IA entraînée sur mes données » : ordinateur à préparer, dossier fictif DOS-001 coché, relecture par écrit, sélection gardée,
entraînement proposé, IA terminée (états simulés : aucun calcul) ; réglages avancés ; même page à 380 px, sans défilement horizontal.
Captures : P130a-accueil.png, P130a-relire.png, P130a-entrainer.png, P130a-utiliser.png, P130a-sombre.png, P130a-avance.png, P130a-380.png.
"""
from datetime import datetime, timezone
import json
from pathlib import Path


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


SANS_DEFILEMENT = '() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1'


def _sombre(banc, s, nom):
    s.page.emulate_media(color_scheme='dark')
    s.page.evaluate("() => { document.documentElement.dataset.theme = 'dark'; }")
    s.page.wait_for_timeout(300)
    s.capture(Path(banc.sortie) / nom)
    s.page.emulate_media(color_scheme='light')
    s.page.evaluate("() => { delete document.documentElement.dataset.theme; }")


def p130a_atelier(banc, s):
    """Le banc n'a pas de compte de messagerie : un identifiant fictif est inscrit le temps du parcours (aucune connexion, courrier désactivé)."""
    from agent.common import private_json
    avant = banc.config['mail'].get('username', '')
    banc.config['mail']['username'] = 'cabinet'
    private_json(banc.config_path, banc.config)
    try:
        _p130a(banc, s)
    finally:
        banc.config['mail']['username'] = avant
        private_json(banc.config_path, banc.config)


def _p130a(banc, s):
    from agent.common import private_json
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    with banc.desk() as d:
        from agent.common import digest
        from agent.memory import SentMemory
        compte = d.c['mail']['username'] + '@' + d.c['mail']['host']
        memoire = SentMemory(d.c)
        for i in range(12):
            memoire.db.execute('INSERT OR REPLACE INTO examples_v2 VALUES (?,?,?,?,?,?,?,?,?,?)', (
                'p130a-%d' % i, 'DOS-001@' + digest('/DOS-001'), '[]', datetime.now(timezone.utc).isoformat(),
                'Madame,\n\nVoici une réponse fictive, variante %s.\n\nBien cordialement,\nMe Exemple' % ('ABCDEFGHIJKL'[i]), '', '{}', 'sent_example',
                digest(compte), json.dumps([['cliente@exemple.test', 'client']])))
        memoire.db.commit()
        memoire.db.close()
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/parametres')
    p.locator('a:has-text("Mon IA entraînée sur mes données")').first.click()
    p.wait_for_selector('.ac129 button:has-text("Préparer mon ordinateur")', timeout=20000 * f)
    verifier(p.locator('.ac129 .etape130').count() == 5, 'P130a : cinq étapes attendues')
    verifier(p.evaluate(SANS_DEFILEMENT), 'P130a : défilement horizontal (1 280 px)')
    s.capture(Path(banc.sortie) / 'P130a-accueil.png')
    p.locator('.ac129 .liste130 input[name=dossier][value="DOS-001"]').check()
    p.locator('.ac129 button:has-text("Voir ce qui sera appris")').click()
    p.wait_for_selector('.ac129 button:has-text("Garder cette sélection")', timeout=30000 * f)
    groupes = p.locator('.ac129 input[name=groupe]')
    verifier(groupes.count() >= 1, 'P130a : aucun texte proposé')
    verifier(all(groupes.nth(i).is_checked() for i in range(groupes.count())), 'P130a : textes non cochés d’avance')
    p.locator('.ac129 summary:has-text("Relire et écarter des passages")').last.click()
    texte = p.locator('.ac129').first.inner_text()
    verifier('réponse fictive' in texte and 'Me Exemple' not in texte, 'P130a : courriel ou signature inattendus : %r' % texte[:400])
    s.capture(Path(banc.sortie) / 'P130a-relire.png')
    verifier(p.locator('.ac129 input[name=relu]').first.get_attribute('required') is not None, 'P130a : relecture non demandée')
    p.locator('.ac129 input[name=relu]').first.check()                      # 5.6.131 : relecture confirmée avant l'apprentissage
    p.locator('.ac129 button:has-text("Garder cette sélection")').click()
    p.wait_for_selector('.ac129 .etape130:has-text("Préparez d’abord l’ordinateur")', timeout=30000 * f)
    verifier(p.locator('.ac129 button:has-text("Entraîner")').count() == 0, 'P130a : entraînement proposé sans ordinateur préparé')
    from agent import equipement130 as Q                                    # ordinateur préparé, état simulé
    essai = dict(ok=True, conversion=True, signature='essai', carte='Carte fictive', secondes=2.5)
    Q.poser(banc.config['state_dir'], etape='pret', modele='q35-4', essais={'q35-4': essai})
    p.reload()
    p.wait_for_selector('.ac129 button:has-text("Entraîner cette nuit")', timeout=20000 * f)
    s.capture(Path(banc.sortie) / 'P130a-entrainer.png')
    ident = p.locator('.ac129 input[name=version]').first.get_attribute('value')
    # Fin d'un entraînement, états simulés : aucune carte, aucun calcul dans le banc.
    d = Path(banc.config['state_dir']) / 'atelier129' / ident
    private_json(d / 'scores.json', dict(avant=2.4, apres=0.3))
    private_json(d / 'etat.json', dict(phase='termine', modele='axh-cabinet-' + ident))
    s.aller('/modele-cabinet?version=' + ident)
    p.wait_for_selector('.ac129 button:has-text("Comparer avec le texte de référence")', timeout=20000 * f)
    verifier(p.locator('.ac129 button:has-text("Utiliser mon IA dans AxiorHub")').count() == 0, 'P130a : mise en service sans comparaison')
    private_json(d / 'comparaison130.json', dict(modele='axh-cabinet-' + ident, numero=0, empreinte=''))   # comparaison faite, état simulé
    p.reload()
    p.wait_for_selector('.ac129 button:has-text("Utiliser mon IA dans AxiorHub")', timeout=20000 * f)
    verifier('inventer une réponse' in p.locator('.ac129').first.inner_text(), 'P130a : mise en garde absente')
    s.capture(Path(banc.sortie) / 'P130a-utiliser.png')
    _sombre(banc, s, 'P130a-sombre.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P130a : défilement horizontal, IA terminée (380 px)')
    p.locator('.ac129 a:has-text("Entraîner une nouvelle IA")').click()
    p.wait_for_selector('.ac129 button:has-text("Voir ce qui sera appris")', timeout=20000 * f)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P130a : défilement horizontal, accueil (380 px)')
    s.capture(Path(banc.sortie) / 'P130a-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    p.locator('.ac129 a:has-text("Réglages avancés")').click()
    p.wait_for_selector('.ac129 h2:has-text("Choisir les sources")', timeout=20000 * f)
    s.capture(Path(banc.sortie) / 'P130a-avance.png')
    s.propre('Mon IA entraînée sur mes données')
    verifier(banc.modele.nombre() == 0, 'P130a : le modèle a été appelé')


def p131a_pieces(banc, s):
    """5.6.131 : « Vérifier dans les pièces » (extraits exacts, dates divergentes signalées, abstention) et « Pénal sensible » sans Ollama local."""
    from agent.index import DocumentIndex
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    index = DocumentIndex(banc.config['state_dir'], rag={'enabled': False})
    try:
        for nom, texte in (('p131-1.txt', 'Le solde exigible de la facture fictive F2026-031 est de 9 157 euros au 1er mars 2026.'),
                           ('p131-2.txt', 'Le solde exigible de la facture fictive F2026-031 est de 9 400 euros au 01/03/2026.')):
            index.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', ('DOS-001', nom, 'v1', '', texte, ''))
            index.put_source('DOS-001', nom, texte, 'v1')
        index.db.commit()
    finally:
        index.db.close()

    def chercher(question):
        p.locator('.ac129 select[name=affaire]').select_option('DOS-001')
        p.fill('.ac129 input[name=question]', question)
        p.locator('.ac129 button:has-text("Rechercher les passages")').click()
        p.wait_for_selector('.ac129 section h2', timeout=20000 * f)
        return p.locator('.ac129').first.inner_text()

    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/modele-cabinet?vue=pieces131')
    texte = chercher('solde exigible de la facture')
    verifier('9 157 euros' in texte and '9 400 euros' in texte, 'P131a : extraits exacts absents : %r' % texte[:400])
    verifier('Montants différents' in texte and '9\xa0157 euros' in texte and 'Voir les pièces par état de lecture' in texte, 'P131a : montants comparés ou pièces par état absents')
    p.locator('.ac129 [data-copier133]').first.click()
    p.wait_for_timeout(300)
    zone = p.locator('.ac129 .copier133').first
    verifier('(p131-' in zone.locator('textarea').input_value() and (zone.locator('[role=status]').is_visible() or zone.locator('textarea').is_visible()), 'P131a : copie du passage sans effet')
    s.capture(Path(banc.sortie) / 'P131a-pieces.png')
    verifier('Je n’ai pas trouvé ce passage' in chercher('subrogation du transporteur maritime'), 'P131a : réponse sans source')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P131a : défilement horizontal (380 px)')
    s.capture(Path(banc.sortie) / 'P131a-pieces-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    from unittest.mock import patch
    from agent import penal130
    with patch.object(penal130, 'catalogue', return_value={'modele-fictif:latest': 'a' * 64}):
        s.aller('/modele-cabinet?vue=penal')
        p.wait_for_selector('.ac129 button:has-text("Tester sur le cas fictif")', timeout=20000 * f)
        s.capture(Path(banc.sortie) / 'P131a-penal.png')
    s.propre('vérifier dans les pièces')
    verifier(banc.modele.nombre() == 0, 'P131a : le modèle a été appelé')


def p133d_changements(banc, s):
    """5.6.133 (lot DIF) : une pièce remplacée ; l'écart de montant d'abord, le déplacement ensuite, sans IA ; clavier, 380 px, sombre."""
    from agent import versions133 as V
    from agent.index import DocumentIndex
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    avant = ('Article 1. Le contrat couvre les locaux de Villeneuve.\n\nArticle 2. La garantie est de 100 000 € par sinistre.\n\n'
             'Article 3. L’assuré déclare tout sinistre dans un délai de cinq jours.')
    apres = ('Article 3. L’assuré déclare tout sinistre dans un délai de cinq jours.\n\nArticle 2. La garantie est de 50 000 € par année.\n\n'
             'Article 1. Le contrat couvre les locaux de Villeneuve.')
    index = DocumentIndex(banc.config['state_dir'], rag={'enabled': False})
    try:
        index.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', ('DOS-001', 'p133-contrat.txt', 'v2', '2026-06-01', apres, ''))
        V.garder(index.db, 'DOS-001', 'p133-contrat.txt', ('v1', '2026-03-01', avant), apres)
        index.db.commit()
    finally:
        index.db.close()
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/modele-cabinet?vue=versions133')
    p.locator('.ac129 select[name=affaire]').select_option('DOS-001')
    p.locator('.ac129 button:has-text("Afficher les pièces")').click()
    p.locator('.ac129 a:has-text("p133-contrat.txt")').click()
    p.wait_for_selector('.ac129 h2:has-text("À vérifier d’abord")', timeout=20000 * f)
    premier = p.locator('.ac129 article.dif133').first
    lu = premier.inner_text().replace('\xa0', ' ')
    verifier('100 000 € par sinistre' in lu and '50 000 € par année' in lu, 'P133d : écart de montant absent en tête')
    verifier('100 000' in premier.locator('del').first.inner_text().replace('\xa0', ' ') and premier.locator('ins').count() > 0, 'P133d : mots modifiés non repérés')
    s.capture(Path(banc.sortie) / 'P133d-changements.png')
    p.locator('.ac129 summary').last.focus()
    p.keyboard.press('Enter')
    p.wait_for_timeout(200)
    verifier('Déplacé' in p.locator('.ac129 details').last.inner_text(), 'P133d : déplacement absent')
    _sombre(banc, s, 'P133d-sombre.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P133d : défilement horizontal (380 px)')
    s.capture(Path(banc.sortie) / 'P133d-380.png')
    s.propre('voir les changements')
    verifier(banc.modele.nombre() == 0, 'P133d : le modèle a été appelé')


def _scan_fictif(retourne):
    """PDF d'une page, sans texte utile tant qu'il n'est pas relu : la page est posée à l'envers."""
    lignes = ['Contrat de maintenance entre la commune de Villeneuve', 'et la societe Ardelune, signe le 14 mars 2026.', 'Le prix annuel est de 12 480 euros hors taxes.', 'Il est payable en quatre termes egaux.',
              'Le premier terme est du le premier avril 2026.', 'La garantie couvre les pieces et la main-d-oeuvre.']
    flux = 'BT /F1 20 Tf 60 740 Td 34 TL ' + ' '.join('(%s) Tj T*' % x for x in lignes) + ' ET'
    objets = ['<</Type/Catalog/Pages 2 0 R>>', '<</Type/Pages/Kids[3 0 R]/Count 1>>',
              '<</Type/Page/Parent 2 0 R/Rotate %d/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>' % (180 if retourne else 0),
              '<</Length %d>>stream\n%s\nendstream' % (len(flux), flux), '<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>']
    brut, places = b'%PDF-1.4\n', []
    for n, o in enumerate(objets, 1):
        places.append(len(brut))
        brut += ('%d 0 obj%s endobj\n' % (n, o)).encode()
    table = len(brut)
    return brut + ('xref\n0 6\n0000000000 65535 f \n' + ''.join('%010d 00000 n \n' % x for x in places) + 'trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF' % table).encode()


def p133n_navigation(banc, s):
    """5.6.133 (lot NAV) : instruction écrite dans la DISCUSSION → Ordalie SIMULÉ → réponse dans la discussion et Word rangé au dossier ;
    « ne passe pas par Ordalie » : rien ne part."""
    import io
    import os
    import sys
    import time
    import zipfile
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tests'))
    from ordalie_simule.serveur import ServeurOrdalie
    from parcours_p109h import semer_fil
    from agent import navigateur5673 as nv, ordalie56113 as od
    from parcours_delai import facteur
    ordalie = ServeurOrdalie(connecte=True, ecran=True)
    anciens = {k: os.environ.get(k) for k in (od.ESSAI_ENV, 'AXIORHUB_NAVIGATEUR_ESSAI')}
    os.environ[od.ESSAI_ENV], os.environ['AXIORHUB_NAVIGATEUR_ESSAI'] = ordalie.url, '1'
    disponible, nv._MANAGER = nv.available, None
    nv.available = lambda auth=None: True
    p = s.page

    def demandes():
        with banc.desk() as d:
            return [dict(r) for r in d.db.execute('SELECT * FROM ordalie56113_demandes ORDER BY id')]

    def dire(texte):
        s.aller('/assistant?vue=historique&thread=' + fil)
        p.fill('#h109-question', texte)
        with p.expect_navigation(timeout=20000 * facteur()):
            p.click('.h109-composeur button:has-text("Continuer cette discussion")')
        banc.travailler()
    try:
        od.demarrer_lanceur(str(banc.config_path), str(banc.auth_path))
        banc.modele.reponse = lambda corps: json.dumps({'answer': 'Projet fictif rédigé par le cabinet.', 'source_ids': [], 'limits': [], 'proposed_actions': []})
        with banc.desk() as d:
            d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True})
        p.set_viewport_size({'width': 1280, 'height': 900})
        s.connecter()
        fil = semer_fil(banc, 'cabinet')
        with banc.desk() as d:                    # même portée que celle posée par le logiciel pour une discussion du dossier
            from agent.workspace import chat_scope
            d.db.execute('UPDATE assistant_threads SET scope=? WHERE id=?', (chat_scope(d.c, {'matter': 'DOS-001', 'key': ''})[0], fil))
            d.db.commit()
        dire('Rédige un contrat d’entretien, mais ne passe pas par Ordalie.')
        verifier(not demandes(), 'P133n : une demande à Ordalie malgré le refus : %s' % demandes())
        dire('Connecte-toi à Ordalie et rédige un contrat d’entretien de locaux.')
        fin = time.monotonic() + (90 if demandes() else 3) * facteur()
        while time.monotonic() < fin and not any(x['etat'] in ('pret', 'partielle', 'echec') for x in demandes()):
            time.sleep(0.4)
        with banc.desk() as d:
            fils = [(r['role'], r['status'], str(r['content'])[:160]) for r in d.db.execute('SELECT role,status,content FROM assistant_messages WHERE thread_id=? ORDER BY id', (fil,))]
            faits = [tuple(r) for r in d.db.execute('SELECT id,kind,status,substr(result,1,200) FROM jobs ORDER BY id DESC LIMIT 5')]
        verifier(len(demandes()) == 1, 'P133n : demandes : %s ; discussion : %s ; travaux : %s' % ([(x['question'], x['etat']) for x in demandes()], fils, faits))
        x = demandes()[0]
        verifier((x['genre'], x['etat'], x['question']) == ('redaction', 'pret', 'Rédige un contrat d’entretien de locaux.'), 'P133n : %s' % [x['genre'], x['etat'], x['motif'], x['question']])
        docs = json.loads(x['documents'] or '[]')
        verifier(len(docs) == 1 and docs[0]['chemin'].endswith('/Pièces récupérées/Ordalie/Contrat (projet).docx'), 'P133n : document : %s' % docs)
        with zipfile.ZipFile(io.BytesIO((banc.cloud / docs[0]['chemin'].lstrip('/')).read_bytes())) as z:
            xml = z.read('word/document.xml').decode()
        for voulu in ('Contrat fictif d’entretien', 'Article 3. Prix', '1 240 €', '<w:tbl>', '[adresse à compléter]', 'w:highlight'):
            verifier(voulu in xml, 'P133n : absent du Word : ' + voulu)
        verifier('Vérification du délai légal' not in xml, 'P133n : étapes de travail d’Ordalie dans le Word')
        verifier('Souhaitez-vous' not in xml and 'Copier' not in xml, 'P133n : phrase adressée à l’avocat ou bouton dans le Word')
        s.aller('/assistant?vue=historique&thread=' + fil)
        corps = p.inner_text('[data-h109-detail]')
        absents = [x for x in ('Contrat fictif d’entretien', '1 240 €', 'Souhaitez-vous') if x not in corps.replace('\u00a0', ' ')]
        verifier(not absents, 'P133n : absents de la discussion : %s ; %s' % (absents, corps[:1500]))
        verifier('Contrat (projet)' in corps, 'P133n : document non signalé dans la discussion : %s' % corps[-600:])
        s.capture(Path(banc.sortie) / 'P133n-discussion.png')
        p.set_viewport_size({'width': 380, 'height': 820})
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT), 'P133n : défilement horizontal (380 px)')
        s.capture(Path(banc.sortie) / 'P133n-380.png')
        s.propre('Ordalie depuis la discussion')
    finally:
        od.arreter_lanceur()
        if nv._MANAGER is not None:
            nv._MANAGER.close_browser()
        nv._MANAGER, nv.available = None, disponible
        ordalie.arreter()
        for k, v in anciens.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def p133f_lecture(banc, s):
    """5.6.133 (lots IDX-03 et IDX-04) : page non lue, original affiché, nouvelle lecture proposée puis corrigée et annulée ; 380 px, sombre."""
    from agent.desk import Desk
    from agent.document_projects import _dav
    from agent.index import DocumentIndex
    from parcours_p108f import _semer
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    chemin, _ = _semer(banc, 'p133-scan.pdf', _scan_fictif(True))
    desk = Desk(banc.config)
    try:
        etag = _dav(desk).stat(chemin)['etag']
    finally:
        desk.db.close()
    index = DocumentIndex(banc.config['state_dir'], rag={'enabled': False})
    try:
        index.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', ('DOS-001', chemin, etag, '2026-06-01', '[Page 1]\n[Page non lue]', ''))
        index.db.commit()
    finally:
        index.db.close()
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/modele-cabinet?vue=pages133')
    p.locator('.ac129 select[name=affaire]').select_option('DOS-001')
    p.locator('.ac129 button:has-text("Afficher les pièces")').click()
    p.locator('.ac129 a:has-text("p133-scan.pdf")').click()
    p.wait_for_selector('.ac129 .pages133 textarea', timeout=20000 * f)
    p.wait_for_selector('.ac129 .pages133 img', timeout=20000 * f)
    p.wait_for_timeout(500)
    verifier(p.locator('.ac129 .pages133 img').evaluate('i => i.naturalWidth > 300'), 'P133f : page d’origine non affichée')
    p.locator('.ac129 button:has-text("Relire la page")').click()
    p.wait_for_selector('.ac129 >> text=Nouvelle lecture proposée, non enregistrée.', timeout=60000 * f)
    zone = p.locator('.ac129 .pages133 textarea')
    verifier('12 480' in zone.input_value(), 'P133f : la relecture n’a pas retrouvé le montant')
    s.capture(Path(banc.sortie) / 'P133f-relecture.png')
    zone.fill(zone.input_value() + '\nMention manuscrite : bon pour accord.')
    p.locator('.ac129 button:has-text("Enregistrer la correction")').click()
    p.wait_for_selector('.ac129 >> text=Correction enregistrée.', timeout=20000 * f)
    s.aller('/modele-cabinet?vue=pieces131')
    p.locator('.ac129 select[name=affaire]').select_option('DOS-001')
    p.locator('.ac129 input[name=question]').fill('mention manuscrite bon pour accord')
    p.locator('.ac129 button:has-text("Rechercher les passages")').click()
    p.wait_for_selector('.ac129 article:has-text("bon pour accord")', timeout=20000 * f)
    p.locator('.ac129 article:has-text("bon pour accord") a:has-text("Comparer avec l’original")').first.click()
    p.wait_for_selector('.ac129 button:has-text("Annuler cette correction")', timeout=20000 * f)
    s.capture(Path(banc.sortie) / 'P133f-corrigee.png')
    _sombre(banc, s, 'P133f-sombre.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P133f : défilement horizontal (380 px)')
    s.capture(Path(banc.sortie) / 'P133f-380.png')
    p.locator('.ac129 button:has-text("Annuler cette correction")').click()
    p.wait_for_selector('.ac129 >> text=Correction annulée.', timeout=20000 * f)
    s.propre('vérifier la lecture')
    verifier(banc.modele.nombre() == 0, 'P133f : le modèle a été appelé')


def p133e_agenda(banc, s):
    """5.6.133 (lot AGD) : une règle passe de 7 à 9 jours ; l'échéance reliée va du 10 au 12 d'un clic, puis revient ; 380 px, sombre."""
    import sqlite3
    from parcours_delai import facteur
    f = facteur()
    p = s.page
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/agenda')                                     # l'agenda crée ses tables
    base = sqlite3.connect(Path(banc.config['state_dir']) / 'desk.sqlite3', timeout=20)
    try:
        for ident, titre, jour in (('p133e1', 'Déclaration d’appel fictive', '10'), ('p133e2', 'Préparer l’appel fictif', '08')):
            base.execute("INSERT OR REPLACE INTO agenda5634(id,uid,kind,title,starts,ends,matter,created,updated) VALUES(?,?,'echeance',?,?,?,'DOS-001','2026-01-01','2026-01-01')",
                         (ident, ident + '@agenda.test', titre, '2028-10-%sT07:30:00+00:00' % jour, '2028-10-%sT08:00:00+00:00' % jour))
        base.commit()

        def jour(ident):
            return base.execute('SELECT starts FROM agenda5634 WHERE id=?', (ident,)).fetchone()[0][:10]

        def bouton(nom):
            p.locator('.ac129 button:has-text("%s")' % nom).first.click()
            p.wait_for_load_state('load', timeout=30000 * f)
        s.aller('/modele-cabinet?vue=cabinet132&section=pays')
        p.locator('.ac129 select[name=fiche]').select_option('FI/intention')
        bouton('Lire la règle')
        p.locator('.ac129 input[name=origine]').fill('2028-10-03')
        bouton('Calculer une date indicative')
        p.locator('.ac129 summary:has-text("Garder ce calcul")').click()
        p.locator('.ac129 select[name=affaire]').select_option('DOS-001')
        bouton('Garder ce calcul')
        p.locator('.ac129 summary:has-text("Calculs gardés")').click()
        p.locator('.ac129 summary:has-text("Relier à mon agenda")').first.click()
        p.locator('.ac129 select[name=evenement]').first.select_option('p133e1')
        p.locator('.ac129 form:has(select[name=evenement]) button').first.click()
        p.wait_for_selector('.ac129 :text("Calcul relié à l’événement")', timeout=20000 * f)
        details = p.locator('.ac129 details:has(input[name=nombre])')
        details.locator('summary').first.click()
        details.locator('input[name=nombre]').fill('9')
        details.locator('button:has-text("Enregistrer")').first.click()
        p.wait_for_selector('.ac129 button:has-text("Mettre à jour cet événement")', timeout=20000 * f)
        verifier(jour('p133e1') == '2028-10-10', 'P133e : événement déplacé sans geste')
        s.capture(Path(banc.sortie) / 'P133e-choix.png')
        _sombre(banc, s, 'P133e-sombre.png')
        p.set_viewport_size({'width': 380, 'height': 820})
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT), 'P133e : défilement horizontal (380 px)')
        s.capture(Path(banc.sortie) / 'P133e-380.png')
        bouton('Mettre à jour cet événement')
        p.wait_for_selector('.ac129 :text("Événement mis à jour")', timeout=20000 * f)
        verifier((jour('p133e1'), jour('p133e2')) == ('2028-10-12', '2028-10-08'), 'P133e : dates inattendues après la mise à jour')
        p.locator('.ac129 summary:has-text("Décisions prises")').click()
        bouton('Annuler la mise à jour')
        p.wait_for_selector('.ac129 :text("Décision annulée")', timeout=20000 * f)
        verifier(jour('p133e1') == '2028-10-10', 'P133e : annulation sans effet')
    finally:
        base.close()
    s.propre('corriger l’agenda')


def p130n_seances(banc, s):
    """Haiku et Hector AI (lot NS) : service SIMULÉ en local (``tests/faux_ia_juridique56130.py``), jamais un vrai site ; navigateur supervisé
    lancé sans fenêtre, comme pour P113o."""
    import os
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tests'))
    from faux_ia_juridique56130 import FauxService
    from agent import integrations56129 as IG, membres5650, navigateur5673 as nv, seances56130 as S
    service = FauxService(connecte=False)
    anciens = {k: os.environ.get(k) for k in (S.ESSAI_ENV, 'AXIORHUB_NAVIGATEUR_ESSAI')}
    os.environ[S.ESSAI_ENV], os.environ['AXIORHUB_NAVIGATEUR_ESSAI'] = service.url, '1'
    disponible, nv._MANAGER = nv.available, None
    nv.available = lambda auth=None: True          # le banc joue le poste de l'avocat
    try:
        _p130n(banc, s, service, IG, membres5650)
    finally:
        if nv._MANAGER is not None:
            nv._MANAGER.close_browser()
        nv._MANAGER, nv.available = None, disponible
        membres5650.set_reserve(banc.config['state_dir'], 'DOS-002', [])
        for k, v in anciens.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        service.arreter()


def _p130n(banc, s, service, IG, membres5650):
    from parcours_delai import facteur
    f = facteur()
    p = s.page

    def demandes():
        with banc.desk() as d:
            return [dict(r) for r in d.db.execute('SELECT * FROM seances56130_demandes ORDER BY id')]

    def preparer(question):
        p.locator('#seances56130 select[name=dossier]').first.select_option('DOS-001')
        p.fill('#seances56130 textarea[name=question]', question)
        p.click('#seances56130 button:has-text("Préparer")')
        p.wait_for_selector('.se130-demande[data-etat=a_autoriser] .se130-texte', timeout=20000 * f)

    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/navigateur')
    verifier(p.locator('#seances56130').count() == 0, 'P130n : carte affichée sans service activé')
    with banc.desk() as d:
        IG.accepter(d, 'cabinet', 'administrateur', 'haiku', IG.empreinte_conditions('haiku'), True)
    membres5650.set_reserve(banc.config['state_dir'], 'DOS-002', ['cabinet'])
    s.aller('/navigateur')
    options = p.eval_on_selector_all('#seances56130 select[name=dossier] option', 'os => os.map(o => o.value)')
    verifier('DOS-001' in options and 'DOS-002' not in options, 'P130n : dossiers proposés : %s' % options)
    verifier(p.locator('#seances56130 select[name=service] option').count() == 1, 'P130n : service non activé proposé')

    preparer('Question refusée ?')
    p.click('.se130-demande[data-etat=a_autoriser] button:has-text("Refuser")')
    p.wait_for_selector('.se130-demande[data-etat=refusee]', state='attached', timeout=20000 * f)
    preparer('Quel est le délai fictif pour DURAND ?')
    texte = p.inner_text('.se130-demande[data-etat=a_autoriser] .se130-texte')
    verifier('délai fictif' in texte and 'DURAND' not in texte, 'P130n : nom du dossier non remplacé : %r' % texte)
    s.capture(Path(banc.sortie) / 'P130n-autoriser.png')
    verifier(not service.envois, 'P130n : une demande est partie sans accord')

    p.click('.se130-demande[data-etat=a_autoriser] button:has-text("Autoriser cet envoi")')
    reprendre = '#n5673 button:has-text("Reprendre"):not([disabled])'
    p.wait_for_selector('#n5673 :text("Ouvrez une nouvelle conversation")', timeout=60000 * f)
    s.capture(Path(banc.sortie) / 'P130n-main.png')
    p.click(reprendre)                                                     # l'avocat a oublié de se connecter : la main lui est rendue
    p.wait_for_selector('#n5673 :text("Connectez-vous à Haiku")', timeout=30000 * f)
    verifier(not service.envois, 'P130n : demande écrite sur la page de connexion')
    service.connecte = True                                                # l'avocat se connecte dans la fenêtre du navigateur
    from agent import navigateur5673 as nv
    nv.Tab(nv._MANAGER.browser.cdp).navigate(service.url)
    p.wait_for_timeout(1000)
    p.click(reprendre)
    p.wait_for_selector('.se130-demande[data-etat=a_relire] textarea', timeout=90000 * f)
    verifier(service.envois == [texte], 'P130n : envoi différent du texte montré, ou répété : %r' % service.envois)
    reponse = p.input_value('.se130-demande[data-etat=a_relire] textarea')
    verifier(reponse.strip() == 'Le délai fictif est de cinq ans.\nSource fictive à vérifier.', 'P130n : réponse relevée : %r' % reponse)
    s.capture(Path(banc.sortie) / 'P130n-relire.png')
    _sombre(banc, s, 'P130n-sombre.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P130n : défilement horizontal (380 px)')
    p.locator('#seances56130').scroll_into_view_if_needed()
    s.capture(Path(banc.sortie) / 'P130n-380.png')
    p.fill('.se130-demande[data-etat=a_relire] textarea', reponse + '\nRelu.')
    p.click('.se130-demande[data-etat=a_relire] button:has-text("Ranger dans le dossier")')
    p.wait_for_selector('.se130-demande[data-etat=rangee]', state='attached', timeout=20000 * f)
    verifier([x['etat'] for x in demandes()] == ['refusee', 'rangee'], 'P130n : états : %s' % [x['etat'] for x in demandes()])
    with banc.desk() as d:
        notes = [dict(r) for r in d.db.execute("SELECT * FROM notes56113 WHERE dossier='DOS-001'")]
    verifier(any('Haiku' in str(n) and 'Relu.' in str(n) for n in notes), 'P130n : note du dossier absente')
    s.propre('Haiku et Hector AI')


def _ia_travail(corps):
    """IA simulée du travail complet : analyse, relevé, rédaction, contrôle, retouche."""
    texte = str(corps['messages'][-1]['content'])
    champs = ((corps.get('format') or {}).get('properties') or {}) if isinstance(corps.get('format'), dict) else {}
    if 'retouches' in champs:
        return json.dumps({'retouches': []})
    if 'calculs' in champs:
        return json.dumps({'calculs': [{'libelle': 'Fin du préavis', 'sorte': 'date', 'depart': '2026-03-03', 'arrivee': '', 'duree': 6, 'unite': 'mois', 'sens': 'apres', 'operation': ''}],
                           'exigences': [{'point': 'Fin du préavis : 3 septembre 2026', 'appui': 'article 9'}]})
    if 'points' in champs:
        return json.dumps({'points': [{'numero': 1, 'etat': 'present', 'correction': ''}]})
    if 'answer' in champs:
        return json.dumps({'answer': 'Réponse habituelle fictive.', 'source_ids': [], 'limits': [], 'proposed_actions': []})
    if champs:
        return json.dumps({k: [] for k in champs})
    if 'Ne rédige pas encore' in texte:
        return 'Analyse fictive.'
    return '## Mise en demeure\n\nLe congé du 3 mars 2026 prend fin le 3 septembre 2026. Il reste dû 1 300 € par [nom à compléter].'


def p133t_travail(banc, s):
    """5.6.133 (lot HV) : « Rédige la mise en demeure » dans la discussion d'un dossier → annonce, travail de fond, réponse avec calculs du
    programme et points à vérifier, Word rangé ; « réponse rapide » : réponse habituelle."""
    import io
    import zipfile
    from parcours_p109h import semer_fil
    from parcours_delai import facteur
    from agent.index import DocumentIndex
    p = s.page
    bail = ('Bail commercial fictif des locaux de Villeneuve. Article 9 : le locataire peut donner congé avec un préavis de six mois. '
            'Le congé a été reçu le 3 mars 2026. Le loyer mensuel est de 1 250 euros.')
    with banc.desk() as d:
        idx = DocumentIndex(d.c['state_dir'])
        chemin = '/Dossiers/DOS-001/Bail fictif.txt'
        idx.put_source('DOS-001', chemin, bail, 'e133', '2026-09-02')
        idx.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', ('DOS-001', chemin, 'e133', '2026-09-02', bail, ''))
        idx.db.commit()
        idx.db.close()
    banc.modele.reponse = _ia_travail

    def dire(texte):
        s.aller('/assistant?vue=historique&thread=' + fil)
        p.fill('#h109-question', texte)
        with p.expect_navigation(timeout=20000 * facteur()):
            p.click('.h109-composeur button:has-text("Continuer cette discussion")')
        banc.travailler()
        s.aller('/assistant?vue=historique&thread=' + fil)
        return p.inner_text('[data-h109-detail]').replace('\u00a0', ' ').replace('\u202f', ' ')
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    fil = semer_fil(banc, 'cabinet')
    with banc.desk() as d:
        from agent.workspace import chat_scope
        d.db.execute('UPDATE assistant_threads SET scope=? WHERE id=?', (chat_scope(d.c, {'matter': 'DOS-001', 'key': ''})[0], fil))
        d.db.commit()
    corps = dire('Réponse rapide : rédige deux lignes sur le congé du locataire.')
    verifier('Réponse habituelle fictive' in corps and 'Je prépare ce travail' not in corps, 'P133t : réponse rapide : %s' % corps[-500:])
    corps = dire('Rédige la mise en demeure à envoyer au locataire')
    absents = [x for x in ('Je prépare ce travail', 'Le congé du 3 mars 2026 prend fin le 3 septembre 2026', 'Calculs faits par AxiorHub', '+ 6 mois = 3 septembre 2026 (jeudi)',
                           'Montant « 1 300 € » : introuvable', 'Bail fictif.txt', 'Document Word à relire') if x not in corps]
    verifier(not absents, 'P133t : absents : %s ; %s' % (absents, corps[-1500:]))
    verifier('## ' not in corps and p.locator('.h109-riche h5:has-text("Mise en demeure")').count() == 1, 'P133t : marques brutes dans la réponse')
    lien = p.locator('.h109-riche a:has-text("Mise en demeure (projet).docx")')
    with p.expect_download(timeout=20000 * facteur()) as recu:
        lien.click()
    verifier(recu.value.suggested_filename.endswith('.docx'), 'P133t : document non ouvert : %s' % recu.value.suggested_filename)
    words = [x for x in banc.cloud.rglob('*(projet).docx')]
    verifier(len(words) == 1, 'P133t : documents Word : %s' % words)
    with zipfile.ZipFile(io.BytesIO(words[0].read_bytes())) as z:
        xml = z.read('word/document.xml').decode()
    verifier('3 septembre 2026' in xml and 'introuvable' not in xml, 'P133t : contenu du Word')
    s.capture(Path(banc.sortie) / 'P133t-discussion.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P133t : défilement horizontal (380 px)')
    s.capture(Path(banc.sortie) / 'P133t-380.png')
    s.propre('Travail complet')


PARCOURS = (('P130a', 'Paramètres › Mon IA entraînée sur mes données : cinq étapes, dossier relu, entraînement, mise en service (1 280 et 380 px)',
             p130a_atelier),
            ('P131a', 'Mon IA › Vérifier dans les pièces : extraits exacts, montants divergents, abstention ; Pénal sensible (1 280 et 380 px)', p131a_pieces),
            ('P133d', 'Vérifier dans les pièces › Voir les changements : écart de montant d’abord, déplacement ensuite (1 280 et 380 px, sombre)', p133d_changements),
            ('P133e', 'Mon cabinet › Délais : une règle change, l’échéance reliée suit d’un clic, puis revient (1 280 et 380 px, sombre)', p133e_agenda),
            ('P133f', 'Mon IA › Vérifier la lecture : page à l’envers relue, corrigée, retrouvée par la recherche, puis annulée (1 280 et 380 px, sombre)', p133f_lecture),
            ('P133n', 'Discussion › « connecte-toi à Ordalie et rédige un contrat » (site simulé) : réponse à l’écran, Word rangé ; refus respecté', p133n_navigation),
            ('P133t', 'Discussion › « Rédige la mise en demeure » : travail de fond, calculs du programme, points à vérifier, Word rangé ; réponse rapide', p133t_travail),
            ('P130n', 'Navigateur supervisé › Haiku (site simulé) : texte montré, refus, accord, connexion par l’avocat, un seul envoi, réponse relue puis rangée',
             p130n_seances))
