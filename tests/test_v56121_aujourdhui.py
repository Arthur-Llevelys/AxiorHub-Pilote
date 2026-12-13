"""5.6.121 (lot UI) : page Aujourd'hui « Essentiel » (défaut de tous les comptes) ou « Complet », choix mémorisé par personne (``aujourdhui56121``).

Données fictives (comptes example.test, prénom Claire, dossiers DOS-001…). Aucun appel réseau, aucun modèle (classe ``Cabinet`` de
``test_v5695_aujourdhui`` : tout appel au modèle fait échouer). Le rendu dans un vrai navigateur (aucun défilement à 1366 × 768, 12 éléments
cliquables au plus, temps d'affichage, « Me résumer ma journée » sans micro, avatar vivant, sombre, 390 px, « moins d'animations ») est vérifié
par le parcours P121u de ``scripts/parcours-navigateur.py``. Dates relatives au jour du cabinet (``dates_relatives``).
"""
from datetime import datetime, time as dtime, timedelta, timezone
import re
import unittest
from unittest.mock import patch

from dates_relatives import FUSEAU, jour, maintenant_cabinet
from test_v5695_aujourdhui import MESURE
from test_v5696_accueil import AVOCATE, Base
from agent import assistant567, aujourdhui56121 as u121, audiences5688

AUTRE = 'collaborateur@example.test'


def essentiel(html):
    m = re.search(r'<section class="u121".*?</section>(?=<div class="u121-reste")', html, re.S)
    return m.group(0) if m else ''


def reste(html):
    debut = html.find('<div class="u121-reste" id="u121-reste" hidden>')
    return html[debut:] if debut >= 0 else ''


class Arguments:
    """Paramètres de la requête (``shell501._ctx.args``) le temps d'un affichage."""

    def __init__(self, **args):
        self.args = args

    def __enter__(self):
        from agent import shell501
        self.avant = getattr(shell501._ctx, 'args', None)
        shell501._ctx.args = dict(self.args)

    def __exit__(self, *exc):
        from agent import shell501
        shell501._ctx.args = self.avant


class Semis(Base):
    def semer(self, decisions=3, audience=True):
        """Échéances confirmées (du jour, puis des jours suivants), une date à vérifier, une audience demain à 9 h (heure du cabinet)."""
        for n in range(decisions):
            MESURE.echeance(self.d, 'u121-ech-%d' % n, 'DOS-%03d' % (n % 6 + 1), jour(n).isoformat(), 'confirmee')
        MESURE.echeance(self.d, 'u121-verif', 'DOS-002', jour(3).isoformat(), 'a_confirmer')
        if audience:
            audiences5688.schema(self.d)
            debut = datetime.combine(jour(1), dtime(9, 0), FUSEAU).astimezone(timezone.utc)
            horodate = datetime.now(timezone.utc).isoformat(timespec='seconds')
            self.d.db.execute('INSERT INTO audiences5688(id,matter,juridiction,type_audience,title,starts,ends,statut,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)',
                              ('u121-aud', 'DOS-003', 'Tribunal fictif', 'autre', 'Audience fictive', debut.isoformat(), (debut + timedelta(hours=1)).isoformat(),
                               'a_venir', horodate, horodate))
        self.d.db.commit()


