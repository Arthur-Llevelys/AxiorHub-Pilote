from html import escape
import json
import re


EXAMPLES = {
    '/taches': ['Priorise mes tâches de la semaine et signale les blocages.', 'Prépare les éléments nécessaires pour cette tâche.'],
    '/agenda': ['Prépare mes rendez-vous des sept prochains jours.', 'Repère les échéances sans dossier associé.'],
    '/mail': ['Résume ce courriel et propose les prochaines actions.', 'Prépare un projet de réponse prudent à relire.'],
    '/audiences-word': ['Prépare une trame de plaidoirie à partir des dernières conclusions.', 'Compare nos demandes avec celles de la partie adverse.'],
    '/qualite': ['Explique les principaux motifs d’échec et propose trois corrections.', 'Quels contrôles sont indisponibles ou incomplets ?'],
    '/regles': ['Propose une règle de tri sans l’enregistrer.', 'Explique les effets des règles actives.'],
    '/mcp': ['Quels connecteurs sont actifs et pour quelles fonctions ?', 'Quels connecteurs doivent être testés ?'],
}


def _actions_ia():
    """5.6.89 : drapeau ``actions_ia``. Illisible : le panneau reste celui d'avant."""
    try:
        from .shell501 import drapeaux
        return bool(drapeaux().get('actions_ia'))
    except Exception:   # noqa: BLE001 — l'assistant s'affiche toujours
        return False


def _fonction_page(path):
    """Fonction de la page réellement affichée, onglet compris ; à défaut, celle de l'entrée de menu active."""
    from urllib.parse import parse_qsl
    from .fonctions5631 import FUNCTIONS, for_path
    from .shell501 import _ctx
    chemin = getattr(_ctx, 'chemin', '') or path
    args = getattr(_ctx, 'args', None) or {}
    for row in FUNCTIONS:
        base, _, requete = row[2].partition('?')
        if requete and base == chemin and all(args.get(k) == v for k, v in parse_qsl(requete)):
            return row[0]
    return for_path(chemin, args) or for_path(path, args)


def _contexte_page(path, selected_matter):
    """5.6.96 (I04) : dossier et courriel réellement repris par l'assistant sur cette page, tels que v567.js les lit (paramètres visibles de
    l'adresse) ; le serveur revalide tout à l'envoi (droits, dossier réservé)."""
    try:
        from .shell501 import _ctx
        args = getattr(_ctx, 'args', None) or {}
        chemin = getattr(_ctx, 'chemin', '') or path   # 5.6.113 : adresse réellement servie (la page d'un dossier est rangée sous « Dossiers »)
    except Exception:   # noqa: BLE001 — hors requête : aucun contexte
        args, chemin = {}, path
    pages = ('/matter', '/fiche', '/chronologie', '/dossier')
    dossier = selected_matter or str(args.get('matter') or '') or (str(args.get('id') or '') if path in pages or chemin in pages else '')
    courriel = bool(re.fullmatch(r'[0-9a-f]{64}', str(args.get('key') or '')))
    return dossier, courriel


# 5.6.96 (U06) : pages dont les scripts reprennent la liste des dossiers du volet pour leurs propres choix (v568.js : engagements ;
# rules568.js : reprises des agents documentaires) : la liste complète y reste rendue, comme avant.
LISTE_COMPLETE = ('/engagements', '/agents-documents')


# 5.6.119 (lot V) : rangée d'envoi en icônes (SVG en ligne, traits en currentColor, aucune police d'icônes ni dépendance externe) ; chaque
# bouton porte un aria-label et un title complets. Le trombone est commun aux pièces jointes (documents, image).
_TROMBONE = '<path d="M5 9v7.5a2.5 2.5 0 0 0 5 0V7a1.5 1.5 0 0 0-3 0v8.5"/>'
ICONE_DOCUMENTS = ('<svg class="v119-ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.7" '
                   'stroke-linecap="round" stroke-linejoin="round">' + _TROMBONE + '<path d="M12 4h5l4 4v12h-9z"/><path d="M17 4v4h4"/><path d="M14.5 13h4M14.5 16h4"/></svg>')
