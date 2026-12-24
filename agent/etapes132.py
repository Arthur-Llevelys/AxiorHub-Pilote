"""5.6.132 (lot PM) : les six étapes de la configuration, chacune avec son état constaté, sa date et le geste qui reste à faire.

Tout vient de ce qui est enregistré : la configuration et le dernier contrôle de santé (toutes les 30 minutes environ, ou « Vérifier maintenant »). Une page
qui s'affiche n'interroge aucun serveur. Ce que la machine ne sait pas juger (rôles, signature, portée d'un droit) reste à confirmer par l'avocat.
"""
from datetime import datetime, timedelta, timezone

from .common import Stop

OK, REGLER, DEFAUT, FACULTATIF = 'pret', 'a_regler', 'en_defaut', 'facultatif'
LIBELLES = {OK: 'Prêt', REGLER: 'À régler', DEFAUT: 'À réparer', FACULTATIF: 'Facultatif'}
ANCIEN = timedelta(hours=24)


def _point(etat, constat, rubrique='', valeur=''):
    """``valeur`` : nom, modèle, raison… ce qui ne se traduit pas avec la phrase."""
    return {'etat': etat, 'constat': constat, 'rubrique': rubrique, 'valeur': str(valeur or '')}


def point_html(p):
    from .atelier129 import e
    return '<span>%s</span>%s' % (e(p['constat']), ' <span>%s</span>' % e(p['valeur']) if p['valeur'] else '')


def _sante(desk):
    s = desk.settings('health', {})
    return s if isinstance(s, dict) else {}


def _joint(sante, cle, ok, defaut, rubrique, valeur=''):
    """Dernier contrôle d'une connexion réglée : prêt, à réparer (avec la raison en clair) ou jamais vérifiée."""
    from .erreurs5634 import explain
    code = str(sante.get(cle) or '')
    if not code:
        return _point(REGLER, 'Pas encore vérifié : cliquez sur « Vérifier maintenant ».', rubrique)
    if code == 'ok':
        return _point(OK, ok, rubrique, valeur)
    return _point(DEFAUT, defaut, rubrique, explain(code.split(':')[0]) if code != 'error' else '')


def _cabinet(desk, sante):
    import json
    from .audiences5688 import members
    from .cabinet_profile5689 import _ligne
    data = json.loads(_ligne(desk)['data_json'])
    nom, comptes = str(data.get('nom_cabinet') or '').strip(), len(members(desk))
    return [_point(OK, 'Nom du cabinet :', 'demarrage', nom) if nom else _point(REGLER, 'Le nom du cabinet n’est pas renseigné.', 'demarrage'),
            _point(OK, '%d compte(s) en plus du compte principal.' % comptes if comptes else 'Un seul compte : le vôtre.', 'cabinet')]


def _dossiers(desk, sante):
    from .common import load_matters
    from .index import DocumentIndex
    nc = desk.c.get('nextcloud') or {}
    regle = nc.get('local_path') or nc.get('stockage_cloud') or (nc.get('url') and 'example.com' not in str(nc['url']))
    if not regle:
        return [_point(REGLER, 'Aucun emplacement de dossiers choisi.', 'stockage')]
    out = [_joint(sante, 'nextcloud', 'Vos dossiers sont accessibles.', 'L’emplacement des dossiers ne répond pas.', 'connexions')]
    n = len(load_matters(desk.c))
    index = DocumentIndex(desk.c['state_dir'], rag={'enabled': False})
    try:
        lus, illisibles = index.db.execute("SELECT COALESCE(SUM(error=''),0),COALESCE(SUM(error<>''),0) FROM docs").fetchone()
    finally:
        index.db.close()
    out.append(_point(OK if n else REGLER, '%d dossier(s) suivi(s).' % n if n else 'Aucun dossier suivi pour l’instant.', 'stockage'))
    if n:
        out.append(_point(OK if lus else REGLER, '%d pièce(s) lue(s)%s.' % (lus, (', %d à vérifier' % illisibles) if illisibles else '') if lus else 'Aucune pièce lue : la première lecture se fait en arrière-plan.', 'documents'))
    return out


def _messagerie(desk, sante):
    mail = desk.c.get('mail') or {}
    if not mail.get('host') or 'example.com' in str(mail['host']) or mail.get('enabled', True) is False:
        return [_point(FACULTATIF, 'Aucune boîte reliée. Le reste d’AxiorHub fonctionne sans elle.', 'messagerie')]
    out = [_joint(sante, 'imap', 'La boîte du cabinet est lue.', 'La messagerie ne répond pas.', 'messagerie')]
    out.append(_point(OK, 'Envoi réglé.', 'messagerie') if mail.get('smtp_host') or (desk.c.get('smtp') or {}).get('host') else _point(FACULTATIF, 'Envoi non réglé : les brouillons s’enverront depuis votre messagerie.', 'messagerie'))
    return out


