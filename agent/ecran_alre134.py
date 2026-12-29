"""5.6.134 (lot ALRE) : écran « Recherche dans les pièces ». Trois volets : Configuration, Index, Diagnostics.

Aucun réglage n'est nécessaire : « Automatique » est choisi d'origine et les paramètres avancés sont repliés. Seul l'administrateur change un réglage ; chacun peut essayer
une recherche dans ses propres dossiers. Rien n'est calculé à l'ouverture de la page."""
from . import colbert134 as C, index134 as X, labo134 as L, reglages134 as R
from .alre134 import NOM
from .atelier129 import ROUTE, bouton, e, hidden
from .common import Stop

ONGLETS = {'configuration': 'Configuration', 'index': 'Index', 'diagnostics': 'Diagnostics'}
TEXTES = {'auto': 'AxiorHub adapte la recherche à votre demande : immédiate pour une question, approfondie pour un travail complet.',
          'rapide': 'Recherche immédiate, sans relecture par l’IA.',
          'equilibre': 'L’IA locale relit les passages et fait chercher ce qui manque. Plus long, même pour une question courte.',
          'fiable': 'L’IA locale lit aussi la liste des pièces et cherche en trois tours : avenants, exceptions, contradictions, preuves. Le plus long.'}
FONCTIONS = (('Recherche par les mots', 'Oui', 'Oui', 'Oui'), ('Recherche par le sens', 'Oui', 'Oui', 'Oui'), ('Fusion des deux', 'Oui', 'Oui', 'Oui'),
             ('Question reformulée', 'Non', 'Oui', 'Oui'), ('Relecture des passages', 'Non', 'Oui', 'Oui'), ('Lecture de la liste des pièces', 'Non', 'Non', 'Oui'),
             ('Longues pièces lues en entier', 'Non', 'Non', 'Trois au plus'), ('Comparaison mot à mot (ColBERT), si installée', 'Non', 'Oui', 'Non'),
             ('Recherche en plusieurs tours', 'Non', 'Deux au plus', 'Trois au plus'), ('Citations vérifiées dans les pièces', 'Oui', 'Oui', 'Oui'))
ERREURS = {**X.ERREURS, 'moteur_absent': 'ColBERT ne fonctionne pas sur ce poste : le moteur de calcul manque. C’est toujours le cas sur un Mac Intel.', 'deja_installe': 'ColBERT est déjà installé.',
           'telechargement_en_cours': 'Le téléchargement est en cours. Rechargez cette page dans une minute.', 'espace_insuffisant': 'Il n’y a pas assez de place sur le disque.',
           'stockage_indisponible': 'Le dossier de données d’AxiorHub n’est pas accessible.', 'telechargement_impossible': 'Le téléchargement a échoué. Vérifiez la connexion, puis réessayez.',
           'empreinte_incorrecte': 'Le fichier reçu n’est pas celui attendu. Il a été supprimé. Réessayez plus tard.', 'mode': 'Choisissez un des quatre modes.', 'essai_en_cours': 'Un essai est déjà en cours.', 'role': 'Seul un administrateur du cabinet peut changer ces réglages.',
           'aucune_source': 'Aucune source juridique n’est connectée.'}
MENU = (('ia#intelligence134', 'Intelligence juridique'), ('', 'Recherche dans les pièces (ALRE)'), ('recherche#niveaux134', 'Connecteurs juridiques'),
        ('ia#modeles5667', 'Un modèle pour chaque tâche'), ('ia#ia-locale56108', 'Évaluation des modèles'))
# docs/MESURE-RECHERCHE-5.6.134.md : 60 questions fictives, sans relecture par l'IA : (modèle, dans les 10 premiers, dans les 40 premiers, dont pièces étrangères sur 13)
MESURES = (('qwen3-embedding:0.6b', 38, 43, 5), ('bge-m3', 41, 51, 11), ('qwen3-embedding:4b', 38, 53, 11))
BOUCLIER = ('<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z"/><path d="M9 12l2 2 4-4"/></svg>')


def menu(prefix, ici):
    """Les cinq écrans de l'intelligence juridique, les mêmes liens partout. ``ici`` : libellé de l'écran courant."""
    lien = lambda vers, nom: '<a href="%s"%s>%s</a>' % (e(prefix + ('/parametres?rubrique=' + vers if vers else ROUTE + '?vue=alre134')), ' aria-current="page"' if nom == ici else '', e(nom))   # noqa: E731
    return '<nav class="menu134" aria-label="Intelligence juridique">%s</nav>' % ''.join(lien(v, n) for v, n in MENU)


