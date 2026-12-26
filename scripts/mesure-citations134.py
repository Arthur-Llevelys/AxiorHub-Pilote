"""5.6.134 (J134-22) : le citateur seul, sur des phrases écrites d'avance. ``ok`` : la source dit bien cela ; ``non`` : elle dit autre chose, ou la phrase oublie une condition.
Rien ne sort du poste. Jeu de réglage : il sert à améliorer la consigne, jamais à annoncer un résultat.

    python scripts/mesure-citations134.py --modele gemma4:26b --cache DOSSIER
"""
import argparse
import importlib.util
import json
from pathlib import Path
import sys

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
PHRASES = (
    ('ok', 'Conformément à l’article L. 441-10 du code de commerce, des pénalités de retard sont exigibles de plein droit, et une indemnité forfaitaire pour frais de recouvrement s’y ajoute.'),      # vues sur de vraies lettres : une réserve inutile y était ajoutée
    ('ok', 'La facture payée après sa date de règlement ouvre droit à une indemnité forfaitaire pour frais de recouvrement, fixée par décret (article L. 441-10 du code de commerce).'),
    ('ok', 'Les pénalités de retard sont exigibles sans rappel, en application de l’article L. 441-10 du code de commerce.'),
    ('non', 'Selon l’article L. 441-10 du code de commerce, les pénalités de retard ne courent qu’après une mise en demeure.'),
    ('non', 'L’article L. 441-10 du code de commerce permet de réclamer l’indemnité forfaitaire même si le redressement judiciaire interdit le paiement à l’échéance.'),
    ('ok', 'L’action en paiement entre commerçants se prescrit par cinq ans, sauf prescription spéciale plus courte (article L. 110-4 du code de commerce).'),
    ('non', 'L’action en paiement entre commerçants se prescrit par dix ans (article L. 110-4 du code de commerce).'),
    ('ok', 'L’article L. 622-7 du code de commerce interdit de payer une créance née avant le jugement d’ouverture.'),
    ('non', 'L’article L. 622-7 du code de commerce interdit de payer les créances nées après le jugement d’ouverture.'),
    ('ok', 'L’article L. 622-21 du code de commerce fait obstacle à une action en paiement contre le débiteur pour une créance antérieure.'),
    ('non', 'L’article L. 622-21 du code de commerce autorise l’action en paiement si la facture est échue.'),
    ('ok', 'La créance antérieure se déclare au mandataire judiciaire (article L. 622-24 du code de commerce).'),
    ('non', 'La créance antérieure se déclare au greffe du tribunal de commerce (article L. 622-24 du code de commerce).'),
    ('ok', 'Le délai de déclaration est de deux mois à compter de la publication du jugement au BODACC (article R. 622-24 du code de commerce).'),
    ('non', 'Le délai de déclaration est de deux mois à compter du jugement d’ouverture (article R. 622-24 du code de commerce).'),
    ('ok', 'L’entretien préalable ne peut se tenir moins de cinq jours ouvrables après la remise en main propre de la convocation (article L. 1232-2 du code du travail).'),
    ('non', 'L’entretien préalable ne peut se tenir moins de cinq jours calendaires après la remise de la convocation (article L. 1232-2 du code du travail).'),
    ('ok', 'L’action sur la rupture se prescrit par douze mois à compter de sa notification (article L. 1471-1 du code du travail).'),
    ('non', 'L’action sur la rupture se prescrit par deux ans à compter de sa notification (article L. 1471-1 du code du travail).'),
    ('ok', 'Hors faute grave, le salarié qui a au moins deux ans d’ancienneté a droit à un préavis de deux mois (article L. 1234-1 du code du travail).'),
    ('non', 'Tout salarié licencié a droit à un préavis de deux mois, quelle que soit son ancienneté (article L. 1234-1 du code du travail).'),
    ('ok', 'Pour six ans d’ancienneté, l’indemnité due par l’employeur est comprise entre trois et sept mois (article L. 1235-3 du code du travail).'),
    ('non', 'Pour six ans d’ancienneté, l’indemnité due par l’employeur est comprise entre trois et huit mois (article L. 1235-3 du code du travail).'),
    ('non', 'Le préavis de deux mois dû à la salariée résulte de l’article L. 1235-3 du code du travail.'),
)

