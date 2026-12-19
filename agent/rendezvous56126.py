"""5.6.126 (lot RV) : préparation des rendez-vous CLIENT — compléments de la fiche existante (``meeting500``, préparée 48 h avant, sans IA).

- **Rendez-vous client** reconnu sans deviner : un contact rattaché au dossier comme client (``contact_links5636``) dont le nom ou
  l'adresse figure dans le titre, la description ou le lieu, ou le mot « client » dans le titre.
- **Questions à poser** : contradictions ouvertes entre éléments du dossier (``assertions5689.contradictions``), lacunes d'information
  (``memoire5651.gaps``), faits proposés à faire confirmer.
- **Pièces à demander** : lacunes qui portent sur une pièce ou un justificatif.
- **Honoraires en attente** : factures impayées connues (cache de facturation, lecture seule) et temps non facturé (``time500.summary``).
- **La veille** : carte « Demain » dans Aujourd'hui, avec le lien vers chaque fiche.
Chaque ligne garde sa source ; rien n'est inventé ; aucun modèle n'est appelé.
"""
from datetime import date, timedelta
from html import escape as e
import re

from .common import fold

PIECE = re.compile(r'\b(piece|pieces|justificatif|document|copie|contrat|facture|releve|attestation|bulletin|avis|kbis|statuts)\b')


def _clients(desk, mid):
    try:
        return [dict(r) for r in desk.db.execute("SELECT c.name, c.first_name, c.company, c.email FROM contact_links5636 l JOIN contacts5636 c ON c.id=l.contact "
                                                 "WHERE l.matter=? AND l.role='client'", (mid,))]
    except Exception:   # noqa: BLE001 — carnet absent
        return []


def est_client(desk, mid, ev):
    texte = fold(' '.join(str(ev.get(k) or '') for k in ('title', 'description', 'location')))
    for c in _clients(desk, mid):
        for cle in (c.get('email'), c.get('name'), c.get('company')):
            v = fold(str(cle or '')).strip()
            if len(v) >= 3 and v in texte:
                return True, 'contact client du dossier mentionné (%s)' % (c.get('name') or c.get('company') or c.get('email'))
    if re.search(r'\bclient(e)?\b', fold(str(ev.get('title') or ''))):
        return True, 'mot « client » dans le titre'
    return False, ''


def completer(desk, content, mid, ev):
    s = content.setdefault('sections', {})
    client, raison = est_client(desk, mid, ev)
    content['client'] = {'oui': client, 'raison': raison}
    questions, pieces = [], []
    try:
        from .assertions5689 import contradictions
        for c in contradictions(desk, mid)[:6]:
            questions.append({'texte': 'Clarifier : « %s » / « %s »' % (c['nouvelle']['statement'][:160], c['connue']['statement'][:160]),
                              'source': ' ; '.join(x for x in c.get('sources') or [] if x)[:200]})
    except Exception:   # noqa: BLE001
        pass
    try:
        from .memoire5651 import gaps
        for g in gaps(desk, mid)[:10]:
            if g['kind'] not in ('information', 'decision'):
                continue
            cible = pieces if PIECE.search(fold(g['expected'])) else questions
            cible.append({'texte': g['expected'][:200], 'source': g['reason'][:200] or 'lacune du dossier'})
    except Exception:   # noqa: BLE001
        pass
    a_valider = s.get('faits_a_valider')
    if a_valider:
        questions.append({'texte': 'Faire confirmer %d fait(s) proposé(s) du dossier.' % (a_valider if isinstance(a_valider, int) else len(a_valider)),
                          'source': 'mémoire du dossier'})
    honoraires = []
    try:
        from .time500 import summary
        r = summary(desk, mid)
        for f in (r.get('unpaid') or {}).get('invoices') or []:
            if float(f.get('balance') or 0) > 0:
                honoraires.append('Facture %s : %s %s restant dû (échéance %s)' % (f.get('number') or '', f.get('balance'), f.get('currency') or '', f.get('due_date') or '—'))
        if r.get('to_bill_cents'):
            honoraires.append('Temps non facturé : %.2f' % (r['to_bill_cents'] / 100))
    except Exception:   # noqa: BLE001
        pass
    s['questions_a_poser'], s['pieces_a_demander'], s['honoraires_en_attente'] = questions[:12], pieces[:10], honoraires[:8]
    return content


def lignes_markdown(content):
    s, out = content.get('sections', {}), []
    if (content.get('client') or {}).get('oui'):
        out += ['## Rendez-vous client', '', '- %s' % content['client']['raison'], '']
    for titre, cle in (('Questions à poser', 'questions_a_poser'), ('Pièces à demander', 'pieces_a_demander')):
        if s.get(cle):
            out += ['## ' + titre, ''] + ['- %s (source : %s)' % (x['texte'], x['source']) for x in s[cle]] + ['']
    if s.get('honoraires_en_attente'):
        out += ['## Honoraires en attente', ''] + ['- ' + x for x in s['honoraires_en_attente']] + ['']
    return out


def html(content):
    s, out = content.get('sections', {}), []
    if (content.get('client') or {}).get('oui'):
        out.append('<p class="vf-note"><strong>Rendez-vous client</strong> — %s.</p>' % e(content['client']['raison']))
    for titre, cle in (('Questions à poser', 'questions_a_poser'), ('Pièces à demander', 'pieces_a_demander')):
        if s.get(cle):
            out.append('<h3>%s</h3><ul>%s</ul>' % (e(titre), ''.join('<li>%s <span class="vf-note">(source : %s)</span></li>' % (e(x['texte']), e(x['source'])) for x in s[cle])))
    if s.get('honoraires_en_attente'):
        out.append('<h3>Honoraires en attente</h3><ul>%s</ul>' % ''.join('<li>%s</li>' % e(x) for x in s['honoraires_en_attente']))
    return '<div class="rv126">%s</div>' % ''.join(out) if out else ''


def carte_veille(desk, prefix, owner, role, today=None):
    """Carte « Demain » : rendez-vous de demain rattachés à un dossier lisible, avec le lien vers leur fiche."""
    try:
        from .meeting500 import upcoming
        from .acces5697 import Acteur, peut_lire_dossier
        demain = ((today or date.today()) + timedelta(days=1)).isoformat()
        evs = [x for x in upcoming(desk, days=1, past_days=0, today=today) if str(x['starts'])[:10] == demain and x['matter']
               and peut_lire_dossier(desk, Acteur(owner, role), x['matter'])]
    except Exception:   # noqa: BLE001 — l'accueil s'affiche toujours
        return ''
    if not evs:
        return ''
    items = ''.join('<li><a href="%s">%s</a> — %s · %s</li>' % (e('%s/rendez-vous?event=%s#fiche' % (prefix, x['id']), quote=True), e(x['title']),
                                                            e(str(x['starts'])[11:16] or 'journée'), e(x['matter_label'] or '')) for x in evs[:8])
    return ('<section class="rv126 carte" aria-label="Rendez-vous de demain"><h2>Demain</h2><p class="vf-note">Fiches préparées : état du dossier, '
            'questions à poser, pièces à demander, honoraires en attente.</p><ul>%s</ul></section>' % items)
