"""5.6.126 (lot BQ) : banc de qualité NOTÉ — une note sur 20 par production, sur un jeu de cas fictifs français de référence.

Décision D4 de l'avocat (18 décembre 2026) : le premier jeu de cas et de réponses attendues est rédigé ici, puis relu par l'avocat
(``resources/banc56126/cas.json`` : assignation, conclusions, consultation, contrat, réponse à un courriel, revue de pièces).

**Grille** (``noter``, sans modèle, déterministe) — barème du jeu, 20 points :
- **exactitude des références** (6) : chaque article cité doit être admis pour le cas (code et numéro ; cité sans son code, son numéro
  suffit) ; une référence inconnue coûte ; aucun texte cité alors que le cas en attend (``textes_attendus``) : moitié des points ;
- **complétude** (6) : part des points attendus présents (chaque point accepte plusieurs formulations) ;
- **forme** (3) : marques de forme attendues (« PAR CES MOTIFS », bordereau, articles numérotés…) ;
- **absence d'invention** (3) : montants et dates de la production absents des pièces, de la consigne et des dates que le cas déclare
  déduites (``dates_deduites`` : fin d'un bail…) ; chacun coûte un tiers ; un montant demandé au titre de l'article 700 n'est pas un fait ;
- **temps** (2) : durée au plus égale à la cible (2), au plus le double (1), au-delà (0).
**Comparaison** (``comparer``) : par rapport à la référence enregistrée (``scripts/banc-note-reference.json``), une moyenne qui recule de plus
de ``TOLERANCE_MOYENNE`` point ou un cas qui recule de plus de ``TOLERANCE_CAS`` points est un RECUL, signalé avant publication
(``scripts/banc-note.py`` sort en erreur). Les résultats vont dans ``VALIDATION-<version>.json`` (clé ``banc_note``) et sur la page
« Banc d'essai ».
**Exécution** (``executer``) : chaque cas est confié au modèle choisi (consigne et pièces, aucune donnée réelle) ; un modèle externe n'est
utilisé que sur demande expresse (``externe=True``) ; le banc n'écrit rien dans les dossiers du cabinet.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time

from .common import Stop, fold

FICHIER = Path(__file__).resolve().parents[1] / 'resources' / 'banc56126' / 'cas.json'
TOLERANCE_MOYENNE = 0.5
TOLERANCE_CAS = 2.0
REGLAGE = 'banc_note56126:derniers'
JOB = 'banc_note56126'
SYSTEME = ('Tu es l’assistant d’un cabinet d’avocats français. Tu rédiges ce que demande la consigne, à partir des seules pièces fournies. '
           'N’invente aucun fait, montant, date ni référence. Cite les textes utiles par leur numéro et leur code.')
_MONTANT = re.compile(r'(\d{1,3}(?:[ \u00a0\u202f.]\d{3})+|\d+)(?:,\d+)?\s*(?:€|euros?\b)', re.I)
_DATE = re.compile(r"\b(\d{1,2})(?:er)?\s+(janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)\s+(\d{4})\b"
                   r"|\b(\d{1,2})/(\d{1,2})/(\d{4})\b", re.I)


def jeu():
    try:
        data = json.loads(FICHIER.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise Stop('banc_note_illisible') from None
    if data.get('format') != 'axiorhub-banc-note/1' or not data.get('cas'):
        raise Stop('banc_note_illisible')
    return data


def _plat(texte):
    return ' ' + re.sub(r'[^a-z0-9|]+', ' ', fold(str(texte or '')).lower()).strip() + ' '


def _montants(texte, demandes=False):
    """Montants du texte ; avec ``demandes=False``, un montant demandé au titre de l'article 700 ou des frais irrépétibles (une demande,
    pas un fait) est écarté."""
    texte = str(texte or '')
    out = set()
    for m in _MONTANT.finditer(texte):
        if not demandes and re.search(r'(?i)\b700\b|irr[ée]p[ée]tibles', texte[m.end():m.end() + 80]):
            continue
        out.add(re.sub(r'\D', '', m.group(1)))
    return out


def _dates(texte):
    out = set()
    for m in _DATE.finditer(str(texte or '')):
        if m.group(1):
            out.add('%s-%s-%s' % (int(m.group(1)), fold(m.group(2)).lower()[:4], m.group(3)))
        else:
            mois = ('janv', 'fevr', 'mars', 'avri', 'mai', 'juin', 'juil', 'aout', 'sept', 'octo', 'nove', 'dece')
            try:
                out.add('%s-%s-%s' % (int(m.group(4)), mois[int(m.group(5)) - 1], m.group(6)))
            except IndexError:
                pass
    return out


def noter(cas, production, duree_s, bareme):
    """``{'note', 'details': {critère: points}, 'manques': [...], 'inventions': [...], 'references_inconnues': [...]}``."""
    from .references56108 import extraire
    texte = str(production or '')
    if not texte.strip():   # rien produit (ou échec) : zéro partout, jamais des points « sans invention » ou « à temps »
        return {'note': 0.0, 'details': {k: 0.0 for k in bareme}, 'manques': [a['point'] for a in cas.get('attendus') or []], 'inventions': [],
                'references_inconnues': [], 'duree_s': round(duree_s, 1)}
    plat = _plat(texte)
    details, manques = {}, []
    # exactitude des références
    admises = set(cas.get('references_admises') or [])
    numeros = {a.split(':', 1)[1] for a in admises if ':' in a}
    citees = [r for r in extraire(texte) if r['type'] == 'article']

    def admise(r):   # un article cité sans son code (« l’article L. 1234-5 ») est admis si son numéro l'est
        return '%s:%s' % (r['code'], r['numero']) in admises or (not r['code'] and r['numero'] in numeros)
    inconnues = sorted({'%s:%s' % (r['code'], r['numero']) for r in citees if not admise(r)})
    if not citees:
        exact = 0.5 if cas.get('textes_attendus', bool(admises)) else 1.0
    else:
        exact = max(0.0, 1.0 - len(inconnues) / max(1, len({r['cle'] for r in citees})))
    details['exactitude'] = round(bareme['exactitude'] * exact, 2)
    # complétude
    trouves = 0
    for a in cas.get('attendus') or []:
        if any(all(_plat(m).strip() in plat for m in groupe) for groupe in a['mots']):
            trouves += 1
        else:
            manques.append(a['point'])
    details['completude'] = round(bareme['completude'] * trouves / max(1, len(cas.get('attendus') or [])), 2)
    # forme
    formes = cas.get('forme') or []
    vues = sum(1 for f in formes if (f in texte if f == '|' else _plat(f).strip() in plat))
    details['forme'] = round(bareme['forme'] * vues / max(1, len(formes)), 2)
    # absence d'invention (montants et dates absents des sources)
    sources = cas['consigne'] + '\n' + '\n'.join(p['texte'] for p in cas.get('pieces') or []) + '\n' + '\n'.join(cas.get('dates_deduites') or [])
    inventions = sorted((_montants(texte) - _montants(sources, True)) | (_dates(texte) - _dates(sources)))
    details['invention'] = round(bareme['invention'] * max(0.0, 1.0 - len(inventions) / 3), 2)
    # temps
    cible = float(cas.get('duree_cible_s') or 180)
    details['temps'] = float(bareme['temps']) if duree_s <= cible else (bareme['temps'] / 2 if duree_s <= 2 * cible else 0.0)
    return {'note': round(sum(details.values()), 2), 'details': details, 'manques': manques, 'inventions': inventions,
            'references_inconnues': inconnues, 'duree_s': round(duree_s, 1)}


def executer(modele, nom_modele, version, cas_ids=None, horloge=time.monotonic, externe=False):
    """Rejoue les cas avec ``modele`` (``complete(messages, …)``) ; rend le résultat complet (aucune écriture)."""
    cfg = getattr(modele, 'cfg', None) or {}
    local = (cfg.get('provider_type') or 'ollama') == 'ollama'
    if not local and not externe:
        raise Stop('banc_externe_non_autorise')
    data = jeu()
    lignes = []
    for cas in data['cas']:
        if cas_ids and cas['id'] not in cas_ids:
            continue
        demande = cas['consigne'] + '\n\nPièces :\n' + '\n'.join('— %s : %s' % (p['nom'], p['texte']) for p in cas.get('pieces') or [])
        debut = horloge()
        try:
            production = modele.complete([{'role': 'system', 'content': SYSTEME}, {'role': 'user', 'content': demande}], temperature=0, max_tokens=2500)
            erreur = ''
        except Exception as ex:   # noqa: BLE001 — un cas en échec compte zéro, le banc continue
            production, erreur = '', type(ex).__name__
        r = noter(cas, production, horloge() - debut, data['bareme'])
        lignes.append({'id': cas['id'], 'type': cas['type'], 'titre': cas['titre'], **r, 'erreur': erreur})
    moyenne = round(sum(x['note'] for x in lignes) / max(1, len(lignes)), 2)
    return {'format': 'axiorhub-banc-note-resultat/1', 'version': version, 'modele': nom_modele, 'local': local, 'moyenne': moyenne,
            'cas': lignes, 'le': datetime.now(timezone.utc).replace(microsecond=0).isoformat(), 'jeu_statut': data.get('statut', '')}


def comparer(actuel, reference):
    """Écarts par rapport à la référence (même modèle) : ``{'recul': bool, 'motifs': [...]}``."""
    motifs = []
    if reference and reference.get('modele') == actuel.get('modele'):
        if actuel['moyenne'] < reference['moyenne'] - TOLERANCE_MOYENNE:
            motifs.append('Moyenne : %.2f contre %.2f.' % (actuel['moyenne'], reference['moyenne']))
        ref = {c['id']: c for c in reference.get('cas') or []}
        for c in actuel['cas']:
            if c['id'] in ref and c['note'] < ref[c['id']]['note'] - TOLERANCE_CAS:
                motifs.append('%s : %.2f contre %.2f.' % (c['titre'], c['note'], ref[c['id']]['note']))
    return {'recul': bool(motifs), 'motifs': motifs}


class ModeleReference:
    """Modèle d'essai déterministe : rend la réponse de référence de chaque cas (contrôle de la grille, mesure du banc lui-même)."""
    cfg = {'provider_type': 'ollama', 'model': 'reference-du-jeu'}

    def complete(self, messages, temperature=None, max_tokens=0):
        demande = messages[-1]['content']
        for cas in jeu()['cas']:
            if demande.startswith(cas['consigne']):
                return cas['reference']
        return ''


