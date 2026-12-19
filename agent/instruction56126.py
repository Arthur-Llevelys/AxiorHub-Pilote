"""5.6.126 (lot IU) : une seule zone d'instruction — « Confiez un travail » partout, et « Ce que j'ai fait et pourquoi ».

Le champ unique « Confiez un travail » (``bureau56121.confier``, lot PB) existait sur « Aujourd'hui ». Il est désormais aussi en tête de
la page d'un dossier (le dossier est alors connu : aucune question sur le dossier). AxiorHub choisit le travail, la compétence, le modèle
et les sources, ne demande que ce qui manque, puis dit **ce qu'il a fait et pourquoi** (``expliquer``, repliable à l'écran) :
- le travail retenu et la raison (mots reconnus par le code, jamais par un modèle) ;
- la compétence retenue (celle du cabinet d'abord, sinon une compétence fournie d'un pack activé) et la raison du choix ;
- le modèle : local du cabinet, ou fournisseur d'API annoncé (texte pseudonymisé) ; jamais le nom d'un outil interne ;
- les sources : le dossier désigné ou deviné, ou « sans dossier » ;
- ce qui manque, s'il manque quelque chose (une seule question).
Aucune fonction n'est retirée : les pages et boutons existants restent ; les réglages techniques restent dans leurs pages.
Lecture seule, aucun appel à un modèle ni au réseau.
"""
def expliquer(desk, owner, role, texte, dossier='', intention=''):
    """Liste de phrases courtes (au plus 5), en mots de travail."""
    lignes = []
    from . import bureau56121 as B
    intention = intention or B.detecter(texte)
    raison = ''
    try:
        from .pilote5613 import resolve_intent
        r = resolve_intent(texte, 'auto')
        raison = (r.get('reasons') or [''])[0]
    except Exception:   # noqa: BLE001
        pass
    lignes.append('Travail retenu : %s%s' % (B.LIBELLES.get(intention, 'travail'), (' — ' + raison) if raison else '.'))
    try:
        from .competences5643 import select
        choisies = select(desk, texte, '', owner)
        if choisies:
            from . import competences5632 as C
            noms = []
            for c in choisies:
                try:
                    noms.append('« %s » (%s)' % (C._row(desk, c['id'], c['version'])['name'], c.get('reason') or c.get('mode') or ''))
                except Exception:   # noqa: BLE001
                    continue
            if noms:
                lignes.append('Méthode : ' + ' ; '.join(noms) + '.')
    except Exception:   # noqa: BLE001 — registre des compétences illisible : rien n'est affirmé
        pass
    try:
        from .chaine5689 import destination, modele_pour
        cible, local = destination(modele_pour(desk, dossier, 'assistant'))
        lignes.append('Modèle : modèle local du cabinet (rien ne quitte le cabinet).' if local else
                      'Modèle : fournisseur d’API « %s », texte pseudonymisé avant l’envoi.' % cible)
    except Exception:   # noqa: BLE001
        lignes.append('Modèle : à configurer (Paramètres › IA).')
    if dossier:
        libelle = dossier
        try:
            from .common import load_matters, matter_display
            m = next((x for x in load_matters(desk.c) if str(x.get('id')) == str(dossier)), None)
            if m:
                libelle = matter_display(m)
        except Exception:   # noqa: BLE001
            pass
        lignes.append('Sources : pièces, courriels et faits du dossier « %s ».' % libelle)
    else:
        lignes.append('Sources : dossier deviné d’après la demande, ou demandé s’il y a un doute.')
    return lignes[:5]