class Presentation(Semis):
    def test_essentiel_par_defaut_pour_tous_les_comptes(self):
        for owner, role in ((AVOCATE, 'avocat'), ('cabinet', 'administrateur'), (AUTRE, 'assistant')):
            html = self.page(owner, role)
            self.assertIn('data-u121-presentation="essentiel"', html, owner)
            self.assertTrue(essentiel(html), owner)
            self.assertEqual(len(re.findall(r'<h1[ >]', html)), 1, owner)                 # un seul titre de niveau 1 (le reste n'a plus le sien)
            self.assertIn('data-u121-bascule="complet"', essentiel(html))                  # bouton dédié, toujours visible
            self.assertIn('>Affichage complet</a>', essentiel(html))

    def test_aucune_fonction_retiree_tout_le_reste_est_derriere_tout_voir(self):
        html = self.page(AVOCATE, 'avocat')
        r = reste(html)
        for ident in ('id="a92-pause"', 'class="ax-btn a89-mission"', 'id="ax95-actuellement"', 'id="a89-travail"', 'id="f96-decider"', 'class="f96-options"',
                      'FILE-COMPLETE'):
            self.assertIn(ident, r, ident)
            self.assertEqual(html.count(ident), 1, ident)                                  # jamais en double (mêmes identifiants, mêmes scripts)
        self.assertIn('data-u121-tout aria-controls="u121-reste" aria-expanded="false"', essentiel(html))
        self.assertIn('href="/p/aujourdhui?affichage=complet"', essentiel(html))           # sans script : la page complète, pour cet affichage

    def test_avatar_dans_l_en_tete_essentiel_une_seule_fois(self):
        html = self.page(AVOCATE, 'avocat')
        self.assertEqual(html.count('data-f120-avatar="carte"'), 1)
        self.assertIn('data-f120-avatar="carte"', essentiel(html))
        self.assertIn('data-f121-vivant', essentiel(html))
        self.assertNotIn(' f120-tete', html)                                               # l'en-tête complet (masqué) n'a plus la zone de l'avatar
        self.assertEqual(html.count('/static/v56120-avatar.js'), 1)

    def test_sans_avatar_ou_avatar_masque(self):
        assistant567.save_profile(self.d, {'avatar': 'aucun'}, AVOCATE)
        html = essentiel(self.page(AVOCATE, 'avocat'))
        self.assertIn('data-f120-avatar="choisir"', html)                                  # « Choisir un avatar », à la place du portrait
        assistant567.save_profile(self.d, {'avatar_accueil_masque': True}, AVOCATE)
        html = essentiel(self.page(AVOCATE, 'avocat'))
        self.assertNotIn('data-f120-avatar', html)
        self.assertIn('class="u121-accueil u121-sans-avatar"', html)                       # la phrase prend toute la largeur

    def test_parametre_d_affichage_une_fois_sans_ecriture(self):
        with Arguments(affichage='complet'):
            html = self.page(AVOCATE, 'avocat')
        self.assertIn('data-u121-presentation="complet"', html)
        self.assertFalse(essentiel(html))
        self.assertIn('data-u121-bascule="essentiel"', html)
        self.assertIsNone(self.d.settings(u121.CLE + AVOCATE))                             # rien d'écrit pendant l'affichage
        self.assertIn('data-u121-presentation="essentiel"', self.page(AVOCATE, 'avocat'))

    def test_vues_historiques_servies_completes(self):
        for args in ({'file': 'decider'}, {'mes': '1'}):
            with Arguments(**args):
                self.assertIn('data-u121-presentation="complet"', self.page(AVOCATE, 'avocat'), args)

    def test_choix_memorise_par_personne(self):
        r = self.appel('accueil/presentation', 'POST', {'presentation': 'complet'}, role='avocat', owner=AVOCATE)
        self.assertTrue(r['status'].startswith('200'), r)
        self.assertIn('Présentation complète enregistrée', r['body'])
        complet = self.page(AVOCATE, 'avocat')
        self.assertIn('data-u121-presentation="complet"', complet)
        tete = re.search(r'<div class="f96-identite">(.*?)</div>', complet, re.S).group(1)
        self.assertIn('<h1>Aujourd’hui</h1>', tete)
        self.assertIn('data-u121-bascule="essentiel"', tete)                               # retour « Essentiel », toujours visible
        self.assertIn('>Essentiel</a>', tete)
        self.assertIn('data-u121-presentation="essentiel"', self.page(AUTRE, 'avocat'))   # l'autre personne garde le défaut
        r = self.appel('accueil/presentation', 'POST', {'presentation': 'essentiel'}, role='assistant', owner=AUTRE)
        self.assertTrue(r['status'].startswith('200'), r)                                  # chaque rôle choisit sa propre présentation
        self.appel('accueil/presentation', 'POST', {'presentation': 'essentiel'}, role='avocat', owner=AVOCATE)
        self.assertIn('data-u121-presentation="essentiel"', self.page(AVOCATE, 'avocat'))

    def test_refus_lisibles(self):
        r = self.appel('accueil/presentation', 'POST', {'presentation': 'tout'}, role='avocat', owner=AVOCATE)
        self.assertTrue(r['status'].startswith('400'), r)
        self.assertIn('Présentation inconnue', r['body'])
        r = self.appel('accueil/presentation', 'POST', {'presentation': 'complet'}, role='avocat', owner=AVOCATE, csrf='faux')
        self.assertTrue(r['status'].startswith('403'), r)
        self.assertIsNone(self.d.settings(u121.CLE + AVOCATE))
        r = self.appel('accueil/presentation', 'GET', role='avocat', owner=AVOCATE)
        self.assertFalse(r['status'].startswith('200'), r)                                 # lecture : aucune écriture possible

    def test_defaut_du_cabinet_sans_ecran_puis_choix_personnel(self):
        self.d.setting(u121.CLE_CABINET, 'complet')                                        # réglage interne (banc des parcours historiques)
        self.assertIn('data-u121-presentation="complet"', self.page(AVOCATE, 'avocat'))
        self.appel('accueil/presentation', 'POST', {'presentation': 'essentiel'}, role='avocat', owner=AVOCATE)
        self.assertIn('data-u121-presentation="essentiel"', self.page(AVOCATE, 'avocat'))
        self.d.setting(u121.CLE + AUTRE, 'n’importe quoi')                                 # valeur abîmée : défaut du cabinet
        self.assertIn('data-u121-presentation="complet"', self.page(AUTRE, 'avocat'))


