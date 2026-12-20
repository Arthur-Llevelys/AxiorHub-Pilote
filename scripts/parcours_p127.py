"""5.6.127 (lots AP et NA) : parcours P127a du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau,
aucun modèle).

- P127a À relire : une note de l'IA faite sur une note interne d'AxiorHub (défaut d'avant la 5.6.127) est signalée par le bandeau ;
  « Les écarter » la passe à « Écarté » (rien n'est supprimé) et le bandeau disparaît ; une date proposée à l'agenda depuis un
  bordereau pris pour un avis apparaît dans « date(s) à vérifier dans l'agenda » ; « Retirer de l'agenda les dates cochées » demande
  confirmation, écarte la proposition (rien n'avait été écrit) et la date disparaît de la liste.
"""
from datetime import datetime, timezone
import json
from pathlib import Path

NOTE = '2026-12-15 - Note interne - Avis de renvoi – ESSAI – mardi 7 décembre 2027 (3).docx'
BORDEREAU = 'ESSAI - ADVERSE - 20261210 - P ADV - BCP CA renvoi apres cass LYON.pdf'


def _nav():
    import __main__ as nav
    return nav


def semer(banc):
    from agent import autonomy480, delta56100, notices440
    maintenant = datetime.now(timezone.utc).isoformat()
    with banc.desk() as d:
        delta56100.ensure_schema(d)
        notices440.ensure_schema(d)
        autonomy480.ensure_schema(d)
        d.db.execute("INSERT OR REPLACE INTO delta56100_resultats(id,cabinet,event_id,dossier,piece_id,version_id,sha256,baseline_id,partie,titre,"
                     "etat,note,created,updated) VALUES('dl-p127a','cabinet','ev-p127a','DOS-001','piece-p127a','version-p127a',?,'aucune','',?,"
                     "'a_relire','Note interne — nouvelles écritures reçues (fictive)',?,?)", ('0' * 64, NOTE, maintenant, maintenant))
        d.db.execute('INSERT OR REPLACE INTO notices440 VALUES(?,?,?,?,?,?,?,?)',
                     ('notice-p127a', 'DOS-001', '/Dossiers/ESSAI/' + BORDEREAU, 'etag-p127a', 'done',
                      json.dumps({'calendar': [{'date': '2026-12-10', 'time': '', 'title': 'Audience – ESSAI', 'calendar': 'a_valider'}]}),
                      maintenant, maintenant))
        d.db.execute("INSERT OR REPLACE INTO autonomy_pending480(created,task,matter,title,payload,dedupe) VALUES(?,?,?,?,?,?)",
                     (maintenant, 'agenda_avis', 'DOS-001', 'Audience – ESSAI',
                      json.dumps({'uid': 'p127a', 'title': 'Audience – ESSAI', 'start': '2026-12-10T09:00:00+01:00', 'end': '2026-12-10T10:00:00+01:00',
                                  'description': 'Créé automatiquement par AxiorHub depuis « %s » (essai).' % BORDEREAU}), 'p127a'))
        d.db.commit()


def p127a_relire(banc, s):
    nav = _nav()
    verifier = nav.verifier
    p = s.page
    semer(banc)
    p.set_viewport_size({'width': 1440, 'height': 900})
    s.connecter()
    s.aller('/a-relire')
    bandeau = p.locator('[data-ax127-notes]')
    verifier(bandeau.count() == 1, 'bandeau des notes faites sur des notes d’AxiorHub absent')
    verifier('1 note(s)' in bandeau.inner_text(), 'compte du bandeau inattendu : %r' % bandeau.inner_text()[:160])
    s.capture(Path(banc.sortie) / 'P127a-bandeau.png')
    p.locator('[data-ax127-ecarter]').click()
    p.wait_for_function("() => { const z = document.querySelector('[data-ax127-notes]'); return !z || /écartée/.test(z.textContent); }",
                        timeout=15000)
    p.wait_for_load_state('load')
    p.wait_for_function("() => document.querySelectorAll('[data-ax127-notes]').length === 0", timeout=15000)
    with banc.desk() as d:
        etat = d.db.execute("SELECT etat FROM delta56100_resultats WHERE id='dl-p127a'").fetchone()[0]
    verifier(etat == 'ecarte', 'la note devait passer à « Écarté » : %s' % etat)
    dates = p.locator('[data-ax127-dates]')
    verifier(dates.count() == 1, 'section des dates à vérifier dans l’agenda absente')
    dates.locator('summary').click()
    verifier(dates.locator('[data-ax127-date]').count() == 1, 'une date douteuse attendue')
    verifier('renvoi après cassation' in dates.inner_text() or 'écritures ou bordereau' in dates.inner_text(),
             'motif de la date douteuse absent : %r' % dates.inner_text()[:200])
    p.once('dialog', lambda dlg: dlg.accept())
    p.locator('[data-ax127-retirer]').click()
    p.wait_for_function("() => document.querySelectorAll('[data-ax127-dates]').length === 0", timeout=20000)
    with banc.desk() as d:
        statut = d.db.execute("SELECT status FROM autonomy_pending480 WHERE dedupe='p127a'").fetchone()[0]
    verifier(statut == 'dismissed', 'la proposition d’agenda devait être écartée : %s' % statut)


