"""5.6.121 (lots MP et PS) : parcours P121m et P121p du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun
service réel ; le faux fournisseur externe de P121p écoute sur 127.0.0.1).

P121m — page « Masquer une pièce » (Toutes les fonctions › IA et confiance), en administrateur :
1. listes du cabinet : dictionnaire (« KERVILAC ; Société ») et exception (« Valbrune ») enregistrés ;
2. Word fictif déposé, dossier DOS-001 choisi, « Analyser la pièce » : relecture élément par élément, aperçu surligné, avertissement
   « Relisez la copie… » ; un élément refusé (« MARTIN »), un élément ajouté à la main (« Lilas », adresse) ;
3. « Produire la copie masquée » : la copie téléchargée ne contient plus les éléments acceptés, garde l'élément refusé et l'exception ;
   la table de correspondance est rangée au dossier (chiffrée) ; le relevé « ce qui part » a une ligne « pièce masquée sur le poste »
   sans valeur réelle ;
4. onglet « Remettre les noms dans un Word » : table du dossier choisie, copie redéposée → document identique à l'original ;
5. 390 px : la page tient sans défilement horizontal ; aucune erreur JavaScript, aucune requête hors du banc.

P121p — blocage d'une pièce et export du relevé, en administrateur :
1. un appel à une IA externe (faux fournisseur local, type OpenAI) qui contient le contenu brut d'un PDF est refusé AVANT l'envoi
   (« piece_brute_refusee ») : le faux fournisseur ne reçoit rien ;
2. une demande avec le texte d'une pièce Word (préparée) et une archive (bloquée avec son motif) part masquée : le relevé liste les deux
   pièces et leur traitement ;
3. page « Envois vers l'extérieur » : section « Relevé « ce qui part » », pièce « Bloquée » affichée ; filtre par dossier ; export CSV et
   PDF téléchargés : ni nom réel ni courriel ; empreinte de l'export ;
4. 390 px ; aucune erreur JavaScript, aucune requête hors du banc.
"""
import base64
import csv
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
import threading
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _fixtures():
    sys.path.insert(0, str(ROOT / 'tests'))
    import fixtures_masquer56121 as FX
    return FX


def _delai(ms):
    try:
        from parcours_delai import facteur
        return int(ms * facteur())
    except Exception:   # noqa: BLE001
        return ms


def _telecharger(p, clic):
    with p.expect_download(timeout=_delai(30000)) as tele:
        clic()
    chemin = tele.value.path()
    return tele.value.suggested_filename, Path(chemin).read_bytes()


