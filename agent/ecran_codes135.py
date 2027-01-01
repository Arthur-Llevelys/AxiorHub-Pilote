"""5.6.135 (LOI-1 et 2) : encadré « Codes officiels » de Paramètres › Recherche, et leur mise à jour chaque semaine une fois installés.

L'encadré dit trois choses, dans l'ordre utile : les textes sont-ils là, de quand datent-ils, que faire. Rien n'est téléchargé avant le premier clic d'un administrateur."""
import json
from datetime import date, datetime, timedelta, timezone
from html import escape as e

from .common import Stop

ARRETS, CORPUS = 'jurisprudence56128_telecharger', ('CASS', 'CONSTIT')
TRAVAIL, AUTO, VERIFIE = 'legi56126_telecharger', 'legi135:auto', 'legi135:verifie'
FRAIS = 7        # jours : au-delà, la date des données est signalée


def _etat(desk):
    from . import legi56126 as L
    try:
        return L.etat(desk.c)
    except Exception:   # noqa: BLE001 — copie illisible : traitée comme absente
        return {'articles': 0, 'codes': [], 'textes': 0, 'importe_le': '', 'au': '', 'cherchable': False}


def en_cours(desk):
    return bool(desk.db.execute("SELECT 1 FROM jobs WHERE kind=? AND status IN ('pending','running')", (TRAVAIL,)).fetchone())


def age(etat, jour=None):
    """Jours écoulés depuis la date des données, ou None."""
    try:
        return ((jour or date.today()) - date.fromisoformat(etat['au'][:10])).days
    except (ValueError, TypeError):
        return None


def lancer(desk, role):
    from .bunker56126 import actif
    if role != 'administrateur':
        raise Stop('droit_insuffisant')
    if actif(desk.c.get('state_dir')):
        raise Stop('mode_bunker')
    if en_cours(desk):
        raise Stop('import_legi_deja_en_cours')
    desk.enqueue(TRAVAIL, {}, priority=0, origin='user')
    return {'message': 'Téléchargement lancé. Vous pouvez continuer à travailler.'}


def arrets_en_cours(desk):
    return bool(desk.db.execute("SELECT 1 FROM jobs WHERE kind=? AND status IN ('pending','running')", (ARRETS,)).fetchone())


def lancer_arrets(desk, role):
    from .bunker56126 import actif
    if role != 'administrateur':
        raise Stop('droit_insuffisant')
    if actif(desk.c.get('state_dir')):
        raise Stop('mode_bunker')
    if arrets_en_cours(desk):
        raise Stop('import_legi_deja_en_cours')
    for c in CORPUS:
        desk.enqueue(ARRETS, {'corpus': c}, priority=0, origin='user')
    return {'message': 'Téléchargement lancé. Vous pouvez continuer à travailler.'}


def regler(desk, role, auto):
    if role != 'administrateur':
        raise Stop('droit_insuffisant')
    desk.setting(AUTO, bool(auto))
    return {'message': 'Mise à jour chaque semaine activée.' if auto else 'Mise à jour chaque semaine arrêtée.'}


def revenir(desk, role):
    from . import legi56126 as L
    if role != 'administrateur':
        raise Stop('droit_insuffisant')
    L.revenir(desk.c)
    return {'message': 'Copie précédente remise en service.'}


def tick(desk, maintenant=None):
    """Au plus une vérification par semaine ; jamais avant une première installation demandée, jamais en mode Bunker."""
    maintenant = maintenant or datetime.now(timezone.utc)
    vu = str(desk.settings(VERIFIE, '') or '')
    if vu and vu > (maintenant - timedelta(days=FRAIS)).isoformat():
        return False
    if not desk.settings(AUTO, True) or not _etat(desk)['cherchable'] or en_cours(desk):
        return False
    from .bunker56126 import actif
    if actif(desk.c.get('state_dir')):
        return False
    desk.setting(VERIFIE, maintenant.isoformat())
    desk.enqueue(TRAVAIL, {}, priority=9, origin='auto')
    from .juris135 import cherchable
    if cherchable(desk.c) and not arrets_en_cours(desk):
        for c in CORPUS:
            desk.enqueue(ARRETS, {'corpus': c}, priority=9, origin='auto')
    return True


def _bouton(texte, corps, fantome=False):
    return '<button type="button" class="ax-btn%s m5-post" data-api="m5636/codes" data-corps="%s">%s</button>' % (' ghost' if fantome else '', e(json.dumps(corps), quote=True), texte)


