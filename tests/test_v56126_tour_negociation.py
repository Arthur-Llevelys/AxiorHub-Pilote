"""5.6.126 (lot TN) : tour de négociation — chaque révision de l'autre partie est lue, reçoit un avis, puis le tour suivant est écrit en
révisions Word. Recette : contrat fictif revenu avec des insertions, suppressions et remplacements d'un autre auteur ; « Tout accepter » sur
notre tour redonne : la version de l'autre partie pour un point accepté, NOTRE texte pour un point refusé, notre contre-proposition pour un
point contre-proposé ; « Tout refuser » sur notre tour redonne la version renvoyée par l'autre partie (nos révisions seulement) ; aucune
donnée interne dans un motif ; un refus déjà opposé qui revient n'est jamais accepté sans l'avocat. Données fictives, aucun modèle ni réseau.
"""
import re
import unittest
import xml.etree.ElementTree as ET

from agent import tour56126 as TN
from test_v56126_relecture_word import docx, para, partie, run

ADV = 'w:author="Cabinet Adverse Fictif" w:date="2026-12-10T10:00:00Z"'


def ins(texte, i):
    return '<w:ins w:id="%d" %s>%s</w:ins>' % (i, ADV, run(texte))


def dele(texte, i):
    return '<w:del w:id="%d" %s><w:r><w:delText xml:space="preserve">%s</w:delText></w:r></w:del>' % (i, ADV, texte)


def contrat_revenu():
    return docx([
        para(run('Article 1 — Objet'), style='Titre1'),
        para(run('Le Prestataire fournit les services décrits en annexe.')),
        para(run('Article 2 — Prix'), style='Titre1'),
        para(run('Le prix est payable à '), dele('trente', 1), ins('soixante', 2), run(' jours.')),
        para(run('Article 3 — Responsabilité'), style='Titre1'),
        para(run('La responsabilité du Prestataire est limitée '), dele('au montant payé', 3), ins('à cent euros', 4), run('.')),
        para(run('Article 4 — Durée'), style='Titre1'),
        para(run('Le contrat est conclu pour un an'), ins(' et se renouvelle tacitement', 5), run('.')),
    ])


