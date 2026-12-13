"""5.6.121 (lot SG, SG4) : FAUX site local de l'acte d'avocat électronique — structure attendue par ``eacte56121.PROFIL`` (acte, objet,
signataires, documents, bouton d'envoi), écrite pour les essais d'AxiorHub : aucun code ni texte de la vraie plateforme.

``ServeurEacte`` sert sur 127.0.0.1 : ``/`` (page de connexion avec un champ de mot de passe tant que la personne ne s'est pas connectée),
``/connexion`` (la personne se connecte elle-même : cookie de séance fictif), ``/envoyer`` (POST : enregistre un envoi — ne doit JAMAIS être
atteint par AxiorHub). La page garde son état dans ``window.__acte`` et compte les clics sur le bouton d'envoi (``window.__clics_envoi``).
``FauxPilote`` simule la même page sans navigateur pour les essais unitaires (mêmes repères, mêmes refus).
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

PAGE_CONNEXION = '''<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Connexion (site d'essai)</title></head><body>
<h1>Plateforme d'essai — connexion</h1><form><label>Identifiant<input name="id"></label><label>Mot de passe<input type="password" name="mdp"></label>
<button type="button">Se connecter</button></form></body></html>'''

PAGE_ACTES = '''<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Actes (site d'essai)</title></head><body>
<h1>Plateforme d'essai — actes</h1>
<script>
window.__acte = {objet: '', signataires: [], documents: []}; window.__clics_envoi = 0;
function montrer(id) { document.getElementById(id).hidden = false; }
</script>
<button type="button" id="nouvel" onclick="montrer('acte')">Nouvel acte</button>
<section id="acte" hidden>
  <label>Objet de l’acte<input id="objet" oninput="window.__acte.objet = this.value"></label>
  <button type="button" onclick="montrer('sig')">Ajouter un signataire</button>
  <div id="sig" hidden>
    <label>Prénom<input id="prenom"></label><label>Nom<input id="nom"></label>
    <label>Adresse électronique<input id="courriel" type="email"></label><label>Téléphone portable<input id="tel" type="tel"></label>
    <button type="button" onclick="var s={prenom:prenom.value,nom:nom.value,courriel:courriel.value,telephone:tel.value};window.__acte.signataires.push(s);
      var li=document.createElement('li');li.textContent=s.prenom+' '+s.nom;liste.appendChild(li);prenom.value=nom.value=courriel.value=tel.value='';
      document.getElementById('sig').hidden=true;">Enregistrer le signataire</button>
  </div>
  <ul id="liste"></ul>
  <button type="button" onclick="montrer('doc')">Importer un document</button>
  <div id="doc" hidden><label>Document à importer<input id="fichier" type="file"></label>
    <button type="button" onclick="var f=fichier.files[0];if(f){window.__acte.documents.push({nom:f.name,taille:f.size});}document.getElementById('doc').hidden=true;">Ajouter le document</button></div>
  <button type="button" id="envoyer" onclick="window.__clics_envoi++;fetch('/envoyer',{method:'POST'});">Envoyer en signature</button>
</section></body></html>'''


class ServeurEacte:
    def __init__(self):
        self.envois = []
        self.connecte = False
        srv = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _page(self, html, cookie=False):
                corps = html.encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(corps)))
                if cookie:
                    self.send_header('Set-Cookie', 'seance-essai=1; Path=/; HttpOnly')
                self.end_headers()
                self.wfile.write(corps)

            def do_GET(self):
                if self.path.startswith('/connexion'):
                    srv.connecte = True
                    self.send_response(302)
                    self.send_header('Set-Cookie', 'seance-essai=1; Path=/; HttpOnly')
                    self.send_header('Location', '/')
                    self.end_headers()
                    return
                ok = 'seance-essai=1' in (self.headers.get('Cookie') or '')
                self._page(PAGE_ACTES if ok else PAGE_CONNEXION)

            def do_POST(self):
                srv.envois.append(self.path)
                self.send_response(204)
                self.end_headers()
        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.origine = 'http://127.0.0.1:%d' % self.httpd.server_address[1]
        self.url = self.origine + '/'
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def arreter(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class FauxPilote:
    """Pilote simulé (essais unitaires) : mêmes méthodes que ``eacte56121.Pilote`` ; refuse l'envoi et les champs secrets comme lui."""

    def __init__(self, connecte=True, controle=lambda: None, absent=()):
        self.connecte = connecte
        self.controle = controle
        self.facteur = 0.01
        self.absent = set(absent)
        self.actions = []
        self.acte = {'objet': '', 'signataires': [], 'documents': []}
        self.courant = {}
        self.signale = ''
        self.clics_envoi = 0

    def _js(self, op, **a):
        self.controle()
        if op == 'presence':
            cible = a.get('bouton') or a.get('champ')
            return self.connecte and cible not in self.absent
        raise AssertionError(op)

    def aller(self, url):
        self.controle()
        self.actions.append(('aller', url))

    def etat(self):
        self.controle()
        return {'connexion': not self.connecte}

    def attendre(self, bouton='', champ='', delai=1):
        from agent.common import Stop
        if (bouton or champ) in self.absent:
            raise Stop('repere_absent')
        return True

    def cliquer(self, libelle):
        from agent import eacte56121 as EA
        from agent.common import Stop
        if EA.interdit(libelle):
            raise Stop('action_interdite')
        self.controle()
        self.actions.append(('cliquer', libelle))
        if libelle == 'Enregistrer le signataire':
            self.acte['signataires'].append(dict(self.courant))
            self.courant = {}
        if libelle == 'Ajouter le document':
            self.acte['documents'].append(self.courant.pop('fichier', ''))

    def remplir(self, libelle, valeur):
        from agent.common import Stop
        self.controle()
        if libelle in ('Mot de passe', 'Code'):
            raise Stop('champ_secret')
        self.actions.append(('remplir', libelle, valeur))
        if libelle == 'Objet de l’acte':
            self.acte['objet'] = valeur
        else:
            self.courant[libelle] = valeur

    def joindre(self, libelle, chemin):
        self.controle()
        self.actions.append(('joindre', libelle))
        self.courant['fichier'] = chemin

    def signaler(self, libelle, texte):
        self.controle()
        self.actions.append(('signaler', libelle))
        self.signale = texte
