"""5.6.119 (lot C, C3) : fiches Service-Public et Annuaire de l'administration en index local.

Petit jeu FICTIF au format de la DILA (fiches XML ``Publication`` dans une archive ZIP ; base locale de l'annuaire en JSON dans une archive
``.tar.bz2``), construit dans l'essai : aucun fichier de la DILA, aucun téléchargement réel (fausse fonction de téléchargement, faux lecteur
du stockage). Données fictives (Valbrune, KERVILAC, numéros inventés). Toute connexion réseau fait échouer l'essai.
"""
import io
import json
from pathlib import Path
import socket
import tarfile
import unittest
from unittest.mock import patch
import zipfile

from agent import service_public56119 as SP
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx

ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
DC = 'http://purl.org/dc/elements/1.1/'


def _pas_de_reseau(self, adresse):
    raise AssertionError('aucun appel réseau réel dans ces essais : ' + str(adresse))


def fiche(ident, titre, texte, dtd=False, date='2026-11-02'):
    entete = '<!DOCTYPE Publication [<!ENTITY x "y">]>' if dtd else ''
    return ('<?xml version="1.0" encoding="UTF-8"?>%s<Publication xmlns:dc="%s" ID="%s" type="Fiche d\'information" '
            'spUrl="https://www.service-public.gouv.fr/particuliers/vosdroits/%s"><dc:title>%s</dc:title><dc:description>Description fictive de %s.</dc:description>'
            '<dc:date>modified %s</dc:date><Introduction><Paragraphe>Introduction fictive.</Paragraphe></Introduction>'
            '<Texte><Paragraphe>%s</Paragraphe></Texte></Publication>' % (entete, DC, ident, ident, titre, titre, date, texte)).encode('utf-8')


def archive_fiches(dtd=False, chemin_sortant=False):
    flux = io.BytesIO()
    with zipfile.ZipFile(flux, 'w') as z:
        z.writestr('F1001.xml', fiche('F1001', 'Carte de séjour fictive', 'Le demandeur fictif dépose un dossier en préfecture de Valbrune.'))
        z.writestr('F1002.xml', fiche('F1002', 'Bail d’habitation fictif', 'Le locataire fictif donne congé avec un préavis.', dtd=dtd))
        z.writestr('N100.xml', b'<?xml version="1.0"?><Publication ID="N100"><Texte>Dossier fictif.</Texte></Publication>')
        z.writestr('arborescence.xml', b'<?xml version="1.0"?><Arborescence/>')
        if chemin_sortant:
            z.writestr('../evasion.xml', fiche('F1003', 'Évasion', 'Texte.'))
    return flux.getvalue()


def service(ident, nom, type_, competence, commune_insee, code_postal, commune, chaines=True):
    r = {'id': ident, 'nom': nom, 'code_insee_commune': commune_insee, 'date_modification': '23/10/2026 22:32:25',
         'url_service_public': 'https://lannuaire.service-public.gouv.fr/fictif/%s' % ident,
         'pivot': [{'type_service_local': type_, 'code_insee_commune': competence}],
         'adresse': [{'type_adresse': 'Adresse', 'complement1': '', 'numero_voie': '1 place Fictive', 'code_postal': code_postal, 'nom_commune': commune}],
         'telephone': [{'valeur': '01 00 00 00 00', 'description': 'Accueil'}],
         'plage_ouverture': [{'nom_jour_debut': 'Lundi', 'nom_jour_fin': 'Vendredi', 'valeur_heure_debut_1': '09:00:00', 'valeur_heure_fin_1': '12:00:00',
                              'valeur_heure_debut_2': '14:00:00', 'valeur_heure_fin_2': '16:30:00', 'commentaire': ''}],
         'site_internet': [{'libelle': '', 'valeur': 'https://www.example.test/%s' % ident}], 'adresse_courriel': ['greffe@example.test']}
    if chaines:   # forme de la base locale v4 : listes encodées en JSON dans des chaînes
        for k in ('pivot', 'adresse', 'telephone', 'plage_ouverture', 'site_internet'):
            r[k] = json.dumps(r[k], ensure_ascii=False)
    return r


