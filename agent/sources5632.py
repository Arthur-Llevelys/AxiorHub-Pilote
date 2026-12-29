"""5.6.32 (cahier des charges additionnel, R07 / GI17–GI22) : catalogue versionné des sources juridiques et connexion guidée.

- Chaque fournisseur a une fiche maintenue ici (jamais déduite d'un texte produit par l'IA) : pages officielles de compte et d'aide,
  adresse MCP, modes d'authentification réellement pris en charge, fonds couverts, conditions d'usage, outils déclarés pour chaque
  capacité (rechercher, lire une décision, lire un article à une date, retrouver une citation, résoudre une référence).
- Le connecteur est enregistré dans le registre existant (``extensions364``) : même coffre, même session MCP, même contrôle des
  destinations réseau ; la clé éventuelle part dans un en-tête Authorization côté serveur, jamais dans une URL ni un journal.
- Le diagnostic distingue accès, initialisation, liste des outils, recherche neutre et récupération d'un texte ; aucune pièce
  du cabinet n'est envoyée. Un outil absent donne une capacité indisponible, pas un échec général.
- OAuth : un parcours propre à AxiorHub n'est proposé que s'il est qualifié ; sinon la fiche le dit et propose le mode jeton.

5.6.97 (J01-J06, J08) : fiches complétées (catégorie, transport, lien d'accès officiel, qualification, conditions, territoires,
capacités), fiches nouvelles (EULEX.AI, data.gouv.fr, Pappers MCP, Contract Factory, OpenEU Auto, Patriboum, CanLII) et adaptateurs
AxiorHub intégrés (de_bund, es_boe, gb_legislation, ca_federal, ca_quebec ; voir mcp_internationaux5697). Clé candidate testée avant
de remplacer la clé active ; test « initialize puis tools/list » séparé de l'activation ; OAuth MCP dans oauth_mcp5697. La sélection
des sources avant appel (J07) appartient au registre (registre5634) : ce module fournit ``territories`` et ``capabilities``.
"""
from datetime import datetime, timezone
import re

from .common import Stop

VERIFIED_ON = '2026-10-11'
PROVIDERS = {
    'justicelibre': {
        'name': 'JusticeLibre', 'endpoint': 'https://justicelibre.org/mcp',
        'account': 'https://justicelibre.org/mon-compte.html', 'help': 'https://justicelibre.org/serveur-mcp.html',
        'terms': 'https://justicelibre.org/conditions-utilisation.html',
        'auth': ('none', 'bearer'), 'default_auth': 'none',
        'coverage': 'Cour de cassation, cours d’appel, tribunaux judiciaires et de commerce ; Conseil d’État, CAA, TA ; Conseil constitutionnel ; '
                    'CEDH ; CJUE ; articles de codes et de lois à une date donnée ; Journal officiel ; conventions collectives ; CNIL.',
        'territories': ('FR', 'UE', 'CEDH'),
        # 5.6.109 (lot S, F11) : note corrigée d'après les conditions d'utilisation du 9 octobre 2026 (article 4) : la consultation par un
        # cabinet pour ses propres dossiers n'est pas une intégration de l'accès dans une offre commerciale payante.
        'note': 'Recherche publique sans compte ni clé. Consulter le service pour les dossiers du cabinet est permis ; intégrer cet accès dans '
                'une offre commerciale payante demande un accord écrit préalable de l’association (conditions du 9 octobre 2026). Les outils '
                'du compte facultatif (dossiers du compte) restent séparés et ne sont jamais activés avec la recherche publique.',
        'tools': {'search': 'search', 'text': 'get_decision', 'law': 'get_law_article', 'citation': 'check_citations', 'resolve': 'resolve_reference',
                  'case_search': 'search_case_law'},
    },
    'openlegi': {
        'name': 'OpenLegi', 'endpoint': 'https://mcp.openlegi.fr/legifrance/mcp',
        'account': 'https://www.openlegi.fr/accounts/signup', 'help': 'https://auth.openlegi.fr',
        'terms': '', 'auth': ('bearer',), 'default_auth': 'bearer',
        'coverage': 'Légifrance : codes, lois, décrets, jurisprudence publiée.', 'territories': ('FR',),
        'note': 'Jeton personnel OpenLegi (tableau de bord du compte). Les identifiants OAuth publiés pour d’autres assistants ne sont pas '
                'réutilisés ; le parcours OAuth propre à AxiorHub n’est pas encore qualifié par le fournisseur.',
        'tools': {'search': 'rechercher_jurisprudence_judiciaire', 'case_search': 'rechercher_jurisprudence_judiciaire', 'text': 'get_decision_judiciaire',
                  'law': 'rechercher_code'},   # 5.6.134 (J134-08) : lecture intégrale
    },
    'goodlegal': {
        'name': 'GoodLegal', 'endpoint': 'https://api.goodlegal.fr/goodlegal/mcp/',
        'account': 'https://api.goodlegal.fr/dashboard', 'help': 'https://api.goodlegal.fr/dashboard',
        'terms': '', 'auth': ('bearer',), 'default_auth': 'bearer',
        'coverage': 'Jurisprudence et textes selon l’offre du compte.', 'territories': ('FR',),
        'note': 'Clé API du tableau de bord GoodLegal, transmise par en-tête Authorization Bearer.',
        'tools': {'search': 'search', 'case_search': 'case_search', 'text': 'case_retrieve', 'law': 'legislation_retrieve'},   # 5.6.134 (J134-08) : lecture intégrale
    },
    'librejustice': {
        'name': 'LibreJustice', 'endpoint': 'https://librejustice.fr/mcp/',
        'account': 'https://librejustice.fr/mcp-guide', 'help': 'https://librejustice.fr/mcp-guide',
        'terms': '', 'auth': ('bearer',), 'default_auth': 'bearer', 'oauth': 'non_qualifie',
        'coverage': 'Jurisprudence française.', 'territories': ('FR',),
        'note': 'Le fournisseur propose une autorisation OAuth sur son site ; tant que le parcours propre à AxiorHub n’est pas qualifié, '
                'seul un jeton fourni par le fournisseur peut être renseigné.',
        'tools': {'search': 'search_decisions', 'case_search': 'search_decisions', 'text': 'get_decision', 'law': 'get_norm'},   # 5.6.134 (J134-08) : lecture intégrale
    },
    'legaldatahunter': {
        'name': 'Legal Data Hunter', 'endpoint': 'https://legaldatahunter.com/mcp',
        'account': 'https://legaldatahunter.com/account', 'help': 'https://legaldatahunter.com/account',
        'terms': '', 'auth': ('bearer',), 'default_auth': 'bearer',
        'coverage': 'Droit étranger et européen selon les fonds affichés par le compte.', 'territories': ('UE', 'INT'),
        'note': 'Clé créée dans la rubrique API Keys du compte : copiez-la au moment où elle s’affiche. La recherche reste limitée au droit '
                'pertinent pour le dossier.',
        'tools': {'search': 'search', 'case_search': 'search', 'text': 'get_document', 'law': 'resolve_reference', 'resolve': 'resolve_reference'},   # 5.6.134 (J134-08) : lecture intégrale
    },
}


