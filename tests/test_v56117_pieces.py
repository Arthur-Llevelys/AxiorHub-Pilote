"""5.6.117 (lot H) : pièces au soutien d'un acte, sur simple demande — demande reconnue, bordereau lu sans modèle, rapprochement avec les
fichiers du dossier, tableau à valider, question du format, production en arrière-plan (tampon, intercalaires, pagination, signets,
bordereau autonome, découpage e-Barreau), reprise sans doublon, compte rendu.

Données fictives : DOS-001 « DURAND c. ZORVAL », conseil de prud'hommes fictif de Valbrune, domaine example.test. Stockage : dossier local
(``dav.LocalFolder``). Aucun service réel ; le modèle est un faux. LibreOffice réel s'il est installé (sinon les essais qui en dépendent
sont ignorés et l'échec de conversion est vérifié à la place).
"""
from email.message import EmailMessage
import hashlib
import io
import json
import unittest
import zipfile

from agent import pieces56117 as P
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fixtures

MID = 'DOS-001'
DOSSIER = '/Dossiers/DOS-001 - DURAND c. ZORVAL'
AVOCAT = ('avocat@example.test', 'avocat')


def png(largeur=4, hauteur=3):
    """Image PNG fictive (RVB 8 bits, non entrelacée), écrite ici."""
    import struct
    import zlib

    def bloc(genre, data):
        return struct.pack('>I', len(data)) + genre + data + struct.pack('>I', zlib.crc32(genre + data) & 0xffffffff)
    lignes = b''.join(b'\x00' + bytes([200, 30, 30]) * largeur for _ in range(hauteur))
    return (b'\x89PNG\r\n\x1a\n' + bloc(b'IHDR', struct.pack('>IIBBBBB', largeur, hauteur, 8, 2, 0, 0, 0)) + bloc(b'IDAT', zlib.compress(lignes))
            + bloc(b'IEND', b''))


PNG = png()
BORDEREAU = [('1', 'Contrat de travail du 3 janvier 2020'), ('1 bis', 'Avenant au contrat de travail'), ('2', 'Bulletins de salaire 2024'),
             ('3', 'Courriels des 2, 5 et 9 mars 2025'), ('4', 'Attestation de M. MARTIN'), ('5', 'Lettre de licenciement du 15 avril 2025'),
             ('6', 'Note sur les heures supplémentaires'), ('7', 'Attestation Pôle emploi')]


def libreoffice():
    from agent.portable import which
    return bool(which('libreoffice'))


def docx(paragraphes, tableau=None, apres=()):
    """Word fictif : paragraphes, puis un tableau (lignes de cellules), puis d'autres paragraphes."""
    def p(t):
        return '<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % t.replace('&', '&amp;').replace('<', '&lt;')
    corps = ''.join(p(t) for t in paragraphes)
    if tableau:
        corps += '<w:tbl>' + ''.join('<w:tr>' + ''.join('<w:tc>%s</w:tc>' % p(c) for c in ligne) + '</w:tr>' for ligne in tableau) + '</w:tbl>'
    corps += ''.join(p(t) for t in apres)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/document.xml', '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>%s</w:body></w:document>' % corps)
    return buf.getvalue()


def pdf(*lignes, pages=1):
    blocs = [(False, 11.0, l) for l in lignes]
    out = P.pdf_texte(blocs)
    if pages > 1:
        from agent._vendor import pypdf
        w = pypdf.PdfWriter()
        for _ in range(pages):
            for pg in pypdf.PdfReader(io.BytesIO(out)).pages:
                w.add_page(pg)
        b = io.BytesIO()
        w.write(b)
        out = b.getvalue()
    return out


def courriel(jour):
    m = EmailMessage()
    m['From'] = 'ZORVAL RH <rh@example.test>'
    m['To'] = 'durand@example.test'
    m['Subject'] = 'Planning du %d mars 2025' % jour
    m['Date'] = 'Mon, %02d Mar 2025 09:00:00 +0100' % jour
    m.set_content('Bonjour, voici votre planning modifié (heures supplémentaires). ZORVAL.')
    return bytes(m)