SERVICES = [service('tj-valbrune', 'Tribunal judiciaire de Valbrune', 'tgi', ['99901', '99902'], '99901', '99100', 'Valbrune'),
            service('pref-valbrune', 'Préfecture de Valbrune', 'prefecture', ['99901', '99902', '99903'], '99901', '99100', 'Valbrune', chaines=False),
            service('mairie-kervilac', 'Mairie de Kervilac', 'mairie', ['99902'], '99902', '99200', 'Kervilac')]


def archive_annuaire(services=SERVICES, sortant=False):
    flux = io.BytesIO()
    with tarfile.open(fileobj=flux, mode='w:bz2') as t:
        brut = json.dumps({'service': services}, ensure_ascii=False).encode('utf-8')
        info = tarfile.TarInfo(('../' if sortant else '') + 'data.json')
        info.size = len(brut)
        t.addfile(info, io.BytesIO(brut))
    return flux.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        p = patch.object(socket.socket, 'connect', _pas_de_reseau)
        p.start()
        self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.depots = {'/Administration/vosdroits-latest.zip': archive_fiches(), '/Administration/all_latest.tar.bz2': archive_annuaire()}

    def lecteur(self, chemin, maximum):
        if chemin not in self.depots:
            raise Stop('fichier_absent')
        return self.depots[chemin]

    def importer(self, chemin, date='2026-12-01', role=ADMIN):
        return SP.importer_fichier(self.d, *role, chemin, date, lecteur=self.lecteur)

    def strict(self, valeur=True):
        p = patch('agent.selection_sources5697.local_strict', lambda desk: valeur)
        p.start()
        self.addCleanup(p.stop)


class Fiches(Base):
    def test_S01_import_recherche_lecture_et_mention(self):
        with self.assertRaises(Stop) as ex:
            SP.rechercher_fiche(self.d, 'séjour')
        self.assertEqual(str(ex.exception), 'index_absent')
        etat = self.importer('/Administration/vosdroits-latest.zip')
        self.assertEqual(etat['fiches']['nombre'], 2)                                  # N100 et l'arborescence ignorés
        self.assertIsNone(etat['annuaire'])
        out = SP.rechercher_fiche(self.d, 'carte de séjour')
        self.assertEqual([r['id'] for r in out['resultats']], ['F1001'])
        self.assertIn('Service-Public.gouv.fr / DILA', out['mention'])
        self.assertIn('vosdroits-latest.zip', out['mention'])
        self.assertIn('2026-12-01', out['mention'])
        self.assertIn('Licence Ouverte v2.0', out['mention'])
        lu = SP.lire_fiche(self.d, 'f1001')
        self.assertIn('préfecture de Valbrune', lu['texte'])
        self.assertEqual((lu['lien'], lu['maj']), ('https://www.service-public.gouv.fr/particuliers/vosdroits/F1001', '2026-11-02'))
        with self.assertRaises(Stop):
            SP.lire_fiche(self.d, 'F9999')

    def test_S02_dtd_refusee_index_precedent_conserve(self):
        self.importer('/Administration/vosdroits-latest.zip')
        avant = SP.etat_index(self.d)
        self.depots['/Administration/vosdroits-latest.zip'] = archive_fiches(dtd=True)
        with self.assertRaises(Stop) as ex:
            self.importer('/Administration/vosdroits-latest.zip', '2026-12-05')
        self.assertEqual(str(ex.exception), 'xml_dtd_refusee')
        self.assertEqual(SP.etat_index(self.d), avant)
        self.assertEqual(SP.rechercher_fiche(self.d, 'bail habitation')['resultats'][0]['id'], 'F1002')
        self.depots['/Administration/vosdroits-latest.zip'] = archive_fiches(chemin_sortant=True)
        with self.assertRaises(Stop) as ex:
            self.importer('/Administration/vosdroits-latest.zip')
        self.assertEqual(str(ex.exception), 'archive_chemin_refuse')
        self.depots['/Administration/vide.zip'] = b'PK\x05\x06' + b'\x00' * 18
        with self.assertRaises(Stop) as ex:
            self.importer('/Administration/vide.zip')
        self.assertEqual(str(ex.exception), 'index_vide')
        self.assertEqual(SP.etat_index(self.d), avant)
        self.assertIn('Dernière mise à jour échouée', SP.section_html(self.d))
        dossier = Path(self.d.c['state_dir']) / SP.RACINE
        self.assertLessEqual(len(list(dossier.glob('index-*.sqlite3'))), 2)          # l'actif et le précédent seulement

    def test_S03_import_reserve_et_chemins(self):
        with self.assertRaises(Stop) as ex:
            self.importer('/Administration/vosdroits-latest.zip', role=AVOCAT)
        self.assertEqual(str(ex.exception), 'role_insuffisant')
        for chemin, code in (('Administration/x.zip', 'chemin_invalide'), ('/Administration/absent.zip', 'fichier_introuvable'),
                             ('/Administration/notes.docx', 'archive_invalide')):
            with self.assertRaises(Stop) as ex:
                self.importer(chemin)
            self.assertEqual(str(ex.exception), code, chemin)
            self.assertTrue(SP.message(code) and SP.message(code) != 'Action impossible.')


