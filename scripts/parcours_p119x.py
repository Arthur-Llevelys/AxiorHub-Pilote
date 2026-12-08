"""5.6.119 (C8) : parcours P119x, P119y et P119z du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

- P119x : Agenda › « Placer mes tâches » — tâches fictives et rendez-vous local ; proposition pour la semaine prochaine, rien de coché d'avance,
  échéance dépassée signalée, aucune écriture avant le clic ; une ligne cochée puis « Réserver ces créneaux » : un seul événement « Autre »
  relié à sa tâche, l'autre tâche reste à placer (1920, 390 px).
- P119y : fiche du dossier DOS-001, menu « … » › Exporter › « Carte mentale (Freeplane) » : fichier ``.mm`` écrit dans le répertoire du dossier,
  XML relu (branches, caractères spéciaux), « Télécharger une copie » (1920, 390 px).
- P119z : fiche du dossier DOS-001, menu « … » › Outils › « Impôt latent par enveloppe » : un compte-titres et une assurance-vie fictifs, détail
  ligne par ligne avec l'article appliqué, total, avertissement d'estimation ; export tableur enregistré dans le dossier ; barème périmé pour une
  date utile en 2027 et PEA ancien refusés avec leur explication (1920, 390 px).
"""
from datetime import date, timedelta
from pathlib import Path
import xml.etree.ElementTree as ET

import parcours_p109h as H
from parcours_p119a import _attendre, verifier

DOSSIER = 'DOS-001'
CHEMIN_DOSSIER = '/Dossiers/DOS-001 - DURAND c. MARTIN'


def _menu_dossier(s):
    p = s.page
    s.aller('/dossier?id=' + DOSSIER)
    p.wait_for_selector('summary[aria-label="Autres actions du dossier"]', timeout=20000)
    p.click('summary[aria-label="Autres actions du dossier"]')


def _sans_defilement(p, lieu):
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (%s)' % lieu)