ICONE_IMAGE = ('<svg class="v119-ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.7" '
               'stroke-linecap="round" stroke-linejoin="round">' + _TROMBONE + '<rect x="12" y="6" width="9.5" height="12" rx="1.5"/><circle cx="15.2" cy="9.6" r="1.1"/>'
               '<path d="M12 16l3-3 2.2 2.2 1.4-1.4 2.9 2.9"/></svg>')
ICONE_GENERAL = ('<svg class="v119-ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.7" '
                 'stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17"/><path d="M12 3.5c2.6 2.4 3.6 5.3 3.6 8.5s-1 6.1-3.6 8.5"/>'
                 '<path d="M12 3.5C9.4 5.9 8.4 8.8 8.4 12s1 6.1 3.6 8.5"/></svg>')
ICONE_ENVOYER = ('<svg class="v119-ico v119-fleche" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="2.2" '
                 'stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5"/><path d="M6 11l6-6 6 6"/></svg>'
                 '<span class="v119-roue-attente" aria-hidden="true"></span>')
# 5.6.121 (lot RR) : « Réponse rapide » — doubles flèches vers le haut, traits de vitesse dessous ; juste à gauche d'Envoyer (réponse en direct,
# sans mission ; v56121-rapide.js)
ICONE_RAPIDE = ('<svg class="v119-ico rr121-ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="2" '
                'stroke-linecap="round" stroke-linejoin="round"><path d="M6.5 10.5 12 5l5.5 5.5"/><path d="M6.5 16 12 10.5l5.5 5.5"/>'
                '<path d="M9 19.5v1.5M12 18.5v3M15 19.5v1.5" stroke-width="1.5"/></svg>')
TITRE_RAPIDE = 'Réponse rapide (Ctrl+Maj+Entrée)'
# 5.6.122 : « Réfléchir » — ampoule ; bascule de la mission (aria-pressed, éteinte par défaut ; v56119-forcages.js l'envoie dans « forcages »)
ICONE_REFLECHIR = ('<svg class="v119-ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.7" '
                   'stroke-linecap="round" stroke-linejoin="round"><path d="M9 18h6M10 21h4"/>'
                   '<path d="M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.4 1.1 2.2h5c0-.8.4-1.6 1.1-2.2A6 6 0 0 0 12 3Z"/></svg>')
LIBELLE_REFLECHIR = 'Réfléchir'
TITRE_REFLECHIR = 'Réflexion approfondie pour une instruction complexe : plus lent'
TITRE_DOCUMENTS = 'Joindre des documents (20 au plus)'
TITRE_ENVOYER = 'Envoyer l’instruction'


def _roue56119():
    """5.6.119 (lot E1) : roue crantée de la ligne d'envoi (``forcages56119.bouton_html``) ; une panne n'empêche jamais le volet."""
    try:
        from .forcages56119 import bouton_html
        return bouton_html()
    except Exception:   # noqa: BLE001
        return ''


def _equipe134():
    """5.6.134 (lot EQ) : « Confier à mon équipe », près de l'envoi ; une panne n'empêche jamais le volet."""
    try:
        from .equipe_web134 import bouton_html
        return bouton_html()
    except Exception:   # noqa: BLE001
        return ''


