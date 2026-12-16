"""5.6.122 (lot HV, HV0.1) : un seul calcul des moteurs permis pour une tâche directe (réponse rapide, rédaction de courriel).

Constat de l'avocat (document « Harvey », 2026-12-14), reproduit sur la 5.6.122 : les sélecteurs de ``reponse_rapide56121`` et de
``redaction56121`` retombaient sur le modèle local quand le fournisseur externe était refusé, et prenaient le local par défaut même quand
le cabinet avait choisi un mode à fournisseur unique (« Abonnement ChatGPT uniquement », « API Mistral uniquement », « API Claude
uniquement ») : l'appel était alors coupé au dernier moment par ``politique5682.gate`` avec une erreur générale.

Règles tenues ici :
- les moteurs permis sont l'intersection du mode du cabinet (``politique5682``), de la politique de données et du dossier
  (``data_policy5689.exiger``) et du choix propre à la fonction ;
- le local n'est retenu que si le mode du cabinet le permet ; un fournisseur externe seulement s'il est permis par ce mode ET admis pour
  ce dossier ;
- choix externe refusé : le local répond (avec l'avis) si le cabinet le permet ; sinon le fournisseur du mode du cabinet, s'il est admis ;
- intersection vide : la demande est SUSPENDUE (``Stop('moteur_aucun_permis')``), rien n'est envoyé, le motif est noté ; jamais de repli
  silencieux ;
- le contrôle est refait au moment de l'appel par ``politique5682.gate`` (dans le processus qui exécute) : un changement de mode entre la
  sélection et l'appel est donc aussi pris en compte.
"""
from .common import Stop


def regle(desk):
    """Politique centrale en vigueur (relue en base) ; None si aucune (règles historiques, tout moteur permis)."""
    from .politique5682 import current
    try:
        return current(desk.c)
    except Exception:   # noqa: BLE001 — illisible : jamais plus large que le local
        return {'mode': 'local', 'fournisseurs': []}


def local_permis(rule):
    from .politique5682 import is_allowed
    return rule is None or is_allowed(rule, 'ollama', 'ollama')


def externe_permis(rule, config, pid):
    from .ai_gateway import provider_registry
    from .politique5682 import is_allowed
    if rule is not None and rule.get('mode') == 'local':
        return False
    p = provider_registry(config).get(pid) or {}
    return rule is None or is_allowed(rule, str(p.get('type') or ''), pid)


def libelle_mode(rule):
    from .politique5682 import LABELS
    return LABELS.get((rule or {}).get('mode') or '', '')


def motif(refus, messages=None):
    from .data_policy5689 import MOTIFS
    code = str(refus).split(':')[0]
    return (MOTIFS.get(code) or (messages or {}).get(code) or code.replace('_', ' ')).rstrip('.')


def selectionner(desk, fonction, choix, owner, role, dossier, config_locale, config_externe, objet='cette demande', messages=None):
    """``choix`` : réglage de la fonction ({'source': 'defaut'|'local'|'externe', 'fournisseur', 'local'}). Rend
    {'source', 'cfg', 'fournisseur', 'note'} ; ``config_locale()`` et ``config_externe(pid)`` construisent les connexions de la fonction.
    Lève ``Stop('moteur_aucun_permis')`` si aucun moteur n'est permis (rien n'est envoyé)."""
    from .data_policy5689 import exiger
    rule = regle(desk)
    refus = []

    def essayer(pid):
        if not externe_permis(rule, desk.c, pid):
            raise Stop('fournisseur_interdit_par_politique')
        ext = config_externe(pid)
        exiger(desk.c, 'llm', pid, finalite=fonction, dossiers=(dossier,) if dossier else (),
               labels=('dossier',) if dossier else (), acteur=owner, role=role)
        return ext

    if choix.get('source') == 'externe' and choix.get('fournisseur'):
        pid = str(choix['fournisseur'])
        try:
            return {'source': 'externe', 'cfg': essayer(pid), 'fournisseur': pid, 'note': ''}
        except Stop as r:
            refus.append((pid, motif(r, messages)))
    if local_permis(rule):
        cfg = config_locale()
        note = ('Modèle externe non utilisé pour %s (%s) : le modèle local répond.' % (objet, refus[0][1])) if refus else ''
        return {'source': 'local', 'cfg': cfg, 'fournisseur': '', 'note': note}
    from .politique5682 import candidates
    for pid in candidates(desk.c, rule):
        if any(pid == x for x, _ in refus):
            continue
        try:
            ext = essayer(pid)
        except Stop as r:
            refus.append((pid, motif(r, messages)))
            continue
        note = ('Mode du cabinet « %s » : le modèle local n’est pas utilisé.' % libelle_mode(rule)) if not refus else (
            'Fournisseur choisi refusé pour %s (%s) ; mode du cabinet « %s » : %s répond.' % (objet, refus[0][1], libelle_mode(rule), pid))
        return {'source': 'externe', 'cfg': ext, 'fournisseur': pid, 'note': note}
    try:
        desk.audit('moteur56122_suspendu', {'fonction': fonction, 'mode': (rule or {}).get('mode', ''), 'dossier': bool(dossier),
                                             'refus': [m for _, m in refus][:4]})
    except Exception:   # noqa: BLE001
        pass
    raise Stop('moteur_aucun_permis')