def _choix(nom, options, actuel, extra=''):
    return '<select name="%s"%s>%s</select>' % (nom, extra, ''.join('<option value="%s"%s>%s</option>' % (e(k), ' selected' if str(k) == str(actuel) else '', e(v)) for k, v in options))


def _tableau(tetes, lignes, classe=''):
    return '<div class="table134"><table class="%s"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
        classe, ''.join('<th scope="col">%s</th>' % t for t in tetes), ''.join('<tr><th scope="row">%s</th>%s</tr>' % (l[0], ''.join('<td>%s</td>' % c for c in l[1:])) for l in lignes))


# ------------------------------------------------------------------------------------------------ volet « Configuration »
def _configuration(desk, prefix, csrf, admin, empreintes, relecteurs):
    r, base, fige = R.lire(desk), X.separer(X.actif(desk.c))[0], '' if admin else ' disabled'
    modes = ''.join('<label><input form="reglages134" type="radio" name="mode" value="%s"%s%s> <b>%s</b><small>%s</small></label>' % (
        m, ' checked' if m == r['mode'] else '', fige, nom, TEXTES[m]) for m, nom in R.MODES.items())
    out = ('<section><form id="reglages134" action="%s" method="post">%s</form><fieldset class="modes134"><legend>Mode de recherche</legend>%s</fieldset>'
           '<details><summary>Ce que fait chaque mode</summary>%s<p>« Automatique » : pour une question, une recherche immédiate avec la question reformulée ; pour un travail complet, la lecture de la liste des pièces puis la relecture des passages, en un tour.</p></details></section>') % (
        e(prefix + ROUTE), hidden('csrf', csrf) + hidden('faire', 'alre134') + hidden('onglet', 'configuration') + hidden('geste', 'regler'), modes,
        _tableau(('Étape', 'Rapide', 'Équilibré', 'Haute fiabilité'), FONCTIONS))
    out += '<section><h2>Modèle de recherche documentaire</h2>'
    if X.sur_moteur_local(desk.c):
        out += '<p>%s</p>' % ERREURS['moteur_local']
    elif empreintes is None:
        out += '<p><b translate="no">%s</b></p><p role="alert">Ollama ne répond pas. Vérifiez qu’il est ouvert, puis rechargez cette page.</p>' % e(X.lisible(base))
    else:
        noms = sorted(empreintes, key=lambda m: (not X.meme(m, base), not X.meme(m, X.CONSEILLE), m))
        options = [(m, X.lisible(m)) for m in noms]
        prepare = X.reglage(desk.c['state_dir'])['prepare']
        out += ('<p><span>En service :</span> <b translate="no">%s</b></p><form action="%s" method="post">%s<label class="champ134">Modèle%s</label><p><span>Le meilleur choix dans nos mesures :</span> <b translate="no">BGE-M3</b></p>'
                '<p>Changer de modèle prépare un nouvel index à côté. L’index actuel sert jusqu’à votre choix.</p>%s</form>') % (
            e(X.lisible(X.actif(desk.c))), e(prefix + ROUTE), hidden('csrf', csrf) + hidden('faire', 'alre134') + hidden('onglet', 'index') + hidden('geste', 'preparer'), _choix('modele', options, base, fige),
            '<p role="status">Un nouvel index est déjà en préparation. Voyez le volet « Index ».</p>' if prepare else '<button type="submit" class="second134">Préparer un nouvel index</button>' if admin else '')
        if not any(X.meme(m, X.CONSEILLE) for m in empreintes):
            out += '<p>BGE-M3 pèse 1,2 Go et s’installe en un clic. <a href="%s">Installer BGE-M3</a></p>' % e(prefix + '/parametres?rubrique=ia#ia-locale56108')
    out += '</section><section><h2>Modèle de relecture des passages</h2>'
    noms = list(relecteurs or ())
    if r['relecteur'] and r['relecteur'] not in noms:
        noms.append(r['relecteur'])
    out += ('<label class="champ134">Modèle%s</label><p>Il met devant les passages qui répondent. Seule une IA locale relit vos pièces.</p>'
            '<p>Un autre modèle que celui qui rédige doit être chargé à chaque fois : la recherche est plus longue.</p>') % (
        _choix('relecteur', [('', 'La même IA que la rédaction (conseillé)'), *((n, n.removesuffix(':latest')) for n in noms)], r['relecteur'], ' form="reglages134"' + fige))
    out += ('<details class="avance134"><summary>Paramètres avancés</summary><label class="champ134">Tours de recherche au plus%s</label><label class="champ134">Passages relus au premier tour%s</label>'
            '<label class="champ134">Lire d’abord la liste des pièces%s</label><p>Ces réglages valent pour les modes qui relisent.</p>'
            '<p><a href="%s">Régler le seuil de proximité des passages</a></p></details>') % (
        _choix('tours', [(0, 'Selon le mode'), (1, '1'), (2, '2'), (3, '3')], r['tours'], ' form="reglages134"' + fige),
        _choix('lus', [(20, '20 (plus rapide)'), (40, '40 (conseillé)')], r['lus'], ' form="reglages134"' + fige),
        _choix('liste', [('auto', 'Selon le mode'), ('oui', 'Oui'), ('non', 'Non')], r['liste'], ' form="reglages134"' + fige), e(prefix + '/parametres?rubrique=ia#citations56119'))
    out += '<button form="reglages134" type="submit">Enregistrer</button>' if admin else '<p>%s</p>' % ERREURS['role']
    return out + _colbert(desk, prefix, csrf, admin) + '</section>'