def assistant_dock(prefix, csrf, matters, path, audio_enabled, selected_matter=''):
    # 5.6.96 (U06) : le volet fermé ne porte plus la liste complète des dossiers (des centaines d'options sur chaque page, jamais lues tant
    # que le volet reste fermé) : « Tout le cabinet » et le dossier de la page seulement ; la liste arrive à l'ouverture (v567.js, loadMatters).
    dossier, courriel = _contexte_page(path, selected_matter)
    options = ['<option value="">Tout le cabinet</option>']
    libelle_dossier = ''
    from .common import matter_display
    try:   # adresse réellement servie (le menu actif d'une page peut être une autre rubrique : /engagements est rangée sous Produire)
        from .shell501 import _ctx as _requete
        complete = path in LISTE_COMPLETE or getattr(_requete, 'chemin', '') in LISTE_COMPLETE
    except Exception:   # noqa: BLE001 — hors requête : l'adresse donnée suffit
        complete = path in LISTE_COMPLETE
    for matter in matters or []:
        mid = str(matter.get('id', ''))
        if mid and mid == dossier:
            libelle_dossier = matter_display(matter)
        if mid and (mid == dossier or complete):
            options.append('<option value="'+escape(mid, quote=True)+'"'+(' selected' if mid == dossier else '')+'>'+escape(matter_display(matter))+'</option>')
    examples=EXAMPLES.get(path, ['Analyse cette page et propose les prochaines actions utiles.',
      'Recherche dans le cabinet les sources utiles à ma demande.'])
    chips=''.join('<button type="button" class="ws-ai-example" data-ai-example="'+escape(x,quote=True)+'">'+escape(x)+'</button>' for x in examples)
    vague = ('<svg class="w79" viewBox="0 0 24 24" aria-hidden="true" fill="currentColor"><rect x="2" y="9" width="2.4" height="6" rx="1.2"/><rect x="6.4" y="6" width="2.4" height="12" rx="1.2"/>'
             '<rect x="10.8" y="3" width="2.4" height="18" rx="1.2"/><rect x="15.2" y="6" width="2.4" height="12" rx="1.2"/><rect x="19.6" y="9" width="2.4" height="6" rx="1.2"/></svg>')
    # 5.6.79 : bouton « vague » de conversation vocale en temps réel quand la dictée locale et une voix locale (Kokoro, eSpeak, Chatterbox)
    # sont réglées ; il ouvre le panneau et démarre le dialogue (v568.js)
    live = ''
    try:
        from .shell501 import context as _ctx5679
        from .voix5694 import fournisseur as _voix94   # 5.6.94 : Brindille (navigateur) par défaut, voix locale aussi
        if audio_enabled and _voix94(_ctx5679() or {}) in ('brindille', 'kokoro', 'espeak', 'chatterbox'):
            live = ('<button type="button" id="ws-ai-live" class="ws-ai-live" aria-pressed="false" title="Conversation vocale en temps réel avec l’assistant" '
                    'aria-label="Conversation vocale en temps réel avec l’assistant">'+vague+'</button>')
    except Exception:   # noqa: BLE001 — sans configuration lisible, pas de bouton
        live = ''
    ia5689=_actions_ia()
    portee_dossier = ('Dossier : '+libelle_dossier) if libelle_dossier else 'Aucun dossier'
    portee_courriel = 'Courriel de cette page' if courriel else 'Aucun courriel'
    # 5.6.96 (U01, I04) : trois zones. En-tête fixe (titre unique, dossier et courriel réellement repris, Changer le contexte, micro actif,
    # agrandir, fermer) ; historique défilant (voix, contexte et actions de la page repliés, plan, fil et résultats, exemples repliés) ;
    # composeur fixe (dossier sur une ligne, pièces jointes, Instruction qui grandit, dictée, Envoyer, documents, conversation vocale, options
    # repliées, état). Les identifiants lus par v567.js, v568.js, v5682.js, v5689-ia.js et v5636.js sont conservés. Volet modal : rôle
    # ``dialog``, fond inerte, focus contenu et rendu à l'ouvreur (v5696-affichage.js) ; la variante montée dans une page reste en flux.
    return (live + '<button type="button" id="ws-ai-launcher" aria-controls="ws-ai-dock" aria-expanded="false" aria-label="Ouvrir l’assistant AxiorHub" '
      'title="Ouvrir l’assistant AxiorHub"><img src="'+escape(prefix, quote=True)+'/static/axiorhub-icon.png" alt="" width="24" height="24" class="ws-ai-logo"></button>'
      '<aside id="ws-ai-dock" class="ws-ai-dock" hidden role="dialog" aria-modal="true" aria-labelledby="ws-ai-titre" aria-describedby="ws-ai-portee">'
      '<header class="ws-ai-tete"><div class="ws-ai-tete-texte"><h2 id="ws-ai-titre">Assistant AxiorHub</h2>'
      '<p id="ws-ai-portee" class="ws-ai-portee"><span id="ws-ai-portee-dossier">'+escape(portee_dossier)+'</span> · <span id="ws-ai-portee-courriel">'+escape(portee_courriel)+'</span>'
      ' <button type="button" id="ws-ai-changer" class="ws-ai-changer" aria-controls="ws-ai-matter-search">Changer le contexte</button></p></div>'
      '<span id="ws-ai-mic" class="ws-ai-mic" hidden role="status"><span class="ws-ai-mic-dot" aria-hidden="true"></span>Micro actif <button type="button" id="ws-ai-mic-stop">Arrêter</button></span>'
      '<button type="button" id="ws-ai-wide" aria-pressed="false" title="Mode élargi pour les analyses longues" aria-label="Mode élargi">⤢</button>'
      '<button type="button" id="ws-ai-close" aria-label="Fermer l’assistant (arrête le micro et la lecture)" title="Fermer">×</button></header>'
      '<div class="ws-ai-body ws-ai-fil" tabindex="-1">'
      '<section id="ws-ai-voice" class="ws-ai-voice" hidden aria-label="Conversation vocale"></section>'
      '<details class="ws-ai-contexte"><summary>Contexte et actions de la page</summary>'
      '<p class="ws-ai-auto-context"><strong>Contexte détecté</strong><br>Page : '+escape(path or '/')+(' · dossier : '+escape(dossier) if dossier else '')+'<br><small>Le dossier, les documents sélectionnés et la dernière mission de ce dossier sont repris. Une ambiguïté sera signalée.</small></p>'
      +('<section id="ia5689-panneau" class="ia89-panneau" aria-label="Contexte et actions de cette page" hidden></section>' if ia5689 else '')+'</details>'
      '<p id="ws-ai-plan" class="ws-ai-plan" role="status" hidden></p>'
      '<section id="ws-ai-result" aria-live="polite"><div id="ws-ai-current"></div><section id="ws-ai-history" class="ws-ai-history" aria-label="Fil de la conversation"></section></section>'
      '<details class="ws-ai-exemples"><summary>Exemples de demandes</summary><div class="ws-ai-examples">'+chips+'</div></details></div>'
      '<footer class="ws-ai-composeur">'
      '<div class="ws-ai-dossier"><label for="ws-ai-matter-search">Dossier facultatif</label><input id="ws-ai-matter-search" type="search" placeholder="Rechercher : client, adversaire, référence…" autocomplete="off" aria-controls="ws-ai-matter">'
      '<select id="ws-ai-matter" aria-label="Dossier de la demande">'+''.join(options)+'</select></div>'
      '<div id="m82-active" class="m82-active" role="status"></div>'
      '<ul id="ws-ai-files" class="ws-ai-files" aria-label="Pièces jointes de la conversation" hidden></ul>'
      '<label class="ws-ai-etiquette" for="ws-ai-question">Instruction</label>'
      '<textarea id="ws-ai-question" rows="2" maxlength="12000" placeholder="Décrivez le résultat attendu…"></textarea>'
      # 5.6.19 : un seul bouton d'envoi, explicite ; les commandes de contexte (chips) sont retirées — l'instruction se dit ou s'écrit.
      # 5.6.119 (lot V) : rangée en icônes sur une ligne, même à 390 px ; Envoyer reste le bouton principal (rond, flèche), libellé dans aria-label
      '<div class="ws-ai-sendrow v119-rangee"><label class="ws-ai-file v119-icone" title="'+TITRE_DOCUMENTS+'">'+ICONE_DOCUMENTS+'<span class="v119-compte" aria-hidden="true">20</span>'
      '<input type="file" multiple id="ws-ai-file" aria-label="'+TITRE_DOCUMENTS+'" accept=".pdf,.docx,.txt,.md,.csv,.odt,.eml,.zip"></label>'
      '<button type="button" id="ws-ai-talk" class="ws-ai-wave v119-icone" aria-controls="ws-ai-voice" aria-expanded="false" aria-label="Conversation vocale"'+('' if audio_enabled else ' disabled')+' title="Conversation vocale en temps réel : parlez, l’assistant répond à voix haute ; parlez pour l’interrompre">'+vague+'</button>'
      '<button type="button" id="ws-ai-general" class="ws-ai-general v119-icone" aria-pressed="false" aria-label="Question générale (sans dossier)" title="Question générale : sans dossier, sans pièce jointe et sans historique">'+ICONE_GENERAL+'</button>'
      '<button type="button" id="ws-ai-reflechir" class="ax122-reflechir v119-icone" aria-pressed="false" aria-label="'+LIBELLE_REFLECHIR+'" title="'+TITRE_REFLECHIR+'">'+ICONE_REFLECHIR+'</button>'   # 5.6.122
      +_equipe134()+_roue56119()+   # 5.6.119 (lot E1) : roue crantée « Forcer l’IA, les compétences ou les connecteurs », juste avant l’envoi
      '<p id="ws-ai-employe" class="v134-employe" aria-live="polite"><span data-v134-ia></span><span data-v134-outils></span></p>'   # 5.6.134 : IA retenue ; compétences et connecteurs employés
      '<button type="button" id="ws-ai-rapide" class="ws-ai-rapide v119-icone" aria-label="'+TITRE_RAPIDE+'" title="'+TITRE_RAPIDE+'">'+ICONE_RAPIDE+'</button>'   # 5.6.121 (lot RR)
      '<button type="button" id="ws-ai-send" class="ws-ai-send v119-envoyer" aria-label="'+TITRE_ENVOYER+'" title="'+TITRE_ENVOYER+' (Ctrl+Entrée)">'+ICONE_ENVOYER+'</button></div>'
      '<p class="ws-ai-hint">Ctrl+Entrée envoie aussi. Pour dicter : le micro sous l’instruction.</p>'
      '<p id="ws-ai-status" role="status">Assistant repliable. Les résultats restent internes et sourcés.</p>'
      '<details class="ws-ai-options"><summary>Options de la mission</summary>'
      '<div class="ws-ai-intent"><label>Résultat attendu<select id="ws-ai-intent"><option value="auto">Laisser le Pilote proposer</option><option value="question">Réponse dans le fil</option>'
      '<option value="analysis">Analyse dans le fil</option><option value="document">Word dans ce dossier</option><option value="mail">Brouillon de réponse dans votre messagerie</option>'
      '<option value="mission">Mission complexe (assignation, conclusions)</option><option value="facturation">Facturation Invoice Ninja (client, projet, devis)</option></select></label></div>'
      '<div class="ws-ai-context"><label>Échéance facultative<input id="ws-ai-due" type="date"></label>'
      '<label>Niveau d’autonomie<select id="ws-ai-autonomy"><option value="prepare">Préparer automatiquement</option><option value="suggest">Proposer seulement</option></select></label></div>'
      '<div class="ws-ai-tools"><button type="button" id="ws-ai-clear" title="Effacer l’affichage de la conversation : rien n’est supprimé (Historique et Outils › Missions gardent tout)">Effacer l’affichage</button></div>'
      '<div class="mission567-audio"><button type="button" data-briefing567>Écouter le briefing</button><button type="button" data-read567>Lire la réponse</button><button type="button" data-audio-pause567>Pause / reprise</button><button type="button" data-audio-stop567>Arrêter la lecture</button></div></details>'
      '</footer></aside>'
      '<script type="application/json" id="ws-ai-config">'+json.dumps({'prefix':prefix,'csrf':csrf,'path':path,'selected_matter':dossier,'mission_api':True,'ia5689':ia5689,'fonction':_fonction_page(path) if ia5689 else ''},ensure_ascii=False).replace('</','<\\/')+'</script>')

