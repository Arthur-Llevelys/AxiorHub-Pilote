"""5.6.128 (P19) : fiche société et parties remplies depuis les registres, à partir du SIREN.

Sources (déjà présentes, réutilisées telles quelles) : API Recherche d'entreprises (data.gouv) et BODACC (``registres5688``, gratuits),
identité du registre national des entreprises de l'INPI (outil ``registre.identite``, compte gratuit du cabinet, « à qualifier »), alertes
de procédure collective et de radiation (``societe5688``), documents de l'INPI rangés dans le dossier (``inpi5688`` : derniers statuts,
3 derniers actes, 2 derniers comptes, sous-dossier « Registre »). Pappers et Infogreffe restent disponibles par leurs API officielles
(collecte Pappers avec plafond de crédits, fiche d'identité Infogreffe payante) ; aucun site n'est piloté par le navigateur.

Trois usages :
- **Corporate** : « Remplir depuis les registres » sur la fiche d'une société → proposition champ par champ (valeur actuelle, valeur du
  registre, source, date), gardée jusqu'à la décision ; l'avocat coche ce qu'il retient ; seuls les champs cochés sont écrits ; une valeur
  saisie n'est jamais remplacée sans être cochée ; les dirigeants du registre absents de la fiche sont proposés ;
- **cession de fonds ou de droit au bail** : la désignation de la partie (cédant, cessionnaire, bailleur) est PROPOSÉE avec sa source
  (``cessions5684.propose`` : jamais confirmée d'office, une contradiction ouvre un point à trancher) ; une procédure collective ou une
  radiation ouvre un point de décision ;
- **modèles (bail commercial ou professionnel, autres actes)** : à côté d'un champ de partie, le SIREN remplit la désignation (le champ
  déjà rempli n'est remplacé qu'après confirmation) et les alertes s'affichent.
Une source en panne n'est jamais un résultat : « non vérifié ». Rien n'est envoyé ailleurs qu'aux registres publics et au compte INPI.
"""
import re

from .common import Stop, fold

PREFIXE = 'm56128/registres/'
REGLAGE = 'registres56128:societe:%s'
CHAMPS_SOCIETE = (('denomination', 'Dénomination'), ('forme', 'Forme'), ('capital', 'Capital (€)'), ('siege', 'Siège'), ('rcs', 'Greffe (RCS)'))
CHAMPS_PARTIES = ('cedant', 'cessionnaire', 'bailleur')
QUALITES_REPRESENTANT = ('président', 'gérant', 'directeur général', 'président du conseil', 'liquidateur')
MESSAGES = {'siren_invalide': 'Numéro SIREN invalide (neuf chiffres, ou un SIRET de quatorze chiffres).',
            'entreprise_inconnue': 'Aucune entreprise ne porte ce SIREN dans l’annuaire public.',
            'registres_indisponibles': 'Les registres publics ne répondent pas : rien n’est vérifié pour l’instant, réessayez plus tard.',
            'proposition_absente': 'Aucune proposition en attente : relancez « Remplir depuis les registres ».',
            'champ_partie_inconnu': 'Partie inconnue pour cette opération.', 'role_insuffisant': 'Réservé à l’avocat, à l’administrateur ou à l’assistant.'}


def _montant(cap):
    try:
        v = float(str((cap or {}).get('montant') or '').replace(',', '.'))
    except ValueError:
        return ''
    return ('%d' % v) if v == int(v) else ('%.2f' % v)


def _greffe(rcs):
    m = re.match(r'\s*RCS\s+(.*?)\s+\d{3}\s?\d{3}\s?\d{3}\s*$', str(rcs or ''), re.I)
    return m.group(1).strip() if m else ''


def _forme_code(libelle):
    from .corporate5636 import FORMS
    t = fold(libelle or '')
    if not t:
        return ''
    if 'unipersonnelle' in t and 'actions simplifiee' in t:
        return 'SASU' if 'SASU' in FORMS else 'SAS'
    if 'unipersonnelle' in t and 'responsabilite limitee' in t:
        return 'EURL' if 'EURL' in FORMS else 'SARL'
    meilleurs = sorted(((len(fold(v[0])), k) for k, v in FORMS.items() if fold(v[0]) and fold(v[0]) in t), reverse=True)
    return meilleurs[0][1] if meilleurs else ''