def p127w_whatsapp(banc, s):
    """P127w : import d'une discussion WhatsApp exportée (fictive) depuis l'onglet Fichiers, pièce PDF, médias, registre des pièces."""
    import base64
    import io
    import zipfile
    from urllib.parse import urlencode
    nav = _nav()
    verifier = nav.verifier
    p = s.page
    jpeg = base64.b64decode('/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkKDA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/'
                            'wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==')
    texte = ('19/12/2026 09:01 - Claire Martin: Bonjour Maître, voici la photo du courrier\n'
             '19/12/2026 09:01 - Claire Martin: IMG-20261219-WA0001.jpg (fichier joint)\n'
             '19/12/2026 09:03 - Claire Martin: PTT-20261219-WA0002.opus (fichier joint)\n'
             '19/12/2026 09:05 - Maître Durand: Bien reçu, je vous rappelle.\n')
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w') as z:
        z.writestr('Discussion WhatsApp avec Claire Martin.txt', texte.encode('utf-8'))
        z.writestr('IMG-20261219-WA0001.jpg', jpeg)
        z.writestr('PTT-20261219-WA0002.opus', b'OggS fictif')
    dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
    nom = 'WhatsApp Chat - Claire Martin.zip'
    (dossier / nom).write_bytes(tampon.getvalue())
    with banc.desk() as d:
        d.db.execute('CREATE TABLE IF NOT EXISTS d51_documents(matter TEXT, path TEXT, name TEXT, nature TEXT, updated TEXT, PRIMARY KEY(matter, path))')
        d.db.execute('INSERT OR REPLACE INTO d51_documents(matter,path,name,nature,updated) VALUES(?,?,?,?,?)',
                     ('DOS-001', '/Dossiers/%s/%s' % (dossier.name, nom), nom, 'autre', datetime.now(timezone.utc).isoformat()))
        d.db.commit()
    s.connecter()
    s.aller('/dossier?' + urlencode({'id': 'DOS-001', 'vue': 'fichiers', 'sous': 'repertoire'}))
    try:
        p.wait_for_selector('[data-wa127-lien]', state='attached', timeout=int(30000 * nav._facteur_delai()))
    except Exception:   # noqa: BLE001
        pass
    verifier(p.locator('[data-wa127-lien]').count() == 1, 'lien « Discussion WhatsApp » absent de l’onglet Fichiers')
    s.aller('/dossier/whatsapp?' + urlencode({'d': 'DOS-001'}))
    verifier(p.locator('[data-wa127]').count() == 1, 'page « Discussion WhatsApp » non montée')
    verifier(p.locator('.wa127-aide summary').count() == 1, 'aide « Comment exporter » absente')
    ligne = p.locator('.wa127-exports li', has_text=nom)
    verifier(ligne.count() == 1, 'l’export n’est pas proposé à l’import')
    ligne.locator('input[name=titre]').fill('Échanges WhatsApp avec la cliente (fictifs)')
    ligne.locator('button').click()
    p.wait_for_function("() => /Discussion importée/.test((document.querySelector('[data-wa127-statut]') || {}).textContent || '')",
                        timeout=int(30000 * nav._facteur_delai()))
    p.wait_for_selector('.wa127-fait', timeout=int(30000 * nav._facteur_delai()))
    s.capture(Path(banc.sortie) / 'P127w-importee.png')
    verifier((dossier / 'WhatsApp Chat - Claire Martin - pièce WhatsApp.pdf').is_file(), 'pièce PDF absente du dossier')
    medias = dossier / 'WhatsApp Chat - Claire Martin (médias)'
    verifier((medias / 'IMG-20261219-WA0001.jpg').read_bytes() == jpeg, 'photo absente ou différente dans « (médias) »')
    verifier((dossier / nom).read_bytes() == tampon.getvalue(), 'l’export d’origine a été modifié')
    fait = p.locator('.wa127-fait').first
    verifier('4 message(s)' in fait.inner_text(), 'résumé de l’import inattendu : %r' % fait.inner_text()[:200])
    verifier(fait.locator('[data-wa127-vocal]').count() == 1, 'vocal non listé')
    fait.locator('[data-wa127-inscrire] input[name=numero]').fill('7')
    fait.locator('[data-wa127-inscrire] button').click()
    p.wait_for_function("() => /Pièce n° 7 inscrite/.test((document.querySelector('[data-wa127-statut]') || {}).textContent || '')",
                        timeout=int(20000 * nav._facteur_delai()))
    with banc.desk() as d:
        n = d.db.execute("SELECT COUNT(*) FROM contentieux_exhibits5689 WHERE matter='DOS-001' AND numero='7' AND statut='actif'").fetchone()[0]
    verifier(n == 1, 'pièce n° 7 absente du registre des pièces')