ENTETE = ['CONSEIL DE PRUD\'HOMMES DE VALBRUNE', 'RG n° 25/00123', 'CONCLUSIONS', 'POUR : Monsieur Paul DURAND', 'CONTRE : la société ZORVAL',
          'Le salarié produit son contrat (pièce n° 1) et ses bulletins (pièces n° 2 et 3).', 'PAR CES MOTIFS', 'Sous toutes réserves',
          'Fait à Valbrune, le 20 novembre 2026']


def acte_docx():
    return docx(ENTETE + ['BORDEREAU DES PIÈCES COMMUNIQUÉES'], [['N°', 'Intitulé']] + [list(x) for x in BORDEREAU])


def acte_pdf():
    return pdf(*(ENTETE + ['Pièces communiquées :'] + ['Pièce n° %s : %s' % x for x in BORDEREAU]))


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root = self.f.base / 'stockage'
        self.d = self.root / DOSSIER.lstrip('/')
        self.d.mkdir(parents=True)
        private_json(self.f.matter_file, [{'id': MID, 'client_name': 'DURAND', 'path': DOSSIER, 'references': [MID], 'aliases': ['DURAND'],
                                           'correspondents': []},
                                          {'id': 'DOS-002', 'client_name': 'MARTIN', 'path': '/Dossiers/DOS-002 - MARTIN c. KERVILAC', 'references': ['DOS-002'],
                                           'aliases': ['MARTIN'], 'correspondents': []}])
        (self.root / 'Dossiers/DOS-002 - MARTIN c. KERVILAC').mkdir(parents=True)
        self.f.c['nextcloud'] = {'roots': ['/Dossiers'], 'local_path': str(self.root), 'url': ''}
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.semer()

    def ecrire(self, rel, data):
        p = self.d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return DOSSIER + '/' + rel

    def semer(self):
        self.acte = self.ecrire('Actes/Conclusions DURAND 2026-11-20.docx', acte_docx())
        self.ecrire('Pièces/01 - Contrat de travail 03-01-2020.pdf', pdf('CONTRAT DE TRAVAIL', 'Entre ZORVAL et Paul DURAND.', pages=2))
        self.ecrire('Pièces/01 bis - Avenant au contrat.docx', docx(['AVENANT AU CONTRAT DE TRAVAIL', 'Durée du travail portée à 39 heures.']))
        self.ecrire('Pièces/02 - Bulletins de salaire 2024.pdf', pdf('BULLETINS DE SALAIRE 2024', pages=3))
        for j in (2, 5, 9):
            self.ecrire('Courriels/Courriel planning 2025-03-%02d.eml' % j, courriel(j))
        self.ecrire('Attestations/Attestation MARTIN.pdf', pdf('ATTESTATION de M. MARTIN, collègue.'))
        self.ecrire('Attestations/Attestation MARTIN signée.pdf', pdf('ATTESTATION signée de M. MARTIN.'))
        self.ecrire('Pièces/Lettre de licenciement 2025-04-15.png', PNG)
        self.ecrire('Notes/06 - Note interne heures supplementaires.docx', docx(['Note interne : stratégie sur les heures supplémentaires.']))
        self.ecrire('Pièces communiquées/Ancien bordereau/P01_contrat.pdf', pdf('Ancienne production'))
        self.originaux = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.d.rglob('*') if p.is_file()}

    def analyser(self, cle='cle-analyse-0001', acte=None):
        return P.analyser(self.desk, None, AVOCAT, MID, acte or {'chemin': self.acte}, cle)

    def ligne(self, v, numero):
        return next(l for l in v['lignes'] if l['numero'] == numero)

    def resoudre_doute(self, v):
        l = self.ligne(v, '4')
        signee = next(c['chemin'] for c in l['candidats'] if 'signée' in c['nom'])
        return P.modifier(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v['version'], 'ligne': l['rang'], 'action': 'choisir', 'chemin': signee})

    def travailler(self):
        self.desk.worker_id = 'essai'
        n = 0
        while self.desk.work_once() and n < 5:
            n += 1
        return n

    def sortie(self, v):
        return self.root / v['dossier_sortie'].lstrip('/')


