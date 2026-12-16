"""5.6.122 (§ 0 bis, AD11) : « Jamais seul face à un doute » — les garanties d'AxiorHub, rassemblées et dites comme des engagements.

Les briques existent depuis longtemps (réponse « je ne sais pas », pannes expliquées, travail sans IA ni réseau, reprise après une
coupure, sauvegardes, pause de l'IA, envois vers l'extérieur journalisés) ; cette page les présente ensemble, avec l'état RÉEL du poste
quand il se lit sans risque (dernière sauvegarde, IA en pause, mode local strict). Un état illisible est dit « non disponible », jamais
supposé bon. Aucune écriture.
"""
from html import escape as e

PAGE = '/garanties'


def _etat_sauvegarde(desk):
    try:
        from .sauvegarde5688 import etat
        d = etat(desk)
        r = d.get('reussite') or (d.get('derniere') or {}).get('fin') or ''
        if r:
            return 'ok', 'Dernière sauvegarde réussie : %s.' % str(r)[:16].replace('T', ' à ')
        return 'alerte', 'Aucune sauvegarde réussie pour l’instant : réglez-la dans Paramètres › Postes et sauvegarde.'
    except Exception:   # noqa: BLE001
        return 'inconnu', 'État des sauvegardes non disponible.'


def _etat_pause(desk):
    try:
        from .pause5629 import paused
        p = paused(desk)
        if p:
            return 'info', 'L’IA est en pause : aucun travail d’IA ne part tant que vous ne la relancez pas.'
        return 'ok', 'L’IA est active ; un clic sur « Pause » arrête tout travail d’IA en cours ou à venir.'
    except Exception:   # noqa: BLE001
        return 'inconnu', 'État de la pause non disponible.'


def _etat_strict(desk):
    try:
        from .barriere_reseau56118 import strict
        if strict(desk):
            return 'ok', 'Mode local strict : aucune ressource n’est demandée à l’extérieur.'
        return 'info', 'Les sources extérieures autorisées par l’administrateur peuvent être interrogées ; chaque envoi est journalisé.'
    except Exception:   # noqa: BLE001
        return 'inconnu', 'État du mode local non disponible.'


GARANTIES = (
    ('je_ne_sais_pas', 'L’IA dit « je ne sais pas »',
     'Quand une information manque ou n’est pas sûre, l’IA le dit au lieu de deviner : questions ciblées avec la réponse « Je ne sais pas », '
     'références vérifiées avant d’être citées, points « à vérifier » signalés dans chaque projet. Rien n’est envoyé ni déposé sans votre geste.',
     (('/a-relire', 'À relire'),)),
    ('pannes', 'Chaque panne est expliquée',
     'Une panne (messagerie, stockage, IA, source juridique) affiche sa cause en français et ce qu’il faut faire ; la page « État et '
     'dépannage » rassemble les points à vérifier.', (('/diagnostic', 'État et dépannage'),)),
    ('hors_ligne', 'Le travail continue sans IA et sans réseau',
     'Dossiers, courriels déjà relevés, agenda, délais, documents et modèles restent utilisables sans IA et sans Internet ; ce qui attend le '
     'réseau est mis en file et repart ensuite, sans doublon.', ()),
    ('reprise', 'Reprise propre après une coupure',
     'Après une coupure de courant, un arrêt ou une mise à jour, chaque travail reprend où il en était ou s’arrête proprement avec un motif ; '
     'rien n’est envoyé deux fois (clés d’idempotence) ; « Reprendre là où j’en étais » rouvre votre dernière page.', ()),
    ('sauvegarde', 'Vos données sont sauvegardées et restaurables',
     'Sauvegarde chiffrée planifiée, archive vérifiée, restauration guidée ; une base illisible conduit à un arrêt propre et à une remise '
     'en place accompagnée, jamais à une perte silencieuse.', (('/parametres?rubrique=poste', 'Postes et sauvegarde'),)),
    ('pause', 'Un bouton arrête l’IA', 'La pause arrête tout travail d’IA du cabinet ; elle se lève d’un clic.', ()),
    ('donnees', 'Vos données restent chez vous',
     'Une installation = un cabinet. Aucune donnée n’est transmise à l’auteur du logiciel ; une IA externe, seulement si vous l’activez, '
     'reçoit des textes pseudonymisés ; chaque envoi vers l’extérieur est journalisé.', (('/envois-externes', 'Envois vers l’extérieur'),)),
    ('delais', 'Jamais seule source pour vos délais',
     'Les délais calculés sont proposés, sourcés et à confirmer ; exportez-les dans votre agenda et gardez un double contrôle.',
     (('/echeances', 'Délais'),)),
)


def contenu_html(desk, prefix):
    etats = {'sauvegarde': _etat_sauvegarde(desk), 'pause': _etat_pause(desk), 'donnees': _etat_strict(desk)}
    blocs = []
    for gid, titre, texte, liens in GARANTIES:
        etat = etats.get(gid)
        ligne = ('<p class="gar122-etat gar122-%s" role="status">%s</p>' % (etat[0], e(etat[1]))) if etat else ''
        lnk = ' '.join('<a class="ax-btn ghost" href="%s">%s</a>' % (e(prefix + u, quote=True), e(l)) for u, l in liens)
        blocs.append('<section class="ax-card gar122" id="garantie-%s"><h2>%s</h2><p>%s</p>%s%s</section>' % (
            gid, e(titre), e(texte), ligne, ('<p>%s</p>' % lnk) if lnk else ''))
    return ('<div class="gar122-page"><h1>Nos garanties</h1><p class="ax-muted">Vous n’êtes jamais seul face à un doute : voici ce qu’AxiorHub '
            'garantit, et l’état réel de ce poste quand il se lit.</p>%s</div>') % ''.join(blocs)


def page(desk, prefix, shell, csrf):
    return shell('Nos garanties', contenu_html(desk, prefix), prefix, csrf, PAGE)