# ================================================================================================ P121m
def p121m_masquer_piece(banc, s):
    nav = _nav()
    p = s.page
    sortie = Path(banc.sortie)
    FX = _fixtures()
    original = FX.docx_fictif()
    s.connecter()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.aller('/masquer-piece')
    p.wait_for_selector('[data-mp121-pret]', timeout=_delai(15000))
    racine = p.locator('[data-mp121]')
    verifier('rien n’est envoyé ailleurs' in racine.locator('.mp121-local').inner_text(), 'mention « rien n’est envoyé ailleurs » absente')
    # ------------------------------------------------------------------ 1. listes du cabinet
    listes = racine.locator('[data-mp121-listes]')
    listes.locator('summary').click()
    listes.locator('textarea[name=dictionnaire]').fill('KERVILAC ; Société')
    listes.locator('textarea[name=exceptions]').fill('Valbrune')
    with p.expect_response(lambda r: 'm56121/masquer/listes' in r.url and r.request.method == 'POST', timeout=_delai(15000)) as rep:
        listes.locator('button[type=submit]').click()
    verifier(rep.value.ok, 'listes du cabinet refusées (HTTP %d)' % rep.value.status)
    with banc.desk() as d:
        from agent import masquer56121 as M
        l = M.listes(d)
        verifier(l['dictionnaire'] == [{'texte': 'KERVILAC', 'categorie': 'SOCIETE'}] and l['exceptions'] == ['Valbrune'], 'listes : %r' % l)
    s.propre('P121m : listes du cabinet')
    # ------------------------------------------------------------------ 2. analyser et relire
    racine.locator('[data-mp121-fichier]').set_input_files([{'name': 'conclusions-DOS-001.docx', 'buffer': original,
                                                             'mimeType': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}])
    racine.locator('[data-mp121-dossier]').select_option('DOS-001')
    racine.locator('[data-mp121-analyser]').click()
    p.wait_for_selector('[data-mp121-relecture] tr[data-mp121-element]', timeout=_delai(30000))
    relecture = racine.locator('[data-mp121-relecture]')
    valeurs = [x.strip() for x in relecture.locator('.mp121-valeur').all_inner_texts()]
    for attendu in ('DURAND', 'KERVILAC', '@example.test'):   # le nom connu du cabinet (client de DOS-001) est proposé seul ou dans sa forme complète
        verifier(any(attendu in v for v in valeurs), '« %s » absent de la relecture : %r' % (attendu, valeurs))
    verifier(not any('Valbrune' in v for v in valeurs), 'l’exception « Valbrune » est proposée au masquage')
    verifier(relecture.locator('[data-mp121-apercu] mark').count() >= 3, 'aperçu sans surlignage')
    verifier('Relisez la copie masquée avant de la transmettre' in relecture.locator('.mp121-avertissement').first.inner_text(), 'avertissement absent')
    ligne_martin = relecture.locator('tr[data-mp121-element]', has=p.locator('td.mp121-valeur').filter(has_text=re.compile(r'^MARTIN$')))
    verifier(ligne_martin.count() >= 1, '« MARTIN » absent de la relecture')
    ligne_martin.first.locator('[data-mp121-accepter]').uncheck()
    relecture.locator('[data-mp121-ajout-texte]').fill('Lilas')
    relecture.locator('[data-mp121-ajout-categorie]').select_option('ADRESSE')
    relecture.locator('[data-mp121-ajouter]').click()
    verifier(relecture.locator('td.mp121-valeur').filter(has_text=re.compile(r'^Lilas$')).count() == 1, 'élément ajouté à la main absent')
    relecture.scroll_into_view_if_needed()
    p.screenshot(path=str(sortie / 'P121m-relecture-1920.png'), full_page=False)
    s.propre('P121m : relecture')
    # ------------------------------------------------------------------ 3. copie masquée
    relecture.locator('[data-mp121-produire]').click()
    p.wait_for_selector('[data-mp121-telecharger]', timeout=_delai(30000))
    nom, copie = _telecharger(p, lambda: relecture.locator('[data-mp121-telecharger]').click())
    verifier(nom.endswith('(copie masquée).docx'), 'nom de la copie : %s' % nom)
    texte = '\n'.join(FX.texte_docx(copie))
    for valeur in ('DURAND', 'KERVILAC', 'Lilas', 'paul.durand'):
        verifier(valeur not in texte, '« %s » subsiste dans la copie masquée' % valeur)
    verifier('MARTIN' in texte and 'Valbrune' in texte, 'élément refusé ou exception masqué à tort : %r' % texte[:300])
    verifier(FX.formats_docx(copie) == FX.formats_docx(original), 'mise en forme du Word modifiée')
    verifier(relecture.locator('[data-mp121-table]').count() == 1, 'lien d’export de la table absent')
    with banc.desk() as d:
        ligne = d.db.execute("SELECT matter, chiffre FROM masquer56121_tables ORDER BY cree DESC LIMIT 1").fetchone()
        verifier(ligne and ligne['matter'] == 'DOS-001' and 'DURAND' not in ligne['chiffre'], 'table non rangée au dossier ou non chiffrée')
        from agent import releve56121 as RL
        r = RL.liste(d, {'dossier': 'DOS-001', 'nature': 'masquage_local'})['releves']
        verifier(r and r[0]['categories'].get('PERSONNE', 0) >= 1, 'relevé du masquage local absent : %r' % r[:1])
        verifier('DURAND' not in json.dumps(RL.detail(d, r[0]['id'])), 'une valeur réelle figure au relevé')
    s.propre('P121m : copie masquée')
    # ------------------------------------------------------------------ 4. remettre les noms
    racine.locator('[data-mp121-onglet="remettre"]').click()
    remise = racine.locator('[data-mp121-remise]')
    remise.locator('[data-mp121-remise-dossier]').select_option('DOS-001')
    p.wait_for_function("() => { const s = document.querySelector('[data-mp121-remise-table]'); return s && s.value; }", timeout=_delai(15000))
    remise.locator('[data-mp121-remise-fichier]').set_input_files([{'name': nom, 'buffer': copie,
                                                                   'mimeType': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}])
    remise.locator('[data-mp121-remettre]').click()
    p.wait_for_selector('[data-mp121-remise-telecharger]', timeout=_delai(30000))
    verifier(racine.locator('[data-mp121-remise-alerte]').count() == 0, 'marqueurs signalés à tort')
    nom2, remis = _telecharger(p, lambda: racine.locator('[data-mp121-remise-telecharger]').click())
    verifier(nom2.endswith('(noms remis).docx'), 'nom du document : %s' % nom2)
    verifier(FX.texte_docx(remis) == FX.texte_docx(original), 'aller-retour : document différent de l’original')
    racine.scroll_into_view_if_needed()
    p.screenshot(path=str(sortie / 'P121m-remise-1920.png'), full_page=False)
    s.propre('P121m : remise des noms')
    # ------------------------------------------------------------------ 5. 390 px
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/masquer-piece')
    p.wait_for_selector('[data-mp121-pret]', timeout=_delai(15000))
    verifier(p.evaluate(SANS_DEFILEMENT), 'page « Masquer une pièce » : défilement horizontal à 390 px')
    p.screenshot(path=str(sortie / 'P121m-390.png'), full_page=True)
    s.propre('P121m : 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})
    _ = nav


# ================================================================================================ P121p
class _Fournisseur(BaseHTTPRequestHandler):
    corps = []

    def log_message(self, *a):
        pass

    def _json(self, data):
        brut = json.dumps(data).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(brut)))
        self.end_headers()
        self.wfile.write(brut)

    def do_GET(self):
        self._json({'data': [{'id': 'modele-fictif'}]})

    def do_POST(self):
        _Fournisseur.corps.append(self.rfile.read(int(self.headers.get('Content-Length') or 0)))
        self._json({'choices': [{'message': {'content': 'Synthèse pour [PERSONNE_1].'}, 'finish_reason': 'stop'}],
                    'usage': {'prompt_tokens': 10, 'completion_tokens': 5}})