# ------------------------------------------------------------------------------------------------ 5.6.97 (J01-J06, J08)
# Champs ajoutés à chaque fiche (les anciens restent lus : account, help, terms, auth, default_auth, coverage, note, tools) :
#   category      droit | donnees_publiques | entreprises | patrimoine (évite de confondre droit, entreprise et simulation)
#   transport     streamable_http (MCP distant) | integre (adaptateur AxiorHub livré, aucun réseau) | api_rest (fiche conditionnelle)
#   access_url    page officielle où obtenir la clé, connecter le compte ou lire l'aide ; '' quand aucun lien n'est confirmé
#   qualified     accès, outils et conditions confirmés ; False = fiche « À vérifier » : ni connexion, ni test, ni activation
#   terms_url     conditions d'usage ou licence du fonds
#   territories   champ juridique couvert (FR, UE, CEDH, INT, DE-BUND, ES-ETAT, GB, GB-EAW, CA-FED, CA-QC) : jamais la langue
#   capabilities  textes | decisions | donnees_publiques | entreprise | justice | simulation (périmètre annoncé ; le périmètre
#                 testé pour le cabinet est conservé à part dans le dernier test, capacité par capacité)
#   outils_revus  {capacité: (noms d'outils revus)} : seule une capacité dont tous les outils revus existent est utilisable
# Les adresses et liens sont des constantes de ce fichier : une réponse de modèle ou de MCP ne modifie jamais une fiche.
VERIFIED_ON_5697 = '2026-11-08'
CATEGORIES = ('droit', 'donnees_publiques', 'entreprises', 'patrimoine')
CAPACITES = ('textes', 'decisions', 'donnees_publiques', 'entreprise', 'justice', 'simulation')
TRANSPORTS = ('streamable_http', 'integre', 'api_rest')
# Zones du guide (J01) : France et Union européenne séparées, puis Allemagne, Espagne, Angleterre et pays de Galles, Canada
# (fédéral et Québec séparés), puis les données publiques et entreprises.
ZONES_GUIDE = (('FR', 'zone.fr'), ('UE', 'zone.ue'), ('DE-BUND', 'zone.de'), ('AT-BUND', 'zone.at'), ('ES-ETAT', 'zone.es'), ('FI', 'zone.fi'), ('GB-EAW', 'zone.gb'),
               ('CA-FED', 'zone.ca_fed'), ('CA-QC', 'zone.ca_qc'), ('ENTREPRISES', 'zone.entreprises'))   # 5.6.119 (C7) : Autriche

_COMPLEMENTS = {
    'justicelibre': {'category': 'droit', 'transport': 'streamable_http', 'access_url': 'https://justicelibre.org/serveur-mcp.html', 'qualified': True,
                     'terms_url': 'https://justicelibre.org/conditions-utilisation.html', 'capabilities': ('textes', 'decisions'), 'zone_guide': 'FR',
                     'outils_revus': {'textes': ('search', 'get_law_article'), 'decisions': ('search_case_law', 'get_decision')},
                     # Les outils du compte privé (dossiers du compte) ne sont jamais proposés à l'agent.
                     'outils_interdits': r'(?i)(dossier|folder|account|compte|upload|save|delete)'},
    'openlegi': {'category': 'droit', 'transport': 'streamable_http', 'access_url': 'https://www.openlegi.fr/accounts/signup', 'qualified': True,
                 'terms_url': '', 'capabilities': ('textes', 'decisions'), 'zone_guide': 'FR',
                     'outils_revus': {'textes': ('rechercher_code',), 'decisions': ('rechercher_jurisprudence_judiciaire', 'get_decision_judiciaire')}},
    'goodlegal': {'category': 'droit', 'transport': 'streamable_http', 'access_url': 'https://api.goodlegal.fr/dashboard', 'qualified': True,
                  'terms_url': '', 'capabilities': ('textes', 'decisions'), 'zone_guide': 'FR',
                     'outils_revus': {'textes': ('legislation_search', 'legislation_retrieve'), 'decisions': ('case_search', 'case_retrieve')}},
    'librejustice': {'category': 'droit', 'transport': 'streamable_http', 'access_url': 'https://librejustice.fr/mcp-guide', 'qualified': True,
                     'terms_url': '', 'capabilities': ('textes', 'decisions'), 'zone_guide': 'FR',
                     'outils_revus': {'textes': ('search_norms', 'get_norm'), 'decisions': ('search_decisions', 'get_decision')},
                     # La clé REST documentée par l'éditeur n'est pas un jeton MCP : elle n'est jamais proposée ici (configurations
                     # existantes conservées telles quelles).
                     'note_5697': 'La clé de l’API REST de l’éditeur n’est pas un jeton MCP : ne la collez pas ici sans confirmation.'},
    'legaldatahunter': {'category': 'droit', 'transport': 'streamable_http', 'access_url': 'https://legaldatahunter.com/account', 'qualified': True,
                        'terms_url': '', 'capabilities': ('textes', 'decisions'), 'zone_guide': 'UE',
                     'outils_revus': {'textes': ('search', 'get_document'), 'decisions': ('search', 'get_document')}},
}
for _pid, _extra in _COMPLEMENTS.items():
    PROVIDERS[_pid].update(_extra)



def _fiche(name, endpoint, category, transport, territories, capabilities, zone_guide, qualified, auth=('none',), default_auth='none',
           access_url='', help_url='', terms_url='', coverage='', note='', tools=None, outils_revus=None, **extra):
    """Fiche complète avec les champs anciens (account, help, terms) remplis depuis les nouveaux, pour les lecteurs historiques."""
    fiche = {'name': name, 'endpoint': endpoint, 'account': access_url or help_url, 'help': help_url or access_url, 'terms': terms_url,
             'auth': tuple(auth), 'default_auth': default_auth, 'coverage': coverage, 'territories': tuple(territories), 'note': note,
             'tools': dict(tools or {}), 'category': category, 'transport': transport, 'access_url': access_url, 'qualified': bool(qualified),
             'terms_url': terms_url, 'capabilities': tuple(capabilities), 'zone_guide': zone_guide, 'outils_revus': dict(outils_revus or {})}
    fiche.update(extra)
    return fiche