# ------------------------------------------------------------------------------------------------ H1 et H2 : demande, bordereau
class Lecture(unittest.TestCase):
    def test_demandes_reconnues_et_ecartees(self):
        for oui, genre in (('Est-ce que tu peux préparer les pièces au soutien des conclusions devant le Conseil de prud\'hommes ?', 'conclusions'),
                           ('Prépare les pièces au soutien de ces conclusions', 'conclusions'), ('Constitue les pièces de l\'assignation', 'assignation'),
                           ('Peux-tu me rassembler toutes les pièces du bordereau de la requête ?', 'requete'), ('Prépare-moi les pièces visées au bordereau', 'acte')):
            self.assertEqual(P.detecter(oui), genre, oui)
        for non in ('Quelles pièces sont citées dans les conclusions ?', 'Prépare les conclusions en citant les pièces 1 à 3',
                    'Rédige une assignation', 'Prépare un courriel à DURAND', 'Prépare les pièces'):
            self.assertEqual(P.detecter(non), '', non)

    def test_bordereau_word_en_tableau(self):
        lu = P.lire_bordereau(P._texte_docx(acte_docx()))
        self.assertTrue(lu['section'])
        self.assertEqual([l['numero'] for l in lu['lignes']], ['1', '1 bis', '2', '3', '4', '5', '6', '7'])
        trois = lu['lignes'][3]
        self.assertTrue(trois['groupee'])
        self.assertEqual(trois['dates'], ['2025-03-02', '2025-03-05', '2025-03-09'])
        self.assertEqual(lu['lignes'][0]['date'], '2020-01-03')
        self.assertEqual(lu['lignes'][1]['cle'], '1 bis')

    def test_bordereau_pdf_lignes_et_non_comprises(self):
        texte = P.texte_acte('c.pdf', acte_pdf())[0] + '\nPièce n° 2 : en double\n12-1 Attestation complémentaire\nVoir aussi le dossier ancien'
        lu = P.lire_bordereau(texte)
        self.assertEqual([l['numero'] for l in lu['lignes']][:8], ['1', '1 bis', '2', '3', '4', '5', '6', '7'])
        self.assertIn('12-1', [l['numero'] for l in lu['lignes']])
        self.assertEqual(lu['doublons'], ['2'])
        self.assertTrue(lu['non_comprises'])
        # citation dans le corps de l'acte : jamais une ligne du bordereau
        self.assertNotIn('Le salarié produit', ' '.join(l['intitule'] for l in lu['lignes']))

    def test_sans_section_seules_les_lignes_piece(self):
        lu = P.lire_bordereau('Le salarié produit la pièce n° 4.\nPièce n° 1 : Contrat\nAutre paragraphe 3 sans rapport')
        self.assertFalse(lu['section'])
        self.assertEqual([(l['numero'], l['intitule']) for l in lu['lignes']], [('1', 'Contrat')])

    def test_numeros_dans_les_noms(self):
        for nom, attendu in (('Pièce 01 bis - Avenant.pdf', '1 bis'), ('P03_contrat.pdf', '3'), ('12-1 - Attestation.pdf', '12-1'),
                             ('2025-03-02 courriel.eml', None), ('Attestation MARTIN.pdf', None), ('07 Note.docx', '7')):
            self.assertEqual(P.numero_du_nom(nom), attendu, nom)
        self.assertEqual(P.infos_acte('Conclusions DURAND 2026-11-20.docx', '\n'.join(ENTETE))['type'], 'conclusions')
        infos = P.infos_acte('x.docx', '\n'.join(ENTETE))
        self.assertEqual((infos['date'], infos['rg']), ('2026-11-20', '25/00123'))
        self.assertIn('VALBRUNE', infos['juridiction'].upper())


