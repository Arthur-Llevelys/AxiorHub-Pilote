"""5.6.119 (lot C, C3) : parcours P119m du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

1. Paramètres › Sources, fiche « Service-Public (DILA) » : licence et paternité affichées, « pas encore d'index », mise à jour depuis
   service-public.gouv.fr désactivée par défaut ; un chemin mal formé est refusé par un message lisible ;
2. import de deux fichiers FICTIFS déposés par le banc dans le stockage du cabinet (fiches au format ZIP de la DILA, annuaire au format
   ``.tar.bz2``) : chaque partie affiche sa date d'index, son fichier et son nombre d'éléments ;
3. dossier fictif, onglet Juridiction : bloc « Coordonnées de la juridiction » (index local) : type « Tribunal judiciaire », commune « Kervilac » → tribunal compétent avec adresse, téléphone, horaires, date de l'index et
   mention « Service-Public.gouv.fr / DILA » ;
4. 390 px sans défilement horizontal ; thème sombre ; captures ; aucune requête hors du banc.
"""
import io
import json
from pathlib import Path
import re
import tarfile
import uuid
import zipfile

import parcours_delai

ACTEUR = ('cabinet', 'administrateur')
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
CODE_BRUT = r'\b[a-z]+_[a-z_]+\b'
DC = 'http://purl.org/dc/elements/1.1/'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _fiches():
    flux = io.BytesIO()
    with zipfile.ZipFile(flux, 'w') as z:
        for ident, titre, texte in (('F1001', 'Carte de séjour fictive', 'Dépôt fictif en préfecture de Valbrune.'),
                                    ('F1002', 'Bail d’habitation fictif', 'Congé fictif du locataire.')):
            z.writestr(ident + '.xml', ('<?xml version="1.0" encoding="UTF-8"?><Publication xmlns:dc="%s" ID="%s"><dc:title>%s</dc:title>'
                                        '<dc:description>Fiche fictive.</dc:description><dc:date>modified 2026-11-02</dc:date><Texte><Paragraphe>%s</Paragraphe>'
                                        '</Texte></Publication>' % (DC, ident, titre, texte)).encode('utf-8'))
    return flux.getvalue()


def _annuaire():
    def service(ident, nom, type_, competence, insee, cp, commune):
        return {'id': ident, 'nom': nom, 'code_insee_commune': insee, 'date_modification': '23/10/2026 22:32:25',
                'url_service_public': 'https://lannuaire.service-public.gouv.fr/fictif/' + ident,
                'pivot': json.dumps([{'type_service_local': type_, 'code_insee_commune': competence}]),
                'adresse': json.dumps([{'type_adresse': 'Adresse', 'numero_voie': '1 place Fictive', 'code_postal': cp, 'nom_commune': commune}]),
                'telephone': json.dumps([{'valeur': '01 00 00 00 00', 'description': 'Accueil'}]),
                'plage_ouverture': json.dumps([{'nom_jour_debut': 'Lundi', 'nom_jour_fin': 'Vendredi', 'valeur_heure_debut_1': '09:00:00',
                                                'valeur_heure_fin_1': '12:00:00', 'valeur_heure_debut_2': '14:00:00', 'valeur_heure_fin_2': '16:30:00'}])}
    brut = json.dumps({'service': [service('tj-valbrune', 'Tribunal judiciaire de Valbrune', 'tgi', ['99901', '99902'], '99901', '99100', 'Valbrune'),
                                   service('mairie-kervilac', 'Mairie de Kervilac', 'mairie', ['99902'], '99902', '99200', 'Kervilac')]},
                      ensure_ascii=False).encode('utf-8')
    flux = io.BytesIO()
    with tarfile.open(fileobj=flux, mode='w:bz2') as t:
        info = tarfile.TarInfo('data.json')
        info.size = len(brut)
        t.addfile(info, io.BytesIO(brut))
    return flux.getvalue()