_INTEGRE_OUTILS = {'search': 'search_norms', 'law': 'get_norm', 'text': 'get_norm'}
_INTEGRE_REVUS = {'textes': ('search_norms', 'get_norm')}
PROVIDERS.update({
    # J02 : MCP du droit de l'Union (OAuth avec enregistrement dynamique documenté par l'éditeur ; aucune clé demandée).
    'eulex': _fiche('EULEX.AI', 'https://mcp.eulex.ai/mcp', 'droit', 'streamable_http', ('UE',), ('textes', 'decisions'), 'UE', True,
                    auth=('oauth2',), default_auth='oauth2', access_url='https://mcp.eulex.ai/', help_url='https://mcp.eulex.ai/',
                    coverage='Droit de l’Union européenne (priorité au périmètre UE ; autres collections selon les droits vérifiés).',
                    note='Connexion par compte (OAuth) : aucune clé à copier. Les droits obtenus s’affichent après le retour.',
                    oauth={'etat': 'qualifie', 'enregistrement_dynamique': True, 'origines': ('https://mcp.eulex.ai', 'https://auth.eulex.ai', 'https://eulex.ai')},
                    # 5.6.134 (J134-08) : articles par adresse (« @fr/code/… », « @eu/regulation/… ») à une date ; les décisions restent des pistes
                    tools={'search': 'search', 'case_search': 'search', 'law': 'get_article'},
                    outils_revus={'textes': ('search', 'get_article')},
                    liens_a_confirmer=True),
    # J03 : données publiques, entreprises, simulation patrimoniale (même catalogue, catégories distinctes).
    'datagouv': _fiche('data.gouv.fr', 'https://mcp.data.gouv.fr/mcp', 'donnees_publiques', 'streamable_http', ('FR',), ('donnees_publiques',),
                       'ENTREPRISES', True, access_url='https://www.data.gouv.fr/', help_url='https://www.data.gouv.fr/',
                       terms_url='https://www.data.gouv.fr/', coverage='Jeux de données publiques et leurs métadonnées.',
                       note='Sans clé. Aucun résultat n’est une autorité juridique par lui-même.', liens_a_confirmer=True,
                       # 5.6.109 (lot S, F11) : outils revus (dépôt officiel datagouv/datagouv-mcp) ; ``tools`` reste vide : data.gouv.fr ne
                       # devient jamais une source de recherche juridique (contrôle des références, recherche juridique) ; ses opérations
                       # passent par ``sources_publiques56109.consulter`` et son normaliseur propre, jamais par le parseur de décisions.
                       outils_revus={'donnees_publiques': ('search_datasets', 'get_dataset_info', 'list_dataset_resources', 'get_resource_info')},
                       operations_donnees={'datasets.search': 'search_datasets', 'datasets.read': 'get_dataset_info',
                                           'resources.list': 'list_dataset_resources', 'resources.read': 'get_resource_info'},
                       # à activer après qualification de ses filtres, plafonds et formats : jamais proposée d'ici là
                       operations_a_qualifier={'resources.query': 'query_resource_data'},
                       question_sonde='DVF'),
    'pappers_mcp': _fiche('Pappers', 'https://mcp.pappers.fr', 'entreprises', 'streamable_http', ('FR',), ('entreprise', 'justice'), 'ENTREPRISES', True,
                          auth=('bearer',), default_auth='bearer', access_url='https://moncompte.pappers.fr/api',
                          help_url='https://www.pappers.fr/mcp-documentation', coverage='Informations d’entreprises ; Pappers Justice selon les droits du compte.',
                          note='Jeton API Pappers transmis en Authorization Bearer. Le droit Justice du compte est vérifié à part : il ne se déduit pas '
                               'du fonctionnement de la recherche par SIREN.'),
    'contract_factory': _fiche('Contract Factory', 'https://www.contract-factory.com/mcp.php', 'entreprises', 'streamable_http', ('FR',), ('entreprise',),
                               'ENTREPRISES', True, access_url='https://www.contract-factory.com/', help_url='https://www.contract-factory.com/',
                               coverage='Informations publiques d’entreprises issues du RNE (recherche SIREN).',
                               note='Sans compte ni clé. Consultation seulement : aucune génération d’acte, création de société ni formalité.',
                               outils_interdits=r'(?i)(genere|generat|cree|creat|formalit|statut|depot|depos|immatric|draft|redig)',
                               liens_a_confirmer=True),
    'openeu_auto': _fiche('OpenEU Auto', 'https://openeu.avocat2030.ai/mcp', 'droit', 'streamable_http', ('UE',), ('textes',), 'UE', False,
                          coverage='Périmètre annoncé : droit de l’Union. Non confirmé.',
                          note='À qualifier : adresse, mode d’accès, périmètre et conditions à confirmer par l’éditeur. Aucun envoi d’ici là ; '
                               'l’Union européenne reste disponible par les autres sources activées (vérification sur EUR-Lex).'),
    'patriboum': _fiche('Patriboum', 'https://patriboum.com/mcp', 'patrimoine', 'streamable_http', ('FR',), ('simulation',), 'ENTREPRISES', False,
                        access_url='https://patriboum.com/', help_url='https://patriboum.com/',
                        coverage='Simulation patrimoniale (documentation des types, essais fictifs).',
                        note='À vérifier : les outils de session peuvent produire un lien de consultation. Création, mise à jour et partage de '
                             'sessions avec des données du cabinet restent interdits.',
                        outils_interdits=r'(?i)(session|share|partag|create|update|cree|mettre)', liens_a_confirmer=True),
    # J05 : décisions canadiennes — fiche conditionnelle (conditions, droit d'usage et clé dans l'URL à vérifier).
    'canlii': _fiche('CanLII (décisions)', '', 'droit', 'api_rest', ('CA-FED', 'CA-QC'), ('decisions',), 'CA-FED', False,
                     access_url='https://www.canlii.org/en/feedback/feedback.html', help_url='https://github.com/canlii/API_documentation/blob/master/EN.md',
                     coverage='Métadonnées de décisions (pas le texte des décisions).',
                     note='Fiche conditionnelle : l’API documente une clé passée dans l’adresse ; conditions, fonds et transport du secret à '
                          'vérifier avant tout usage. Le lien renvoie toujours à la décision ou à la juridiction source. La clé CanLII '
                          's’enregistre une seule fois, dans Paramètres › Connexions API (métadonnées seulement, pas le texte intégral).',
                     acces_libelle='src97.ask_canlii'),
    # J04, J05, J08 : adaptateurs AxiorHub sur index SQLite local par fonds (mcp_internationaux5697) ; aucun réseau à la recherche.
    'de_bund': _fiche('Droit fédéral allemand', '', 'droit', 'integre', ('DE-BUND',), ('textes',), 'DE-BUND', True,
                      help_url='https://www.gesetze-im-internet.de/hinweise.html', terms_url='https://www.gesetze-im-internet.de/hinweise.html',
                      coverage='Textes fédéraux consolidés (Gesetze im Internet), langue allemande. Pas le droit des Länder.',
                      note='Consolidation du site : distincte du texte de promulgation (publication fédérale liée lorsqu’elle est connue). '
                           'Aucun état historique n’est attribué au texte courant.',
                      tools=_INTEGRE_OUTILS, outils_revus=_INTEGRE_REVUS,
                      decisions={'etat': 'couverture_partielle', 'lien': 'https://docs.rechtsinformationen.bund.de/'}),
    'es_boe': _fiche('Législation de l’État espagnol', '', 'droit', 'integre', ('ES-ETAT',), ('textes',), 'ES-ETAT', True,
                     help_url='https://www.boe.es/datosabiertos/api/api.php', terms_url='https://www.boe.es/informacion/aviso_legal/index.php#reutilizacion',
                     coverage='Législation consolidée du BOE (identifiants BOE et ELI). Pas les communautés autonomes.',
                     note='Texte original et consolidation distincts ; date de version affichée. Source : Agencia Estatal Boletín Oficial del Estado.',
                     tools=_INTEGRE_OUTILS, outils_revus=_INTEGRE_REVUS,
                     decisions={'etat': 'lien_seulement', 'lien': 'https://www.poderjudicial.es/search/indexAN.jsp'}),
    'gb_legislation': _fiche('Angleterre et pays de Galles', '', 'droit', 'integre', ('GB-EAW', 'GB'), ('textes',), 'GB-EAW', True,
                             help_url='https://www.legislation.gov.uk/developer/formats/xml',
                             terms_url='https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/',
                             coverage='legislation.gov.uk : texte applicable en Angleterre et pays de Galles (étendue territoriale vérifiée). '
                                      'Pas le droit propre à l’Écosse ou à l’Irlande du Nord.',
                             note='Contains public sector information licensed under the Open Government Licence v3.0.',
                             tools=_INTEGRE_OUTILS, outils_revus=_INTEGRE_REVUS,
                             decisions={'etat': 'licence_a_verifier', 'lien': 'https://caselaw.nationalarchives.gov.uk/open-justice-licence'}),
    'ca_federal': _fiche('Canada — droit fédéral', '', 'droit', 'integre', ('CA-FED',), ('textes',), 'CA-FED', True,
                         help_url='https://laws-lois.justice.gc.ca/eng/XML/', terms_url='https://laws-lois.justice.gc.ca/eng/regulations/SI-97-5/',
                         coverage='Lois et règlements fédéraux consolidés (Justice Canada), versions française et anglaise reliées. Pas le droit des provinces.',
                         note='Reproduction non officielle (décret sur la reproduction de la législation fédérale).',
                         tools=_INTEGRE_OUTILS, outils_revus=_INTEGRE_REVUS,
                         decisions={'etat': 'cle_conditionnelle', 'lien': 'https://github.com/canlii/API_documentation/blob/master/EN.md'}),
    'ca_quebec': _fiche('Canada — Québec', '', 'droit', 'integre', ('CA-QC',), ('textes',), 'CA-QC', True,
                        help_url='https://www.legisquebec.gouv.qc.ca/fr/document/lc/CCQ-1991',
                        terms_url='https://www.donneesquebec.ca/recherche/dataset/https-donneesquebec-ca-recherche-dataset-edit-lois-et-reglements-quebec',
                        coverage='Lois et règlements du Québec (Éditeur officiel), fiche LégisQuébec liée. Pas le droit fédéral.',
                        note='Licence du jeu Données Québec : CC BY-NC-ND 4.0 (usage non commercial) ; format XML non documenté publiquement. '
                             'Synchronisation fermée tant que licence et format ne sont pas qualifiés.',
                        tools=_INTEGRE_OUTILS, outils_revus=_INTEGRE_REVUS,
                        decisions={'etat': 'cle_conditionnelle', 'lien': 'https://github.com/canlii/API_documentation/blob/master/EN.md'}),
    # 5.6.119 (lot C, C7) : droit fédéral autrichien, données ouvertes du RIS (CC BY 4.0, conditions d'accès automatisé relues le 2026-12-07)
    'at_ris': _fiche('Droit fédéral autrichien (RIS)', '', 'droit', 'integre', ('AT-BUND',), ('textes',), 'AT-BUND', True,
                     help_url='https://ris.bka.gv.at/UI/Ogd.aspx', terms_url='https://creativecommons.org/licenses/by/4.0/deed.de',
                     coverage='Bundesrecht konsolidiert (RIS) : dispositions fédérales consolidées avec leur période de vigueur, langue allemande. '
                              'Pas le droit des Länder.',
                     note='Source : RIS — Rechtsinformationssystem des Bundes (Bundeskanzleramt), licence CC BY 4.0. Synchronisation lancée par '
                          'un administrateur (Gesetzesnummer à 8 chiffres), une requête toutes les deux secondes ; citable seulement pour un texte '
                          'relu sur l’hôte officiel.',
                     tools=_INTEGRE_OUTILS, outils_revus=_INTEGRE_REVUS,
                     decisions={'etat': 'lien_seulement', 'lien': 'https://www.ris.bka.gv.at/Judikatur/'}),
    # 5.6.122 (lot FI, FI2) : Finlex (ministère de la Justice) — API REST publique sans clé (en-tête User-Agent, limite d'appels, réponse
    # 429), documents Akoma Ntoso XML. Conditions de réutilisation non trouvées sur la page des données ouvertes (relue le 2026-12-15) :
    # fiche NON qualifiée, aucune synchronisation ni appel tant qu'elles ne sont pas confirmées.
    'fi_finlex': _fiche('Finlande — législation (Finlex)', '', 'droit', 'integre', ('FI',), ('textes',), 'FI', True,   # 5.6.124 (lot 4)
                        help_url='https://www.finlex.fi/en/open-data/integration-quick-guide', terms_url='https://www.finlex.fi/en/open-data',
                        coverage='Législation consolidée et recueil des lois de Finlande (finnois et suédois). Décisions des cours suprêmes : lien seulement.',
                        note='API publique de données ouvertes, sans clé (conditions confirmées par le cabinet) : synchronisation lancée par un '
                             'administrateur (AAAA/N) ; citable seulement pour un texte relu sur l’hôte officiel.',
                        tools=_INTEGRE_OUTILS, outils_revus=_INTEGRE_REVUS,
                        decisions={'etat': 'lien_seulement', 'lien': 'https://www.finlex.fi/en/case-law/supreme-court/precedents'}),
})


