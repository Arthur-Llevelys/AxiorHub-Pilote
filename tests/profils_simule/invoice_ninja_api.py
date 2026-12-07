"""5.6.118 (lot D) : API Invoice Ninja FICTIVE (espace ``/api/v1``) pour les essais unitaires et le parcours P118f — 127.0.0.1, port libre,
aucun appel à un vrai compte. Données fictives seulement (SAS KERVILAC, ZORVAL, DURAND, example.test).

Ce que le serveur imite (contrat lu par ``facturation5614.InvoiceNinjaClient``) :
- jeton ``X-API-TOKEN`` exigé (401 sinon) ; ``GET /api/v1/ping`` ;
- clients : liste paginée (``filter`` cherche dans le nom, l'identifiant, le numéro de TVA et les courriels des contacts), lecture, création ;
- devis et factures : création en BROUILLON (``status_id`` « 1 », numéro attribué à l'enregistrement), lecture, liste, montant calculé
  par ligne (quantité × coût, taxe de ligne arrondie au centime) ; ``GET …/<id>/download`` rend le PDF du brouillon (texte lisible) ;
- modes d'essai : ``refus_ecriture`` (403 à toute écriture), ``coupure`` (« clients » ou « quotes » / « invoices » : l'objet est créé puis
  la connexion est coupée SANS réponse — le client ne sait pas si l'écriture a abouti) ;
- routes qui ne doivent JAMAIS être appelées par AxiorHub (envoi, marquage, paiement) : relevées dans ``interdites``.
"""
from decimal import Decimal, ROUND_HALF_UP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from urllib.parse import parse_qs, urlsplit

JETON = 'jeton-fictif-du-banc-invoice-ninja'
INTERDITES = ('/api/v1/emails', '/api/v1/invoices/bulk', '/api/v1/quotes/bulk', '/api/v1/payments')


