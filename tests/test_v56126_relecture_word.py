"""5.6.126 (lot WR) : « Relire ce contrat » rend le contrat du client RÉVISÉ et COMMENTÉ (décision D1 de l'avocat, 18 décembre 2026).

Recette du cahier : trois contrats fictifs (accord de confidentialité, prestation de services, bail commercial) ; chaque révision s'accepte
ou se refuse et redonne exactement le texte proposé ou le texte d'origine ; aucune perte de mise en forme (passages non touchés recopiés
à l'identique, passages touchés coupés avec LEUR mise en forme) ; ce qui ne s'écrit pas proprement devient un commentaire, jamais une
écriture approximative ; aucune donnée interne (position du playbook) dans le fichier ; document d'origine jamais modifié.
Données fictives, aucun modèle ni réseau.
"""
import io
import re
import unittest
import xml.etree.ElementTree as ET
import zipfile

from agent import docx_suivi56122 as D, relecture_word56126 as RW

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
GRAS = '<w:rPr><w:b/></w:rPr>'
ITALIQUE = '<w:rPr><w:i/><w:sz w:val="22"/></w:rPr>'


def run(texte, rpr=''):
    return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, texte.replace('&', '&amp;').replace('<', '&lt;'))


def para(*runs, style=''):
    ppr = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else ''
    return '<w:p>%s%s</w:p>' % (ppr, ''.join(runs))


def docx(paragraphes):
    corps = ''.join(paragraphes)
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="%s" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:body>%s<w:sectPr/></w:body></w:document>' % (W, corps))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/_rels/document.xml.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr('word/styles.xml', '<?xml version="1.0" encoding="UTF-8"?><w:styles xmlns:w="%s"><w:style w:type="paragraph" w:styleId="Titre1">'
                   '<w:name w:val="heading 1"/></w:style></w:styles>' % W)
        z.writestr('word/document.xml', document)
    return out.getvalue()


def partie(raw, nom='word/document.xml'):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return z.read(nom).decode('utf-8') if nom in z.namelist() else ''


