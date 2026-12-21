"""5.6.128 (P13) : page Corporate plus ergonomique — parcours guidé, aperçu des actes avant production, pièces à joindre et formalités.

- **Parcours guidé** (``static/v56128-corporate.js``) : le formulaire de l'opération (inchangé : même enregistrement, mêmes actes) est
  présenté une question à la fois, avec l'avancement, « Précédent », « Suivant » et « Tout afficher » ; ce que la fiche de la société
  connaît déjà (siège, dirigeants, ville, cabinet) arrive prérempli et se vérifie au passage.
- **Aperçu des actes** (route ``corporate/apercu``) : texte des actes génériques cochés avec les valeurs saisies, AVANT toute production ;
  rien n'est écrit (ni fiche, ni registre, ni fichier) ; les mentions restant « [À COMPLÉTER] » sont comptées. Un modèle Word du cabinet
  s'aperçoit dans Word après la préparation (dit).
- **Pièces et formalités** : liste de repères par opération, à vérifier par l'avocat (jamais présentée comme exhaustive).
"""
import re

from .common import Stop

PIECES = {
    'agoa': ('Comptes annuels de l’exercice (bilan, compte de résultat, annexe)', 'Rapport de gestion, s’il est requis pour la société',
             'Rapport du commissaire aux comptes, le cas échéant', 'Procès-verbal des décisions signé',
             'Formalité : dépôt des comptes annuels au greffe (délai légal à vérifier)'),
    'siege': ('Décision de transfert signée', 'Statuts mis à jour, certifiés conformes', 'Justificatif de jouissance du nouveau local (bail, '
              'contrat de domiciliation, attestation)', 'Annonce légale', 'Formalité : modification au guichet unique des entreprises'),
    'dirigeant': ('Décision de nomination signée', 'Acceptation des fonctions', 'Déclaration de non-condamnation et de filiation',
                  'Pièce d’identité du nouveau dirigeant', 'Lettre de démission, le cas échéant', 'Annonce légale',
                  'Formalité : modification au guichet unique des entreprises'),
    'modification': ('Décision signée', 'Statuts mis à jour, certifiés conformes', 'Annonce légale',
                     'Formalité : modification au guichet unique des entreprises'),
    'cession': ('Acte de cession signé', 'Agrément du cessionnaire, si les statuts l’exigent', 'Ordre de mouvement (actions) ou formalités '
                'd’opposabilité de la cession (parts sociales)', 'Mise à jour du registre des mouvements ou des statuts',
                'Enregistrement de l’acte et droits correspondants (à vérifier)'),
    'diligence': ('Décision signée', 'Pièces justificatives propres à la diligence', 'Annonce légale, si elle est requise',
                  'Formalité au guichet unique des entreprises, si elle est requise'),
    'creation': ('Statuts signés', 'Liste des souscripteurs', 'Attestation de dépôt des fonds', 'Justificatif du siège',
                 'Déclaration de non-condamnation des dirigeants et pièces d’identité', 'Annonce légale de constitution',
                 'Déclaration des bénéficiaires effectifs', 'Formalité : immatriculation au guichet unique des entreprises'),
}
MAX_LIGNES = 80
A_COMPLETER = re.compile(r'\[À COMPLÉTER[^\]]*\]')


def pieces_html(kind):
    from html import escape as e
    items = PIECES.get(kind) or ()
    if not items:
        return ''
    return ('<fieldset class="co128-pieces"><legend>Pièces à joindre et formalités</legend><ul>%s</ul><p class="ax-muted">Repères usuels, '
            'à vérifier et à compléter selon la société et l’opération.</p></fieldset>') % ''.join('<li>%s</li>' % e(x) for x in items)


def _derives(desk, c, kind, d):
    """Valeurs que l'enregistrement calcule (nouveau dirigeant, dirigeant sortant, ancien siège), recalculées SANS écriture."""
    if kind == 'dirigeant':
        d['entrant'] = ' '.join(x for x in (d.get('entrant_prenom'), str(d.get('entrant_nom') or '').upper()) if x).strip() or '[À COMPLÉTER : dirigeant]'
        if d.get('sortant'):
            row = desk.db.execute('SELECT name FROM officers5636 WHERE id=? AND company=?', (d['sortant'], c['id'])).fetchone()
            if row:
                d['sortant_nom'] = row['name']
    elif kind == 'siege':
        d['ancien_siege'] = c.get('siege') or '[À COMPLÉTER]'
    return d


def apercu(desk, data):
    """Texte des actes génériques cochés avec les valeurs saisies ; aucune écriture (lecture seule de la fiche de la société)."""
    from . import corporate5636 as CO
    kind = str(data.get('kind') or '')
    if kind not in CO.OPERATIONS or kind == 'creation':
        raise Stop('operation_inconnue' if kind not in CO.OPERATIONS else 'apercu_creation_indisponible')
    c = CO.company(desk, str(data.get('company') or ''))
    d = _derives(desk, c, kind, CO._clean_data(desk, kind, data))   # pylint: disable=protected-access
    nature = CO.FORMS.get(c['forme'], ('', ''))[1]
    docs = [x for x in CO.documents_of(kind, nature) if data.get('doc_' + x, x not in CO.OPTIONAL_DOCS) not in (False, '', '0', 'false', None)]
    mapping = desk.settings(CO.SETTINGS_TEMPLATES, {}) or {}
    try:
        ctx = CO.build_context(desk, c, kind, d, docs)          # sans client : aucun PDF lu, aucun modèle appelé
    except Stop as ex:
        raise Stop('apercu_incomplet:%s' % str(ex).split(':')[0]) from None
    actes, manques = [], 0
    for doc in docs:
        titre = CO.DOCS[doc][0]
        if mapping.get(doc):
            actes.append({'acte': doc, 'titre': titre, 'cabinet': True, 'lignes': [], 'a_completer': 0})
            continue
        lignes = [t for t, _gras in CO._fill(CO.DOCS[doc][1], ctx)][:MAX_LIGNES]   # pylint: disable=protected-access
        n = sum(len(A_COMPLETER.findall(x)) for x in lignes)
        manques += n
        actes.append({'acte': doc, 'titre': titre, 'cabinet': False, 'lignes': lignes, 'a_completer': n})
    return {'actes': actes, 'a_completer': manques, 'pieces': list(PIECES.get(kind) or ()),
            'message': ('Aperçu : %d acte(s) ; %d mention(s) « à compléter ». Rien n’a été enregistré ni produit.' % (len(actes), manques))}
