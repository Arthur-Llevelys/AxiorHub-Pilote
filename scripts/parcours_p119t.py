"""5.6.119 (lot B, B2) : parcours P119t du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Traces semées dans la base du banc (un travail, un appel au modèle, deux échanges fictifs dont un vers « api.example.test » noté avec un
chemin et un jeton), puis Paramètres › Poste et maintenance › Charge du serveur :
1. « Exporter les traces d'une période » (du jour précédent à aujourd'hui, échanges compris) : téléchargement d'un fichier
   ``.otlp.jsonl`` ; chaque ligne est une requête OTLP/JSON valide, l'échange est un span enfant de l'appel au modèle, l'hôte est seul
   (ni chemin ni jeton), le dossier n'apparaît que sous empreinte ;
2. aucun envoi : le réglage du collecteur est vide (désactivé par défaut) ;
3. captures 1920 × 1080 et 390 px, sans défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import parcours_p109h as H

APPEL = 'b' * 32


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _semer(banc):
    from agent import echanges56118 as E, traces5694 as T
    quand = datetime.now(timezone.utc) - timedelta(minutes=30)
    n = lambda dt: int(dt.timestamp() * 1_000_000_000)   # noqa: E731
    iso = lambda dt: dt.isoformat(timespec='seconds')     # noqa: E731
    with banc.desk() as d:
        T.schema(d)
        emp = T.empreinte_dossier(d, 'DOS-001')
        d.db.executemany('INSERT INTO traces5694_spans(%s) VALUES(?,?,?,?,?,?,?,?,?,?,?)' % T.CHAMPS, [
            ('4' * 16, 'c' * 32, '', 'travail prepare_reply', 'travail', n(quand), n(quand) + 4_000_000_000, 1, '',
             json.dumps({'axiorhub.travail.type': 'prepare_reply', 'axiorhub.travail.id': 7, 'axiorhub.dossier.empreinte': emp}), '[]'),
            ('5' * 16, 'c' * 32, '4' * 16, 'modele mail_drafting', 'modele', n(quand) + 1_000_000_000, n(quand) + 2_000_000_000, 1, '',
             json.dumps({'gen_ai.request.model': 'banc-local', 'axiorhub.appel.id': APPEL}), '[]')])
        E.schema(d)
        d.db.execute('INSERT INTO echanges56118(id,appel,mission,travail,genre,service,hote,modele,local,categories,etat,autorise_le,commence_le,fin_le) '
                     'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', ('f' * 32, APPEL, '', '7', 'modele', 'fournisseur_ia', 'api.example.test/v1?token=fictif',
                                                            'banc-local', 0, '[]', 'confirme', iso(quand + timedelta(seconds=1)),
                                                            iso(quand + timedelta(seconds=1)), iso(quand + timedelta(seconds=2))))
        d.db.commit()
    return emp


def p119t_traces(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    emp = _semer(banc)
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/parametres?rubrique=poste')
    form = p.locator('#t119-export')
    verifier(form.count() == 1, 'formulaire « Exporter les traces d’une période » absent')
    p.evaluate('() => { let n = document.querySelector("#t119-export"); while (n) { if (n.tagName === "DETAILS") n.open = true; n = n.parentElement; } }')
    form.scroll_into_view_if_needed()
    texte = form.inner_text()
    for morceau in ('Exporter les traces d’une période', 'Inclure les échanges', 'rien n’est envoyé'):
        verifier(morceau in texte, '« %s » absent : %r' % (morceau, texte[:600]))
    verifier(p.input_value('#traces5694 input[name="collecteur"]') == '', 'collecteur réglé par défaut')
    aujourdhui = datetime.now(timezone.utc).date()
    form.locator('input[name="debut"]').fill((aujourdhui - timedelta(days=1)).isoformat())
    form.locator('input[name="fin"]').fill(aujourdhui.isoformat())
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
    form.screenshot(path=str(sortie / 'P119t-export-1920.png'))
    with p.expect_download() as attendu:
        form.locator('button[type=submit]').click()
    fichier = attendu.value
    verifier(fichier.suggested_filename.endswith('.otlp.jsonl'), 'nom de fichier inattendu : %s' % fichier.suggested_filename)
    contenu = Path(fichier.path()).read_text(encoding='utf-8')
    spans = []
    for ligne in contenu.splitlines():
        req = json.loads(ligne)
        spans += req['resourceSpans'][0]['scopeSpans'][0]['spans']
    par_nom = {x['name']: x for x in spans}
    verifier({'travail prepare_reply', 'modele mail_drafting', 'echange fournisseur_ia'} <= set(par_nom), 'spans attendus absents : %r' % sorted(par_nom))
    verifier(par_nom['echange fournisseur_ia'].get('parentSpanId') == '5' * 16, 'l’échange n’est pas l’enfant de l’appel au modèle')
    verifier('token' not in contenu.replace('input_tokens', '').replace('output_tokens', '') and '/v1' not in contenu and 'DOS-001' not in contenu,
             'donnée interdite dans l’export')
    verifier(emp in contenu and 'api.example.test' in contenu, 'empreinte du dossier ou hôte absents')
    s.propre('Traces d’une période exportées (OTLP/JSON en lignes), échanges en spans enfants (1920 × 1080)')
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(300)
    p.evaluate('() => { let n = document.querySelector("#t119-export"); while (n) { if (n.tagName === "DETAILS") n.open = true; n = n.parentElement; } }')
    form.scroll_into_view_if_needed()
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
    form.screenshot(path=str(sortie / 'P119t-export-390.png'))
    s.propre('Export des traces à 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P119t', 'Traces : export OpenTelemetry d’une période (lignes JSON), échanges en spans enfants, aucune donnée interdite, aucun envoi '
                      '(1920, 390 px)', p119t_traces),)
