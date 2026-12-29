"""5.6.134 (chantier PG) : les essais des discussions écrits pour la base intégrée, rejoués tels quels avec PostgreSQL choisi.

Longs : lancés seulement avec un vrai serveur (``AXIORHUB_PG_ESSAI``) ou, avec le faux pilote, sur demande (``AXIORHUB_PG_REJEU=1`` ; ou une liste de
modules). Une requête du logiciel qui irait encore chercher les discussions dans la base intégrée fait échouer l'essai."""
import importlib
import os
import unittest

import faux_pg134 as P

MODULES = ('test_v56109_historique', 'test_v56109_discussions', 'test_v56111_conversation', 'test_v56113_navigateur', 'test_v56113_miroir', 'test_v56113_ordalie',
           'test_v56113_comptes', 'test_v56133_approfondi', 'test_v56133_navigation', 'test_v5696_discussion', 'test_v5697_fiabilite', 'test_v56109_integration_i2',
           'test_v56134_ecriture', 'test_v56134_equipe', 'test_v56134_mcp')
# attribution des anciennes discussions au premier démarrage : elle a lieu avant tout passage à PostgreSQL, et jamais après
_ATTRIBUTION = 'a_autonome_compte_unique_fils_visibles_apres_le_demarrage a_deux_comptes_rien_n_est_attribue_meme_plus_tard ' \
    'b_serveur_administrateur_seul_attribue_a_cabinet b_serveur_un_compte_de_membre_en_plus_de_l_administrateur_refuse b_serveur_base_des_comptes_illisible_rien ' \
    'c_authentification_du_serveur_identite_unique c_autre_identite_deja_vue_refuse'
# essais qui portent sur la base intégrée elle-même
PROPRES = {'test_v56109_historique.test_F09_' + x for x in _ATTRIBUTION.split()} | {
    'test_v56113_miroir.test_mise_en_file_dans_la_transaction_sans_validation_anticipee',
    'test_v567.test_archive_sqlite_is_actually_extracted_and_checked'}      # archive faite à la main, sans la copie PostgreSQL : refusée à raison


def load_tests(loader, _tests, _motif):
    out, choix = unittest.TestSuite(), os.environ.get('AXIORHUB_PG_REJEU', '')
    if not (choix or P.reel()):
        return out
    for nom in MODULES if choix in ('', '1') else choix.split(','):
        module = importlib.import_module(nom)
        for classe in vars(module).values():
            if not (isinstance(classe, type) and issubclass(classe, unittest.TestCase) and classe.__module__ == nom):
                continue

            def preparer(self, _mere=classe):
                P.tout_en_postgresql(self)
                _mere.setUp(self)
            corps = {'setUp': preparer, '__module__': __name__}
            for essai in loader.getTestCaseNames(classe):
                if '%s.%s' % (nom, essai) in PROPRES:
                    corps[essai] = unittest.skip('propre à la base intégrée')(getattr(classe, essai))
            out.addTests(loader.loadTestsFromTestCase(type('PG_' + classe.__name__, (classe,), corps)))
    return out


if __name__ == '__main__':
    unittest.main()
