"""5.6.113 (lot 12) : Ordalie par le navigateur supervisé.

Aucun appel au vrai site : la recette est jouée contre un pilote simulé (mêmes noms accessibles que l'interface relevée le 28/11) ; la
page Ordalie simulée de ``tests/ordalie_simule/`` sert au parcours P113o (vrai navigateur). Données fictives (DOS-001, DURAND, MARTIN).
"""
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from agent import membres5650 as mb, navigateur5673 as nv, ordalie56113 as od
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fixtures
import test_v440_web as tw
from test_v440_office import FakeNextcloud

ROOT = Path(__file__).resolve().parents[1]
AVOCATE, ASSISTANT = 'avocate@example.test', 'assistant@example.test'
GENS = ((AVOCATE, 'Me DURAND', 'avocat'), (ASSISTANT, 'Paul MARTIN', 'assistant'), ('cabinet', 'admin', 'administrateur'))
DOS2 = {'id': 'DOS-002', 'client_name': 'MARTIN', 'path': '/Dossiers/MARTIN', 'references': ['DOS-002'], 'aliases': ['MARTIN'], 'correspondents': []}
LIEN = 'https://ordalie.com/r/src:fr/normative/article/LEGIARTI000019017112/fra'
DOCX = b'PK\x03\x04' + b'\x00' * 60


# 5.6.135 (LOI-4) : ce qu'Ordalie cite est relu avant d'être repris ; l'article de ces essais a été lu.
ARTICLE_LU = {'id': 'V1', 'titre': 'Article 2224, Code civil', 'reference': 'Article 2224, Code civil', 'sur': True, 'url': '', 'version': 'en vigueur depuis le 2008-06-19',
              'texte': 'Les actions personnelles ou mobilières se prescrivent par cinq ans à compter du jour où le titulaire d’un droit a connu ou aurait dû connaître les faits lui permettant de l’exercer.'}


class Stockage(FakeNextcloud):
    def __init__(self):
        super().__init__()
        self.dossiers = []

    def ensure_folder(self, path, boundary):
        self.dossiers.append((path, boundary))
        return path

    def list_folder(self, path):
        return [{'path': c, 'directory': False, 'size': len(v)} for c, v in sorted(self.files.items()) if c.rsplit('/', 1)[0] == path]


class FauxPilote:
    """Page Ordalie simulée côté Python : contrôles présents selon la vue, comme la page de ``tests/ordalie_simule`` (relevés des 28 et 29/11 :
    travail par étapes, questions d'Ordalie, plusieurs documents, libellés techniques mêlés au texte de la page)."""

    TITRES = ('Courrier de mise en demeure', 'Note de synthèse')

    def __init__(self, connecte=True, sans_envoyer=False, telechargement=True, doc_mode='export', refus=False, questions=(), documents=None,
                 travail=2, bloque=False, muet=False, messages_initiaux=1):
        self.refus = refus                # page de refus de Google (navigateur piloté)
        self.url, self.connecte, self.sans_envoyer, self.avec_telechargement = '', connecte, sans_envoyer, telechargement
        self.doc_mode = doc_mode          # « Télécharger le document » : 'export' (fenêtre), 'direct' (fichier), 'editeur' (carte sans ce bouton)
        self.gestes, self.saisies, self.importes, self.coches = [], [], [], {}
        self.menu = self.dlg_projet = self.dlg_pj = self.dlg_export = self.menu_fichier = False
        self.calcul, self.projets, self.question = 0, {}, ''
        self.travail, self.bloque, self.muet = travail, bloque, muet   # bloque : Ordalie travaille sans fin ; muet : rien ne bouge, aucun signe
        self.questions_a_venir = [dict(q) for q in questions]          # posées l'une après l'autre pendant le travail
        self.question_en_cours, self.ouverte, self.reponses, self.rappels = None, False, [], []
        self.nb_documents, self.doc_courant, self.telecharge = documents, 0, False
        self.etapes, self.messages, self.messages_initiaux, self.envois = 0, 0, messages_initiaux, 0
        self.non_prevus, self.absente = [], False      # téléchargements restés sous un GUID (rendus renommés) ; conversation disparue

    def ouvrir(self, url):
        self.url = url
        self.gestes.append(('ouvrir', url))
        self.menu = self.dlg_projet = self.dlg_pj = self.dlg_export = self.menu_fichier = False
        if self._vue() == 'agent' and self.messages == 0 and not self.envois and not self.absente:
            self.messages = self.messages_initiaux   # conversation rouverte : l'échange précédent est affiché

    def adresse(self):
        return self.url

    def _vue(self):
        return (parse_qs(urlsplit(self.url).query).get('view') or ['accueil'])[0]

    def cartes(self):
        n = self.nb_documents if self.nb_documents is not None else (1 if 'mise en demeure' in self.question.lower() else 0)
        return [{'titre': self.TITRES[i % 2], 'meta': 'DOCX · 15,8 ko · DOS-001', 'etat': 'Créé', 'telecharger': self.doc_mode != 'editeur', 'editer': True}
                for i in range(n)]

    def _fini(self):
        return self._vue() == 'agent' and self.calcul == 0 and self.question_en_cours is None and self.messages > 0 and not self.bloque and not self.muet

    def controles(self):
        if not self.connecte:
            return [('button', 'Continuer avec Google'), ('textbox', 'Mot de passe'), ('button', 'Se connecter')]
        v = self._vue()
        out = [('button', 'Afficher le menu')]
        if self.menu:
            out += [('button', 'Nouveau projet'), ('button', 'Tous les projets')]
        if self.dlg_projet:   # fenêtre relevée sur le vrai site
            out += [('button', 'Fermer'), ('textbox', 'Nom du projet'), ('button', 'Privé'), ('button', 'Couleur'), ('button', 'Parcourir mes fichiers'),
                    ('button', 'Depuis mon espace'), ('button', 'Annuler'), ('button', 'Créer le projet')]
            return out
        if self.dlg_pj:
            out += [('button', 'Importer des documents'), ('button', 'Fermer')]
        if v in ('accueil', 'project', 'agent'):   # la conversation a aussi sa zone de question (suite de l'échange)
            out += [('textbox', 'Posez votre question'), ('button', 'Pièces jointes')] + ([] if self.sans_envoyer else [('button', 'Envoyer')])
        if v == 'agent':
            if self.calcul > 0 or self.bloque:
                out += [('button', 'Annuler')]
            if self.question_en_cours is not None:
                if self.ouverte:
                    out += [('radio', o['titre'] + ' ' + o.get('detail', '')) for o in self.question_en_cours.get('options', [])]
                    out += [('textbox', 'Tapez votre réponse…'), ('button', 'Passer Échap')]
                else:
                    out += [('button', 'Répondre ›'), ('button', 'Aucune réponse')]
            if self._fini():
                out += [('group', 'Message assistant'), ('button', 'Exporter')]
                for c in self.cartes():   # carte de chaque document produit
                    out += [('button', c['titre']), ('button', 'Ouvrir dans l’éditeur')] + ([('button', 'Télécharger le document')] if c['telecharger'] else [])
                if self.dlg_export:
                    out += [('radio', 'DOCX'), ('checkbox', 'Version propre'), ('checkbox', 'Anonymiser le document'), ('button', 'Télécharger DOCX')]
        if v == 'doc':
            out += [('button', 'Fichier')]
            if self.menu_fichier:
                out += [('menuitem', 'Télécharger')]
            if self.dlg_export:
                out += [('radio', 'DOCX'), ('checkbox', 'Version propre'), ('checkbox', 'Anonymiser le document'), ('button', 'Télécharger DOCX')]
        return out

    def _tous(self, roles, motif):
        r = re.compile(motif)
        return [nom for role, nom in self.controles() if role in roles and r.fullmatch(nom)]

    def _cherche(self, roles, motif):
        return next(iter(self._tous(roles, motif)), None)

    def trouver(self, roles, motif):
        return self._cherche(roles, motif) is not None

    def compter(self, roles, motif):
        return len(self._tous(roles, motif))

    def cliquer_n(self, roles, motif, n):
        noms = self._tous(roles, motif)
        if n >= len(noms):
            raise od.MainAAvocat('controle_absent')
        self.doc_courant = n
        self._clic(noms[n])

    def cliquer(self, roles, motif, dernier=False):
        nom = self._cherche(roles, motif)
        if nom is None:
            raise od.MainAAvocat('controle_absent')
        self._clic(nom)

    def _clic(self, nom):
        self.gestes.append(('clic', nom))
        if nom == 'Afficher le menu':
            self.menu = True
        elif nom == 'Nouveau projet':
            self.dlg_projet = True
        elif nom == 'Créer le projet':
            ident = 'p-%d' % (len(self.projets) + 1)
            self.projets[ident] = self.saisies[-1][1]
            self.ouvrir(self.url.split('?')[0] + '?view=project&id=' + ident)
        elif nom == 'Pièces jointes':
            self.dlg_pj = True
        elif nom == 'Fermer':
            self.dlg_pj = False
        elif nom == 'Envoyer':
            self.question = self.saisies[-1][1]
            self.calcul, self.etapes, self.envois = self.travail, 0, self.envois + 1
            if self._vue() != 'agent':
                self.ouvrir(self.url.split('?')[0] + '?view=agent&id=c-1')
        elif nom == 'Fichier':
            self.menu_fichier = True
        elif nom == 'Télécharger le document':
            if self.doc_mode == 'direct':
                self.telecharge = True
            else:
                self.dlg_export = True
        elif nom == 'Ouvrir dans l’éditeur':
            self.ouvrir(self.url.split('?')[0] + '?view=doc&id=d-%d&assistant=c-1' % (self.doc_courant + 1))
        elif nom == 'Télécharger':
            self.dlg_export = True
        elif nom == 'Télécharger DOCX':
            self.telecharge = True
        elif nom == 'Répondre ›':
            self.ouverte = True

    def saisir(self, roles, motif, texte):
        nom = self._cherche(roles, motif)
        if nom is None:
            raise od.MainAAvocat('champ_absent')
        if 'passe' in nom.lower():
            raise Stop('saisie_protegee_refusee')
        self.saisies.append((nom, texte))

    def cocher(self, motif, valeur):
        self.coches[motif] = valeur
        return True

    def texte_present(self, texte):
        return texte == 'Tâche prête' and self._fini()

    def connexion_requise(self):
        return not self.connecte

    def connexion_refusee(self):
        return self.refus

    def verification(self):
        return False

    def importer(self, chemins):
        self.importes = [Path(c).name for c in chemins]
        self.contenus = [Path(c).read_bytes() for c in chemins]
        return True

    # ------------------------------------------------------------------ travail d'Ordalie (un pas par lecture de l'activité)
    def activite(self):
        if self._vue() != 'agent':
            return {'travaille': False, 'etapes': 0, 'longueur': 0, 'messages': 0, 'fini': False}
        if self.bloque:
            self.etapes += 1
            return {'travaille': True, 'etapes': self.etapes, 'longueur': 100 * self.etapes, 'messages': self.messages, 'fini': False}
        if self.muet:
            return {'travaille': False, 'etapes': 0, 'longueur': 10, 'messages': self.messages, 'fini': False}
        if self.question_en_cours is None and self.calcul > 0:
            self.calcul -= 1
            self.etapes += 1
            if self.calcul == 0:
                if self.questions_a_venir:
                    self.question_en_cours = self.questions_a_venir.pop(0)
                    self.ouverte = not self.question_en_cours.get('fermee')
                else:
                    self.messages += 1                       # réponse finale affichée
        return {'travaille': self.calcul > 0, 'etapes': self.etapes, 'longueur': 100 * self.etapes + len(self.question), 'messages': self.messages,
                'fini': self._fini()}

    def question_ordalie(self):
        q = self.question_en_cours
        if q is None or self._vue() != 'agent':
            return None
        if not self.ouverte:
            return {'fermee': True, 'titre': '', 'options': [], 'libre': True, 'passer': True}
        return {'fermee': False, 'titre': q['titre'], 'options': [dict(o) for o in q.get('options', [])], 'libre': True, 'passer': True}

    def ouvrir_question(self):
        self._clic('Répondre ›')

    def _apres_reponse(self, rappel):
        self.rappels += [self.question_en_cours['titre'], rappel]   # rappel de la question-choix affiché dans la réponse (relevé)
        self.question_en_cours, self.ouverte = None, False
        self.calcul = self.travail

    def repondre_option(self, n):
        self.reponses.append(('option', n))
        self.gestes.append(('clic', 'option %d' % n))
        self._apres_reponse(self.question_en_cours['options'][n]['titre'])

    def repondre_texte(self, texte):
        self.reponses.append(('texte', texte))
        self._apres_reponse(texte)

    def passer(self):
        self.reponses.append(('passer',))
        self.gestes.append(('clic', 'Passer'))
        self._apres_reponse('Aucune réponse')

    def repondre_manuellement(self, n=0):
        """L'avocat répond lui-même dans la fenêtre d'Ordalie (aucun geste de l'agent)."""
        self._apres_reponse(self.question_en_cours['options'][n]['titre'])

    def lire_reponse(self):
        doc = [{'texte': 'Courrier de mise en demeure', 'url': 'https://ordalie.com/r/ws:ordalie:d-1'}]     # pas de lien « view=doc » (relevé)
        cartes = self.cartes() if self._fini() else []
        etapes = ['Réflexion', 'Répondue', '2 étapes', 'Vérification du délai légal',
                  'prescription cinq ans actions personnelles mobilières connaissance faits · 3 documents', 'Lecture de l’article applicable',
                  'Article 2224 · 2008 06 19'] + (['Préparer la note Word'] if self.cartes() else [])   # titre d'étape court après la dernière ligne technique
        reponse = ['Selon l’article 2224 du Code civil, l’action se prescrit par cinq ans. Question reçue : ' + self.question, '',
                   'Le délai court du jour où le titulaire a connu les faits lui permettant d’agir.']
        bas = [ligne for c in cartes for ligne in ('DOC', c['titre'], 'Créé', c['meta'])] + ['1 Source', 'Exporter', 'Partager']
        texte = '\n'.join(etapes + self.rappels + reponse + bas)       # texte brut de la page : libellés techniques mêlés (relevé du 29/11)
        return {'texte': texte, 'boutons': ['Réflexion', '2 étapes'], 'documents': cartes, 'documents_avant': 0, 'editeurs_avant': 0,
                'liens': [{'texte': 'Code civil, art. 2224', 'url': LIEN}] + (doc if cartes else []),
                'sources': [{'texte': 'Code civil, art. 2224', 'url': LIEN, 'etat': 'En vigueur'}], 'titre': 'Prescription quinquennale civile'}

    def restants(self):
        out, self.non_prevus = self.non_prevus, []
        from agent.cdp5673 import nom_telecharge
        return [(nom_telecharge(n, o), o) for n, o in out]

    def telechargement(self, delai):
        if self.avec_telechargement and self.telecharge:
            self.telecharge = False
            cartes = self.cartes()
            titre = cartes[self.doc_courant]['titre'] if self.doc_courant < len(cartes) else 'Courrier de mise en demeure'
            return titre + '.docx', DOCX if self.doc_courant == 0 else DOCX + b'-%d' % self.doc_courant
        return None


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.addCleanup(mb.clear)
        private_json(self.f.matter_file, self.f.matters + [DOS2])
        self.d = Desk(self.f.c)
        self.d.db.execute(mb.SCHEMA)
        for owner, name, role in GENS:
            self.d.db.execute("INSERT OR REPLACE INTO membres5650(owner,name,role,first_seen,last_seen) VALUES(?,?,?,'2026-11-28','2026-11-28')", (owner, name, role))
        self.d.db.commit()
        self.st = Stockage()
        p = patch.object(od, '_client', lambda desk: self.st)
        p.start()
        self.addCleanup(p.stop)
        self.st.add('/Dossiers/DEMO/Pieces/contrat.pdf', b'%PDF-1.4 contrat fictif')
        self.d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True})
        self.telechargements = Path(tempfile.mkdtemp(prefix='axh-telechargements-'))      # « Téléchargements » simulé
        p2 = patch.dict('os.environ', {'AXIORHUB_TELECHARGEMENTS': str(self.telechargements)})
        p2.start()
        self.addCleanup(p2.stop)
        import shutil
        self.addCleanup(shutil.rmtree, self.telechargements, True)

    def mission(self, demande, pilote):
        mgr = nv.Manager(self.f.c)
        row = self.d.db.execute('SELECT * FROM ordalie56113_demandes WHERE id=?', (demande,)).fetchone()
        s = nv.Session(mgr, row['owner'], 'Ordalie', row['dossier'], row['role'])
        m = od.Mission(self.f.c, demande, s, pilote)
        return m, s

    def autorise(self, demande):
        self.d.db.execute("UPDATE ordalie56113_demandes SET etat='en_cours' WHERE id=?", (demande,))
        self.d.db.commit()

    def ligne(self, demande):
        return Desk(self.f.c).db.execute('SELECT * FROM ordalie56113_demandes WHERE id=?', (demande,)).fetchone()


