"""5.6.122 (lot MT) : modèles d'actes du cabinet — import .doc/.rtf/.odt/.pdf, types d'actes précis, blancs → zones à remplir (tableau de
relecture), import d'un dossier par lots sans doublon, acte demandé dans l'assistant → formulaire du modèle validé, prérempli à partir de la
demande (le modèle local ne fait que ranger des valeurs écrites dans la demande).

Modèles FICTIFS construits ici (aucun modèle réel du cabinet : ils restent privés à son installation). Faux modèle LOCAL sur l'adresse de
bouclage ; toute résolution de nom hors de 127.0.0.1 / localhost / ::1 est refusée (banc de ``test_v56121_prise_en_charge``). Données
fictives (DURAND, MARTIN, KERVILAC, DOS-001, example.test).
"""
import io
import re
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

from faux_pec56121 import docx_paragraphes
from test_v56121_prise_en_charge import ADMIN, Base
from agent import actes56122 as A, blancs56122 as B, modele_docx56109 as M, modeles_cadre56121 as MC
from agent.common import Stop

ROOT = Path(__file__).resolve().parent.parent
AVOCAT = ('cabinet', 'avocat')
ASSISTANT = ('cabinet', 'assistant')
STATUTS = ['STATUTS DE LA SOCIÉTÉ [DENOMINATION]',
           'Société par actions simplifiée au capital de ........ euros',
           'Siège social : ……………………',
           'Monsieur ............, né le ........ à ........, demeurant ............',
           'Monsieur ............, associé.',
           'La société [DENOMINATION] est immatriculée au RCS de ......',
           'Président : XXX',
           'Fait à ......, le ......',
           'Article 1 — Forme. Texte fixe du modèle, sans blanc.']