def _colbert(desk, prefix, csrf, admin):
    etat = C.etat(desk.c['state_dir'])
    b = lambda texte, geste: bouton(prefix, csrf, 'alre134', texte, hidden('onglet', 'configuration') + hidden('geste', geste)) if admin else ''   # noqa: E731
    out = ('</section><section><h2 id="colbert134">Comparaison mot à mot (ColBERT)</h2><p>AxiorHub compare votre question à chaque mot des pièces. '
           'Il retrouve parfois une phrase que les autres recherches manquent.</p><p>Elle sert seulement dans le mode « Équilibré ». Les autres modes ne l’utilisent pas.</p>')
    if not etat['moteur']:
        return out + '<p>%s</p>' % ERREURS['moteur_absent']
    if etat['en_cours']:
        return out + '<p role="status"><span>Téléchargement en cours :</span> %d %%. <span>Vous pouvez quitter cette page.</span></p>' % (100 * etat['recus'] // etat['octets'])
    if etat['installe']:
        return out + ('<p role="status"><b>Installée.</b></p><p>La première recherche dans un dossier le prépare : comptez quelques minutes pour cent pièces. '
                      'Tout reste sur ce poste.</p>') + b('Retirer ColBERT', 'colbert_retirer')
    if etat['erreur']:
        out += '<p role="alert">%s</p>' % ERREURS.get(etat['erreur'], ERREURS['telechargement_impossible'])
    return out + ('<p>Le modèle mLateOn pèse 347 Mo. Il est gratuit et se télécharge une seule fois depuis huggingface.co. Aucune pièce ne quitte ce poste.</p>') + b('Installer ColBERT', 'colbert_installer')


# ------------------------------------------------------------------------------------------------ volet « Index »
def _index(desk, prefix, csrf, admin, empreintes, noms, data, vues):
    r, service = X.reglage(desk.c['state_dir']), X.actif(desk.c)
    b = lambda texte, **champs: bouton(prefix, csrf, 'alre134', texte, ''.join(hidden(k, v) for k, v in {'onglet': 'index', **champs}.items()))   # noqa: E731
    prets, total, longues = X.avancement(desk, service)
    out = '<section><h2>Index en service</h2><p><span>Modèle :</span> <b>%s</b></p><p><span>Passages prêts :</span> %d / %d</p>' % (e(X.lisible(service)), prets, total)
    if longues:
        out += '<p><span>Longues pièces à préparer :</span> %d</p>' % longues
    out += '<p>L’index sert seulement à trouver les passages. Il se refait toujours depuis vos pièces, qui ne sont jamais modifiées.</p>'
    if admin and r['ancien'] and not r['prepare']:
        out += '<p><span>Index précédent gardé :</span> %s</p>%s' % (e(X.lisible(r['ancien'])), b('Revenir à l’index précédent', geste='revenir'))
    if admin and not r['prepare'] and empreintes and any(X.meme(m, X.separer(service)[0]) for m in empreintes) and not X.sur_moteur_local(desk.c):
        out += '<p>Un index abîmé ou douteux ? Refaites-le à côté, avec le même modèle.</p>' + b('Refaire l’index actuel', geste='preparer', modele=X.separer(service)[0])
    out += '</section>'
    if r['prepare']:
        faits, tout, reste = X.avancement(desk, r['prepare'])
        fini = faits >= tout and not reste
        out += '<section><h2>Nouvel index</h2><p><span>Modèle :</span> <b>%s</b></p><p><span>Passages prêts :</span> %d / %d</p>' % (e(X.lisible(r['prepare'])), faits, tout)
        if reste:
            out += '<p><span>Longues pièces à préparer :</span> %d</p>' % reste
        out += '<p role="status">%s</p>' % ('Le nouvel index est prêt. Comparez, puis choisissez.' if fini else 'Calcul en cours, en tâche de fond. Vous pouvez fermer cette page.')
        if admin:
            out += (b('Utiliser le nouvel index', geste='adopter') if fini else b('Relancer le calcul', geste='relancer')) + b('Garder l’index actuel', geste='abandonner')
        out += '</section>'
    if r['prepare'] or r['ancien']:
        choisi, question = (str(data.get('affaire') or ''), str(data.get('question') or '')[:600]) if vues is not None else ('', '')
        out += ('<section><h2>Comparer les deux index</h2><form action="%s" method="post">%s<label class="champ134">Dossier%s</label>'
                '<label class="champ134">Question<input name="question" required minlength="5" maxlength="600" value="%s"></label><button type="submit">Comparer</button></form>') % (
            e(prefix + ROUTE), hidden('csrf', csrf) + hidden('faire', 'alre134') + hidden('onglet', 'index') + hidden('geste', 'comparer'), _dossiers(noms, choisi), e(question))
        for modele, trouves, panne in vues or ():
            out += '<h3>%s</h3>' % e(X.lisible(modele))
            if panne:
                out += '<p role="status">La recherche par le sens n’a pas répondu : cette liste vient des mots seulement.</p>'
            out += '<ol>%s</ol>' % ''.join('<li><b>%s</b>%s<br>%s</li>' % (e(n), ' · <span>page</span> %s' % e(p) if p else '', e(x)) for n, p, x in trouves) if trouves else '<p>Aucun passage trouvé.</p>'
        out += '</section>'
    return out


def _dossiers(noms, choisi):
    return _choix('affaire', [('', 'Choisir un dossier'), *sorted(noms.items(), key=lambda x: str(x[1]).lower())], choisi, ' required')


# ------------------------------------------------------------------------------------------------ volet « Diagnostics »
def _diagnostics(desk, owner, prefix, csrf, admin, noms):
    from .niveaux134 import officielles_html, tableau_html
    essai = L.dernier(desk, owner)
    d = (essai or {}).get('demande') or {}
    out = ('<section><h2>Laboratoire de recherche</h2><p>Essayez une recherche sans lancer de rédaction. Rien n’est ajouté au dossier.</p><form action="%s" method="post">%s'
           '<label class="champ134">Dossier%s</label><label class="champ134">Question<input name="question" required minlength="5" maxlength="600" value="%s"></label>'
           '<label class="champ134">Mode%s</label><label class="champ134">Pièce attendue (facultatif)<input name="attendue" maxlength="200" value="%s" aria-describedby="attendue134"></label>'
           '<p id="attendue134">Écrivez son nom, ou une partie : AxiorHub dira où elle s’est perdue.</p><button type="submit">Tester la recherche</button></form>%s</section>') % (
        e(prefix + ROUTE), hidden('csrf', csrf) + hidden('faire', 'alre134') + hidden('onglet', 'diagnostics') + hidden('geste', 'essayer'), _dossiers(noms, d.get('matter', '')),
        e(d.get('question', '')), _choix('mode', [('auto', 'Automatique (travail complet)'), *((m, n) for m, n in R.MODES.items() if m != 'auto')], d.get('mode', 'auto')),
        e(d.get('attendue', '')), L.html(desk, owner, prefix, essai))
    if admin:
        out += ('<section><h2>Diagnostic de la recherche juridique</h2><p>Une source connectée ne fonctionne pas toujours, et l’IA ne sait pas toujours s’en servir. '
                'L’essai vérifie les quatre étapes. Il n’envoie aucune donnée de client.</p>%s%s%s</section>') % (
            tableau_html(desk, admin=False, base=prefix + '/parametres?rubrique=recherche', nu=True), officielles_html(desk, prefix),
            bouton(prefix, csrf, 'alre134', 'Tester toutes les sources', hidden('onglet', 'diagnostics') + hidden('geste', 'sources')))
    out += ('<section><h2>Nos mesures</h2><p>Où se trouve le bon passage, sur 60 questions fictives, sans relecture par l’IA ?</p>%s'
            '<p>Vos dossiers peuvent donner d’autres résultats. Une pièce non trouvée n’est pas une pièce absente.</p></section>') % _tableau(
        ('Modèle', 'Dans les 10 premiers', 'Dans les 40 premiers', 'Dont pièces en langue étrangère'),
        [('<span translate="no">%s</span>' % m, '%d / 60' % a, '%d / 60' % b, '%d / 13' % c) for m, a, b, c in MESURES])
    return out


# ------------------------------------------------------------------------------------------------ page
def _geste(desk, owner, admin, role, data, noms, ecrire):
    """(message, comparaison ou None). Chaque geste est journalisé par le module qui le fait."""
    geste = str(data.get('geste') or '')
    mid, question = str(data.get('affaire') or ''), ' '.join(str(data.get('question') or '').split())[:600]
    if geste == 'comparer':
        if mid not in noms or len(question) < 5:
            raise Stop('question')
        r = X.reglage(desk.c['state_dir'])
        return '', X.comparer(desk, owner, mid, question, [X.actif(desk.c)] + [x for x in (r['prepare'] or r['ancien'],) if x])
    if geste == 'essayer':
        L.lancer(desk, owner, role, mid, question, data.get('mode'), data.get('attendue'))
        return '', None
    if not admin:
        raise Stop('role')
    if geste == 'regler':
        R.enregistrer(desk, owner, data, X.installes(desk)[1])
        return 'Réglages enregistrés.', None
    if geste == 'colbert_installer':
        C.installer(desk, owner)
        return 'Téléchargement lancé. Vous pouvez continuer à travailler.', None
    if geste == 'colbert_retirer':
        C.retirer(desk, owner)
        return 'ColBERT est retiré, avec tout ce qu’il avait préparé.', None
    if geste == 'sources':
        from .niveaux134 import essayer_toutes
        if not essayer_toutes(desk, owner):
            raise Stop('aucune_source')
        return 'Essais lancés en tâche de fond. Rechargez cette page dans quelques minutes.', None
    if geste == 'preparer':
        X.preparer(desk, owner, str(data.get('modele') or ''), X.installes(desk)[0] or [])
        return 'Préparation lancée. Vous pouvez continuer à travailler : les recherches utilisent l’index actuel.', None
    if geste == 'relancer':
        X.relancer(desk)
        return 'Préparation relancée.', None
    if geste == 'abandonner':
        X.abandonner(desk, owner)
        return 'Préparation arrêtée. L’index actuel n’a pas changé.', None
    if geste == 'adopter':
        X.adopter(desk, owner, ecrire)
        return 'Le nouvel index est en service. L’ancien est gardé : vous pouvez y revenir.', None
    if geste == 'revenir':
        X.revenir(desk, owner, ecrire)
        return 'L’index précédent est de nouveau en service.', None
    raise Stop('geste')


def page(desk, owner, role, prefix, csrf, data, post=False, ecrire=None):
    from .pieces131 import autorises
    admin, note, vues, noms = role == 'administrateur', '', None, autorises(desk, owner)
    onglet = str(data.get('onglet') or '')
    onglet = onglet if onglet in ONGLETS else 'configuration'
    if post:
        try:
            note, vues = _geste(desk, owner, admin, role, data, noms, ecrire)
            note = '<p role="status">%s</p>' % note if note else ''
        except Stop as ex:
            note = '<p role="alert">%s</p>' % ERREURS.get(str(ex).split(':')[0], 'Action impossible pour le moment. Réessayez.')
    onglets = ''.join('<a href="%s"%s>%s</a>' % (e(prefix + ROUTE + '?vue=alre134&onglet=' + k), ' aria-current="page"' if k == onglet else '', v) for k, v in ONGLETS.items())
    empreintes, relecteurs = X.installes(desk) if onglet != 'diagnostics' else (None, None)
    corps = (_configuration(desk, prefix, csrf, admin, empreintes, relecteurs) if onglet == 'configuration' else
             _index(desk, prefix, csrf, admin, empreintes, noms, data, vues) if onglet == 'index' else _diagnostics(desk, owner, prefix, csrf, admin, noms))
    return ('200 OK', '<div class="ac129 alre134">%s<header><h1>Recherche dans les pièces</h1><p>%s</p><p class="local134">%s<span>Recherche locale et confidentielle</span></p></header>'
            '<nav class="onglets134" aria-label="Recherche dans les pièces">%s</nav>%s%s</div>' % (menu(prefix, 'Recherche dans les pièces (ALRE)'), e(NOM), BOUCLIER, onglets, note, corps),
            '<link rel="stylesheet" href="%s/static/v56134-alre.css"><script defer src="%s/static/v56134-alre.js"></script>' % (e(prefix), e(prefix)), 'Recherche dans les pièces')