# ------------------------------------------------------------------------------------------------ H3 : rapprochement, tableau
class Tableau(Base):
    def test_rapprochement_et_etats(self):
        v = self.analyser()
        etats = {l['numero']: l['etat'] for l in v['lignes']}
        self.assertEqual(etats, {'1': 'trouvee', '1 bis': 'trouvee', '2': 'trouvee', '3': 'trouvee', '4': 'doute', '5': 'trouvee', '6': 'exclue', '7': 'manquante'})
        self.assertEqual(len(self.ligne(v, '3')['fichiers']), 3)                       # pièce regroupée : un fichier par date
        self.assertIn('regroupée', self.ligne(v, '3')['raison'])
        self.assertTrue(self.ligne(v, '1')['fichiers'][0].endswith('01 - Contrat de travail 03-01-2020.pdf'))
        self.assertIn('Note interne', self.ligne(v, '6')['exclusion'])
        self.assertEqual(len(self.ligne(v, '4')['candidats']) >= 2, True)
        self.assertFalse(any('Pièces communiquées' in f['rel'] for f in v['fichiers_dossier']))   # anciens dossiers produits ignorés
        self.assertEqual(v['question_format'], 'Sous quel format souhaitez-vous recevoir les 5 pièces du bordereau ?')
        self.assertEqual(self.analyser()['preparation'], v['preparation'])            # même clé, même acte : même préparation
        self.assertFalse(list(self.d.glob('Pièces – *')))                             # rien n'est produit avant la validation

    def test_validation_doute_version_et_droits(self):
        v = self.analyser()
        with self.assertRaisesRegex(Stop, 'pieces_en_doute'):
            P.valider(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v['version']})
        v2 = self.resoudre_doute(v)
        self.assertEqual(self.ligne(v2, '4')['etat'], 'trouvee')
        with self.assertRaisesRegex(Stop, 'version_perimee'):                       # page qui n'est plus à jour : rien n'est écrasé
            P.modifier(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v['version'], 'ligne': 1, 'action': 'exclure'})
        with self.assertRaisesRegex(Stop, 'introuvable'):
            P.vue(self.desk, AVOCAT, 'DOS-002', v['preparation'])
        with self.assertRaisesRegex(Stop, 'introuvable'):                            # fichier d'un autre dossier
            P.modifier(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v2['version'], 'ligne': 1, 'action': 'choisir',
                                                                        'chemin': '/Dossiers/DOS-002 - MARTIN c. KERVILAC/x.pdf'})
        conf = self.ecrire('Correspondance confidentielle confrère.pdf', pdf('Lettre entre avocats'))
        with self.assertRaisesRegex(Stop, 'fichier_interne_non_communicable'):
            P.modifier(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v2['version'], 'ligne': 1, 'action': 'ajouter', 'chemin': conf})
        v3 = P.modifier(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v2['version'], 'ligne': self.ligne(v2, '6')['rang'], 'action': 'reintegrer'})
        self.assertEqual(self.ligne(v3, '6')['etat'], 'trouvee')                     # repère du nom seulement : réintégrable par l'avocat
        v4 = P.modifier(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v3['version'], 'ligne': self.ligne(v3, '6')['rang'], 'action': 'exclure'})
        v5 = P.valider(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v4['version']})
        self.assertEqual(v5['etat'], 'validee')
        self.assertTrue(all(len(x['sha256']) == 64 for l in v5['lignes'] if l['etat'] == 'trouvee' for x in l['empreintes'].values()))
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            P.vue(self.desk, ('x@example.test', ''), MID, v['preparation'])

    def test_annexes_et_ia_a_verifier(self):
        v = self.analyser(acte={'texte': P._texte_docx(acte_docx()) + '\nUne ligne bizarre sans numéro', 'nom': 'conclusions.docx'})
        un = self.ligne(v, '1')
        v = P.modifier(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v['version'], 'ligne': un['rang'], 'action': 'ajouter',
                                                                        'chemin': DOSSIER + '/Attestations/Attestation MARTIN.pdf'})
        self.assertEqual(len(self.ligne(v, '1')['fichiers']), 2)
        self.assertEqual(v['non_comprises'], ['Une ligne bizarre sans numéro'])

        class Modele:
            appels = []

            def complete(self, messages, temperature=None, max_tokens=0, json_schema=None):
                self.appels.append(messages)
                return json.dumps({'pieces': [{'ligne': 0, 'numero': '9', 'intitule': 'Relevé d’heures', 'date': '2025-02-01'},
                                              {'ligne': 0, 'numero': '1', 'intitule': 'Doublon refusé', 'date': ''}]})
        self.desk.setting('missions567:pause', True)
        with self.assertRaisesRegex(Stop, 'ia_non_permise'):
            P.proposer_ia(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v['version']}, Modele())
        self.desk.setting('missions567:pause', False)
        v = P.proposer_ia(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v['version']}, Modele())
        neuf = self.ligne(v, '9')
        self.assertTrue(neuf['a_verifier'])
        self.assertEqual(neuf['source'], 'ia')
        self.assertIn('à vérifier', neuf['raison'])
        self.assertEqual([l['numero'] for l in v['lignes']].count('1'), 1)
        self.assertEqual(v['non_comprises'], [])
        self.assertIn('DONNÉES', Modele.appels[0][0]['content'])