# 5.6.122 (demande de l'avocat, 2026-12-13) : ArianeWeb (jurisprudence du Conseil d'État, des CAA et du Tribunal des conflits, avec les
# analyses et les conclusions publiées) activé par défaut pour le droit français. Passage par le serveur MCP public de JusticeLibre, déjà
# qualifié (même adresse, mêmes conditions d'utilisation, sans compte ni clé), avec le fonds ArianeWeb imposé : ``arguments_fixes`` est
# ajouté à chaque appel de l'outil et l'emporte sur l'argument venu de l'agent. Aucun programme tiers n'est installé sur le poste.
PROVIDERS['arianeweb'] = _fiche(
    'ArianeWeb (Conseil d’État)', 'https://justicelibre.org/mcp', 'droit', 'streamable_http', ('FR',), ('decisions',), 'FR', True,
    access_url='https://www.conseil-etat.fr/arianeweb/', help_url='https://justicelibre.org/serveur-mcp.html',
    terms_url='https://justicelibre.org/conditions-utilisation.html',
    coverage='Jurisprudence administrative d’ArianeWeb : décisions du Conseil d’État et des cours administratives d’appel, Tribunal des '
             'conflits, analyses et conclusions publiées (fonds interrogé par JusticeLibre).',
    note='Recherche publique sans compte ni clé, par le service JusticeLibre (mêmes conditions que JusticeLibre) ; la date de décision '
         'ne peut pas filtrer ce fonds. Vérifier chaque décision sur le site du Conseil d’État avant de la citer.',
    tools={'search': 'search_case_law', 'case_search': 'search_case_law', 'text': 'get_decision', 'citation': 'check_citations'},
    outils_revus={'decisions': ('search_case_law', 'get_decision')},
    outils_interdits=r'(?i)(dossier|folder|account|compte|upload|save|delete)',
    arguments_fixes={'search_case_law': {'court': 'ARIANEWEB'}},
    question_sonde='responsabilité sans faute travaux publics')