def _modele(d, url):
    from unittest.mock import patch
    from agent import ia540
    from agent.model import Model, routed_config
    secret = Path(d.c['state_dir']) / 'p121p.secret'
    secret.write_text('cle-fictive-banc\n')
    secret.chmod(0o600)
    d.c.setdefault('ai_providers', {})['openai'] = {'id': 'openai', 'type': 'openai', 'url': url, 'model': 'modele-fictif', 'enabled': True,
                                                  'external_data_allowed': True, 'secret_file': str(secret), 'state_dir': d.c['state_dir'],
                                                  'monthly_budget_usd': 10, 'per_request_budget_usd': 1, 'input_usd_per_million': 1,
                                                  'output_usd_per_million': 1}
    with patch('agent.ia540.Model', create=True):
        ia540.apply_mixed(d, 'openai', 'modele-fictif', 'banc-local', test=False)
    sys.path.insert(0, str(ROOT / 'tests'))
    from support567 import PURPOSES
    d.c['hybrid_routing'] = {'mode': 'manual', 'external_client_data_approved': True, 'allowed_purposes': list(PURPOSES)}
    cfg = routed_config(d.c, 'mail_drafting')
    cfg.update(url=url, model='modele-fictif', sans_liste5682=True)
    return Model(cfg)


def p121p_blocage_et_releve(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    FX = _fixtures()
    serveur = ThreadingHTTPServer(('127.0.0.1', 0), _Fournisseur)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:%d/v1' % serveur.server_address[1]
    _Fournisseur.corps = []
    try:
        from agent import membres5650, pieces56121 as PC
        from agent.common import Stop
        membres5650.set_author(banc.ident)
        # ------------------------------------------------------------------ 1. pièce brute refusée avant l'envoi
        with banc.desk() as d:
            m = _modele(d, url)
            brut = base64.b64encode(FX.pdf_texte_fictif()).decode()
            try:
                m.complete([{'role': 'user', 'content': 'Résume la pièce du dossier DOS-001 : ' + brut}])
                verifier(False, 'la pièce brute est partie')
            except Stop as ex:
                verifier(str(ex) == 'piece_brute_refusee', 'refus attendu « piece_brute_refusee », obtenu « %s »' % ex)
            verifier(_Fournisseur.corps == [], 'le faux fournisseur a reçu une demande malgré le refus')
            # -------------------------------------------------------------- 2. texte préparé + archive bloquée
            # 5.6.122 (lot IE) : la copie du texte transmis dans le relevé est désactivée par défaut ; activée ici pour vérifier le masquage
            from agent import confidentialite56122 as CF
            regl = CF.reglages(d)
            regl.update(releve_texte=True, releve_jours=30)
            d.setting(CF.REGLAGE, regl)
            PC.oublier()
            entree, texte = PC.preparer(FX.docx_fictif(), 'conclusions-DOS-001.docx', d.c)
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, 'w') as z:
                z.writestr('note.txt', 'Paul DURAND')
            bloquee, _ = PC.preparer(archive.getvalue(), 'annexes-DOS-001.zip', d.c)
            with PC.joindre([bloquee]):
                reponse = _modele(d, url).complete([{'role': 'user', 'content': 'Résume cette pièce du dossier DOS-001 :\n' + texte}])
            verifier('Paul DURAND' in reponse, 'réponse non rétablie : %r' % reponse[:200])
            verifier(len(_Fournisseur.corps) == 1 and b'DURAND' not in _Fournisseur.corps[0], 'demande non masquée ou absente')
            from agent import releve56121 as RL
            r = RL.liste(d, {'nature': 'envoi'})['releves'][0]
            verifier(sorted((x['nom'], x['etat']) for x in r['pieces']) == [('annexes-DOS-001.zip', 'bloquee'), ('conclusions-DOS-001.docx', 'admise')],
                     'pièces du relevé : %r' % r['pieces'])
            verifier(r['etat'] == 'emis' and r['conforme'], 'relevé : état %s, empreinte conforme %s' % (r['etat'], r['conforme']))
            dossiers = r['dossiers']
    finally:
        membres5650.clear()
        serveur.shutdown()
        serveur.server_close()
    # ------------------------------------------------------------------ 3. page « Envois vers l'extérieur » : relevé, exports
    s.connecter()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.aller('/envois-externes#r121-releve')
    section = p.locator('#r121-releve')
    verifier(section.count() == 1, 'section « Relevé « ce qui part » » absente')
    verifier('Bloquée' in section.inner_text() and 'annexes-DOS-001.zip' in section.inner_text(), 'pièce bloquée non affichée au relevé')
    verifier('DURAND' not in section.inner_text(), 'une valeur réelle est affichée au relevé')
    if dossiers:
        section.locator('input[name=dossier]').fill(dossiers[0])
        with p.expect_navigation(timeout=_delai(30000)):
            section.locator('form[data-r121-filtre] button[type=submit]').click()
        _nav().attendre_calme(p)
        section = p.locator('#r121-releve')
        verifier(int(section.get_attribute('data-r121-total') or 0) >= 1, 'filtre par dossier : aucun relevé')
    nom, octets = _telecharger(p, lambda: section.locator('[data-r121-csv]').click())
    texte = octets.decode('utf-8-sig')
    lignes = list(csv.reader(io.StringIO(texte), delimiter=';'))
    verifier(nom == 'releve-ce-qui-part.csv' and len(lignes) >= 2, 'export CSV : %s, %d lignes' % (nom, len(lignes)))
    verifier('DURAND' not in texte and 'paul.durand@example.test' not in texte, 'valeur réelle dans l’export CSV')
    verifier('Bloquée' in texte and '[PERSONNE_' in texte, 'export CSV sans pièce bloquée ni texte masqué')
    nom, pdf = _telecharger(p, lambda: section.locator('[data-r121-pdf]').click())
    verifier(nom == 'releve-ce-qui-part.pdf' and pdf.startswith(b'%PDF-'), 'export PDF : %s' % nom)
    from agent import masquer56121 as M
    texte_pdf = M.pdf_texte_brut(pdf)
    verifier('Empreinte du relevé' in texte_pdf and 'DURAND' not in texte_pdf, 'export PDF sans empreinte ou avec une valeur réelle')
    with banc.desk() as d:
        journal = [json.loads(r['data']) for r in d.db.execute("SELECT data FROM audit WHERE action='releve56121_export' ORDER BY id")]
        verifier({j.get('format') for j in journal} >= {'csv', 'pdf'} and all(len(j.get('empreinte', '')) == 64 for j in journal),
                 'exports non journalisés avec leur empreinte')
    section.scroll_into_view_if_needed()
    section.screenshot(path=str(sortie / 'P121p-releve-1920.png'))
    s.propre('P121p : relevé et exports')
    # ------------------------------------------------------------------ 4. 390 px
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/envois-externes#r121-releve')
    verifier(p.evaluate(SANS_DEFILEMENT), 'page « Envois vers l’extérieur » : défilement horizontal à 390 px')
    s.propre('P121p : 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P121m', 'Masquer une pièce : listes du cabinet, Word fictif analysé, relecture (refus, ajout à la main, aperçu surligné, avertissement), '
             'copie masquée sans les éléments acceptés (mise en forme gardée), table chiffrée rangée au dossier, relevé local sans valeur, '
             'remise des noms identique à l’original ; 1920 et 390 px', p121m_masquer_piece),
            ('P121p', 'Pièce brute refusée avant une IA externe (faux fournisseur local), pièce préparée masquée et archive bloquée avec son motif, '
             'relevé « ce qui part » affiché, filtré par dossier, exporté en CSV et en PDF sans valeur réelle, exports journalisés avec empreinte ; '
             '1920 et 390 px', p121p_blocage_et_releve))