def _textes(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        doc = z.read('word/document.xml').decode()
    return [''.join(re.findall(r'<w:t(?:\s[^>]*)?>([^<]*)</w:t>', p)) for p in re.findall(r'<w:p[ >].*?</w:p>', doc, re.S)]


def _avec_proprietes(raw, societe):
    """Copie du paquet dont docProps/app.xml porte « Company » = ``societe``."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(out, 'w') as dst:
        for i in src.infolist():
            if i.filename != 'docProps/app.xml':
                dst.writestr(i, src.read(i.filename))
        dst.writestr('docProps/app.xml', '<Properties><Company>%s</Company></Properties>' % societe)
    return out.getvalue()


def _avec_rels(raw, relation):
    """Copie du paquet dont les relations du document reçoivent ``relation`` en plus."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(out, 'w') as dst:
        for i in src.infolist():
            data = src.read(i.filename)
            if i.filename == 'word/_rels/document.xml.rels':
                data = data.replace(b'</Relationships>', relation.encode() + b'</Relationships>')
            dst.writestr(i, data)
    return out.getvalue()


class Reperage(Base):
    def test_blancs_nommes_par_le_contexte_et_regroupes(self):
        r = B.reperer(docx_paragraphes(STATUTS))
        noms = [x['nom'] for x in r]
        self.assertEqual(noms, ['denomination', 'capital', 'siege', 'nom', 'date_naissance', 'lieu_naissance', 'adresse', 'nom_2', 'denomination',
                                'rcs_ville', 'dirigeant', 'lieu', 'date'])
        types = {x['nom']: x['type'] for x in r}
        self.assertEqual((types['capital'], types['date_naissance'], types['adresse']), ('montant', 'date', 'texte'))
        self.assertNotEqual(types['nom'], 'montant')            # « Monsieur » finit par « eur » : ce n'est pas un montant
        self.assertEqual(r[0]['libelle'], 'Denomination')
        fam = {f['base']: len(f['ids']) for f in B.familles(r)}
        self.assertEqual((fam['denomination'], fam['nom']), (2, 2))
        self.assertTrue(all('▮' in x['contexte'] for x in r))

    def test_marqueurs_de_pseudonymisation_et_a_completer(self):
        r = B.reperer(docx_paragraphes(['Entre [SOCIETE_2] et [SOCIETE_2], représentée par (à compléter).', 'Prix : XXX euros.']))
        self.assertEqual([x['genre'] for x in r], ['marqueur', 'marqueur', 'acompleter', 'xxx'])
        self.assertEqual(r[0]['nom'], r[1]['nom'])                                         # même marqueur, même question
        self.assertEqual(r[0]['libelle'], 'Societe 2')
        self.assertEqual(r[3]['type'], 'montant')

    def test_mot_courant_masque_remplace_par_un_texte_fixe(self):
        # document pseudonymisé : l'anonymiseur a masqué à tort un mot courant (« la [PERSONNE_271] de parts sociales »)
        raw = docx_paragraphes(['ACTE DE [PERSONNE_271] DE PARTS SOCIALES', 'Entre [PERSONNE_3] et [PERSONNE_4].',
                                'La [PERSONNE_271] porte sur 10 parts ; la [PERSONNE_271] est consentie par [PERSONNE_3].'])
        r = B.reperer(raw)
        fam = {f['base']: f for f in B.familles(r)}
        self.assertEqual(set(fam), {'personne_271', 'personne_3', 'personne_4'})        # un marqueur = une famille
        self.assertEqual(len(fam['personne_271']['ids']), 3)
        self.assertGreaterEqual(fam['personne_271']['suspects'], 2)                         # précédé d'un article : signalé
        self.assertEqual(fam['personne_3']['suspects'], 0)
        choix = [dict(x, garder=True, fixe='cession' if x['famille'] == 'personne_271' else '') for x in r]
        octets, analyse = B.transformer(raw, choix)
        self.assertEqual(analyse['champs'], ['personne_3', 'personne_4'])
        valeurs = {'personne_3': 'DURAND', 'personne_4': 'MARTIN'}
        textes = _textes(M.remplir(octets, valeurs)['bytes'])
        self.assertEqual(textes[0], 'ACTE DE cession DE PARTS SOCIALES')
        self.assertEqual(textes[2], 'La cession porte sur 10 parts ; la cession est consentie par DURAND.')
        # seulement des textes fixes : modèle corrigé, sans zone (modèle de référence)
        octets, analyse = B.transformer(raw, [dict(x, garder=True, fixe='X') for x in r])
        self.assertEqual(analyse['champs'], [])
        with self.assertRaises(Stop) as ctx:
            B.transformer(raw, [dict(r[0], garder=True, fixe='a' * 201)])
        self.assertEqual(str(ctx.exception), 'texte_fixe_invalide')

    def test_blancs_poses_en_zones_remplies_et_controlees(self):
        raw = docx_paragraphes(STATUTS)
        r = B.reperer(raw)
        choix = [dict(x, garder=x['nom'] != 'lieu') for x in r]
        choix[7]['nom'] = 'nom'                                     # l'avocat réunit les deux « Monsieur … » : une seule réponse
        octets, analyse = B.transformer(raw, choix)
        self.assertNotIn('lieu', analyse['champs'])
        self.assertEqual(analyse['champs'].count('nom'), 1)
        self.assertEqual(analyse['libelles']['capital'], 'Capital social')
        zones = [z['nom'] for z in analyse['zones']]
        self.assertIn('nom__2', zones)
        self.assertIn('denomination__2', zones)
        valeurs = {c: 'V-' + c for c in analyse['champs']}
        produit = M.remplir(octets, valeurs)
        self.assertEqual(sorted(produit['fields']), sorted(analyse['champs']))
        self.assertTrue(M.controler(octets, produit['bytes'], valeurs)['ok'])
        textes = _textes(produit['bytes'])
        self.assertEqual(textes[0], 'STATUTS DE LA SOCIÉTÉ V-denomination')
        self.assertEqual(textes[4], 'Monsieur V-nom, associé.')
        self.assertEqual(textes[5], 'La société V-denomination est immatriculée au RCS de V-rcs_ville')
        self.assertEqual(textes[7], 'Fait à ......, le V-date')                              # blanc non gardé : laissé tel quel
        self.assertEqual(textes[8], STATUTS[8])                                              # texte fixe intact
        with zipfile.ZipFile(io.BytesIO(raw)) as a, zipfile.ZipFile(io.BytesIO(octets)) as b:
            for n in a.namelist():
                if n != 'word/document.xml':
                    self.assertEqual(a.read(n), b.read(n), n)                                 # parties autres que le texte : identiques

    def test_refus_motives(self):
        raw = docx_paragraphes(STATUTS)
        r = B.reperer(raw)
        with self.assertRaises(Stop) as ctx:
            B.transformer(raw, [dict(x, garder=False) for x in r])
        self.assertEqual(str(ctx.exception), 'aucun_blanc_retenu')
        with self.assertRaises(Stop) as ctx:
            B.transformer(raw, [dict(r[0], garder=True, nom='Nom invalide')])
        self.assertEqual(str(ctx.exception), 'nom_de_champ_invalide')
        with self.assertRaises(Stop) as ctx:
            B.reperer(b'pas un docx')
        self.assertEqual(str(ctx.exception), 'document_word_illisible')

    def test_blanc_dans_un_lien_ou_un_champ_jamais_decoupe(self):
        from agent import trames56117 as T
        corps = ('<w:p><w:hyperlink r:id="rId9"><w:r><w:t>........</w:t></w:r></w:hyperlink></w:p>'
                 '<w:p><w:sdt><w:sdtContent><w:r><w:t>........</w:t></w:r></w:sdtContent></w:sdt></w:p>' + T._p('Montant : ........ euros'))
        doc = T._document([corps])
        if 'xmlns:r=' not in doc:
            doc = doc.replace('<w:document ', '<w:document xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ', 1)
        raw = T.paquet(doc)
        r = B.reperer(raw)
        self.assertEqual([x['nom'] for x in r], ['montant'])

    def test_liens_hypertextes_admis_ressource_externe_refusee(self):
        raw = docx_paragraphes(STATUTS)
        rel = ('<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/%s" Target="https://example.test/x" '
               'TargetMode="External"/>')
        M._ouvrir(_avec_rels(raw, rel % 'hyperlink'))
        with self.assertRaises(Stop) as ctx:
            M._ouvrir(_avec_rels(raw, rel % 'image'))
        self.assertEqual(str(ctx.exception), 'relation_externe')
        with self.assertRaises(Stop):
            M._ouvrir(_avec_rels(raw, rel % 'attachedTemplate'))


class TypesActes(Base):
    def test_types_precis_reconnus_au_titre(self):
        cas = {'STATUTS DE LA SAS KERVILAC': 'statuts', 'PACTE D’ASSOCIÉS': 'pacte_associes', 'ACTE DE CESSION D’ACTIONS': 'cession_titres',
               'CESSION DE FONDS DE COMMERCE': 'cession_fonds', 'PROCÈS-VERBAL DES DÉCISIONS DE L’ASSOCIÉ UNIQUE': 'decisions_associes',
               'GARANTIE D’ACTIF ET DE PASSIF': 'garantie_passif', 'AUGMENTATION DE CAPITAL': 'operation_capital',
               'ACCORD DE CONFIDENTIALITÉ': 'confidentialite', 'CONVENTION DE COMPTE COURANT D’ASSOCIÉ': 'compte_courant',
               'LETTRE D’INTENTION': 'lettre_intention', 'CONTRAT DE PRESTATION': 'contrat',
               'CONTRAT DE TRAVAIL À DURÉE INDÉTERMINÉE': 'contrat_travail', 'ACCORD COLLECTIF — RÉFÉRENDUM D’ENTREPRISE': 'contrat_travail',
               'CONVENTION DE DIVORCE PAR CONSENTEMENT MUTUEL': 'convention_divorce', 'CLAUSE DE SOUS-TRAITANCE RGPD': 'donnees_personnelles',
               'RAPPORT DU LIQUIDATEUR': 'dissolution_liquidation', 'FEUILLE DE PRÉSENCE À L’ASSEMBLÉE': 'decisions_associes',
               'POUVOIR POUR FORMALITÉS': 'formalites', 'LETTRE AU NOTAIRE': 'courrier', 'ACTE DE CESSION DE DESSIN OU MODÈLE': 'cession_pi'}
        for titre, attendu in cas.items():
            h = MC.heuristique([titre, 'Texte fixe.'], '', [])
            self.assertEqual(h['type_acte'], attendu, titre)
            self.assertEqual(h['nature'], MC.NATURE_DU_TYPE[attendu], titre)
        # le nom du DOSSIER d'origine compte (série d'actes) ; la dissolution du mariage n'est pas celle d'une société
        self.assertEqual(MC.heuristique(['Procès-verbal des décisions de l’associé unique'], 'SAS - Perte moitiee capital social — PV.docx', [])['type_acte'],
                         'capitaux_propres')
        self.assertEqual(MC.heuristique(['CONVENTION', 'portant dissolution du mariage'], 'Convention de divorce.docx', [])['type_acte'], 'convention_divorce')
        # le nom du fichier passe avant les premières lignes : des CGU qui citent les « statuts » du vendeur restent des conditions générales
        self.assertEqual(MC.heuristique(['Préambule', 'Le vendeur justifie de ses statuts.', 'Article 1'],
                                        'Conditions_generales_d_utilisation_-_Vendeurs_Marketplace.docx', [])['type_acte'], 'contrat')
        self.assertEqual(MC.heuristique(['STATUTS', 'Texte'], 'Convention_globale_cadre - 2025.docx', [])['type_acte'], 'contrat')
        self.assertEqual(MC.heuristique(['Texte sans titre'], 'Statuts SAS.docx', [])['type_acte'], 'statuts')
        for k in ('statuts', 'pacte_associes', 'decisions_associes', 'mise_en_demeure', 'contrat_travail', 'dissolution_liquidation', 'capitaux_propres'):
            self.assertIn(k, M.TYPES_ACTE)
            self.assertIn(k, M.NATURE_REGISTRE)
            self.assertIn(k, MC.NATURE_DU_TYPE)
            self.assertIn(k, MC.SYSTEME)


class ImportFormats(Base):
    def setUp(self):
        super().setUp()
        self.faux.code = 503       # analyse par règles simples
        MC._PRETS.clear()

    def importer(self, raw, nom, lot=None, acteur=ADMIN):
        return MC.importer(self.desk, acteur, raw, nom, lot or MC.nouveau_lot(), 'mc-essai-' + uuid.uuid4().hex[:12])

    def test_doc_rtf_odt_convertis_sur_le_poste(self):
        converti = docx_paragraphes(STATUTS)
        appels = []

        def faux_lo(raw, ext, cible, *a, **k):
            appels.append((ext, cible))
            return converti
        with patch('agent.explorateur56117._libreoffice', faux_lo):
            x = self.importer(b'\xd0\xcf\x11\xe0 ancien format fictif', 'Statuts KERVILAC.doc')
            y = self.importer(b'{\\rtf1 fictif}', 'Statuts bis.rtf')
        self.assertEqual(appels, [('.doc', 'docx'), ('.rtf', 'docx')])
        self.assertEqual(x['nom'], 'Statuts KERVILAC')
        self.assertEqual(x['type_acte'], 'statuts')
        self.assertTrue(any('LibreOffice' in r for r in x['proposition']['remarques']))
        self.assertEqual(x['proposition']['source_format'], 'doc')
        self.assertEqual(x['proposition']['blancs'], 13)
        self.assertFalse(x['remplissable'])
        self.assertFalse(y['rejoue'])                             # le doublon se juge sur le fichier ENVOYÉ (ici un autre fichier)…
        # … un même .doc renvoyé n'est pas réimporté
        with patch('agent.explorateur56117._libreoffice', faux_lo):
            z = self.importer(b'\xd0\xcf\x11\xe0 ancien format fictif', 'Copie.doc')
        self.assertTrue(z.get('doublon'))
        self.assertEqual(z['id'], x['id'])

    def test_fichier_vide_et_dossier_d_origine(self):
        with self.assertRaises(Stop) as ctx:
            self.importer(b'', 'Compromis.docx')
        self.assertEqual(str(ctx.exception), 'fichier_vide')
        self.assertIn('hors connexion', MC.message('fichier_vide'))
        x = MC.importer(self.desk, ADMIN, docx_paragraphes(['Rapport', 'Texte fixe du modèle.']), 'Rapport_du_President.docx', MC.nouveau_lot(),
                        'mc-essai-' + uuid.uuid4().hex[:12], 'SAS - Dissolution amiable anticipee')
        self.assertEqual(x['type_acte'], 'dissolution_liquidation')
        js = (ROOT / 'agent' / 'static' / 'v56121-modeles-cadre.js').read_text(encoding='utf-8')
        self.assertIn('f.webkitRelativePath', js)
        self.assertIn('fichier vide', js)

    def test_pdf_repris_en_texte_a_relire(self):
        with patch('agent.conversion56118._pages_pdf', lambda raw: [(1, 'LETTRE D’INTENTION\nEntre DURAND et MARTIN, fictifs.')]):
            x = self.importer(b'%PDF-1.4 fictif', 'Lettre intention.pdf')
        self.assertEqual(x['type_acte'], 'lettre_intention')
        self.assertTrue(any('PDF' in r for r in x['proposition']['remarques']))
        self.assertEqual(x['proposition']['source_format'], 'pdf')

    def test_formats_refuses_et_conversion_absente(self):
        with self.assertRaises(Stop) as ctx:
            self.importer(b'x', 'Tableau.xls')
        self.assertEqual(str(ctx.exception), 'docx_requis')
        self.assertIn('.doc', MC.message('docx_requis'))
        with patch('agent.explorateur56117._office', lambda: None):
            with self.assertRaises(Stop) as ctx:
                self.importer(b'{\\rtf1 autre}', 'Autre.rtf')
        self.assertEqual(str(ctx.exception), 'conversion_indisponible')
        with patch('agent.explorateur56117._libreoffice', lambda *a, **k: None):
            with self.assertRaises(Stop) as ctx:
                self.importer(b'{\\rtf1 encore}', 'Encore.rtf')
        self.assertEqual(str(ctx.exception), 'conversion_echec')

    def test_page_import_formats_et_dossier(self):
        html = MC.page_html(self.desk, '/p', {}, *AVOCAT)
        self.assertIn('accept=".docx,.doc,.rtf,.odt,.pdf"', html)
        self.assertIn('webkitdirectory', html)
        js = (ROOT / 'agent' / 'static' / 'v56121-modeles-cadre.js').read_text(encoding='utf-8')
        self.assertIn('lots.push(fichiers.slice(k, k + max))', js)       # dossier envoyé par lots bornés
        self.assertIn('r.doublon', js)


class BlancsDansLeModeleImporte(Base):
    def setUp(self):
        super().setUp()
        self.faux.code = 503
        MC._PRETS.clear()

    def test_tableau_puis_zones_puis_validation_et_registre(self):
        x = MC.importer(self.desk, ADMIN, docx_paragraphes(STATUTS), 'Statuts SAS.docx', MC.nouveau_lot(), 'mc-essai-' + uuid.uuid4().hex[:12])
        self.assertEqual(x['proposition']['blancs'], 13)
        html = MC.page_html(self.desk, '/p', {}, *AVOCAT)
        self.assertIn('data-mc121-blancs="%s"' % x['id'], html)
        self.assertIn('13 blanc(s) à compléter', html)
        with self.assertRaises(Stop) as ctx:
            B.pour_modele(self.desk, ASSISTANT, x['id'])
        self.assertEqual(str(ctx.exception), 'role_insuffisant')
        t = B.pour_modele(self.desk, AVOCAT, x['id'])
        self.assertEqual(len(t['blancs']), 13)
        choix = [dict(b, garder=True) for b in t['blancs']]
        with self.assertRaises(Stop) as ctx:
            B.appliquer(self.desk, AVOCAT, {'id': x['id'], 'revision': t['revision'] + 3, 'choix': choix})
        self.assertEqual(str(ctx.exception), 'version_perimee')
        avant = (MC._racine(self.desk) / (x['id'] + '.docx')).read_bytes()
        r = B.appliquer(self.desk, AVOCAT, {'id': x['id'], 'revision': t['revision'], 'choix': choix})
        self.assertTrue(r['remplissable'])
        self.assertIn('question(s)', r['message'])
        self.assertEqual((MC._racine(self.desk) / (x['id'] + '.avant-zones.docx')).read_bytes(), avant)    # original conservé
        self.assertNotIn('data-mc121-blancs=', MC.page_html(self.desk, '/p', {}, *AVOCAT))
        v = MC.decider(self.desk, AVOCAT, {'id': x['id'], 'revision': r['revision'], 'decision': 'accepter', 'droit': 'FR'})
        self.assertTrue(v['modele_id'])
        m = M._public(M.modele(self.desk, v['modele_id']))
        self.assertEqual((m['etat'], m['type_acte']), ('valide', 'statuts'))
        self.assertEqual(m['libelles']['capital'], 'Capital social')
        html = M.section_html(self.desk, '/p', *AVOCAT)
        self.assertIn('Capital social<textarea name="champ:capital"', html)                  # le formulaire montre les libellés
        return v


class ActeDansLAssistant(BlancsDansLeModeleImporte):
    TEXTE = ('Prépare les statuts de la SAS KERVILAC pour DOS-001 : dénomination : KERVILAC, au capital social de 1 000 euros, siège social '
             'à Valbrune, président DURAND Jean.')

    def test_type_demande(self):
        self.assertEqual(A.type_demande(self.TEXTE), 'statuts')
        self.assertEqual(A.type_demande('Peux-tu rédiger un pacte d’associés ?'), 'pacte_associes')
        self.assertIsNone(A.type_demande('Les statuts sont arrivés ce matin.'))            # pas de verbe de rédaction
        self.assertIsNone(A.type_demande('Rédige une réponse au client.'))                 # pas d'acte reconnu

    def test_sans_modele_valide_la_demande_suit_son_cours(self):
        r = A.proposer(self.desk, AVOCAT, {'texte': self.TEXTE})
        self.assertEqual((r['acte'], r.get('sans_modele')), (False, True))
        self.assertEqual(A.proposer(self.desk, AVOCAT, {'texte': 'Bonjour'}), {'acte': False})

    def test_formulaire_prerempli_par_regles_puis_ia_bornee(self):
        self.test_tableau_puis_zones_puis_validation_et_registre()

        def faux_local(desk, texte, champs):
            return {'rcs_ville': 'Valbrune', 'date': '12 mars 2027', 'nom': 'DURAND Jean'}   # « 12 mars 2027 » n'est pas dans la demande
        with patch.object(A, 'par_modele_local', faux_local):
            r = A.proposer(self.desk, AVOCAT, {'texte': self.TEXTE})
        self.assertTrue(r['acte'])
        self.assertEqual(r['type_acte'], 'statuts')
        champs = {c['nom']: c for c in r['modeles'][0]['champs']}
        self.assertEqual((champs['capital']['valeur'], champs['capital']['source']), ('1 000 euros', 'demande'))
        self.assertEqual(champs['denomination']['valeur'], 'KERVILAC')
        self.assertEqual(champs['siege']['valeur'], 'Valbrune')
        self.assertEqual(champs['dirigeant']['valeur'], 'DURAND Jean')
        self.assertEqual((champs['rcs_ville']['valeur'], champs['rcs_ville']['source']), ('Valbrune', 'ia'))
        self.assertEqual(champs['nom']['valeur'], 'DURAND Jean')
        self.assertEqual(champs['date']['valeur'], '')                                        # valeur inventée : écartée
        self.assertIn('reprises de votre demande', r['message'])

    def test_modele_local_indisponible_regles_seules(self):
        self.test_tableau_puis_zones_puis_validation_et_registre()
        with patch.object(A, 'par_modele_local', side_effect=OSError('hors ligne')):
            r = A.proposer(self.desk, AVOCAT, {'texte': self.TEXTE})
        champs = {c['nom']: c['valeur'] for c in r['modeles'][0]['champs']}
        self.assertEqual(champs['capital'], '1 000 euros')
        self.assertEqual(champs['rcs_ville'], '')

    def test_faits_du_dossier_proposes_jamais_places(self):
        from agent import fiche5698 as F
        vraies = F.parties

        def parties(desk, acteur, ident):                     # registre des parties du dossier (fiche5698), données fictives
            if ident != 'DOS-001':
                return vraies(desk, acteur, ident)            # garde réelle : dossier inconnu → introuvable
            return {'dossier': 'DOS-001', 'groupes': [], 'parties': [
                {'nom': 'KERVILAC', 'role': 'client', 'role_libelle': 'Client', 'qualite': 'cessionnaire', 'adresse': '1 rue de l’Exemple, 99000 Valbrune',
                 'siren': '732829320', 'courriel': 'contact@example.test', 'telephone': ''},
                {'nom': 'Me ZORVAL', 'role': 'conseil_adverse', 'role_libelle': 'Conseil adverse', 'qualite': '', 'adresse': '', 'siren': '',
                 'courriel': '', 'telephone': ''},
                {'nom': 'Tribunal judiciaire', 'role': 'juridiction', 'role_libelle': 'Juridiction'}]}
        p = patch.object(F, 'parties', parties)
        p.start()
        self.addCleanup(p.stop)
        faits = A.faits_du_dossier(self.desk, AVOCAT, 'DOS-001')
        parties = [g['partie'] for g in faits]
        self.assertIn('KERVILAC (Client)', parties)
        self.assertFalse(any('ZORVAL' in p for p in parties))                              # les avocats ne sont pas des faits de l'acte
        kerv = next(g for g in faits if g['partie'].startswith('KERVILAC'))
        self.assertEqual({x['type'] for x in kerv['elements']}, {'nom', 'qualite', 'adresse', 'siren', 'courriel'})
        self.assertEqual(A.faits_du_dossier(self.desk, AVOCAT, 'DOS-INCONNU'), [])
        self.assertEqual(A.faits_du_dossier(self.desk, AVOCAT, ''), [])
        self.test_tableau_puis_zones_puis_validation_et_registre()
        with patch.object(A, 'par_modele_local', side_effect=OSError('hors ligne')):
            r = A.proposer(self.desk, AVOCAT, {'texte': self.TEXTE, 'dossier': 'DOS-001'})
        self.assertTrue(any(g['partie'].startswith('KERVILAC') for g in r['faits']))
        champs = {c['nom']: c['valeur'] for c in r['modeles'][0]['champs']}
        self.assertEqual(champs['adresse'], '')                                           # proposé, jamais placé d'office
        self.assertTrue(A.allowed('assistant', 'POST', 'm56122/actes/faits'))

    def test_routes_et_enregistrements(self):
        self.assertTrue(A.allowed('assistant', 'POST', 'm56122/actes/proposer'))
        self.assertFalse(A.allowed('assistant', 'GET', 'm56122/actes/proposer'))
        self.assertFalse(A.allowed('lecteur', 'POST', 'm56122/actes/proposer'))
        web = (ROOT / 'agent' / 'web440.py').read_text(encoding='utf-8')
        self.assertIn("name.startswith('m56122/actes/')", web)
        self.assertIn("'/static/v56122-actes.js'", web)
        self.assertIn("api.startswith('m56122/actes/')", (ROOT / 'agent' / 'standalone_auth.py').read_text(encoding='utf-8'))
        self.assertIn('v56122-actes.js', (ROOT / 'agent' / 'ui_helpers.py').read_text(encoding='utf-8'))
        from agent import shell501
        self.assertIn('v56122-actes.css', shell501.BUNDLE)
        js = (ROOT / 'agent' / 'static' / 'v56122-actes.js').read_text(encoding='utf-8')
        self.assertIn("'m56109/modeles/' + encodeURIComponent(c.modele.id) + '/produire'", js)   # production par la route existante
        self.assertIn('texte === decline', js)                                                    # une demande déclinée n'est pas relue en boucle


class DossierDuCabinet(Base):
    """MT6 : le dossier des modèles du cabinet importé par défaut (à relire), sans doublon, sans rien toucher à la source."""
    def setUp(self):
        super().setUp()
        self.faux.code = 503
        MC._PRETS.clear()
        from agent import dossier_modeles56122 as DM
        self.DM = DM
        self.src = Path(self.f.base) / 'Modeles du cabinet'
        serie = self.src / 'SAS - Dissolution amiable anticipee'
        serie.mkdir(parents=True)
        (self.src / 'Statuts SAS.docx').write_bytes(docx_paragraphes(STATUTS))
        (serie / 'Rapport_du_President.docx').write_bytes(docx_paragraphes(['Rapport', 'Texte fixe du modèle ; capital de ........ euros.']))
        (self.src / 'Compromis vide.docx').write_bytes(b'')
        (self.src / '~$Statuts SAS.docx').write_bytes(b'verrou de Word')
        (self.src / 'notes.txt').write_text('ignoré', encoding='utf-8')
        (self.src / 'Ancien.doc').write_bytes(b'\xd0\xcf\x11\xe0 fictif')

    def test_reglage_reserve_et_chemin_controle(self):
        with self.assertRaises(Stop) as ctx:
            self.DM.enregistrer(self.desk, ASSISTANT, {'chemin': str(self.src)})
        self.assertEqual(str(ctx.exception), 'role_insuffisant')
        for chemin, code in (('Modeles', 'dossier_modeles_relatif'), (str(self.src / 'absent'), 'dossier_modeles_introuvable'),
                             (str(self.src / 'Statuts SAS.docx'), 'dossier_modeles_introuvable')):
            with self.assertRaises(Stop) as ctx:
                self.DM.enregistrer(self.desk, AVOCAT, {'chemin': chemin})
            self.assertEqual(str(ctx.exception), code, chemin)
            self.assertTrue(MC.message(code))
        with self.assertRaises(Stop) as ctx:
            self.DM.lancer(self.desk, AVOCAT)
        self.assertEqual(str(ctx.exception), 'dossier_modeles_absent')
        r = self.DM.enregistrer(self.desk, AVOCAT, {'chemin': str(self.src), 'auto': True})
        self.assertTrue(r['auto'])
        self.assertIn('chaque jour', r['message'])

    def test_passage_import_a_relire_sans_doublon_source_intacte(self):
        self.DM.enregistrer(self.desk, AVOCAT, {'chemin': str(self.src)})
        avant = {p.name: p.read_bytes() for p in self.src.rglob('*') if p.is_file()}
        with patch('agent.explorateur56117._libreoffice', lambda *a, **k: docx_paragraphes(['CONTRAT DE TRAVAIL', 'Texte fixe.'])):
            b = self.DM.executer(self.desk)
        self.assertEqual((b['importes'], b['deja'], b['vides']), (3, 0, 1))
        attente = MC.a_relire(self.desk)
        self.assertEqual(len(attente), 3)
        types = {x['nom']: x['type_acte'] for x in attente}
        self.assertEqual(types['Rapport_du_President'], 'dissolution_liquidation')         # nom du sous-dossier (série d'actes)
        self.assertEqual(types['Statuts SAS'], 'statuts')
        self.assertEqual(types['Ancien'], 'contrat_travail')
        self.assertTrue(all(x['etat'] == 'a_relire' for x in attente))                    # rien d'utilisé avant validation
        with patch('agent.explorateur56117._libreoffice', lambda *a, **k: docx_paragraphes(['CONTRAT DE TRAVAIL', 'Texte fixe.'])):
            b2 = self.DM.executer(self.desk)
        self.assertEqual((b2['importes'], b2['deja']), (0, 3))
        self.assertEqual(len(MC.a_relire(self.desk)), 3)
        self.assertEqual({p.name: p.read_bytes() for p in self.src.rglob('*') if p.is_file()}, avant)   # source intacte
        html = MC.page_html(self.desk, '/p', {}, *AVOCAT)
        self.assertIn('Dossier des modèles du cabinet', html)
        self.assertIn('0 importé(s), 3 déjà présent(s), 1 vide(s)', html)

    def test_passage_quotidien_seulement_si_demande(self):
        self.DM.enregistrer(self.desk, AVOCAT, {'chemin': str(self.src), 'auto': False})
        self.assertFalse(self.DM.planifier(self.desk, 1_000_000))
        self.DM.enregistrer(self.desk, AVOCAT, {'chemin': str(self.src), 'auto': True})
        with patch.object(self.desk, 'enqueue') as file:
            self.assertTrue(self.DM.planifier(self.desk, 1_000_000))
            self.assertFalse(self.DM.planifier(self.desk, 1_000_000 + 3600))                # une fois par jour
            self.assertTrue(self.DM.planifier(self.desk, 1_000_000 + 86400))
        self.assertEqual(file.call_args[0][0], 'modeles56122_dossier')
        from agent import desk as D, web
        self.assertIn('modeles56122_dossier', D.JOBS)
        self.assertIn('modeles56122_dossier', web.JOB_LABELS)
        self.assertIn('_modeles56122(desk, now_ts)', (ROOT / 'agent' / 'operations.py').read_text(encoding='utf-8'))


class ModelesFournis(DossierDuCabinet):
    """MT7 : pack « Modèles fournis avec AxiorHub » (vide tant que rien n'est validé) et anonymisation avant partage."""
    def test_pack_vide_rien_affiche_puis_ajout_a_relire(self):
        from agent import dossier_modeles56122 as DM
        vide = Path(self.f.base) / 'fournis-vide'
        vide.mkdir()
        with patch.object(DM, 'FOURNIS', vide):
            self.assertEqual(DM.fournis(), [])
            self.assertNotIn('data-mc122-fournis', MC.page_html(self.desk, '/p', {}, *AVOCAT))
            with self.assertRaises(Stop) as ctx:
                DM.lancer_fournis(self.desk, AVOCAT)
            self.assertEqual(str(ctx.exception), 'modeles_fournis_absents')
        with patch.object(DM, 'FOURNIS', self.src):
            self.assertIn('data-mc122-fournis', MC.page_html(self.desk, '/p', {}, *AVOCAT))
            with self.assertRaises(Stop):
                DM.lancer_fournis(self.desk, ASSISTANT)
            with patch('agent.explorateur56117._libreoffice', lambda *a, **k: docx_paragraphes(['Texte fixe.'])):
                b = DM.executer(self.desk, {'par': 'cabinet', 'role': 'avocat', 'source': 'fournis'})
        self.assertEqual(b['importes'], 3)
        self.assertTrue(all(x['etat'] == 'a_relire' for x in MC.a_relire(self.desk)))
        self.assertEqual(self.desk.settings(DM.CLE_BILAN, {}), {})            # le bilan du dossier du cabinet n'est pas écrasé

    def test_anonymisation_avant_partage(self):
        from agent import anonymiser_modele56122 as AN
        raw = docx_paragraphes([
            'Entre la société KERVILAC SAS, au capital de 1 000 euros, dont le siège est 12 rue des Lilas, 75011 Valbrune, immatriculée au RCS '
            'de Valbrune sous le n° 123 456 789,', 'représentée par Monsieur Jean DURAND, joignable au 06 12 34 56 78 ou durand@example.test,',
            'IBAN FR76 3000 6000 0112 3456 7890 189, BIC AGRIFRPP882, compte ouvert au Crédit Agricole ;',
            'Fait à Valbrune, le 8 juillet 2026. Me MARTIN. RG 24/01234.', 'Entre [PERSONNE_271] et [SOCIETE_9], la [PERSONNE_271].',
            'Conformément à l’article L. 145-1 du Code de commerce, le bail est conclu pour neuf ans.'])
        octets, r = AN.anonymiser(raw)
        textes = _textes(octets)
        tout = '\n'.join(textes)
        for reste in ('KERVILAC', '1 000', 'Lilas', '75011', '123 456 789', 'DURAND', '06 12', 'example.test', 'FR76', 'AGRIFRPP', 'Crédit Agricole',
                      '8 juillet', 'MARTIN', '24/01234', 'PERSONNE_271', 'SOCIETE_9'):
            self.assertNotIn(reste, tout, reste)
        self.assertIn('[PERSONNE_1] et [SOCIETE_1], la [PERSONNE_1]', tout)         # renumérotés, liens conservés
        self.assertIn('article L. 145-1 du Code de commerce', tout)                    # le droit n'est pas touché
        self.assertEqual(r['remplacements']['NOM'], 2)
        self.assertTrue(AN.partageable(r))
        self.assertTrue(B.reperer(octets))                                             # les repères deviennent des questions à l'import
        _o, r2 = AN.anonymiser(docx_paragraphes(['Modèle © Éditions juridiques 2025. Tous droits réservés.', 'Texte.']))
        self.assertGreaterEqual(r2['editeur'], 1)
        self.assertFalse(AN.partageable(r2))                                           # mention de droits : jamais proposé au partage
        with self.assertRaises(Stop):
            AN.anonymiser(b'pas un docx')

    def test_anonymisation_montants_identifiants_lieux_et_controle(self):
        from agent import anonymiser_modele56122 as AN
        raw = docx_paragraphes([
            'SAS KERVILAC, capital : 3 000, code APE 4321A, n° TVA FR12 123456789, ayant pour activité la plomberie générale.',
            'Acompte de 1200 euros ; solde 2499euros ; cinq mille euros (5.000,00) ; € 300. Lieu-dit La Grange Haute, section AB n° 123.',
            'Né à VALBRUNE (99001), demeurant 3 rue[PERSONNE_4], 99002 [LIEU_NAISSANCE_2] ; parts numérotées de 1/100 à 50/100 ; n° 1994-047487.',
            'Sécurité sociale 1 85 07 75 123 456 78 ; véhicule AB-123-CD ; site www.kervilac.example.test ; le 1-3-2029 ; juillet 2026.',
            'Loi n° 2019-486 du 22 mai 2019 ; articles L. 145-1 et 1231-6 du code civil ; règlement (UE) 2016/679 ; 10 % ; neuf ans.'])
        octets, r = AN.anonymiser(raw)
        tout = '\n'.join(_textes(octets))
        for reste in ('KERVILAC', '3 000', '4321A', '123456789', 'plomberie', '1200', '2499', 'cinq mille', '5.000', '300', 'Grange', 'AB n° 123',
                      'VALBRUNE', '99001', '99002', '3 rue', '1/100', '1994-047487', '1 85 07', 'AB-123-CD', 'kervilac', '1-3-2029', 'juillet 2026'):
            self.assertNotIn(reste, tout, reste)
        for garde in ('Loi n° 2019-486 du 22 mai 2019', 'L. 145-1', '1231-6', '(UE) 2016/679', '10 %'):
            self.assertIn(garde, tout, garde)
        self.assertEqual(AN.verifier(octets), {})                                       # contrôle indépendant : rien ne reste
        # ce que le contrôle repère quand l'anonymisation est absente
        self.assertTrue({'chiffres', 'montant', 'identifiant', 'lieu_dit'} <= set(AN.verifier(raw)))

    def test_source_editeur_dans_les_proprietes_et_renvois_word_intacts(self):
        from agent import anonymiser_modele56122 as AN
        raw = _avec_proprietes(docx_paragraphes(['Texte du modèle.', 'Voir l’article 12.']), 'EFL')
        _o, r = AN.anonymiser(raw)
        self.assertGreaterEqual(r['editeur'], 1)                                        # auteur ou société « éditeur » : pas de partage
        self.assertFalse(AN.partageable(r))
        corps = ('<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> REF _Ref123456789 \\h </w:instrText>'
                 '</w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
        from agent import trames56117 as T
        octets, _r = AN.anonymiser(T.paquet(T._document([corps + T._p('Texte.')])))
        with zipfile.ZipFile(io.BytesIO(octets)) as z:
            self.assertIn('_Ref123456789', z.read('word/document.xml').decode())        # renvoi interne de Word non abîmé


class PackLivre(Base):
    """Le pack « Modèles fournis avec AxiorHub » tel qu'il est livré : anonymisé, sans trace d'éditeur, importable."""
    def test_pack_livre_anonymise_et_importable(self):
        from agent import anonymiser_modele56122 as AN, dossier_modeles56122 as DM
        fichiers = DM.fournis()
        self.assertGreaterEqual(len(fichiers), 50)
        for chemin, famille in fichiers:
            raw = chemin.read_bytes()
            M._ouvrir(raw)                                                                  # modèle Word admissible
            self.assertLessEqual(set(AN.verifier(raw)), {'chiffres', 'activite'}, chemin.name)   # seuls n° de clauses ou de pages, mentions de modèle
            _o, r = AN.anonymiser(raw)
            self.assertEqual(r['editeur'], 0, chemin.name)
            self.assertTrue(famille, chemin.name)                                          # rangé par famille d'actes
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for n in ('docProps/core.xml', 'docProps/app.xml'):
                    if n in z.namelist():
                        self.assertNotRegex(z.read(n).decode('utf-8', 'replace'), r'<dc:creator>[^<]+<|<Company>[^<]+<', chemin.name)
        self.faux.code = 503
        MC._PRETS.clear()
        b = DM.executer(self.desk, {'par': 'cabinet', 'role': 'avocat', 'source': 'fournis'})
        self.assertEqual(b['importes'] + b['deja'], len(fichiers) - sum(b['refus'].values()))
        self.assertGreaterEqual(b['importes'], 50)
        attente = MC.a_relire(self.desk)
        self.assertTrue(all(x['etat'] == 'a_relire' for x in attente))                      # rien d'utilisé avant validation
        self.assertGreaterEqual(sum(1 for x in attente if x['type_acte'] not in ('contrat', 'autre')), 30)