def html(desk, role):
    from . import legi56126 as L
    from .bunker56126 import actif
    etat, admin, occupe = _etat(desk), role == 'administrateur', en_cours(desk)
    out = '<section class="s5632 codes135" id="codes135"><h2>Codes officiels</h2>'
    gestes = ''
    if etat['cherchable']:
        jours = age(etat)
        out += '<p><b>Installés.</b> <span>Données du</span> %s <span>· textes :</span> %s <span>· articles :</span> %s</p>' % (
            e(date.fromisoformat(etat['au'][:10]).strftime('%d/%m/%Y') if jours is not None else etat['au']), format(etat['textes'], ',').replace(',', ' '), format(etat['articles'], ',').replace(',', ' '))
        out += '<p>L’IA lit ces textes avant toute réponse de droit, même sans Internet.</p>'
        if jours is not None and jours > FRAIS:
            out += '<p role="status">Ces données ont plus d’une semaine : une loi récente peut y manquer.</p>'
        if admin and not occupe:
            auto = bool(desk.settings(AUTO, True))
            gestes = _bouton('Mettre à jour', {'geste': 'installer'}) + ' ' + _bouton('Arrêter la mise à jour chaque semaine' if auto else 'Mettre à jour chaque semaine', {'geste': 'auto', 'auto': not auto}, True)
            if L.precedente(desk.c):
                gestes += ' ' + _bouton('Revenir à la copie précédente', {'geste': 'revenir'}, True)
    else:
        out += ('<p>Sans texte de loi lu, l’IA n’énonce ni règle ni date limite. Installez les codes, lois et décrets en vigueur : ils restent sur ce poste.</p>'
                '<p>Téléchargement de 1,3 Go, gratuit, depuis la source officielle (DILA). Il faut 12 Go libres pendant l’installation.</p>')
        if admin and not occupe:
            gestes = _bouton('Installer les codes officiels', {'geste': 'installer'})
        elif not admin:
            out += '<p>L’administrateur du cabinet peut les installer depuis cette page.</p>'
    if occupe:
        out += '<p role="status"><b>Installation en cours.</b> <span>Vous pouvez continuer à travailler.</span></p>'
    elif gestes and actif(desk.c.get('state_dir')):
        gestes = '<p>Le mode Bunker est actif : aucun téléchargement n’est possible.</p>'
    return out + ('<p class="codes135-gestes">%s</p>' % gestes if gestes else '') + _arrets(desk, admin, actif(desk.c.get('state_dir'))) + '</section>'


def _arrets(desk, admin, bunker):
    """Les arrêts officiels, à côté des codes : là ou pas, combien, que faire."""
    from . import jurisprudence56128 as J
    from .juris135 import cherchable
    try:
        la, etat = cherchable(desk.c), J.etat(desk.c)['corpus']
    except Exception:   # noqa: BLE001 — copie illisible : traitée comme absente
        la, etat = False, {}
    out, occupe = '<h3>Jurisprudence officielle</h3>', arrets_en_cours(desk)
    if la:
        nombre = sum((etat.get(c) or {}).get('nombre', 0) for c in CORPUS)
        out += '<p><b>Installée.</b> <span>Décisions :</span> %s</p><p>L’IA y cherche les arrêts qui tranchent votre question, même sans Internet.</p>' % format(nombre, ',').replace(',', ' ')
        out += '<p>Cette copie contient les arrêts publiés de la Cour de cassation et les décisions du Conseil constitutionnel. Un arrêt absent peut exister : inédits et cours d’appel viennent de vos sources juridiques.</p>'
    else:
        out += ('<p>Installez les arrêts publiés de la Cour de cassation et les décisions du Conseil constitutionnel : l’IA les lira avant de répondre, sans clé ni abonnement.</p>'
                '<p>Téléchargement d’environ 300 Mo, gratuit, depuis la source officielle (DILA). Il faut 2 Go libres.</p>')
    if occupe:
        return out + '<p role="status"><b>Installation en cours.</b> <span>Vous pouvez continuer à travailler.</span></p>'
    return out + ('<p class="codes135-gestes">%s</p>' % _bouton('Mettre à jour' if la else 'Installer la jurisprudence', {'geste': 'jurisprudence'}) if admin and not bunker else '')
