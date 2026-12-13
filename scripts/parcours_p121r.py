"""5.6.121 (lot FA) : parcours P121r du banc ``scripts/parcours-navigateur.py`` — relances graduées (décision 3 de l'avocat).

Vrai navigateur, données fictives, aucun service réel, aucun envoi : la page Relances ne fait que préparer des projets.
Préparés par les services : DOS-001 (client professionnel « SAS KERVILAC (fictive) ») et DOS-002 (client consommateur « MARTIN Jeanne
(fictive) »), une facture émise et échue dans chacun ; la relance amiable de DOS-001 a été envoyée il y a vingt jours, les relances amiable et
appuyée de DOS-002 aussi. « Préparer maintenant » dans le navigateur, puis :
1. DOS-001 : « Relance appuyée » — indemnité forfaitaire de 40 € et pénalités (articles L441-10 et D441-5 du code de commerce), suspension
   des diligences « en temps utile » ; notes à l'avocat « Pour vous (non envoyé) » hors du message ;
2. DOS-002 : « Mise en demeure (à relire et signer) » — aucune mention professionnelle (ni 40 €, ni code de commerce), intérêts au taux légal ;
   « Déposer dans Brouillons » sans cocher « J'ai relu ce projet de mise en demeure et je le signerai » : refusé, rien n'est déposé ;
3. DOS-001 : « Échéancier accordé » → projet écarté, relances suspendues (rien de nouveau à « Préparer maintenant ») ;
4. 390 px : page sans défilement horizontal ; aucune erreur JavaScript, aucune requête hors du banc.
Captures : P121r-relances-1920.png, P121r-relances-390.png.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import uuid

import parcours_p121f as F121

ADMIN = F121.ADMIN
CONSO = {'nom': 'MARTIN Jeanne (fictive)', 'kind': 'consommateur', 'adresse_ligne1': '4 rue des Tilleuls', 'code_postal': '69002', 'ville': 'Valbrune',
         'country': 'FR', 'siren': '', 'email': 'martin' + '@' + 'example.test'}


def verifier(condition, message):
    F121.verifier(condition, message)


def _facture(d, mid, ht, echue_depuis):
    from agent import facturation5653 as F
    from agent.facturation5653 import _today
    today = _today(d)
    doc = F.prepare(d, ADMIN[0], ADMIN[1], 'facture', mid, {'sous_type': 'libre', 'date_prestation': (today - timedelta(days=echue_depuis + 35)).isoformat(),
                                                           'lignes': [{'nature': 'honoraires', 'libelle': 'Consultation (fictive)', 'quantite': '1',
                                                                       'prix_unitaire_ht': ht}]}, '')
    doc = F.approve(d, ADMIN[0], ADMIN[1], doc['id'], doc['version'])
    doc = F.issue(d, ADMIN[0], ADMIN[1], doc['id'], 'cle-emission-' + uuid.uuid4().hex[:12])
    snap = json.loads(d.db.execute('SELECT snapshot_json FROM b53_documents WHERE id=?', (doc['id'],)).fetchone()[0])
    snap['dates']['echeance'] = (today - timedelta(days=echue_depuis)).isoformat()
    d.db.execute('UPDATE b53_documents SET snapshot_json=?, issue_date=? WHERE id=?', (json.dumps(snap, ensure_ascii=False),
                                                                                    (today - timedelta(days=echue_depuis + 30)).isoformat(), doc['id']))
    d.db.commit()
    return doc


def _envoyee(d, doc, niveaux):
    from agent import relances5636 as R
    R.schema(d)
    il_y_a = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat()
    for n in niveaux:
        d.db.execute("INSERT INTO relances5636(invoice,number,client_id,matter,level,recipient,subject,body,balance,currency,due_date,state,created,updated,sent_at) "
                     "VALUES(?,?,'',?,?,'','Relance envoyée (fictive)','x','x','EUR',?,'envoyee',?,?,?)",
                     ('b53:' + doc['id'], doc['number'], doc['matter'], n, json.loads(d.db.execute('SELECT snapshot_json FROM b53_documents WHERE id=?',
                                                                                                    (doc['id'],)).fetchone()[0])['dates']['echeance'],
                      il_y_a, il_y_a, il_y_a))
    d.db.commit()


def _preparer(banc):
    with banc.desk() as d:
        F121.preparer_cabinet(d, 'DOS-001')
        F121.preparer_cabinet(d, 'DOS-002')
        pro = _facture(d, 'DOS-001', '750', 35)
        conso = _facture(d, 'DOS-002', '500', 65)
        F121.preparer_cabinet(d, 'DOS-002', CONSO)          # qualité du client relue au moment de la relance : consommateur
        _envoyee(d, pro, (1,))
        _envoyee(d, conso, (1, 2))
        return pro, conso


def _article(p, numero):
    return p.locator('article.r5636', has_text='Facture %s' % numero)


def p121r_relances_graduees(banc, s):
    nav = F121._nav()
    p = s.page
    sortie = Path(banc.sortie)
    pro, conso = _preparer(banc)
    s.connecter()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.aller('/relances')
    p.locator('details.ax-card > summary', has_text='Réglages').click()
    prep = p.locator('form[data-api="m5636/relances/preparer"]')
    nav.envoyer(p, '/m5636/relances/preparer', lambda: prep.locator('button[type=submit]').click(), 'la préparation des relances')
    # ------------------------------------------------------------------ 1. professionnel : relance appuyée
    a = _article(p, pro['number'])
    verifier(a.count() == 1, 'projet de relance de la facture %s absent' % pro['number'])
    t = a.inner_text()
    corps = a.locator('textarea[name="body"]').input_value()
    verifier('(Relance appuyée)' in t, 'palier de DOS-001 : %r' % t[:200])
    for morceau in ('40 €', 'article L441-10 du code de commerce', 'article D441-5 du code de commerce', 'suspendre nos diligences', 'en temps utile'):
        verifier(morceau in corps, '« %s » absent de la relance appuyée : %r' % (morceau, corps[:600]))
    verifier('Pour vous (non envoyé)' in t and 'Suspension des diligences' not in corps, 'notes à l’avocat absentes ou mêlées au message')
    # ------------------------------------------------------------------ 2. consommateur : mise en demeure à signer
    b = _article(p, conso['number'])
    verifier(b.count() == 1, 'projet de mise en demeure de la facture %s absent' % conso['number'])
    corps_b = b.locator('textarea[name="body"]').input_value()
    verifier('Mise en demeure' in b.inner_text() and 'mettons en demeure' in corps_b, 'palier 3 de DOS-002 : %r' % corps_b[:300])
    for interdit in ('40 €', 'code de commerce', 'indemnité forfaitaire'):
        verifier(interdit not in corps_b, 'mention professionnelle « %s » adressée à un consommateur' % interdit)
    verifier('taux légal' in corps_b, 'intérêts au taux légal absents de la mise en demeure du consommateur')
    verifier(b.locator('input[name="signe"]').count() == 1, 'case « J’ai relu ce projet de mise en demeure et je le signerai » absente')
    p.screenshot(path=str(sortie / 'P121r-relances-1920.png'), full_page=True)
    with p.expect_response(lambda r: '/m5636/relances/deposer' in r.url and r.request.method == 'POST', timeout=30000) as attendu:
        b.locator('form[data-api="m5636/relances/deposer"] button[type=submit]').first.click()
    verifier(attendu.value.status >= 400, 'mise en demeure déposée sans signature (HTTP %d)' % attendu.value.status)
    p.wait_for_function("() => document.body.innerText.indexOf('je le signerai') >= 0", timeout=10000)
    s.erreurs[:] = [x for x in s.erreurs if 'status of 4' not in x]          # seul le refus VOULU est écarté du contrôle de la console
    with banc.desk() as d:
        etat = d.db.execute("SELECT state FROM relances5636 WHERE invoice=? AND level=3", ('b53:' + conso['id'],)).fetchone()[0]
        verifier(etat == 'a_valider', 'mise en demeure non signée : état %s' % etat)
    s.propre('P121r : paliers et mise en demeure')
    # ------------------------------------------------------------------ 3. échéancier accordé
    s.aller('/relances')
    a = _article(p, pro['number'])
    a.locator('details.fa121-suspendre').evaluate('(d) => { d.open = true; }')
    a.locator('select[name="nature"]').select_option('echeancier')
    a.locator('input[name="motif"]').fill('Trois mensualités (fictif)')
    nav.envoyer(p, '/m5636/relances/suspendre', lambda: a.locator('form[data-api="m5636/relances/suspendre"] button[type=submit]').click(), 'l’échéancier')
    verifier(_article(p, pro['number']).count() == 0, 'le projet de DOS-001 reste affiché après l’échéancier')
    with banc.desk() as d:
        from agent import facturation56121 as FA, relances5636 as R
        verifier('échéancier' in FA.motif_arret_relance(d, pro['id']), 'échéancier non pris en compte')
        verifier(R.prepare(d, refresh=False)['created'] == 0, 'une relance a été préparée malgré l’échéancier')
    s.propre('P121r : échéancier')
    # ------------------------------------------------------------------ 4. 390 px
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/relances')
    p.wait_for_timeout(300)
    verifier(p.evaluate(F121.SANS_DEFILEMENT), 'défilement horizontal (Relances, 390 px) : %r' % p.evaluate(F121.TROP_LARGES))
    p.screenshot(path=str(sortie / 'P121r-relances-390.png'))
    s.propre('P121r : 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P121r', 'Relances graduées : relance appuyée d’un client professionnel (40 €, L441-10 et D441-5, suspension des diligences en temps utile, '
             'notes à l’avocat hors du message), mise en demeure d’un consommateur sans mention professionnelle et refusée sans la case de signature, '
             'échéancier accordé qui suspend les relances ; 1920 et 390 px', p121r_relances_graduees),)