class Phrase(Semis):
    def test_phrase_ecrite_par_le_code_avec_les_vrais_compteurs(self):
        assistant567.save_profile(self.d, {'prenom': 'Claire'}, AVOCATE)
        self.semer(decisions=3)
        r = u121.resume(self.d, '/p', AVOCATE, 'avocat')
        morceaux = u121.morceaux_phrase(self.d, AVOCATE, r)
        self.assertRegex(morceaux[0], r'^(Bonjour|Bon après-midi|Bonsoir) Claire\.$')
        self.assertEqual(morceaux[1], '4 décisions vous attendent')                        # trois échéances confirmées et une date à vérifier
        self.assertEqual(morceaux[2], 'une audience demain à 9 h')
        self.assertEqual(morceaux[3], '2 points urgents.')                                 # échéances du jour et du lendemain
        html = essentiel(self.page(AVOCATE, 'avocat'))
        phrase = re.search(r'<p class="u121-phrase"[^>]*>(.*?)</p>', html, re.S).group(1)
        self.assertEqual(re.sub(r'<[^>]+>', '', phrase), u121.phrase_texte(morceaux))
        for m in morceaux:                                                                 # chaque morceau dans sa balise : traduit à la sortie
            self.assertIn('<span>%s</span>' % m.replace('’', '’'), phrase)

    def test_phrase_sans_rien_et_singuliers(self):
        r = u121.resume(self.d, '/p', AVOCATE, 'avocat')
        m = u121.morceaux_phrase(self.d, AVOCATE, r)
        self.assertRegex(m[0], r'^(Bonjour|Bon après-midi|Bonsoir)\.$')                    # sans prénom réglé : la formule seule
        self.assertEqual(m[1:], ['Aucune décision ne vous attend', 'aucune audience dans les 7 prochains jours', 'rien d’urgent.'])
        MESURE.echeance(self.d, 'u121-un', 'DOS-001', jour(5).isoformat(), 'confirmee')
        self.d.db.commit()
        m = u121.morceaux_phrase(self.d, AVOCATE, u121.resume(self.d, '/p', AVOCATE, 'avocat'))
        self.assertEqual(m[1], '1 décision vous attend')
        self.assertEqual(m[3], 'rien d’urgent.')

    def test_audience_dite_avec_sa_date_et_son_heure(self):
        audiences5688.schema(self.d)
        debut = datetime.combine(jour(3), dtime(14, 30), FUSEAU)
        self.d.db.execute('INSERT INTO audiences5688(id,matter,title,starts,ends,statut,created,updated) VALUES(?,?,?,?,?,?,?,?)',
                          ('u121-a3', 'DOS-001', 'Audience fictive', debut.astimezone(timezone.utc).isoformat(), (debut + timedelta(hours=1)).astimezone(timezone.utc).isoformat(),
                           'a_venir', 'x', 'x'))
        self.d.db.commit()
        m = u121.morceaux_phrase(self.d, AVOCATE, u121.resume(self.d, '/p', AVOCATE, 'avocat'))
        self.assertEqual(m[2], 'une audience le %d %s à 14 h 30' % (debut.day, u121.MOIS[debut.month - 1]))

    def test_panne_dite_jamais_un_zero(self):
        from agent import accueil56100
        with patch.object(accueil56100, 'classer', side_effect=RuntimeError('panne fictive')):
            html = essentiel(self.page(AVOCATE, 'avocat'))
        self.assertIn('Liste des décisions incomplète (une source n’a pas pu être lue)', html)
        self.assertIn('Une source n’a pas pu être lue : la liste peut être incomplète (ce n’est pas un zéro).', html)
        self.assertNotIn('Aucune décision ne vous attend', html)


