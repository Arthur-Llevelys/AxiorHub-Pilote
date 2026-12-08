"""5.6.118 (lot P1, P3) : outil commun « Convertir » (Pandoc, LibreOffice, PDF → texte et structure) et Pandoc téléchargé à la demande.

Pandoc SIMULÉ (``tests/faux_pandoc56118.py`` : même ligne de commande, conversion du texte seulement) ; LibreOffice simulé (PDF de texte du
logiciel, ``pieces56117.pdf_texte``) ; téléchargement simulé (aucun réseau : ``urllib.request.urlopen`` et la passerelle des sorties sont
remplacés). Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test).
"""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import test_v56103_fichiers as T
from agent import conversion56118 as C, explorateur56117 as X, fichiers56103 as F, pandoc56118 as P
from agent.common import Stop

RACINE = Path(__file__).resolve().parent.parent
FAUX = [sys.executable, '-I', str(RACINE / 'tests' / 'faux_pandoc56118.py')]
TEXTE = ('Convention d’honoraires entre DURAND et le cabinet', 'Le dossier DOS-001 oppose DURAND à la société KERVILAC devant le tribunal.',
         'Les honoraires forfaitaires sont fixés à mille deux cents euros hors taxes.')


def docx(*paras):
    import faux_pandoc56118
    return faux_pandoc56118.docx(paras or TEXTE)


def pdf_texte(*paras):
    from agent.pieces56117 import pdf_texte as fabriquer
    return fabriquer([(False, 11.0, p) for p in (paras or TEXTE)])


def faux_libreoffice(desk, raw, source):
    """LibreOffice simulé : le texte du document Word mis dans un PDF de texte (le contrôle relit ce PDF)."""
    import faux_pandoc56118
    return pdf_texte(*faux_pandoc56118.paragraphes(raw, source))


class PandocSimule(unittest.TestCase):
    def setUp(self):
        p = patch.object(P, 'COMMANDE_ESSAI', FAUX)
        p.start()
        self.addCleanup(p.stop)


# ================================================================================================ P1 : catalogue figé de Pandoc
class Catalogue(unittest.TestCase):
    def test_publication_officielle_3_14_figee_par_plateforme(self):
        self.assertEqual(P.VERSION, '3.14')
        self.assertEqual(P.PUBLICATION, 'https://github.com/jgm/pandoc/releases/download/3.14/')
        self.assertEqual(set(P.CATALOGUE), {'windows-x86_64', 'macos-arm64', 'macos-x86_64', 'linux-x86_64'})
        attendu = {'windows-x86_64': ('pandoc-3.14-windows-x86_64.zip', 43614099, '0144b96e8c7b023fd382ec5ef5bdc475e873f1019d6fa72502492df2c9a94a3b'),
                   'macos-arm64': ('pandoc-3.14-arm64-macOS.zip', 43712865, '58d6593884fec9d4424b641b92503c316d9c36decb2891ff8d73ae74dd3b6304'),
                   'macos-x86_64': ('pandoc-3.14-x86_64-macOS.zip', 27490795, '891708579061e7b1c1a6ce0df30ebb3cb2b6d0ca045ed3c8554ab830c1e0c270'),
                   'linux-x86_64': ('pandoc-3.14-linux-amd64.tar.gz', 36635549, 'c5f4720cdefb3f7bdc5d07202ef579feef0d1370773c873804dd8fdaa8c4f1b8')}
        for cle, v in P.CATALOGUE.items():
            self.assertEqual((v['fichier'], v['taille'], v['sha256']), attendu[cle])
            self.assertTrue(v['membre'].endswith(('/pandoc', '/pandoc.exe')))
            self.assertGreater(v['taille_programme'], 100_000_000)
        self.assertEqual(P.LICENCE, 'GPL-2.0-or-later')
        self.assertTrue(all(h.endswith(('github.com', 'githubusercontent.com')) for h in P.HOTES))

    def test_dockerfile_installe_la_meme_publication_avec_controle_sha256(self):
        texte = (RACINE / 'docker' / 'Dockerfile').read_text(encoding='utf-8')
        v = P.CATALOGUE['linux-x86_64']
        self.assertIn('https://github.com/jgm/pandoc/releases/download/3.14/$f', texte)
        self.assertIn('f=%s; s=%s' % (v['fichier'], v['sha256']), texte)
        self.assertIn('sha256sum -c', texte)

    def test_plateforme(self):
        with patch.object(P.sys, 'platform', 'win32'), patch.object(P.platform, 'machine', return_value='AMD64'):
            self.assertEqual(P.plateforme(), 'windows-x86_64')
        with patch.object(P.sys, 'platform', 'darwin'), patch.object(P.platform, 'machine', return_value='arm64'):
            self.assertEqual(P.plateforme(), 'macos-arm64')
        with patch.object(P.sys, 'platform', 'darwin'), patch.object(P.platform, 'machine', return_value='x86_64'):
            self.assertEqual(P.plateforme(), 'macos-x86_64')
        with patch.object(P.sys, 'platform', 'linux'), patch.object(P.platform, 'machine', return_value='aarch64'):
            self.assertIsNone(P.plateforme())