# ------------------------------------------------------------------------------------------------ H4 et H5 : format, production
class Production(Base):
    def valider(self):
        v = self.resoudre_doute(self.analyser())
        return P.valider(self.desk, None, AVOCAT, MID, v['preparation'], {'version': v['version']})

    def produire(self, v, **options):
        corps = {'version': v['version'], 'cle': 'cle-production-0001', 'format': 'separes_et_fusionne', 'tampon': True, 'noms': True, 'decoupage': False, 'limite_mo': 10}
        corps.update(options)
        return P.produire(self.desk, AVOCAT, MID, v['preparation'], corps)

    def test_separes_et_fusionne_bout_en_bout(self):
        from agent._vendor import pypdf
        v = self.valider()
        recu = self.produire(v, decoupage=True, limite_mo=1)
        self.assertEqual(recu['etat'], 'en_attente')
        self.assertEqual(self.produire(v, decoupage=True, limite_mo=1)['job'], recu['job'])          # même clé : même travail
        self.assertEqual(P.preference(self.desk)['limite_mo'], 1)                                  # réponse gardée comme préférence
        self.assertGreaterEqual(self.travailler(), 1)
        v = P.vue(self.desk, AVOCAT, MID, v['preparation'])
        self.assertEqual(v['etat'], 'terminee', v.get('erreur'))
        sortie = self.sortie(v)
        self.assertEqual(sortie.name, 'Pièces – Conclusions du 20 novembre 2026')
        r = v['resultat']
        lo = libreoffice()
        attendues = {'1', '2', '3', '4', '5'} | ({'1 bis'} if lo else set())
        self.assertEqual({p['numero'] for p in r['produites']}, attendues)
        if not lo:
            self.assertEqual([e['numero'] for e in r['echecs']], ['1 bis'])                         # échec signalé, fichier jamais remplacé
        self.assertEqual([m['numero'] for m in r['manquantes']], ['7'])
        self.assertEqual([x['numero'] for x in r['exclues']], ['6'])
        noms = sorted(p.name for p in sortie.glob('*.pdf'))
        self.assertIn('Pièce 01 - Contrat de travail du 3 janvier 2020.pdf', noms)
        self.assertIn('Pièce 03 - Courriels des 2, 5 et 9 mars 2025.pdf', noms)
        if lo:
            self.assertIn('Pièce 01 bis - Avenant au contrat de travail.pdf', noms)
        # pièce regroupée : trois courriels convertis en un PDF ; tampon « Pièce n° 3 » sur la première page
        trois = pypdf.PdfReader(str(sortie / 'Pièce 03 - Courriels des 2, 5 et 9 mars 2025.pdf'))
        self.assertEqual(len(trois.pages), 3)
        self.assertIn('PIÈCE N° 3', trois.pages[0].extract_text())
        self.assertNotIn('PIÈCE N° 3', trois.pages[1].extract_text())
        # dossier fusionné : intercalaires, pagination continue, signets
        fusion = pypdf.PdfReader(str(self.root / r['fusion'].lstrip('/')))
        pages_pieces = sum(p['pages'] for p in r['produites'])
        self.assertEqual(len(fusion.pages), pages_pieces + len(r['produites']))
        self.assertIn('Page 1 / %d' % len(fusion.pages), fusion.pages[0].extract_text())
        self.assertIn('PIÈCE N° 1', fusion.pages[0].extract_text())
        signets = [o for o in fusion.outline if not isinstance(o, list)]
        self.assertEqual([o.title.split(' – ')[0] for o in signets], ['Pièce n° %s' % n for n in (['1', '1 bis', '2', '3', '4', '5'] if lo else ['1', '2', '3', '4', '5'])])
        enfants = [o for o in fusion.outline if isinstance(o, list)]
        self.assertEqual([len(x) for x in enfants], [3])                                             # pièce 3 : un sous-signet par courriel
        self.assertEqual(fusion.get_destination_page_number(signets[0]), 0)
        # bordereau autonome (Word et PDF), sans la pièce exclue
        b = zipfile.ZipFile(self.root / r['bordereau_docx'].lstrip('/')).read('word/document.xml').decode()
        self.assertIn('1 bis', b)
        self.assertIn('Attestation Pôle emploi', b)
        self.assertNotIn('heures supplémentaires', b)
        self.assertGreaterEqual(len(pypdf.PdfReader(str(self.root / r['bordereau_pdf'].lstrip('/'))).pages), 1)
        # découpage e-Barreau et compte rendu avec empreintes
        self.assertTrue((sortie / 'Envois e-Barreau' / 'LISEZMOI.txt').is_file())
        self.assertTrue(list((sortie / 'Envois e-Barreau').glob('Envoi 1/*.pdf')))
        cr = (sortie / 'Compte rendu de préparation.txt').read_text(encoding='utf-8')
        self.assertIn('PIÈCES MANQUANTES (à fournir) (1)', cr)
        self.assertIn('Pièce n° 7 – Attestation Pôle emploi', cr)
        self.assertIn(hashlib.sha256((self.d / 'Pièces/02 - Bulletins de salaire 2024.pdf').read_bytes()).hexdigest(), cr)
        self.assertIn('Rien n’a été envoyé ni déposé', cr)
        # originaux intacts
        self.assertEqual({p: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.originaux}, self.originaux)
        self.assertEqual(r['pdf_produits'][-1], r['fusion'])

    def test_un_seul_pdf_et_echec_de_conversion(self):
        self.ecrire('Pièces/07 - Attestation Pôle emploi.msg', b'\xd0\xcf\x11\xe0 courriel Outlook fictif')
        v = self.valider()
        self.assertEqual(self.ligne(v, '7')['etat'], 'trouvee')
        self.produire(v, format='unique', tampon=False, noms=False)
        self.travailler()
        v = P.vue(self.desk, AVOCAT, MID, v['preparation'])
        self.assertEqual(v['etat'], 'terminee')
        sortie = self.sortie(v)
        pdfs = sorted(p.name for p in sortie.glob('*.pdf'))
        self.assertEqual(len(pdfs), 2, pdfs)                                                        # dossier unique + bordereau
        echecs = {e['numero']: e['motif'] for e in v['resultat']['echecs']}
        self.assertIn('7', echecs)
        self.assertIn('.msg', echecs['7'])
        self.assertTrue(all(not p['fichier'] for p in v['resultat']['produites']))

    def test_reprise_sans_doublon(self):
        v = self.valider()
        self.produire(v)
        ecrire = P._ecrire
        compte = {'n': 0}

        def panne(*a, **k):
            compte['n'] += 1
            if compte['n'] == 3:
                raise Stop('stockage_injoignable')
            return ecrire(*a, **k)
        P._ecrire = panne
        try:
            self.travailler()
        finally:
            P._ecrire = ecrire
        v = P.vue(self.desk, AVOCAT, MID, v['preparation'])
        self.assertEqual(v['etat'], 'interrompue')
        deja = sorted(p.name for p in self.sortie(v).glob('*.pdf'))
        self.assertEqual(len(deja), 2)
        P.produire(self.desk, AVOCAT, MID, v['preparation'], {'version': v['version'], 'cle': 'cle-reprise-00001'})
        self.travailler()
        v = P.vue(self.desk, AVOCAT, MID, v['preparation'])
        self.assertEqual(v['etat'], 'terminee')
        self.assertEqual(len(list(self.root.joinpath(DOSSIER.lstrip('/')).glob('Pièces – *'))), 1)    # un seul dossier de sortie
        noms = [p.name for p in self.sortie(v).rglob('*')]
        self.assertFalse([n for n in noms if '(2)' in n], noms)                                     # aucun doublon

    @unittest.skipUnless(libreoffice(), 'LibreOffice absent')
    def test_libreoffice_reel(self):
        data, motif = P._office_pdf(docx(['AVENANT AU CONTRAT DE TRAVAIL']), '.docx')
        self.assertTrue(data and data.startswith(b'%PDF'), motif)
        _, moteur = P.bordereau_pdf(P.bordereau_docx(['Affaire : DURAND c. ZORVAL'], [P._ligne(1, '1 bis', 'Avenant', '')]), [], [])
        self.assertEqual(moteur, 'libreoffice')


