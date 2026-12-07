"""5.6.118 (lot D, point 4) : Indy — saisie guidée par défaut, navigateur supervisé derrière un réglage désactivé.

Décision 8 de l'avocat (cahier 5.6.118, § 5) : Indy n'est automatisé par le navigateur que si ses conditions d'utilisation le permettent ;
sinon, SAISIE GUIDÉE : AxiorHub prépare la fiche (dans l'ordre des écrans d'Indy : client, document, lignes, mentions, totaux attendus),
l'avocat la recopie dans Indy, enregistre le brouillon, puis indique sa référence et joint le PDF exporté ; le PDF est rouvert et contrôlé
(total TTC et client) avant d'être joint au projet de courriel (``factures56118.saisie``).

Les conditions d'utilisation d'Indy n'ont pas pu être relues dans cette livraison : la saisie guidée est la voie PAR DÉFAUT, et
l'automatisation reste derrière ``indy.automatisation_navigateur`` (désactivé par défaut, réglé par l'administrateur après lecture des
conditions). Même activée, elle passe par le navigateur supervisé (``navigateur5673``) avec le profil « indy » du lot K1 (opérations
« Finaliser », « Envoyer », « Encaisser »… refusées avant tout événement envoyé à la page ; écran inconnu : « À reprendre ») ; la personne se
connecte elle-même ; et la preuve reste la même : référence et PDF contrôlé, jamais le compte rendu de la séance.
"""
import json
import re

from .common import Stop

SITE = 'app.indy.fr'
MESSAGE_GUIDEE = ('Indy : saisie guidée. Recopiez la fiche dans Indy et enregistrez le brouillon (sans le finaliser), puis indiquez sa '
                  'référence et joignez le PDF exporté : AxiorHub le rouvre et le contrôle avant de préparer le projet de courriel.')
MESSAGE_REGLAGE = ('L’automatisation d’Indy par le navigateur est désactivée (Paramètres › Indy) tant que ses conditions d’utilisation '
                   'n’ont pas été relues. ')


def automatisation_activee(desk):
    cfg = desk.c.get('indy') if isinstance(getattr(desk, 'c', None), dict) else None
    return bool(isinstance(cfg, dict) and cfg.get('automatisation_navigateur') is True)


def lien(desk=None):
    """Adresse d'Indy d'après son profil versionné (lot K1)."""
    try:
        from .profils_sites56118 import par_id
        p = par_id('indy')
        if p is not None and p.origines:
            return re.sub(r':443$', '', p.origines[0])
    except Exception:   # noqa: BLE001 — profils illisibles : adresse connue
        pass
    return 'https://' + SITE


def voie(desk, owner, role):
    """(voie, message) : « saisie_guidee » par défaut ; « indy_navigateur » seulement si le réglage est activé ET que le navigateur supervisé
    peut ouvrir Indy (poste connecté, site autorisé, profil installé) — sinon saisie guidée avec la raison."""
    if not automatisation_activee(desk):
        return 'saisie_guidee', MESSAGE_REGLAGE + MESSAGE_GUIDEE
    from . import executeur56118 as X
    nav = X.etat_navigateur(desk, owner)
    c = X._par_navigateur({'id': 'indy_navigateur', 'site': SITE, 'profil': 'indy'}, nav, '')
    if c.statut == 'navigateur' and nav.poste:
        return 'indy_navigateur', ('Indy par le navigateur supervisé : connectez-vous vous-même ; l’agent prépare le brouillon et s’arrête avant '
                                   '« Finaliser » ou « Envoyer ». Indiquez ensuite la référence et joignez le PDF exporté.')
    raison = c.message or c.question or 'Navigateur supervisé indisponible.'
    return 'saisie_guidee', raison + ' ' + MESSAGE_GUIDEE


def consigne(fiche):
    """Consigne de la séance (données de la fiche validée seulement) ; montants déjà calculés par AxiorHub."""
    from .factures56118 import euros, totaux, TAUX
    c = fiche['client']
    lignes = '; '.join('« %s » : %d × %s HT, TVA %s' % (l['libelle'], l['quantite'], euros(l['prix_ht_centimes'] or 0), TAUX[l['tva_pour_mille']])
                       for l in fiche['lignes'])
    t = totaux(fiche)
    texte = ('Dans Indy (%s), prépare un BROUILLON de %s pour le client « %s »%s. Lignes : %s. Total TTC attendu : %s. Date : %s. Enregistre en '
             'brouillon puis arrête-toi : ne finalise pas, n’émets pas, n’envoie rien, n’encaisse rien. Relève la référence du brouillon.') % (
        SITE, 'devis' if fiche['type'] == 'devis' else 'facture', c['denomination'], (' (SIREN %s)' % c['siren']) if c['siren'] else '', lignes,
        euros(t['ttc_centimes']), fiche['date'])
    return re.sub(r'\s+', ' ', texte)[:1900]


def lancer_seance(desk, owner, role, ident, fiche, dossier=''):
    """Séance du navigateur supervisé (réglage activé seulement). Échec de lancement : la fiche reste en saisie guidée, avec la raison."""
    from . import factures56118 as F
    try:
        from . import navigateur5673 as N
        out = N.manager(desk.c).start(owner, consigne(fiche), dossier, role)
        seance = {'id': str((out or {}).get('id') or ''), 'etat': str((out or {}).get('state') or 'en_cours')}
        message = 'Séance du navigateur supervisé lancée : suivez-la dans « Navigateur ». La preuve restera la référence et le PDF contrôlé.'
    except Stop as ex:
        seance = {'id': '', 'etat': 'non_lancee', 'motif': str(ex).split(':')[0][:60]}
        message = 'Séance non lancée (%s) : ' % seance['motif'] + MESSAGE_GUIDEE
    r = F._row(desk, ident)
    resultat = json.loads(r['resultat_json'] or '{}')
    resultat['seance'] = seance
    F._maj(desk, ident, resultat_json=json.dumps(resultat, ensure_ascii=False), message=message[:600])
    return seance
