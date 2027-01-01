"""5.6.134 (J134-25) : la réponse s'affiche pendant que l'IA l'écrit.

Le travail tourne dans un autre processus que l'écran : le texte déjà écrit passe par un petit fichier privé du dossier d'état, un par question, effacé dès que la réponse est
rendue. Ce texte n'est pas la réponse : les contrôles (citations, noms, consignes) passent après, et la réponse contrôlée le remplace. Il n'est donc montré qu'à la personne qui a
posé la question, jamais enregistré dans la discussion, jamais exporté.

``flux_openai`` et ``flux_anthropic`` remettent un flux d'événements sous la forme d'une réponse ordinaire : le reste du programme ne change pas. Un flux coupé n'est jamais un succès."""
import json
import os
import re
import threading
import time
from pathlib import Path

from .common import Stop

DOSSIER = 'ecriture134'
PAS = 0.4                 # secondes entre deux écritures du fichier
PERIME = 3600             # reste d'un travail tué : effacé au suivant
MAXIMUM = 200_000
_REPONSE = re.compile(r'"answer"\s*:\s*"')
_ECHAPPEMENT = re.compile(r'\\(?:u[0-9a-fA-F]{0,3})?\Z')
_local = threading.local()


def _dossier(state_dir):
    return Path(state_dir) / DOSSIER


def _chemin(state_dir, message_id):
    return _dossier(state_dir) / ('%d.json' % int(message_id))


def reponse_partielle(brut):
    """Le début de « answer » dans un objet JSON encore ouvert ; '' tant qu'il n'a pas commencé."""
    m = _REPONSE.search(brut)
    if not m:
        return ''
    suite = brut[m.end():]
    fin = re.match(r'(?:[^"\\]|\\.)*', suite, re.S).group(0)
    fin = _ECHAPPEMENT.sub('', fin)
    if re.search(r'\\u[dD][89abAB][0-9a-fA-F]{2}\Z', fin):      # moitié d'un caractère double
        fin = fin[:-6]
    try:
        return json.loads('"%s"' % fin, strict=False)
    except ValueError:
        return ''


class Suivi:
    """Reçoit les morceaux d'une réponse ; écrit au plus toutes les ``PAS`` secondes. Une écriture impossible ne gêne jamais la réponse."""

    def __init__(self, state_dir, message_id):
        self.chemin, self.retablir = _chemin(state_dir, message_id), None
        self.morceaux, self.dernier = [], 0.0
        try:
            d = _dossier(state_dir)
            d.mkdir(mode=0o700, exist_ok=True)
            for f in d.iterdir():
                if time.time() - f.stat().st_mtime > PERIME:
                    f.unlink()
        except OSError:
            pass

    def debut(self):
        """Nouvel essai (autre modèle, forme refusée) : l'ancien début n'est plus la réponse."""
        self.morceaux, self.dernier, self.retablir = [], 0.0, None

    def __call__(self, morceau):
        self.morceaux.append(str(morceau))
        if time.monotonic() - self.dernier >= PAS:
            self.dernier = time.monotonic()
            self.ecrire()

    def texte(self):
        brut = ''.join(self.morceaux)[:MAXIMUM]
        if self.retablir is not None:      # IA externe : marqueur encore incomplet gardé pour le passage suivant, puis vrais noms
            brut = self.retablir(re.sub(r'\[[^\[\]"]{0,60}\Z', '', brut))
        return self.montrable(reponse_partielle(brut))

    def montrable(self, texte):
        """5.6.135 : aucune règle, aucun délai ni aucun écrit destiné à un tiers avant le contrôle final. La phrase en cours n'est pas encore lisible : elle attend."""
        if _local_retenue():
            return ''
        from .fiabilite135 import verrou_droit
        fin = max((m.end() for m in re.finditer(r'[.!?:;](?=\s)|\n', texte)), default=0)
        return verrou_droit(texte[:fin], ())[0]

    def ecrire(self):
        try:
            texte = self.texte()
            if not texte:
                return
            tmp = self.chemin.with_suffix('.tmp')
            with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
                json.dump({'texte': texte}, f, ensure_ascii=False)
            os.replace(tmp, self.chemin)
        except (OSError, ValueError):      # lu au même instant (Windows) : le passage suivant écrira
            pass

    def fin(self):
        for p in (self.chemin, self.chemin.with_suffix('.tmp')):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass


class suivre:
    """``with suivre(state_dir, message)`` autour de la réponse à une question : le fil courant sait où écrire."""

    def __init__(self, state_dir, message_id):
        self.suivi = Suivi(state_dir, message_id)

    def __enter__(self):
        _local.suivi, _local.retenue = self.suivi, False
        return self.suivi

    def __exit__(self, *_):
        _local.suivi = None
        self.suivi.fin()


class etape:
    """Autour d'un appel au modèle : seule la réponse à la question (étape « chat ») s'affiche, jamais une recherche ou une relecture faite en chemin."""

    def __init__(self, nom):
        self.actif = nom == 'chat'

    def __enter__(self):
        self.avant, _local.actif = getattr(_local, 'actif', False), self.actif

    def __exit__(self, *_):
        _local.actif = self.avant


def retenir(oui=True):
    """La réponse de cette question ne s'affiche qu'une fois contrôlée (question de droit, écrit destiné à un tiers)."""
    _local.retenue = bool(oui)


def _local_retenue():
    return getattr(_local, 'retenue', False)


def courant():
    return getattr(_local, 'suivi', None) if getattr(_local, 'actif', False) else None