def _ia(desk, sante):
    from . import fiches132
    o = desk.c.get('ollama') or {}
    autres = [k for k, v in (sante.get('ai_providers') or {}).items() if k != 'ollama' and isinstance(v, dict) and v.get('status') == 'ok']
    if not o.get('model') and not autres:
        return [_point(REGLER, 'Aucune IA choisie.', 'ia')]
    out = []
    if o.get('model'):
        p = _joint(sante, 'ollama', 'L’IA locale répond :', 'L’IA locale ne répond pas.', 'ia', o['model'])
        if p['etat'] == DEFAUT and autres:
            p['etat'] = FACULTATIF      # une autre IA répond : le travail n'est pas bloqué
        out.append(p)
        sens = str(sante.get('embeddings') or '')
        if sens == 'ok':
            out.append(_point(OK, 'Recherche par le sens active :', 'ia', (desk.c.get('rag') or {}).get('embedding_model')))
        elif sens not in ('', 'disabled') and p['etat'] == OK:      # l'IA locale répond, mais pas ce modèle : la recherche se rabat sur les mots
            out.append(_point(REGLER, 'La recherche dans les pièces se fait par les mots seuls : le modèle de recherche n’est pas installé. Ouvrez « Configurer l’IA locale » pour le télécharger :', 'ia', (desk.c.get('rag') or {}).get('embedding_model')))
    if autres:
        out.append(_point(OK, 'Autres IA reliées (ce qui part est affiché avant l’envoi) :', 'ia', ', '.join(sorted(autres))))
    out.append(_point(OK, 'Lecture automatique des pièces par l’IA locale activée.') if fiches132.active(desk) else _point(FACULTATIF, 'Lecture automatique des pièces suspendue.'))
    return out


def _automatismes(desk, sante):
    from .arret5643 import _read
    from .blocage5660 import diagnose
    from .reversibilite5688 import apercu
    out = []
    pause = _read(desk.c['state_dir'])[0]
    out.append(_point(REGLER, 'L’IA est en pause : rien ne se prépare en arrière-plan.', 'horaires') if pause else _point(OK, 'Le travail en arrière-plan est actif.', 'routines'))
    blocages = [f['title'] for f in diagnose(desk.db, desk.c['state_dir']) if f['severity'] == 'bloquant']
    if blocages:
        out.append(_point(DEFAUT, blocages[0], 'poste'))
    texte = apercu(desk)
    out.append(_point(OK if texte.startswith('Dernière réussite') else REGLER, 'État des sauvegardes :', 'poste', texte))
    return out


def _droit(desk, sante):
    from . import juridiction56120 as J, packs56121
    code = J.droit_cabinet(desk)
    etat = packs56121.etat(desk, code)
    if not etat.get('valide'):
        return [_point(DEFAUT, 'Les règles de ce droit ne sont pas lisibles :', 'droit', code)]
    nom = ((etat.get('pack') or {}).get('libelles') or {}).get('fr') or code
    return [_point(OK, 'Droit du cabinet :', 'droit', nom)]


CONTROLES = {'cabinet': _cabinet, 'stockage': _dossiers, 'messagerie': _messagerie, 'ia': _ia, 'routines': _automatismes, 'droit': _droit}


def etats(desk, maintenant=None):
    """{étape: {'etat', 'points'}} et la date du dernier contrôle des connexions. Un contrôle impossible n'empêche pas les autres."""
    sante, out = _sante(desk), {}
    for cle, controle in CONTROLES.items():
        try:
            points = controle(desk, sante)
        except Exception:   # noqa: BLE001 — l'étape dit qu'elle n'a pas pu être vérifiée, jamais qu'elle est prête
            if desk.db.in_transaction:
                desk.db.rollback()
            points = [_point(DEFAUT, 'Vérification impossible.', 'poste')]
        presents = {p['etat'] for p in points}
        out[cle] = {'points': points, 'etat': next(x for x in (DEFAUT, REGLER, OK, FACULTATIF) if x in presents)}
    try:
        quand = datetime.fromisoformat(str(sante.get('at') or ''))
        quand = quand if quand.tzinfo else quand.replace(tzinfo=timezone.utc)
    except ValueError:
        quand = None
    maintenant = maintenant or datetime.now(timezone.utc)
    return out, quand, quand is None or maintenant - quand > ANCIEN


def verifier(desk):
    """« Vérifier maintenant » : le contrôle de santé habituel, en tête de file. Aucune IA n'est sollicitée pour rédiger."""
    return desk.enqueue('health', priority=0)


def prochain(etapes):
    """Première étape à réparer, puis première à régler ; None quand tout est prêt."""
    return next((k for x in (DEFAUT, REGLER) for k, v in etapes.items() if v['etat'] == x), None)


def resume_html(desk, prefix):
    """Entrée unique, en tête des Paramètres : où en est la configuration et le geste suivant."""
    from .atelier129 import ROUTE, e
    from .parcours132 import ETAPES, trad
    etapes, quand, ancien = etats(desk)
    prets = sum(1 for v in etapes.values() if v['etat'] in (OK, FACULTATIF))
    suivante = prochain(etapes)
    lignes = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td></tr>' % (
        e(trad(i + 5, titre)), LIBELLES[etapes[k]['etat']], point_html(next(p for p in etapes[k]['points'] if p['etat'] == etapes[k]['etat']))) for i, (titre, k, _, _) in enumerate(ETAPES))
    return ('<section class="p5660-card"><h2>%d étapes prêtes sur 6</h2><table class="p5660-status"><tbody>%s</tbody></table><p class="p5631-guides"><a class="button" href="%s?vue=cabinet132%s">%s</a></p></section>') % (
        prets, lignes, e(prefix + ROUTE), '#etape-' + suivante if suivante else '', 'Reprendre la configuration' if suivante else 'Revoir la configuration')