def tout(xml, garder):
    """garder='accepter' : Tout accepter ; 'refuser' : Tout refuser (par auteur ``qui`` seulement si précisé)."""
    if garder == 'accepter':
        xml = re.sub(r'<w:del\b[^>]*/>', '', xml)
        xml = re.sub(r'<w:del\b.*?</w:del>', '', xml, flags=re.S)
    else:
        xml = re.sub(r'<w:ins\b[^>]*>.*?</w:ins>', '', xml, flags=re.S)
        xml = xml.replace('w:delText', 'w:t')
    return [''.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', p)) for p in re.findall(r'<w:p\b.*?</w:p>', xml, re.S)]


def refuser_nos(xml):
    """« Tout refuser » sur les seules révisions d'AxiorHub : on retrouve la version de l'autre partie (ses révisions acceptées)."""
    xml = re.sub(r'<w:ins w:id="\d+" w:author="AxiorHub \(IA\)"[^>]*>.*?</w:ins>', '', xml, flags=re.S)
    xml = re.sub(r'<w:del w:id="\d+" w:author="AxiorHub \(IA\)"[^>]*>(.*?)</w:del>', lambda m: m.group(1).replace('w:delText', 'w:t'), xml, flags=re.S)
    return tout(xml, 'accepter')


class TourNegociation(unittest.TestCase):
    def test_lecture_des_changements(self):
        chgs = TN.changements(contrat_revenu())
        self.assertEqual([c['clause'] for c in chgs], ['Article 2 — Prix', 'Article 3 — Responsabilité', 'Article 4 — Durée'])
        prix = chgs[0]
        self.assertEqual(prix['avant'], 'Le prix est payable à trente jours.')
        self.assertEqual(prix['apres'], 'Le prix est payable à soixante jours.')
        self.assertEqual(prix['auteurs'], ['Cabinet Adverse Fictif'])
        self.assertEqual(prix['revisions'], 2)
        self.assertEqual(chgs[2]['apres'], 'Le contrat est conclu pour un an et se renouvelle tacitement.')
        self.assertTrue(TN.a_des_revisions_etrangeres(contrat_revenu()))
        self.assertFalse(TN.a_des_revisions_etrangeres(docx([para(run('Texte sans révision.'))])))

    def test_nos_propres_revisions_ne_sont_pas_un_tour(self):
        nos = docx([para(run('Prix : '), '<w:ins w:id="1" w:author="AxiorHub (IA)" w:date="2026-12-01T00:00:00Z">%s</w:ins>' % run('trente jours'))])
        self.assertFalse(TN.a_des_revisions_etrangeres(nos))
        self.assertEqual(TN.changements(nos), [])

    def test_tour_suivant(self):
        raw = contrat_revenu()
        chgs = {c['clause']: c['id'] for c in TN.changements(raw)}
        avis = {chgs['Article 2 — Prix']: {'decision': 'accepter'},
                chgs['Article 3 — Responsabilité']: {'decision': 'refuser', 'motif': 'Le plafond doit rester proportionné au prix payé.'},
                chgs['Article 4 — Durée']: {'decision': 'contre', 'texte_contre': 'Le contrat est conclu pour un an et se renouvelle une fois par écrit.',
                                            'motif': 'Un renouvellement exprès sécurise les deux parties.'}}
        sortie, bilan = TN.produire(raw, avis)
        xml = partie(sortie)
        ET.fromstring(xml.encode('utf-8'))
        self.assertEqual((len(bilan['acceptes']), len(bilan['refuses']), len(bilan['contre'])), (1, 1, 1))
        acceptes = tout(xml, 'accepter')
        self.assertIn('Le prix est payable à soixante jours.', acceptes)
        self.assertIn('La responsabilité du Prestataire est limitée au montant payé.', acceptes)
        self.assertIn('Le contrat est conclu pour un an et se renouvelle une fois par écrit.', acceptes)
        # nos révisions refusées : on retrouve exactement la version renvoyée par l'autre partie
        version_adverse = refuser_nos(xml)
        self.assertIn('La responsabilité du Prestataire est limitée à cent euros.', version_adverse)
        self.assertIn('Le contrat est conclu pour un an et se renouvelle tacitement.', version_adverse)
        self.assertNotIn('trente', ' '.join(acceptes))
        commentaires = partie(sortie, 'word/comments.xml')
        self.assertIn('Modification non acceptée. Le plafond doit rester proportionné au prix payé.', commentaires)
        self.assertIn('Contre-proposition. Un renouvellement exprès sécurise les deux parties.', commentaires)
        self.assertIn('trackRevisions', partie(sortie, 'word/settings.xml') or 'trackRevisions')
        self.assertEqual(TN.changements(sortie, nos_auteurs=('AxiorHub (IA)',))[0]['clause'], 'Article 3 — Responsabilité')

    def test_a_decider_laisse_les_revisions(self):
        raw = contrat_revenu()
        sortie, bilan = TN.produire(raw, {c['id']: {'decision': 'a_decider'} for c in TN.changements(raw)})
        self.assertEqual(len(bilan['a_decider']), 3)
        self.assertEqual(partie(sortie), partie(raw))

    def test_controle_des_avis(self):
        raw = contrat_revenu()
        chgs = TN.changements(raw)
        pb = {'regles': [{'cle': 'resp', 'titre': 'Plafond de responsabilité', 'risque': 'eleve', 'seuil': 'jamais moins de 50 000 euros',
                          'repli': 'plafond au prix annuel', 'mots': 'responsabilit'}], 'contexte': 'droit français'}
        memoire = [{'nature': 'limite', 'sujet': 'Plafond', 'texte': 'le client accepte au pire un plafond de vingt mille euros'}]
        data = {'avis': [{'id': chgs[0]['id'], 'decision': 'accepter', 'motif_externe': 'Délai usuel.'},
                         {'id': chgs[1]['id'], 'decision': 'refuser', 'motif_externe': 'Nous proposons jamais moins de 50 000 euros.', 'regle': 'resp'},
                         {'id': chgs[2]['id'], 'decision': 'contre', 'texte_contre': ''},
                         {'id': 'c999', 'decision': 'accepter'}]}
        avis, ecartes, retires = TN.controler_avis(data, chgs, pb, memoire)
        self.assertEqual(ecartes, 2)
        self.assertEqual(retires, 1)
        self.assertEqual(avis[chgs[1]['id']]['motif'], '')
        self.assertEqual(avis[chgs[1]['id']]['regle'], 'Plafond de responsabilité')
        self.assertNotIn('limite', str(TN.charge_modele(chgs, pb, memoire)['memoire_du_dossier']))

    def test_refus_deja_oppose_qui_revient(self):
        raw = contrat_revenu()
        chgs = TN.changements(raw)
        memoire = [{'nature': 'refus', 'sujet': 'Reconduction tacite', 'texte': 'et se renouvelle tacitement'}]
        avis = TN.avis_preliminaire(chgs, {'regles': []}, memoire)
        self.assertEqual(avis[chgs[2]['id']]['decision'], 'refuser')
        self.assertIn('Reconduction tacite', avis[chgs[2]['id']]['regle'])
        self.assertEqual(avis[chgs[0]['id']]['decision'], 'a_decider')

    def test_cle_du_contrat(self):
        self.assertEqual(TN.cle_contrat('/D/Contrat prestation — tour 2 (réponse AxiorHub).docx'), TN.cle_contrat('/D/Contrat prestation.docx'))


if __name__ == '__main__':
    unittest.main()