# ---------------------------------------------------------------------------------------------------- O01 déclenchement
class Declenchement(unittest.TestCase):
    def test_O01_formules_reconnues_et_question_nettoyee(self):
        cas = {'Demande à Ordalie : quel est le délai de prescription de l’action en paiement ?': ('question', 'Quel est le délai de prescription de l’action en paiement ?'),
               'Passe par Ordalie pour trouver la jurisprudence sur la rupture brutale': ('question', None),
               'Compare avec Ordalie ta réponse sur la prescription': ('comparaison', None),
               'Vérifie avec Ordalie que l’article 2224 est toujours en vigueur': ('verification', None),
               'Rédige un courrier de mise en demeure avec Ordalie pour le client MARTIN': ('redaction', None),
               'pose la question à ordalie : prescription biennale ?': ('question', 'Prescription biennale ?')}
        for texte, (genre, question) in cas.items():
            trouve = od.detecter(texte)
            self.assertEqual(trouve[0], genre, texte)
            self.assertNotRegex(trouve[1], r'(?i)\b(?:avec|par|à)\s+ordalie\b', texte)
            if question:
                self.assertEqual(trouve[1], question)
        for texte in ('Quel est le délai de prescription ?', 'Ordalie est un éditeur de logiciels', 'Rédige un courrier de mise en demeure'):
            self.assertIsNone(od.detecter(texte), texte)

    def test_O01_liens_legifrance(self):
        self.assertEqual(od.legifrance(LIEN), 'https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000019017112')
        self.assertEqual(od.legifrance('https://example.test/autre'), 'https://example.test/autre')