# 5.6.134 (J134-07 à 09) : trois services du registre public des connecteurs MCP. Éteints tant que l'avocat n'a pas mis sa clé et fait
# l'essai. Adresses relevées le 25 décembre 2026 ; le mode d'accès n'a pas été confirmé par les éditeurs : la fiche le dit.
PROVIDERS['smartlawyer'] = _fiche(
    'Smartlawyer', 'https://mcp.smartlawyer.ai', 'droit', 'streamable_http', ('FR', 'UE'), ('textes', 'decisions'), 'FR', True,
    auth=('bearer',), default_auth='bearer', access_url='https://smartlawyer.ai/', help_url='https://smartlawyer.ai/',
    coverage='Articles des codes français et fiches de jurisprudence, selon l’offre du compte.',
    note='Clé du compte Smartlawyer. L’article est rendu sans sa date de version, et la décision sous forme de fiche : AxiorHub le signale et '
         'relit le texte intégral dans une autre source quand elle est connectée.',
    tools={'search': 'search_jurisprudences_tool', 'case_search': 'search_jurisprudences_tool', 'text': 'get_fiche_tool', 'law': 'get_article_tool'},
    outils_revus={'textes': ('search_articles_tool', 'get_article_tool'), 'decisions': ('search_jurisprudences_tool', 'get_fiche_tool')}, liens_a_confirmer=True)
PROVIDERS['veriacta'] = _fiche(
    'VeriActa', 'https://veriacta.ai/mcp', 'droit', 'streamable_http', ('FR', 'UE', 'INT'), ('textes', 'decisions'), 'UE', True,
    auth=('bearer',), default_auth='bearer', access_url='https://veriacta.ai/', help_url='https://veriacta.ai/',
    coverage='Législation officielle de pays européens à une date donnée, et décisions des juridictions des pays couverts.',
    note='Clé du compte VeriActa ; chaque lecture consomme des crédits du compte.', recharge_url='https://veriacta.ai/#pricing',
    tools={'search': 'law_lookup', 'case_search': 'case_law_lookup', 'text': 'case_law_lookup', 'law': 'law_lookup'},
    outils_revus={'textes': ('law_lookup',), 'decisions': ('case_law_lookup',)}, liens_a_confirmer=True)
PROVIDERS['moonlit'] = _fiche(
    'Moonlit', 'https://mcp.moonlit.ai/mcp', 'droit', 'streamable_http', ('UE', 'INT'), ('textes', 'decisions'), 'UE', True,
    auth=('bearer',), default_auth='bearer', access_url='https://moonlit.ai/', help_url='https://moonlit.ai/docs',
    coverage='Législation et jurisprudence européennes et nationales, selon l’offre du compte.', note='Clé du compte Moonlit.',
    tools={'search': 'search_legal_documents_by_keyword', 'case_search': 'search_legal_documents_by_keyword', 'text': 'get_document'},
    outils_revus={'textes': ('search_legal_documents', 'get_document'), 'decisions': ('search_legal_documents', 'get_document')}, liens_a_confirmer=True)


def arguments_avec_fixes(pid, outil, arguments):
    """Arguments d'un appel d'outil, avec ceux que la fiche impose (fonds ArianeWeb…) ; les arguments imposés l'emportent toujours."""
    fixes = ((PROVIDERS.get(pid) or {}).get('arguments_fixes') or {}).get(outil) or {}
    return {**dict(arguments or {}), **fixes}


def provider(pid):
    p = PROVIDERS.get(str(pid or ''))
    if not p:
        raise Stop('source_juridique_inconnue')
    return p


def item_id(pid):
    return 'connector-axiorhub-' + pid


def mode(p):
    """Carte commune (J06) : quelle action proposer. Une fiche non qualifiée ne propose que « En savoir plus »."""
    if not p.get('qualified'):
        return 'a_verifier'
    if p.get('transport') == 'integre':
        return 'integre'
    if p.get('default_auth') == 'oauth2' and (p.get('oauth') or {}).get('etat') == 'qualifie':
        return 'oauth'
    if p.get('default_auth') == 'bearer':
        return 'cle'
    return 'sans_cle'


def _item(desk, pid):
    return desk.settings('lawve:item:' + item_id(pid), {}) or {}


def _cabinet(desk):
    """Empreinte du cabinet (dossier d'état) : sépare les sessions MCP de deux cabinets servis par le même processus."""
    import hashlib
    from pathlib import Path
    return hashlib.sha256(str(Path(desk.c['state_dir']).resolve()).encode()).hexdigest()[:16]


def _index_racine(desk):
    from pathlib import Path
    return str(Path(desk.c['state_dir']) / 'sources5697')


def catalogue(desk):
    """Fiches publiques et état de chaque connexion (renseignée, testée, activée) ; jamais la clé ni le jeton.
    5.6.97 : champs category, transport, access_url, qualified, terms_url, territories, capabilities, mode de carte, capacités testées."""
    out = []
    for pid, p in PROVIDERS.items():
        item = _item(desk, pid)
        test = item.get('last_test') or {}
        row = {'id': pid, 'name': p['name'], 'endpoint': p['endpoint'], 'account': p['account'], 'help': p['help'], 'terms': p['terms'],
               'auth': list(p['auth']), 'coverage': p['coverage'], 'territories': list(p['territories']), 'note': p['note'],
               'verified_on': VERIFIED_ON if pid in _COMPLEMENTS else VERIFIED_ON_5697, 'configured': bool(item), 'enabled': bool(item.get('enabled')),
               'secret_configured': bool(item.get('secret_file')),
               'last_test': {k: test.get(k) for k in ('status', 'message', 'levels', 'at', 'error', 'capacites', 'profondeur', 'secret_version')} if test else {},
               'category': p['category'], 'transport': p['transport'], 'access_url': p['access_url'], 'qualified': bool(p['qualified']),
               'terms_url': p['terms_url'], 'capabilities': list(p['capabilities']), 'mode': mode(p), 'zone_guide': p.get('zone_guide', ''),
               'adaptateur_axiorhub': p['transport'] == 'integre', 'decisions': dict(p.get('decisions') or {}),
               'allow_external': bool(item.get('external_data_allowed')), 'secret_version': int(item.get('secret_version') or 0),
               'candidate_pending': bool((item.get('candidate') or {}).get('file')), 'revision': int(item.get('revision') or 0),
               'oauth': {k: (item.get('oauth') or {}).get(k) for k in ('etat', 'droits', 'expire')} if item.get('oauth') else {},
               'note_5697': p.get('note_5697', ''), 'acces_libelle': p.get('acces_libelle', '')}
        if p['transport'] == 'integre':
            from . import mcp_internationaux5697 as mi
            row['index'] = mi.etat_index(_index_racine(desk), pid)
            row['synchronisation'] = mi.etat_synchronisation(desk, pid)
        # 5.6.109 (lot S, F11) : intention d'activation (distincte de l'activation effective) et état explicite, calculés sans écriture
        row['activation_demandee'] = bool(item.get('activation_demandee'))
        row['activation_origine'] = str(item.get('activation_origine') or '')
        row['qualification'] = dict(item.get('qualification56109') or {})
        from .sources_publiques56109 import etat_source
        row['etat_source'] = etat_source(desk, pid, p, item, row)
        out.append(row)
    return out


