"""5.6.119 (lot D, D2) : FAUX serveur MCP « LegalMCP » sur l'entrée et la sortie standard, pour les essais seulement.

Lancé par le transport stdio d'AxiorHub (``legalmcp56119.TransportStdio``) à la place du vrai logiciel (jamais installé ni exécuté ici).
Arguments : ``<journal> <mode>``. Le journal (JSON par ligne) reçoit les NOMS des variables d'environnement reçues (jamais leur valeur, sauf
une marque « jeton fictif reconnu ») et chaque appel (méthode, outil, arguments). Modes :
- ``normal`` : 18 outils (8 CourtListener, 7 Clio, 3 PACER) ; ``search_case_law`` rend trois décisions fictives ;
- ``invalide`` : ``search_case_law`` rend une forme inattendue ;
- ``muet`` : le processus se termine sans répondre ;
- ``bavard`` : une ligne de texte non JSON et une notification précèdent chaque réponse.
Données fictives seulement (DURAND, MARTIN, ZORVAL).
"""
import json
import os
import sys

JETON_CL = 'cl-jeton-fictif-legalmcp-0001'


def _outil(nom, props, requis=None):
    return {'name': nom, 'description': 'outil fictif ' + nom,
            'inputSchema': {'type': 'object', 'properties': {k: {'type': v} for k, v in props.items()}, 'required': list(requis or list(props)[:1])}}


OUTILS = ([_outil('search_case_law', {'query': 'string', 'court': 'string', 'limit': 'integer'}), _outil('get_case_details', {'cluster_id': 'integer'}),
           _outil('get_case_record', {'docket_id': 'integer'}), _outil('find_citing_cases', {'cluster_id': 'integer'}),
           _outil('find_cited_cases', {'cluster_id': 'integer'}), _outil('parse_legal_citations', {'text': 'string'}),
           _outil('list_available_courts', {}, []), _outil('list_reporter_abbreviations', {}, [])]
          + [_outil(n, {'query': 'string'}) for n in ('search_clients', 'search_matters', 'get_matter_details', 'get_time_entries', 'get_matter_tasks',
                                                       'get_matter_documents', 'get_calendar')]
          + [_outil(n, {'case_number': 'string'}) for n in ('search_federal_cases', 'get_federal_case', 'get_court_filings')])
DECISIONS = [{'cluster_id': 501, 'case_name': 'Durand v. Martin', 'date_filed': '2020-01-02', 'court': 'scotus', 'citation': ['1 U.S. 1'],
              'url': 'https://www.courtlistener.com/opinion/501/durand-v-martin/'},
             {'cluster_id': 777, 'case_name': 'Zorval v. Durand', 'date_filed': '2019-05-06', 'court': 'ca9', 'citation': ['2 F.3d 3'],
              'absolute_url': '/opinion/777/zorval-v-durand/'},
             {'cluster_id': 900, 'case_name': 'Martin v. Zorval', 'date_filed': '2018-03-04', 'court': 'ca2', 'citation': ['5 F.4th 6'],
              'absolute_url': '/opinion/900/martin-v-zorval/'}]


def main():
    journal, mode = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else 'normal')

    def noter(**ligne):
        with open(journal, 'a', encoding='utf-8') as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + '\n')

    noter(evenement='demarrage', variables=sorted(k for k in os.environ if k.isupper()), jeton_cl=os.environ.get('COURTLISTENER_TOKEN') == JETON_CL,
          clio='CLIO_TOKEN' in os.environ, pacer=any(k.startswith('PACER') for k in os.environ))
    if mode == 'muet':
        return

    def repondre(message):
        if mode == 'bavard':
            sys.stdout.write('demarrage du serveur fictif\n')
            sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'method': 'notifications/message', 'params': {'level': 'info'}}) + '\n')
        sys.stdout.write(json.dumps(message, ensure_ascii=False) + '\n')
        sys.stdout.flush()

    for ligne in sys.stdin:
        try:
            m = json.loads(ligne)
        except ValueError:
            continue
        methode, ident = m.get('method'), m.get('id')
        if ident is None:
            noter(evenement='notification', methode=methode)
            continue
        if methode == 'initialize':
            repondre({'jsonrpc': '2.0', 'id': ident, 'result': {'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}},
                                                                 'serverInfo': {'name': 'legal-mcp (fictif)', 'version': '0.1.0-fictif'}}})
        elif methode == 'tools/list':
            repondre({'jsonrpc': '2.0', 'id': ident, 'result': {'tools': OUTILS}})
        elif methode == 'tools/call':
            p = m.get('params') or {}
            noter(evenement='appel', outil=p.get('name'), arguments=p.get('arguments'))
            if p.get('name') == 'search_case_law':
                donnees = {'count': 3, 'resultats_inattendus': True} if mode == 'invalide' else {'count': len(DECISIONS), 'results': DECISIONS}
                repondre({'jsonrpc': '2.0', 'id': ident, 'result': {'content': [{'type': 'text', 'text': json.dumps(donnees)}], 'isError': False}})
            elif p.get('name') == 'get_case_details':
                repondre({'jsonrpc': '2.0', 'id': ident, 'result': {'structuredContent': {'cluster_id': 501, 'plain_text': 'Opinion text (fictive).'},
                                                                     'content': [], 'isError': False}})
            else:
                repondre({'jsonrpc': '2.0', 'id': ident, 'result': {'content': [{'type': 'text', 'text': '{}'}], 'isError': False}})
        else:
            repondre({'jsonrpc': '2.0', 'id': ident, 'error': {'code': -32601, 'message': 'methode inconnue'}})


if __name__ == '__main__':
    main()