def fiche(desk, siren, owner='cabinet', role='avocat'):
    """Fiche consolidée : identité, dirigeants, représentant, alertes, sources ; ``non_verifie`` si une source n'a pas répondu."""
    from . import registres5688 as RG, societe5688 as SO
    siren = RG.norm_siren(siren)
    try:
        ent = RG.entreprise(desk, siren)
    except RG.SourceIndisponible:
        raise Stop('registres_indisponibles') from None
    if ent is None:
        raise Stop('entreprise_inconnue')
    sources = ['%s, lu le %s' % (ent['source'], str(ent['date_lecture'])[:10])]
    limites = []
    try:
        annonces = RG.annonces(desk, siren, limit=100)['annonces']
        sources.append('BODACC')
    except RG.SourceIndisponible:
        annonces = None
        limites.append('BODACC non consulté (source indisponible) : procédures collectives et radiations non vérifiées.')
    alertes = []
    if annonces is not None:
        alertes = [a for a in SO.alertes_collective(annonces) + SO.alertes_radiation(ent, annonces)]
    inpi = None
    try:
        from .connexions5652 import call_tool
        inpi = call_tool(desk, owner, role, 'registre.identite', {'siren': siren})
        inpi = inpi.get('resultat', inpi) if isinstance(inpi, dict) else None
        if inpi:
            sources.append('INPI (registre national des entreprises, à qualifier)')
    except Exception:   # noqa: BLE001 — compte INPI non réglé ou en panne : dit, jamais deviné
        limites.append('Identité INPI non lue (compte INPI non réglé ou indisponible).')
    forme_libelle = ent.get('forme_juridique') or (inpi or {}).get('forme_juridique') or ''
    dirigeants = [d for d in ent.get('dirigeants') or [] if d.get('nom')]
    rep = next((d for d in dirigeants if any(q in fold(d.get('qualite') or '') for q in (fold(x) for x in QUALITES_REPRESENTANT))), dirigeants[0] if dirigeants else None)
    out = {'siren': siren, 'denomination': ent.get('nom') or (inpi or {}).get('denomination') or '', 'forme_libelle': forme_libelle,
           'forme': _forme_code(forme_libelle), 'capital': _montant(ent.get('capital')), 'siege': ent.get('adresse') or (inpi or {}).get('adresse') or '',
           'rcs_mention': ent.get('rcs') or '', 'rcs': _greffe(ent.get('rcs')), 'etat': ent.get('etat') or '', 'dirigeants': dirigeants,
           'representant': rep, 'alertes': [{'niveau': a.get('niveau'), 'titre': a.get('titre'), 'texte': a.get('texte')} for a in alertes],
           'sources': sources, 'limites': limites, 'non_verifie': bool(limites) and annonces is None, 'date': str(ent.get('date_lecture'))[:10]}
    out['designation'] = designation(out)
    return out


def designation(f):
    """« ZORVAL SAS, société par actions simplifiée au capital de 10 000 €, dont le siège est … , immatriculée au RCS de … sous le numéro …,
    représentée par … en sa qualité de … » ; une donnée absente reste « [À COMPLÉTER] »."""
    def ac(x, quoi):
        return x or '[À COMPLÉTER : %s]' % quoi
    capital = ''
    if f.get('capital'):
        capital = ' au capital de %s €' % '{:,}'.format(int(float(f['capital']))).replace(',', ' ') if float(f['capital']) == int(float(f['capital'])) else \
            ' au capital de %s €' % f['capital']
    rep = f.get('representant') or {}
    nom_rep = ' '.join(x for x in (rep.get('prenoms', '').split(' ')[0] if rep.get('prenoms') else '', rep.get('nom', '')) if x).strip()
    numero = '%s %s %s' % (f['siren'][:3], f['siren'][3:6], f['siren'][6:])
    return ('%s, %s%s, dont le siège est situé %s, immatriculée au RCS de %s sous le numéro %s, représentée par %s en sa qualité de %s' % (
        ac(f.get('denomination'), 'dénomination'), ac(f.get('forme_libelle', '').lower(), 'forme'), capital or ' au capital de [À COMPLÉTER] €',
        ac(f.get('siege'), 'siège'), ac(f.get('rcs'), 'greffe'), numero, ac(nom_rep, 'représentant'), ac((rep.get('qualite') or '').lower(), 'qualité')))


