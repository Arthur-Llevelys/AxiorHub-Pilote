"""5.6.121 (lot SVB, SV5) : banc de qualité des brouillons, rejouable — règle de livraison.

    python3 scripts/banc-qualite.py                      # rejoue le banc et le compare à la référence enregistrée
    python3 scripts/banc-qualite.py --json SORTIE.json   # écrit aussi le détail (mesures et cas)
    python3 scripts/banc-qualite.py --enregistrer-reference   # après une amélioration voulue : nouvelle référence (à relire et à versionner)

Le banc (``agent/banc_qualite56121.py``) tourne dans une base temporaire, sur des cas fictifs (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001…,
example.test), avec un faux modèle local : aucun service n'est contacté (toute résolution de nom et toute connexion hors de l'hôte local sont
refusées pendant le banc). Sortie : 0 = livrable (aucune mesure ne recule au-delà de la tolérance) ; 1 = NON LIVRABLE (au moins une mesure
recule) ; 2 = référence absente ou illisible.
"""
import argparse
import json
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / 'scripts' / 'banc-qualite-reference.json'
LOCAUX = ('127.0.0.1', 'localhost', '::1')


def bloquer_reseau():
    """Toute résolution de nom ou connexion hors de l'hôte local échoue pendant le banc (aucun service réel, aucune requête DNS)."""
    vrai_getaddrinfo, vraie_connexion = socket.getaddrinfo, socket.create_connection

    def getaddrinfo(hote, *a, **k):
        if hote not in LOCAUX:
            raise OSError('banc de qualité : résolution de nom interdite (%s)' % hote)
        return vrai_getaddrinfo(hote, *a, **k)

    def create_connection(adresse, *a, **k):
        if adresse[0] not in LOCAUX:
            raise OSError('banc de qualité : connexion interdite (%s)' % (adresse[0],))
        return vraie_connexion(adresse, *a, **k)
    socket.getaddrinfo, socket.create_connection = getaddrinfo, create_connection


def main(argv=None):
    parser = argparse.ArgumentParser(description='Banc de qualité des brouillons (AxiorHub 5.6.121, SV5).')
    parser.add_argument('--reference', default=str(REFERENCE), help='référence enregistrée (JSON)')
    parser.add_argument('--enregistrer-reference', action='store_true', help='écrit les mesures obtenues comme nouvelle référence')
    parser.add_argument('--json', default='', help='écrit le détail du passage dans ce fichier')
    parser.add_argument('--tolerance', type=float, default=None, help='écart toléré par mesure (défaut : celui du banc)')
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    bloquer_reseau()
    from agent import banc_qualite56121 as B
    resultat = B.lancer()
    print('Banc de qualité : %d cas, %d rédactions du faux modèle.' % (len(resultat['cas']), resultat['appels_modele']))
    for groupe, valeurs in resultat['mesures'].items():
        print('  %-8s %s' % (groupe, ', '.join('%s = %s' % (k, v) for k, v in sorted(valeurs.items()))))
    if args.json:
        Path(args.json).write_text(json.dumps(resultat, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if args.enregistrer_reference:
        B.ecrire_reference(args.reference, resultat)
        print('Référence enregistrée : %s' % args.reference)
        return 0
    try:
        reference = B.lire_reference(args.reference)
    except (OSError, ValueError, KeyError) as ex:
        print('Référence absente ou illisible (%s) : %s' % (args.reference, ex))
        return 2
    verdict = B.comparer(resultat['mesures'], reference, B.TOLERANCE if args.tolerance is None else args.tolerance)
    for x in verdict['progres']:
        print('  progrès : %(groupe)s / %(mesure)s : %(reference)s → %(actuel)s' % x)
    for x in verdict['reculs']:
        print('  RECUL : %(groupe)s / %(mesure)s : %(reference)s → %(actuel)s' % x)
    if not verdict['livrable']:
        print('NON LIVRABLE : les mesures du banc de qualité reculent par rapport à la référence.')
        return 1
    print('Livrable : aucune mesure du banc de qualité ne recule.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
