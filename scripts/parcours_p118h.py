"""5.6.118 (lot H, H2) : parcours P118h du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Alertes regroupées dans la file commune, sans nouvel écran : trois pièces reçues dans DOS-001 font une seule carte « Nouvelles écritures :
3 pièces reçues » ; les dates qu'elles citent font une carte « Date à vérifier » (jamais une échéance) ; une annonce BODACC simulée (aucun
appel au BODACC) fait une carte « Changement constaté ». Aujourd'hui les montre dans le rang ou dans la ligne « Aussi : … » dont chaque lien
ouvre la file filtrée par type d'alerte. Une carte prise en compte reste fermée ; une pièce nouvelle la rouvre avec sa raison et la décision
précédente. 1920 × 1080 et 390 px : aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import parcours_p109h as H


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _note(d, n, titre, dossier, dates=()):
    now = (datetime.now(timezone.utc) + timedelta(seconds=n)).isoformat()
    d.db.execute('INSERT INTO delta56100_resultats(id,cabinet,event_id,dossier,piece_id,version_id,sha256,baseline_id,titre,etat,dates,created,updated) '
                 'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                 ('dl-p118h-%04d' % n, 'banc', 'ev-p118h-%d' % n, dossier, 'src-p118h-%d' % n, 'v-p118h-%d' % n, hashlib.sha256(titre.encode()).hexdigest(),
                  'base', titre, 'a_relire', json.dumps([{'date': x, 'ancre': 'n1', 'statut': 'a_verifier', 'libelle': 'À vérifier'} for x in dates]), now, now))


def _preparer(banc, dossier):
    from agent import crm5688, delta56100
    with banc.desk() as d:
        delta56100.ensure_schema(d)
        for n, titre in enumerate(('Conclusions ZORVAL n° 2', 'Pièce adverse 14', 'Bordereau KERVILAC'), 1):
            _note(d, n, titre, dossier, ('12/01/2027',) if n == 1 else ())
        d.db.commit()                  # ``crm5688.ensure_schema`` ne crée rien dans une transaction ouverte
        crm5688.ensure_schema(d)
        jour = (datetime.now(timezone.utc) - timedelta(days=2)).date().isoformat()
        d.db.execute('INSERT OR IGNORE INTO annonces5688(annonce,sirens,nom,date,famille,famille_libelle,type_libelle,evenements,detail,url,releve,empreinte) '
                     'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', ('B-P118H-0001', ',000010058,', 'ZORVAL', jour, 'collective', 'Procédures collectives', 'Avis initial',
                                                         '["procedure_collective"]', 'Jugement d’ouverture (fictif)', '', datetime.now(timezone.utc).isoformat(), 'p118h'))
        d.db.commit()


def p118h_alertes(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    dossier = H._nav().MATTERS[0][0]
    _preparer(banc, dossier)
    s.connecter()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.aller('/aujourdhui')
    zone = p.locator('#f96-lignes-zone')
    texte = zone.inner_text()
    lignes = p.locator('#f96-lignes-zone li.f96-ligne').count()
    verifier(3 <= lignes <= 5, 'Aujourd’hui : %d ligne(s) dans le rang (3 à 5 attendues)' % lignes)
    verifier('Nouvelles écritures : 3 pièces reçues' in texte or 'nouveau document' in texte, 'carte des pièces reçues absente du rang : %r' % texte[:600])
    verifier('BODACC — ZORVAL' in texte or 'changement constaté' in texte, 'alerte BODACC absente du rang : %r' % texte[:600])
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
    s.capture(sortie / 'P118h-aujourdhui-1920.png')
    s.propre('Aujourd’hui avec alertes (1920 × 1080)')

    s.aller('/aujourdhui?vue=file&file=nouveau_document')
    filtree = p.locator('#f100-file').inner_text()
    verifier(filtree.count('Nouvelles écritures') == 1 and '3 pièces reçues' in filtree, 'file filtrée « Nouveau document » : %r' % filtree[:600])
    verifier('BODACC' not in filtree, 'la file filtrée mélange les types : %r' % filtree[:600])
    s.aller('/aujourdhui?vue=file&file=date_a_verifier')
    dates = p.locator('#f100-file').inner_text()
    verifier('date(s) relevée(s) dans des pièces reçues' in dates and 'ce ne sont pas des échéances' in dates, 'dates à vérifier : %r' % dates[:600])
    s.propre('File filtrée par type d’alerte')

    from agent import file5651
    with banc.desk() as d:
        carte = next(i for i in file5651.items(d, '', None) if i['object'] == 'delta56100:pieces')
        file5651.decide(d, 'cabinet', carte['key'], 'approuve', carte['revision'])
        d.db.execute("UPDATE delta56100_resultats SET etat='retenu' WHERE id='dl-p118h-0001'")   # une note traitée : la carte reste fermée
        d.db.commit()
        verifier(not [i for i in file5651.items(d, '', None) if i['object'] == 'delta56100:pieces'], 'carte prise en compte revenue sans élément nouveau')
        _note(d, 4, 'Conclusions ZORVAL n° 3', dossier)
        d.db.commit()
    s.aller('/aujourdhui')
    rang = p.locator('#f96-lignes-zone').inner_text()
    verifier('Alerte rouverte : 1 nouvelle(s) pièce(s) reçue(s)' in rang or 'nouveau document' in rang, 'raison de réouverture absente du rang : %r' % rang[:600])
    p.evaluate("() => { const d = document.querySelector('details[data-f96-suite]'); if (d) d.open = true; }")   # cartes de la file, repliées sous le rang
    try:   # 5.6.101 (lot P) : les cartes de la file sont un fragment chargé à l'ouverture du pli
        p.wait_for_selector('details[data-f96-suite] .q51-reouverte', timeout=15000)
    except Exception:   # noqa: BLE001 — l'échec est dit par la vérification suivante
        pass
    reo = p.locator('details[data-f96-suite] .q51-reouverte')
    verifier(reo.count() == 1, 'carte rouverte attendue une fois : %d' % reo.count())
    t = reo.first.inner_text()
    verifier('Alerte rouverte : 1 nouvelle(s) pièce(s) reçue(s)' in t and 'Décision précédente' in t and 'Pris en compte' in t, 'raison ou décision précédente absente : %r' % t)
    reo.first.scroll_into_view_if_needed()
    H._visible(p, 'details[data-f96-suite] .q51-reouverte a', 'lien vers la décision précédente')
    s.capture(sortie / 'P118h-carte-rouverte-1920.png')
    s.propre('Carte rouverte avec sa raison')

    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/aujourdhui')
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
    s.capture(sortie / 'P118h-aujourdhui-390.png')
    p.evaluate("() => { const d = document.querySelector('details[data-f96-suite]'); if (d) d.open = true; }")
    p.wait_for_selector('details[data-f96-suite] .q51-reouverte', timeout=15000)
    p.locator('details[data-f96-suite] .q51-reouverte').first.scroll_into_view_if_needed()
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, carte rouverte (390 px)')
    s.capture(sortie / 'P118h-carte-rouverte-390.png')
    s.propre('Alertes à 390 px')


PARCOURS = (('P118h', 'Alertes regroupées : une carte par dossier et par événement, file filtrée par type, carte rouverte avec sa raison (1920, 390 px)',
             p118h_alertes),)
