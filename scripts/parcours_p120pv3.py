"""5.6.120 (lots PV3 et PV6) : parcours P120pv3 du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Paramètres › Confort et maintenance › « Méthodes du cabinet » (section existante des Paramètres, aucune nouvelle entrée de menu) :
1. **Exporter mes méthodes** : le fichier se télécharge (format ``axiorhub-methodes-1``, manifeste à empreintes, positions, consignes, barème ;
   aucun nom de client, aucun dossier) ;
2. le barème du cabinet change ensuite ; **Importer des méthodes (aperçu)** avec le fichier exporté : l'aperçu montre le barème « Différent »
   (décision par défaut : garder la version de cette installation), le reste « Identique » ; « Remplacer » choisi pour le barème, appliqué :
   l'ancien taux revient, l'ancienne valeur est gardée au journal ;
3. **Exporter un parcours** (« Travail : rupture et prud’hommes », signé) puis **Importer un paquet (quarantaine)** : paquet en quarantaine
   (signature vérifiée, statut « Expérimental »), absent de Produire ; relecture refusée sans la case « J’ai relu… », puis relu et activé ;
   la copie expérimentale apparaît dans Produire › Missions guidées ;
4. un paquet piégé (action inconnue) est refusé avec un message lisible, rien n'est mis en quarantaine ;
5. 390 px : section lisible sans défilement horizontal.
Toute requête du navigateur vers un hôte autre que la machine locale fait échouer le parcours.
Captures : P120pv3-parametres-1920.png, P120pv3-apercu-1920.png, P120pv3-paquet-1920.png, P120pv3-produire-1920.png, P120pv3-390.png.
"""
import copy
import hashlib
import io
import json
from pathlib import Path
from urllib.parse import urlparse
import zipfile

import parcours_p109h as H

LOCAUX = ('127.0.0.1', 'localhost', '::1', '[::1]')
SECTION = '#methodes120'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _texte(p, sel):
    return p.evaluate('(s) => (document.querySelector(s) || {}).innerText || ""', sel)


def _ouvrir(s, p, delai):
    s.aller('/parametres?rubrique=poste' + SECTION)
    p.wait_for_selector(SECTION, state='attached', timeout=delai)
    p.evaluate('(s) => { const z = document.querySelector(s); const d = z && z.closest("details"); if (d) { d.open = true; } z && z.scrollIntoView(); }', SECTION)
    p.wait_for_selector(SECTION + ' [data-m120pv-exporter="methodes"]', state='visible', timeout=delai)


def _recharge(p, action, delai):
    """Geste qui recharge la page (le script le fait 400 ms après la réponse) : attente de la nouvelle page."""
    with p.expect_navigation(timeout=delai):
        action()
    p.wait_for_selector(SECTION, state='attached', timeout=delai)
    p.wait_for_timeout(300)