# ---------------------------------------------------------------------------------------------------- O02 confidentialité
class Confidentialite(Base):
    def test_O02_desactive_par_defaut_et_dossier_reserve_refuse(self):
        self.d.setting(od.REGLAGES_CLE, None)
        self.assertFalse(od.reglages(self.d)['actif'])                                     # désactivé par défaut
        with self.assertRaisesRegex(Stop, 'ordalie_desactive'):
            od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?')
        self.d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True})
        mb.set_reserve(self.f.c['state_dir'], 'DOS-002', [AVOCATE])
        with self.assertRaisesRegex(Stop, 'ordalie_dossier_reserve'):                     # même pour la personne qui y a droit
            od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', 'DOS-002')
        with self.assertRaisesRegex(Stop, 'introuvable'):                                  # absent pour les autres : réponse neutre
            od.preparer(self.d, ASSISTANT, 'assistant', 'Délai de prescription ?', 'DOS-002')
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM ordalie56113_demandes').fetchone()[0], 0)
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            od.regler(self.d, AVOCATE, 'avocat', {'actif': True})

    def test_O02_liste_exacte_pseudonymisation_et_pieces_bornees(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Le Client DEMO peut-il encore agir contre MARTIN ?', 'DOS-001', 'question', ['/Dossiers/DEMO/Pieces/contrat.pdf'])
        self.assertEqual(d['etat'], 'a_autoriser')
        self.assertTrue(d['envoi']['pseudonymise'])
        self.assertNotIn('DEMO', d['envoi']['texte'])                                    # texte EXACT qui partira, noms remplacés
        self.assertGreaterEqual(d['envoi']['remplacements'], 1)
        self.assertEqual(d['envoi']['pieces'], [{'chemin': '/Dossiers/DEMO/Pieces/contrat.pdf', 'nom': 'contrat.pdf', 'taille': 23}])
        self.assertEqual(d['envoi']['projet'], 'DOS-001')                                 # la seule référence du dossier, jamais le client
        brut = od.preparer(self.d, AVOCATE, 'avocat', 'Le Client DEMO peut-il agir ?', 'DOS-001', pseudonymiser=False)
        self.assertEqual(brut['envoi']['texte'], 'Le Client DEMO peut-il agir ?')
        with self.assertRaisesRegex(Stop, 'piece_hors_dossier'):
            od.preparer(self.d, AVOCATE, 'avocat', 'Question ?', 'DOS-001', 'question', ['/Dossiers/MARTIN/secret.pdf'])
        with self.assertRaisesRegex(Stop, 'question_requise'):
            od.preparer(self.d, AVOCATE, 'avocat', 'x' * (od.MAX_QUESTION + 1))

    def test_O02_rien_ne_part_sans_autoriser(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', 'DOS-001')
        pilote = FauxPilote()
        r = od.autoriser(self.d, AVOCATE, 'avocat', d['id'], 'refuser', pilote=pilote)
        self.assertEqual(r['etat'], 'refusee')
        self.assertEqual(pilote.gestes, [])                                               # aucun geste sur Ordalie
        with self.assertRaisesRegex(Stop, 'demande_deja_decidee'):
            od.autoriser(self.d, AVOCATE, 'avocat', d['id'], 'autoriser', pilote=pilote)
        with self.assertRaisesRegex(Stop, 'demande_absente'):                            # la demande d'une autre personne
            od.autoriser(self.d, ASSISTANT, 'assistant', d['id'], 'autoriser', pilote=pilote)
        autre = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?')
        with self.assertRaisesRegex(Stop, 'navigateur_reserve_au_poste'):                 # serveur du cabinet : pas de navigateur supervisé
            od.autoriser(self.d, AVOCATE, 'avocat', autre['id'], 'autoriser', auth={})
        self.assertEqual(self.ligne(autre['id'])['etat'], 'a_autoriser')


# ---------------------------------------------------------------------------------------------------- O03 recette
class Recette(Base):
    def test_O03_question_reponse_sources_note_projet_et_discussion(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription de l’action en paiement ?', 'DOS-001', 'question', ['/Dossiers/DEMO/Pieces/contrat.pdf'],
                        pseudonymiser=False, fil='fil-1', message=1)
        self.autorise(d['id'])
        pilote = FauxPilote()
        m, s = self.mission(d['id'], pilote)
        m.executer()
        self.assertEqual(s.state, 'termine', (s.error, s.steps[-3:]))
        row = self.ligne(d['id'])
        self.assertEqual(row['etat'], 'pret')
        self.assertIn('cinq ans', row['reponse'])
        sources = json.loads(row['sources'])
        self.assertEqual(sources, [{'texte': 'Code civil, art. 2224', 'url': 'https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000019017112', 'etat': 'En vigueur'}])
        self.assertEqual(pilote.importes, ['contrat.pdf'])
        self.assertEqual(pilote.contenus, [b'%PDF-1.4 contrat fictif'])
        self.assertFalse((Path(self.f.c['state_dir']) / 'ordalie56113' / 'envoi' / str(d['id'])).exists())   # copie temporaire effacée
        self.assertEqual(pilote.question, 'Délai de prescription de l’action en paiement ?')
        self.assertEqual(Desk(self.f.c).db.execute("SELECT nom FROM ordalie56113_projets WHERE dossier='DOS-001'").fetchone()[0], 'DOS-001')
        self.assertIn(('clic', 'Créer le projet'), pilote.gestes)
        self.assertNotIn(('clic', 'Privé'), pilote.gestes)                                 # confidentialité du projet laissée telle quelle
        self.assertEqual(row['titre'], 'Prescription quinquennale civile')                  # titre généré par Ordalie
        from agent import notes56113
        note = notes56113.lire(Desk(self.f.c), ASSISTANT, 'assistant', row['note'])            # note partagée avec le dossier
        self.assertIn('Code civil, art. 2224', note['texte'])
        self.assertIn('legifrance.gouv.fr', note['texte'])
        # seconde demande : le même projet Ordalie est rouvert, pas recréé
        d2 = od.preparer(self.d, AVOCATE, 'avocat', 'Autre question ?', 'DOS-001', pseudonymiser=False, nouvelle=True)   # nouvelle conversation demandée
        self.autorise(d2['id'])
        p2 = FauxPilote()
        m2, _ = self.mission(d2['id'], p2)
        m2.executer()
        self.assertNotIn(('clic', 'Nouveau projet'), p2.gestes)
        self.assertTrue(any(g[0] == 'ouvrir' and 'view=project' in g[1] for g in p2.gestes))
        report = Desk(self.f.c).db.execute("SELECT content FROM assistant_messages WHERE thread_id='fil-1' AND role='assistant'").fetchone()
        self.assertIn('Code civil, art. 2224', report[0])                                  # reportée dans la discussion de l'agent

    def _table(self, nom):
        return bool(self.d.db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (nom,)).fetchone())

    def test_O03_page_de_connexion_main_a_l_avocat_jamais_de_mot_de_passe(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', pseudonymiser=False)
        self.autorise(d['id'])
        pilote = FauxPilote(connecte=False)
        m, s = self.mission(d['id'], pilote)
        mains = []

        def main(question, description, kind='question'):
            mains.append(question)
            self.assertEqual(kind, 'connexion')                                               # « Se connecter dans une fenêtre normale » mis en avant
            pilote.connecte = True                                                        # l'avocat se connecte lui-même puis « Reprendre »
        m.main = main
        m.executer()
        self.assertEqual(mains, [od.T('main.connexion')])
        self.assertFalse([x for x in pilote.saisies if 'passe' in x[0].lower()])
        self.assertEqual(self.ligne(d['id'])['etat'], 'pret')

    def test_O03_interface_changee_arret_propre(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', pseudonymiser=False)
        self.autorise(d['id'])
        pilote = FauxPilote(sans_envoyer=True)
        m, s = self.mission(d['id'], pilote)
        mains = []
        m.main = lambda q, dsc: mains.append(q)
        m.executer()
        self.assertEqual(len(mains), 1)                                                   # main d'abord, puis arrêt propre
        self.assertEqual((self.ligne(d['id'])['etat'], self.ligne(d['id'])['motif']), ('echec', 'interface_ordalie_inattendue'))
        self.assertNotIn(('clic', 'Envoyer'), pilote.gestes)

    def test_O03_redaction_document_range_dans_le_dossier_sans_ecrasement(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Génère un courrier de mise en demeure en Word', 'DOS-001', 'redaction', pseudonymiser=False)
        self.autorise(d['id'])
        pilote = FauxPilote()
        m, s = self.mission(d['id'], pilote)
        m.executer()
        doc = json.loads(self.ligne(d['id'])['document'])
        self.assertEqual(doc['chemin'], '/Dossiers/DEMO/Pièces récupérées/Ordalie/Courrier de mise en demeure.docx')
        self.assertEqual(self.st.files[doc['chemin']], DOCX)
        self.assertTrue(doc['a_relire'])
        self.assertEqual(len(doc['sha256']), 64)
        self.assertEqual(pilote.coches, {'Version propre': True, 'Anonymiser le document': True})
        self.assertIn(('clic', 'Télécharger le document'), pilote.gestes)                   # carte du document d'abord, fenêtre d'export remplie
        self.assertNotIn(('clic', 'Ouvrir dans l’éditeur'), pilote.gestes)
        item = Desk(self.f.c).db.execute('SELECT path FROM prepared_items5689 WHERE source_service=?', ('ordalie56113',)).fetchone()
        self.assertEqual(item[0], doc['chemin'])                                          # « à relire » : registre des documents préparés
        row = Desk(self.f.c).db.execute('SELECT * FROM ordalie56113_demandes WHERE id=?', (d['id'],)).fetchone()
        again = od.ranger_fichier(Desk(self.f.c), row, 'Courrier de mise en demeure.docx', DOCX + b'v2', AVOCATE)
        self.assertTrue(again['chemin'].endswith('Courrier de mise en demeure (2).docx'))   # jamais d'écrasement
        self.assertEqual(self.st.files[doc['chemin']], DOCX)

    def test_O03_telechargement_direct_ou_repli_par_l_editeur(self):
        for mode, attendu in (('direct', 'Télécharger le document'), ('editeur', 'Ouvrir dans l’éditeur')):
            self.d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True, 'anonymiser_document': False})
            d = od.preparer(self.d, AVOCATE, 'avocat', 'Génère un courrier de mise en demeure en Word', 'DOS-001', 'redaction', pseudonymiser=False)
            self.autorise(d['id'])
            pilote = FauxPilote(doc_mode=mode)
            m, s = self.mission(d['id'], pilote)
            m.executer()
            doc = json.loads(self.ligne(d['id'])['document'])
            self.assertTrue(doc['chemin'].startswith('/Dossiers/DEMO/Pièces récupérées/Ordalie/Courrier de mise en demeure'), (mode, doc))
            self.assertIn(('clic', attendu), pilote.gestes, mode)
            if mode == 'direct':
                self.assertEqual(pilote.coches, {})                                             # fichier reçu tel quel : aucune fenêtre à remplir
            else:
                self.assertIn(('clic', 'Fichier'), pilote.gestes)
                self.assertEqual(pilote.coches, {'Version propre': True, 'Anonymiser le document': False})   # selon le réglage

    def test_O03_sans_dossier_enregistre_dans_le_dossier_du_poste(self):
        with tempfile.TemporaryDirectory() as dossier:
            self.d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True, 'dossier_local': dossier})
            d = od.preparer(self.d, AVOCATE, 'avocat', 'Rédige une mise en demeure', '', 'redaction', pseudonymiser=False)
            row = self.d.db.execute('SELECT * FROM ordalie56113_demandes WHERE id=?', (d['id'],)).fetchone()
            a = od.ranger_fichier(self.d, row, '../Mise en demeure:<1>.docx', DOCX, AVOCATE)
            b = od.ranger_fichier(self.d, row, '../Mise en demeure:<1>.docx', DOCX + b'v2', AVOCATE)
            c = od.ranger_fichier(self.d, row, 'Autre.docx', DOCX, AVOCATE)
            self.assertEqual(Path(a['chemin']).parent, Path(dossier))                     # dossier choisi dans les réglages
            self.assertNotIn(':', Path(a['chemin']).name)
            self.assertNotEqual(a['chemin'], b['chemin'])                                   # suffixe, jamais d'écrasement
            self.assertEqual((Path(a['chemin']).read_bytes(), Path(b['chemin']).read_bytes()), (DOCX, DOCX + b'v2'))
            self.assertEqual((c['chemin'], c['doublon']), (a['chemin'], True))            # même contenu : jamais rangé deux fois

    def test_O03_telechargement_absent_main_a_l_avocat(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Génère un courrier de mise en demeure en Word', 'DOS-001', 'redaction', pseudonymiser=False)
        self.autorise(d['id'])
        pilote = FauxPilote(telechargement=False)
        m, s = self.mission(d['id'], pilote)
        mains = []
        m.main = lambda q, dsc: mains.append(q)
        m.executer()
        self.assertEqual(mains, [od.T('main.telechargement')])
        self.assertEqual(json.loads(self.ligne(d['id'])['document']), {})


# ---------------------------------------------------------------------------------------------------- O04 comparaison
class Comparaison(Base):
    def test_O04_comparaison_par_le_modele_local(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', 'DOS-001', 'comparaison', pseudonymiser=False)
        self.autorise(d['id'])
        m, s = self.mission(d['id'], FauxPilote())
        m.executer()
        job = Desk(self.f.c).db.execute('SELECT args FROM jobs WHERE kind=?', (od.JOB_COMPARER,)).fetchone()
        self.assertIsNotNone(job)
        appels = []

        class Modele:
            def __init__(self, sortie):
                self.sortie = sortie

            def complete(self, messages, temperature=None, max_tokens=None, json_schema=None):
                appels.append(messages)
                return self.sortie

        q = patch('agent.fiabilite135.lire_manquantes', return_value=[ARTICLE_LU])
        q.start()
        self.addCleanup(q.stop)
        out = od.comparer(Desk(self.f.c), json.loads(job[0]), model=Modele(json.dumps({'accords': ['Prescription quinquennale (art. 2224).'], 'divergences': [],
                                                                                       'synthese': 'Les deux réponses concordent.'})),
                          modele_cabinet=Modele('Cinq ans, article 2224 du Code civil.'))
        self.assertEqual(out['etat'], 'faite')
        cmp = json.loads(self.ligne(d['id'])['comparaison'])
        self.assertEqual((cmp['axiorhub'], cmp['accords']), ('Cinq ans, article 2224 du Code civil.', ['Prescription quinquennale (art. 2224).']))
        self.assertIn('DONNÉES', appels[-1][0]['content'])
        self.assertEqual(od.comparer(Desk(self.f.c), json.loads(job[0]))['etat'], 'deja_faite')


# ---------------------------------------------------------------------------------------------------- O05 fenêtre de l'agent, routes, page simulée
class Agent(Base):
    def test_O05_depuis_la_fenetre_de_l_agent_rien_ne_part(self):
        with patch('agent.model.Model', side_effect=AssertionError('aucun modèle')):
            r = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : délai de prescription en matière commerciale ?', 'DOS-001', 'fil-1', 3)
        self.assertEqual(r['genre'], 'question')
        row = self.d.db.execute('SELECT * FROM ordalie56113_demandes WHERE id=?', (r['demande'],)).fetchone()
        self.assertEqual((row['etat'], row['fil'], row['message'], row['role']), ('a_lancer', 'fil-1', 3, 'avocat'))   # instruction explicite : part directement
        self.assertTrue(r['texte'].startswith('Envoyé à Ordalie'))
        self.assertIsNone(od.depuis_l_agent(self.d, AVOCATE, '', 'Quel est le délai de prescription ?', '', 'fil-1', 4))
        mb.set_reserve(self.f.c['state_dir'], 'DOS-002', [AVOCATE])
        refus = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : prescription ?', 'DOS-002', 'fil-1', 5)
        self.assertEqual(refus['refus'], 'ordalie_dossier_reserve')
        src = (ROOT / 'agent' / 'integration.py').read_text(encoding='utf-8')
        self.assertIn('from .ordalie56113 import depuis_l_agent', src)

    def test_O05_page_simulee_meme_structure_accessible(self):
        html = (ROOT / 'tests' / 'ordalie_simule' / 'index.html').read_text(encoding='utf-8')
        js = (ROOT / 'tests' / 'ordalie_simule' / 'ordalie.js').read_text(encoding='utf-8')
        for nom in ('Afficher le menu', 'Nouveau projet', 'Pièces jointes', 'Importer des documents', 'Fermer', 'Exporter le document', 'Version propre',
                    'Anonymiser le document', 'Télécharger DOCX', 'placeholder="Nom du projet"', 'Privé', 'Couleur', 'Glissez vos premiers documents',
                    'PDF, Word, Excel, images', 'Parcourir mes fichiers', 'Depuis mon espace', 'ou glissez-déposez ici', '>Annuler<', '>Créer le projet<', 'Récents'):
            self.assertIn(nom, html, nom)
        self.assertNotIn('>Créer<', html)
        for nom in ("'Envoyer'", "'Annuler'", "'Tâche en cours'", "'Tâche prête'", "'Message assistant'", "'aria-label': 'Sources'", "'aria-label': 'Documents'",
                    'view=agent', 'view=doc', "'Fichier'", "'Télécharger'", 'LEGIARTI000019017112', '/40000', "'Créé'", "'Ouvrir dans l’éditeur'",
                    "'Télécharger le document'", 'https://ordalie.com/r/ws:ordalie:', "'Préparer la note Word'", "'Prescription quinquennale civile'"):
            self.assertIn(nom, js, nom)
        self.assertNotIn("'Ouvrir le document", js)                                        # aucun lien « view=doc » dans la réponse (relevé)
        self.assertNotRegex(js, r'fetch\(|XMLHttpRequest|https?://(?!ordalie\.com/r/)')   # aucune requête ; seuls des liens vers les textes


class Application(tw.WebWorkshopTests):
    def json(self, path, method='GET', body=None, query='', **kw):
        r = self.call('/api440/' + path, method, body, query=query, **kw)
        return r['status'], json.loads(r['body'] or b'{}'), r

    def test_O06_routes_desactive_reglage_preparer_autoriser(self):
        st, d, _ = self.json('m56113/ordalie/preparer', 'POST', {'question': 'Délai ?', 'cle': 'o113-' + 'a' * 32})
        self.assertEqual((st, d['error']), ('403 Forbidden', 'ordalie_desactive'))
        st, d, _ = self.json('m56113/ordalie/reglage', 'POST', {'actif': True, 'cle': 'o113-' + 'b' * 32})
        self.assertTrue(d['reglages']['actif'])
        st, d, _ = self.json('m56113/ordalie/preparer', 'POST', {'question': 'Délai ?', 'dossier': 'DOS-001', 'cle': 'o113-' + 'f' * 32})
        self.assertEqual((st, d['error']), ('403 Forbidden', 'navigateur_reserve_au_poste'))   # envoi direct : seulement sur le poste
        self.json('m56113/ordalie/reglage', 'POST', {'actif': True, 'confirmer': True, 'cle': 'o113-' + 'g' * 32})
        st, d, r = self.json('m56113/ordalie/preparer', 'POST', {'question': 'Délai de prescription ?', 'dossier': 'DOS-001', 'cle': 'o113-' + 'c' * 32})
        self.assertEqual((st, d['etat']), ('200 OK', 'a_autoriser'))
        self.assertIn(('Cache-Control', 'private, no-store'), list(r['headers'].items()))
        st, d2, _ = self.json('m56113/ordalie/autoriser', 'POST', {'id': d['id'], 'choix': 'autoriser', 'cle': 'o113-' + 'd' * 32})
        self.assertEqual((st, d2['error']), ('403 Forbidden', 'navigateur_reserve_au_poste'))   # serveur : pas de navigateur supervisé
        self.assertEqual(self.json('m56113/ordalie/preparer', 'POST', {'question': 'x?', 'cle': 'o113-' + 'e' * 32}, csrf=False)[0], '403 Forbidden')
        st, etat, _ = self.json('m56113/ordalie/etat')
        self.assertEqual([x['envoi']['texte'] for x in etat['demandes'] if x['etat'] == 'a_autoriser'][0], 'Délai de prescription ?')
        st, f, _ = self.json('m56113/ordalie/fenetre_normale', 'POST', {'cle': 'o113-' + 'h' * 32})
        self.assertEqual((st, f['error']), ('403 Forbidden', 'navigateur_reserve_au_poste'))
        self.assertEqual(self.json('m56113/ordalie/demande', query='id=999')[0], '404 Not Found')
        js = self.call('/static/v56113-ordalie.js')['body'].decode()
        self.assertNotIn('innerHTML', js)
        self.assertIn('/^https:\\/\\//.test', js)                                           # liens créés pour des adresses https seulement



# ---------------------------------------------------------------------------------------------------- O07 envoi direct (29/11)
class EnvoiDirect(Base):
    def setUp(self):
        super().setUp()
        nv._MANAGER = None
        self.addCleanup(setattr, nv, '_MANAGER', None)

    def test_O07_instruction_explicite_part_sans_confirmation_trace_rangee(self):
        r = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : le Client DEMO peut-il encore agir ?', 'DOS-001', 'fil-1', 3,
                              {'selected_documents': ['/Dossiers/DEMO/Pieces/contrat.pdf']})
        row = self.d.db.execute('SELECT * FROM ordalie56113_demandes WHERE id=?', (r['demande'],)).fetchone()
        self.assertEqual((row['etat'], json.loads(row['pieces'])), ('a_lancer', []))          # pièces seulement si l'instruction les demande
        self.assertNotIn('DEMO', row['envoye'])                                               # pseudonymisation appliquée (réglage par défaut)
        pilote = FauxPilote()
        seance = od.lancer_en_attente(self.f.c, pilote=pilote)
        self.assertTrue(seance)
        nv.manager(self.f.c).thread.join(30)
        row = self.ligne(r['demande'])
        self.assertEqual(row['etat'], 'pret')
        trace = json.loads(row['trace'])
        self.assertEqual((trace['texte'], trace['pieces'], trace['conversation'], trace['pseudonymise']), (row['envoye'], [], 'c-1', True))
        self.assertTrue(trace['heure'])
        self.assertEqual(od.lire(self.d, AVOCATE, 'avocat', r['demande'])['trace']['conversation'], 'c-1')   # visible dans la carte
        self.assertIsNone(od.lancer_en_attente(self.f.c, pilote=FauxPilote()))                  # plus rien à lancer

    def test_O07_pieces_jointes_si_demandees(self):
        r = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie avec les pièces du dossier : délai de prescription ?', 'DOS-001', 'fil-1', 4)
        row = self.d.db.execute('SELECT * FROM ordalie56113_demandes WHERE id=?', (r['demande'],)).fetchone()
        self.assertEqual([x['chemin'] for x in json.loads(row['pieces'])], [])               # rien à la racine de DEMO dans ce stockage simulé
        self.st.add('/Dossiers/DEMO/assignation.pdf', b'%PDF-1.4 fictif')
        r = od.depuis_l_agent(self.d, AVOCATE, '', 'Passe par Ordalie et joins les pièces : délai de prescription ?', 'DOS-001', 'fil-1', 5)
        row = self.d.db.execute('SELECT * FROM ordalie56113_demandes WHERE id=?', (r['demande'],)).fetchone()
        self.assertEqual([x['nom'] for x in json.loads(row['pieces'])], ['assignation.pdf'])

    def test_O07_confirmation_si_reglee_et_dossier_reserve_refuse(self):
        self.d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True, 'confirmer': True})
        r = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : délai de prescription ?', 'DOS-001', 'fil-1', 3)
        self.assertEqual(self.d.db.execute('SELECT etat FROM ordalie56113_demandes WHERE id=?', (r['demande'],)).fetchone()[0], 'a_autoriser')
        self.assertIn('rien n’est encore parti', r['texte'])
        self.assertIsNone(od.lancer_en_attente(self.f.c, pilote=FauxPilote()))                  # rien ne part sans « Autoriser »
        self.d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True})
        mb.set_reserve(self.f.c['state_dir'], 'DOS-002', [AVOCATE])
        refus = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : prescription ?', 'DOS-002', 'fil-1', 6)
        self.assertEqual(refus['refus'], 'ordalie_dossier_reserve')
        # dossier réservé APRÈS la préparation : refusé au lancement, rien ne part
        r2 = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : prescription ?', 'DOS-001', 'fil-1', 7)
        mb.set_reserve(self.f.c['state_dir'], 'DOS-001', [AVOCATE])
        pilote = FauxPilote()
        self.d.db.execute("UPDATE ordalie56113_demandes SET etat='refusee' WHERE id=?", (r['demande'],))
        self.d.db.commit()
        self.assertIsNone(od.lancer_en_attente(self.f.c, pilote=pilote))
        self.assertEqual((self.ligne(r2['demande'])['etat'], self.ligne(r2['demande'])['motif']), ('echec', 'ordalie_dossier_reserve'))
        self.assertEqual(pilote.gestes, [])

    def test_O07_refus_de_google_main_rendue_avec_la_fenetre_normale(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', pseudonymiser=False)
        self.autorise(d['id'])
        pilote = FauxPilote(refus=True)
        m, s = self.mission(d['id'], pilote)
        mains = []

        def main(question, description, kind='question'):
            mains.append((question, kind, description))
            pilote.refus = False                                                              # l'avocat s'est connecté (adresse e-mail ou fenêtre normale)
        m.main = main
        m.executer()
        self.assertEqual(mains[0][:2], (od.T('main.google'), 'connexion'))
        self.assertIn('adresse e-mail', mains[0][2])
        self.assertIn('Se connecter dans une fenêtre normale', mains[0][2])
        self.assertEqual(self.ligne(d['id'])['etat'], 'pret')


# ---------------------------------------------------------------------------------------------------- O08 fenêtre normale (navigateur supervisé)
class FenetreNormale(Base):
    class Navigateur:
        def __init__(self):
            self.arrete = False

        def alive(self):
            return not self.arrete

        def stop(self):
            self.arrete = True

    def setUp(self):
        super().setUp()
        self.mgr = nv.Manager(self.f.c)
        self.mgr.browser = self.Navigateur()
        self.lancements = []
        profil = self.mgr.profil()
        profil.mkdir(parents=True, exist_ok=True)

        class Processus:                                                                      # msedge.exe : se termine tout de suite, le navigateur garde le verrou
            def poll(self):
                return 0

        def lanceur(chemin, adresse):
            self.lancements.append((Path(chemin), adresse))
            (Path(chemin) / 'lockfile').write_text('x')
            return Processus()
        self.mgr.lanceur_normal = lanceur

    def test_O08_meme_profil_sans_pilotage_seance_en_attente_puis_reprendre(self):
        s = nv.Session(self.mgr, AVOCATE, 'Ordalie', '', 'avocat')
        s.state, s.url = 'attente_avocat', 'https://accounts.google.com/v3/signin/rejected?x=1'
        s.pending = {'kind': 'connexion', 'question': nv.MESSAGE_FENETRE_NORMALE, 'description': ''}
        self.mgr.session = s
        out = self.mgr.fenetre_normale(AVOCATE, 'avocat', 'https://ordalie.com/os/')
        self.assertTrue(self.mgr.browser is None)                                              # navigateur piloté fermé avant (même profil)
        self.assertEqual(self.lancements, [(self.mgr.profil(), 'https://ordalie.com/os/')])
        self.assertEqual(out['fenetre_normale']['etat'], 'ouverte')
        self.assertFalse(s.stop_flag)                                                         # la séance attend « Reprendre »
        self.assertTrue(s.pending['fenetre_normale'])
        with self.assertRaisesRegex(Stop, 'fenetre_normale_ouverte'):
            self.mgr.decide(s.id, 'reprendre')
        with self.assertRaisesRegex(Stop, 'fenetre_normale_deja_ouverte'):
            self.mgr.fenetre_normale(AVOCATE, 'avocat', 'https://ordalie.com/os/')
        with self.assertRaisesRegex(Stop, 'fenetre_normale_ouverte'):
            self.mgr._browser()
        with patch.object(nv, 'GRACE_FENETRE', 0):
            self.assertEqual(self.mgr.etat_normale()['etat'], 'ouverte')                       # verrou du profil encore posé
            (self.mgr.profil() / 'lockfile').unlink()                                          # l'avocat a fermé la fenêtre
            self.assertEqual(self.mgr.etat_normale()['etat'], 'fermee')
            self.assertEqual(self.mgr.decide(s.id, 'reprendre')['id'], s.id)                   # « Reprendre » : même profil, session du site gardée

    def test_O08_seance_qui_pilote_arretee_proprement_avant(self):
        s = nv.Session(self.mgr, AVOCATE, 'Portail', '', 'avocat')
        s.state, s.url = 'en_cours', 'https://portail.example.test/connexion'

        class Fil:
            joint = False

            def join(self, timeout=None):
                Fil.joint = True
        self.mgr.session, self.mgr.thread = s, Fil()
        self.mgr.fenetre_normale(AVOCATE, 'avocat')
        self.assertTrue(s.stop_flag and Fil.joint)
        self.assertEqual(self.lancements[0][1], 'https://portail.example.test/connexion')       # là où la main a été rendue
        with self.assertRaisesRegex(Stop, 'adresse_de_connexion_invalide'):
            nv.Manager(self.f.c).fenetre_normale(AVOCATE, 'avocat', 'file:///C:/secret')

    def test_O08_lancement_reel_sans_drapeau_de_pilotage(self):
        from agent import cdp5673
        with patch.object(cdp5673.subprocess, 'Popen') as popen, patch.object(cdp5673, 'find_browser', return_value='C:/Navigateur/msedge.exe'):
            cdp5673.lancer_fenetre_normale(self.mgr.profil(), 'https://ordalie.com/os/')
        args = popen.call_args[0][0]
        self.assertEqual(args[0], 'C:/Navigateur/msedge.exe')
        self.assertIn('--user-data-dir=' + str(self.mgr.profil()), args)
        self.assertEqual(args[-1], 'https://ordalie.com/os/')
        self.assertFalse([a for a in args if re.search(r'remote-debugging|headless|automation|enable-logging|disable-blink', a)], args)
        self.assertTrue(nv.connexion_refusee('https://accounts.google.com/v3/signin/rejected?continue=x'))
        self.assertTrue(nv.connexion_refusee('https://accounts.google.com/x', 'Impossible de vous connecter'))
        self.assertFalse(nv.connexion_refusee('https://ordalie.com/os/', 'Ordalie'))
        js = (ROOT / 'agent' / 'static' / 'v5673.js').read_text(encoding='utf-8')
        self.assertIn("act('fenetre_normale'", js)
        self.assertIn('Se connecter dans une fenêtre normale', js)



# ---------------------------------------------------------------------------------------------------- O09 à O15 : essai réel du 29/11 (A à I)
QUESTION = {'titre': 'Que souhaitez-vous obtenir ?', 'fermee': True,
            'options': [{'titre': 'Rédiger une note Word', 'detail': 'Précisez dans votre réponse le destinataire de la note.'},
                        {'titre': 'Reformuler la phrase', 'detail': 'Une version plus claire du paragraphe.'}]}


class Suivi(Base):
    """Mission jouée dans un fil (comme dans le service) ; le test répond à la place de l'avocat, depuis le fil principal."""

    def setUp(self):
        super().setUp()
        nv._MANAGER = None
        self.addCleanup(setattr, nv, '_MANAGER', None)

    def regler(self, **valeurs):
        self.d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': True, **valeurs})

    def lancer(self, demande, pilote):
        import threading
        m, s = self.mission(demande, pilote)
        s.manager.session = s                                                                  # séance du gestionnaire : décisions et réponses
        t = threading.Thread(target=m.executer, daemon=True)
        t.start()
        self.addCleanup(t.join, 30)
        return m, s, t

    def attendre_question(self, s, delai=20):
        import time
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            if s.pending and s.pending.get('kind') == 'ordalie_question':
                return s.pending
            time.sleep(0.02)
        self.fail('question d’Ordalie non relayée (%s)' % s.state)

    def test_O09_question_relayee_option_choisie_puis_reponse_finale_et_deux_documents(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Rédige une note sur la prescription', 'DOS-001', 'question', pseudonymiser=False, fil='fil-9', message=1)
        self.autorise(d['id'])
        pilote = FauxPilote(questions=[QUESTION], documents=2, travail=3)
        m, s, t = self.lancer(d['id'], pilote)
        q = self.attendre_question(s)
        self.assertEqual(q['titre'], 'Que souhaitez-vous obtenir ?')
        self.assertEqual([o['titre'] for o in q['options']], ['Rédiger une note Word', 'Reformuler la phrase'])
        self.assertEqual(q['options'][0]['detail'], 'Précisez dans votre réponse le destinataire de la note.')
        self.assertTrue(q['libre'] and q['passer'])
        self.assertIn(('clic', 'Répondre ›'), pilote.gestes)                                 # bloc « En attente de votre réponse » ouvert
        suivi = od.lire(self.d, AVOCATE, 'avocat', d['id'])['suivi']
        self.assertEqual((suivi['phase'], suivi['question']['titre']), ('question', 'Que souhaitez-vous obtenir ?'))   # carte et fenêtre de l'agent
        self.assertEqual(s.state, 'attente_avocat')                                           # séance gardée ouverte, sans délai de coupure
        nv.Manager.decide(s.manager, s.id, 'option', '0')
        t.join(30)
        self.assertEqual(pilote.reponses, [('option', 0)])
        row = self.ligne(d['id'])
        self.assertEqual((row['etat'], s.state), ('pret', 'termine'), (s.error, s.steps[-4:]))
        # F : réponse sans libellés techniques ni rappel de la question-choix ; étapes à part
        for parasite in ('Réflexion', 'Répondue', '2 étapes', 'Vérification du délai légal', '· 3 documents', 'Article 2224 · 2008 06 19',
                         'Que souhaitez-vous obtenir', 'Rédiger une note Word', 'Créé', 'DOCX ·', 'Exporter', '1 Source'):
            self.assertNotIn(parasite, row['reponse'], parasite)
        self.assertTrue(row['reponse'].startswith('Selon l’article 2224'))
        self.assertIn('Le délai court du jour', row['reponse'])
        self.assertIn('Vérification du délai légal', json.loads(row['etapes']))
        self.assertIn('Préparer la note Word', json.loads(row['etapes']))
        self.assertNotIn('Préparer la note Word', row['reponse'])
        # G : les deux documents téléchargés et rangés dans le dossier AxiorHub
        docs = json.loads(row['documents'])
        self.assertEqual([x['titre'] for x in docs], ['Courrier de mise en demeure', 'Note de synthèse'])
        self.assertEqual([x['nom'] for x in docs], ['Courrier de mise en demeure.docx', 'Note de synthèse.docx'])
        self.assertTrue(all(x['chemin'] in self.st.files and x['ordalie'] == 'DOCX · 15,8 ko · DOS-001' for x in docs))
        self.assertEqual(pilote.gestes.count(('clic', 'Télécharger le document')), 2)
        from agent import notes56113
        note = notes56113.lire(Desk(self.f.c), AVOCATE, 'avocat', row['note'])['texte']
        self.assertLess(note.index('Sources'), note.index(od.T('etapes.titre')))            # étapes repliées en dernier, hors de la réponse
        self.assertEqual(note.count(od.T('document.range', chemin='')[:20]), 2)
        report = Desk(self.f.c).db.execute("SELECT content FROM assistant_messages WHERE thread_id='fil-9' AND role='assistant'").fetchone()[0]
        self.assertNotIn('2 étapes', report)

    def test_O09_reponse_libre_puis_passer_questions_successives(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', pseudonymiser=False)
        self.autorise(d['id'])
        seconde = {'titre': 'Faut-il citer la jurisprudence ?', 'options': [{'titre': 'Oui', 'detail': ''}, {'titre': 'Non', 'detail': ''}]}
        pilote = FauxPilote(questions=[QUESTION, seconde])
        m, s, t = self.lancer(d['id'], pilote)
        self.attendre_question(s)
        with self.assertRaisesRegex(Stop, 'choix_invalide'):
            nv.Manager.decide(s.manager, s.id, 'inconnu', '')
        nv.Manager.decide(s.manager, s.id, 'texte', 'Une note courte pour Me DURAND.')
        import time
        fin = time.monotonic() + 20
        while time.monotonic() < fin and not (s.pending and s.pending.get('titre') == 'Faut-il citer la jurisprudence ?'):
            time.sleep(0.02)
        self.assertEqual(s.pending['titre'], 'Faut-il citer la jurisprudence ?')               # plusieurs questions de suite
        nv.Manager.decide(s.manager, s.id, 'passer', '')
        t.join(30)
        self.assertEqual(pilote.reponses, [('texte', 'Une note courte pour Me DURAND.'), ('passer',)])
        row = self.ligne(d['id'])
        self.assertEqual(row['etat'], 'pret')
        self.assertNotIn('Une note courte pour Me DURAND.', row['reponse'])                  # rappel de la réponse donnée : hors du texte

    def test_O09_reponse_donnee_dans_ordalie_par_l_avocat_qui_a_pris_la_main(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', pseudonymiser=False)
        self.autorise(d['id'])
        pilote = FauxPilote(questions=[QUESTION])
        m, s, t = self.lancer(d['id'], pilote)
        self.attendre_question(s)
        s.hold = True                                                                          # « Prendre la main »
        pilote.repondre_manuellement(0)                                                        # il répond lui-même dans la fenêtre
        s.hold = False                                                                         # « Reprendre » : la mission relit et finit
        t.join(30)
        self.assertEqual(pilote.reponses, [])
        self.assertEqual(self.ligne(d['id'])['etat'], 'pret')
        self.assertNotIn('Rédiger une note Word', self.ligne(d['id'])['reponse'])

    def simuler(self, demande, pilote, lenteur=0.0):
        """Mission jouée dans le fil du test avec une HORLOGE SIMULÉE : aucune attente réelle, aucun délai calibré ; ``lenteur`` (secondes
        simulées par lecture de l'horloge) joue une machine chargée. Le résultat ne dépend ni de la charge ni de l'ordre des fils."""
        m, s = self.mission(demande, pilote)
        s.manager.session = s
        horloge = {'t': 1000.0}

        def lire_horloge():
            horloge['t'] += lenteur
            return horloge['t']

        def dormir(duree):
            horloge['t'] += duree
        m.horloge, m.dormir = lire_horloge, dormir
        m.executer()                       # synchrone : rend la main quand la mission est finie
        return m, s

    def test_O10_longue_redaction_attendue_tant_qu_ordalie_travaille(self):
        self.regler(inactivite=0.05, delai_max=60)                                             # le délai d'inactivité ne coupe jamais un travail visible
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Génère un courrier de mise en demeure en Word', 'DOS-001', 'redaction', pseudonymiser=False)
        self.autorise(d['id'])
        m, s = self.simuler(d['id'], FauxPilote(travail=60), lenteur=0.01)
        row = self.ligne(d['id'])
        self.assertEqual(row['etat'], 'pret', (s.error, s.steps[-3:]))
        self.assertEqual(json.loads(row['suivi'])['etapes'], 60)
        self.assertEqual(len(json.loads(row['documents'])), 1)

    def test_O10_delai_global_pendant_le_travail_jamais_partielle_seance_liberee(self):
        self.regler(delai_max=0.4)
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', pseudonymiser=False, fil='fil-10', message=1)
        self.autorise(d['id'])
        m, s = self.simuler(d['id'], FauxPilote(bloque=True))
        row = self.ligne(d['id'])
        self.assertEqual((row['etat'], row['motif'], row['conversation'], row['note']), ('a_reprendre', 'ordalie_travaille_encore', 'c-1', 0))
        self.assertIn(s.state, nv.FINALS)                                                      # séance libérée
        self.assertIsNone(s.pending)
        self.assertTrue(od.lire(self.d, AVOCATE, 'avocat', d['id'])['recuperable'])
        # rien ne bouge et aucun signe de travail : réponse partielle après le délai d'inactivité (horloge fine comme sous Linux)
        self.regler(inactivite=0.2)
        d2 = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', pseudonymiser=False)
        self.autorise(d2['id'])
        m2, s2 = self.simuler(d2['id'], FauxPilote(muet=True), lenteur=1e-9)
        self.assertEqual(self.ligne(d2['id'])['etat'], 'partielle')

    def test_O10_machine_lente_jamais_en_cours_apres_le_delai_global(self):
        """Chaque lecture de l'horloge « coûte » 50 s : le délai global (60 s) est franchi dès les premiers tours ; la demande finit dans
        un état final, jamais « en_cours », et la séance est libérée."""
        self.regler(delai_max=60, inactivite=180)
        for pilote, attendu in ((FauxPilote(bloque=True), 'a_reprendre'), (FauxPilote(muet=True), 'partielle'), (FauxPilote(travail=500), 'a_reprendre')):
            d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', pseudonymiser=False)
            self.autorise(d['id'])
            m, s = self.simuler(d['id'], pilote, lenteur=50)
            self.assertEqual(self.ligne(d['id'])['etat'], attendu)
            self.assertIn(s.state, nv.FINALS)

    def test_O11_file_de_deux_demandes_puis_seance_liberee(self):
        r1 = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : délai de prescription ?', 'DOS-001', 'fil-1', 3)
        r2 = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : délai de forclusion ?', 'DOS-001', 'fil-1', 4)
        p1, p2 = FauxPilote(questions=[QUESTION]), FauxPilote()
        self.assertTrue(od.lancer_en_attente(self.f.c, pilote=p1))
        mgr = nv.manager(self.f.c)
        s1 = mgr.session
        self.attendre_question(s1)
        self.assertIsNone(od.lancer_en_attente(self.f.c, pilote=p2))                          # une à la fois : la seconde attend son tour
        v2 = od.lire(self.d, AVOCATE, 'avocat', r2['demande'])
        self.assertEqual((v2['etat'], v2['rang']), ('a_lancer', 1))
        d3 = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de recours ?')                     # confirmation : « Autoriser » pendant une mission
        out = od.autoriser(self.d, AVOCATE, 'avocat', d3['id'], 'autoriser', pilote=FauxPilote())
        self.assertEqual((out['etat'], out['rang']), ('a_lancer', 2))                          # en file, pas de refus « une demande à la fois »
        mgr.decide(s1.id, 'option', '1')
        mgr.thread.join(30)
        self.assertEqual(self.ligne(r1['demande'])['etat'], 'pret')
        self.assertTrue(od.lancer_en_attente(self.f.c, pilote=p2))                            # séance libérée : la suivante part
        mgr.thread.join(30)
        self.assertEqual(self.ligne(r2['demande'])['etat'], 'pret')

    def test_O11_question_sans_reponse_main_rendue_proprement(self):
        self.regler(attente=0.3)
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', pseudonymiser=False)
        self.autorise(d['id'])
        m, s = self.simuler(d['id'], FauxPilote(questions=[QUESTION]), lenteur=0.05)
        row = self.ligne(d['id'])
        self.assertEqual((row['etat'], row['motif'], row['conversation']), ('a_reprendre', 'question_sans_reponse', 'c-1'))
        self.assertEqual((s.state, s.pending), ('limite_atteinte', None))
        self.assertIn('Que souhaitez-vous obtenir ?', json.loads(row['suivi'])['relayees'])

    def test_O12_recuperer_la_derniere_reponse_apres_une_intervention_manuelle(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Rédige une note sur la prescription', 'DOS-001', pseudonymiser=False, fil='fil-12', message=1)
        relayees = ['Que souhaitez-vous obtenir ?', 'Rédiger une note Word', 'Reformuler la phrase']
        self.d.db.execute("UPDATE ordalie56113_demandes SET etat='a_reprendre', motif='question_sans_reponse', conversation='c-7', suivi=? WHERE id=?",
                          (json.dumps({'phase': 'fin', 'relayees': relayees}), d['id']))
        self.d.db.commit()
        with self.assertRaisesRegex(Stop, 'demande_absente'):
            od.recuperer(self.d, {}, ASSISTANT, 'assistant', d['id'], pilote=FauxPilote())
        pilote = FauxPilote(documents=2)
        pilote.rappels = ['Que souhaitez-vous obtenir ?', 'Rédiger une note Word']            # réponse donnée dans Ordalie par l'avocat
        out = od.recuperer(self.d, {}, AVOCATE, 'avocat', d['id'], pilote=pilote)
        self.assertEqual(out['etat'], 'en_cours')
        nv.manager(self.f.c).thread.join(30)
        row = self.ligne(d['id'])
        self.assertEqual(row['etat'], 'pret')
        self.assertEqual(pilote.gestes[0], ('ouvrir', od._avec(od.base_url(), view='agent', id='c-7')))   # conversation gardée rouverte
        self.assertNotIn(('clic', 'Envoyer'), pilote.gestes)                                  # rien n'est envoyé
        self.assertEqual(len(json.loads(row['documents'])), 2)
        self.assertNotIn('Rédiger une note Word', row['reponse'])
        self.assertEqual(nv.manager(self.f.c).session.state, 'termine')
        with self.assertRaisesRegex(Stop, 'demande_en_cours'):
            self.d.db.execute("UPDATE ordalie56113_demandes SET etat='en_cours' WHERE id=?", (d['id'],))
            self.d.db.commit()
            od.recuperer(self.d, {}, AVOCATE, 'avocat', d['id'], pilote=FauxPilote())
        sans = od.preparer(self.d, AVOCATE, 'avocat', 'Autre ?')
        self.d.db.execute("UPDATE ordalie56113_demandes SET etat='echec' WHERE id=?", (sans['id'],))
        self.d.db.commit()
        with self.assertRaisesRegex(Stop, 'conversation_inconnue'):
            od.recuperer(self.d, {}, AVOCATE, 'avocat', sans['id'], pilote=FauxPilote())

    def test_O13_formule_retiree_et_continuation_dans_la_meme_conversation(self):
        cas = {'Demande à Ordalie de rédiger une note sur la prescription': 'Rédige une note sur la prescription',
               'demande à Ordalie de générer un tableau des délais': 'Génère un tableau des délais',
               'Passe par Ordalie pour trouver la jurisprudence sur la rupture brutale': 'Trouve la jurisprudence sur la rupture brutale',
               'Compare avec Ordalie : délai de prescription ?': 'Délai de prescription ?',
               'Demande à Ordalie de faire une chronologie': 'Fais une chronologie'}
        for texte, attendu in cas.items():
            self.assertEqual(od.detecter(texte)[1], attendu, texte)
        self.assertEqual(od.detecter('Compare avec Ordalie : délai de prescription ?')[0], 'comparaison')
        premiere = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie de rédiger une note sur la prescription', 'DOS-001', 'fil-13', 1)
        self.d.db.execute("UPDATE ordalie56113_demandes SET etat='pret', conversation='c-1' WHERE id=?", (premiere['demande'],))
        self.d.db.commit()
        # 2nd essai réel : formulation SANS renvoi à l'échange, même discussion : la conversation continue
        suite = od.depuis_l_agent(self.d, AVOCATE, '', 'demande à Ordalie de rédiger une note Word d’une page sur ce délai', 'DOS-001', 'fil-13', 2)
        row = self.ligne(suite['demande'])
        self.assertEqual((row['suite'], row['question']), ('c-1', 'Rédige une note Word d’une page sur ce délai'))
        sans_dossier = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : et en matière commerciale ?', '', 'fil-13', 4)
        self.assertEqual(self.ligne(sans_dossier['demande'])['suite'], 'c-1')                 # même fil, même sans dossier
        self.assertTrue(suite['suite'])
        neuve = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie dans une nouvelle conversation de compléter la note', 'DOS-001', 'fil-13', 3)
        row3 = self.ligne(neuve['demande'])
        self.assertEqual(row3['suite'], '')
        self.assertNotIn('nouvelle conversation', row3['question'].lower())
        self.assertFalse(self.ligne(neuve['demande'])['suite'] or not self.ligne(neuve['demande'])['nouvelle'])
        autre = od.depuis_l_agent(self.d, ASSISTANT, '', 'Demande à Ordalie de compléter la note', 'DOS-001', 'fil-13', 1)
        self.assertEqual(self.ligne(autre['demande'])['suite'], '')                          # jamais la conversation d'une autre personne
        dossier = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : prescription biennale ?', 'DOS-001', 'fil-14', 1)
        self.assertEqual(self.ligne(dossier['demande'])['suite'], 'c-1')                      # autre discussion, même dossier, moins de 2 h
        self.d.db.execute("UPDATE ordalie56113_demandes SET modifie='2026-01-01T00:00:00+00:00' WHERE conversation='c-1'")
        self.d.db.commit()
        vieux = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : prescription triennale ?', 'DOS-001', 'fil-15', 1)
        self.assertEqual(self.ligne(vieux['demande'])['suite'], '')                           # plus de 2 h : nouvelle conversation
        # la mission continue dans CETTE conversation : ni accueil ni projet, zone de question de la conversation
        self.d.db.execute("UPDATE ordalie56113_demandes SET etat='refusee' WHERE id IN (?,?,?,?,?)",
                          (neuve['demande'], autre['demande'], sans_dossier['demande'], dossier['demande'], vieux['demande']))
        self.d.db.commit()
        self.autorise(suite['demande'])
        pilote = FauxPilote()
        m, s, t = self.lancer(suite['demande'], pilote)
        t.join(30)
        self.assertEqual(pilote.gestes[0], ('ouvrir', od._avec(od.base_url(), view='agent', id='c-1')))
        self.assertNotIn(('clic', 'Nouveau projet'), pilote.gestes)
        self.assertIn(('clic', 'Envoyer'), pilote.gestes)
        row = self.ligne(suite['demande'])
        self.assertEqual((row['etat'], row['conversation'], json.loads(row['trace'])['suite']), ('pret', 'c-1', True))

    def test_O14_etats_des_seances_en_mots_et_mis_a_jour_a_la_fin(self):
        from agent import web5673
        self.assertEqual(web5673.etat_lisible('termine'), 'terminé')
        self.assertEqual(web5673.etat_lisible('en_cours', vivante=True), 'en cours')
        self.assertEqual(web5673.etat_lisible('en_cours'), 'interrompu (séance non terminée)')   # jamais l'état brut « en_cours »
        self.assertEqual(web5673.etat_lisible('limite_atteinte'), 'limite atteinte — à reprendre')
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de prescription ?', pseudonymiser=False)
        self.autorise(d['id'])
        m, s, t = self.lancer(d['id'], FauxPilote())
        t.join(30)
        etats = {h['id']: h['etat'] for h in nv.history(Desk(self.f.c), 10)}
        self.assertEqual(etats[s.id], 'termine')

    def test_O15_reconnexion_au_navigateur_encore_ouvert_et_fermeture_propre(self):
        from agent import cdp5673
        mgr = nv.Manager(self.f.c)
        profil = mgr.profil()
        profil.mkdir(parents=True, exist_ok=True)
        (profil / 'lockfile').write_text('x')                                                   # navigateur piloté encore ouvert (même profil)
        with patch.object(cdp5673.Browser, 'reconnecter', lambda self, timeout=5: True), \
                patch.object(cdp5673.Browser, 'start', side_effect=AssertionError('jamais un second lancement sur un profil occupé')):
            b = mgr._browser()
        self.assertEqual(b.profile, profil)

        class Lien:
            closed, envois = False, []

            def send(self, methode, params=None, session=None, timeout=30):
                Lien.envois.append(methode)
                (profil / 'lockfile').unlink()                                                  # le navigateur se ferme et libère son profil
                return {}

            def close(self):
                Lien.closed = True

        class Processus:
            arrete = False

            def poll(self):
                return None

            def terminate(self):
                Processus.arrete = True
        b.cdp, b.process = Lien(), Processus()
        self.assertTrue(b.alive())
        b.stop()
        self.assertEqual(Lien.envois, ['Browser.close'])                                        # fermeture par DevTools : cookies et profil écrits
        self.assertFalse(Processus.arrete)                                                      # jamais tué s'il s'est fermé proprement
        lanceur = cdp5673.Browser(profil)
        lanceur.cdp = Lien()
        lanceur.cdp.closed = False
        lanceur.process = type('Sorti', (), {'poll': lambda self: 0})()                        # msedge.exe sorti aussitôt (Windows) : la connexion compte
        self.assertTrue(lanceur.alive())



# ---------------------------------------------------------------------------------------------------- O16 2nd essai réel : fichiers
class Fichiers(Base):
    def setUp(self):
        super().setUp()
        nv._MANAGER = None
        self.addCleanup(setattr, nv, '_MANAGER', None)

    def executer(self, demande, pilote):
        m, s = self.mission(demande, pilote)
        s.manager.session = s
        m.horloge, m.dormir = (lambda c=[0.0]: c.__setitem__(0, c[0] + 0.01) or c[0]), (lambda d: None)
        m.executer()
        return m, s

    def test_O16_sans_dossier_fichiers_dans_telechargements_axiorhub_ordalie(self):
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Génère un courrier de mise en demeure en Word', '', 'redaction', pseudonymiser=False)
        self.autorise(d['id'])
        m, s = self.executer(d['id'], FauxPilote(documents=2))
        visible = self.telechargements / 'AxiorHub' / 'Ordalie'
        self.assertEqual(sorted(x.name for x in visible.iterdir()), ['Courrier de mise en demeure.docx', 'Note de synthèse.docx'])
        self.assertFalse((Path(self.f.c['state_dir']) / 'navigateur5673' / 'recuperes').exists())   # jamais l'état interne
        v = od.lire(self.d, AVOCATE, 'avocat', d['id'])
        self.assertEqual([(x['nom'], x['dossier_affiche'], x['ouvrable']) for x in v['documents']],
                         [('Courrier de mise en demeure.docx', str(visible), True), ('Note de synthèse.docx', str(visible), True)])
        ouverts = []
        with patch.object(od, 'OUVRIR', lambda chemin, mode: ouverts.append((chemin.name, mode))), patch.object(nv, 'available', lambda auth=None: True):
            od.ouvrir_document(self.d, {}, AVOCATE, 'avocat', {'id': d['id'], 'n': 1, 'mode': 'ouvrir'})
            od.ouvrir_document(self.d, {}, AVOCATE, 'avocat', {'id': d['id'], 'n': 0, 'mode': 'dossier'})
            with self.assertRaisesRegex(Stop, 'demande_absente'):
                od.ouvrir_document(self.d, {}, ASSISTANT, 'assistant', {'id': d['id'], 'n': 0, 'mode': 'ouvrir'})
            with self.assertRaisesRegex(Stop, 'introuvable'):
                od.ouvrir_document(self.d, {}, AVOCATE, 'avocat', {'id': d['id'], 'n': 9, 'mode': 'ouvrir'})
        self.assertEqual(ouverts, [('Note de synthèse.docx', 'ouvrir'), ('Courrier de mise en demeure.docx', 'dossier')])
        with self.assertRaisesRegex(Stop, 'navigateur_reserve_au_poste'):                   # serveur du cabinet : jamais
            od.ouvrir_document(self.d, {}, AVOCATE, 'avocat', {'id': d['id'], 'n': 0, 'mode': 'ouvrir'})
        # avec un dossier : « Pièces récupérées/Ordalie », lien de téléchargement et lien vers l'emplacement
        d2 = od.preparer(self.d, AVOCATE, 'avocat', 'Génère un courrier de mise en demeure en Word', 'DOS-001', 'redaction', pseudonymiser=False)
        self.autorise(d2['id'])
        self.executer(d2['id'], FauxPilote())
        doc = od.lire(self.d, AVOCATE, 'avocat', d2['id'])['documents'][0]
        self.assertEqual(doc['dossier_affiche'], '/Dossiers/DEMO/Pièces récupérées/Ordalie')
        self.assertTrue(doc['lien_ouvrir'].startswith('/dossier/fichier?') and 'dl=1' in doc['lien_ouvrir'])
        self.assertTrue(doc['lien_dossier'].startswith(('https://', '/dossier?')))

    def test_O16_telechargement_non_prevu_renomme_doublon_par_empreinte(self):
        import io
        import zipfile
        tableur = io.BytesIO()
        with zipfile.ZipFile(tableur, 'w') as z:
            z.writestr('xl/workbook.xml', '<workbook/>')
        d = od.preparer(self.d, AVOCATE, 'avocat', 'Génère un courrier de mise en demeure en Word', '', 'redaction', pseudonymiser=False)
        self.autorise(d['id'])
        pilote = FauxPilote()
        pilote.non_prevus = [('Courrier de mise en demeure.docx', DOCX),                              # second clic : même contenu
                             ('01a892b4-2580-4640-8d1e-2d11625a07ff', tableur.getvalue()),              # clic de l'avocat, sans nom proposé
                             ('', b'%PDF-1.4 fictif')]
        m, s = self.executer(d['id'], pilote)
        visible = self.telechargements / 'AxiorHub' / 'Ordalie'
        noms = sorted(x.name for x in visible.iterdir())
        self.assertEqual(len(noms), 3, noms)                                                  # le doublon n'est pas rangé deux fois
        self.assertIn('Courrier de mise en demeure.docx', noms)
        self.assertTrue(any(n.endswith('.xlsx') for n in noms) and any(n.endswith('.pdf') for n in noms), noms)
        self.assertFalse([n for n in noms if re.search(r'[0-9a-f]{8}-[0-9a-f]{4}', n)])      # aucun nom GUID
        self.assertEqual(len(json.loads(self.ligne(d['id'])['documents'])), 3)
        # même contenu déjà présent dans le dossier visible (mission précédente) : pas de copie de plus
        row = self.ligne(d['id'])
        again = od.ranger_fichier(Desk(self.f.c), row, 'Autre nom.docx', DOCX, AVOCATE)
        self.assertTrue(again['doublon'] and again['nom'] == 'Courrier de mise en demeure.docx')
        self.assertEqual(len(list(visible.iterdir())), 3)

    def test_O16_pilote_reel_renomme_les_guid_et_n_en_laisse_aucun(self):
        import time as _t
        from types import SimpleNamespace
        dossier = Path(tempfile.mkdtemp(prefix='axh-dl-'))
        self.addCleanup(__import__('shutil').rmtree, dossier, True)
        g1, g2, g3, g4 = ('11111111-2222-4333-8444-555555555555', '01a892b4-2580-4640-8d1e-2d11625a07ff',
                          '99999999-2222-4333-8444-555555555555', 'aaaaaaaa-2222-4333-8444-555555555555')
        (dossier / g1).write_bytes(DOCX)                                    # téléchargement prévu, nom proposé connu
        (dossier / g2).write_bytes(b'%PDF-1.4 fichier orphelin')            # orphelin d'une séance précédente, aucun événement
        os.utime(dossier / g2, (_t.time() - 3600, _t.time() - 3600))
        (dossier / g3).write_bytes(b'partiel')                              # annulé
        (dossier / g4).write_bytes(b'en cours')                             # encore en cours : laissé
        evenements = [{'method': 'Browser.downloadWillBegin', 'params': {'guid': g1, 'suggestedFilename': 'Note de synthèse.docx'}},
                      {'method': 'Browser.downloadProgress', 'params': {'guid': g1, 'state': 'completed'}},
                      {'method': 'Browser.downloadProgress', 'params': {'guid': g3, 'state': 'canceled'}},
                      {'method': 'Browser.downloadWillBegin', 'params': {'guid': g4, 'suggestedFilename': 'Lent.docx'}}]
        cdp = SimpleNamespace(drain=lambda: [evenements.pop(0) for _ in range(len(evenements))], closed=False)
        p = od.PiloteNavigateur(None, SimpleNamespace(cdp=cdp, downloads=dossier, alive=lambda: True))
        restes = p.restants()
        self.assertEqual(sorted(n for n, _ in restes)[1], 'Note de synthèse.docx')
        self.assertTrue(sorted(n for n, _ in restes)[0].endswith('.pdf'))
        self.assertEqual(sorted(x.name for x in dossier.iterdir()), [g4])                     # seul le téléchargement en cours reste

    def test_O16_redaction_demandee_a_ordalie_suit_le_chemin_d_ordalie(self):
        from agent import missions567
        m = missions567.create(self.d, {'instruction': 'Demande à Ordalie de rédiger une note Word d’une page sur ce délai', 'matter': 'DOS-001',
                                        'request_key': 'req56113-or' + 'o' * 18})
        self.assertEqual(m['kind'], 'question')                                               # jamais la rédaction locale : la demande part vers Ordalie
        self.d.setting(od.REGLAGES_CLE, {**od.DEFAUTS, 'actif': False})
        m2 = missions567.create(self.d, {'instruction': 'Rédige une note Word d’une page sur ce délai', 'matter': 'DOS-001', 'request_key': 'req56113-lo' + 'l' * 18})
        self.assertEqual(m2['kind'], 'document')                                              # sans Ordalie : inchangé

    def test_O16_conversation_disparue_nouvelle_conversation(self):
        premiere = od.preparer(self.d, AVOCATE, 'avocat', 'Délai ?', pseudonymiser=False, fil='fil-16', message=1)
        self.d.db.execute("UPDATE ordalie56113_demandes SET etat='pret', conversation='c-9' WHERE id=?", (premiere['id'],))
        self.d.db.commit()
        r = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie de rédiger une note sur ce délai', '', 'fil-16', 2)
        self.assertEqual(self.ligne(r['demande'])['suite'], 'c-9')
        self.autorise(r['demande'])
        pilote = FauxPilote()
        pilote.absente = True
        self.executer(r['demande'], pilote)
        row = self.ligne(r['demande'])
        self.assertEqual(row['etat'], 'pret')
        self.assertEqual(pilote.gestes[1][0], 'ouvrir')                                        # rouverte, vide : accueil, nouvelle conversation
        self.assertFalse(json.loads(row['trace'])['suite'])



# ---------------------------------------------------------------------------------------------------- O17 mission « réponses aux courriels »
PHRASE = 'vérifie mes mails et rédige une réponse aux mails de mes clients d’aujourd’hui en utilisant Ordalie'


class BoiteBrouillons:
    """Messagerie simulée du dépôt (chemin commun ``intelligence.deposit_draft``) : brouillons gardés, jamais d'envoi."""
    def __init__(self, echec=False):
        self.appended, self.echec = [], echec

    def preflight(self, *a, **k):
        return ''

    def find_own_draft(self, mid):
        return any(d['Message-ID'] == mid for d in self.appended)

    def append_draft(self, m):
        if self.echec:
            raise Stop('append_imap_incertain')
        self.appended.append(m)

    def verify_draft(self, d):
        return {'folder': 'Drafts', 'uid': str(len(self.appended)), 'uidvalidity': '7'}

    def close(self):
        pass


class Courriels(Base):
    def setUp(self):
        super().setUp()
        nv._MANAGER = None
        self.addCleanup(setattr, nv, '_MANAGER', None)
        from agent import ordalie_courriels56113 as oc
        self.oc = oc
        matieres = json.loads(Path(self.f.matter_file).read_text(encoding='utf-8'))
        for m in matieres:
            if m['id'] == 'DOS-001':
                m['correspondents'] = [{'email': 'client@example.test', 'role': 'client'}, {'email': 'double@example.test', 'role': 'client'}]
            if m['id'] == 'DOS-002':
                m['correspondents'] = [{'email': 'martin@example.test', 'role': 'client'}]
        matieres.append({'id': 'DOS-003', 'client_name': 'ROBERT', 'path': '/Dossiers/ROBERT', 'references': ['DOS-003'], 'aliases': [],
                         'correspondents': [{'email': 'double@example.test', 'role': 'client'}]})
        private_json(self.f.matter_file, matieres)
        mb.set_reserve(self.f.c['state_dir'], 'DOS-002', [AVOCATE])
        from datetime import datetime, timedelta, timezone
        maintenant = datetime.now(timezone.utc)
        # 5.6.124 : juste après minuit (Paris), « il y a 30 min » tombait la veille et sortait des courriels du jour : écarts réduits à la journée
        from zoneinfo import ZoneInfo
        paris = maintenant.astimezone(ZoneInfo('Europe/Paris'))
        _f = max(0.01, min(1.0, ((paris - paris.replace(hour=0, minute=0, second=0, microsecond=0)).total_seconds() / 60 - 0.5) / 50))
        _m = lambda n: timedelta(minutes=n * _f)   # noqa: E731
        self.mails = {}
        lignes = (('k1', 'needs_action', 'DOS-001', 'Où en est mon dossier ?', 'Client DEMO <client@example.test>', maintenant - _m(30)),
                  ('k2', 'needs_action', 'DOS-002', 'Question sur la facture', 'MARTIN <martin@example.test>', maintenant - _m(40)),
                  ('k3', 'needs_action', '', 'Offre commerciale', 'Inconnu <promo@example.test>', maintenant - _m(50)),
                  ('k4', 'needs_action', 'DOS-001', 'Message d’avant-hier', 'Client DEMO <client@example.test>', maintenant - timedelta(days=2)),
                  ('k5', 'draft_ready', 'DOS-001', 'Déjà répondu', 'Client DEMO <client@example.test>', maintenant - _m(20)),
                  ('k6', 'needs_action', '', 'Question commune', 'Double <double@example.test>', maintenant - _m(10)),
                  ('k7', 'needs_action', 'DOS-001', 'Rendez-vous', 'Client DEMO <client@example.test>', maintenant - _m(5)))
        for key, etat, dossier, objet, exp, quand in lignes:
            k = key * 32
            self.d.db.execute('INSERT OR REPLACE INTO work_items(mail_key,state,source_status,source_reason,matter,subject,sender,received,updated,resolved) '
                              "VALUES(?,?,'observed','',?,?,?,?,?,NULL)", (k, etat, dossier, objet, exp, quand.isoformat(), quand.isoformat()))
            self.mails[k] = fixtures.mail(uid=key[1:], subject=objet, sender=re.search(r'<([^>]+)>', exp).group(1))
        self.d.db.commit()
        self.boite = BoiteBrouillons()
        self.illisibles = set()

        def lire_source(desk, key, box=None, full=True):
            if key in self.illisibles:
                raise Stop('message_imap_disparu')
            return {'matter': '', 'source_mailbox': 'INBOX'}, self.mails[key]
        import smtplib
        from agent import intelligence
        for objet_, nom, valeur in ((intelligence, 'fetch_source', lire_source), (intelligence, 'Mailbox', lambda *a, **k: self.boite)):
            q = patch.object(objet_, nom, valeur)
            q.start()
            self.addCleanup(q.stop)
        q = patch('agent.fiabilite135.lire_manquantes', return_value=[ARTICLE_LU])
        q.start()
        self.addCleanup(q.stop)
        for nom in ('SMTP', 'SMTP_SSL'):                                                       # jamais d'envoi
            q = patch.object(smtplib, nom, side_effect=AssertionError('envoi SMTP interdit'))
            q.start()
            self.addCleanup(q.stop)

    def jouer(self, pilote):
        """La demande en file part dans le navigateur supervisé (pilote simulé), puis le worker prend la suite."""
        seance = od.lancer_en_attente(self.f.c, pilote=pilote)
        self.assertTrue(seance)
        mgr = nv.manager(self.f.c)
        return mgr

    def suite(self, demande):
        travail = Desk(self.f.c).db.execute("SELECT args FROM jobs WHERE kind=? ORDER BY id DESC LIMIT 1", (self.oc.JOB_SUITE,)).fetchone()
        self.assertEqual(json.loads(travail[0])['demande'], demande)                          # le poste a signalé la fin au worker
        return self.oc.apres_demande(Desk(self.f.c), demande, box=self.boite)

    def test_O17_phrase_jamais_transmise_telle_quelle_selection_par_axiorhub(self):
        r = od.depuis_l_agent(self.d, AVOCATE, '', PHRASE, '', 'fil-17', 1)
        self.assertTrue(r['courriels'])
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM ordalie56113_demandes').fetchone()[0], 0)   # rien n'est parti
        with self.assertRaisesRegex(Stop, 'consigne_messagerie_refusee'):
            od.preparer(self.d, AVOCATE, 'avocat', PHRASE)
        with self.assertRaisesRegex(Stop, 'consigne_messagerie_refusee'):
            od.preparer(self.d, AVOCATE, 'avocat', 'Consulte mes courriels Outlook et résume-les')
        self.assertIsNone(od.depuis_l_agent(self.d, AVOCATE, '', 'Quel délai pour répondre à un courriel ?', '', 'fil-17', 2))
        v = self.oc.vue(self.d, r['courriels'], AVOCATE)
        retenus = [(i['objet'], i['dossier']) for i in v['items'] if i['etat'] == 'a_traiter']
        exclus = {i['objet']: i['motif'] for i in v['items'] if i['etat'] == 'exclu'}
        self.assertEqual(retenus, [('Où en est mon dossier ?', 'DOS-001'), ('Rendez-vous', 'DOS-001')])
        self.assertEqual(exclus, {'Question sur la facture': 'dossier_reserve', 'Déjà répondu': 'deja_traite', 'Question commune': 'sans_dossier'})
        self.assertNotIn('Offre commerciale', str(v))                                         # expéditeur inconnu des dossiers : pas un client
        self.assertTrue(all('@' not in i['expediteur'] for i in v['items']))                   # expéditeur pseudonymisé à l'affichage
        with self.assertRaisesRegex(Stop, 'demande_absente'):
            self.oc.vue(self.d, r['courriels'], ASSISTANT, 'assistant')
        hier = self.oc.creer(self.d, AVOCATE, 'avocat', 'Réponds aux mails d’hier de mes clients avec Ordalie')
        self.assertEqual(hier['periode'], 'hier')

    def test_O17_un_envoi_par_courriel_pseudonymise_brouillons_deposes_question_au_milieu(self):
        r = od.depuis_l_agent(self.d, AVOCATE, '', PHRASE, '', 'fil-17', 1)
        mission = r['courriels']
        self.oc.lancer(self.d, AVOCATE, 'avocat', mission)
        self.oc.avancer(Desk(self.f.c), mission, box=self.boite)
        lignes = self.d.db.execute('SELECT * FROM ordalie56113_demandes ORDER BY id').fetchall()
        self.assertEqual(len(lignes), 1)                                                      # un courriel à la fois
        envoye = lignes[0]['envoye']
        self.assertTrue(envoye.startswith('Rédige une réponse au courriel suivant de mon client, pour le dossier '))
        self.assertNotIn('DOS-001', envoye)                                                   # la référence aussi est pseudonymisée
        self.assertNotIn('vérifie mes mails', envoye)
        self.assertNotIn('DEMO', envoye)                                                      # pseudonymisé (outil commun)
        self.assertIn('pouvez-vous me donner un point', envoye)                               # le texte du courriel
        self.assertFalse(self.oc.consigne_interdite(envoye))
        # premier courriel : réponse d'Ordalie, ré-identifiée, déposée en brouillon EN RÉPONSE au courriel
        mgr = self.jouer(FauxPilote())
        mgr.thread.join(30)
        self.assertEqual(self.ligne(lignes[0]['id'])['etat'], 'pret')
        v = self.suite(lignes[0]['id'])
        self.assertEqual([i['etat'] for i in v['items'] if i['objet'] == 'Où en est mon dossier ?'], ['brouillon'])
        brouillon = self.boite.appended[0]
        self.assertEqual(brouillon['In-Reply-To'], self.mails['k1' * 32].mid)
        self.assertIn('Re: Où en est mon dossier ?', str(brouillon['Subject']))              # « Re: » (marque « À VÉRIFIER » du contrôle commun possible)
        self.assertIn('Client DEMO', brouillon.get_content())                                 # ré-identifié localement
        self.assertEqual(self.d.db.execute("SELECT state FROM work_items WHERE mail_key=?", ('k1' * 32,)).fetchone()[0], 'draft_ready')
        # second courriel : question d'Ordalie relayée au milieu de la série
        seconde = self.d.db.execute('SELECT id FROM ordalie56113_demandes ORDER BY id DESC LIMIT 1').fetchone()[0]
        self.assertNotEqual(seconde, lignes[0]['id'])
        mgr = self.jouer(FauxPilote(questions=[QUESTION]))
        s = mgr.session
        import time
        fin = time.monotonic() + 20
        while time.monotonic() < fin and not (s.pending and s.pending.get('kind') == 'ordalie_question'):
            time.sleep(0.02)
        etat = self.oc.vue(Desk(self.f.c), mission, AVOCATE)
        self.assertTrue([i for i in etat['items'] if i['question']])                         # récapitulatif : question en attente
        mgr.decide(s.id, 'option', '0')
        mgr.thread.join(30)
        v = self.suite(seconde)
        self.assertEqual((v['etat'], v['brouillons'], v['avancement']), ('terminee', 2, '2/2'))
        self.assertEqual(len(self.boite.appended), 2)
        recap = Desk(self.f.c).db.execute("SELECT content FROM assistant_messages WHERE thread_id='fil-17' ORDER BY id DESC LIMIT 1").fetchone()[0]
        self.assertIn('2 brouillon(s) prêt(s) sur 2', recap)
        self.assertIn('Rien n’a été envoyé', recap)

    def test_O17_arret_apres_le_courriel_en_cours_et_reprise_apres_erreur(self):
        r = od.depuis_l_agent(self.d, AVOCATE, '', PHRASE, '', 'fil-18', 1)
        mission = r['courriels']
        self.illisibles.add('k1' * 32)                                                        # premier courriel illisible : motif, puis le suivant
        self.oc.lancer(self.d, AVOCATE, 'avocat', mission)
        self.oc.avancer(Desk(self.f.c), mission, box=self.boite)
        v = self.oc.vue(self.d, mission, AVOCATE)
        self.assertEqual([(i['objet'], i['etat']) for i in v['items'] if i['etat'] in ('motif', 'envoye')],
                         [('Où en est mon dossier ?', 'motif'), ('Rendez-vous', 'envoye')])
        self.oc.arreter(self.d, AVOCATE, 'avocat', mission)                                  # rien d'autre après le courriel en cours
        self.boite.echec = True                                                               # dépôt incertain : motif, jamais d'envoi
        demande = self.d.db.execute('SELECT id FROM ordalie56113_demandes ORDER BY id DESC LIMIT 1').fetchone()[0]
        mgr = self.jouer(FauxPilote())
        mgr.thread.join(30)
        v = self.suite(demande)
        self.assertEqual(v['etat'], 'arretee')
        self.assertEqual([i['motif'] for i in v['items'] if i['objet'] == 'Rendez-vous'], ['append_imap_incertain'])
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM ordalie56113_demandes').fetchone()[0], 1)
        # la mission suivante reprend : le courriel n'a pas été marqué traité
        self.boite.echec = False
        self.illisibles.clear()
        r2 = self.oc.creer(self.d, AVOCATE, 'avocat', PHRASE)
        self.assertEqual(sorted(i['objet'] for i in r2['items'] if i['etat'] == 'a_traiter'), ['Où en est mon dossier ?', 'Rendez-vous'])

    def test_O17_depart_seul_decoche_et_style_du_cabinet_par_le_modele_local(self):
        v = self.oc.creer(self.d, AVOCATE, 'avocat', PHRASE)
        un = next(i for i in v['items'] if i['objet'] == 'Rendez-vous')
        v = self.oc.cocher(self.d, AVOCATE, 'avocat', v['id'], un['id'], False)
        self.assertEqual(next(i['etat'] for i in v['items'] if i['id'] == un['id']), 'decoche')
        self.assertEqual(self.oc.demarrer_echues(self.d), 0)                                  # pas avant le délai d'affichage
        self.d.db.execute("UPDATE ordalie56113_courriels SET depart='2000-01-01T00:00:00+00:00'")
        self.d.db.commit()
        self.assertEqual(self.oc.demarrer_echues(self.d), 1)
        self.assertEqual(self.oc.vue(self.d, v['id'], AVOCATE)['etat'], 'en_cours')
        with self.assertRaisesRegex(Stop, 'mission_deja_lancee'):
            self.oc.cocher(self.d, AVOCATE, 'avocat', v['id'], un['id'], True)
        appels = []

        class Local:
            def complete(self, messages, temperature=None, max_tokens=None, json_schema=None):
                appels.append(messages)
                return 'Chère Madame,\n\nSelon l’article 2224 du Code civil, l’action se prescrit par cinq ans.\n\nBien à vous,'
        with patch('agent.apprentissage5651.rules_for', return_value=[{'consigne': 'Commencer par « Chère Madame, »'}]):
            texte, ajuste = self.oc.ajuster_style(self.d, 'DOS-001', 'client@example.test', 'Bonjour, selon l’article 2224, cinq ans.', AVOCATE, Local())
        self.assertTrue(ajuste and texte.startswith('Chère Madame'))
        self.assertIn('DONNÉE', appels[0][0]['content'])
        with patch('agent.apprentissage5651.rules_for', return_value=[]), patch('agent.rules480.prepare', return_value={}):
            self.assertEqual(self.oc.ajuster_style(self.d, 'DOS-001', 'client@example.test', 'Texte', AVOCATE, Local()), ('Texte', False))   # sans règle : inchangé



# ---------------------------------------------------------------------------------------------------- O18 la file part d'elle-même (service)
def _service(test, cfg):
    """Fil du SERVICE du poste, démarré comme ``web.serve`` le fait (fichier d'authentification « poste ») ; pilote simulé ; aucune page,
    aucun appel de ``lancer_en_attente`` par l'essai."""
    auth = Path(tempfile.mkdtemp(prefix='axh-auth-')) / 'ui-auth.json'
    private_json(auth, {'poste': True, 'username': 'admin'})
    q = patch.object(od, 'FABRIQUE_PILOTE', FauxPilote)
    q.start()
    test.addCleanup(q.stop)
    q = patch('agent.common.load_config', lambda path: cfg)
    q.start()
    test.addCleanup(q.stop)
    test.addCleanup(od.arreter_lanceur)
    fil = od.demarrer_lanceur(str(auth.with_name('config.json')), str(auth), intervalle=0.05)
    test.assertIsNotNone(fil, 'le fil du service n’a pas démarré')
    return fil


def _jusqu_a(test, condition, quoi, delai=60):
    import time
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if condition():
            return
        time.sleep(0.05)
    test.fail('jamais atteint : ' + quoi)


class Service(Base):
    def setUp(self):
        super().setUp()
        nv._MANAGER = None
        self.addCleanup(setattr, nv, '_MANAGER', None)

    def etats(self):
        return {r['id']: r['etat'] for r in Desk(self.f.c).db.execute('SELECT id, etat FROM ordalie56113_demandes')}

    def test_O18_file_consommee_par_le_service_seul_et_reprise_apres_redemarrage(self):
        with patch.object(od, 'lancer_en_attente', wraps=od.lancer_en_attente) as espion:
            r1 = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : délai de prescription ?', 'DOS-001', 'fil-18', 1)
            r2 = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : délai de forclusion ?', 'DOS-001', 'fil-18', 2)
            # redémarrage de l'application : une demande déjà PARTIE (trace) et une demande pas encore partie, restées « en_cours »
            parti = od.preparer(self.d, AVOCATE, 'avocat', 'Délai de recours ?', pseudonymiser=False)
            pas_parti = od.preparer(self.d, AVOCATE, 'avocat', 'Délai d’appel ?', pseudonymiser=False)
            self.d.db.execute("UPDATE ordalie56113_demandes SET etat='en_cours', conversation='c-5', trace=? WHERE id=?",
                              (json.dumps({'texte': 'Délai de recours ?', 'heure': '2026-11-29T08:00:00+00:00'}), parti['id']))
            self.d.db.execute("UPDATE ordalie56113_demandes SET etat='en_cours' WHERE id=?", (pas_parti['id'],))
            self.d.db.commit()
            _service(self, self.f.c)
            _jusqu_a(self, lambda: [self.etats()[x] for x in (r1['demande'], r2['demande'], pas_parti['id'])] == ['pret'] * 3,
                     'demandes en file consommées par le service : %s' % self.etats())
            self.assertEqual(self.etats()[parti['id']], 'a_reprendre')                       # déjà partie : jamais renvoyée
            appels = espion.call_count
        self.assertGreaterEqual(appels, 3)
        self.assertTrue(all(c.args[0] is self.f.c for c in espion.call_args_list))          # seul le fil du service a consommé la file
        # une demande arrivée pendant une séance part d'elle-même à la fin de la séance
        r3 = od.depuis_l_agent(self.d, AVOCATE, '', 'Demande à Ordalie : prescription biennale ?', 'DOS-001', 'fil-18', 3)
        _jusqu_a(self, lambda: self.etats()[r3['demande']] == 'pret', 'demande arrivée après coup')
        src = (ROOT / 'agent' / 'ordalie56113.py').read_text(encoding='utf-8') + (ROOT / 'agent' / 'web5673.py').read_text(encoding='utf-8')
        self.assertEqual(src.count('lancer_en_attente(desk.c)'), 0)                         # aucune route (GET) ne consomme la file
        web = (ROOT / 'agent' / 'web.py').read_text(encoding='utf-8')
        self.assertIn('demarrer_lanceur(config_path, auth_path)', web)                      # démarré par le service lui-même


class ServiceCourriels(Courriels):
    # seulement l'essai ci-dessous (les essais de ``Courriels`` ne sont pas rejoués)
    test_O17_phrase_jamais_transmise_telle_quelle_selection_par_axiorhub = None
    test_O17_un_envoi_par_courriel_pseudonymise_brouillons_deposes_question_au_milieu = None
    test_O17_arret_apres_le_courriel_en_cours_et_reprise_apres_erreur = None
    test_O17_depart_seul_decoche_et_style_du_cabinet_par_le_modele_local = None

    def test_O18_mission_courriels_sans_page_ni_banc(self):
        """Mission « courriels » : départ seul (fil du service), travaux pris par un worker (comme le processus worker du poste),
        demandes lancées par le fil, brouillons déposés, jusqu'à la fin — sans page ouverte ni appel de l'essai à la file."""
        import threading
        v = self.oc.creer(self.d, AVOCATE, 'avocat', PHRASE)
        self.d.db.execute("UPDATE ordalie56113_courriels SET depart='2000-01-01T00:00:00+00:00' WHERE id=?", (v['id'],))
        self.d.db.commit()
        arret = threading.Event()

        def worker():                                         # processus « worker » du poste : prend la file des travaux
            d = Desk(self.f.c)
            d.worker_id = 'essai'
            try:
                while not arret.is_set():
                    if not d.work_once():
                        arret.wait(0.05)
            finally:
                d.db.close()
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        self.addCleanup(lambda: (arret.set(), t.join(10)))
        _service(self, self.f.c)
        _jusqu_a(self, lambda: self.oc.vue(Desk(self.f.c), v['id'])['etat'] == 'terminee', 'mission courriels terminée', 90)
        fin = self.oc.vue(Desk(self.f.c), v['id'])
        self.assertEqual((fin['brouillons'], fin['avancement']), (2, '2/2'))
        self.assertEqual(len(self.boite.appended), 2)


if __name__ == '__main__':
    unittest.main()