def versioned(html):
    """5.6.80 : adresses versionnées des scripts et des styles, gardés par le navigateur : 38 fichiers n'ont plus à être rechargés à chaque page,
    et les boutons répondent dès l'affichage. Une nouvelle version change les adresses."""
    from . import __version__
    return re.sub(r'((?:src|href)="[^"?]*/static/[^"?]+\.(?:js|css|woff2))"',lambda m:m.group(1)+'?v='+__version__+'"',html)   # 5.6.96 (U07) : polices aussi


def _police5696(html):
    """5.6.96 (U03) : ``<html data-police>`` d'après le choix de la personne ; une lecture impossible garde la police par défaut."""
    try:
        from .shell501 import context
        from .affichage5696 import compte_courant, marquer_police, police_compte
        return marquer_police(html, police_compte(context() or {}, compte_courant()))
    except Exception:   # noqa: BLE001 — la police ne bloque jamais une page
        return html


def icone_html(prefix=''):
    """5.6.114 (B2) : icône d'AxiorHub déclarée par toute page complète (fenêtre du poste, onglet, page d'erreur). Edge, en fenêtre
    d'application, reprend l'icône de la page : une page sans icône affichait l'icône générique dans la barre des tâches."""
    p=escape(prefix or '',quote=True)
    return ('<link rel="icon" type="image/png" sizes="192x192" href="'+p+'/static/axiorhub-icon-192.png">'
            '<link rel="icon" type="image/png" sizes="150x150" href="'+p+'/static/axiorhub-icon.png">'
            '<link rel="apple-touch-icon" href="'+p+'/static/axiorhub-icon.png">')