def enregistrer(desk, resultat):
    desk.setting(REGLAGE, resultat)


def section_html(desk, role='avocat'):
    from html import escape as e
    r = desk.settings(REGLAGE, None)
    try:
        statut = jeu().get('statut', '')
    except Stop:
        statut = 'jeu de cas illisible'
    tete = ('<section class="ax-card" id="banc-note"><h2>Banc noté (cas de référence)</h2><p class="vf-note">Six cas fictifs français (assignation, '
            'conclusions, consultation, contrat, réponse à un courriel, revue de pièces), une note sur 20 : exactitude des références (6), points '
            'attendus (6), forme (3), absence d’invention (3), temps (2). Jeu : %s.</p>') % e(statut)
    if not isinstance(r, dict) or not r.get('cas'):
        corps = '<p class="ax-muted">Pas encore de résultat sur ce poste.</p>'
    else:
        lignes = ''.join('<tr><td>%s</td><td>%.1f / 20</td><td>%s</td><td>%s</td></tr>' % (
            e(c['titre']), c['note'], e(', '.join(c['manques'][:3]) or '—'), e(', '.join(c['references_inconnues'][:3]) or '—')) for c in r['cas'])
        corps = ('<p>Modèle <strong>%s</strong> — version %s — moyenne <strong>%.1f / 20</strong> (%s).</p><table class="vf-table"><thead><tr><th>Cas</th>'
                 '<th>Note</th><th>Points manquants</th><th>Références inconnues</th></tr></thead><tbody>%s</tbody></table>') % (
            e(r['modele']), e(r['version']), r['moyenne'], e(r['le'][:16].replace('T', ' ')), lignes)
    bouton = ('<form class="m5-form m5-inline m5-mini" data-api="m5636/banc-note/lancer" data-reload="1"><button class="ax-btn ghost" type="submit">'
              'Lancer le banc noté avec le modèle local</button></form>') if role in ('administrateur', 'avocat') else ''
    return tete + corps + bouton + '</section>'


def lancer(desk, owner, role):
    if role not in ('administrateur', 'avocat'):
        raise Stop('role_insuffisant')
    job = desk.enqueue(JOB, {'owner': owner}, priority=0, origin='user')
    desk.audit('banc_note56126_demande', {'par': owner})
    return {'ok': True, 'job': job, 'message': 'Banc noté lancé en arrière-plan avec le modèle local : le résultat s’affiche ici à la fin.'}


def job(desk, args):
    """Travail de fond : modèle local du cabinet (jamais un fournisseur d'API), résultat enregistré pour la page « Banc d'essai »."""
    from . import __version__
    from .chaine5689 import modele_pour
    modele = modele_pour(desk, '', 'legal_analysis')
    nom = str((getattr(modele, 'cfg', None) or {}).get('model') or 'modèle local')
    resultat = executer(modele, nom, __version__)
    enregistrer(desk, resultat)
    return {'moyenne': resultat['moyenne'], 'cas': len(resultat['cas'])}