# ------------------------------------------------------------------------------------------------ Corporate
def proposer_societe(desk, cid, siren, owner='cabinet', role='avocat'):
    from . import corporate5636 as CO
    c = CO.company(desk, cid)
    f = fiche(desk, siren or c.get('siren') or '', owner, role)
    lignes = []
    for cle, libelle in CHAMPS_SOCIETE:
        actuel, registre = str(c.get(cle) or ''), str(f.get(cle) or '')
        if not registre:
            continue
        lignes.append({'champ': cle, 'libelle': libelle, 'actuel': actuel, 'registre': registre, 'different': fold(actuel) != fold(registre)})
    connus = {fold(o['name']) for o in CO.officers(desk, cid)}
    dirigeants = []
    for d in f['dirigeants']:
        nom = ' '.join(x for x in (d.get('prenoms', '').split(' ')[0] if d.get('prenoms') else '', d.get('nom', '')) if x).strip()
        if nom and fold(nom) not in connus:
            dirigeants.append({'nom': nom, 'qualite': d.get('qualite') or '', 'type': d.get('type') or ''})
    proposition = {'siren': f['siren'], 'lignes': lignes, 'dirigeants': dirigeants, 'alertes': f['alertes'], 'sources': f['sources'],
                   'limites': f['limites'], 'date': f['date'], 'par': str(owner)[:80]}
    desk.setting(REGLAGE % cid, proposition)
    desk.audit('registres56128_proposition', {'societe': cid, 'siren': f['siren'], 'champs': len(lignes), 'par': str(owner)[:80]})
    differents = sum(1 for l in lignes if l['different'])
    return {'message': 'Registres lus : %d valeur(s) différente(s) de la fiche, %d dirigeant(s) absent(s). Cochez ce que vous retenez : rien '
                       'n’est écrit avant.' % (differents, len(dirigeants)), 'proposition': proposition}


def appliquer_societe(desk, cid, data, owner='cabinet'):
    """Écrit seulement les champs cochés (``champ_<clé>``) et les dirigeants cochés (``dirigeant_<n>``) ; la proposition est ensuite retirée."""
    import uuid
    from . import corporate5636 as CO
    p = desk.settings(REGLAGE % cid, None)
    if not p:
        raise Stop('proposition_absente')
    c = CO.company(desk, cid)
    retenus = {l['champ']: l['registre'] for l in p['lignes'] if data.get('champ_' + l['champ']) in (True, 'on', '1', 'true')}
    if retenus or (p.get('siren') and not c.get('siren')):
        nouveau = dict(c, **retenus)
        if not c.get('siren'):
            nouveau['siren'] = p['siren']
        CO.company_save(desk, nouveau, owner)
    ajoutes = 0
    for i, d in enumerate(p['dirigeants']):
        if data.get('dirigeant_%d' % i) in (True, 'on', '1', 'true'):
            fonction = 'Président' if 'president' in fold(d['qualite']) else 'Gérant' if 'gerant' in fold(d['qualite']) else (d['qualite'] or 'Dirigeant')
            desk.db.execute('INSERT INTO officers5636 VALUES(?,?,?,?,?,?,?,?)', (uuid.uuid4().hex, cid, '', d['nom'], fonction[:60], '', '', 'registres56128'))
            ajoutes += 1
    desk.db.execute('DELETE FROM settings WHERE key=?', (REGLAGE % cid,))
    desk.db.commit()
    desk.audit('registres56128_applique', {'societe': cid, 'champs': sorted(retenus), 'dirigeants': ajoutes, 'par': str(owner)[:80]})
    return {'message': '%d champ(s) et %d dirigeant(s) repris des registres ; le reste de la fiche est inchangé.' % (len(retenus), ajoutes)}