def _statiques():
    from agent import web440
    ajoutes = [k for k in ('/static/v56119-sources.css', '/static/v56119-service-public.js') if k not in web440.STATIC]
    web440.STATIC.update({'/static/v56119-sources.css': 'text/css', '/static/v56119-service-public.js': 'text/javascript'})
    return lambda: [web440.STATIC.pop(k, None) for k in ajoutes]


def _importer(s, chemin, date, etape):
    p = s.page
    carte = p.locator('#s119-service-public')
    form = carte.locator('form[data-m5632="admin/sources56119/service-public/importer"]')
    form.locator('input[name="chemin"]').fill(chemin)
    form.locator('input[name="date_fichier"]').fill(date)
    with p.expect_response(lambda r: '/service-public/importer' in r.url, timeout=int(30000 * parcours_delai.facteur())) as rep:
        form.locator('button[type="submit"]').click()
    corps = rep.value.json()
    verifier(rep.value.ok, 'import de %s refusé : %s' % (chemin, corps.get('message')))
    p.wait_for_timeout(int(900 * parcours_delai.facteur()))          # rechargement de la page par son script (600 ms)
    s.aller('/parametres?rubrique=recherche&etape=%s' % etape)


def p119m_service_public(banc, s):
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    depot = Path(banc.cloud) / 'Dossiers' / 'Sources'
    depot.mkdir(parents=True, exist_ok=True)
    (depot / 'vosdroits-latest.zip').write_bytes(_fiches())
    (depot / 'all_latest.tar.bz2').write_bytes(_annuaire())
    remettre = _statiques()
    try:
        # ------------------------------------------------------------------ 1. fiche Service-Public, refus lisible
        p.set_viewport_size({'width': 1440, 'height': 950})
        s.connecter()
        s.aller('/parametres?rubrique=recherche&etape=1')
        carte = p.locator('#s119-service-public')
        verifier(carte.count() == 1, 'fiche « Service-Public (DILA) » absente de Paramètres › Sources')
        texte = carte.inner_text()
        for attendu in ('Service-Public (DILA)', 'Licence Ouverte v2.0 (Etalab)', 'Service-Public.gouv.fr / DILA', 'pas encore d’index', 'désactivée',
                        'Autoriser la mise à jour', 'Importer ce fichier'):
            verifier(attendu in texte, 'fiche Service-Public : « %s » absent' % attendu)
        verifier(not re.search(CODE_BRUT, texte), 'code interne à l’écran : %s' % (re.findall(CODE_BRUT, texte)[:5],))
        form = carte.locator('form[data-m5632="admin/sources56119/service-public/importer"]')
        form.locator('input[name="chemin"]').fill('Dossiers/sans-barre.zip')
        with p.expect_response(lambda r: '/service-public/importer' in r.url, timeout=int(15000 * parcours_delai.facteur())) as rep:
            form.locator('button[type="submit"]').click()
        verifier(rep.value.status == 422, 'chemin mal formé : refus attendu (%d)' % rep.value.status)
        p.wait_for_function("(t) => document.querySelector('#s119-service-public').innerText.includes(t)", arg='Indiquez le chemin du fichier',
                            timeout=int(10000 * parcours_delai.facteur()))
        s.erreurs[:] = [x for x in s.erreurs if 'status of 422' not in x]   # seul le refus VOULU est écarté du contrôle de la console
        s.capture(sortie / 'P119m-fiche-1440.png')
        s.propre('Fiche Service-Public (1440 px)')

        # ------------------------------------------------------------------ 2. import des deux fichiers déposés
        _importer(s, '/Dossiers/Sources/all_latest.tar.bz2', '2026-12-01', 'import-1')
        _importer(s, '/Dossiers/Sources/vosdroits-latest.zip', '2026-12-02', 'import-2')
        texte = p.locator('#s119-service-public').inner_text()
        for attendu in ('Fiches pratiques : index du', '2 élément(s), fichier « vosdroits-latest.zip » du 2026-12-02',
                        'Annuaire de l’administration : index du', '2 élément(s), fichier « all_latest.tar.bz2 » du 2026-12-01'):
            verifier(attendu in texte, 'après import : « %s » absent (%r)' % (attendu, texte[:600]))
        s.propre('Import des fichiers déposés')

        # ------------------------------------------------------------------ 3. coordonnées de la juridiction dans un dossier
        with banc.desk() as d:
            from agent import dossiers5697 as D
            ident = D.creer(d, ACTEUR, {'titre': 'DURAND c/ KERVILAC', 'client': 'DURAND'}, uuid.uuid4().hex)['id']
        s.aller('/dossier?id=%s&vue=juridiction' % ident)
        p.wait_for_function('() => !!window.axiorhubServicePublic56119', timeout=int(10000 * parcours_delai.facteur()))
        verifier(p.locator('section.sp119-carte').count() == 1, '« Coordonnées de la juridiction » absent de l’onglet Juridiction')
        p.locator('section.sp119-carte').evaluate('n => { n.id = "p119m-juridiction"; }')
        p.locator('#p119m-juridiction input[name="commune"]').fill('Kervilac')
        zone = p.locator('#p119m-juridiction')
        verifier(zone.locator('select[name="type"]').input_value() == 'tgi', 'type « Tribunal judiciaire » non présélectionné')
        with p.expect_response(lambda r: '/service-public/trouver' in r.url, timeout=int(15000 * parcours_delai.facteur())) as rep:
            zone.locator('button[type="submit"]').click()
        verifier(rep.value.ok, 'recherche refusée : %s' % rep.value.text()[:200])
        p.wait_for_selector('#p119m-juridiction .sp119-service', timeout=int(10000 * parcours_delai.facteur()))
        texte = zone.inner_text()
        for attendu in ('Tribunal judiciaire de Valbrune', '1 place Fictive, 99100 Valbrune', 'Téléphone : 01 00 00 00 00 (Accueil)',
                        'Lundi – Vendredi : 09:00–12:00, 14:00–16:30', 'Index du', 'Service-Public.gouv.fr / DILA', 'all_latest.tar.bz2'):
            verifier(attendu in texte, 'coordonnées : « %s » absent (%r)' % (attendu, texte[:600]))
        lien = zone.locator('a:has-text("Fiche sur l’annuaire officiel")')
        verifier(lien.count() == 1 and lien.get_attribute('rel') == 'noopener noreferrer', 'lien vers l’annuaire officiel')
        zone.scroll_into_view_if_needed()
        s.capture(sortie / 'P119m-juridiction-1440.png')
        s.propre('Coordonnées de la juridiction (1440 px)')

        # ------------------------------------------------------------------ 4. 390 px, thème sombre
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(300)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (coordonnées de la juridiction)')
        s.capture(sortie / 'P119m-juridiction-390.png')
        s.aller('/parametres?rubrique=recherche&etape=2')
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (Paramètres › Sources)')
        p.locator('#s119-service-public').scroll_into_view_if_needed()
        s.capture(sortie / 'P119m-fiche-390.png')
        p.emulate_media(color_scheme='dark')
        p.set_viewport_size({'width': 1440, 'height': 950})
        s.aller('/parametres?rubrique=recherche&etape=3')
        p.locator('#s119-service-public').scroll_into_view_if_needed()
        s.capture(sortie / 'P119m-fiche-sombre.png')
        p.emulate_media(color_scheme='light')
        s.propre('Service-Public : 390 px et sombre')
    finally:
        remettre()


PARCOURS = (('P119m', 'Service-Public et Annuaire : fiche des Paramètres (licence, désactivée), import de fichiers déposés, coordonnées de la '
             'juridiction dans un dossier, 390 px, sombre', p119m_service_public),)