class Cartes(Semis):
    def test_trois_cartes_trois_lignes_et_la_suite(self):
        # 5.6.121 (lot PB) : trois listes À décider · À relire · Terminé (deux lignes chacune, la suite dans « Tout voir ») ; « Ma journée »
        # devient une ligne discrète au-dessus des listes
        self.semer(decisions=5)
        MESURE.prepare(self.d, 'u121-doc', 'Projet fictif', 'contrat', 'DOS-001')
        self.d.db.commit()
        html = essentiel(self.page(AVOCATE, 'avocat'))
        self.assertEqual(re.findall(r'data-u121-carte="([a-z]+)"', html), ['decider', 'relire', 'termine'])
        decider = re.search(r'<section class="u121-carte" id="u121-decider".*?</section>', html, re.S).group(0)
        self.assertEqual(decider.count('class="u121-ligne"'), 2)
        self.assertIn('et 4 de plus dans « Tout voir »', decider)                              # six points : deux lignes, la suite dans « Tout voir »
        self.assertEqual(decider.count('data-f96-action="echeance"'), 2)                   # action directe : même fenêtre de travail que le rang
        journee = re.search(r'<p class="u121-journee" id="u121-journee".*?</p>', html, re.S).group(0)
        self.assertIn('Audience demain à 9 h', journee)
        self.assertIn('1 échéance confirmée aujourd’hui', journee)
        self.assertIn('Rien à l’agenda aujourd’hui ni demain.', journee)
        self.assertIn('<p class="u121-situation"', html)                                    # Situation du cabinet : une ligne de compteurs
        self.assertIn('Situation du cabinet', html)

    def test_rendez_vous_du_jour_lu_avec_les_droits(self):
        debut = maintenant_cabinet().astimezone(timezone.utc) + timedelta(hours=2)
        MESURE.evenement(self.d, 'u121-rdv', 'Rendez-vous fictif', debut, 60, 'DOS-001')
        self.d.db.commit()
        journee = re.search(r'id="u121-journee".*?</p>', essentiel(self.page(AVOCATE, 'avocat')), re.S).group(0)
        self.assertIn('Rendez-vous fictif', journee)
        self.assertRegex(journee, r'(Aujourd’hui|Demain) · \d{1,2} h( \d\d)?')

    def test_resume_de_vingt_secondes_marque_par_le_serveur(self):
        assistant567.save_profile(self.d, {'prenom': 'Claire'}, AVOCATE)
        self.semer(decisions=3)
        html = essentiel(self.page(AVOCATE, 'avocat'))
        dits = re.findall(r'<(\w+)[^>]*data-u121-dire[^>]*>(.*?)</\1>', html, re.S)
        texte = ' '.join(re.sub(r'<[^>]+>', ' ', t) for _, t in dits)
        mots = len(texte.split())
        self.assertTrue(30 <= mots <= 90, '%d mots : %s' % (mots, texte))                  # environ 20 secondes de lecture
        self.assertIn('À décider', texte)
        self.assertIn('data-u121-resumer aria-pressed="false"', html)
        self.assertIn('role="status" data-u121-lecture', html)

    def test_aucun_choix_ecrit_a_l_affichage(self):
        self.semer(decisions=2)
        for _ in range(2):
            self.page(AVOCATE, 'avocat')
        self.assertIsNone(self.d.settings(u121.CLE + AVOCATE))
        self.assertIsNone(self.d.settings(u121.CLE_CABINET))


if __name__ == '__main__':
    unittest.main()
