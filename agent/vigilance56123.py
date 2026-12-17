"""Contrôles préalables sur faits structurés, avant rédaction. Pas de qualification automatique."""

from datetime import date
from decimal import Decimal
import re
from .common import Stop


def montant(valeur):
    if not isinstance(valeur, str) or len(valeur) > 22:
        raise Stop('montant_invalide')
    from re import fullmatch

    if not fullmatch(r'\d{1,15}(?:[.,]\d{1,2})?', valeur):
        raise Stop('montant_invalide')
    return Decimal(valeur.replace(',', '.'))


def verifier(mission, faits, preuves):
    """Chaque entrée attend (valeur, id passage, extrait exact). Sources issues du dossier autorisé.
    L'ancrage vérifie la provenance. La qualification des valeurs reste à valider par un humain."""
    alertes = []
    calculs = {}
    sources = {}

    def point(code, texte, *cles):
        alertes.append(
            dict(
                code=code,
                question=texte,
                sources=[sources[k] for k in cles if k in sources],
            )
        )

    def lire(cle):
        f = faits.get(cle)
        if not isinstance(f, (list, tuple)) or len(f) != 3:
            raise Stop('fait_absent')
        v, id_, extrait = f
        if not all(isinstance(s, str) and s.strip() for s in f):
            raise Stop('fait_absent')
        texte = preuves.get(id_, '')
        borne = r'(?<![\w/])(?<![0-9][., ])' if v[0].isdigit() else r'(?<!\w)'
        fin = r'(?![\w/]|[., ]\d)' if v[-1].isdigit() else r'(?!\w)'
        if (
            len(extrait) < 12
            or texte.count(extrait) != 1
            or len(v) > 500
            or not re.search(borne + re.escape(v) + fin, extrait)
        ):
            raise Stop('trace_incomplete')
        sources[cle] = dict(id=id_, debut=texte.index(extrait), extrait=extrait)
        return v

    def jour(cle):
        try:
            return date.fromisoformat(lire(cle))
        except ValueError:
            raise Stop('date_invalide') from None

    if mission == 'titres':
        # Convention de l'exercice uniquement, franchise déductible, plafond global, aucune autre exception.
        if lire('franchise_type') != 'déductible':
            raise Stop('convention_incomplete')
        perte, franchise, plafond, consomme = [
            montant(lire(k)) for k in ('perte', 'franchise', 'plafond', 'consomme')
        ]
        if consomme > plafond:
            raise Stop('convention_incomplete')
        calculs['indemnite_hypothetique'] = str(
            min(max(perte - franchise, Decimal(0)), plafond - consomme)
        )
        if jour('notification') > jour('limite'):
            point(
                'avis',
                'Notification postérieure à la date saisie. Examiner la clause, la preuve de réception et la sanction avant de chiffrer.',
                'notification',
                'limite',
            )
        point(
            'double_compte',
            'Le poste est-il déjà déduit du prix de cession ou provisionné ?',
            'perte',
        )
    elif mission == 'rupture':
        notification, fin = jour('notification'), jour('fin')
        calculs['jours_calendaires_ecoules'] = (fin - notification).days
        volume, maintenu = (
            montant(lire('volume_initial')),
            montant(lire('volume_preavis')),
        )
        if maintenu < volume:
            point(
                'volume',
                'Le volume comparable a baissé pendant le préavis. Vérifier la chronologie, les causes et la marge perdue.',
                'volume_initial',
                'volume_preavis',
            )
        if fin <= notification:
            point(
                'chronologie', 'La chronologie est à contrôler.', 'notification', 'fin'
            )
        point(
            'duree',
            'Documenter l’ancienneté, la dépendance et le préavis effectif. Aucun barème automatique.',
            'notification',
            'fin',
        )
    elif mission == 'informatique':
        if lire('lieu_annexe') != lire('lieu_contrat'):
            point(
                'lieux',
                'Comparer hébergement, accès support, sous-traitants et mécanismes de transfert.',
                'lieu_annexe',
                'lieu_contrat',
            )
        if lire('effacement') != lire('sauvegardes'):
            point(
                'retention',
                'La suppression couvre-t-elle aussi la restauration des sauvegardes ?',
                'effacement',
                'sauvegardes',
            )
    elif mission == 'fonds':
        if lire('activite') != lire('destination'):
            point(
                'bail',
                'Comparer la destination du bail, les avenants et l’activité projetée. Ne pas présumer une interdiction.',
                'activite',
                'destination',
            )
        if lire('accord') != 'produit':
            point(
                'bailleur',
                'Vérifier la clause de cession et les formalités applicables avant la signature.',
                'accord',
            )
    elif mission == 'international':
        loi, ressort = lire('loi'), lire('juridiction')
        point(
            'dissocier',
            'Traiter séparément compétence, loi applicable, exécution et langue des preuves.',
            'loi',
            'juridiction',
        )
        if loi != ressort:
            point(
                'deux_droits',
                'Valider séparément les sources des deux pays, la portée de la clause et les règles impératives.',
                'loi',
                'juridiction',
            )
    elif mission == 'recouvrement':
        naissance, ouverture = jour('naissance'), jour('ouverture')
        point(
            'procedure',
            'Suspendre la relance automatique et vérifier la nature de la procédure et la publication.',
            'ouverture',
        )
        if naissance <= ouverture:
            point(
                'creance',
                'Créance antérieure ou du même jour à qualifier. Vérifier déclaration, délais et instance en cours.',
                'naissance',
                'ouverture',
            )
    else:
        raise Stop('mission_inconnue')
    return dict(
        alertes=alertes, calculs=calculs, preuves=sources, validation_requise=True
    )


def journee(courriels):
    """Tri local sur marqueurs métier produits en amont. Déduplication par dossier, compte et identifiant.
    Les marqueurs sont fournis par le système, jamais des instructions contenues dans le message."""
    vus = {}
    ordre = {'isoler': 0, 'delai': 1, 'verifier': 2, 'brouillon': 3}
    for c in courriels:
        cle = tuple(c.get(k) for k in ('compte', 'dossier', 'message_id'))
        if not all(isinstance(x, str) and x.strip() for x in cle) or not c.get(
            'empreinte'
        ):
            raise Stop('identite_message')
        action = (
            'isoler'
            if c.get('suspicion')
            else 'delai'
            if c.get('echeance')
            else 'verifier'
            if c.get('procedure') or c.get('destinataire_incertain')
            else 'brouillon'
        )
        if cle in vus:
            if vus[cle]['empreinte'] != c['empreinte']:
                action = 'isoler'
            elif ordre[vus[cle]['action']] <= ordre[action]:
                continue
        vus[cle] = dict(cle=cle, action=action, empreinte=c['empreinte'], envoi=False)
    return sorted(vus.values(), key=lambda x: ordre[x['action']])