# ------------------------------------------------------------------------------------------------ carte de l'assistant
class Assistant(Base):
    def test_demande_avec_acte_joint_et_relecture_de_la_carte(self):
        from agent import missions567
        from agent.improvements36 import upload_attachment
        jointe = upload_attachment(self.desk, acte_docx(), 'Conclusions DURAND.docx', MID, '')
        data = {'instruction': 'Est-ce que tu peux préparer les pièces au soutien des conclusions devant le Conseil de prud\'hommes ?',
                'request_key': 'demande-pieces-000000001', 'matter': MID, 'attachments': [jointe['attachment_id']], 'intent': 'auto', 'context': {}}
        carte = missions567.create(self.desk, data, 'cabinet')
        self.assertEqual(carte['kind'], 'pieces56117')
        self.assertTrue(carte['id'].startswith('p117h-'))
        self.assertTrue(carte['pieces']['preparation'], carte['pieces'].get('message'))
        self.assertEqual(missions567.create(self.desk, data, 'cabinet'), carte)                  # même clé : même carte, aucune seconde lecture
        self.assertEqual(P.carte_mission(self.desk, carte['id'], 'cabinet'), carte)
        with self.assertRaisesRegex(Stop, 'mission_absente'):
            P.carte_mission(self.desk, carte['id'], 'autre@example.test')
        v = P.vue(self.desk, ('cabinet', 'administrateur'), MID, carte['pieces']['preparation'])
        self.assertEqual(v['acte']['origine'], 'piece_jointe')
        self.assertEqual([l['numero'] for l in v['lignes']], ['1', '1 bis', '2', '3', '4', '5', '6', '7'])   # tableau Word lu cellule par cellule

    def test_demande_sans_acte_propose_les_derniers_actes(self):
        from agent import missions567
        carte = missions567.create(self.desk, {'instruction': 'Prépare les pièces au soutien de l\'assignation', 'request_key': 'demande-pieces-000000002',
                                               'matter': '', 'attachments': [], 'intent': 'auto', 'context': {}}, 'cabinet')
        self.assertEqual(carte['kind'], 'pieces56117')
        acteur = ('cabinet', 'administrateur')
        etat = P.etat_demande(self.desk, None, acteur, carte['pieces']['demande'])
        self.assertIn(MID, [d['id'] for d in etat['dossiers']])
        etat = P.choisir_dossier(self.desk, None, acteur, carte['pieces']['demande'], {'dossier': MID})
        self.assertEqual(etat['actes'][0]['chemin'], self.acte)
        etat = P.choisir_acte(self.desk, None, acteur, carte['pieces']['demande'], {'chemin': self.acte})
        self.assertTrue(etat['preparation'])
        self.assertEqual(P.carte_mission(self.desk, carte['id'], 'cabinet')['pieces']['preparation'], etat['preparation'])

    def test_une_question_ordinaire_reste_une_mission(self):
        self.assertEqual(P.detecter('Quelles sont les pièces citées dans les conclusions ?'), '')

    def test_declarations(self):
        from agent import arret5643, desk as D, export5688, standalone_auth, web
        self.assertIn('pieces56117', D.JOBS)
        self.assertIn('pieces56117', arret5643.DETERMINISTIC)
        self.assertIn('pieces56117', web.JOB_LABELS)
        self.assertIn('pieces56117', export5688.MODULES_DECLARANTS)
        self.assertTrue(P.allowed('assistant', 'POST', 'm56117/pieces/DOS-001/p117h-x/valider'))
        self.assertFalse(P.allowed('stagiaire', 'GET', 'm56117/pieces/DOS-001/p117h-x'))
        self.assertTrue(standalone_auth.__dict__)


if __name__ == '__main__':
    unittest.main()