def accepter(xml):
    """Texte des paragraphes après « Tout accepter » : suppressions retirées, insertions gardées."""
    xml = re.sub(r'<w:del\b.*?</w:del>', '', xml, flags=re.S)
    return [''.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', p)) for p in re.findall(r'<w:p\b.*?</w:p>', xml, re.S)]


def refuser(xml):
    """Texte des paragraphes après « Tout refuser » : insertions retirées, suppressions rétablies."""
    xml = re.sub(r'<w:ins\b[^/]*?>.*?</w:ins>', '', xml, flags=re.S).replace('w:delText', 'w:t')
    return [''.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', p)) for p in re.findall(r'<w:p\b.*?</w:p>', xml, re.S)]


NDA = [para(run('ACCORD DE CONFIDENTIALITÉ'), style='Titre1'),
       para(run('Entre '), run('ORVALDE SAS', GRAS), run(' et '), run('BELCASTE SARL', GRAS), run(' (sociétés fictives).')),
       para(run('Article 1 — Durée'), style='Titre1'),
       para(run('Les obligations de confidentialité durent dix ans à compter de la signature.')),
       para(run('Article 2 — Exceptions'), style='Titre1'),
       para(run('Ne sont pas confidentielles les informations '), run('publiquement disponibles', ITALIQUE), run(' à la date de leur communication.'))]
PRESTATION = [para(run('CONTRAT DE PRESTATION DE SERVICES'), style='Titre1'),
              para(run('Le prix est de 1 200 euros hors taxes par an, révisable à la seule initiative du prestataire.')),
              para(run('La responsabilité du prestataire est plafonnée à 50 euros.')),
              para(run('Voir les conditions en ligne : '), '<w:fldSimple w:instr="HYPERLINK &quot;https://exemple.test&quot;">' + run('exemple.test') + '</w:fldSimple>'),
              para(run('Paiement à'), '<w:r><w:tab/></w:r>', run('trente jours.'))]
BAIL = [para(run('BAIL COMMERCIAL'), style='Titre1'),
        para(run('Le bail est consenti pour neuf années entières et consécutives.')),
        para(run('Le loyer est payable trimestriellement et d’avance.')),
        para(run('Le loyer est payable trimestriellement et d’avance.')),
        para(run('Le preneur ne pourra céder son droit au bail qu’à l’acquéreur de son fonds.'))]


def prop(ancre, nouveau, motif='', titre='Clause', position=''):
    return {'clause_titre': titre, 'ancre': ancre, 'texte_propose': nouveau, 'motif_externe': motif, 'position': position, 'risque': 'eleve'}


class Ecart(unittest.TestCase):
    def test_portion_minimale(self):
        for ancien, nouveau in (('La durée est de dix ans.', 'La durée est de cinq ans.'), ('Le prix est payé.', 'Le prix est payé comptant.'),
                                ('Le délai court.', 'Le délai de 30 jours court.'), ('A B C', 'A C'), ('x', 'y')):
            debut, fin, ajout = D.ecart(ancien, nouveau)
            self.assertEqual(ancien[:debut] + ajout + ancien[fin:], nouveau)
        self.assertEqual(D.ecart('Le prix est payé.', 'Le prix est payé comptant.')[:2], (16, 16))   # insertion pure : rien supprimé
        self.assertIsNone(D.ecart('Identique.', 'Identique.'))


class Accord(unittest.TestCase):
    """Accord de confidentialité : révision au plus juste dans un paragraphe simple et dans un paragraphe à plusieurs mises en forme."""
    def setUp(self):
        self.raw = docx(NDA)
        self.props = [prop('Les obligations de confidentialité durent dix ans à compter de la signature.',
                           'Les obligations de confidentialité durent cinq ans à compter de la signature.', 'Une durée de cinq ans est l’usage.', 'Durée',
                           position='Plafond interne : trois ans, repli à cinq ans'),
                      prop('Ne sont pas confidentielles les informations publiquement disponibles à la date de leur communication.',
                           'Ne sont pas confidentielles les informations publiquement disponibles ou déjà connues du destinataire à la date de leur communication.',
                           'Exception habituelle.', 'Exceptions')]
        self.out, self.bilan = RW.reviser(self.raw, self.props)
        self.xml = partie(self.out)

    def test_seule_la_portion_qui_change_est_revisee(self):
        self.assertEqual(len(self.bilan['revisions']), 2)
        self.assertEqual(re.findall(r'<w:delText[^>]*>([^<]*)</w:delText>', self.xml), ['dix'])
        self.assertEqual(re.findall(r'<w:ins\b[^>]*><w:r>(?:<w:rPr>.*?</w:rPr>)?<w:t[^>]*>([^<]*)</w:t>', self.xml),
                         ['cinq', 'ou déjà connues du destinataire '])

    def test_accepter_ou_refuser_redonne_le_texte_exact(self):
        origine = accepter(partie(self.raw))
        self.assertEqual(refuser(self.xml), origine)
        attendu = list(origine)
        attendu[3] = self.props[0]['texte_propose']
        attendu[5] = self.props[1]['texte_propose']
        self.assertEqual(accepter(self.xml), attendu)

    def test_mise_en_forme_conservee(self):
        self.assertIn(run('ORVALDE SAS', GRAS), self.xml)                   # paragraphe non touché : recopié à l'identique
        self.assertIn(run('publiquement disponibles', ITALIQUE), self.xml)  # passage voisin d'une insertion : intact
        self.assertIn('<w:pStyle w:val="Titre1"/>', self.xml)
        self.assertEqual(partie(self.out, 'word/styles.xml'), partie(self.raw, 'word/styles.xml'))

    def test_motif_en_commentaire_sans_donnee_interne(self):
        com = partie(self.out, 'word/comments.xml')
        self.assertIn('Motif : Une durée de cinq ans est l’usage.', com)
        self.assertIn('w:author="AxiorHub (IA)"', com)
        self.assertNotIn('Plafond interne', com + self.xml)                 # position du playbook : jamais dans le fichier
        self.assertNotIn('repli', com + self.xml)
        self.assertIn('comments.xml', partie(self.out, 'word/_rels/document.xml.rels'))
        self.assertIn('trackRevisions', partie(self.out, 'word/settings.xml'))
        for nom in ('word/document.xml', 'word/comments.xml', 'word/settings.xml', '[Content_Types].xml'):
            ET.fromstring(partie(self.out, nom))                             # XML bien formé

    def test_original_intact(self):
        self.assertEqual(accepter(partie(self.raw))[3], 'Les obligations de confidentialité durent dix ans à compter de la signature.')
        self.assertNotIn('<w:del', partie(self.raw))


class Prestation(unittest.TestCase):
    """Prestation de services : paragraphe à champ ou tabulation → commentaire ; deuxième proposition sur un même paragraphe → commentaire."""
    def setUp(self):
        self.raw = docx(PRESTATION)

    def test_paragraphe_complexe_devient_commentaire(self):
        out, bilan = RW.reviser(self.raw, [prop('Voir les conditions en ligne : exemple.test', 'Les conditions sont annexées au contrat.', 'Clarté.'),
                                           prop('Paiement à\ttrente jours.', 'Paiement à quarante-cinq jours.', 'Délai légal.')])
        self.assertEqual(bilan['revisions'], [])
        self.assertEqual(len(bilan['commentaires']), 2)
        xml, com = partie(out), partie(out, 'word/comments.xml')
        self.assertNotIn('<w:del', xml)
        self.assertNotIn('<w:ins', xml)
        self.assertIn('« Les conditions sont annexées au contrat. »', com)
        self.assertIn('non écrite dans le texte', com)
        self.assertIn('<w:fldSimple', xml)                                   # le champ reste en place
        self.assertEqual(accepter(xml), accepter(partie(self.raw)))           # texte du contrat inchangé

    def test_deux_propositions_sur_un_paragraphe(self):
        ancre = 'Le prix est de 1 200 euros hors taxes par an, révisable à la seule initiative du prestataire.'
        out, bilan = RW.reviser(self.raw, [prop(ancre, 'Le prix est de 1 200 euros hors taxes par an, ferme.', 'Prix ferme.'),
                                           prop(ancre, 'Le prix est de 1 000 euros hors taxes par an.', 'Prix réduit.')])
        self.assertEqual(len(bilan['revisions']), 1)
        self.assertEqual(bilan['commentaires'][0]['raison'], RW.RAISONS['deja'])
        self.assertIn('1 000 euros', partie(out, 'word/comments.xml'))
        self.assertEqual(refuser(partie(out)), accepter(partie(self.raw)))

    def test_recapitulatif(self):
        out, bilan = RW.reviser(self.raw, [prop('La responsabilité du prestataire est plafonnée à 50 euros.',
                                                'La responsabilité du prestataire est plafonnée au prix annuel.', 'Plafond adapté.', 'Responsabilité'),
                                           prop('Paiement à\ttrente jours.', 'Paiement à quarante-cinq jours.', '', 'Paiement'),
                                           prop('Clause inexistante.', 'Texte.', '', 'Assurance')])
        recap = RW.recapitulatif(bilan, ['Le client accepte-t-il un plafond égal au prix annuel ?'], ['Confidentialité'])
        self.assertEqual(recap['modifie'], ['Responsabilité : révision suivie dans le texte.'])
        self.assertEqual(len(recap['a_decider']), 4)
        self.assertTrue(recap['a_decider'][0].startswith('Paiement : proposition en commentaire'))
        self.assertIn('Assurance', recap['a_decider'][1])
        self.assertIn('Clause absente : Confidentialité', recap['a_decider'][2])
        self.assertTrue(recap['a_decider'][3].startswith('Question : '))


class Bail(unittest.TestCase):
    """Bail commercial : paragraphe en double (ancre ambiguë) jamais modifié ; rien à écrire → aucun fichier."""
    def setUp(self):
        self.raw = docx(BAIL)

    def test_ancre_ambigue_jamais_ecrite(self):
        out, bilan = RW.reviser(self.raw, [prop('Le loyer est payable trimestriellement et d’avance.', 'Le loyer est payable mensuellement et d’avance.'),
                                           prop('Le bail est consenti pour neuf années entières et consécutives.',
                                                'Le bail est consenti pour douze années entières et consécutives.', 'Durée longue.')])
        self.assertEqual(len(bilan['non_reportees']), 1)
        self.assertEqual(len(bilan['revisions']), 1)
        self.assertEqual(accepter(partie(out))[2:4], ['Le loyer est payable trimestriellement et d’avance.'] * 2)

    def test_rien_a_ecrire(self):
        out, bilan = RW.reviser(self.raw, [prop('Le bail est consenti pour neuf années entières et consécutives.',
                                                'Le bail est consenti pour neuf années entières et consécutives.')])
        self.assertIsNone(out)
        self.assertEqual(bilan, RW.bilan_vide())

    def test_insertion_pure_reprend_la_mise_en_forme(self):
        out, _ = RW.reviser(self.raw, [prop('Le preneur ne pourra céder son droit au bail qu’à l’acquéreur de son fonds.',
                                            'Le preneur ne pourra céder son droit au bail qu’à l’acquéreur de son fonds de commerce.')])
        xml = partie(out)
        self.assertNotIn('<w:del ', xml)
        self.assertIn('<w:t xml:space="preserve"> de commerce</w:t>', xml)


class RelireCeContrat(unittest.TestCase):
    """Bout en bout : « Relire ce contrat » (faux modèle local du lot PC) rend un NOUVEAU fichier révisé et commenté, l'original reste intact."""
    def setUp(self):
        import test_v56121_prise_en_charge as T
        self.T = T
        self.cas = T.RelireCeContrat('test_word_modifications_suivies_et_tableau_avec_playbook_par_defaut')
        self.cas.setUp()
        self.addCleanup(self.cas.doCleanups)

    def test_fichier_revise_recapitulatif_et_original_intact(self):
        chemin = self.cas.stockage / self.T.CONTRAT.lstrip('/')
        avant = chemin.read_bytes()
        v = self.cas.lancer()
        r = v['resultat']
        self.assertEqual(chemin.read_bytes(), avant)                                   # l'original n'est jamais écrasé
        revise = r['fichiers'][0]
        self.assertIn('révisé par AxiorHub', revise['nom'])
        raw = (self.cas.stockage / revise['chemin'].lstrip('/')).read_bytes()
        self.assertIn('<w:del ', partie(raw))
        com = partie(raw, 'word/comments.xml')
        self.assertIn('Motif :', com)
        from agent import trames_defaut56121 as TD
        for regle in TD.playbook_pour(self.cas.desk)['regles']:                        # aucune position du playbook dans le fichier
            if len(regle.get('position') or '') > 20:
                self.assertNotIn(regle['position'][:40], partie(raw) + com)
        self.assertEqual(len(r['recapitulatif']['modifie']), r['modifications'])
        self.assertTrue(r['recapitulatif']['a_decider'])
        self.assertIn('Contrat révisé', v['message'] or r.get('message', ''))

    def test_competence_de_revue_d_un_pack_sans_playbook_du_cabinet(self):
        from agent import competences5632 as c32, packs_competences56126 as PK
        from faux_pec56121 import CLAUSES, docx_paragraphes
        chemin = self.cas.stockage / self.T.CONTRAT.lstrip('/')
        chemin.write_bytes(docx_paragraphes(['ACCORD DE CONFIDENTIALITÉ (NDA)'] + CLAUSES[1:]))
        v = self.cas.lancer()
        self.assertNotIn('Compétence fournie', [u['genre'] for u in v['resultat']['utilisees']])   # pack désactivé : rien
        c32.ensure_builtin(self.cas.desk)
        PK.activer(self.cas.desk, 'avocat@cabinet.example.test', 'avocat', 'general', True)
        v = self.cas.lancer()
        fournies = [u['libelle'] for u in v['resultat']['utilisees'] if u['genre'] == 'Compétence fournie']
        self.assertEqual(fournies, ['Revue d\'un accord de confidentialité (NDA)'])


if __name__ == '__main__':
    unittest.main()
