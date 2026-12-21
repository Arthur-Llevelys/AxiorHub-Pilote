"""5.6.128 (P11, décision D3) : lecture fine des tableaux des PDF reçus (décomptes, bordereaux, états de frais) par docling, en local.

Facultatif : docling (licence MIT) n'est pas livré avec AxiorHub ; il s'installe à part, seulement sur un poste qui en a les moyens (mémoire
et processeur, ou carte graphique), avec l'accord de l'avocat ; l'administrateur active ensuite la lecture fine (fichier
``lecture_fine56128.json`` du dossier d'état). Sans docling, sans activation, sur un poste modeste ou en cas d'erreur : la lecture actuelle
seule (texte natif, OCR), sans message d'erreur pour la pièce.

Quand elle est active, la lecture d'un PDF (``documents.extract``) reçoit en plus une section « Tableaux (lecture fine, docling) » : chaque
tableau en Markdown (lignes et colonnes gardées), borné. Tout reste local : docling est appelé hors ligne (``HF_HUB_OFFLINE``), ses modèles
doivent avoir été installés avec lui ; aucun téléchargement n'est lancé par AxiorHub.
"""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading

FICHIER = 'lecture_fine56128.json'
RAM_MIN_GO = 16
COEURS_MIN = 8
MAX_OCTETS = 25_000_000
MAX_TABLEAUX = 30
MAX_CARACTERES = 40_000
DELAI_S = 120
PREFIXE = 'm56128/lecture-fine/'


def docling_present():
    try:
        return importlib.util.find_spec('docling') is not None
    except (ImportError, ValueError):
        return False


def poste():
    try:
        from .ia_locale56108 import _sonde
        s = _sonde()
        cartes = s.get('cartes') or []
        vram = max([float(c.get('vram_go') or c.get('memoire_go') or 0) for c in cartes if isinstance(c, dict)] or [0])
        return {'ram': float(s.get('ram') or 0), 'coeurs': int(s.get('coeurs') or 0), 'vram': vram}
    except Exception:   # noqa: BLE001
        return {'ram': 0.0, 'coeurs': 0, 'vram': 0.0}


def capable(p=None):
    p = p or poste()
    return (p['ram'] >= RAM_MIN_GO and p['coeurs'] >= COEURS_MIN) or (p['ram'] >= RAM_MIN_GO and p['vram'] >= 6)


def _chemin(cfg):
    return Path(str((cfg or {}).get('state_dir') or '.')) / FICHIER


def active(cfg):
    try:
        return bool(json.loads(_chemin(cfg).read_text(encoding='utf-8')).get('actif'))
    except (OSError, ValueError, AttributeError):
        return False


def regler(cfg, actif, owner):
    from .common import Stop, private_json
    if actif and not docling_present():
        raise Stop('docling_absent')
    if actif and not capable():
        raise Stop('poste_insuffisant')
    private_json(_chemin(cfg), {'actif': bool(actif), 'par': str(owner)[:80]})
    return {'message': 'Lecture fine des tableaux activée : les PDF lus ensuite recevront leurs tableaux.' if actif else
            'Lecture fine désactivée : lecture actuelle seule.'}


def _markdown(table, doc):
    for appel in (lambda: table.export_to_markdown(doc=doc), lambda: table.export_to_markdown()):
        try:
            texte = appel()
            if isinstance(texte, str) and texte.strip():
                return texte.strip()
        except TypeError:
            continue
    return ''


def tableaux(raw):
    """Tableaux du PDF en Markdown (liste), lus par docling hors ligne, dans un délai borné ; [] en cas d'absence, d'erreur ou de délai."""
    if not raw or len(raw) > MAX_OCTETS or not docling_present():
        return []
    resultat = []

    def lire():
        os.environ.setdefault('HF_HUB_OFFLINE', '1')            # jamais de téléchargement de modèle pendant la lecture d'une pièce
        from docling.document_converter import DocumentConverter
        with tempfile.TemporaryDirectory(prefix='axiorhub-docling-') as td:
            source = Path(td) / 'piece.pdf'
            source.write_bytes(raw)
            doc = DocumentConverter().convert(str(source)).document
            for t in list(getattr(doc, 'tables', []) or [])[:MAX_TABLEAUX]:
                md = _markdown(t, doc)
                if md:
                    resultat.append(md)
    fil = threading.Thread(target=lambda: _sans_erreur(lire), name='docling56128', daemon=True)
    fil.start()
    fil.join(DELAI_S)
    return list(resultat) if not fil.is_alive() else []


