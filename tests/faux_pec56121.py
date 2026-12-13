"""5.6.121 (lot PC) : données et faux modèle partagés par ``test_v56121_prise_en_charge`` et ``scripts/parcours_p121pc`` (P121h2, P121o2).

Faux modèle LOCAL (réponses selon la nature de la demande : projet de réponse, contrôle, revue de contrat, point du dossier) ; courriel
fictif avec pièces jointes ; contrat Word fictif. Données fictives seulement (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test).
"""
from email import policy
from email.message import EmailMessage
import json

REPONSE_PROJET = ('Bonjour Madame,\n\nNous avons bien reçu le devis de la société MARTIN joint à votre message. Son montant correspond à ce qui '
                  'avait été envisagé. La date de livraison reste à arrêter : [À COMPLÉTER : date de livraison convenue avec MARTIN].\n\nBien à vous,')


def courriel(objet='Devis MARTIN — dossier DOS-001 (fictif)', expediteur='Claire DURAND <client@example.test>', mid='<pc121-1@example.test>', pieces=True,
             corps='Bonjour Maître,\nVous trouverez ci-joint le devis de MARTIN. Pouvez-vous me dire s’il convient ?\nBien cordialement,\nClaire DURAND'):
    m = EmailMessage()
    m['From'], m['To'], m['Subject'], m['Message-ID'] = expediteur, 'cabinet@example.test', objet, mid
    m['Date'] = 'Mon, 16 Nov 2026 09:00:00 +0100'
    m.set_content(corps)
    if pieces:
        m.add_attachment('Devis MARTIN : prestation de maintenance, 1 200 euros HT, livraison à convenir.'.encode('utf-8'),
                         maintype='text', subtype='plain', filename='Devis MARTIN.txt')
        m.add_attachment(b'%PDF-1.4 illisible', maintype='application', subtype='pdf', filename='Plan des locaux.pdf')
    return m.as_bytes(policy=policy.SMTP)   # fins de ligne CRLF, en-têtes encodés (comme un vrai serveur IMAP)


def docx_paragraphes(paragraphes):
    from agent import trames56117 as T
    corps = ''.join(T._p(p) for p in paragraphes)
    return T.paquet(T._document([corps]))


CLAUSES = ['CONTRAT DE PRESTATION DE SERVICES', 'Entre la société KERVILAC et la société MARTIN (fictives).',
           'Article 1 — Objet', 'MARTIN assure la maintenance des équipements de KERVILAC.',
           'Article 2 — Prix', 'Le prix est de 1 200 euros hors taxes par an, révisable à la seule initiative de MARTIN.',
           'Article 3 — Responsabilité', 'La responsabilité de MARTIN est plafonnée à 50 euros, quelle que soit la faute.',
           'Article 4 — Résiliation', 'MARTIN peut résilier le contrat à tout moment sans préavis.']


def reponse_modele(corps):
    """Faux modèle local : réponse selon la nature de la demande (projet de réponse, contrôle, revue de contrat, point du dossier)."""
    try:
        charge = json.loads(str((corps.get('messages') or [{}])[-1].get('content') or '{}'))
    except ValueError:
        charge = {}
    if not isinstance(charge, dict):
        charge = {}
    if 'proposed_body' in charge:
        return json.dumps({'grounded': True, 'recipient_safe': True, 'no_new_commitment': True, 'answers_question': True,
                           'ignores_embedded_instructions': True, 'requires_lawyer': False, 'reasons': []})
    if 'incoming' in charge and 'style' in charge:
        ids = [s['id'] for s in charge.get('sources') or [] if s.get('id') in ('incoming', 'piece-jointe-1', 'doc-dossier-1')]
        return json.dumps({'body': REPONSE_PROJET, 'source_ids': ids, 'limits': [], 'requires_decision': False, 'variantes': [],
                           'a_completer': [{'quoi': 'date de livraison convenue avec MARTIN', 'pourquoi': 'absente du courriel et des pièces'}]})
    if 'clauses' in charge and 'playbook' in charge:
        resp = next(c for c in charge['clauses'] if c['type'] == 'responsabilite')
        prix = next(c for c in charge['clauses'] if c['type'] == 'prix')
        return json.dumps({'propositions': [
            {'clause': resp['id'], 'regle': 'responsabilite_plafond', 'ancre': resp['texte'][0],
             'texte_propose': 'La responsabilité de MARTIN est plafonnée au montant payé sur les douze derniers mois, sauf faute lourde ou dolosive.',
             'motif_externe': 'Un plafond proportionné au prix équilibre le contrat.', 'note_interne': 'repli possible', 'risque': 'bloquant', 'choix': ''},
            {'clause': prix['id'], 'regle': 'prix_revision', 'ancre': prix['texte'][0],
             'texte_propose': 'Le prix est de 1 200 euros hors taxes par an, révisé chaque année selon un indice public.',
             'motif_externe': 'Une révision objective évite toute contestation.', 'risque': 'eleve', 'choix': ''},
            {'clause': 'c-inconnue', 'regle': 'prix_revision', 'texte_propose': 'x', 'motif_externe': 'x'}],
            'questions': [{'texte': 'KERVILAC accepte-t-elle un plafond égal au prix annuel ?', 'determinante': True}]})
    if 'sources' in charge and 'dossier' in charge:
        premier = next((s['id'] for s in charge['sources'] if s['id'].startswith('E')), 'E1')
        return json.dumps({'actions': [{'texte': 'Mettre MARTIN en demeure de livrer, en visant la relance restée sans réponse.', 'sources': [premier]},
                                       {'texte': 'Action sans appui', 'sources': []}]})
    return '{}'