def documents_societe(desk, cid):
    from . import corporate5636 as CO, inpi5688
    c = CO.company(desk, cid)
    if not c.get('siren'):
        raise Stop('siren_invalide')
    if not c.get('matter'):
        raise Stop('societe_sans_dossier')
    parti = inpi5688.demander(desk, c['siren'], c['matter'], repos=False)
    return {'message': 'Statuts, actes et comptes demandés à l’INPI : ils arrivent dans le sous-dossier « Registre » du dossier.' if parti
            else 'Demande déjà faite il y a peu : les documents arrivent dans « Registre ».'}


def carte_societe_html(desk, prefix, c):
    from html import escape as e
    p = desk.settings(REGLAGE % c['id'], None)
    corps = ('<form class="m5-form m5-inline" data-api="%ssociete/proposer" data-reload="1"><input type="hidden" name="company" value="%s">'
             '<label>SIREN <input name="siren" value="%s" inputmode="numeric" maxlength="17"></label><button class="ax-btn ghost" type="submit">Remplir depuis '
             'les registres</button><p role="status" class="m5-status"></p></form>') % (PREFIXE, e(c['id'], quote=True), e(c.get('siren') or '', quote=True))
    if c.get('siren') and c.get('matter'):
        corps += ('<form class="m5-form m5-inline" data-api="%ssociete/documents" data-reload="1"><input type="hidden" name="company" value="%s">'
                  '<button class="ax-btn ghost" type="submit">Ranger statuts, actes et comptes (INPI) dans le dossier</button>'
                  '<p role="status" class="m5-status"></p></form>') % (PREFIXE, e(c['id'], quote=True))
    if p:
        lignes = ''.join('<tr><td><label><input type="checkbox" name="champ_%s"%s> %s</label></td><td>%s</td><td>%s</td></tr>' % (
            l['champ'], ' checked' if l['different'] and not l['actuel'] else '', e(l['libelle']), e(l['actuel'] or '—'), e(l['registre'])) for l in p['lignes'])
        dirs = ''.join('<li><label><input type="checkbox" name="dirigeant_%d"> %s — %s</label></li>' % (i, e(d['nom']), e(d['qualite'] or 'qualité non dite'))
                       for i, d in enumerate(p['dirigeants']))
        alertes = ''.join('<li class="rg128-%s"><strong>%s</strong> : %s</li>' % (e(a.get('niveau') or ''), e(a.get('titre') or ''), e(a.get('texte') or ''))
                          for a in p['alertes'])
        corps += ('<h4>Proposition des registres (SIREN %s, %s)</h4>%s<form class="m5-form" data-api="%ssociete/appliquer" data-reload="1">'
                  '<input type="hidden" name="company" value="%s"><table class="vf-table"><thead><tr><th>Retenir</th><th>Fiche actuelle</th>'
                  '<th>Registre</th></tr></thead><tbody>%s</tbody></table>%s<p class="ax-muted">Sources : %s.%s Rien n’est écrit sans case cochée ; une '
                  'valeur déjà saisie n’est cochée d’office que si elle est vide.</p><button class="ax-btn" type="submit">Reprendre les éléments cochés</button>'
                  '<p role="status" class="m5-status"></p></form>') % (
            e(p['siren']), e(p['date']), '<ul class="rg128-alertes">%s</ul>' % alertes if alertes else '', PREFIXE, e(c['id'], quote=True),
            lignes or '<tr><td colspan="3">Aucune valeur lue.</td></tr>', ('<p>Dirigeants du registre absents de la fiche :</p><ul>%s</ul>' % dirs) if dirs else '',
            e(' ; '.join(p['sources'])), (' ' + e(' '.join(p['limites']))) if p['limites'] else '')
    return '<section class="ax-card rg128" id="registres56128"><h3>Registres (data.gouv, BODACC, INPI)</h3>%s</section>' % corps