def _courriel_mc(n):
    """Courriel fictif de la cliente (correspondante de DOS-001) avec deux pièces jointes (PDF et PNG)."""
    import base64
    png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')
    b = 'mc127-%d' % n
    corps = ('From: Durand <durand@example.test>\r\nTo: cabinet@example.test\r\nSubject: Pieces pour le dossier RG 24/01234\r\n'
             'Message-ID: <mc127-%d@example.test>\r\nDate: Mon, 14 Dec 2026 09:00:00 +0100\r\nMIME-Version: 1.0\r\n'
             'Content-Type: multipart/mixed; boundary="%s"\r\n\r\n--%s\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n'
             'Bonjour Maitre, voici les deux pieces demandees (donnees fictives).\r\n--%s\r\nContent-Type: application/pdf\r\n'
             'Content-Disposition: attachment; filename="contrat-fictif.pdf"\r\n\r\n%%PDF-1.4 fictif\r\n--%s\r\nContent-Type: image/png\r\n'
             'Content-Transfer-Encoding: base64\r\nContent-Disposition: attachment; filename="photo-fictive.png"\r\n\r\n%s\r\n--%s--\r\n') % (
        n, b, b, b, b, base64.b64encode(png).decode('ascii'), b)
    return corps.encode('utf-8')