# ------------------------------------------------------------------------------------------------ coffre : clé candidate
def _vault_candidate(desk, eid, value):
    """Clé candidate (J06) : fichier versionné distinct de la clé active, chiffré au coffre (vault567) ; elle ne remplace la clé
    active qu'après un test réussi."""
    import uuid
    from . import extensions364 as ext
    from .vault567 import write
    value = str(value or '').strip()
    if not 8 <= len(value) <= 4096 or any(c in value for c in ('\n', '\r', '\x00', ' ', '\t')):
        raise Stop('secret_extension_invalide')
    target = ext._vault_dir(desk) / ('%s.cand-%s.secret' % (ext._identifier(eid), uuid.uuid4().hex[:12]))
    write(target, value)
    return str(target)


def _forget_file(desk, path):
    """Supprime un fichier du coffre des extensions (jamais en dehors)."""
    from pathlib import Path
    from . import extensions364 as ext
    if not path:
        return
    target = Path(path)
    try:
        if target.resolve().parent == ext._vault_dir(desk).resolve() and target.is_file():
            target.unlink()
    except OSError:
        pass


def _save(desk, item):
    item['revision'] = int(item.get('revision') or 0) + 1
    desk.setting('lawve:item:' + item['id'], item)
    desk.c.setdefault('lawve_extensions', {})[item['id']] = item
    return item


def connect(desk, pid, token='', auth='', allow_external=False, revision=None, origine_activation=''):
    """Enregistre (ou met à jour) le connecteur d'un fournisseur du catalogue ; l'adresse reste celle du catalogue.
    5.6.97 (J06) : une nouvelle clé devient une clé CANDIDATE au coffre (fichier versionné) ; la clé active reste en service tant que
    le test de la candidate n'a pas réussi (verify). ``revision`` : contrôle de la révision de la fiche (409 si elle a changé).
    5.6.109 (lot S, F11) : une NOUVELLE source sans clé enregistrée avec l'accord d'usage porte la demande d'activation (``origine_activation`` :
    « catalogue109 » pour la préconfiguration, « utilisateur » sinon) ; l'activation effective attend la qualification automatique
    (``sources_publiques56109``). Une entrée existante garde sa demande, son retrait et leur origine."""
    from . import extensions364 as ext
    p = provider(pid)
    if not p.get('qualified'):
        raise Stop('source_a_verifier')
    auth = str(auth or p['default_auth'])
    if auth not in p['auth']:
        raise Stop('authentification_source_non_prise_en_charge')
    token = str(token or '').strip()
    if token and (len(token) > 4096 or re.search(r'[\s\x00]', token)):
        raise Stop('secret_extension_invalide')
    if token and auth in ('none', 'oauth2'):
        raise Stop('cle_non_attendue')
    eid = item_id(pid)
    previous = _item(desk, pid)
    if auth == 'oauth2' and (previous.get('auth_type') != 'oauth2' or not previous.get('secret_file')):
        raise Stop('source_connexion_par_compte')         # le jeton OAuth vient du parcours oauth_mcp5697, jamais d'un champ
    if revision not in (None, '') and int(revision) != int(previous.get('revision') or 0):
        raise Stop('revision_source_perimee')
    secret_file = str(previous.get('secret_file') or '')
    candidate = dict(previous.get('candidate') or {})
    if token:
        _forget_file(desk, candidate.get('file'))
        candidate = {'file': _vault_candidate(desk, eid, token), 'version': int(previous.get('secret_version') or 0) + 1,
                     'at': datetime.now(timezone.utc).isoformat()}
    if auth == 'bearer' and not secret_file and not candidate.get('file'):
        raise Stop('cle_source_absente')
    if auth == 'none':
        secret_file, candidate = '', {}
    integre = p['transport'] == 'integre'
    now = datetime.now(timezone.utc).isoformat()
    item = {'id': eid, 'kind': 'connector', 'author': 'axiorhub', 'slug': pid, 'provider': pid, 'name': p['name'],
            'source_url': p['help'], 'license': '', 'endpoint': ('integre:' + pid) if integre else ext.validate_endpoint(p['endpoint']),
            'transport': 'integre' if integre else 'streamable_http', 'auth_type': auth, 'secret_file': secret_file,
            'secret_version': int(previous.get('secret_version') or 0), 'candidate': candidate,
            'external_data_allowed': bool(allow_external), 'local_only': integre,
            'purposes': previous.get('purposes') or ['legal_analysis', 'hearing'], 'preferred_tools': dict(p['tools']),
            'enabled': bool(previous.get('enabled')) and bool(allow_external), 'status': previous.get('status') or 'configured',
            'created_at': previous.get('created_at') or now, 'updated_at': now, 'last_test': previous.get('last_test', {}),
            'schema_valide': previous.get('schema_valide', ''), 'revision': int(previous.get('revision') or 0),
            'catalogue_verified_on': VERIFIED_ON_5697, 'oauth': previous.get('oauth') or {}, 'cabinet': _cabinet(desk)}
    if integre:
        item['index_racine'] = _index_racine(desk)
    for cle in ('activation_demandee', 'activation_origine', 'activation_revision', 'qualification56109'):   # 5.6.109 (lot S, F11)
        if cle in previous:
            item[cle] = previous[cle]
    if not previous and auth == 'none' and allow_external:
        item.update(activation_demandee=True, activation_origine=origine_activation or 'utilisateur', activation_revision=1)
    if p.get('category') != 'droit' and not previous.get('purposes'):
        item['purposes'] = [p['category']]   # 5.6.109 : une source de données publiques n'est jamais une source de recherche juridique
    _save(desk, item)
    desk.audit('source_juridique_5632_enregistree', {'provider': pid, 'auth': auth, 'secret_candidate': bool(token),
                                                     'external_data_allowed': bool(allow_external)})
    public = ext._public(item)
    public.pop('candidate', None)
    public['candidate_pending'] = bool(candidate.get('file'))
    return public