# ------------------------------------------------------------------------------------------------ cessions de fonds et de droit au bail
def proposer_partie_cession(desk, did, champ, siren, owner='cabinet', role='avocat'):
    from . import cessions5684 as CE, inpi5688
    if champ not in CHAMPS_PARTIES:
        raise Stop('champ_partie_inconnu')
    dos = CE.load(desk, did)
    if champ not in {f[0] for f in CE.FIELDS[dos['kind']]}:
        raise Stop('champ_partie_inconnu')
    f = fiche(desk, siren, owner, role)
    origine = 'Registres (%s)' % ', '.join(f['sources'])[:110]
    CE.propose(desk, dos['id'], champ, f['designation'], origine, excerpt='SIREN %s, lu le %s' % (f['siren'], f['date']), by='registres')
    for a in f['alertes']:
        if a.get('niveau') in ('alerte', 'attention', 'verifier'):
            CE._decision(desk, dos['id'], '%s : %s (%s)' % (a.get('titre') or 'Alerte', CE._field_label(dos['kind'], champ), f['denomination']),   # pylint: disable=protected-access
                         a.get('texte') or '', 'informations')
    desk.db.commit()
    documents = ''
    matter = dos.get('matter') or (dos.get('data') or {}).get('matter') or ''
    if matter:
        try:
            if inpi5688.demander(desk, f['siren'], matter, repos=True):
                documents = ' Statuts, actes et comptes demandés à l’INPI (sous-dossier « Registre »).'
        except Stop:
            documents = ''
    desk.audit('registres56128_partie', {'operation': dos['id'], 'champ': champ, 'siren': f['siren'], 'alertes': len(f['alertes']), 'par': str(owner)[:80]})
    return {'message': 'Désignation proposée pour « %s » (à confirmer dans le tableau)%s%s.' % (
        CE._field_label(dos['kind'], champ), ' ; %d alerte(s) ouverte(s) en point à trancher' % len(f['alertes']) if f['alertes'] else '', documents)}   # pylint: disable=protected-access


def formulaire_cession_html(dos):
    from html import escape as e
    from . import cessions5684 as CE
    champs = [k for k in CHAMPS_PARTIES if k in {f[0] for f in CE.FIELDS[dos['kind']]}]
    options = ''.join('<option value="%s">%s</option>' % (k, e(CE._field_label(dos['kind'], k))) for k in champs)   # pylint: disable=protected-access
    return ('<section class="ax-card rg128"><h3>Parties : remplir depuis les registres</h3><form class="m5-form m5-inline" data-api="%scession/partie" '
            'data-reload="1"><input type="hidden" name="id" value="%s"><label>Partie <select name="champ">%s</select></label><label>SIREN '
            '<input name="siren" inputmode="numeric" maxlength="17" required></label><button class="ax-btn ghost" type="submit">Proposer la désignation</button>'
            '<p role="status" class="m5-status"></p></form><p class="ax-muted">Annuaire public, BODACC et INPI : la désignation arrive « proposée » avec sa '
            'source dans le tableau ci-dessus ; une procédure collective ou une radiation ouvre un point à trancher.</p></section>') % (
        PREFIXE, e(dos['id'], quote=True), options)


# ------------------------------------------------------------------------------------------------ routes
def statiques():
    return {'/static/v56128-registres.js': 'text/javascript'}


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    return method == 'POST' and reste in ('partie', 'societe/proposer', 'societe/appliquer', 'societe/documents', 'cession/partie') and \
        role in ('administrateur', 'avocat', 'assistant')


def _json(data, status='200 OK'):
    import json
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        from .web440 import check_post
        d = check_post(env, auth)
        if reste == 'partie':
            f = fiche(desk, d.get('siren'), owner, role)
            return _json({'designation': f['designation'], 'alertes': f['alertes'], 'sources': f['sources'], 'limites': f['limites'],
                          'message': 'Désignation tirée des registres (%s) : à relire.' % ', '.join(f['sources'])})
        if reste == 'societe/proposer':
            return _json(proposer_societe(desk, str(d.get('company') or ''), d.get('siren'), owner, role))
        if reste == 'societe/appliquer':
            return _json(appliquer_societe(desk, str(d.get('company') or ''), d, owner))
        if reste == 'societe/documents':
            return _json(documents_societe(desk, str(d.get('company') or '')))
        return _json(proposer_partie_cession(desk, str(d.get('id') or ''), str(d.get('champ') or ''), d.get('siren'), owner, role))
    except Stop as ex:
        code = str(ex).split(':')[0]
        from .erreurs5634 import explain
        return _json({'error': code, 'message': MESSAGES.get(code) or explain(code)},
                     {'role_insuffisant': '403 Forbidden', 'entreprise_inconnue': '404 Not Found', 'registres_indisponibles': '503 Service Unavailable'}
                     .get(code, '422 Unprocessable Entity'))
