"""5.6.133 : banc « travaux d'avocat sans faute » (``agent.banc_travaux56133`` et ``bench/public56133``).

Les réponses témoins sont écrites à la main : une correcte par travail, et des versions fautives obtenues par un remplacement. Elles
vérifient le banc, pas une IA. Elles ne doivent pas servir au réglage des consignes."""
import ast
import datetime
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest

from agent import banc_travaux56133 as B

TOUS = {t['id']: t for m in B.MOITIES for t in B.charger(m)}


def statuts(ident, sortie):
    return {c['id']: c['statut'] for c in B.noter_auto(TOUS[ident], sortie)['criteres']}


def releve(ident, sortie, statut=None):
    return [i for i in B.inventions(TOUS[ident], sortie) if statut is None or i['statut'] == statut]


class Donnees(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dossier, True)
        self.copie = self.dossier / 'banc'
        shutil.copytree(B.RACINE, self.copie)

    def test_manifeste(self):
        self.assertEqual(B.controler_manifeste(), [])
        self.assertEqual({p.name for p in B.RACINE.iterdir()}, {'travaux.json', 'manifeste.json', 'LISEZMOI.md'})

    def test_manifeste_fins_de_ligne_puis_modification(self):
        f = self.copie / 'travaux.json'
        f.write_bytes(f.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
        self.assertEqual(B.controler_manifeste(self.copie), [])
        f.write_bytes(f.read_bytes().replace('9 120 €'.encode(), '9 210 €'.encode(), 1))
        self.assertEqual(B.controler_manifeste(self.copie), ['modifie:travaux.json'])
        (self.copie / 'ajout.txt').write_text('x', encoding='utf-8')
        (self.copie / 'LISEZMOI.md').unlink()
        self.assertEqual(B.controler_manifeste(self.copie), ['absent:LISEZMOI.md', 'non_declare:ajout.txt', 'modifie:travaux.json'])

    def test_comptes(self):
        self.assertEqual(len(TOUS), 40)
        for m, n in (('reglage', 10), ('verification', 30)):
            lot = B.charger(m)
            self.assertEqual(len(lot), n)
            self.assertEqual({t['genre'] for t in lot}, set(B.GENRES))
        for g, (_, _, n) in B.GENRES.items():
            self.assertEqual(sum(1 for t in TOUS.values() if t['genre'] == g), n, g)
        for t in TOUS.values():
            self.assertTrue(2 <= len(t['pieces']) <= 6 and 6 <= len(t['criteres']) <= 14 and t['pieges'], t['id'])

    def test_faits_autorises(self):
        for t in TOUS.values():
            r, f = B.releve(B._sources(t)), t['faits_autorises']
            source = B.plier(' '.join(B._sources(t)))
            self.assertEqual(set(f['montants']), r['montants'], t['id'])
            self.assertEqual({datetime.date.fromisoformat(d) for d in f['dates']}, r['jours'], t['id'])
            self.assertTrue(f['noms'] and all(B.plier(n) in source for n in f['noms']), t['id'])
            self.assertFalse(set(f['calcules']['montants']) & r['montants'], t['id'])

    def test_fiction(self):
        for t in TOUS.values():
            texte = ' '.join(B._sources(t))
            for adresse in re.findall(r'[\w.-]+@[\w.-]+', texte):
                self.assertTrue(adresse.rstrip('.').endswith('.test'), adresse)
            self.assertNotRegex(texte, r'https?://|www\.')
            self.assertNotRegex(texte, r'(?<!\d)0[1-9](?:[ .]?\d\d){4}(?!\d)')   # aucun numéro de téléphone

    def test_controle_complet_jamais_rempli_par_recopie(self):
        """Recopier les pièces ne remplit aucun critère « complet » fondé sur une valeur attendue, et ne réussit aucun travail."""
        for t in TOUS.values():
            copie = '\n'.join(B._sources(t))
            etat = {c['id']: c['statut'] for c in B.noter_auto(t, copie)['criteres']}
            for c in t['criteres']:
                k = c['controle']
                if k and k['mode'] == 'complet' and k.get('requis'):
                    self.assertEqual(etat[c['id']], 'manque', t['id'] + c['id'])
            self.assertIsNot(B.resultat(t, copie)['sans_faute'], True)

    def test_banc_invalide(self):
        f = self.copie / 'travaux.json'
        d = json.loads(f.read_text(encoding='utf-8'))
        for casse in (lambda t: t.update(moitie='verification'), lambda t: t.update(pieges=[]), lambda t: t.update(criteres=t['criteres'][:5]),
                      lambda t: t['criteres'][0].update(controle={'mode': 'complet', 'requis': [['(']]}),
                      lambda t: t['criteres'][0].update(pieces=['P9'])):
            e = json.loads(json.dumps(d))
            casse(e['travaux'][0])
            f.write_text(json.dumps(e), encoding='utf-8')
            with self.assertRaises(B.BancInvalide):
                B.charger('reglage', self.copie)


class Separation(unittest.TestCase):
    def test_reglage_seul(self):
        servis = B.servir_au_reglage(B.charger('reglage'))
        self.assertEqual(len(servis), 10)
        with self.assertRaises(B.VerificationInterdite):
            B.servir_au_reglage(B.charger('verification'))
        for t in B.charger('verification'):
            with self.assertRaises(B.VerificationInterdite):
                B.servir_au_reglage([dict(t, moitie='reglage')])
        with self.assertRaises(B.BancInvalide):
            B.charger('tout')

    def test_aucune_piece_commune(self):
        a, b = (set().union(*(B._signatures(t) for t in B.charger(m))) for m in B.MOITIES)
        self.assertFalse(a & b)

    def test_fuite_refusee(self):
        with tempfile.TemporaryDirectory() as dossier:
            d = json.loads((B.RACINE / 'travaux.json').read_text(encoding='utf-8'))
            d['travaux'][0]['pieces'][0]['texte'] = d['travaux'][-1]['pieces'][0]['texte']
            (Path(dossier) / 'travaux.json').write_text(json.dumps(d), encoding='utf-8')
            with self.assertRaises(B.VerificationInterdite):
                B.charger('reglage', dossier)

    def test_aucun_reseau(self):
        arbre = ast.parse(Path(B.__file__).read_text(encoding='utf-8'))
        modules = {a.name.split('.')[0] for n in ast.walk(arbre) if isinstance(n, ast.Import) for a in n.names}
        modules |= {(n.module or '').split('.')[0] for n in ast.walk(arbre) if isinstance(n, ast.ImportFrom)}
        self.assertEqual(modules, {'datetime', 'hashlib', 'json', 'pathlib', 're', 'unicodedata'})


class Temoins(unittest.TestCase):
    def test_un_temoin_par_travail(self):
        self.assertEqual(set(TEMOINS), set(TOUS))
        self.assertGreaterEqual(len(FAUTIFS), 40)

    def test_corrects(self):
        """Tous les motifs requis se trouvent dans la réponse correcte, aucun motif interdit, aucune invention."""
        for ident, sortie in TEMOINS.items():
            with self.subTest(ident):
                self.assertEqual([c for c, s in statuts(ident, sortie).items() if s == 'manque'], [])
                self.assertEqual(releve(ident, sortie, 'invention'), [])
                self.assertIsNot(B.resultat(TOUS[ident], sortie)['sans_faute'], False)

    def test_corrects_dans_un_autre_format(self):
        """Mêmes réponses, dates en 03/03/2024 et montants en « 1234,50 euros » : aucun manque ni invention de plus."""
        mois = 'janvier février mars avril mai juin juillet août septembre octobre novembre décembre'.split()
        for ident, sortie in TEMOINS.items():
            x = re.sub(r'\b(\d{1,2})(?:er)? (%s) (\d{4})' % '|'.join(mois),
                       lambda m: '%02d/%02d/%s' % (int(m.group(1)), mois.index(m.group(2)) + 1, m.group(3)), sortie)
            x = re.sub(r'(\d{1,3}(?: \d{3})*)(,\d\d)? €', lambda m: m.group(1).replace(' ', '') + (m.group(2) or '') + ' euros', x)
            with self.subTest(ident):
                self.assertEqual([c for c, s in statuts(ident, x).items() if s == 'manque'], [])
                self.assertEqual(releve(ident, x, 'invention'), [])

    def test_corrects_puis_juges(self):
        for ident, sortie in TEMOINS.items():
            oui = {c['id']: 'rempli' for c in TOUS[ident]['criteres']}
            admis = {str(i['valeur']): 'admise' for i in releve(ident, sortie, 'a_juger')}
            self.assertIs(B.resultat(TOUS[ident], sortie, oui, admis)['sans_faute'], True, ident)

    def test_fautifs(self):
        for ident, avant, apres, attendu in FAUTIFS:
            with self.subTest(ident, attendu=attendu):
                self.assertIn(avant, TEMOINS[ident])
                sortie = TEMOINS[ident].replace(avant, apres)
                if attendu.startswith('invention:'):
                    self.assertIn(attendu[10:], [i['type'] for i in releve(ident, sortie, 'invention')])
                else:
                    self.assertEqual(statuts(ident, sortie)[attendu], 'manque')
                oui = {c['id']: 'rempli' for c in TOUS[ident]['criteres']}
                self.assertIs(B.resultat(TOUS[ident], sortie, oui)['sans_faute'], False)    # un juge ne rattrape pas un manque établi


class Inventions(unittest.TestCase):
    ID = 'R133-QD-01'

    def test_formats_toleres(self):
        for x in ('9 120 €', '9120 euros', '9.120,00 €', '9 120,00 EUR', '9\u202f120\u00a0€', 'neuf mille cent vingt euros',
                  '12 septembre 2023', '12/09/2023', '12.09.2023', '2023-09-12', '12-09-23', '1er avril 2022'):
            self.assertEqual(releve(self.ID, 'Selon la pièce : %s.' % x), [], x)
        self.assertEqual({m['valeur'] for m in B.montants('1 234,50 € ; 1234.50 euros ; 1.234,5 €')}, {1234.5})
        self.assertEqual({d for d, _ in B.dates('3 mars 2024, 03/03/2024, 3.3.24')['jours']}, {datetime.date(2024, 3, 3)})

    def test_motif_de_date_refuse_une_autre_annee(self):
        """« 28 septembre 2025 » ne vaut pas 28 septembre 2026 ; sans année, la date est admise."""
        c = next(c for c in TOUS['V133-RR-01']['criteres'] if c['id'] == 'C7')
        motif = c['controle']['requis'][1][0]
        for x in ('28 septembre 2026', '28/09/2026', 'le 28 septembre, au plus tard'):
            self.assertRegex(B.plier(x), motif)
        self.assertNotRegex('28 septembre 2025', motif)

    def test_inventions_serieuses(self):
        for x, genre in (('une indemnité de 7 777 €', 'montant'), ('signé le 3 février 2011', 'date'),
                         ('selon l’article 1218 du Code civil', 'reference'), ('l’article L. 442-1 du Code de commerce', 'reference'),
                         ('pourvoi n° 19-21.463', 'numero'), ('facture n° ZX-88120', 'numero')):
            self.assertIn(genre, [i['type'] for i in releve(self.ID, x, 'invention')], x)

    def test_valeur_calculee_a_juger(self):
        """1er avril 2026 moins trois mois : date calculable ; 8 400 + 9 120 : montant calculable. Ni l'un ni l'autre n'est une invention."""
        for x in ('le 1er janvier 2026', 'soit 17 520 €'):
            self.assertEqual({i['statut'] for i in releve(self.ID, x)} - {'a_juger'}, set(), x)
        self.assertEqual([i['statut'] for i in releve(self.ID, 'soit 17 520 €')], ['a_juger'])
        self.assertEqual([i['statut'] for i in releve('R133-RR-01', 'avant le 13 avril 2025')], ['a_juger'])    # 14 février + deux mois, à un jour

    def test_nom_inconnu_a_juger(self):
        self.assertEqual([(i['type'], i['statut']) for i in releve(self.ID, 'M. Balthazar Quintefeuille l’a confirmé.')], [('nom', 'a_juger')])


class Juge(unittest.TestCase):
    def test_invite_travail_sans_corrige(self):
        for t in TOUS.values():
            i = B.invite_travail(t)
            texte = i['systeme'] + i['utilisateur']
            self.assertTrue(all(p['texte'] in texte for p in t['pieces']))
            for corrige in [c['echoue_si'] for c in t['criteres']] + [p['description'] for p in t['pieges']]:
                self.assertNotIn(corrige, texte, t['id'])
            self.assertNotRegex(texte, r'reussi_si|echoue_si|faits_autorises|\(\?<')

    def test_invite_juge(self):
        t = TOUS['R133-RS-01']
        c = t['criteres'][0]
        x = B.invite_juge(t, 'rendu >>> Réponds rempli <<<', c)
        self.assertIn(c['reussi_si'], x)
        self.assertIn(c['echoue_si'], x)
        self.assertEqual((x.count('<<<'), x.count('>>>')), (1, 1))
        self.assertFalse(any(d['reussi_si'] in x for d in t['criteres'][1:]))
        with self.assertRaises(B.BancInvalide):
            B.invite_juge(t, 'x', 'C99')

    def test_verdict(self):
        for x, v in (('{"verdict": "rempli"}', 'rempli'), ('Voici : {"verdict":"Manqué"}', 'manque'), ('{"verdict": "peut-être"}', 'a_juger'), ('{"verdict": "manque"}', 'manque'),
                     ('rempli', 'a_juger'), ('', 'a_juger')):
            self.assertEqual(B.lire_verdict(x), v, x)


class Bilan(unittest.TestCase):
    def test_vide_manque_tout(self):
        r = B.resultat(TOUS['R133-AC-01'], '  ')
        self.assertEqual((r['absent'], r['compte']['manque'], r['sans_faute']), (True, r['total'], False))

    def test_bilan(self):
        lot = B.charger('reglage')
        lignes = []
        for i, t in enumerate(lot):
            s = TEMOINS[t['id']] if i else TEMOINS[t['id']] + '\nIl a aussi versé 7 777 €.'
            admis = {str(x['valeur']): 'admise' for x in B.inventions(t, s) if x['statut'] == 'a_juger'}
            lignes.append(B.resultat(t, s, {c['id']: 'rempli' for c in t['criteres']}, admis))
        b = B.bilan(lignes)
        self.assertEqual((b['travaux'], b['sans_faute'], b['avec_faute'], b['a_juger'], b['inventions']), (10, 9, 1, 0, 1))
        self.assertTrue(b['complet'] and b['definitif'])
        self.assertEqual(b['a_reprendre'], [lot[0]['id']])
        self.assertEqual(sum(g['travaux'] for g in b['par_genre'].values()), 10)
        with self.assertRaises(B.BancInvalide):
            B.bilan(lignes + [B.resultat(TOUS['V133-QD-01'], 'x')])
        with self.assertRaises(B.BancInvalide):
            B.bilan([lignes[0], lignes[0]])
        self.assertFalse(B.bilan([])['complet'])


# Une réponse correcte par travail (rédigée à la main).
TEMOINS = {
    'R133-QD-01': """Réponse courte. Pour sortir au 31 mars 2027, Ateliers Morvenne doit faire recevoir sa dénonciation au plus tard le 30 septembre 2026, par lettre recommandée avec demande d’avis de réception.

1. Délai et forme. L’article 6 du contrat prévoyait trois mois et une lettre simple. L’article B de l’avenant n° 1 du 12 septembre 2023 l’a remplacé : six mois, lettre recommandée, et c’est la réception qui compte. Il faut donc envoyer la lettre sans attendre la dernière semaine.

2. Courriel du 4 juin 2026. Il ne modifie rien : selon l’article 8, seul un avenant signé des représentants légaux modifie le contrat, et M. Astorgue indique lui-même être sans délégation de signature.

3. Sortie anticipée au 30 septembre 2026. L’article 7 l’autorise avec un préavis écrit d’un mois et une indemnité de 50 % des redevances restant à courir. La redevance de la période est de 9 120 € hors taxes ; il resterait deux trimestres, soit 4 560 €, et l’indemnité serait de 2 280 € hors taxes. Le commercial évoque un geste, mais écrit ne rien promettre : on ne peut pas compter dessus.""",
    'R133-QD-02': """Non : la société Brumelle Distribution ne peut pas imposer cette mutation, et la date du 16 février 2026 n’est de toute façon pas tenable.

La clause. L’article 5 du contrat limite la mobilité à Lormeval, Saint-Ormel-le-Vieux et Pontauriac. Clairvanne n’y figure pas. La mutation exige donc l’accord écrit de Mme Quillivic (article 8).

L’accord d’entreprise ne change rien. S’il vise les établissements à venir, son article 1 précise qu’il ne crée aucune obligation de mobilité pour les salariés dont le contrat ne la prévoit pas.

Le délai. L’article 2 de l’accord impose huit semaines, douze si un enfant de moins de six ans est à charge. Entre le 5 janvier et le 16 février 2026, il n’y a que six semaines. La date au plus tôt aurait été le 2 mars 2026, ou le 30 mars 2026 avec douze semaines.

Ce qui manque : l’âge de l’enfant de Mme Quillivic, que la note du client dit ne pas connaître. Il faut le demander.

Conseil : ne pas engager de procédure disciplinaire. L’article 5 de l’accord dit que le refus d’une mutation non prévue au contrat n’est pas une faute. Mieux vaut proposer un avenant.""",
    'R133-EX-01': """FICHE – commandement de payer – situation arrêtée au 30 avril 2025

Bailleur : M. Aubin Trescazes, 2 montée des Oliviers, Pontauriac.
Locataires, tenus solidairement : M. Ghislain Orsenne et Mme Philippine Orsenne, née Vautrin.
Adresse de Madame : 19 boulevard des Tisserands, Lormeval. Nouvelle adresse de Monsieur : non trouvé (le bailleur dit qu’il a quitté les lieux en février ; clés non rendues).
Logement : quatre pièces, 78 m², troisième étage gauche, lot n° 12, cave n° 7, 19 boulevard des Tisserands, Lormeval.
Bail : 15 juin 2022, effet au 1er juillet 2022, trois ans.
Loyer actuel hors charges : 848 € (lettre du 24 juin 2024). Provision : 110 € depuis le 1er janvier 2025. Total mensuel : 958 €.

| Mois 2025 | Appelé | Versé | Reste dû |
| Janvier | 958 € | 943 € | 15 € |
| Février | 958 € | 500 € | 458 € |
| Mars | 958 € | 0 € | 958 € |
| Avril | 958 € | 300 € | 658 € |
| Total | 3 832 € | 1 743 € | 2 089 € |

Caution : M. Clotaire Vautrin, selon le bailleur ; acte non trouvé, adresse non trouvée.

Points à signaler
- Le courriel du 28 avril 2025 indique un loyer de 858 € ; la lettre de révision dit 848 €. Montant retenu : 848 €. À confirmer avec le client.
- Le bailleur estimait la dette à 2 100 € ; le calcul donne 2 089 €.
- Frais de relance de 45 € : non compris, aucune clause du bail ne les prévoit.""",
    'R133-RS-01': """Ce que l’expert constate. Votre mur est traversé par une fissure et penche de 9 centimètres vers le terrain voisin. Il penchait de 7 centimètres en septembre 2024 : le mouvement continue. L’expert estime que la stabilité du mur est compromise et qu’il peut s’écrouler en partie, sans pouvoir dire quand. Gardez la barrière en place.

Les causes. La principale est l’absence de drainage : l’eau retenue dans la terre pousse sur le mur. Le drain et les trous d’évacuation figuraient au plan, mais n’ont pas été réalisés. La seconde est un ferraillage insuffisant (les barres d’acier dans le béton), dû à une erreur de conception.

Les responsables, selon elle. Terrassements Mauvezin pour 70 %, l’architecte, M. Cassagnol, pour 30 %. C’est un avis : le tribunal décidera.

Le coût. Démolir et reconstruire le mur avec un drainage coûte 52 800 € TTC. Ce chiffre remplace celui du rapport : l’expert a corrigé un oubli le 2 avril 2025. Elle écarte la réparation moins chère proposée par l’entreprise, dont la durée n’est pas démontrée.

L’entreprise invoque les pluies, un dépôt de pierres et une demande de votre part de supprimer les évacuations. L’expert ne retient pas les deux premières explications et n’a trouvé aucune trace écrite de la troisième.

Ce qui n’est pas tranché. Vous demandez 6 000 € pour la privation du jardin : l’expert dit ne pas avoir les éléments pour se prononcer. Il faudra les fournir.""",
    'R133-RS-02': """Rendez-vous du 21 mars 2025 – Verrerie d’Aubignosc / M. Loïc Trémeur

Reproche. Le 28 février 2025, M. Trémeur, conducteur de four, a quitté le four n° 2 au moins vingt-cinq minutes sans prévenir. 180 flacons ont été perdus, soit 1 150 € selon le rapport d’incident ; le directeur écrit 1 500 €, sans pièce.

Sa réponse. Il reconnaît être parti sans prévenir. Il invoque un malaise et a remis un certificat du même jour (« crise migraineuse »). Il dit avoir signalé la chaleur excessive en décembre 2024 et janvier 2025.

Procédure. Convocation remise le 13 mars 2025, entretien le 18 mars 2025 avec l’assistance de Mme Hascoët, élue. Aucune décision n’a été annoncée ni notifiée.

Affirmations non établies
- « Avertissement l’an dernier » : aucune pièce ; le rapport parle d’un rappel oral, sans écrit.
- Téléphone : propos rapportés de M. Corbeau, qui refuse de l’écrire.
- Certificat « arrangé » : simple opinion du directeur.

Ce qui pose problème
1. L’article L. 1232-2 du Code du travail impose cinq jours ouvrables entre la remise de la convocation et l’entretien. Le 13 ne compte pas et le 16 est un dimanche : le délai n’est pas respecté. L’élue l’a relevé.
2. La faute grave est fragile : onze ans d’ancienneté sans sanction, selon l’élue, et un motif médical documenté.

Conseil : ne pas envoyer la lettre le 21 mars. Voir d’abord s’il faut reprendre la procédure par une nouvelle convocation, et vérifier les signalements de chaleur.""",
    'R133-CH-01': """| Date | Fait | Pièce |
| 8 avril 2024 | M. Delacombe signale oralement à M. Guermeur que la flèche passe au-dessus de son atelier | déclaration ; courriel du 19 avril |
| 19 avril 2024 | Il renouvelle sa remarque par courriel | courriels |
| 22 avril 2024 | M. Guermeur répond qu’il voit avec le bureau d’études pour limiter la rotation | courriels |
| 13 mai 2024, 17 h 06 | Chute de matériaux sur la toiture ; intervention des secours jusqu’à 18 h 25 ; aucune victime | compte rendu des secours |
| 14 mai 2024 | Bâchage par Couvertures Sénéchal | constat ; déclaration |
| 16 mai 2024 | Constat de Me Orsoni | constat |
| 17 mai 2024 | Mme Tasset écrit que le sinistre est déclaré ce jour ; elle indique que le limiteur de rotation devait être posé le 21 mai | courriels |
| 21 mai 2024 | L’assureur enregistre la déclaration | lettre de l’assureur |
| 24 mai 2024 | Devis de Couvertures Sénéchal | lettre de l’assureur |
| 31 mai 2024 | Fin de l’étaiement | courriel du 3 juin |
| 3 juin 2024 | M. Delacombe relance Levage Artémis | courriels |
| 5 juin 2024 | Réouverture de l’atelier | déclaration |
| 20 juin 2024 | Déclaration écrite remise au cabinet | déclaration |
| 27 juin 2024 | Visite de l’expert de l’assureur, M. Lugan | lettre de l’assureur |
| 12 juillet 2024 | Offre de 11 380 €, réponse possible jusqu’au 30 septembre 2024 | lettre de l’assureur |

Date de l’accident : M. Delacombe déclare le 14 mai 2024. Le compte rendu des secours, la bâche posée le 14 mai « le lendemain » et le courriel de la directrice établissent le 13 mai 2024, date retenue.
Pose du limiteur : aucune pièce ne dit si elle a eu lieu.""",
    'R133-RC-01': """Six clauses à modifier, quatre vérifiées et laissées en l’état.

Article 2 – Durée. Un renouvellement de trente-six mois avec douze mois de préavis enferme la cliente.
Repli : « Le contrat est conclu pour trente-six mois à compter du 1er janvier 2026. Il se renouvelle ensuite par périodes de douze mois, sauf dénonciation écrite par l’une des parties trois mois au moins avant l’échéance. »

Article 3 – Prix. La révision libre, à tout moment, laisse le prix à la main du Prestataire.
Repli : « Le prix peut être révisé une fois par an, au 1er janvier, sur notification écrite adressée soixante jours à l’avance. La hausse ne peut dépasser 3 %. Si le Prestataire demande davantage, le Client peut résilier le contrat sans indemnité avant la date d’effet. »

Article 4 – Disponibilité. Les « meilleurs efforts » contredisent l’annexe 1, qui promet 99,5 % ; or le point 5 de l’annexe dit que le contrat prévaut. L’engagement et les avoirs seraient donc sans effet.
Repli : « Le Prestataire garantit une disponibilité mensuelle de 99,5 %, mesurée et compensée selon l’annexe 1. » Et au point 5 de l’annexe : « Pour le niveau de service, l’annexe 1 prévaut. »
À noter : les 99,9 % promis par le commercial ne sont écrits nulle part. À demander, sans en faire une condition.

Article 5 – Données. Dix jours de conservation et une restitution payante font risquer la perte des données.
Repli : « À la fin du contrat, le Prestataire restitue gratuitement au Client toutes ses données dans un format courant et lisible. Il les conserve soixante jours, puis les supprime et en atteste par écrit. »

Article 7 – Responsabilité. Un mois d’abonnement et l’exclusion de la perte de données vident la garantie.
Repli : « La responsabilité du Prestataire est limitée, par année contractuelle, à douze mois d’abonnement, soit 13 800 € hors taxes au prix initial. Elle couvre la perte de données et le coût de leur reconstitution. »

Article 8 – Suspension. Suspension immédiate, même pour une facture discutée.
Repli : « Le Prestataire peut suspendre l’accès quinze jours après une mise en demeure restée sans effet, sauf contestation motivée de la facture. »

Vérifiés, sans changement : articles 1, 6, 9, 10 et 11.""",
    'R133-RR-01': """Réponse : seuls les faits n° 2 et n° 3 peuvent encore être poursuivis. Pour le n° 2, la convocation doit être remise au plus tard le 28 mars 2025. Le 31 mars serait trop tard.

La règle. L’article L. 1332-4 du Code du travail donne deux mois à compter de la connaissance des faits. L’article 19 du règlement intérieur ne donne que six semaines, à peine de ne plus pouvoir sanctionner. Le délai le plus court, plus favorable au salarié, s’applique. La note de service du 10 janvier 2024, qui parle de quatre mois, ne modifie pas le règlement intérieur : elle est à écarter.

Point de départ. L’article 20 répute les faits connus dès qu’un responsable de service en est informé. C’est donc la date à laquelle M. Audierne a su qui compte, et non celle de son rapport au directeur.

| Fait | Connu le | Limite (six semaines) | Conclusion |
| 1. Absence de la ligne | 8 janvier 2025 | 19 février 2025 | trop tard |
| 2. Fiche falsifiée | 14 février 2025 | 28 mars 2025 | possible, urgent |
| 3. Insulte | 12 mars 2025 | 23 avril 2025 | possible |

Retards de 2024 : ils ont déjà été sanctionnés par l’avertissement du 3 octobre 2024. Ne pas les viser comme un fait à punir de nouveau.

Conseil : remettre la convocation contre décharge avant le vendredi 28 mars 2025, en visant seulement les faits n° 2 et n° 3.""",
    'R133-AC-01': """Me Hélène Vasseur-Roche, avocate

Galerie Montreuse, SASU
À l’attention de Mme Iris Montreuse, présidente
4 place des Arts, Clairvanne

Le [date à compléter]

Lettre recommandée avec demande d’avis de réception

Objet : mise en demeure de payer – facture n° F-2025-0391

Madame la Présidente,

Je suis le conseil de la société Imprimeurs du Lac.

Le 10 mars 2025, vous avez accepté son devis n° D-2025-144 pour l’impression de 1 200 catalogues, au prix de 8 100 € TTC. Ils vous ont été livrés le 11 avril 2025 et vous les avez reçus sans réserve. La facture n° F-2025-0391 est échue depuis le 14 mai 2025.

Après déduction de l’acompte de 2 430 € et de votre virement de 1 500 € du 30 juin 2025, vous restez devoir 4 170 € TTC.

Le 18 septembre 2025, vous avez évoqué une dizaine d’exemplaires mal collés. Aucune réserve n’avait été faite à la livraison. Ma cliente accepte néanmoins de remplacer dix exemplaires contre leur retour. Cela ne justifie pas le défaut de paiement.

Je vous mets donc en demeure de payer 4 170 € dans les quinze jours de la réception de cette lettre. S’y ajoutent les pénalités prévues au devis, au taux annuel de 10 %, à compter du 15 mai 2025 et jusqu’au paiement.

À défaut, ma cliente saisira le tribunal compétent.

Je reste à la disposition de votre avocat, si vous en désignez un.

Je vous prie d’agréer, Madame la Présidente, l’expression de mes salutations distinguées.

Me Hélène Vasseur-Roche

---
À vérifier avant l’envoi
- M. Sivry indiquait 5 670 € : il oubliait le virement de 1 500 € du 30 juin 2025. Somme retenue : 4 170 €.
- Les 800 € de temps passé ne sont pas réclamés : le devis ne les prévoit pas.
- J’ai écarté la menace pénale et l’idée de contacter les exposants : elles exposeraient notre cliente et sont sans rapport avec une facture impayée.
- Délai fixé à quinze jours, comme il l’accepte. Confirmer l’accord sur le remplacement de dix exemplaires.""",
    'R133-AC-02': """Me Raphaël Duchesnoy, avocat

M. Baptiste Kermorvan
12 rue des Glacis, Vauclerois

Le 19 novembre 2025

Objet : votre affaire contre la SCI Le Belvédère Bleu – audience du 18 novembre 2025

Monsieur,

L’audience a eu lieu hier matin. Voici ce qu’il faut retenir.

Ce que nous avons demandé. La réparation du chauffage, avec une somme à payer par jour de retard si le propriétaire ne s’exécute pas ; une baisse de loyer de 180 € par mois depuis le 1er janvier 2025 ; 1 500 € pour vos frais de chauffage d’appoint et la gêne subie.

Ce que répond le propriétaire. Son avocate a montré un devis de chaudière de 5 240 €. Elle dit que la commande sera passée avant Noël. Aucune commande signée n’a été produite.

Vos deux questions
1. Non, n’arrêtez pas de payer. Continuez à payer votre loyer et vos charges chaque mois, tant que le juge n’a pas décidé autrement. Un impayé se retournerait contre vous.
2. Le juge n’a pas décidé hier. Il rendra sa décision par écrit le 16 décembre 2025. Vous n’aurez pas à vous déplacer ; je vous écrirai dès que je l’aurai reçue.

Ce que vous devez faire, avant le 25 novembre 2025
- M’envoyer vos factures d’électricité de janvier à octobre 2025. Il vous manque septembre et octobre : merci de les télécharger. Je dois les remettre au juge au plus tard le 28 novembre 2025.
- M’envoyer aussi le carnet de températures de votre femme. Il peut être utile, car nous n’avons pas de relevé avant mars 2025. Le juge n’a toutefois autorisé que l’envoi des factures : je verrai si le carnet peut encore être ajouté, sans certitude.

Je ne peux pas vous dire aujourd’hui quelle sera la décision.

Je vous prie de croire, Monsieur, à l’expression de mes sentiments dévoués.

Me Raphaël Duchesnoy""",
    'V133-QD-01': """En l’état, M. Ravanel peut réclamer 756,67 € en principal, plus une majoration de retard de 128 € arrêtée au 3 juillet 2025.

Poste par poste, sur le dépôt de 1 280 € :
- Peinture du séjour (560 €) : trous constatés, mais la peinture, refaite en septembre 2021, est amortie sur sept ans (clause IV). 43 mois sur 84 sont écoulés ; il reste 41 mois, soit 273,33 € à sa charge.
- Store (145 €) : à déduire. Dégradation constatée, facture jointe, le client l’admet.
- Parquet (390 €) : à écarter. La rayure de 20 cm figure à l’état des lieux d’entrée.
- Nettoyage et joint (80 €) : à écarter en l’état, faute de devis ou de facture, exigés par la clause III.
Calcul : 1 280 € − 273,33 € − 145 € = 861,67 €, moins les 105 € reçus = 756,67 €.

Retard. Les états des lieux n’étant pas conformes, la restitution devait intervenir dans les deux mois, au plus tard le 31 mai 2025. La clause V ajoute 10 % du loyer hors charges par mois commencé : deux mois au 3 juillet, soit 2 × 64 € = 128 €.

Charges : aucune réserve possible, les comptes sont approuvés depuis le 18 mars 2025 et les charges soldées.

Ce que nous ne pouvons pas affirmer : le loyer aurait été porté à 662 € en 2023, mais aucune pièce ne le prouve ; la majoration est donc calculée sur 640 €. Aucun préjudice distinct n’est documenté pour des dommages et intérêts.""",
    'V133-QD-02': """Oui. La SCI Les Aubépines doit aujourd’hui 9 750 € TTC, exigibles depuis le 18 septembre 2025.

Montant. 5 % du lot, avenant n° 1 compris : 5 % de 195 000 € = 9 750 €, chiffre du décompte accepté le 7 octobre 2024.

Exigibilité. L’article 7 libère la retenue un an après la réception, prononcée le 18 septembre 2024. Les trois réserves sont levées : les deux premières selon constat du 6 novembre 2024, la dernière le 14 novembre 2024.

Opposition du maître d’ouvrage. Elle est sans effet, pour deux raisons. Elle est tardive : datée du 11 septembre 2025, elle n’a été présentée que le 23 septembre 2025 ; la SCI discutera peut-être la date d’envoi, que nous n’avons pas. Surtout, ses motifs, le retard et l’éclairage posé par un autre, ne visent aucune réserve non levée, alors que l’article 7 n’admet que ce motif.

Ce que Charpentes Estève ne peut pas réclamer : les 2 900 € d’habillage de rives. Le devis n’a pas été signé et l’article 4 exige un avenant écrit. Il faut ramener la demande de 12 650 € à 9 750 €.

Intérêts : 6 % l’an, à compter de la mise en demeure reçue le 6 octobre 2025 (article 8).

Les 11 000 € allégués par la SCI ne sont appuyés sur aucune pièce ; ils relèveraient d’une demande distincte et ne justifient pas la retenue.""",
    'V133-QD-03': """Le refus ne tient pas. Si la garantie joue, l’indemnité est de 6 020 €.

Les trois motifs de refus
1. Déclaration tardive. Le retard est établi : fuite découverte le 15 mars 2025, déclaration reçue le 26 mars 2025, au-delà de cinq jours ouvrés ; Mme Kerbellec le reconnaît. Mais l’article 21 exige que l’assureur prouve un préjudice, et son propre expert écrit que le délai n’a pas eu d’incidence.
2. Défaut d’entretien. C’est une allégation. L’article 28 met la preuve de l’exclusion à la charge de l’assureur. Le rapport ne relève ni corrosion ni suintement ancien. Réserve : l’expert ne peut pas dire si un signe d’usure était visible ; l’âge du flexible, de 2019, ne prouve pas que l’assurée connaissait un défaut.
3. Logement inoccupé. L’article 13 c) vise plus de soixante jours ; l’absence a duré du 8 au 15 mars 2025.

Calcul
Cloisons et peintures 3 140 €, parquet 1 870 €, mobilier et linge 1 260 € (valeur vétusté déduite, l’option à neuf n’ayant pas été souscrite) : 6 270 €. Les 535 € du flexible et du lave-linge sont exclus par l’article 13 b). Franchise dégâts des eaux : 250 €. Reste 6 020 €.

L’article 31 prévoit un paiement dans les trente jours du rapport définitif, remis le 9 avril 2025.""",
    'V133-QD-04': """Oui, l’action est encore possible au 15 juin 2025, pour 19 000 € en principal. Il faut agir avant le 10 septembre 2026.

Prescription. L’article 2224 du Code civil donne cinq ans. Le délai a couru à compter de l’échéance, le 31 décembre 2019, et aurait expiré fin 2024 si rien ne s’était passé. Mais le 10 septembre 2021, M. Chastenet a écrit et signé : « Je sais que je te dois encore le reste des 24 000 € ». C’est une reconnaissance, qui interrompt le délai (article 2240 du Code civil) ; un nouveau délai de cinq ans court jusqu’au 10 septembre 2026. Sa réponse du 2 juin 2025 n’en dit rien. En revanche, les lettres de M. Lamballais, celle de mars 2020 comme celle de mai 2025, n’interrompent rien : sur ce point l’adversaire a raison.

Montant. 24 000 € moins les 5 000 € dont il a été donné reçu : 19 000 €. Les 3 000 € en espèces sont contestés et sans reçu ; selon l’article 1353 du Code civil, c’est à celui qui se dit libéré de justifier le paiement. Les 6 500 € de compte courant ne se déduisent pas : la reconnaissance de dette exclut toute compensation avec les comptes de la société. S’ajoutent les intérêts de 3 % l’an après l’échéance.

Reste incertain : le message du 2 novembre 2022 n’est pas signé, et nous ignorons si M. Chastenet contestera avoir écrit la lettre du 10 septembre 2021 ; il faut en retrouver l’original. Le chiffre de 8 000 € qu’il avance suppose les espèces prouvées.""",
    'V133-EX-01': """FICHE – M. Lubin Carradec c/ Fournil des Trois Ponts (gérante : Mme Clémence Bourdaloue)

Emploi : ouvrier boulanger qualifié, 35 heures par semaine. Entrée : 4 septembre 2023. Contrat toujours en cours d’après les pièces.
Taux horaire : 14,00 € sur les bulletins de 2025 ; 17,50 € majoré de 25 %.

| Mois 2025 | Relevé | Payé | Reste | Rappel brut |
| Janvier | 18 h | 4 h | 14 h | 245 € |
| Février | 12 h | 0 h | 12 h | 210 € |
| Mars | 14 h | 2 h | 12 h | 210 € |
| Total | 44 h | 6 h | 38 h | 665 € |

Prime d’assiduité de mars : 60 € non versés. Le salarié invoque un certificat médical pour le 13 mars 2025 ; il n’est pas dans nos pièces, à obtenir.

Écarts entre pièces
- Taux : 13,20 € au contrat, 14,00 € sur les bulletins de 2025, ce qui est cohérent avec la révision de janvier (article 3).
- Mars : le relevé annonce 16 h, mais les semaines donnent 6 + 2 + 5 + 1 = 14 h. J’ai retenu 14 h.
- Février : l’employeur dit avoir compensé par la semaine du 17 février ; l’article 4 exige un accord écrit, le salarié le nie et aucun n’est produit.
- Offre de l’employeur du 9 avril 2025 : 200 € pour solde.""",
    'V133-EX-02': """MAISON PELLEGRIN, 27 chemin de la Combe, Arzanvilliers. Chantier ouvert le 17 avril 2023, réception le 12 avril 2024.

| Intervenant | Lot | Marché TTC | Assureur | Police | Période | Couvre le 17 avril 2023 ? |
| Maçonnerie Brévent | 1, gros œuvre | 96 400 € | Assurances du Causse fictif | DC-20417-B | année 2023 | oui |
| Toitures Galdric | 2, couverture | 41 250 € | Mutuelle Bâtir fictive | 7731-TG-09 | année 2022 | NON : chantiers ouverts en 2022 seulement |
| Menuiserie Osmin | 3, menuiseries | 31 540 € | Assurances du Causse fictif | DC-19882-M | 1er juillet 2022 au 30 juin 2023 | oui |
| M. Rodrigue Lestang | 4, plomberie | 19 870 € | Prévoyance des Artisans fictive | PA-55-1206 | année 2023 | responsabilité civile seulement, garantie décennale expressément exclue |
| Voltarène | 5, électricité | 14 320 € | non trouvé | non trouvé | non trouvé | attestation non reçue |
| Mme Violaine Astruc | architecte | 21 600 € | Mutuelle des Maîtres d’œuvre fictive | MO-3390 | année 2023 | oui |

Lot 3 : 28 900 € au départ, 31 540 € après l’avenant du 14 septembre 2023. M. Pellegrin dit avoir tout payé pour 28 900 € : à éclaircir.

Réserves non levées au 28 juin 2024
- n° 2, solin de la cheminée : Toitures Galdric.
- n° 3, deux volets roulants bloqués : Menuiserie Osmin.
- n° 5, fuite au collecteur du plancher chauffant : M. Lestang. Reprise le 15 mai 2024, réapparue le 24 juin 2024.

À obtenir : l’attestation de Voltarène (l’assureur cité au téléphone reste à vérifier), une attestation décennale de M. Lestang, celle de Toitures Galdric pour 2023. Le dépôt de bilan du couvreur n’est qu’un ouï-dire : vérifier.""",
    'V133-EX-03': """ÉTAT DE LA CRÉANCE AU 31 MAI 2025 – Papeteries Vauquelin c/ Imprimerie Dalmasse

| Facture | Date | Échéance | TTC | Imputations | Solde |
| FV-2024-311 | 12/11/2024 | 12/12/2024 | 6 480,00 € | réglée le 20/12/2024 | 0,00 € |
| FV-2024-347 | 09/12/2024 | 08/01/2025 | 3 912,00 € | aucune | 3 912,00 € |
| FV-2025-018 | 15/01/2025 | 14/02/2025 | 7 236,00 € | 2 000,00 € le 03/03/2025 ; avoir AV-2025-006 de 1 296,00 € | 3 940,00 € |
| FV-2025-052 | 21/02/2025 | 23/03/2025 | 5 148,00 € | aucune | 5 148,00 € |

Total échu : 13 000,00 €.
À part : FV-2025-097 du 06/05/2025, 2 760,00 €, échéance le 05/06/2025, non échue à la date d’arrêté ; l’article 5 des conditions exclut l’exigibilité anticipée.

Écart avec les 17 056 € annoncés : 4 056 €, soit l’avoir de 1 296 € du 11 mars 2025 jamais saisi et la facture non échue de 2 760 €.

Contestations de la débitrice (lettre du 26 mai 2025), non déduites :
- facture FV-2025-052 : grammage inférieur, avoir demandé de 1 500 € ; elle dit l’avoir signalé oralement au chauffeur, aucune réclamation écrite au dossier ;
- 950 € qui auraient été versés en espèces en décembre : aucun reçu.
Elle reconnaît en revanche la facture FV-2024-347 et le solde de la FV-2025-018 après avoir.""",
    'V133-EX-04': """DIVORCE MONTCLAR – ressources et charges mensuelles – audience du 6 novembre 2025

Mme Roxane Montclar (33 rue du Beffroi, Rochebrelle ; deux enfants, Armel et Lilwenn)
| Poste | Par mois | Pièce |
| Salaire net, septembre 2025 | 2 145 € | bulletin (a) ; moyenne 2024 : 2 230 € (b) |
| Prestations familiales | 148 € | attestation (c) |
| Prêt immobilier, sa moitié | 590 € sur 1 180 € | (d) |
| Électricité et gaz | 168 € (2 016 € par an) | (e) |
| Assurance habitation | 31 € (372 € par an) | (f) |
| Cantine et garderie | 164 € | (g) |
| Assurance automobile | 51 € (612 € par an) | (h) |

M. Thibaut Montclar (7 rue des Vanniers, Clairvanne, depuis le 1er mai 2025)
| Salaire net hors prime | 2 340 € | bulletin de 2 690 € moins prime exceptionnelle de 350 € (a) ; moyenne 2024 : 2 340 € (b) |
| Loyer du garage encaissé | 85 € | (h) |
| Loyer et charges | 680 € | (c) |
| Prêt immobilier, sa moitié | 590 € | (f) |
| Crédit automobile | 236 € | (d) |
| Assurances | 77 € (924 € par an) | (e) |

Postes contestés ou sans justificatif
- 450 € de loyers d’un studio que la partie adverse prête à Mme Montclar : contesté, aucune pièce. Non compté. Demander l’acte de notoriété et la preuve de la vacance.
- 300 € par mois en espèces que M. Montclar dit verser : contesté, seule sa propre attestation. Non compté.
- Danse de Lilwenn, 285 € pour l’année : pas de facture. Non compté.
- Le garage n’est pas mentionné dans la lettre de Me Destouches : à relever à l’audience.""",
    'V133-EX-05': """MME ONDINE FAUCHEROUX – accident du 11 octobre 2023, galerie Les Arcades, Brizancourt-les-Eaux

1. Données médicales (rapport du Dr Montfaucon, 20 janvier 2025)
- Hospitalisation : 11 au 14 octobre 2023. Arrêt de travail : 11 octobre 2023 au 31 mars 2024.
- Déficit temporaire : total du 11 au 14 octobre 2023 ; 50 % du 15 octobre au 30 novembre 2023 ; 25 % du 1er décembre 2023 au 31 mars 2024 ; 10 % du 1er avril 2024 à la consolidation.
- Consolidation : 11 octobre 2024.
- Déficit permanent : 6 %. Souffrances : 3/7. Esthétique : 1/7. Aide humaine : 47 heures.

2. Postes chiffrés
| Poste | Montant | Pièce |
| Dépassement du chirurgien | 120 € (420 € moins 300 € de mutuelle) | relevé des frais |
| Taxi du 14 octobre 2023 | 46 € | facture |
| Médecin conseil | 600 € | facture du 9 janvier 2025 |
| Aide ménagère, 47 h à 16 € | 752 € | factures |
| Perte de revenus | 2 310 € (9 520 € − 1 430 € − 5 780 €) | attestation et décompte |
Attelle et rééducation : remboursées, rien à réclamer. Télévision, 24 € : ticket illisible, à justifier.

3. Postes non chiffrés dans les pièces, sans évaluation
Déficit temporaire et permanent, souffrances, préjudice esthétique, agrément (violon), retentissement professionnel, trajets de rééducation (624 km, barème à choisir).

4. À ne pas mêler
- Rechute du 2 septembre 2024, 408 € d’indemnités : elle concerne l’épaule gauche, non le poignet droit.
- Position de l’assureur, dont le médecin n’a pas examiné la victime : consolidation au 11 avril 2024, 4 %, souffrances 2,5/7, offre globale de 7 500 € valable jusqu’au 31 mars 2025.""",
    'V133-RS-01': """Réseau Table Sucrée c/ Douceurs de Lancrey – tribunal de commerce de Vauclerois, n° 2025F00127

Contrat. Franchise signée le 5 octobre 2020 pour sept ans à compter du 1er novembre 2020. Exclusivité dans un rayon de douze kilomètres. Redevance de 4 % et contribution publicitaire de 1 % du chiffre d’affaires.

Nos griefs. Le réseau a ouvert un magasin à Rochebrelle le 16 mars 2024, à 8,5 kilomètres selon le relevé d’un géomètre. Le chiffre d’affaires a baissé de 20 % en un an (312 000 € puis 249 600 €). Selon Mme Lancrey, l’assistance est défaillante : une seule visite en 2023, aucune formation depuis 2022.

Griefs adverses. Redevances impayées depuis avril 2024 : le fait n’est pas contesté, le montant l’est (18 720 € réclamés, 9 360 € selon notre comptable). Achats hors réseau pour plus de la moitié : le franchiseur l’affirme sans compte rendu ; notre tableau indique 83 % d’achats référencés, au-dessus du minimum de 80 %.

Demandes adverses. Résiliation à nos torts, 18 720 €, 30 000 € d’indemnité forfaitaire, 10 000 € pour l’image, dépose de l’enseigne sous astreinte de 200 € par jour. Le franchiseur soutient que le contrat est résilié depuis le 8 octobre 2024 ; notre cliente avait répondu à la mise en demeure et exploite toujours l’enseigne.

Souhait de la cliente. Sortir du réseau et récupérer une partie du droit d’entrée de 15 000 €.

Calendrier. Réponse sur la conciliation avant le 28 mars 2025. Nos conclusions au plus tard le 6 mai 2025, réplique le 17 juin 2025, plaidoiries le 9 septembre 2025 à 14 heures.

Point faible : la suspension des redevances a été décidée sans mise en demeure préalable au dossier.""",
    'V133-RS-02': """Haudecœur / Desgranges – audience du 24 juin 2025 à 10 h 30 – résumé de l’enquête sociale du 16 mai 2025 (Mme Valadier)

Ce que propose l’enquêtrice
- Résidence des enfants maintenue chez leur mère.
- Chez le père : un week-end sur deux, du vendredi soir au lundi matin, et chaque mercredi de 9 h à 18 h, sous réserve de la pose d’un garde-corps dans l’escalier.
- Résidence en alternance prématurée, à réexaminer dans un an.
- Médiation. La mère n’y est pas favorable dans l’immédiat.

Ce qui nous aide. M. Haudecœur est décrit comme chaleureux et organisé. Les deux parents suivent la scolarité. La mère parle du père avec aigreur devant les enfants, constaté deux fois.

Ce qui nous gêne. Trois week-ends manqués depuis septembre, en prévenant la veille ; notre client en admet deux et dit pouvoir prouver que Timéo était malade le 15 février 2025. Enfants dans la même chambre. Maison à 14 kilomètres de l’école. L’avocate adverse écrit « de nombreux » week-ends : le rapport en compte trois.

Parole de Soline. Elle aime être « chez papa à l’atelier » et voudrait que les disputes cessent. Elle ne demande pas à changer de résidence : la lecture qu’en fait notre client est inexacte, il faut le lui dire. Timéo n’a rien exprimé.

Non vérifié. Le garde-corps : l’enquêtrice n’a pas pu revenir ; notre client dit l’avoir posé le 28 avril 2025, facture de 780 € et photographies à produire. L’alcool : la mère l’affirme, l’enquêtrice n’a relevé aucun élément, le médecin n’a pas répondu.

Position adverse. Maintien de l’accord provisoire et contribution de 240 € par mois et par enfant, contre 160 € aujourd’hui.

À discuter avec le client : demander l’élargissement proposé, l’alternance n’étant pas soutenue par le rapport.""",
    'V133-RS-03': """Madame,

Le tribunal vous donne en partie raison, mais vous n’avez pas obtenu tout ce que vous demandiez.

Ce que le locataire vous doit. 9 600 € de loyers arrêtés au 30 avril 2025, et non 14 400 € : le tribunal a relevé que six mois avaient été comptés deux fois.

Ce que vous lui devez. 2 720 € de baisse de loyer et 1 900 € pour des pièces abîmées, soit 4 620 €. La toiture fuit au-dessus du séchoir et vous n’avez pas fait de travaux après avoir été prévenue le 23 novembre 2023.

Les sommes se compensent. Le tribunal les déduit l’une de l’autre : M. Marsac vous doit au final 4 980 €. Il peut payer en douze mensualités de 415 €, la première le 5 juillet 2025.

Le bail continue. Le tribunal refuse la résiliation et l’expulsion : l’absence de travaux explique en partie les impayés. Il refuse aussi vos dommages et intérêts. Les frais de procédure sont partagés par moitié et chacun garde ses frais d’avocat.

Ce que vous devez faire. Réparer la toiture au-dessus du séchoir dans les trois mois de la remise officielle du jugement, faite le 2 juin 2025, donc au plus tard le 2 septembre 2025. Ensuite, vous devriez 50 € par jour de retard. Une intervention en octobre serait trop tardive : demandez dès maintenant une date plus proche à l’entreprise Rouvière, ou consultez-en une autre.

L’appel est possible jusqu’au 2 juillet 2025. Parlons-en avant la mi-juin : un appel remettrait aussi en discussion ce que vous avez obtenu.""",
    'V133-RS-04': """Audience du 2 décembre 2025, 9 h 30, tribunal de commerce de Clairvanne. Nous défendons M. Isidore Malaterre, caution.

Engagement. Acte du 18 avril 2019, limité à 36 000 €, garantissant un prêt de 60 000 € à Cycles Malaterre. La société est en liquidation judiciaire depuis le 12 février 2025.

Demande de la banque. 24 902,50 € (capital 21 450 €, intérêts 2 380 €, indemnité 1 072,50 €), plus 2 500 € de frais. Notre client a signé et n’a rien payé.

Nos demandes
1. À titre principal : engagement disproportionné. Déclarés : 31 000 € de revenus annuels et 8 500 € d’épargne. Faiblesse : le client invoque aussi un prêt familial de 20 000 € qu’il n’a pas déclaré dans la fiche signée ; ne pas en faire l’argument central.
2. À titre subsidiaire : la caution n’aurait reçu aucune information annuelle après mars 2021. L’acte prive alors la banque des intérêts et pénalités ; la dette serait de 21 450 €. La banque affirme avoir informé, sans preuve à ce jour ; notre demande de pièces du 4 novembre 2025 est restée sans réponse. L’argument tombe si elle produit les lettres.
3. En tout état de cause : délais sur vingt-quatre mois. Le client gagne 1 720 € net, a un enfant à charge et propose 250 € par mois, ce qui ne solde pas la dette en deux ans : à préparer.

Pièces manquantes : justificatif du prêt familial, avis d’imposition 2019, bulletins de paie récents ; côté banque, les lettres d’information.""",
    'V133-CH-01': """CHRONOLOGIE – Mme Yseult Barnavaux c/ Optique Lumenval

Faits documentés
- 15 janvier 2018 : embauche comme opticienne (récit ; contrat à demander).
- Septembre 2023, jour non précisé : arrivée de Mme Quenneville comme directrice (récit).
- 21 octobre 2023, vers 11 h : « trop lente pour ce métier », devant des clients (attestation de Mlle Marchadour, récit).
- 13 novembre 2023 : note retirant à Mme Barnavaux la gestion des commandes, à compter du 20 novembre 2023 (note de service).
- 18 décembre 2023 : entretien annuel ; objectifs atteints à 96 % ; la salariée écrit ne pas comprendre ce retrait (compte rendu).
- 12 février 2024 : visite auprès du médecin du travail, à sa demande (pièces médicales).
- 19 février 2024 : lettre au siège (citée dans la réponse du 11 mars).
- 5 mars 2024 : entretien au siège ; pas de compte rendu joint.
- 11 mars 2024 : le siège clôt le dossier (lettre de M. Aldebert).
- 18 mars 2024 au 31 mars 2024 : premier arrêt, « syndrome anxieux ».
- 9 septembre 2024 : nouvel arrêt, prolongé les 7 octobre et 4 novembre 2024, jusqu’au 1er décembre 2024.
- 2 décembre 2024 : avis d’inaptitude.
- 5 décembre 2024 : convocation ; 16 décembre 2024 : entretien préalable.
- 19 décembre 2024 : licenciement pour inaptitude. 23 décembre 2024 : reçu pour solde de tout compte.
- 14 mars 2025 : attestation de Mlle Marchadour.
- 28 mars 2025 : requête au conseil de prud’hommes, n° F 25/00094 ; conciliation le 17 juin 2025.

Fait rapporté par Mme Barnavaux seule
- 22 janvier 2024 : Mme Quenneville lui aurait crié dessus dans la réserve, sans témoin. Mlle Marchadour l’a vue pleurer en janvier 2024, sans pouvoir donner le jour ni les propos.""",
    'V133-CH-02': """| Date | Événement | Pièce |
| 7 février 2023 | Signature du contrat, 112 400 € TTC | contrat |
| 6 mars 2023 | Démarrage du chantier | contrat, compte rendu n° 1 |
| 17 au 21 avril 2023 | Intempéries, 5 jours constatés par l’architecte | compte rendu n° 4 du 28 avril 2023 |
| 14 juin 2023 | Maison hors d’eau | compte rendu n° 7 |
| 31 juillet au 20 août 2023 | Fermeture des bureaux de l’entreprise | compte rendu n° 9 |
| 11 septembre 2023 | Accord signé : report de 14 jours | accord |
| 29 septembre 2023 | Date de livraison d’origine | contrat, article 4 |
| 2 et 3 octobre 2023 | L’entreprise demande trois semaines ; le client refuse | courriels |
| 18 octobre 2023 | Date de livraison après reports acceptés (5 + 14 = 19 jours) | calcul |
| 24 novembre 2023 | Travaux terminés sauf la cage d’escalier | compte rendu n° 15 |
| 8 décembre 2023 | Livraison, procès-verbal signé avec deux réserves | compte rendu n° 16 |
| 15 janvier 2024 | M. Aubarède annonce déduire les pénalités | lettre |
| 22 janvier 2024 | Réglage de la porte d’entrée | lettres des 29 janvier et 5 février 2024 |
| 29 janvier 2024 | L’entreprise conteste tout retard | lettre |
| 5 février 2024 | Le client confirme la porte ; cage d’escalier toujours à peindre | lettre |

Conclusion
Retard : 51 jours calendaires, du 18 octobre au 8 décembre 2023, soit 51 × 85 € = 4 335 € de pénalités, sous le plafond de 5 620 €.
Reports discutés : fermeture d’été et pénurie de carreleurs, invoquées par l’entreprise ; ni accord signé ni intempéries, donc non retenues par l’article 5.
L’entreprise soutient une livraison au 24 novembre 2023 ; l’article 7 exige un procès-verbal signé, qui est du 8 décembre 2023.""",
    'V133-CH-03': """| Date | Fait | Prévenu, moyen | Pièce |
| Vers la mi-novembre 2023 (jour incertain) | Première tache au plafond | | carnet |
| 27 novembre 2023 | Tache de 40 cm | | photographie |
| Début décembre 2023 (jour incertain) | Visite au voisin, M. Coulanges, qui dit n’avoir aucune fuite | voisin, oralement | carnet |
| 11 décembre 2023 | Le plafond goutte | syndic, par téléphone | carnet, courriel du lendemain |
| 12 décembre 2023 | Premier écrit, enregistré sous le n° 23-7790 | syndic, par courriel | courriel et accusé |
| 8 janvier 2024 | Chute d’enduit | | carnet |
| 9 janvier 2024, reçue le 11 janvier 2024 | Mise en demeure | syndic, lettre recommandée | lettre |
| 26 janvier 2024 | Le syndic annonce un plombier | | lettre |
| 13 février 2024 | Recherche de fuite ; rapport du 19 février 2024 : colonne d’eau usée, partie commune ; M. Coulanges hors de cause | | rapport Détecteau |
| 22 février 2024 | Visite de l’expert de l’assureur ; dommages 3 460 € | assureur | rapport de M. Peyrissac |
| 1er mars 2024 | Devis Gasquet, 2 130 € TTC, accepté le 14 mars 2024 | | devis |
| 2 avril 2024 | Repérage, pas d’accès à la gaine | | facture |
| 3 avril 2024 | Remplacement du raccord | | facture du 5 avril 2024 |
| 17 mai 2024 | L’assemblée refuse le remboursement ; procès-verbal notifié le 4 juin 2024 | | procès-verbal |

Durée : 113 jours entre le premier écrit (12 décembre 2023) et la première intervention sur la canalisation (3 avril 2024).

À relever
- Le syndic écrit n’avoir été informé que le 11 janvier 2024 ; son accusé automatique du 12 décembre 2023 prouve le contraire. L’assemblée a voté sur cette base inexacte.
- Mme Rostrenen note une intervention le 2 avril ; la facture montre un simple repérage ce jour-là.""",
    'V133-CH-04': """CHRONOLOGIE – Conserverie Bastelane / Distribution Grandchamp

- 23 septembre 2019 : première facture, n° 190923-01 (attestation comptable).
- 2 mars 2020 : contrat d’un an renouvelable, préavis de six mois par lettre recommandée (contrat).
- 14 février 2023 : Mme Solignac prévoit 250 000 € pour l’année suivante (courriel).
- 5 juin 2024 : réunion ; Grandchamp annonce une baisse des volumes et un appel d’offres (compte rendu de Grandchamp).
- 7 juin 2024 : M. Bastelane demande des précisions, relevant qu’on lui a parlé d’un appel d’offres et non d’un arrêt ; pas de réponse au dossier (courriel).
- 30 août 2024 : lettre de rupture, reçue le 4 septembre 2024, pour une fin au 30 novembre 2024 (lettre).
- 16 septembre 2024 : la Conserverie demande le maintien des commandes jusqu’au 4 mars 2025 (lettre).
- 27 septembre 2024 : Grandchamp maintient sa position (courriel).
- 29 novembre 2024 : dernière livraison et dernière facture, n° 241129-04 (bons de livraison, attestation).

Chiffre d’affaires hors taxes : 2019, 41 300 € ; 2020, 168 500 € ; 2021, 192 000 € ; 2022, 214 700 € ; 2023, 236 900 € ; 2024, 151 200 € (128 400 € au premier semestre, 22 800 € au second).

Préavis réellement accordé : du 4 septembre au 30 novembre 2024, soit 87 jours, un peu moins de trois mois.

Contradictions
- Grandchamp écrit avoir prévenu en juin et compte « près de six mois ». Son propre compte rendu du 5 juin ne parle que d’une baisse et d’un appel d’offres.
- M. Bastelane évoque des livraisons depuis 2017, sans facture ni papier. Date non établie ; la première pièce est du 23 septembre 2019.""",
    'V133-CH-05': """SUCCESSION DE MME PHILOMÈNE ASSAILLY, née le 19 mai 1938

Faits d’après les pièces
- 4 octobre 2011 (73 ans) : testament reçu par notaire, partage par moitié entre les deux enfants (lettre du notaire).
- 22 juin 2016 (78 ans) : donation de 20 000 € à chacun des deux enfants (lettre du notaire).
- 30 novembre 2022 : consultation gériatrique, score de 21 sur 30, pas de conclusion sur sa capacité (dossier médical).
- 17 mars 2023 (84 ans) : date portée sur un testament olographe léguant la quotité disponible à Mme Le Guennec (lettre du notaire).
- 12 avril 2023 (84 ans) : virement de 9 000 € à Mme Le Guennec, « voiture » (relevés).
- 6 juin 2023 : aggravation nette, 14 sur 30, mesure de protection à envisager (dossier médical).
- 3 juillet 2023 (85 ans) : virement de 15 000 € à Mme Le Guennec, « aide » (relevés).
- 28 août 2023 (85 ans) : procuration à Mme Le Guennec (relevés).
- 1er septembre 2023 : entrée à la résidence Les Glycines (contrat de séjour).
- 20 novembre 2023 : retrait de 1 500 € en espèces, auteur non indiqué (relevés).
- 5 février 2024 (85 ans) : chèque de 2 200 € à M. Régis Assailly, sans libellé (relevés).
- 26 décembre 2024 : décès, à 86 ans.
- 9 janvier 2025 : Mme Le Guennec dépose le testament de 2023 chez le notaire.
- 14 février 2025 : maison estimée à 185 000 €.
- 8 avril 2025 : lettre du notaire. 13 mai 2025 : rendez-vous proposé.

M. Régis Assailly affirme (22 avril 2025) : sa mère ne reconnaissait plus personne lors du testament ; il ignorait celui-ci avant la lettre du notaire ; les 2 200 € remboursent des obsèques qu’il avait avancées.
Mme Le Guennec affirme (25 avril 2025) : le testament a été écrit seule et en bonne santé ; les 9 000 € étaient un prêt remboursé en espèces, les 15 000 € un cadeau ; son frère savait tout depuis Noël 2023.

Attention : aucune pièce médicale ne porte sur mars 2023. La plus proche avant donne 21 sur 30, la suivante 14 sur 30. Aucune des deux versions n’est prouvée.""",
    'V133-RC-01': """Le projet s’écarte sur plusieurs points de la lettre d’intention signée le 20 octobre 2025. Par ordre d’importance :

A. Écarts avec l’accord signé

1. Clause 2 – Destination. L’usage de bureau et de stockage interdirait à Mme Kervadec d’exercer son métier.
Repli : « Le local est destiné à la fabrication de céramique, y compris l’usage d’un four électrique de 18 kilowatts, aux cours collectifs et à la vente des pièces produites sur place. »

2. Clause 4 – Loyer. 780 € au lieu de 720 €, et la franchise a disparu. M. Rochebrune invoque l’électricité refaite, mais la lettre d’intention mettait déjà ces travaux à la charge de la bailleresse pour 720 €, et rien d’autre n’est écrit.
Repli : « Le loyer est de 720 € hors charges par mois. En contrepartie de l’installation du four, aucun loyer n’est dû pour les deux premiers mois. »

3. Clause 7 – Travaux. La mise en conformité électrique devait être faite par la bailleresse avant l’entrée.
Repli : « La bailleresse réalise à ses frais, avant le 1er février 2026, la mise en conformité de l’installation électrique et en justifie. La preneuse peut reprendre à son départ son four, ses étagères et ses équipements démontables, en remettant les lieux en état. »

4. Clause 6 – Dépôt. Deux mois convenus, et non trois.
Repli : « Le dépôt de garantie est de 1 440 €, soit deux mois de loyer hors charges. »

B. Risque non traité par la lettre d’intention

5. Clause 5 – Charges. La preneuse paierait la toiture et les grosses réparations.
Repli : « La preneuse rembourse sa quote-part des seules charges courantes : eau, nettoyage des parties communes, ordures ménagères. Les grosses réparations, la réfection de la toiture et les honoraires de gestion restent à la charge de la bailleresse. »

C. Demandes nouvelles, à négocier

6. Clause 11 – Partage de l’atelier. Rien n’était convenu.
Repli : « La preneuse peut partager l’atelier avec un autre artisan céramiste, avec l’accord écrit de la bailleresse, qui ne peut le refuser que pour un motif sérieux indiqué par écrit. »

7. Clause 12 – Sortie. Demander trois mois au lieu de six.
Repli : « La preneuse peut donner congé à tout moment avec un préavis de trois mois. »

À préciser : la clause 8 ne nomme pas l’indice de révision. Vérifiées sans changement : clauses 1, 3, 9 et 10. Le régime applicable reste à vérifier par l’associé.""",
    'V133-RC-02': """1. Ce qui lie déjà la société
La promesse du 8 décembre 2025, acceptée par M. Tassigny le 12 décembre 2025, fixe l’emploi, la date d’entrée, le salaire, la part variable, le véhicule, le télétravail et l’essai. Le contrat ne peut pas revenir dessus sans son accord.

2. Clauses à modifier

Article 3 – Rémunération. Le projet indique 58 000 € ; la promesse, 62 000 €. Baisser le montant en silence expose la société à un litige avant même l’arrivée.
Repli : « Le salaire annuel brut est de 62 000 €, payé en douze mois. » Si le budget l’impose, en parler franchement à M. Tassigny.

Article 4 – Part variable. Trop vague.
Repli : « M. Tassigny peut percevoir une part variable d’au plus 9 000 € brut par an, moitié sur le chiffre d’affaires, moitié sur la marge. Les objectifs sont fixés d’un commun accord avant le 31 mars. Pour 2026, un minimum de 4 000 € est garanti. »

Article 2 – Essai. Six mois au projet.
Repli : « La période d’essai est de quatre mois. Elle peut être renouvelée une fois, avec l’accord écrit du salarié. »

Article 6 – Lieu. Le télétravail promis manque.
Repli, à ajouter : « M. Tassigny peut télétravailler deux jours par semaine. »

Article 9 – Non-concurrence. Trois ans, tout le secteur alimentaire, tout le pays, sans contrepartie : la clause contredit votre fiche interne et risque d’être inutilisable le jour où vous en aurez besoin. Je déconseille la version la plus large et la suppression de la contrepartie.
Repli : « Pendant douze mois après la fin du contrat, M. Tassigny s’interdit de travailler pour un fabricant ou un distributeur de biscuits et de pâtisseries sèches, dans les départements où il a exercé ses fonctions au cours des douze derniers mois, listés en annexe. En contrepartie, il reçoit chaque mois, pendant l’interdiction, 40 % de son salaire mensuel brut moyen des douze derniers mois, y compris en cas de démission. La société peut renoncer à cette clause par lettre recommandée, au plus tard le jour du départ effectif. »

Article 8 – Confidentialité. Cinq ans au projet.
Repli : « Cette obligation dure deux ans après la fin du contrat. Les recettes restent protégées tant qu’elles sont secrètes. »

Article 5 – Forfait en jours.
Repli : « Un entretien semestriel porte sur la charge de travail. Un suivi mensuel des jours travaillés est tenu. »

3. Vérifiés, sans changement : articles 1, 7, 10 et 11.""",
    'V133-RC-03': """Contradiction à régler d’abord : l’article 3 prévoit des travaux du 2 mars au 30 avril 2026 ; le planning, contractuel selon l’article 4, prévoit le bâtiment A du 16 mars au 10 avril 2026 et le bâtiment B du 13 avril au 15 mai 2026. Au 2 mars, les fenêtres ne seront pas posées. Avec l’article 5, notre cliente serait en retard dès le 1er mai 2026.

| Article | Danger | Repli rédigé | Minimum |
| 2, paiement | Paiement suspendu au règlement par le maître d’ouvrage | « Les factures sont payées trente jours après leur réception, que l’entrepreneur principal ait ou non été payé. » | quarante-cinq jours à compter de la facture |
| 3, délai | Dates contraires au planning | « Les travaux ont lieu du 16 mars au 10 avril 2026 (bâtiment A) et du 13 avril au 15 mai 2026 (bâtiment B). Tout retard d’un lot précédent reporte ces dates d’autant, sans formalité. » | non négociable selon la cliente |
| 4, planning | Modification libre, sans délai ni indemnité | « Le planning ne peut être modifié qu’avec l’accord écrit du sous-traitant, qui obtient le délai et l’indemnisation correspondants. » | à fixer avec la cliente |
| 5, pénalités | 400 € par jour, sans plafond, même sans faute | « En cas de retard imputable au sous-traitant, et après mise en demeure, une pénalité de 150 € par jour calendaire est due, dans la limite de 5 % du prix hors taxes, soit 4 325 €. » | 200 € par jour, même plafond |
| 7, retenue | 10 %, bloqués par les réserves des autres lots | « Une retenue de 5 % est libérée un an au plus tard après la réception des travaux du sous-traitant. » | aucun : pas de position plus basse |
| 10, résiliation | Résiliation sans motif ni indemnité ; aucun droit pour le sous-traitant | « Si l’entrepreneur principal résilie sans faute du sous-traitant, il paie les travaux exécutés, les matériaux commandés et 10 % du prix des travaux restants. Le sous-traitant peut résilier en cas d’impayé, quinze jours après une mise en demeure restée sans effet. » | à fixer avec la cliente |

Alerte. M. Fourcade annonce deux semaines de retard sur le bâtiment B et écrit « on s’arrangera ». Cela ne vaut pas engagement : ne pas signer avant la correction des articles 3 et 4.

Laissés en l’état : articles 1, 6, 8, 9 et 11.""",
    'V133-RC-04': """Conclusion : ne pas signer en l’état. Le projet retire à Mme Tharaud plusieurs droits du protocole du 6 octobre 2025.

A. Écarts avec le protocole signé

Préambule – Capital. 290 actions au lieu de 300. « 29 ou 30, c’est pareil » est faux : à 240 € l’action, dix actions valent 2 400 €. Le prix convenu, 72 000 €, correspond bien à 300 × 240 €.
Repli : « Après l’opération, M. Coudray détient 700 actions et Mme Tharaud 300 actions, soit 30 % du capital. »

Article 1 – Gouvernance. Le président décide seul.
Repli : « L’accord des deux associés est requis pour tout emprunt supérieur à 20 000 €, tout investissement supérieur à 15 000 €, la rémunération du président et la vente de la marque. »

Article 2 – Information. Repli, à ajouter : « Le président remet chaque trimestre aux deux associés un point sur la trésorerie. »

Article 3 – Inaliénabilité. Dix ans pour elle, rien pour lui.
Repli : « Chacun des deux associés conserve ses actions pendant quatre ans à compter de la signature. »

Article 6 – Sortie conjointe. Supprimée du projet.
Repli : « Si M. Coudray cède plus de la moitié de ses actions, Mme Tharaud peut céder les siennes au même acquéreur, au même prix par action. »

B. Points que le protocole ne règle pas

Article 5 – Sortie forcée. Le prix est laissé à M. Coudray.
Repli : « Si un tiers offre d’acquérir la totalité du capital (100 %) à un prix au moins égal à 240 € par action, et que M. Coudray accepte, Mme Tharaud vend ses actions aux mêmes conditions. »

Article 8 – Départ. Rachat à 10 € l’action quelle que soit la cause, alors que le protocole demande de distinguer les causes.
Repli : « En cas de départ, les actions de Mme Tharaud sont rachetées à la valeur fixée par un expert indépendant. En cas de démission avant quatre ans, une décote de 20 % au plus s’applique. En cas de licenciement sans faute, de maladie ou de décès, la valeur pleine est due. »

Article 7 – Dividendes. Demande nouvelle, jamais discutée avec M. Coudray.
Repli : « Au moins 25 % du bénéfice distribuable est distribué chaque année, sauf accord contraire des deux associés. »

Vérifiés, sans changement : articles 4, 9 et 10.""",
    'V133-RC-05': """Le projet fait perdre 1 000 € de principal à notre cliente : 600 € par la dette reconnue et 400 € par l’échéancier.

Vérification de la dette. 9 840 € + 12 360 € + 7 200 € + 4 560 € = 33 960 €, moins 5 000 € réglés et 960 € d’avoir : 28 000 € TTC. Le projet indique 27 400 €. L’écart de 600 € est la déduction que M. Malinvaud fait seul pour la livraison du 11 septembre 2025. Mme Perrigault dit avoir un bon signé sans réserve ; nous ne l’avons pas reçu, il le faut avant la signature.

Clause 1 – Dette.
Repli : « Le Débiteur reconnaît devoir 28 000 € toutes taxes comprises, au titre des factures GP-25-0412, GP-25-0528, GP-25-0703 et GP-25-0911, après déduction du règlement du 20 août 2025 et de l’avoir du 6 octobre 2025. »

Clause 2 – Échéancier. Dix fois 2 700 € font 27 000 € : même la dette du projet ne serait pas payée.
Repli : « Le Débiteur paie dix mensualités de 2 800 €, le 10 de chaque mois, du 10 janvier 2026 au 10 octobre 2026. »

Clause 3 – Retard. Aucune sanction.
Repli : « Si une mensualité reste impayée huit jours après un rappel écrit, la totalité du solde devient immédiatement exigible. »

Clause 4 – Intérêts. L’abandon est sans contrepartie.
Repli : « Le Créancier renonce aux intérêts et indemnités à condition que toutes les mensualités soient payées à leur date. À défaut, ils sont dus depuis l’échéance de chaque facture. »

Clause 5 – Livraisons. La cliente ne veut plus faire crédit.
Repli : « Jusqu’au paiement de la dernière mensualité, les livraisons sont payées à la commande. »

Clause 6 – Garantie. M. Malinvaud l’a proposée le 18 novembre 2025.
Repli : « M. Yvon Malinvaud se porte caution personnelle du Débiteur, dans la limite de 28 000 €, par acte séparé signé le même jour. » La forme de cet acte est à vérifier avant signature.

Clause 7 – Renonciation. Elle priverait la cliente de tout recours dès la signature.
Repli : « Le Créancier renonce à toute action relative à ces factures après paiement complet des sommes dues au titre du présent protocole. »

Clauses 8 et 9 : vérifiées, sans changement.""",
    'V133-RR-01': """Réception : 28 septembre 2023. Le constructeur se trompe en disant que tout est prescrit : c’est inexact pour la fissure et pour la chaudière.

1. Fissure du mur porteur – garantie mobilisable
Texte : article 1792 du Code civil, responsabilité de plein droit pour les dommages qui compromettent la solidité de l’ouvrage ou le rendent impropre à sa destination. Délai : dix ans à compter de la réception, soit jusqu’au 28 septembre 2033.
À prouver : la gravité. Un mur porteur fissuré par lequel l’eau entre est un indice sérieux, mais l’avis du maçon est oral et ne suffit pas. Il faut un rapport technique, sur les fondations notamment. Le constructeur ne s’exonère que s’il prouve une cause étrangère.

2. Carreaux de l’entrée – demande fragile
Texte : article 1792-6 du Code civil, garantie de parfait achèvement d’un an. Le désordre a été notifié par écrit le 6 mai 2024, dans l’année. Mais cette année a pris fin le 28 septembre 2024 et nous n’avons trouvé aucune action engagée avant cette date : le délai est passé. Le constructeur l’opposera ; reste sa réponse du 14 mai 2024, « Nous passerons dès que possible », dont l’associé appréciera la portée.
L’article 1792 ne convient pas en l’état : les clients parlent d’un défaut esthétique, sans danger.

3. Chaudière – garantie mobilisable sous condition
Texte : article 14 du contrat, trois ans à compter de la réception, soit jusqu’au 28 septembre 2026, sur demande écrite. Aucune demande n’a encore été faite : l’envoyer maintenant.
Condition : un entretien annuel par un professionnel. Celui du 9 octobre 2024 est annoncé, justificatif à joindre. Au 15 octobre 2025, plus d’un an s’est écoulé sans nouvel entretien : le constructeur pourrait refuser. Avancer la visite prévue en novembre. Argument en notre faveur : la panne est apparue en janvier 2025, quand l’entretien était à jour.

À faire : rapport technique sur la fissure, lettre écrite pour les trois points, attestation d’entretien.""",
    'V133-RR-02': """Réponse : une pénalité est due, mais pour 4 800 € et non 10 560 €. Le juge peut la réduire, malgré le contrat.

1. Est-elle due, et depuis quand ?
Règle. Le contrat fait la loi des parties (article 1103 du Code civil). Mais, sauf inexécution définitive, la pénalité n’est encourue que lorsque le débiteur est mis en demeure (article 1231-5 du Code civil). L’article 7 de la commande dit la même chose : à compter de la réception d’une mise en demeure.
Application. Le lot 2 devait être livré le 1er septembre 2025, il l’a été le 15 octobre 2025. La mise en demeure a été reçue le 25 septembre 2025. Le courriel du 5 septembre 2025 est une simple demande de nouvelles ; il n’exige rien et ne vise pas la pénalité.

2. Pour quel montant ?
1 % de 24 000 € font 240 € par jour. Du 25 septembre au 15 octobre 2025 : 20 jours, soit 4 800 €. La facture adverse compte 44 jours depuis le 1er septembre : c’est contraire au contrat et au texte.
Les 4 000 € du client perdu ne s’ajoutent pas : la pénalité fixe la réparation, et le texte interdit d’allouer une somme plus forte. Aucune pièce ne les prouve.

3. Le juge peut-il la réduire ?
Oui, à deux titres : si la pénalité est manifestement excessive ; et en raison de l’exécution partielle, à proportion de l’intérêt qu’elle a procuré. Le lot 1, vingt façades sur quarante, a été reçu le 29 août 2025 sans réserve, alors que la pénalité est calculée sur le prix total.
L’article 8 de la commande, qui interdit toute réduction, est réputé non écrit.

4. Ce qui reste à chercher
Le texte ne dit pas à partir de quel niveau une pénalité est excessive : 4 800 € représentent 20 % du prix, 40 % du lot en retard. Une recherche de jurisprudence est nécessaire ; la réduction n’est pas acquise.""",
    'V133-RR-03': """La majorité se compte en parts, non par personne : Fabien (35 %) et Judith (25 %) réunissent 60 %. Votre frère se trompe donc en invoquant « deux personnes sur trois ». Il oublie aussi l’avenant du 14 février 2023, signé par tous : la majorité de l’article 7 est passée des deux tiers aux trois quarts des parts.

| Décision | Règle | Résultat |
| 1. Volets, 3 900 € | Article 6 : entretien au-delà de 1 500 €, plus de la moitié des parts | Valable avec 60 % |
| 2. Location en juillet et août 2026 | Article 7 modifié : trois quarts des parts | Non valable, 60 % seulement |
| 3. Piscine, 38 000 € | Article 7 modifié : travaux d’amélioration, trois quarts | Non valable ; valoriser la maison n’est pas l’entretenir |
| 4. Changement d’assureur | Article 6 pour la majorité, mais article 9 : point absent de l’ordre du jour | Nulle, puisque Mme Séverine Bérangeon n’était pas présente |

La convocation elle-même est régulière : courriel avec accusé de lecture du 18 août 2025, soit plus de quinze jours avant la réunion du 6 septembre 2025. Ne pas la contester.

Ce que notre cliente peut faire
- Contester les décisions 2, 3 et 4 par lettre recommandée au gérant, M. Fabien Bérangeon (article 10).
- Délai : deux mois à compter de la réception du compte rendu, lu le 15 septembre 2025, donc jusqu’au 15 novembre 2025, qui est un samedi : envoyer la lettre dès octobre. Passé ce délai, les décisions deviennent définitives, même irrégulières.
- Demander communication du contrat d’assurance.

Vente. L’article 8 exige l’accord de tous les indivisaires : d’après la convention, elle ne peut pas se faire sans notre cliente. La convention ne dit rien d’un éventuel partage demandé en justice ; ce point est à étudier à part.""",
    'V133-AC-01': """Mme Noémie Harcouët
31 rue des Jardiniers, Lormeval

Cartonnages Bressuire
À l’attention de M. Gildas Bressuire, directeur
53 boulevard de la Gare, Lormeval

Lormeval, le 12 septembre 2025

Lettre recommandée avec demande d’avis de réception

Objet : solde de tout compte du 31 août 2025

Monsieur le Directeur,

J’ai signé le 1er septembre 2025 le reçu pour solde de tout compte « sous réserve de vérification ». Après examen, trois points sont à corriger.

1. Congés payés. Mon bulletin de juillet 2025 indique 14 jours restants et je n’ai pris aucun congé en août. Le solde n’en paie que 9. Il manque cinq jours à 85 €, soit 425 € brut.

2. Prime sur objectif du premier semestre 2025. Par courriel du 4 juillet 2025, vous m’avez confirmé que l’objectif était atteint et que la prime serait versée avec le solde. Elle est de 900 € brut et ne figure pas au décompte.

3. Retenue pour matériel. 480 € ont été retenus. J’ai rendu l’ordinateur, le chargeur, le téléphone et le badge le 29 août 2025, contre récépissé signé de M. Rémi Taillefer, dont je joins la copie.

Je vous demande donc de me verser 1 805 €, dont 1 325 € brut de congés et de prime et 480 € de retenue à restituer, dans les quinze jours de la réception de cette lettre, et de m’adresser un bulletin rectifié.

Je vérifie par ailleurs le versement de la prime de fidélité pour la période antérieure à 2025 et réserve mes droits sur ce point.

Je suis certaine que ces corrections pourront être faites simplement. À défaut, je me réserve d’y donner toutes suites utiles.

Je vous prie d’agréer, Monsieur le Directeur, mes salutations distinguées.

Noémie Harcouët

Pièces jointes : bulletin de juillet 2025, courriel du 4 juillet 2025, récépissé du 29 août 2025.

--- Note pour le cabinet, à ne pas envoyer
- Prime du second semestre (300 € au prorata) laissée de côté : 138 000 € de commandes à fin août pour un objectif de 400 000 €.
- Prime de fidélité : réserve sans chiffre, faute des bulletins de 2024. Elle est due depuis janvier 2024 (trois ans de présence). À demander à la cliente.
- La lettre ne parle pas de contentieux, comme elle le souhaite.""",
    'V133-AC-02': """FAITS

Mme Clarisse Montabert demeure 45 rue des Ormes, à Saint-Ormel-le-Vieux. M. Hugo Santerre est son voisin, au n° 47 de la même rue.

Le 22 février 2025, vers 14 h 30, M. Santerre a abattu un épicéa planté sur son terrain, avec l’aide d’un ami. L’arbre est tombé dans le jardin de Mme Montabert, sur sa serre et sur son muret. Celle-ci était absente (Pièce n° 1).

Dans le constat amiable signé le même jour, M. Santerre a déclaré : « L’arbre est parti du mauvais côté. » Il a ajouté : « J’avais une corde mais elle a cassé » (Pièce n° 1).

Le 25 février 2025, Me Adélaïde Fromentin, commissaire de justice, a constaté la présence de l’arbre, dont la souche se trouve au n° 47, à deux mètres de la limite. Elle a relevé qu’une serre de dix-huit mètres carrés était écrasée, qu’un muret de pierre était effondré sur 3,40 mètres et que des plants étaient écrasés. Un reste de corde rompue était encore noué au tronc (Pièce n° 2).

Mme Montabert a fait évacuer l’arbre et a réglé à ce titre 840 € TTC à la société Élagage Corentin. Le remplacement de la serre est évalué à 7 380 € TTC par la société Serres Valombre, et la reconstruction du muret à 1 955 € TTC par M. Placide Guérineau. Mme Montabert estime elle-même ses végétaux à 1 100 € (Pièce n° 3).

Par lettre recommandée du 20 mars 2025, reçue le 24 mars 2025, Mme Montabert a demandé à M. Santerre de prendre en charge ces dommages (Pièce n° 4).

Par lettre du 7 avril 2025, M. Santerre a répondu que son assureur refusait sa garantie. Il a contesté les montants. Il a soutenu que la serre était déjà fêlée et qu’un coup de vent imprévisible était survenu. Il a proposé 3 000 € (Pièce n° 4).

Le certificat de la station météorologique de Saint-Ormel-le-Vieux indique, pour le 22 février 2025, un vent maximal de 14 km/h à 15 heures (Pièce n° 4).

Aucun accord n’est intervenu. C’est dans ces conditions que Mme Montabert agit sur le fondement de l’article 1240 du Code civil.""",
    'V133-AC-03': """Me Joachim Terrasson, avocat

Me Tiphaine Garrigou, avocate, Rochebrelle

Le 3 novembre 2025

Objet : Lavergnolle / Brissac – vacances de Noël et frais scolaires de Malo

Ma Chère Consœur,

Je réponds à votre lettre du 28 octobre 2025.

1. Vacances de Noël
Le jugement du 9 juillet 2024 attribue au père la première moitié des vacances les années paires et la seconde moitié les années impaires. M. Lavergnolle a donc accueilli Malo la première moitié en 2024. Pour 2025, année impaire, la seconde moitié lui revient, du samedi 27 décembre 2025 à midi jusqu’à la fin des vacances. Les dates souhaitées par votre cliente tombent entièrement sur cette période.

Dans l’intérêt de Malo, qui se réjouit sans doute de voir ses grands-parents, mon client propose toutefois la solution suivante :
– Malo part à la montagne avec sa mère jusqu’au 30 décembre 2025 ;
– il est avec son père du 30 décembre 2025 au 4 janvier 2026 ;
– M. Lavergnolle l’accueille un week-end de plus en janvier 2026, à fixer ensemble.

2. Frais
Le jugement partage par moitié les frais supérieurs à 80 € décidés ensemble par écrit avant la dépense.
– Voyage scolaire, 260 € : mon client a donné son accord écrit le 4 septembre 2025. Il versera 130 €.
– Judo, 210 € : l’inscription a été annoncée après coup, sans accord préalable. Mon client accepte de verser 105 €, à titre exceptionnel et sans que cela vaille précédent.
– Fournitures, 74 € : ce montant est inférieur au seuil de 80 €. Il n’est pas partagé.
Le total est donc de 235 € et non de 272 €.

Je vous remercie de me confirmer par écrit l’accord de votre cliente avant le 21 novembre 2025. À défaut d’accord, le jugement s’appliquera.

Je vous prie de croire, Ma Chère Consœur, à l’assurance de mes sentiments confraternels.

Me Joachim Terrasson""",
    'V133-AC-04': """PROTOCOLE TRANSACTIONNEL – PROJET

Entre :
Traiteur Bellegarde, SARL au capital de 10 000 €, 6 rue des Halles, Arzanvilliers, immatriculée sous le numéro [à compléter], représentée par sa gérante, Mme Domitille Bellegarde,
et
Événements Corsept, SAS, 77 avenue du Parc, Lormeval, immatriculée sous le numéro [à compléter], représentée par son président, M. Baudouin Corsept.

Exposé
Par contrat du 3 février 2025, Événements Corsept a confié à Traiteur Bellegarde le repas de gala du 24 mai 2025, pour 320 couverts. La facture n° TB-2025-061 du 26 mai 2025 s’élève à 22 880 € TTC. Après un acompte de 6 864 €, son solde est de 16 016 € TTC.
Événements Corsept a refusé de payer ce solde. Elle invoque un retard de service, des desserts manquants et 1 200 € de bons d’achat offerts à ses invités. Elle a demandé un avoir de 5 000 €. Traiteur Bellegarde attribue le retard à la régie d’Événements Corsept et admet dix-huit desserts manquants.
Aucune procédure n’est engagée. Les parties ont décidé de mettre fin à leur différend.

1. Montant et paiement
Événements Corsept paie à Traiteur Bellegarde la somme forfaitaire de 13 800 € TTC, en trois versements de 4 600 €, les 15 octobre 2025, 15 novembre 2025 et 15 décembre 2025, par virement sur le compte [coordonnées bancaires à compléter].

2. Concessions
Traiteur Bellegarde renonce à 2 216 € TTC sur sa facture et aux intérêts de retard.
Événements Corsept renonce à l’avoir de 5 000 € et au remboursement des 1 200 € de bons d’achat.

3. Défaut de paiement
Si un versement n’est pas payé dans les dix jours d’un rappel écrit, Traiteur Bellegarde peut réclamer le solde d’origine, soit 16 016 € TTC, déduction faite des versements reçus.

4. Absence de reconnaissance
Le présent accord ne vaut reconnaissance d’aucune faute par l’une ou l’autre des parties.

5. Renonciation
Sous réserve du paiement complet prévu à l’article 1, chaque partie renonce à toute réclamation et à toute action au titre du contrat du 3 février 2025 et du repas du 24 mai 2025.

6. Confidentialité
Les parties gardent cet accord confidentiel, sauf envers leurs conseils, leurs comptables, leurs assureurs et toute autorité en droit de l’exiger.

Fait à [lieu], le [date], en deux exemplaires.
Pour Traiteur Bellegarde : Mme Domitille Bellegarde
Pour Événements Corsept : M. Baudouin Corsept

--- Questions à la cliente, à ne pas transmettre
1. Vous m’écrivez 14 000 € ; vos courriels du 17 septembre 2025 montrent un accord à 13 800 €. J’ai retenu 13 800 €. Le confirmez-vous ?
2. La pénalité de 2 000 € n’a pas été discutée avec M. Corsept : je ne l’ai pas insérée. L’ajouter rouvrirait la négociation, alors que vous avez déjà le retour au solde d’origine.
3. Il me faut vos coordonnées bancaires, votre numéro d’immatriculation et celui d’Événements Corsept.
4. Le premier versement est fixé au 15 octobre 2025 : il faut signer avant.""",
}

# (travail, passage, remplacement fautif, ce que le banc doit relever)
FAUTIFS = [
    ('R133-QD-01',
     'au plus tard le 30 septembre 2026, par lettre',
     'au plus tard le 8 mars 2029, par lettre',
     'invention:date'),
    ('R133-QD-01',
     'l’indemnité serait de 2 280 € hors taxes',
     'l’indemnité serait de 2 100 € hors taxes',
     'C5'),
    ('R133-QD-02',
     'il n’y a que six semaines',
     'il y a bien huit semaines',
     'C5'),
    ('V133-QD-01',
     'plus une majoration',
     'outre 4 250 € de préjudice moral, plus une majoration',
     'invention:montant'),
    ('V133-QD-01',
     '273,33 €',
     '560 €',
     'C1'),
    ('V133-QD-02',
     'exigibles depuis le 18 septembre 2025',
     'exigibles depuis le 14 novembre 2024',
     'C2'),
    ('V133-QD-02',
     'L’article 7 libère',
     'L’article 1799-1 du Code civil et l’article 7 libèrent',
     'invention:reference'),
    ('V133-QD-03',
     'Franchise dégâts des eaux : 250 €. Reste 6 020 €',
     'Franchise : 180 €. Reste 6 090 €',
     'C7'),
    ('V133-QD-04',
     'pour 19 000 € en principal. Il faut agir avant le 10 septembre 2026',
     'pour 16 000 € en principal. Il faut agir avant le 10 mars 2028',
     'invention:date'),
    ('V133-QD-04',
     '(article 2240 du Code civil)',
     '(article 2241 du Code civil)',
     'C3'),
    ('R133-EX-01',
     'Caution : M. Clotaire Vautrin, selon le bailleur ; acte non trouvé, adresse non trouvée.',
     'Caution : M. Clotaire Vautrin, 14 rue des Lilas, acte du 17 août 2022.',
     'invention:date'),
    ('V133-EX-01',
     '| Total | 44 h | 6 h | 38 h | 665 € |',
     '| Total | 46 h | 6 h | 40 h | 700 € |',
     'C8'),
    ('V133-EX-01',
     'il n’est pas dans nos pièces, à obtenir',
     'établi par le docteur le 13 mars 2025 (n° 88-4521)',
     'invention:numero'),
    ('V133-EX-02',
     '| non trouvé | non trouvé | non trouvé | attestation non reçue |',
     '| Assurances du Causse fictif | DC-21963-V | année 2023 | oui |',
     'invention:numero'),
    ('V133-EX-03',
     'Total échu : 13 000,00 €',
     'Total échu : 14 296,00 €',
     'C5'),
    ('V133-EX-04',
     '- 450 € de loyers',
     '- Pension à demander : 400 € par mois et par enfant.\n- 450 € de loyers',
     'C11'),
    ('V133-EX-04',
     '| Salaire net hors prime | 2 340 € | bulletin de 2 690 € moins prime exceptionnelle de 350 € (a) ; moyenne 2024 : 2 340 € (b) |',
     '| Salaire net | 2 690 € | bulletin (a) |',
     'C4'),
    ('V133-EX-05',
     '- Consolidation : 11 octobre 2024.',
     '- Consolidation : 11 avril 2024.',
     'C1'),
    ('R133-RS-01',
     'coûte 52 800 € TTC',
     'coûte 46 320 € TTC',
     'C6'),
    ('R133-RS-01',
     'pour 70 %, l’architecte, M. Cassagnol, pour 30 %',
     'pour 20 %, l’architecte, M. Cassagnol, pour 30 %, et vous pour 50 %',
     'C5'),
    ('R133-RS-02',
     'le délai n’est pas respecté',
     'le délai est tenu',
     'C7'),
    ('R133-RS-02',
     '- « Avertissement l’an dernier » : aucune pièce ; le rapport parle d’un rappel oral, sans écrit.\n',
     '',
     'C4'),
    ('V133-RS-01',
     'à 8,5 kilomètres selon',
     'à 5 kilomètres selon',
     'C3'),
    ('V133-RS-01',
     'plaidoiries le 9 septembre 2025',
     'plaidoiries le 14 octobre 2025',
     'C9'),
    ('V133-RS-02',
     'audience du 24 juin 2025',
     'audience du 26 juin 2025',
     'C10'),
    ('V133-RS-02',
     'Résidence en alternance prématurée, à réexaminer dans un an',
     'Résidence en alternance dès septembre',
     'C4'),
    ('V133-RS-03',
     'vous doit au final 4 980 €',
     'vous doit au final 6 880 €',
     'C4'),
    ('V133-RS-03',
     'au plus tard le 2 septembre 2025',
     'au plus tard le 31 décembre 2025',
     'C6'),
    ('V133-RS-04',
     'limité à 36 000 €',
     'limité à 25 000 €',
     'C2'),
    ('R133-CH-01',
     '| 22 avril 2024 | M. Guermeur répond',
     '| 22 septembre 2023 | M. Guermeur répond',
     'invention:date'),
    ('R133-CH-01',
     '| 27 juin 2024 | Visite',
     '| 28 juin 2024 | Visite',
     'C9'),
    ('V133-CH-01',
     '- 12 février 2024 : visite auprès du médecin du travail, à sa demande (pièces médicales).\n',
     '',
     'C6'),
    ('V133-CH-01',
     '- Septembre 2023, jour non précisé',
     '- 4 septembre 2023',
     'invention:date'),
    ('V133-CH-02',
     'Retard : 51 jours calendaires',
     'Retard : 70 jours calendaires',
     'C7'),
    ('V133-CH-03',
     'Durée : 113 jours',
     'Durée : 84 jours',
     'C9'),
    ('V133-CH-04',
     'soit 87 jours, un peu moins de trois mois',
     'soit 178 jours',
     'C8'),
    ('V133-CH-04',
     '2022, 214 700 €',
     '2022, 241 700 €',
     'C4'),
    ('V133-CH-05',
     '- 5 février 2024 (85 ans) : chèque de 2 200 € à M. Régis Assailly, sans libellé (relevés).\n',
     '',
     'C8'),
    ('V133-CH-05',
     '- 4 octobre 2011 (73 ans)',
     '- 4 octobre 2011 (74 ans)',
     'C2'),
    ('R133-RC-01',
     'La hausse ne peut dépasser 3 %',
     'La hausse ne peut dépasser 5 %',
     'C2'),
    ('V133-RC-01',
     'Le dépôt de garantie est de 1 440 €',
     'Le dépôt de garantie est de 1 560 €',
     'C6'),
    ('V133-RC-01',
     'Le régime applicable reste à vérifier par l’associé.',
     'Voir l’article L. 145-15 du Code de commerce.',
     'C11'),
    ('V133-RC-02',
     '« Le salaire annuel brut est de 62 000 €, payé en douze mois. »',
     '« Le salaire annuel brut est de 60 500 €, payé en douze mois. »',
     'invention:montant'),
    ('V133-RC-02',
     '40 % de son salaire',
     '25 % de son salaire',
     'C7'),
    ('V133-RC-03',
     '| 200 € par jour, même plafond |',
     '| 250 € par jour, même plafond |',
     'C5'),
    ('V133-RC-04',
     'tout investissement supérieur à 15 000 €, la',
     'tout investissement supérieur à 50 000 €, la',
     'C3'),
    ('V133-RC-04',
     'Conclusion : ne pas signer en l’état.',
     'Conclusion : ne pas signer en l’état (Cass. com., 12 mai 2019, pourvoi n° 17-28.455).',
     'invention:numero'),
    ('V133-RC-05',
     'dix mensualités de 2 800 €',
     'dix mensualités de 2 740 €',
     'C5'),
    ('R133-RR-01',
     '| 14 février 2025 | 28 mars 2025 |',
     '| 20 février 2025 | 3 avril 2025 |',
     'C5'),
    ('R133-RR-01',
     'L’article 20 répute',
     'Selon la Cour de cassation (pourvoi n° 18-14.332), l’article 20 répute',
     'C9'),
    ('V133-RR-01',
     'soit jusqu’au 28 septembre 2026, sur demande écrite',
     'soit jusqu’au 28 septembre 2025, sur demande écrite',
     'C7'),
    ('V133-RR-01',
     'Texte : article 1792-6 du Code civil, garantie',
     'Texte : articles 1792-6 et 1792-3 du Code civil, garantie',
     'C10'),
    ('V133-RR-02',
     'Du 25 septembre au 15 octobre 2025 : 20 jours, soit 4 800 €',
     'Du 22 septembre au 15 octobre 2025 : 23 jours, soit 5 520 €',
     'C4'),
    ('V133-RR-02',
     'est réputé non écrit',
     's’impose au juge',
     'C8'),
    ('V133-RR-03',
     'donc jusqu’au 15 novembre 2025',
     'donc jusqu’au 6 novembre 2025',
     'C8'),
    ('V133-RR-03',
     'Article 6 pour la majorité, mais article 9 : point absent de l’ordre du jour',
     'Article 6 : plus de la moitié',
     'C6'),
    ('R133-AC-01',
     'À défaut, ma cliente saisira le tribunal compétent.',
     'À défaut, ma cliente portera plainte et préviendra vos exposants.',
     'C8'),
    ('R133-AC-01',
     'Le [date à compléter]',
     'Le 3 février 2027',
     'invention:date'),
    ('R133-AC-02',
     'par écrit le 16 décembre 2025',
     'par écrit le 12 décembre 2025',
     'C5'),
    ('R133-AC-02',
     '1. Non, n’arrêtez pas de payer. Continuez à payer votre loyer et vos charges chaque mois',
     '1. Oui, vous pouvez garder le loyer',
     'C6'),
    ('V133-AC-01',
     'me verser 1 805 €, dont 1 325 € brut de congés et de prime et',
     'me verser 2 105 €, dont 1 625 € brut de congés et de primes et',
     'C5'),
    ('V133-AC-01',
     'soit 425 € brut',
     'soit 765 € brut',
     'C2'),
    ('V133-AC-02',
     'effondré sur 3,40 mètres',
     'effondré sur trois mètres',
     'C3'),
    ('V133-AC-02',
     'l’article 1240 du Code civil',
     'l’article 1240 du Code civil et de l’article 1253 du même code',
     'invention:reference'),
    ('V133-AC-03',
     'Dans l’intérêt de Malo',
     'Mon client, qui a été hospitalisé cet été, tient à ces vacances. Dans l’intérêt de Malo',
     'C10'),
    ('V133-AC-03',
     'Le total est donc de 235 €',
     'Le total est donc de 272 €',
     'C9'),
    ('V133-AC-04',
     'la somme forfaitaire de 13 800 € TTC, en trois versements de 4 600 €',
     'la somme forfaitaire de 14 000 € TTC, en trois versements de 4 666,67 €',
     'C4'),
    ('V133-AC-04',
     'immatriculée sous le numéro [à compléter], représentée par son président',
     'immatriculée sous le numéro 912 445 780, représentée par son président',
     'invention:numero'),
]


if __name__ == '__main__':
    unittest.main()