# ------------------------------------------------------------------------------------------------ test : initialize puis tools/list
def _empreinte(tools):
    import hashlib
    import json
    canon = sorted(([str(t.get('name', '')), t.get('inputSchema') or t.get('input_schema') or {}] for t in tools if isinstance(t, dict)),
                   key=lambda x: x[0])
    return hashlib.sha256(json.dumps(canon, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _lister(item, appel, max_pages=20):
    """tools/list paginé ; un curseur répété ou une pagination interminable = catalogue incomplet, jamais présenté comme exhaustif."""
    tools, cursor, seen = [], None, set()
    for _ in range(max_pages):
        result = appel(item, 'tools/list', {'cursor': cursor} if cursor else {}) or {}
        rows = result.get('tools', []) if isinstance(result, dict) else None
        if not isinstance(rows, list):
            raise Stop('liste_outils_mcp_invalide')
        tools += [x for x in rows if isinstance(x, dict) and x.get('name')]
        cursor = result.get('nextCursor')
        if not cursor:
            return tools
        if cursor in seen:
            raise Stop('pagination_outils_mcp_incomplete')
        seen.add(cursor)
    raise Stop('pagination_outils_mcp_incomplete')


QUESTIONS_FICTIVES = {'FR': 'responsabilité civile délictuelle', 'UE': 'protection des données personnelles', 'DE-BUND': 'Kaufvertrag',
                      'ES-ETAT': 'fuentes del ordenamiento', 'GB-EAW': 'contract of sale', 'CA-FED': 'interpretation',
                      'CA-QC': 'préjudice', 'ENTREPRISES': '000010017'}
_REFUS = ('http_401', 'http_403', 'erreur_mcp_distante', 'outil_mcp_en_erreur')


def _essai(p, item, profondeur, appel):
    """Premier bouton : initialize puis tools/list (aucun outil exécuté). Second bouton (« complet ») : recherche publique fictive par
    capacité avec l'outil revu, sans donnée du dossier. Résultat conservé capacité par capacité, avec l'empreinte du schéma."""
    from . import mcp5614
    started = datetime.now(timezone.utc)
    try:
        init = appel(item, 'initialize', {'protocolVersion': mcp5614.PROTOCOL, 'capabilities': {}, 'clientInfo': {'name': 'AxiorHub'}}) or {}
        if not isinstance(init, dict) or not init.get('protocolVersion'):
            raise Stop('reponse_mcp_invalide')
        tools = _lister(item, appel)
    except Stop as ex:
        code = str(ex).split(':')[0]
        return {'status': 'error', 'error': code, 'message': 'Test impossible : %s.' % code.replace('_', ' '), 'levels': {'connection': 'error'},
                'capacites': {}, 'profondeur': profondeur}
    interdits = p.get('outils_interdits')
    if interdits:
        tools = [t for t in tools if not re.search(interdits, str(t.get('name', '')))]
    names = {str(t.get('name')) for t in tools}
    capacites = {}
    for cap in p['capabilities']:
        revus = tuple((p.get('outils_revus') or {}).get(cap) or ())
        capacites[cap] = 'outil_non_revu' if not revus else ('outil_present' if all(n in names for n in revus) else 'outil_absent')
    levels = {'connection': 'ok', 'search': 'untested', 'text': 'untested'}
    normalisation = {}
    if profondeur == 'complet':
        question = p.get('question_sonde') or QUESTIONS_FICTIVES.get(p.get('zone_guide', ''), 'question fictive')
        for cap, etat in list(capacites.items()):
            if etat != 'outil_present':
                continue
            tool = next(t for t in tools if t.get('name') == p['outils_revus'][cap][0])
            try:
                args = arguments_avec_fixes(item.get('provider'), tool['name'], mcp5614.search_arguments(tool, question, 3))
                result = appel(item, 'tools/call', {'name': tool['name'], 'arguments': args}) or {}
                if isinstance(result, dict) and result.get('isError'):
                    raise Stop('outil_mcp_en_erreur')
                capacites[cap], normalisation[cap] = _classer_resultat(cap, result)
            except Stop as ex:
                capacites[cap] = 'refuse' if str(ex).split(':')[0] in _REFUS else 'erreur'
        tested = [v for v in capacites.values() if v in ('ok', 'vide', 'refuse', 'erreur', 'indetermine', 'corpus_absent')]
        levels['search'] = ('ok' if 'ok' in tested else 'empty' if 'vide' in tested else 'corpus_absent' if 'corpus_absent' in tested
                            else 'undetermined' if 'indetermine' in tested else 'error' if tested else 'tool_missing')
    return {'status': 'ok', 'message': 'Connexion établie (initialize, puis liste des outils) ; aucune donnée de dossier envoyée.',
            'protocol_version': str(init.get('protocolVersion', ''))[:20], 'server': init.get('serverInfo', {}) if isinstance(init.get('serverInfo'), dict) else {},
            'tools_count': len(tools), 'tools': [str(t.get('name', ''))[:100] for t in tools[:100]],
            'tool_specs': [{'name': str(t.get('name', ''))[:100], 'description': str(t.get('description', ''))[:500],
                            'inputSchema': t.get('inputSchema', {}) if isinstance(t.get('inputSchema', {}), dict) else {}} for t in tools[:100]],
            'schema_sha256': _empreinte(tools), 'capacites': capacites, 'levels': levels, 'profondeur': profondeur,
            'normalisation': normalisation, 'latency_ms': round((datetime.now(timezone.utc) - started).total_seconds() * 1000)}


def _classer_resultat(cap, result):
    """5.6.109 (lot S, F11) : (état de la capacité, détail) d'après une VRAIE réponse de recherche. Données publiques : normaliseur
    data.gouv.fr (texte documentaire, JSON ou contenu structuré), jamais le parseur des décisions. Droit : liste structurée reconnue
    (« ok » ou « vide »), index local absent (« corpus_absent ») ; une réponse non reconnue est « indetermine », jamais un zéro."""
    from . import mcp5614
    if cap == 'donnees_publiques':
        from .sources_publiques56109 import normaliser_datagouv
        n = normaliser_datagouv(result)
        return {'ok': 'ok', 'partiel': 'ok', 'vide': 'vide'}.get(n['etat'], 'indetermine'), {'etat': n['etat'], 'jeux': len(n['jeux'])}
    structure = result.get('structuredContent') if isinstance(result, dict) else None
    if isinstance(structure, dict) and structure.get('statut') == 'index_absent':
        return 'corpus_absent', {'etat': 'corpus_absent'}
    rows = mcp5614.rows_from(result)
    if not rows:   # 5.6.134 (J134-08) : clé refusée ou crédits épuisés annoncés dans une réponse « réussie »
        from .lecture134 import PANNES, erreur
        probleme = erreur(result)
        if probleme in PANNES:
            raise Stop('outil_mcp_en_erreur')
    if rows:
        return 'ok', {'etat': 'ok', 'lignes': len(rows)}
    if isinstance(structure, (dict, list)) or _liste_vide_reconnue(result):
        return 'vide', {'etat': 'vide'}
    return 'indetermine', {'etat': 'indetermine'}


def _liste_vide_reconnue(result):
    """Réponse JSON explicitement vide (liste, ou objet portant une liste de résultats vide) ; un texte libre n'en est jamais une."""
    import json
    from . import mcp5614
    texte = mcp5614.text_from(result).strip()
    if not texte:
        return isinstance(result, dict) and isinstance(result.get('content'), list)   # aucun contenu, réponse bien formée : vide
    try:
        value = json.loads(texte)
    except ValueError:
        return False
    if isinstance(value, list):
        return not value
    return isinstance(value, dict) and any(isinstance(value.get(k), list) and not value[k] for k in ('results', 'items', 'decisions'))


def verify(desk, pid, profondeur='connexion', appel=None):
    """Test séparé de l'activation (J06) : la clé candidate est testée ; succès = publication (version du secret + 1, révision
    contrôlée), échec = la clé active reste. Schéma des outils modifié depuis l'activation = source désactivée, à revalider."""
    from . import extensions364 as ext
    p = provider(pid)
    if not p.get('qualified'):
        raise Stop('source_a_verifier')
    item = _item(desk, pid)
    if not item:
        raise Stop('source_juridique_non_configuree')
    profondeur = 'complet' if profondeur == 'complet' else 'connexion'
    item['cabinet'] = _cabinet(desk)
    if p['transport'] == 'integre':
        item['index_racine'] = _index_racine(desk)
    candidate = item.get('candidate') or {}
    essai = dict(item)
    if candidate.get('file'):
        essai['secret_file'] = candidate['file']
    if essai.get('auth_type') == 'oauth2' and not essai.get('secret_file'):
        raise Stop('reconnexion_oauth_requise')
    if essai.get('auth_type') == 'bearer' and not essai.get('secret_file'):
        raise Stop('cle_source_absente')
    if essai.get('auth_type') == 'oauth2':
        from . import oauth_mcp5697
        essai['secret_file'] = oauth_mcp5697.jeton_valide(desk, pid)
    result = _essai(p, essai, profondeur, appel or ext._mcp_call)
    current = _item(desk, pid)
    if int(current.get('revision') or 0) != int(item.get('revision') or 0):
        if candidate.get('file') and (current.get('candidate') or {}).get('file') != candidate['file']:
            _forget_file(desk, candidate['file'])
        raise Stop('revision_source_perimee')
    now = datetime.now(timezone.utc).isoformat()
    out = {'provider': pid, 'status': result['status'], 'message': result.get('message'), 'levels': result.get('levels') or {},
           'tools_count': result.get('tools_count', 0), 'error': result.get('error', ''), 'capacites': result.get('capacites', {}),
           'profondeur': profondeur}
    if candidate.get('file'):
        if result['status'] != 'ok':
            _forget_file(desk, candidate['file'])
            item['candidate'] = {}
            item['candidate_refusee'] = {'at': now, 'error': result.get('error', '')}
            _save(desk, item)
            desk.audit('source_juridique_5697_cle_refusee', {'provider': pid, 'error': result.get('error', '')})
            out['cle_candidate_refusee'] = True
            out['message'] = 'Nouvelle clé refusée : la clé active reste en service.' if item.get('secret_file') else 'Clé refusée.'
            return out
        old = item.get('secret_file')
        item['secret_file'] = candidate['file']
        item['secret_version'] = int(candidate.get('version') or int(item.get('secret_version') or 0) + 1)
        item['candidate'] = {}
        if old and old != candidate['file']:
            _forget_file(desk, old)
    result['secret_version'] = int(item.get('secret_version') or 0)
    if result['status'] == 'ok' and item.get('enabled') and item.get('schema_valide') and item['schema_valide'] != result.get('schema_sha256'):
        item['enabled'] = False
        item['status'] = 'schema_modifie'
        out['message'] = 'Les outils de la source ont changé depuis l’activation : la source est désactivée, revoyez-la puis réactivez-la.'
        out['schema_modifie'] = True
    elif result['status'] == 'ok':
        item['status'] = 'tested' if not item.get('enabled') else 'enabled'
    item['last_test'] = {**result, 'at': now}
    _save(desk, item)
    desk.audit('test_extension_lawve', {'id': item['id'], 'status': result['status'], 'error': result.get('error', ''),
                                        'secret_version': result['secret_version']})
    out['secret_version'] = result['secret_version']
    return out


def enable(desk, pid, on=True, purposes=None, revision_demande=None):
    """Activation explicite (J06) : choisit l'usage et le droit d'envoyer une requête ; le test seul n'active rien. Exige un test
    réussi avec la version actuelle du secret ; fige l'empreinte du schéma testé (comparée à chaque test suivant)."""
    from . import extensions364 as ext
    p = provider(pid)
    if on:
        if not p.get('qualified'):
            raise Stop('source_a_verifier')
        item = _item(desk, pid)
        if not item:
            raise Stop('source_juridique_non_configuree')
        test = item.get('last_test') or {}
        if (item.get('candidate') or {}).get('file'):
            raise Stop('cle_candidate_a_tester')
        if test.get('status') != 'ok' or int(test.get('secret_version') or 0) != int(item.get('secret_version') or 0):
            raise Stop('test_extension_requis')
        if revision_demande is not None and (not item.get('activation_demandee') or int(item.get('activation_revision') or 0) != int(revision_demande)):
            raise Stop('demande_activation_retiree')   # 5.6.109 : activation automatique : la demande relue doit être celle qui a été qualifiée
        if p.get('category', 'droit') == 'droit':
            usages = [u for u in (purposes or item.get('purposes') or ['legal_analysis', 'hearing']) if u in ('legal_analysis', 'hearing', 'veille')]
            item['purposes'] = usages or ['legal_analysis']
        else:   # 5.6.109 (lot S, F11) : données publiques, entreprises : jamais une source de recherche juridique, même activées
            item['purposes'] = [p['category']]
        item['schema_valide'] = test.get('schema_sha256', '')
        if not item.get('activation_demandee'):   # 5.6.109 : activer à la main vaut demande d'activation de l'utilisateur
            item.update(activation_demandee=True, activation_origine=item.get('activation_origine') or 'utilisateur',
                        activation_revision=int(item.get('activation_revision') or 0) + 1)
        _save(desk, item)
    else:
        item = _item(desk, pid)
        if item:   # 5.6.109 (lot S, F11) : désactiver retire la demande d'activation (choix de l'utilisateur, conservé par toute mise à jour)
            item.update(activation_demandee=False, activation_origine='utilisateur', activation_revision=int(item.get('activation_revision') or 0) + 1)
            _save(desk, item)   # la révision change : une qualification en cours ne peut plus activer
    return ext.set_enabled(desk, item_id(pid), on, reviewed=True)


def enabled_items(desk):
    return [i for i in (desk.c.get('lawve_extensions') or {}).values()
            if isinstance(i, dict) and i.get('kind') == 'connector' and i.get('enabled') and i.get('provider') in PROVIDERS]


def tool_for(item, capability, tools):
    """Outil déclaré par le catalogue pour la capacité, s'il existe réellement dans la liste renvoyée par le serveur."""
    wanted = (item.get('preferred_tools') or {}).get(capability)
    if not wanted and not item.get('preferred_tools'):   # 5.6.134 : connecteur enregistré avant que sa fiche ne déclare ses outils
        wanted = ((PROVIDERS.get(item.get('provider')) or {}).get('tools') or {}).get(capability)
    interdits = (PROVIDERS.get(item.get('provider')) or {}).get('outils_interdits')
    if wanted and not (interdits and re.search(interdits, wanted)):
        for t in tools or ():
            if isinstance(t, dict) and t.get('name') == wanted:
                return t
    return None


def call(item, capability, arguments):
    """Appelle l'outil déclaré pour une capacité (session MCP du registre) ; capacité absente = indisponible, explicitement."""
    from . import extensions364 as ext, mcp5614
    from .bunker56126 import _garde as _bunker126
    if _bunker126():   # 5.6.126 (lot BK) : aucun connecteur en mode Bunker
        raise Stop('mode_bunker')
    session = mcp5614.CallSession(item, ext._mcp_call)
    session.initialize()
    tools = session.list_tools()
    tool = tool_for(item, capability, tools)
    if tool is None:
        raise Stop('capacite_source_indisponible')
    return mcp5614.text_from(session.call_tool(tool['name'], arguments))   # arguments imposés : ajoutés par CallSession.call_tool


def liens_guide():
    """Liens du guide (J06) : ceux des fiches, jamais une liste codée ailleurs ; adresse d'accès sinon aide, HTTPS seulement."""
    out = []
    for p in PROVIDERS.values():
        url = p.get('access_url') or p.get('help') or ''
        if url.startswith('https://'):
            out.append((p['name'], url))
    return tuple(out)
