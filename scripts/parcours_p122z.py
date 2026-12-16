"""5.6.122 (lot HV, HV7 suite) : parcours P122z du banc ``scripts/parcours-navigateur.py`` — « Vérifier avant remise » dans l'espace client.

Vrai navigateur, données fictives (DOS-001, DURAND, example.test), aucun service réel. Déroulé :
- un projet Word du dossier portant un commentaire est relu et validé au registre ; l'espace client est activé, le client DURAND invité
  (lien affiché, aucun courriel) ;
- « Publier une version » : la publication est retenue et le panneau « Vérifier avant remise » s'ouvre sous le formulaire (destinataire,
  fichier, commentaire Word bloquant) ; la case cochée, « Valider la remise » ; le formulaire repart seul et la version est publiée ;
- 390 px : aucun défilement horizontal.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122z-espace-client.png, P122z-390.png.
"""
import hashlib
import json
from pathlib import Path
import secrets
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
CLIENT = 'durand@example.test'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _semer(banc):
    """Projet Word annoté (commentaire) inscrit au registre comme un document préparé, puis relu et validé."""
    from agent import docrequest520, livrables5689 as liv
    from test_v56122_hv7 import docx_avec
    m = _nav().MATTERS[0]
    chemin = '/Dossiers/%s - %s c. %s/PROJETS/Conclusions annotées %s.docx' % (m[0], m[1], m[2], m[1])
    brut = docx_avec(commentaires=True)
    fichier = banc.cloud / chemin.lstrip('/')
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_bytes(brut)
    sha = hashlib.sha256(brut).hexdigest()
    maintenant = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime())
    with banc.desk() as d:
        docrequest520.ensure_schema(d)
        d.db.execute('INSERT INTO docreq520(id,matter,request,kind,status,path,result,created,updated) VALUES(?,?,?,?,?,?,?,?,?)',
                     ('banc-' + secrets.token_hex(6), m[0], 'Préparer des conclusions fictives', 'conclusions', 'cree', chemin,
                      json.dumps({'title': 'Conclusions annotées ' + m[1], 'sha256': sha, 'readback_sha256': sha}), maintenant, maintenant))
        d.db.commit()
        liv.synchroniser(d, force=True)
        row = d.db.execute('SELECT document_id FROM prepared_items5689 WHERE path=? ORDER BY version_number DESC LIMIT 1', (chemin,)).fetchone()
        verifier(row, 'P122z : le document fictif n’a pas été inscrit au registre')
        ver = liv.charger(d, row[0])['version_id']
        liv.relire(d, row[0], ver, 'valide', banc.ident, 'administrateur')
    return row[0], ver


def p122z_espace_client(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    from agent import espace_client56120 as E
    nav = _nav()
    f = _facteur()
    with banc.desk() as d:
        E.ensure_schema(d)
        d.setting(E.REGLAGE, {'actif': True})
    doc, ver = _semer(banc)
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/dossier?id=DOS-001&vue=echanges')
    section = p.locator('section.ec120-section')
    section.locator('details.ec120-panneau > summary', has_text='Inviter le client').click()
    form = section.locator('form[data-api$="/inviter"]')
    form.locator('select[name=courriel]').select_option(CLIENT)
    nav.envoyer(p, '/inviter', lambda: form.locator('button[type=submit]').click(), 'la préparation de l’invitation')
    relire = p.locator('section.ec120-section form[data-api*="/envoyer"]')
    relire.locator('input[name=canal_lien]').check()
    p.once('dialog', lambda dialog: dialog.accept())
    with p.expect_response(lambda r: '/envoyer' in r.url and r.request.method == 'POST') as rep:
        relire.locator('button[type=submit]').click()
    verifier(rep.value.ok, 'P122z : invitation refusée (HTTP %d)' % rep.value.status)
    p.locator('input[aria-label="Lien d’activation"]').wait_for(timeout=10000 * f)
    s.aller('/dossier?id=DOS-001&vue=echanges')
    section = p.locator('section.ec120-section')
    section.locator('details.ec120-panneau > summary', has_text='Publier une version').first.click()
    pub = section.locator('form[data-api$="/publier"]').first
    verifier(pub.get_attribute('data-hv7'), 'P122z : le formulaire de publication ne porte pas la source du contrôle')
    pub.locator('select[name=version_choisie]').select_option('%s|%s' % (doc, ver))
    with p.expect_response(lambda r: r.url.endswith('/publier') and r.request.method == 'POST', timeout=20000 * f) as rep:
        pub.locator('button[type=submit]').click()
    verifier(rep.value.status == 409 and rep.value.json().get('error') == 'controle_envoi_a_valider',
             'P122z : la publication n’est pas retenue pour vérification (%s)' % rep.value.status)
    s.erreurs[:] = [x for x in s.erreurs if 'status of 409' not in x]   # refus VOULU : contenu à vérifier avant la publication
    hote = p.locator('section.ec120-section [data-ce122-hote] [data-ce122]')
    hote.locator('.ce122-constat').first.wait_for(timeout=15000 * f)
    panneau = hote.inner_text()
    for attendu in ('Ce qui partira', CLIENT, 'Conclusions annotées', 'Commentaires dans le Word'):
        verifier(attendu in panneau, 'P122z : « %s » absent du panneau : %s' % (attendu, panneau[:400]))
    p.locator('section.ec120-section [data-ce122-hote]').screenshot(path=str(Path(banc.sortie) / 'P122z-espace-client.png'))
    for case in hote.locator('input[type=checkbox]').all():
        case.check()
    nav.envoyer(p, '/publier', lambda: hote.locator('[data-ce122-valider]').click(), 'la publication après vérification')
    with banc.desk() as d:
        n = d.db.execute('SELECT COUNT(*) FROM ec_publications56120 WHERE document_id=? AND version_id=?', (doc, ver)).fetchone()[0]
    verifier(n == 1, 'P122z : version non publiée après la vérification')
    s.propre('espace client : vérifié puis publié')
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122z : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122z-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.propre('P122z')


PARCOURS = (('P122z', 'Vérifier avant remise dans l’espace client : publication retenue, panneau (commentaire Word), validation, publication '
                      'renvoyée seule, 390 px', p122z_espace_client),)