# ------------------------------------------------------------------------------------------------ P119x
def p119x_placer(banc, s):
    from agent import agenda5634, agenda5697
    p = s.page
    sortie = Path(banc.sortie)
    lundi = date.today() + timedelta(days=7 - date.today().weekday())
    with banc.desk() as d:
        agenda5697.schema(d)
        for tid, titre, due, prio in (('p119x' + 'a' * 27, 'Relire les conclusions DURAND', (lundi + timedelta(days=2)).isoformat(), 'haute'),
                                      ('p119x' + 'b' * 27, 'Répondre à KERVILAC', (date.today() - timedelta(days=3)).isoformat(), 'normale')):
            d.db.execute("INSERT OR REPLACE INTO tasks(id,matter,title,due,status,created) VALUES(?,?,?,?,'open','2026-12-01T00:00:00+00:00')", (tid, DOSSIER, titre, due))
            d.db.execute("INSERT OR REPLACE INTO taches5697(task_id,priorite,evenement,updated) VALUES(?,?,'','x')", (tid, prio))
        d.db.commit()
        agenda5634.create(d, {'title': 'Rendez-vous MARTIN (fictif)', 'start': '%sT09:00' % lundi.isoformat(), 'duration_minutes': 60, 'kind': 'rendez_vous'})   # compte « cabinet » : celui du banc
        avant = d.db.execute('SELECT COUNT(*) FROM agenda5634').fetchone()[0]

    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/planning?vue=placer')
    p.wait_for_selector('#creneaux56119 [data-c119-form]', timeout=15000)
    verifier(p.locator('.planning-tabs a[aria-current="page"]').inner_text().strip() == 'Placer mes tâches', 'onglet « Placer mes tâches » non sélectionné')
    p.check('#creneaux56119 input[name=periode][value=semaine_prochaine]')
    with p.expect_response(lambda r: '/m56119/creneaux/proposer' in r.url) as rep:
        p.click('#creneaux56119 [data-c119-form] button[type=submit]')
    verifier(rep.value.ok, 'proposition refusée (HTTP %d)' % rep.value.status)
    p.wait_for_selector('#creneaux56119 .c119-table tbody tr', timeout=15000)
    texte = p.locator('#creneaux56119').inner_text()
    for morceau in ('Relire les conclusions DURAND', 'Répondre à KERVILAC', 'Échéance dépassée', 'rien n’est réservé', 'Agenda en ligne non relié',
                    'Réserver ces créneaux'):
        verifier(morceau in texte, '« %s » absent de la proposition : %r' % (morceau, texte[:1500]))
    verifier(p.locator('#creneaux56119 .c119-table input[type=checkbox]').count() == 2, 'deux lignes attendues')
    verifier(p.locator('#creneaux56119 .c119-table input[type=checkbox]:checked').count() == 0, 'une ligne est cochée d’avance')
    with banc.desk() as d:
        verifier(d.db.execute('SELECT COUNT(*) FROM agenda5634').fetchone()[0] == avant, 'écriture dans l’agenda avant le clic de réservation')
    from datetime import datetime
    from zoneinfo import ZoneInfo
    paris = ZoneInfo('Europe/Paris')
    rdv = (datetime.combine(lundi, datetime.min.time(), paris).replace(hour=8, minute=45), datetime.combine(lundi, datetime.min.time(), paris).replace(hour=10, minute=15))
    for case in p.locator('#creneaux56119 .c119-table input[type=checkbox]').all():
        a, b = datetime.fromisoformat(case.get_attribute('data-debut')), datetime.fromisoformat(case.get_attribute('data-fin'))
        verifier(not (a < rdv[1] and b > rdv[0]), 'créneau proposé sur le rendez-vous (marge comprise) : %s – %s' % (a, b))
    s.propre('Proposition « Tâche → créneau » (1920 × 1080)')
    s.capture(sortie / 'P119x-proposition-1920.png')

    p.check('#creneaux56119 tr[data-c119-ligne^="p119xa"] input[type=checkbox]')
    with p.expect_response(lambda r: '/m56119/creneaux/reserver' in r.url) as rep:
        p.click('#creneaux56119 [data-c119-reserver]')
    verifier(rep.value.status == 201, 'réservation refusée (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
    p.wait_for_selector('#creneaux56119 tr.c119-reservee', timeout=15000)
    verifier('réservé dans l’Agenda personnel' in p.locator('#creneaux56119 [data-c119-etat]').inner_text(), 'message de réservation absent')
    with banc.desk() as d:
        ev = d.db.execute('SELECT a.kind, m.nature, m.tache_id FROM agenda5634 a JOIN agenda5697 m ON m.event_id=a.id WHERE m.tache_id<>""').fetchall()
        verifier(len(ev) == 1 and ev[0]['nature'] == 'autre' and ev[0]['tache_id'].startswith('p119xa'), 'événement relié à la tâche absent : %r' % [dict(x) for x in ev])
        restantes = [r[0] for r in d.db.execute("SELECT task_id FROM taches5697 WHERE task_id LIKE 'p119x%' AND evenement=''")]
        verifier(any(t.startswith('p119xb') for t in restantes) and not any(t.startswith('p119xa') for t in restantes), 'tâches à placer inattendues : %r' % restantes)
    s.propre('Créneau réservé et relié à sa tâche')

    p.set_viewport_size({'width': 390, 'height': 1400})
    p.wait_for_timeout(400)
    _sans_defilement(p, 'Placer mes tâches, 390 px')
    p.locator('#creneaux56119').scroll_into_view_if_needed()
    s.capture(sortie / 'P119x-placer-390.png')
    s.propre('Placer mes tâches à 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


# ------------------------------------------------------------------------------------------------ P119y
def p119y_carte(banc, s):
    from agent import contentieux5689
    p = s.page
    sortie = Path(banc.sortie)
    with banc.desk() as d:
        contentieux5689.schema(d)
        for i, (num, titre) in enumerate((('1', 'Contrat de prestation DURAND'), ('2', 'Courrier « KERVILAC » & relance <fictive>'))):
            d.db.execute("INSERT OR REPLACE INTO contentieux_exhibits5689(id,matter,cle,cote,numero,numero_cle,titre,created,updated) VALUES(?,?,?,?,?,?,?,'x','x')",
                         ('p119y%d' % i, DOSSIER, 'p119y-cle%d' % i, 'DURAND', num, '%04d' % int(num), titre))
        d.db.commit()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    _menu_dossier(s)
    bouton = p.locator('button[data-v56119-carte="%s"]' % DOSSIER)
    verifier(bouton.inner_text().strip() == 'Carte mentale (Freeplane)', 'entrée « Carte mentale (Freeplane) » absente du menu')
    with p.expect_response(lambda r: '/m56119/carte/exporter' in r.url) as rep:
        bouton.click()
    verifier(rep.value.status == 201, 'export refusé (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
    r = rep.value.json()
    p.wait_for_selector('dialog.d119-carte a[data-d119-copie]', timeout=15000)
    texte = p.locator('dialog.d119-carte').inner_text()
    verifier('Carte mentale enregistrée dans le dossier' in texte and 'Pièces : 2' in texte, 'compte rendu absent : %r' % texte[:600])
    fichier = banc.cloud / r['chemin'].lstrip('/')
    verifier(fichier.is_file() and r['chemin'].startswith(CHEMIN_DOSSIER + '/'), 'carte absente du répertoire du dossier : %s' % r['chemin'])
    carte = ET.fromstring(fichier.read_bytes())
    racine = carte.find('node')
    branches = [b.get('TEXT') for b in racine.findall('node')]
    verifier(branches == ['Parties', 'Pièces', 'Échéances', 'Actes et livrables', 'Notes'], 'branches inattendues : %r' % branches)
    textes = [n.get('TEXT') for n in carte.iter('node')]
    verifier('Pièce n° 2 — Courrier « KERVILAC » & relance <fictive>' in textes, 'caractères spéciaux mal rendus : %r' % textes)
    lien = p.locator('dialog.d119-carte a[data-d119-copie]').get_attribute('href')
    copie = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); return [r.status, r.headers.get("content-type"), await r.text()]; }', lien)
    verifier(copie[0] == 200 and copie[2].startswith('<?xml') and copie[2].encode('utf-8') == fichier.read_bytes(), 'copie téléchargée différente : %r' % (copie[:2],))
    _sans_defilement(p, 'carte mentale, 1920 px')
    s.capture(sortie / 'P119y-carte-1920.png')
    s.propre('Carte mentale enregistrée et copie téléchargée (1920 × 1080)')
    p.set_viewport_size({'width': 390, 'height': 900})
    p.wait_for_timeout(400)
    _sans_defilement(p, 'carte mentale, 390 px')
    largeur = p.evaluate('() => { const d = document.querySelector("dialog.d119-carte"); return d ? d.getBoundingClientRect().right : 9999; }')
    verifier(largeur <= 391, 'la fenêtre déborde à 390 px (%s)' % largeur)
    s.capture(sortie / 'P119y-carte-390.png')
    p.keyboard.press('Escape')
    s.propre('Carte mentale à 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


# ------------------------------------------------------------------------------------------------ P119z
def _remplir(p, rang, **valeurs):
    bloc = p.locator('dialog.d119-impot [data-d119-enveloppe]').nth(rang)
    if 'type' in valeurs:
        bloc.locator('select[name=type]').select_option(valeurs.pop('type'))
    for nom, valeur in valeurs.items():
        champ = bloc.locator('[name=%s]' % nom)
        if champ.evaluate('e => e.tagName') == 'SELECT':
            champ.select_option(valeur)
        else:
            champ.fill(valeur)


def _calculer(p):
    with p.expect_response(lambda r: '/m56119/impot/calculer' in r.url) as rep:
        p.click('dialog.d119-impot button[type=submit]')
    return rep.value


def p119z_impot(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    _menu_dossier(s)
    p.click('button[data-v56119-impot="%s"]' % DOSSIER)
    p.wait_for_selector('dialog.d119-impot [data-d119-enveloppe]', timeout=15000)
    _attendre(lambda: 'Textes relus le 07/12/2026' in p.locator('dialog.d119-impot [data-d119-bareme]').inner_text(), 'date de vérification du barème affichée')
    verifier('pas un conseil fiscal' in p.locator('dialog.d119-impot').inner_text(), 'avertissement d’estimation absent')
    p.fill('dialog.d119-impot input[name=date_utile]', '2026-12-15')
    _remplir(p, 0, type='cto', libelle='Compte-titres DURAND', ouverture='2020-01-10', versements='10 000', valeur='15 000')
    p.click('dialog.d119-impot button:has-text("Ajouter une enveloppe")')
    _remplir(p, 1, type='assurance_vie', libelle='Contrat KERVILAC', ouverture='2018-12-15', versements='100000', valeur='120000', situation='seul')
    verifier(p.locator('dialog.d119-impot [data-d119-enveloppe]').nth(1).locator('[data-d119-pour=assurance_vie]').is_visible(),
             'champs propres à l’assurance-vie non affichés')
    rep = _calculer(p)
    verifier(rep.ok, 'calcul refusé (HTTP %d) : %s' % (rep.status, rep.text()[:300]))
    p.wait_for_selector('dialog.d119-impot .d119-grand-total', timeout=15000)
    total = p.locator('dialog.d119-impot .d119-grand-total').get_attribute('data-d119-total')
    verifier(total == '6165.00', 'total inattendu : %r (1 570,00 + 4 595,00 attendus)' % total)
    texte = p.locator('dialog.d119-impot .d119-resultats').inner_text()
    for morceau in ('CGI, art. 200 A', 'CSS, art. L136-8', 'Abattement annuel', 'Hypothèse : Rachat total', 'Total de l’enveloppe', 'pas un conseil fiscal'):
        verifier(morceau.lower() in texte.lower(), '« %s » absent du détail : %r' % (morceau, texte[:1500]))   # en-têtes de tableau en capitales (CSS)
    _sans_defilement(p, 'impôt latent, 1920 px')
    s.capture(sortie / 'P119z-impot-1920.png')
    s.propre('Impôt latent : détail ligne par ligne (1920 × 1080)')

    with p.expect_response(lambda r: '/m56119/impot/exporter' in r.url) as rep:
        p.click('dialog.d119-impot [data-d119-export=tableur]')
    verifier(rep.value.status == 201, 'export refusé (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
    p.wait_for_selector('dialog.d119-impot a[data-d119-copie=tableur]', timeout=15000)
    chemin = rep.value.json()['chemin']
    fichier = banc.cloud / chemin.lstrip('/')
    verifier(fichier.is_file() and chemin.startswith(CHEMIN_DOSSIER + '/') and chemin.endswith('.csv'), 'export absent du dossier : %s' % chemin)
    verifier('6165,00' in fichier.read_bytes().decode('utf-8-sig'), 'total absent du tableur')
    s.propre('Export tableur enregistré dans le dossier')

    p.fill('dialog.d119-impot input[name=date_utile]', '2027-01-15')
    rep = _calculer(p)
    verifier(rep.status == 200 and rep.json().get('refus') and rep.json().get('error') == 'bareme_perime', 'barème périmé non signalé : %s' % rep.text()[:300])
    _attendre(lambda: 'Barème périmé' in p.locator('dialog.d119-impot .d119-etat').inner_text(), 'message « Barème périmé » affiché')
    p.fill('dialog.d119-impot input[name=date_utile]', '2026-12-15')
    _remplir(p, 0, type='pea', ouverture='2016-03-01')
    rep = _calculer(p)
    verifier(rep.status == 200 and rep.json().get('refus') and rep.json().get('error') == 'pea_avant_2018', 'PEA ancien non refusé : %s' % rep.text()[:300])
    _attendre(lambda: 'Enveloppe 1' in p.locator('dialog.d119-impot .d119-etat').inner_text() and 'Non couvert' in p.locator('dialog.d119-impot .d119-etat').inner_text(),
              'refus « Non couvert » rattaché à l’enveloppe 1')
    s.propre('Barème périmé et cas non couvert refusés')

    p.set_viewport_size({'width': 390, 'height': 1400})
    p.wait_for_timeout(400)
    _sans_defilement(p, 'impôt latent, 390 px')
    largeur = p.evaluate('() => { const d = document.querySelector("dialog.d119-impot"); return d ? d.getBoundingClientRect().right : 9999; }')
    verifier(largeur <= 391, 'la fenêtre déborde à 390 px (%s)' % largeur)
    s.capture(sortie / 'P119z-impot-390.png')
    p.keyboard.press('Escape')
    s.propre('Impôt latent à 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P119x', 'Agenda › « Placer mes tâches » : proposition sans écriture, rien de coché d’avance, échéance dépassée signalée, une ligne cochée '
             'réservée et reliée à sa tâche (1920, 390 px)', p119x_placer),
            ('P119y', 'Dossier › … › Carte mentale (Freeplane) : fichier .mm écrit dans le dossier, XML relu, copie téléchargée (1920, 390 px)', p119y_carte),
            ('P119z', 'Dossier › … › Impôt latent par enveloppe : détail avec articles, total, export tableur dans le dossier, barème périmé et cas non '
             'couvert refusés (1920, 390 px)', p119z_impot))