def p127m_messagerie(banc, s):
    """P127m (lot MC) : plein écran du lecteur (Échap pour revenir), aperçu des pièces jointes à droite et passage à la pièce suivante,
    chronomètre démarré, arrêté et enregistré (durée « mesurée » au serveur), rédaction : choix S/MIME et plein écran."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from parcours_p106l import attendre_liste, preparer_messagerie, restaurer_messagerie
    nav = _nav()
    verifier = nav.verifier
    p = s.page
    serveur = preparer_messagerie(banc, n=3)
    uid = serveur.ajouter('INBOX', _courriel_mc(1), set())
    try:
        s.connecter()
        p.set_viewport_size({'width': 1600, 'height': 950})
        s.aller('/courriels')
        attendre_liste(p)
        p.locator('#bx5625-rows .ax-row[data-uid="%s"]' % uid).click()
        p.wait_for_selector('#bx5625-panel .lx56106 [data-mc127-plein]', timeout=int(20000 * nav._facteur_delai()))
        bloc = p.locator('#bx5625-panel .lx56106').first
        bloc.locator('[data-mc127-plein]').click()
        verifier('mc127-plein' in (bloc.get_attribute('class') or ''), 'plein écran du lecteur non appliqué')
        s.capture(Path(banc.sortie) / 'P127m-plein-ecran.png')
        p.keyboard.press('Escape')
        verifier('mc127-plein' not in (bloc.get_attribute('class') or ''), 'Échap ne quitte pas le plein écran')
        droite = bloc.locator('[data-mc127-droite]')
        verifier(droite.count() == 1, 'bouton « Aperçu à droite » absent')
        droite.click()
        p.wait_for_selector('#bx5625-panel .mc127-droite .p109-apercu:not([hidden])', timeout=int(10000 * nav._facteur_delai()))
        position = p.evaluate("() => getComputedStyle(document.querySelector('.mc127-droite .p109-apercu')).position")
        verifier(position == 'fixed', 'le volet d’aperçu n’est pas dans une colonne à droite (%s)' % position)
        premier = p.evaluate("() => document.querySelector('.mc127-droite .p109-apercu strong').textContent")
        bloc.locator('[data-mc127-piece="1"]').click()
        p.wait_for_timeout(500)
        second = p.evaluate("() => document.querySelector('.mc127-droite .p109-apercu strong').textContent")
        verifier(premier != second, '« Pièce suivante » n’affiche pas l’autre pièce (%s)' % second)
        s.capture(Path(banc.sortie) / 'P127m-apercu-droite.png')
        droite.click()
        bloc.locator('.mc127-chrono button:has-text("Chronométrer")').click()
        p.wait_for_selector('.mc127-chrono [data-mc127-temps]', timeout=5000)
        p.wait_for_timeout(6500)
        with p.expect_response(lambda r: '/m56127/chrono/mesure' in r.url, timeout=int(20000 * nav._facteur_delai())) as rep:
            bloc.locator('.mc127-chrono button:has-text("Arrêter")').click()
        verifier(rep.value.ok, 'mesure du chronomètre refusée (%s)' % rep.value.status)
        with banc.desk() as d:
            row = d.db.execute('SELECT secondes, etat FROM chrono56127_mesures ORDER BY id DESC LIMIT 1').fetchone()
        verifier(row and row[0] >= 5 and row[1] in ('inscrite', 'a_rattacher'), 'mesure non enregistrée : %r' % (tuple(row) if row else None,))
        if row[1] == 'inscrite':
            with banc.desk() as d:
                n = d.db.execute("SELECT COUNT(*) FROM prefact_diligences56109 WHERE origine_duree='mesuree' AND statut<>'valide'").fetchone()[0]
            verifier(n >= 1, 'diligence « mesurée » absente de la préfacturation')
        p.locator('#bx5625-panel .bx5628-bar button:has-text("Répondre")').first.click()
        p.wait_for_selector('form.bx5628-compose select[name="smime"]', timeout=int(15000 * nav._facteur_delai()))
        form = p.locator('form.bx5628-compose').first
        verifier(form.locator('select[name="smime"] option[value="signer_chiffrer"]').count() == 1, 'choix « Signer et chiffrer » absent')
        form.locator('[data-mc127-plein]').click()
        verifier('mc127-plein' in (form.get_attribute('class') or ''), 'plein écran de la rédaction non appliqué')
        s.capture(Path(banc.sortie) / 'P127m-redaction.png')
        form.locator('[data-mc127-plein]').click()
        verifier('mc127-plein' not in (form.get_attribute('class') or ''), 'retour du plein écran de la rédaction impossible')
    finally:
        restaurer_messagerie(banc)


PARCOURS = (('P127a', 'À relire : notes faites sur des notes d’AxiorHub écartées d’un clic ; date douteuse de l’agenda retirée après confirmation',
             p127a_relire),
            ('P127w', 'Discussion WhatsApp : export fictif importé depuis l’onglet Fichiers, pièce PDF et médias déposés, export inchangé, '
                      'pièce inscrite au registre', p127w_whatsapp),
            ('P127m', 'Messagerie : plein écran du lecteur et de la rédaction, aperçu des pièces jointes à droite, chronomètre des diligences, '
                      'choix S/MIME', p127m_messagerie))