class FausseReponse(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(data)
        self.url = url

    def geturl(self):
        return self.url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class Installation(T.Base):
    """Téléchargement à la demande (administrateur), en file, empreinte contrôlée, programme seul extrait ; « Retirer » sur clic."""

    def archive(self, programme=b'MZ-pandoc-fictif', lien=False):
        tampon = io.BytesIO()
        with zipfile.ZipFile(tampon, 'w') as z:
            z.writestr('pandoc-3.14/COPYRIGHT.txt', 'Copyright (C) John MacFarlane (avis fictif de test)')
            info = zipfile.ZipInfo('pandoc-3.14/pandoc.exe')
            if lien:
                info.external_attr = (0o120755 << 16)
            z.writestr(info, programme)
            z.writestr('pandoc-3.14/autre.exe', b'jamais extrait')
        raw = tampon.getvalue()
        entree = dict(P.CATALOGUE['windows-x86_64'], taille=len(raw), sha256=hashlib.sha256(raw).hexdigest(), taille_programme=len(programme))
        return raw, entree

    def servir(self, raw, hote='https://release-assets.githubusercontent.com/'):
        appels = []

        def urlopen(req, timeout=None):
            appels.append(req.full_url)
            return FausseReponse(raw, hote + 'x')
        return urlopen, appels

    def test_administrateur_seul_travail_en_file_puis_programme_seul_extrait(self):
        raw, entree = self.archive()
        with patch.dict(P.CATALOGUE, {'windows-x86_64': entree}), patch.object(P, 'plateforme', return_value='windows-x86_64'):
            with self.assertRaises(Stop) as ex:
                P.demander(self.desk, *T.DURAND)
            self.assertEqual(str(ex.exception), 'role_insuffisant')
            out = P.demander(self.desk, *T.ADMIN)
            self.assertIn('mis en file', out['message'])
            job = self.desk.db.execute("SELECT kind, status FROM jobs WHERE id=?", (out['job'],)).fetchone()
            self.assertEqual((job['kind'], job['status']), ('pandoc56118', 'pending'))
            with self.assertRaises(Stop) as ex:
                P.demander(self.desk, *T.ADMIN)
            self.assertEqual(str(ex.exception), 'installation_pandoc_en_cours')
            urlopen, appels = self.servir(raw)
            sorties = []
            with patch('urllib.request.urlopen', urlopen), patch('agent.passerelle5689.presenter', lambda *a, **k: sorties.append(a)):
                P.job(self.desk, {'cle': 'windows-x86_64'})
            self.assertEqual(appels, [P.PUBLICATION + entree['fichier']])
            self.assertEqual(len(sorties), 1)                                  # présenté à la passerelle des sorties
            d = P.racine(self.desk) / 'windows-x86_64'
            self.assertTrue(P.installe(self.desk, 'windows-x86_64'))
            self.assertEqual((d / 'pandoc.exe').read_bytes(), b'MZ-pandoc-fictif')
            self.assertTrue((d / 'COPYRIGHT.txt').is_file())                   # avis de droits d'auteur conservé
            self.assertFalse((d / 'autre.exe').exists())                       # rien d'autre n'est extrait
            self.assertFalse(list(d.glob('*.part')))                           # archive de travail retirée
            self.assertEqual(P.executable(self.desk), str(d / 'pandoc.exe'))
            with self.assertRaises(Stop):
                P.retirer(self.desk, *T.DURAND)
            P.retirer(self.desk, *T.ADMIN)
            self.assertFalse(P.installe(self.desk, 'windows-x86_64'))

    def test_empreinte_fausse_redirection_ou_lien_symbolique_rien_d_installe(self):
        raw, entree = self.archive()
        with patch.dict(P.CATALOGUE, {'windows-x86_64': dict(entree, sha256='0' * 64)}), patch('agent.passerelle5689.presenter', lambda *a, **k: None):
            urlopen, _ = self.servir(raw)
            with patch('urllib.request.urlopen', urlopen), self.assertRaises(Stop) as ex:
                P.job(self.desk, {'cle': 'windows-x86_64'})
            self.assertEqual(str(ex.exception), 'empreinte_pandoc_differente')
        with patch.dict(P.CATALOGUE, {'windows-x86_64': entree}), patch('agent.passerelle5689.presenter', lambda *a, **k: None):
            urlopen, _ = self.servir(raw, hote='https://zorval.example.test/')
            with patch('urllib.request.urlopen', urlopen), self.assertRaises(Stop) as ex:
                P.job(self.desk, {'cle': 'windows-x86_64'})
            self.assertEqual(str(ex.exception), 'redirection_refusee')
        raw, entree = self.archive(lien=True)
        with patch.dict(P.CATALOGUE, {'windows-x86_64': entree}), patch('agent.passerelle5689.presenter', lambda *a, **k: None):
            urlopen, _ = self.servir(raw)
            with patch('urllib.request.urlopen', urlopen), self.assertRaises(Stop) as ex:
                P.job(self.desk, {'cle': 'windows-x86_64'})
            self.assertEqual(str(ex.exception), 'archive_pandoc_inattendue')
        self.assertFalse(P.installe(self.desk, 'windows-x86_64'))
        self.assertEqual((self.desk.settings('pandoc56118:travail', None) or {}).get('etat'), 'echec')

    def test_mode_local_strict_github_doit_etre_admis(self):
        with patch.object(P, '_local_strict', return_value=True), patch.object(P, 'github_admis', return_value=False), \
                patch.object(P, 'plateforme', return_value='windows-x86_64'), patch.object(P, 'executable', return_value=None):
            with self.assertRaises(Stop) as ex:
                P.demander(self.desk, *T.ADMIN)
            self.assertEqual(str(ex.exception), 'github_non_admis_mode_local_strict')
            self.assertIn('Mode local strict', C.section_html(self.desk, '/p', 'administrateur'))
        with patch.object(P, '_local_strict', return_value=True), patch.object(P, 'github_admis', return_value=True):
            self.assertEqual(P.telechargement_permis(self.desk), (True, ''))

    def test_section_parametres_et_routes(self):
        with patch.object(P, 'plateforme', return_value='windows-x86_64'), patch.object(P, 'executable', return_value=None), \
                patch.object(P, '_local_strict', return_value=False):
            admin = C.section_html(self.desk, '/p', 'administrateur')
            self.assertIn('data-p118-pandoc="installer"', admin)
            self.assertIn('Installer Pandoc 3.14', admin)
            avocat = C.section_html(self.desk, '/p', 'avocat')
            self.assertNotIn('data-p118-pandoc', avocat)
        self.assertTrue(C.allowed('administrateur', 'POST', 'm56118/conversions/pandoc/installer'))
        self.assertFalse(C.allowed('avocat', 'POST', 'm56118/conversions/pandoc/installer'))
        self.assertTrue(C.allowed('assistant', 'GET', 'm56118/conversions/etat'))
        from agent import desk as D, web
        for job in ('pandoc56118', 'archive56118'):
            self.assertIn(job, D.JOBS)
            self.assertIn(job, D.USER_JOBS)
            self.assertIn(job, web.JOB_LABELS)


# ================================================================================================ P1 : lancement sûr de Pandoc
class LancementSur(T.Base):
    def test_ligne_de_commande_fermee_sans_filtre_ni_reseau(self):
        vus = []

        def faux_run(args, timeout, limits=None, **kw):
            vus.append((args, timeout, kw))
            Path(args[args.index('-o') + 1]).write_bytes(b'# texte')

            class R:
                returncode = 0
            return R()
        with patch.object(P, 'executable', return_value='/opt/pandoc'), patch('agent.portable.run_tool', faux_run):
            P.lancer(self.desk, b'# Titre DURAND', 'markdown', 'html', extra=('--standalone',))
        args, timeout, kw = vus[0]
        self.assertEqual(args[:4], ['/opt/pandoc', '+RTS', '-M' + P.MEMOIRE, '-RTS'])
        self.assertIn('--sandbox', args)
        self.assertTrue(any(a.startswith('--data-dir=') for a in args))
        self.assertEqual(args[args.index('-f') + 1], 'markdown-raw_html-raw_tex-raw_attribute')   # HTML brut d'un Markdown jamais recopié
        for interdit in ('--filter', '--lua-filter', '--extract-media', '--defaults', '-F', '-L'):
            self.assertNotIn(interdit, args)
        self.assertEqual(timeout, P.DELAI)
        self.assertTrue(Path(kw['cwd']).name.startswith('axiorhub-pandoc-'))
        with self.assertRaises(Stop):
            P.lancer(self.desk, b'x', 'markdown', 'html', extra=('--lua-filter=piege.lua',))
        with self.assertRaises(Stop):
            P.lancer(self.desk, b'x', 'pdf', 'docx')                      # Pandoc ne lit pas le PDF
        with patch.object(P, 'ENTREE_MAX', 3), self.assertRaises(Stop):
            P.lancer(self.desk, b'trop long', 'markdown', 'html')

    def test_delai_depasse_et_absence(self):
        import subprocess

        def lent(*a, **k):
            raise subprocess.TimeoutExpired('pandoc', 1)
        with patch.object(P, 'executable', return_value='/opt/pandoc'), patch('agent.portable.run_tool', lent), self.assertRaises(Stop) as ex:
            P.lancer(self.desk, b'# x', 'markdown', 'docx')
        self.assertEqual(str(ex.exception), 'conversion_delai_depasse')
        with patch.object(P, 'executable', return_value=None), self.assertRaises(Stop) as ex:
            P.lancer(self.desk, b'# x', 'markdown', 'docx')
        self.assertEqual(str(ex.exception), 'pandoc_absent')


# ================================================================================================ P1 : conversions et contrôle
class Conversions(PandocSimule, T.Base):
    def setUp(self):
        T.Base.setUp(self)
        PandocSimule.setUp(self)

    def test_choix_du_format_liste_fermee_et_outil_choisi_par_le_code(self):
        self.assertEqual(C.valider_choix('{"format": "md"}'), 'md')
        for mauvais in ('{"format": "exe"}', '{"format": "md", "outil": "pandoc --lua-filter x"}', 'pas du json', '["md"]'):
            with self.assertRaises(Stop):
                C.valider_choix(mauvais)
        self.assertEqual(C.detecter('Convertis ce document en Markdown'), 'md')
        self.assertEqual(C.detecter('Peux-tu convertir la note DURAND en Word ?'), 'docx')
        self.assertEqual(C.detecter('Transforme ce PDF en document ODT'), 'odt')
        self.assertIsNone(C.detecter('Prépare un courrier à MARTIN au format PDF'))   # une rédaction n'est pas une conversion
        self.assertIsNone(C.detecter('Convertis les montants en euros'))
        self.assertEqual(C.outil('docx', 'md'), 'pandoc')
        self.assertEqual(C.outil('docx', 'pdf'), 'libreoffice')
        self.assertEqual(C.outil('md', 'pdf'), 'pandoc+libreoffice')
        self.assertEqual(C.outil('pdf', 'docx'), 'lecture_pdf+pandoc')
        with self.assertRaises(Stop):
            C.outil('docx', 'docx')

    def test_aller_retour_word_markdown_word_et_odt_html_rtf(self):
        brut = docx()
        md = C.convertir_octets(self.desk, brut, 'Note DURAND.docx', 'md')
        self.assertEqual((md['nom'], md['outil'], md['controle']['etat']), ('Note DURAND.md', 'pandoc', 'verifie'))
        self.assertIn('KERVILAC', md['octets'].decode('utf-8'))
        retour = C.convertir_octets(self.desk, md['octets'], 'Note DURAND.md', 'docx')
        self.assertEqual(retour['controle']['etat'], 'verifie')
        self.assertEqual(retour['controle']['couverture'], 1.0)
        for cible in ('odt', 'html', 'rtf'):
            r = C.convertir_octets(self.desk, brut, 'Note DURAND.docx', cible)
            self.assertEqual(r['controle']['etat'], 'verifie', cible)
            r2 = C.convertir_octets(self.desk, r['octets'], 'Note DURAND.' + cible, 'docx')
            self.assertEqual(r2['controle']['etat'], 'verifie', cible)
        self.assertIn('images', C.convertir_octets(self.desk, brut, 'Note.docx', 'html')['message'])

    def test_html_venu_d_un_markdown_jamais_recopie(self):
        r = C.convertir_octets(self.desk, '# Note\n\nTexte DURAND.\n\n<script>alert(1)</script>\n'.encode(), 'Note.md', 'html')
        self.assertNotIn(b'<script', r['octets'])

    def test_word_vers_pdf_par_libreoffice_rouvert_et_controle(self):
        with patch.object(C, '_vers_pdf', faux_libreoffice):
            r = C.convertir_octets(self.desk, docx(), 'Convention.docx', 'pdf')
        self.assertTrue(r['octets'].startswith(b'%PDF-'))
        self.assertEqual((r['outil'], r['controle']['etat']), ('libreoffice', 'verifie'))
        with patch.object(C, '_vers_pdf', faux_libreoffice):
            r = C.convertir_octets(self.desk, '# Note ZORVAL\n\nLe dossier DOS-001 est suivi par MARTIN.'.encode(), 'Note.md', 'pdf')
        self.assertEqual(r['outil'], 'pandoc+libreoffice')
        with patch('agent.portable.which', return_value=None), self.assertRaises(Stop) as ex:
            C.convertir_octets(self.desk, docx(), 'Convention.docx', 'pdf')
        self.assertEqual(str(ex.exception), 'conversion_indisponible')

    def test_pdf_vers_word_texte_et_structure_seulement_avec_avertissement(self):
        r = C.convertir_octets(self.desk, pdf_texte(), 'Assignation KERVILAC.pdf', 'docx')
        self.assertEqual(r['nom'], 'Assignation KERVILAC (à relire).docx')
        self.assertTrue(r['a_relire'])
        self.assertIn(C.AVERTISSEMENT_PDF, r['avertissements'])
        self.assertEqual(r['controle']['etat'], 'verifie')
        with patch.object(P, 'COMMANDE_ESSAI', None), patch.object(P, 'executable', return_value=None):
            r = C.convertir_octets(self.desk, pdf_texte(), 'Assignation KERVILAC.pdf', 'docx')   # sans Pandoc : document Word simple
            self.assertEqual(r['outil'], 'lecture_pdf+word_simple')
            self.assertEqual(r['controle']['etat'], 'verifie')
            with self.assertRaises(Stop) as ex:
                C.convertir_octets(self.desk, pdf_texte(), 'Assignation.pdf', 'md')
            self.assertEqual(str(ex.exception), 'pandoc_absent')

    def test_pdf_scanne_passe_par_l_ocr_existant(self):
        appels = []

        def pages(raw, nom, cfg):
            appels.append(cfg.get('ocr'))
            return [{'page': 1, 'text': 'Texte lu par reconnaissance de caractères : bail commercial ZORVAL.'}]
        with patch('agent.documents.extract_pages', pages):
            r = C.convertir_octets(self.desk, b'%PDF-1.4 scan fictif', 'Scan.pdf', 'md')
        self.assertEqual(appels, [True])
        self.assertIn('ZORVAL', r['octets'].decode('utf-8'))

    def test_controle_dit_a_relire_ou_refuse_un_fichier_vide(self):
        c = C.verifier(' '.join(TEXTE), docx('Convention d’honoraires entre DURAND et le cabinet'), 'docx')
        self.assertEqual(c['etat'], 'a_relire')
        self.assertLess(c['couverture'], C.SEUIL)
        self.assertTrue(c['manquants'])
        with self.assertRaises(Stop):
            C.verifier('DURAND', b'', 'docx')
        with self.assertRaises(Stop):
            C.verifier('DURAND', b'PK pas un zip', 'odt')
        with self.assertRaises(Stop):
            C.verifier('DURAND', b'texte', 'pdf')

    def test_capacites_et_formats_de_produire(self):
        caps = C.capacites(self.desk)
        self.assertTrue(caps['pandoc'])
        self.assertIn('md', caps['cibles']['docx'])
        self.assertEqual(C.formats_produire('docx', {'pandoc': True}), ['odt', 'md', 'html', 'rtf'])
        self.assertEqual(C.formats_produire('docx', {'pandoc': False}), [])
        from agent import livrables_apercu5689 as A
        row = {'path': '/Dossiers/DEMO/Contrat.docx', 'production_state': 'verified', 'source_service': 'docrequest520'}
        self.assertEqual(A.formats(row, {'convertisseur': True, 'pandoc': True}), ['docx', 'pdf', 'odt', 'md', 'html', 'rtf'])
        self.assertEqual(A.formats(row, {'convertisseur': False, 'pandoc': False}), ['docx'])
        from agent import livrables_export5689 as E
        with patch.object(P, '_etat_dir', return_value=self.desk.c['state_dir']):
            data = E.convertir(docx(), 'docx', 'md')
        self.assertIn(b'DURAND', data)
        self.assertTrue(E.verifier_sortie('md', data))


# ================================================================================================ P1 : explorateur et assistant
class Explorateur(PandocSimule, T.Base):
    def setUp(self):
        T.Base.setUp(self)
        PandocSimule.setUp(self)
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        from agent.dav import DAV
        racine = Path(self.td.name) / 'Dossiers' / 'DEMO'
        racine.mkdir(parents=True)
        (racine / 'Note DURAND.docx').write_bytes(docx())
        self.racine = racine
        self.dav = DAV({'local_path': self.td.name, 'roots': ['/Dossiers']})

    def src(self):
        return {'nextcloud': F.SourceNextcloud(self.desk, self.dav)}

    def test_menu_convertir_nouveau_fichier_a_cote_jamais_d_ecrasement(self):
        avant = (self.racine / 'Note DURAND.docx').read_bytes()     # octets réels : un Word régénéré porterait une autre heure dans l'archive
        out = X.convertir(self.desk, {}, T.DURAND, 'nextcloud', '/Dossiers/DEMO/Note DURAND.docx', 'md', self.cle(), self.src())
        self.assertEqual(out['chemin'], '/Dossiers/DEMO/Note DURAND.md')
        self.assertEqual(out['controle']['etat'], 'verifie')
        self.assertIn('mots de l’original retrouvés', out['message'])
        self.assertEqual((self.racine / 'Note DURAND.docx').read_bytes(), avant)     # original inchangé
        out2 = X.convertir(self.desk, {}, T.DURAND, 'nextcloud', '/Dossiers/DEMO/Note DURAND.docx', 'md', self.cle(), self.src())
        self.assertEqual(out2['chemin'], '/Dossiers/DEMO/Note DURAND (2).md')           # nom pris : nouveau nom, jamais d'écrasement
        out3 = X.convertir(self.desk, {}, T.DURAND, 'nextcloud', '/Dossiers/DEMO/Note DURAND.md', 'docx', self.cle(), self.src())
        self.assertEqual(out3['chemin'], '/Dossiers/DEMO/Note DURAND (2).docx')
        with self.assertRaises(Stop):
            X.convertir(self.desk, {}, T.DURAND, 'nextcloud', '/Dossiers/DEMO/Note DURAND.docx', 'exe', self.cle(), self.src())
        cfg = X.config(self.desk, {}, T.DURAND, '/p', 'fichiers', sources_=self.src())
        self.assertIn('md', cfg['conversion118']['cibles']['docx'])
        self.assertTrue(cfg['archives118'].endswith('/api440/m56118/archives/'))

    def test_assistant_convertit_le_document_coche_et_l_inscrit_a_valider(self):
        donnees = {'instruction': 'Convertis ce document en Markdown', 'request_key': 'conv-essai-0001-abcdef', 'matter': 'DOS-001',
                   'context': {'selected_documents': ['/Dossiers/DEMO/Note DURAND.docx']}}
        carte = C.depuis_assistant(self.desk, donnees, T.DURAND[0], T.DURAND[1], client=self.dav)
        self.assertIn('Note DURAND.md', carte['result']['text'])
        self.assertIn('à valider', carte['result']['text'])
        self.assertTrue((self.racine / 'Note DURAND.md').is_file())
        item = self.desk.db.execute("SELECT production_state, label FROM prepared_items5689 WHERE path='/Dossiers/DEMO/Note DURAND.md'").fetchone()
        self.assertEqual(item['production_state'], 'verified')
        self.assertIn('à valider', item['label'])
        rejoue = C.depuis_assistant(self.desk, donnees, T.DURAND[0], T.DURAND[1], client=self.dav)   # même clé : aucune seconde conversion
        self.assertEqual(rejoue['result']['text'], carte['result']['text'])
        self.assertFalse((self.racine / 'Note DURAND (2).md').exists())
        sans = C.depuis_assistant(self.desk, dict(donnees, request_key='conv-essai-0002-abcdef', context={}), T.DURAND[0], T.DURAND[1], client=self.dav)
        self.assertIn('Quel document convertir', sans['result']['text'])
        with self.assertRaises(Stop):
            C.depuis_assistant(self.desk, dict(donnees, request_key='conv-essai-0003-abcdef',
                                               context={'selected_documents': ['/Dossiers/KERVILAC/Secret DURAND.pdf']}), T.DURAND[0], T.DURAND[1], client=self.dav)


# ================================================================================================ empaquetage : MarkItDown dans les installateurs
class Empaquetage(unittest.TestCase):
    ATTENDUS = ('markitdown==0.1.10', 'magika==1.0.3', 'beautifulsoup4==4.15.0', 'markdownify==1.2.4', 'mammoth==1.13.1', 'python-pptx==1.0.2',
                'olefile==0.47', 'lxml==6.2.1')

    def test_requirements_windows_et_macos(self):
        win = (RACINE / 'scripts' / 'windows-requirements.txt').read_text(encoding='utf-8')
        mac = (RACINE / 'scripts' / 'macos-requirements.txt').read_text(encoding='utf-8')
        for ligne in self.ATTENDUS:
            self.assertIn(ligne, win)
            self.assertIn(ligne + ' ; platform_machine == "arm64"', mac)       # MarkItDown dépend d'onnxruntime (Magika) : pas sur Mac Intel
        paquets = ' '.join(l.lower() for l in win.splitlines() if l and not l.startswith('#'))
        for extra in ('pandas', 'pdfplumber', 'pdfminer', 'azure', 'pydub', 'speechrecognition', 'youtube'):
            self.assertNotIn(extra, paquets)                                    # extras inutiles jamais installés

    def test_specs_pyinstaller_gardees_et_docker(self):
        for nom in ('build-windows.py', 'build-macos.py'):
            texte = (RACINE / 'scripts' / nom).read_text(encoding='utf-8')
            self.assertIn("find_spec('markitdown')", texte)
            self.assertIn("collect_data_files('magika')", texte)
        docker = (RACINE / 'docker' / 'Dockerfile').read_text(encoding='utf-8')
        self.assertIn('markitdown==0.1.10', docker)
        self.assertNotIn('markitdown[all]', docker)
        installe = (RACINE / 'install-interface.py').read_text(encoding='utf-8')
        self.assertIn('markitdown==0.1.10', installe)

    def test_licences_avis_et_sbom(self):
        notices = (RACINE / 'THIRD_PARTY_NOTICES.md').read_text(encoding='utf-8')
        self.assertIn('MarkItDown', notices)
        self.assertIn('Pandoc', notices)
        sbom = json.loads((RACINE / 'SBOM.cdx.json').read_text(encoding='utf-8'))
        refs = {c.get('bom-ref'): c for c in sbom['components']}
        md = 'pkg:pypi/markitdown' + chr(64) + '0.1.10'   # purl (« nom@version ») construit : pas une adresse électronique pour l'analyse
        self.assertIn(md, refs)
        self.assertEqual(refs[md]['licenses'][0]['license']['id'], 'MIT')
        pandoc = refs['pkg:github/jgm/pandoc' + chr(64) + '3.14']
        self.assertEqual(pandoc['licenses'][0]['license']['id'], 'GPL-2.0-or-later')
        self.assertEqual(pandoc.get('scope'), 'optional')
        self.assertTrue((RACINE / 'LICENSES' / 'MIT-markitdown.txt').is_file())
        self.assertTrue((RACINE / 'LICENSES' / 'GPL-2.0-pandoc.txt').is_file())


if __name__ == '__main__':
    unittest.main()