class Annuaire(Base):
    def test_S04_trouver_service_par_competence_nom_et_code_postal(self):
        self.importer('/Administration/all_latest.tar.bz2')
        out = SP.trouver_service(self.d, 'tgi', '99902')                             # Kervilac relève du tribunal de Valbrune
        self.assertEqual([r['nom'] for r in out['resultats']], ['Tribunal judiciaire de Valbrune'])
        tj = out['resultats'][0]
        self.assertEqual(tj['adresse'], '1 place Fictive, 99100 Valbrune')
        self.assertEqual(tj['telephones'], ['01 00 00 00 00 (Accueil)'])
        self.assertEqual(tj['horaires'], ['Lundi – Vendredi : 09:00–12:00, 14:00–16:30'])
        self.assertTrue(tj['lien'].startswith('https://lannuaire.service-public.gouv.fr/'))
        self.assertIn('all_latest.tar.bz2', out['mention'])
        self.assertTrue(out['index_du'])
        self.assertEqual([r['nom'] for r in SP.trouver_service(self.d, 'prefecture', 'Kervilac')['resultats']], ['Préfecture de Valbrune'])
        self.assertEqual([r['nom'] for r in SP.trouver_service(self.d, 'tgi', '99100')['resultats']], ['Tribunal judiciaire de Valbrune'])
        self.assertEqual(SP.trouver_service(self.d, 'caf', '99901')['resultats'], [])
        for args, code in ((('inconnu', '99901'), 'type_service_inconnu'), (('tgi', ''), 'commune_invalide')):
            with self.assertRaises(Stop) as ex:
                SP.trouver_service(self.d, *args)
            self.assertEqual(str(ex.exception), code)

    def test_S05_parties_independantes_et_archive_sortante(self):
        self.importer('/Administration/vosdroits-latest.zip')
        self.importer('/Administration/all_latest.tar.bz2')
        etat = SP.etat_index(self.d)
        self.assertEqual((etat['fiches']['nombre'], etat['annuaire']['nombre']), (2, 3))   # l'annuaire n'efface pas les fiches
        self.depots['/Administration/all_latest.tar.bz2'] = archive_annuaire(sortant=True)
        with self.assertRaises(Stop) as ex:
            self.importer('/Administration/all_latest.tar.bz2')
        self.assertEqual(str(ex.exception), 'archive_chemin_refuse')
        self.assertEqual(SP.etat_index(self.d), etat)