def brancher(http, pseudo=None):
    """Avant chaque essai : le transport sait à qui remettre les morceaux (ou à personne). Rend le suivi."""
    suivi = courant()
    if suivi is not None:
        suivi.debut()
        if pseudo is not None:
            suivi.retablir = lambda t: pseudo.restore(t, json_mode=True)
    if http is not None:      # ChatGPT a son propre transport : le suivi lui est remis à part
        http.suivi134 = suivi
    return suivi


# ------------------------------------------------------------------------------------------------ lecture par l'écran
def lire(desk, qui, fil='', travail=''):
    """{'etat', 'texte'} de la dernière question du fil, ou de la question d'un travail. Droits de la discussion ; texte partiel pour son propriétaire seul."""
    from . import historique56109 as H
    from .fils134 import fils
    if travail:
        row = fils(desk).execute("SELECT * FROM assistant_messages WHERE job_id=? AND role='user' ORDER BY id DESC LIMIT 1", (int(travail),)).fetchone()
    else:
        row = fils(desk).execute("SELECT * FROM assistant_messages WHERE thread_id=? AND role='user' ORDER BY id DESC LIMIT 1", (str(fil),)).fetchone()
    if not row:
        raise Stop('introuvable')
    droits = H.charger_fil(desk, qui, row['thread_id'])
    if row['status'] != 'running' or droits['role_acces'] != 'proprietaire':
        return {'etat': str(row['status']), 'texte': ''}
    try:
        texte = json.loads(_chemin(desk.c['state_dir'], row['id']).read_text(encoding='utf-8'))['texte']
    except (OSError, ValueError, KeyError):
        texte = ''
    return {'etat': 'running', 'texte': str(texte)}


# ------------------------------------------------------------------------------------------------ flux d'événements → réponse ordinaire
def _evenement(ligne):
    ligne = ligne.decode('utf-8', 'replace').strip()
    if not ligne.startswith('data:') or ligne[5:].strip() in ('', '[DONE]'):
        return None
    try:
        ev = json.loads(ligne[5:])
    except ValueError:
        raise Stop('json_http_invalide') from None
    if not isinstance(ev, dict):
        raise Stop('json_http_invalide')
    if ev.get('error') or ev.get('type') == 'error':
        raise Stop('generation_ia_incomplete')
    return ev


class flux_openai:
    def __init__(self, suivi):
        self.suivi, self.texte, self.outils, self.fin, self.entete, self.vu = suivi, [], [], None, {}, False

    def __call__(self, ligne):
        ev = _evenement(ligne)
        if ev is None:
            return
        self.vu = True
        self.entete.update({k: v for k, v in ev.items() if k != 'choices' and v is not None})      # « usage » arrive dans le dernier événement
        for choix in (ev.get('choices') or [])[:1]:
            delta = choix.get('delta') or {}
            contenu = delta.get('content')
            if isinstance(contenu, list):
                contenu = ''.join(str(x.get('text') or '') for x in contenu if isinstance(x, dict) and x.get('type') == 'text')
            if contenu:
                self.texte.append(contenu)
                self.suivi(contenu)
            self.outils += delta.get('tool_calls') or []
            self.fin = choix.get('finish_reason') or self.fin

    def resultat(self):
        if not self.fin:
            raise Stop('generation_ia_incomplete')
        return {**self.entete, 'choices': [{'finish_reason': self.fin, 'message': {'role': 'assistant', 'content': ''.join(self.texte), **({'tool_calls': self.outils} if self.outils else {})}}]}


class flux_anthropic:
    def __init__(self, suivi):
        self.suivi, self.blocs, self.message, self.fini, self.vu = suivi, {}, {}, False, False

    def __call__(self, ligne):
        ev = _evenement(ligne)
        if ev is None:
            return
        self.vu, genre = True, ev.get('type')
        if genre == 'message_start':
            self.message = dict(ev.get('message') or {})
        elif genre == 'content_block_start':
            self.blocs[ev.get('index')] = dict(ev.get('content_block') or {})
        elif genre == 'content_block_delta' and (ev.get('delta') or {}).get('type') == 'text_delta':
            bloc = self.blocs.setdefault(ev.get('index'), {'type': 'text'})
            bloc['text'] = str(bloc.get('text') or '') + ev['delta']['text']
            self.suivi(ev['delta']['text'])
        elif genre == 'message_delta':
            self.message.update({k: v for k, v in (ev.get('delta') or {}).items() if v is not None})
            self.message['usage'] = {**(self.message.get('usage') or {}), **(ev.get('usage') or {})}
        elif genre == 'message_stop':
            self.fini = True

    def resultat(self):
        if not self.fini:
            raise Stop('generation_ia_incomplete')
        return {**self.message, 'content': [self.blocs[k] for k in sorted(self.blocs)]}


def appeler(http, chemin, corps):
    """Envoie ``corps`` (déjà contrôlé et figé, « stream » compris) et rend la réponse sous sa forme ordinaire. Un service qui répond d'un bloc est lu d'un bloc."""
    assembleur = (flux_anthropic if chemin.endswith('/messages') else flux_openai)(http.suivi134)
    brut = http.request('POST', http.base + chemin, json.dumps(corps).encode(), {'Content-Type': 'application/json'}, 8_000_000, ligne=assembleur)
    if assembleur.vu:
        return assembleur.resultat()
    try:
        return json.loads(brut)
    except (ValueError, UnicodeError):
        raise Stop('json_http_invalide') from None