def _sans_erreur(fn):
    try:
        fn()
    except Exception:   # noqa: BLE001 — lecture actuelle seule
        pass


def completer(raw, name, text, cfg):
    """Texte d'un PDF complété par ses tableaux (lecture fine active, docling présent, poste capable) ; sinon le texte inchangé."""
    if not str(name or '').lower().endswith('.pdf') or not active(cfg) or not docling_present():
        return text
    tabs = tableaux(raw)
    if not tabs:
        return text
    bloc, total = [], 0
    for i, t in enumerate(tabs, 1):
        if total + len(t) > MAX_CARACTERES:
            bloc.append('(tableaux suivants non repris : plafond atteint)')
            break
        bloc.append('Tableau %d :\n%s' % (i, t))
        total += len(t)
    return text + '\n\n[Tableaux (lecture fine, docling)]\n' + '\n\n'.join(bloc)


def section_html(desk, prefix, role):
    from html import escape as e
    p = poste()
    present, ok, actif = docling_present(), capable(p), active(desk.c)
    etat = []
    etat.append('docling %s' % ('installé' if present else 'non installé'))
    etat.append('poste %s (%g Go de mémoire, %d cœurs%s)' % ('suffisant' if ok else 'insuffisant', p['ram'], p['coeurs'],
                                                            ', carte %g Go' % p['vram'] if p['vram'] else ''))
    corps = '<p>%s. Lecture fine %s.</p>' % (e(' ; '.join(etat)), 'active' if actif else 'inactive')
    if not present:
        corps += ('<p class="ax-muted">docling (licence MIT, plusieurs gigaoctets avec ses modèles) n’est pas livré avec AxiorHub. Sur un poste '
                  'suffisant (%d Go de mémoire et %d cœurs, ou une carte graphique), l’administrateur peut l’installer dans l’environnement '
                  'Python du service, avec l’accord de l’avocat, puis l’activer ici. Sans lui, la lecture actuelle continue.</p>') % (RAM_MIN_GO, COEURS_MIN)
    if role == 'administrateur' and present and (ok or actif):
        corps += ('<form class="m5-form m5-inline" data-api="%sregler" data-reload="1"><input type="hidden" name="actif" value="%s">'
                  '<button class="ax-btn%s" type="submit">%s</button><p role="status" class="m5-status"></p></form>') % (
            PREFIXE, '0' if actif else '1', ' ghost' if actif else '', 'Désactiver la lecture fine' if actif else 'Activer la lecture fine des tableaux')
    return ('<section class="ax-card" id="lecture56128"><h2>Lecture fine des tableaux (docling)</h2><p class="ax-muted">Décomptes, bordereaux, '
            'états de frais : les tableaux des PDF reçus lus ligne par ligne, en local, en plus de la lecture actuelle.</p>%s</section>') % corps


def allowed(role, method, api):
    return method == 'POST' and str(api or '').split('?', 1)[0] == PREFIXE + 'regler' and role == 'administrateur'


def api(env, desk, auth, prefix, name, args, method):
    from .common import Stop
    from .web567 import actor
    owner, role = actor(env)
    messages = {'docling_absent': 'docling n’est pas installé sur ce poste.', 'poste_insuffisant': 'Poste insuffisant pour la lecture fine (%d Go '
                'de mémoire et %d cœurs, ou une carte graphique).' % (RAM_MIN_GO, COEURS_MIN), 'role_insuffisant': 'Réservé à l’administrateur.'}
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        from .web440 import check_post
        d = check_post(env, auth)
        out = regler(desk.c, str(d.get('actif')) in ('1', 'true', 'on', 'True'), owner)
        desk.audit('lecture_fine56128', {'actif': active(desk.c), 'par': owner})
        return {'status': '200 OK', 'kind': 'application/json; charset=utf-8', 'body': json.dumps(out, ensure_ascii=False),
                'headers': [('Cache-Control', 'private, no-store')]}
    except Stop as ex:
        code = str(ex).split(':')[0]
        return {'status': '403 Forbidden' if code == 'role_insuffisant' else '422 Unprocessable Entity', 'kind': 'application/json; charset=utf-8',
                'body': json.dumps({'error': code, 'message': messages.get(code, code)}, ensure_ascii=False), 'headers': [('Cache-Control', 'private, no-store')]}
