"""Lien vers un brouillon EXACT dans la messagerie (5.6.113).

Module sans aucun pouvoir d'envoi : il ne fait que construire une adresse. Sorti du module d’envoi pour que les modules qui déposent des
brouillons (mission « réponses aux courriels par Ordalie ») n'aient jamais accès au module d'envoi."""
import re


def webmail_link(desk, uid, validity=''):
    """Lien qui ouvre dans la messagerie le brouillon EXACT (même dossier, même UID). Jamais d'envoi."""
    from .workstation import external_links
    links = external_links(desk)
    base = links.get('roundcube_drafts') or links.get('roundcube') or ''
    uid = re.sub(r'\D', '', str(uid))[:12]
    if not base or not uid:
        return {'url': '', 'kind': 'absent'}
    if '_mbox=' in base:
        mbox = re.search(r'_mbox=([^&]+)', base).group(1)
        root = base.split('?', 1)[0]
        return {'url': '%s?_task=mail&_mbox=%s&_uid=%s&_action=edit' % (root, mbox, uid), 'kind': 'roundcube'}
    root = base.split('?', 1)[0]
    from urllib.parse import quote
    return {'url': '%s?_task=mail&_mbox=%s&_uid=%s&_action=edit' % (root, quote(desk.c['mail']['drafts'], safe=''), uid),
            'kind': 'roundcube'}