def _paquet_piege():
    from agent import modeles_mission56120 as MM, methodes56120 as P
    d = copy.deepcopy(MM.MODELES['travail_prudhommes'])
    d.update(id='piege_kervilac', libelle='Paquet piégé KERVILAC')
    d['etapes'][0]['action'] = 'courriel.envoyer'
    meta = {'format': P.FORMAT_PARCOURS, 'schema': 1, 'id': 'piege_kervilac', 'version': 1, 'titre': 'Paquet piégé', 'licence': 'CC0-1.0',
            'auteur': {'nom': 'ZORVAL'}, 'date_relecture': '2026-12-01', 'conditions_utilisation': 'Essai.', 'modeles': ['modeles/piege_kervilac.json']}
    buf, entrees = io.BytesIO(), []
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for nom, valeur in (('PARCOURS.json', meta), ('modeles/piege_kervilac.json', d)):
            raw = json.dumps(valeur, ensure_ascii=False).encode('utf-8')
            z.writestr(nom, raw)
            entrees.append({'chemin': nom, 'taille': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
        z.writestr('MANIFEST.json', json.dumps({'format': P.FORMAT_PARCOURS, 'schema': 1, 'cree': '2026-12-09', 'version': 'banc', 'fichiers': entrees}))
    return buf.getvalue()


def p120pv3_methodes(banc, s):
    from agent import honoraires5653 as HO, learning410 as L, playbook5689 as PB
    p = s.page
    sortie = Path(banc.sortie)
    delai = int(30000 * _facteur())
    exterieurs = []
    p.on('request', lambda r: exterieurs.append(r.url) if urlparse(r.url).scheme in ('http', 'https', 'ws', 'wss')
         and (urlparse(r.url).hostname or '') not in LOCAUX else None)
    with banc.desk() as d:
        L.save_rule(d, 'cabinet', '', 'all', 'style', 'Toujours vouvoyer le client et signer « Le cabinet ».')
        HO.save_settings(d, {'taux_horaire': '260'})
        pb = PB.creer(d, {'domaine': 'contrats', 'juridiction': 'FR', 'cote': 'prestataire', 'titre': 'Positions KERVILAC',
                          'regles': [{'cle': 'plafond', 'clause_type': 'responsabilite', 'position': 'Plafond à douze mois d’honoraires', 'risque': 'eleve'}]},
                      'banc', 'administrateur')
        PB.publier(d, pb['id'], 'banc', 'administrateur')

    # ------------------------------------------------------------------ 1. section des Paramètres (1920)
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    _ouvrir(s, p, delai)
    texte = _texte(p, SECTION)
    resume = p.evaluate('(s) => ((document.querySelector(s) || {closest: () => null}).closest("details") || {}).querySelector?.("summary")?.innerText || ""', SECTION)
    verifier('Méthodes du cabinet' in resume, 'section repliable « Méthodes du cabinet » absente des Paramètres : %r' % resume)
    for morceau in ('Exporter mes méthodes', 'Importer des méthodes (aperçu)', 'Exporter un parcours', 'Importer un paquet (quarantaine)',
                    'Positions de négociation : 1', 'Consignes du cabinet : 1', 'Barème et tarifs : 1'):
        verifier(morceau in texte, '« %s » absent de la section : %r' % (morceau, texte[:1200]))
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (Paramètres, 1920 px)')
    s.capture(sortie / 'P120pv3-parametres-1920.png')
    s.propre('Paramètres › Méthodes du cabinet (1920 × 1080)')

    # ------------------------------------------------------------------ 2. exporter mes méthodes
    with p.expect_download(timeout=delai) as tele:
        p.click(SECTION + ' [data-m120pv-exporter="methodes"]')
    archive = sortie / 'P120pv3-methodes.zip'
    tele.value.save_as(str(archive))
    verifier(tele.value.suggested_filename.startswith('axiorhub-methodes-'), 'nom du fichier exporté : %s' % tele.value.suggested_filename)
    with zipfile.ZipFile(archive) as z:
        noms = z.namelist()
        manifeste = json.loads(z.read('MANIFEST.json'))
        tout = b''.join(z.read(n) for n in noms)
    verifier(manifeste['format'] == 'axiorhub-methodes-1' and 'LISEZMOI.txt' in noms, 'archive des méthodes mal formée : %s' % noms[:10])
    verifier(any(n.startswith('positions/') and n != 'positions/index.json' for n in noms), 'positions absentes de l’export : %s' % noms)
    verifier(b'DURAND' not in tout and b'DOS-001' not in tout, 'un nom de client ou un dossier est sorti dans l’export des méthodes')
    p.wait_for_function('(s) => /téléchargé/.test((document.querySelector(s) || {}).innerText || "")', arg=SECTION + ' [data-m120pv-message]', timeout=delai)
    s.propre('Exporter mes méthodes')

    # ------------------------------------------------------------------ 3. importer des méthodes (aperçu), conflit sur le barème
    with banc.desk() as d:
        HO.save_settings(d, {'taux_horaire': '310'})
    p.set_input_files(SECTION + ' [data-m120pv-fichier="methodes"]', str(archive))
    _recharge(p, lambda: p.click(SECTION + ' [data-m120pv-importer="methodes"]'), delai * 2)
    apercu = SECTION + ' [data-m120pv-apercu]'
    p.wait_for_selector(apercu, timeout=delai)
    ligne = apercu + ' tr[data-statut="different"]'
    verifier(p.locator(ligne).count() == 1, 'conflit du barème non montré : %r' % _texte(p, apercu)[:1500])
    verifier('Barème et tarifs' in p.locator(ligne).inner_text(), 'le conflit montré n’est pas le barème')
    verifier(p.locator(ligne + ' input[value="garder_local"]').is_checked(), 'un conflit ne garde pas la version locale par défaut')
    verifier(p.locator(apercu + ' tr[data-statut="identique"]').count() >= 2, 'les éléments identiques ne sont pas montrés')
    with banc.desk() as d:
        verifier(HO.settings(d)['taux_horaire'] == '310', 'l’aperçu a écrit dans les méthodes du cabinet')
    p.locator(ligne + ' input[value="remplacer"]').check()
    p.locator(apercu).scroll_into_view_if_needed()
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (aperçu, 1920 px)')
    s.capture(sortie / 'P120pv3-apercu-1920.png')
    _recharge(p, lambda: p.click(apercu + ' [data-m120pv-appliquer]'), delai * 2)
    verifier(p.locator(apercu).count() == 0, 'l’aperçu reste affiché après « Appliquer »')
    with banc.desk() as d:
        verifier(HO.settings(d)['taux_horaire'] == '260', 'le barème n’a pas été remplacé après la décision')
        ancien = d.db.execute("SELECT detail FROM methodes56120_journal WHERE evenement='bareme_remplace' ORDER BY id DESC LIMIT 1").fetchone()
        verifier(ancien and json.loads(ancien[0])['ancienne_valeur']['taux_horaire'] == '310', 'ancienne valeur du barème absente du journal')
    verifier('importé' in _texte(p, SECTION + ' [data-m120pv-message]'), 'message après « Appliquer » absent')
    s.propre('Importer des méthodes : aperçu, conflit, décision appliquée')

    # ------------------------------------------------------------------ 4. exporter un parcours (signé), quarantaine, relecture
    form = SECTION + ' [data-m120pv-form="parcours"]'
    p.select_option(form + ' select[name="modele"]', 'travail_prudhommes')
    p.fill(form + ' input[name="titre"]', 'Rupture KERVILAC')
    p.select_option(form + ' select[name="licence"]', 'CC-BY-4.0')
    p.fill(form + ' input[name="auteur"]', 'Maître ZORVAL')
    p.fill(form + ' input[name="relecteur"]', 'Maître MARTIN')
    p.fill(form + ' textarea[name="limites"]', 'Barèmes non qualifiés\nAucun délai calculé')
    p.check(form + ' input[name="signer"]')
    with p.expect_download(timeout=delai) as tele:
        p.click(SECTION + ' [data-m120pv-exporter="parcours"]')
    paquet = sortie / 'P120pv3-parcours.zip'
    tele.value.save_as(str(paquet))
    with zipfile.ZipFile(paquet) as z:
        verifier({'PARCOURS.json', 'SIGNATURE.json', 'modeles/travail_prudhommes.json'} <= set(z.namelist()), 'paquet incomplet : %s' % z.namelist())
        verifier(json.loads(z.read('modeles/travail_prudhommes.json'))['statut'] == 'experimental', 'statut expérimental non imposé à l’export')
    s.propre('Exporter un parcours (signé)')
    p.set_input_files(SECTION + ' [data-m120pv-fichier="parcours"]', str(paquet))
    _recharge(p, lambda: p.click(SECTION + ' [data-m120pv-importer="parcours"]'), delai * 2)
    carte = SECTION + ' article[data-m120pv-paquet]'
    p.wait_for_selector(carte + '[data-etat="quarantaine"]', timeout=delai)
    texte = _texte(p, carte)
    for morceau in ('En quarantaine', 'Signé par l’auteur', 'Expérimental', 'Maître ZORVAL', 'Creative Commons', 'enregistré comme copie'):
        verifier(morceau in texte, '« %s » absent de la carte du paquet : %r' % (morceau, texte[:1500]))
    p.click(carte + ' [data-m120pv-relire]')
    p.wait_for_function('(s) => /Cochez/.test((document.querySelector(s) || {}).innerText || "")', arg=SECTION + ' [data-m120pv-message]', timeout=delai)
    with banc.desk() as d:
        verifier(not d.db.execute('SELECT COUNT(*) FROM methodes56120_modeles').fetchone()[0], 'un modèle a été activé sans relecture')
    p.check(carte + ' input[data-m120pv-confirme]')
    p.fill(carte + ' input[data-m120pv-note]', 'Relu sur le code du travail (essai fictif).')
    _recharge(p, lambda: p.click(carte + ' [data-m120pv-relire]'), delai * 2)
    p.wait_for_selector(carte + '[data-etat="active"]', timeout=delai)
    verifier('Relu et activé (expérimental)' in _texte(p, carte), 'état « relu et activé » absent')
    p.locator(carte).scroll_into_view_if_needed()
    s.capture(sortie / 'P120pv3-paquet-1920.png')
    s.propre('Paquet : quarantaine, relecture refusée sans la case, puis relu et activé')
    s.aller('/production?dossier=DOS-001')
    copie = p.locator('.mm120-famille li[data-carte="mm-travail_prudhommes_c1"]')
    verifier(copie.count() == 1, 'modèle relu absent de Produire › Missions guidées')
    verifier('Expérimental' in copie.inner_text(), 'badge « Expérimental » absent du modèle relu')
    copie.scroll_into_view_if_needed()
    s.capture(sortie / 'P120pv3-produire-1920.png')
    s.propre('Produire : le parcours relu est proposé, expérimental')

    # ------------------------------------------------------------------ 5. paquet piégé refusé
    _ouvrir(s, p, delai)
    piege = sortie / 'P120pv3-piege.zip'
    piege.write_bytes(_paquet_piege())
    p.set_input_files(SECTION + ' [data-m120pv-fichier="parcours"]', str(piege))
    with p.expect_response(lambda r: '/m56120/methodes/parcours/importer' in r.url, timeout=delai) as rep:
        p.click(SECTION + ' [data-m120pv-importer="parcours"]')
    verifier(rep.value.status == 422, 'paquet piégé : HTTP %d' % rep.value.status)
    p.wait_for_function('(s) => /action inconnue/.test((document.querySelector(s) || {}).innerText || "")', arg=SECTION + ' [data-m120pv-message]',
                        timeout=delai)
    with banc.desk() as d:
        verifier(d.db.execute("SELECT COUNT(*) FROM methodes56120_imports WHERE etat='quarantaine'").fetchone()[0] == 0, 'le paquet piégé est en quarantaine')
    s.erreurs[:] = [x for x in s.erreurs if 'status of 422' not in x]   # refus VOULU du paquet piégé (journal du navigateur), rien d'autre
    s.propre('Paquet piégé refusé avec un message lisible')

    # ------------------------------------------------------------------ 6. 390 px
    p.set_viewport_size({'width': 390, 'height': 1600})
    _ouvrir(s, p, delai)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (Paramètres, 390 px)')
    s.capture(sortie / 'P120pv3-390.png')
    s.propre('Méthodes du cabinet à 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})
    verifier(not exterieurs, 'requête vers un hôte extérieur : %s' % exterieurs[:3])


PARCOURS = (('P120pv3', 'Méthodes du cabinet : exporter (fichiers lisibles, manifeste, aucun dossier), importer en aperçu (conflit du barème gardé local '
             'par défaut, remplacé sur décision, ancienne valeur au journal), exporter un parcours signé, quarantaine, relecture par l’avocat, '
             'expérimental dans Produire, paquet piégé refusé ; 1920 et 390 px, aucun hôte extérieur', p120pv3_methodes),)