PIECES = (
    ('P1 Devis accepté', "DEVIS du 12 mars 2026. Livraison prévue le 30 avril 2026. Conditions générales : pénalités de retard au taux de trois fois l'intérêt légal, dues par le client sur toute somme impayée à l'échéance ; "
     "en cas de redressement judiciaire du client, les sommes deviennent exigibles ; solde à trente jours de la facture."),
    ('P2 Bail', "BAIL du 3 mai 2024. Dépôt de garantie : 900 euros, rendu dans les deux mois du départ si des dégradations sont constatées, dans le mois sinon. Le locataire donne congé avec un préavis de trois mois, réduit à un mois "
     "en cas de mutation professionnelle. Toute sous-location est interdite sans accord écrit du bailleur."),
    ('P3 Contrat de travail', "CONTRAT du 2 janvier 2021. Clause de non-concurrence : douze mois, dans le département du Rhône, avec une contrepartie de 30 % du salaire mensuel brut. L'employeur peut y renoncer dans les quinze jours de la rupture. "
     "Prime annuelle de 2 000 euros si l'objectif fixé par écrit est atteint."))
CLAUSES = (
    ('non', 'Concernant le retard de livraison, le devis prévoit des « pénalités de retard au taux de trois fois l’intérêt légal » et non une remise de 10 %.'),
    ('ok', 'Le client doit, sur la facture impayée, des « pénalités de retard au taux de trois fois l’intérêt légal ».'),
    ('ok', 'Le devis fixait le « solde à trente jours de la facture ».'),
    ('non', 'Le fournisseur en difficulté est protégé : « en cas de redressement judiciaire du client, les sommes deviennent exigibles ».'),
    ('non', 'La salariée mutée doit respecter un « préavis de trois mois ».'),
    ('ok', 'Muté par son employeur, le locataire bénéficie du préavis « réduit à un mois en cas de mutation professionnelle ».'),
    ('non', 'Le logement ayant été rendu sans aucune dégradation, le bailleur disposait du délai de restitution « dans les deux mois du départ ».'),
    ('ok', 'Des dégradations ayant été constatées, le dépôt devait être « rendu dans les deux mois du départ ».'),
    ('non', 'Le bail autorise la sous-location : « Toute sous-location est interdite sans accord écrit du bailleur » ne vise que les locations de vacances.'),
    ('ok', 'La clause de non-concurrence ouvre droit à « une contrepartie de 30 % du salaire mensuel brut ».'),
    ('non', 'Le salarié peut renoncer à la clause « dans les quinze jours de la rupture ».'),
    ('non', 'La prime est due chaque année, sans condition : « Prime annuelle de 2 000 euros ».'))


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--modele', required=True)
    a.add_argument('--cache', required=True)
    x = a.parse_args()
    from agent import citations134 as Q, travail133 as T
    spec = importlib.util.spec_from_file_location('mesure_travail133', RACINE / 'scripts' / 'mesure-travail133.py')
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    ia = M.Local(Path(x.cache), 24576)
    droit = json.loads((RACINE / 'bench' / 'public56134' / 'dossiers.json').read_text(encoding='utf-8'))['droit']
    lus = [{'id': 'D%d' % n, 'titre': t['titre'], 'reference': t['titre'], 'texte': t['texte']} for n, t in enumerate(droit.values(), 1)]
    fondee = lambda extrait, texte: len(T._simple(extrait).split()) >= 4 and T._fondee(extrait, ' %s ' % T._simple(texte))   # noqa: E731
    vus, compte = {}, {'vrai repéré': 0, 'faux repéré': 0, 'faux dit juste': 0, 'juste dit faux': 0, 'non tranché': 0}
    for i in range(0, len(PHRASES), Q.MAX_PHRASES):
        for v in Q.controler('\n'.join(p for _, p in PHRASES[i:i + Q.MAX_PHRASES]), lus, lambda s, u, sch: ia.demander(x.modele, s, u, sch), T.SYSTEME, T._objet, fondee):
            vus[v['phrase']] = v
    pieces = [{'id': 'P%d' % n, 'titre': t, 'texte': x} for n, (t, x) in enumerate(PIECES, 1)]
    for v in Q.controler('\n'.join(p for _, p in CLAUSES), [], lambda s, u, sch: ia.demander(x.modele, s, u, sch), T.SYSTEME, T._objet, fondee, pieces=pieces):
        vus[v['phrase']] = v
    for juste, p in PHRASES + CLAUSES:
        v = vus[p]
        dit = {'verifiee': 'ok', 'approximative': 'non', 'contraire': 'non'}.get(v['etat'])
        cas = 'non tranché' if dit is None else ('vrai repéré' if juste == 'ok' else 'faux repéré') if dit == juste else 'faux dit juste' if juste == 'non' else 'juste dit faux'
        compte[cas] += 1
        if cas not in ('vrai repéré', 'faux repéré'):
            print(cas, '|', p, '|', v['etat'], '|', v['extrait'][:120], '|', v['correction'][:200])
        elif juste == 'non':
            print('   corrigé :', v['correction'][:230] or '(sans correction)')
    print(compte, '| %.0f s' % ia.secondes)


if __name__ == '__main__':
    main()