class Telechargement(Base):
    def test_S06_desactive_par_defaut_local_strict_puis_hote_officiel(self):
        urls = []

        def faux(url, maximum):
            urls.append(url)
            return archive_annuaire()
        with self.assertRaises(Stop) as ex:
            SP.mettre_a_jour(self.d, *ADMIN, 'annuaire', telecharger=faux)
        self.assertEqual(str(ex.exception), 'telechargement_desactive')
        with self.assertRaises(Stop):
            SP.autoriser_telechargement(self.d, *AVOCAT, True)
        SP.autoriser_telechargement(self.d, *ADMIN, True)
        etat = SP.mettre_a_jour(self.d, *ADMIN, 'annuaire', telecharger=faux)
        self.assertEqual(urls, ['https://lecomarquage.service-public.gouv.fr/donnees_locales_v4/all_latest.tar.bz2'])
        self.assertEqual((etat['annuaire']['origine'], etat['annuaire']['fichier']), ('telechargement', 'all_latest.tar.bz2'))

        def panne(url, maximum):
            raise Stop('delai_http_depasse')
        with self.assertRaises(Stop) as ex:
            SP.mettre_a_jour(self.d, *ADMIN, 'annuaire', telecharger=panne)
        self.assertEqual(str(ex.exception), 'source_indisponible')
        self.assertEqual(SP.etat_index(self.d), etat)
        self.strict()
        with self.assertRaises(Stop) as ex:
            SP.mettre_a_jour(self.d, *ADMIN, 'annuaire', telecharger=faux)
        self.assertEqual(str(ex.exception), 'mode_local_strict')
        self.assertEqual(len(urls), 1)
        self.assertIn('Bloqué : mode local strict', SP.section_html(self.d))


class Ecrans(Base):
    def test_S07_fiche_parametres_routes_et_composant(self):
        html = SP.section_html(self.d)
        for attendu in ('Service-Public (DILA)', 'Licence Ouverte v2.0 (Etalab)', 'désactivée', 'Autoriser la mise à jour', 'Importer ce fichier',
                        'pas encore d’index'):
            self.assertIn(attendu, html)
        out = SP.api_admin(self.d, 'admin/sources56119/service-public/telechargement', {'on': '1'}, *AVOCAT)
        self.assertEqual(out['status'], '403 Forbidden')
        self.assertEqual(json.loads(out['body'])['message'], SP.MESSAGES['role_insuffisant'])
        out = SP.api_lecture(self.d, 'sources56119/service-public/trouver', {'type': 'tgi', 'commune': '99901'})
        self.assertEqual(json.loads(out['body'])['message'], SP.MESSAGES['index_absent'])
        self.importer('/Administration/all_latest.tar.bz2')
        out = SP.api_lecture(self.d, 'sources56119/service-public/trouver', {'type': 'tgi', 'commune': '99901'})
        self.assertEqual(json.loads(out['body'])['resultats'][0]['nom'], 'Tribunal judiciaire de Valbrune')
        composant = SP.composant_html('/p', 'DOS-001', 'Valbrune')
        self.assertIn('src="/p/static/v56119-service-public.js"', composant)
        self.assertIn('data-sp119', composant)
        self.assertIn('<option value="tgi" selected>Tribunal judiciaire</option>', composant)
        self.assertIn('Coordonnées de la juridiction', composant)
        from agent import web440
        with patch.dict(web440.STATIC, {'/static/v56119-service-public.js': 'text/javascript', '/static/v56119-sources.css': 'text/css'}):
            bloc = SP.montage_fiche(self.d, ADMIN, '/p', {'id': 'DOS-001'})
        self.assertIn('Index local de l’annuaire du', bloc)                          # onglet Juridiction du dossier
        with patch.dict(web440.STATIC, {}, clear=False):
            web440.STATIC.pop('/static/v56119-service-public.js', None)
            self.assertEqual(SP.montage_fiche(self.d, ADMIN, '/p', {'id': 'DOS-001'}), '')   # script non servi : bloc absent
        self.assertIn('Annuaire de l’administration : index du', SP.section_html(self.d).replace('</strong> : index du', ' : index du'))


if __name__ == '__main__':
    unittest.main()