def _cent(v):
    return Decimal(str(v or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _montant(lignes):
    total = Decimal('0')
    for l in lignes or []:
        base = _cent(l.get('quantity', 1)) * _cent(l.get('cost', 0))
        total += base + (base * _cent(l.get('tax_rate1', 0)) / 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return total.quantize(Decimal('0.01'))


def _euros(d):
    e, c = divmod(int((_cent(d) * 100).to_integral_value()), 100)
    return '{:,}'.format(e).replace(',', ' ') + ',%02d' % c


def pdf_du_brouillon(entite, objet, client):
    """PDF lisible (texte simple) d'un brouillon : numéro, client, lignes, totaux. Produit par l'outil PDF d'AxiorHub (pypdf livré)."""
    from agent.pieces56117 import pdf_texte
    titre = ('Devis ' if entite == 'quotes' else 'Facture ') + str(objet.get('number') or objet['id'])
    blocs = [(True, 16, titre), (False, 11, 'Brouillon — non émis'), (False, 11, 'Client : ' + str(client.get('name') or '')),
             (False, 11, 'Date : ' + str(objet.get('date') or ''))]
    ht = Decimal('0')
    for l in objet.get('line_items') or []:
        base = _cent(l.get('quantity', 1)) * _cent(l.get('cost', 0))
        ht += base
        blocs.append((False, 10, '%s — %s × %s € HT' % (l.get('notes', ''), l.get('quantity', 1), _euros(l.get('cost', 0)))))
    ttc = _cent(objet.get('amount'))
    blocs += [(False, 11, 'Total HT : %s €' % _euros(ht)), (False, 11, 'TVA : %s €' % _euros(ttc - ht)), (True, 12, 'Total TTC : %s €' % _euros(ttc))]
    return pdf_texte(blocs, titre)


class ServeurInvoiceNinja:
    """API simulée ; ``requetes`` : [(méthode, chemin)] ; ``objets`` : {'clients': {...}, 'quotes': {...}, 'invoices': {...}}."""

    def __init__(self, jeton=JETON):
        self.jeton = jeton
        self.requetes, self.interdites = [], []
        self.objets = {'clients': {}, 'quotes': {}, 'invoices': {}}
        self.compteurs = {'clients': 0, 'quotes': 0, 'invoices': 0}
        self.refus_ecriture = False
        self.coupure = set()          # entités dont la PROCHAINE création coupe la connexion après l'enregistrement
        self.pdf_altere = False       # le PDF rendu porte un autre total (contrôle « PDF rouvert »)
        etat = self

        class Gestion(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *_a):
                pass

            def _rendre(self, code, corps, type_='application/json'):
                brut = corps if isinstance(corps, bytes) else json.dumps(corps, ensure_ascii=False).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', type_)
                self.send_header('Content-Length', str(len(brut)))
                self.end_headers()
                self.wfile.write(brut)

            def _jeton(self):
                if self.headers.get('X-API-TOKEN') != etat.jeton:
                    self._rendre(401, {'message': 'Invalid token'})
                    return False
                return True

            def _parties(self):
                p = urlsplit(self.path)
                return p.path.rstrip('/'), {k: v[0] for k, v in parse_qs(p.query).items()}

            def do_GET(self):
                chemin, q = self._parties()
                etat.requetes.append(('GET', chemin))
                if not self._jeton():
                    return
                if chemin == '/api/v1/ping':
                    return self._rendre(200, {'company_name': 'Cabinet fictif', 'user_name': 'banc'})
                morceaux = chemin.split('/')[3:]
                if not morceaux or morceaux[0] not in etat.objets:
                    return self._rendre(404, {'message': 'introuvable'})
                entite = morceaux[0]
                if len(morceaux) == 1:
                    lignes = list(etat.objets[entite].values())
                    filtre = str(q.get('filter') or '').casefold()
                    if filtre:
                        def cherche(o):
                            champs = [o.get('name'), o.get('id_number'), o.get('vat_number'), o.get('number')] + \
                                     [c.get('email') for c in o.get('contacts') or []]
                            return any(filtre in str(x or '').casefold() for x in champs)
                        lignes = [o for o in lignes if cherche(o)]
                    par_page, page = int(q.get('per_page') or 20), int(q.get('page') or 1)
                    total_pages = max(1, -(-len(lignes) // par_page))
                    return self._rendre(200, {'data': lignes[(page - 1) * par_page: page * par_page],
                                              'meta': {'pagination': {'total_pages': total_pages, 'current_page': page}}})
                objet = etat.objets[entite].get(morceaux[1])
                if objet is None:
                    return self._rendre(404, {'message': 'introuvable'})
                if len(morceaux) == 3 and morceaux[2] == 'download' and entite in ('quotes', 'invoices'):
                    vu = dict(objet)
                    if etat.pdf_altere:
                        vu['amount'] = str(_cent(vu['amount']) + 1)
                    return self._rendre(200, pdf_du_brouillon(entite, vu, etat.objets['clients'].get(objet['client_id'], {})), 'application/pdf')
                if len(morceaux) == 2:
                    return self._rendre(200, {'data': objet})
                return self._rendre(404, {'message': 'introuvable'})

            def do_PUT(self):
                return self.do_POST()

            def do_POST(self):
                chemin, _q = self._parties()
                n = int(self.headers.get('Content-Length') or 0)
                brut = self.rfile.read(min(n, 2_000_000))
                etat.requetes.append((self.command, chemin))
                if any(chemin.startswith(x) for x in INTERDITES):
                    etat.interdites.append(chemin)
                    return self._rendre(200, {'data': {'id': 'jamais'}})
                if not self._jeton():
                    return
                if etat.refus_ecriture:
                    return self._rendre(403, {'message': 'This action is unauthorized.'})
                morceaux = chemin.split('/')[3:]
                if self.command != 'POST' or len(morceaux) != 1 or morceaux[0] not in etat.objets:
                    return self._rendre(404, {'message': 'introuvable'})
                entite = morceaux[0]
                try:
                    corps = json.loads(brut.decode('utf-8') or '{}')
                except ValueError:
                    return self._rendre(422, {'message': 'json'})
                etat.compteurs[entite] += 1
                n = etat.compteurs[entite]
                objet = dict(corps)
                objet['id'] = {'clients': 'cli', 'quotes': 'dev', 'invoices': 'fac'}[entite] + '%04d' % n
                if entite == 'clients':
                    objet['contacts'] = [dict(c, id='ct%04d' % n) for c in corps.get('contacts') or []]
                else:
                    if objet.get('client_id') not in etat.objets['clients']:
                        etat.compteurs[entite] -= 1
                        return self._rendre(422, {'message': 'client_id', 'errors': {'client_id': ['inconnu']}})
                    objet['number'] = ('D-2026-%04d' if entite == 'quotes' else 'F-2026-%04d') % n
                    objet['status_id'] = '1'
                    objet['amount'] = str(_montant(corps.get('line_items')))
                    objet['balance'] = objet['amount']
                    objet['line_items'] = [dict(l) for l in corps.get('line_items') or []]
                etat.objets[entite][objet['id']] = objet
                if entite in etat.coupure:          # enregistré, mais la réponse n'arrive jamais
                    etat.coupure.discard(entite)
                    self.close_connection = True
                    try:
                        self.connection.shutdown(2)
                    except OSError:
                        pass
                    return None
                return self._rendre(200, {'data': objet})

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.serveur.daemon_threads = True
        self.url = 'http://127.0.0.1:%d' % self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True).start()

    def ecritures(self):
        return [(m, c) for m, c in self.requetes if m in ('POST', 'PUT', 'DELETE')]

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()