def enhance(html,prefix,csrf,audio_enabled,matters=None,path='',selected_matter=''):
    from .dictee56110 import active_contexte as _poste56110
    poste56110=_poste56110()   # 5.6.110 (lot D) : dictée sur ce poste active : drapeau audio vrai même si la passerelle n'est pas activée
    from .tinyasr135 import langue_contexte as _tiny135,tete as _tete135
    whisper135=bool(audio_enabled) or poste56110
    audio_enabled=whisper135 or bool(_tiny135())   # 5.6.135 : TinyASR, fourni avec le logiciel, ouvre tous les micros
    head='<meta name="axiorhub-prefix" content="'+escape(prefix,quote=True)+'"><meta name="axiorhub-csrf" content="'+escape(csrf,quote=True)+'"><meta name="axiorhub-audio" content="'+('enabled' if audio_enabled else 'disabled')+'">'
    from .i18n5631 import current as _lang5634
    from .ecrans5632 import signature as _ecrans5634
    if _lang5634() not in ('fr',''):head+='<meta name="axiorhub-ecrans" content="'+escape(_ecrans5634(_lang5634()),quote=True)+'">'
    if poste56110:   # 5.6.110 (lot D) : conversion en WAV 16 kHz mono de l'audio dicté, chargée avant tout autre script
        head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56110-dictee.js"></script>'
    head+=_tete135(prefix,whisper135)   # 5.6.135 : moteur de dictée choisi ; après la conversion WAV de Whisper, qu'il laisse agir
    if selected_matter:head+='<meta name="axiorhub-dictee-dossier" content="'+escape(str(selected_matter),quote=True)+'">'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5680.js"></script>'   # 5.6.80 : très court, le premier exécuté : boutons de l'assistant actifs aussitôt
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5682.js"></script>'   # 5.6.82 : état des listes, lecteurs (palette Ctrl+K : v420.js)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5681.js"></script>'   # 5.6.81 : liste des modèles des fournisseurs
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5637.js"></script>'   # 5.6.37 : en premier des scripts différés (classe posée avant v320.js)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5634t.js"></script>'   # 5.6.34 : en premier, traduit ce que les scripts écrivent
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5694-voix.js"></script>'   # 5.6.94 : lecture (Brindille) et micro (Alkove) communs, avant les dictées
    try:   # 5.6.96 (V06, lot voix) : module d'avatar déclaré seulement si le compte a choisi un portrait (sinon aucune requête)
        from .avatar5696 import script as _avatar5696
        from .i18n5631 import _ctx as _compte5696
        from .shell501 import context as _cfg5696
        head+=_avatar5696(prefix,_cfg5696() or {},getattr(_compte5696,'owner','') or 'cabinet')
    except Exception:   # noqa: BLE001 — sans préférence lisible, pas d'avatar
        pass
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v310.js"></script>'
    head+=''
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v320.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v330.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v360.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v363.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v364.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v365.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v370.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5696-affichage.js"></script>'   # 5.6.96 (U01) : volet modal (focus, fond inerte, champ qui grandit, brouillon), avant v567.js
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56118-mission.js"></script>'   # 5.6.118 (lot I) : accord de mission et échanges réellement effectués dans la carte (avant v567.js : la première carte l’affiche déjà)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56118-moteur.js"></script>'   # 5.6.118 (lot L) : « Refuser » de 3 s avant l'envoi d'une instruction du volet (avant v567.js)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56119-forcages.js"></script>'   # 5.6.119 (lot E1) : roue crantée (panneau, pastille, rappel) ; avant v567.js (window.AX119F lu à l'envoi)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56135-maintien.js"></script><script defer src="'+escape(prefix,quote=True)+'/static/v56135-duree.js"></script>'   # 5.6.135 : temps restant estimé (avant v567.js : la première carte l’affiche déjà)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v567.js"></script><script defer src="'+escape(prefix,quote=True)+'/static/v56134-ecriture.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56134-volet.js"></script>'   # 5.6.134 : loupes, document à côté, IA et outils employés
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56134-equipe.js"></script>'   # 5.6.134 (lot EQ) : « Confier à mon équipe » et tableau « Mon équipe »
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56121-rapide.js"></script>'   # 5.6.121 (lot RR) : « Réponse rapide » du panneau (flux en direct, Arrêter, Approfondir)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56122-agenda-ia.js"></script>'   # 5.6.122 (lot AGD) : « inscris dans mon agenda … » — carte « Événement à inscrire » avant toute mission
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56122-derogation.js"></script>'   # 5.6.122 (lot IE) : « Confier quand même, sous ma responsabilité » sous le refus de confidentialité
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56122-actes.js"></script>'   # 5.6.122 (lot MT5) : « prépare les statuts de… » — carte « Acte à préparer sur votre modèle » (après l'agenda : une demande refusée par l'un passe à l'autre)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56108-accueil.js"></script>'   # 5.6.108 (lot A) : reçu des demandes, « Actuellement » sans faux zéro
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56113-ordalie-agent.js"></script>'   # 5.6.113 (lot 12) : mission Ordalie en cours dans la fenêtre de l'agent (question, progression, résultat)
    head+='<link rel="stylesheet" href="'+escape(prefix,quote=True)+'/static/v56134-connecteurs.css"><script defer src="'+escape(prefix,quote=True)+'/static/v56134-connecteurs-agent.js"></script>'   # 5.6.134 (lot MCP) : envoi à confirmer, recherche d'un connecteur, page « Mes connecteurs »
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56108-conseil.js"></script>'   # 5.6.108 (lot K) : « Demander l'avis du conseil » (volet, consultation), annonce puis confirmation
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v568.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56106-vision.js"></script>'   # 5.6.106 (lot I) : « Joindre une image ou une page » dans l'assistant (après v567.js)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5614.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56116-repondre.js"></script>'   # 5.6.116 (E4, lot L2) : « Répondre avec l'IA » guidé
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56117-pieces.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56118-factures.js"></script>'   # 5.6.118 (lot D) : devis ou facture en brouillon dans la carte de l'assistant (après v567.js)   # 5.6.117 (lot H) : pièces au soutien d'un acte dans la carte de l'assistant (après v567.js)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56118-conversions.js"></script>'   # 5.6.118 (lot P) : Convertir (Pandoc), archives ZIP analysées dans l'explorateur, Paramètres › Conversions
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56129-messagerie.js"></script>'   # 5.6.129 (lot B, étape 4) : comptes de messagerie (avant v5625.js et v5628.js)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5625.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56118-sauvegarde.js"></script>'   # 5.6.118 (lot F, F1) : sauvegarde sûre commune (avant les zones de rédaction)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56127-messagerie.js"></script>'   # 5.6.127 (lot MC) : plein écran, aperçu à droite, chronomètre, S/MIME
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56128-messagerie.js"></script>'   # 5.6.128 (P16, P17) : traduire un courriel, langue de la réponse
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5628.js"></script>'   # 5.6.28 : messagerie (répondre, transférer, classer)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56106-redaction.js"></script>'   # 5.6.106 (lot R) : rédaction (dictée, mise en forme, adresses, pièces, modèles)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56108-dictee.js"></script>'   # 5.6.108 (lot Q) : « Dicter la réponse » sur chaque question posée à l'avocat (après la dictée commune)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56106-envoi.js"></script>'   # 5.6.106 (lot E) : options d'envoi, « Annuler » pendant quelques secondes, envois programmés
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5643.js"></script>'   # 5.6.43 : classement dans le dossier client
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5697-dossiers.js"></script>'   # 5.6.97 (lot dossiers) : Classer dans un dossier, écran Dossiers
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5647.js"></script>'   # 5.6.47 : recherche dans les listes de dossiers
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5652.js"></script>'   # 5.6.52 : routines et connexions
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5653.js"></script>'   # 5.6.53 : facturation et honoraires
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v56121-facturation.js"></script>'   # 5.6.121 (lot FA) : barème prérempli (onglet Facturation du dossier), nom du relevé bancaire importé
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5651.js"></script>'   # 5.6.51 : file « À décider / À relire », page Dossier
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5650.js"></script>'   # 5.6.50 : messagerie interne (pastille, conversations)
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/rules568.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v420.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5688-crm.js"></script>'   # 5.6.88 : mentions, note commune, page personnelle
    from .ui_navigation5689 import details_json as _details5689
    head+='<meta name="axiorhub-details" content="'+escape(_details5689(),quote=True)+'">'
    from .affichage5696 import compte_courant as _compte96, empreinte_compte as _empreinte96
    head+='<meta name="axiorhub-compte" content="'+_empreinte96(_compte96())+'">'   # 5.6.96 (U07) : repère court du compte, jamais l'identifiant
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5689-formulaires.js"></script>'   # 5.6.89 : FormAdapter, composants Carbon sur champs natifs
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5689-navigation.js"></script>'   # 5.6.89 : retour contextuel, panneaux, filtres
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v5689-ia.js"></script>'   # 5.6.89 : contexte de la page pour l'assistant existant
    head+='<meta name="htmx-config" content=\'{"allowEval":false,"allowScriptTags":false,"includeIndicatorStyles":false,"selfRequestsOnly":true}\'>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/htmx.min.js"></script><script defer src="'+escape(prefix,quote=True)+'/static/v430.js"></script>'
    if 'rel="icon"' not in html:head+=icone_html(prefix)   # 5.6.114 (B2) : une seule déclaration, même si la page a déjà la sienne
    head+='<link rel="manifest" href="'+escape(prefix,quote=True)+'/pwa/manifest.webmanifest" crossorigin="use-credentials"><meta name="theme-color" content="#17324d">'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v490.js"></script>'
    head+='<script defer src="'+escape(prefix,quote=True)+'/static/v520.js"></script>'
    if '/static/app520.css' not in html:
        from . import __version__
        head='<link rel="stylesheet" href="'+escape(prefix,quote=True)+'/static/app520.css?v='+escape(__version__,quote=True)+'">'+head
    html=html.replace('</head>',head+'</head>',1)
    from .shell501 import drapeaux as _drapeaux5689
    from .ui_drapeaux5689 import marquer as _marquer5689
    html=_marquer5689(html,_drapeaux5689())   # 5.6.89 : le thème entier tient à cet attribut
    html=_police5696(html)   # 5.6.96 (U03) : police choisie par la personne (Figtree par défaut, sans attribut)
    from .apparence56109 import marquer_style as _style56113
    html=_style56113(html,carbon=bool(_drapeaux5689().get('theme')))   # 5.6.113 (lot 7) : <html data-style="epure"> ; « Classique » : aucun attribut (HTML de la 5.6.112)
    from .identite56106 import marquer_densite as _densite56106
    html=_densite56106(html)   # 5.6.106 (lot D) : <body data-densite> d'après le réglage de la personne (compacte par défaut)
    from .live430 import enhance_forms,chrome
    html=enhance_forms(html,prefix)
    html=html.replace('</body>',chrome(prefix)+assistant_dock(prefix,csrf,matters or [],path,audio_enabled,selected_matter)+'</body>',1)
    from .indicateur56111 import marquer as _indicateur56111
    html=_indicateur56111(html)   # 5.6.111 (lot C, L02) : indicateur d'activité htmx (role="status") rattaché à la zone principale
    return versioned(html)
