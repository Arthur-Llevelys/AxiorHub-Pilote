"""5.6.119 (lot C, C4) : formulaire PDF fictif SANS champs remplissables, écrit à la main (aucun outil externe).

Page A4 (595 × 842 points) : un grand cadre de section (ignoré : trop haut pour un champ), un cadre « Nom du client », une ligne de saisie
« Adresse du client », un cadre « Juridiction » dessiné sous une transformation (``cm``), deux cases « Société » et « Association », un
cadre « Numéro RG » doublé d'un trait au même endroit (une seule zone attendue). Données fictives seulement.
"""


def _objet(n, corps):
    return b'%d 0 obj\n' % n + corps + b'\nendobj\n'


def pdf_plat(texte_seul=False, vide=False):
    """Octets du PDF fictif. ``texte_seul`` : libellés sans aucun tracé ; ``vide`` : page sans tracé ni texte (comme une numérisation)."""
    dessin = b'' if texte_seul or vide else (
        b'0.5 w 40 60 515 620 re S\n'                              # grand cadre de section : jamais une zone
        b'160 744 300 20 re S\n'                                    # cadre « Nom du client »
        b'160 700 m 480 700 l S\n'                                  # ligne de saisie « Adresse du client »
        b'q 1 0 0 1 10 0 cm 150 640 200 18 re S Q\n'                # cadre « Juridiction » (décalé de 10 points par cm)
        b'60 600 10 10 re S 200 600 10 10 re S\n'                   # cases « Société » et « Association »
        b'160 560 120 18 re S 160 560 m 280 560 l S\n')             # cadre « Numéro RG » et son trait du bas (une seule zone)
    texte = b'' if vide else (
        b'BT /F1 10 Tf 50 750 Td (Nom du client) Tj ET\n'
        b'BT /F1 10 Tf 50 704 Td (Adresse du client) Tj ET\n'
        b'BT /F1 10 Tf 50 645 Td (Juridiction) Tj ET\n'
        b'BT /F1 10 Tf 74 601 Td (Soci\xe9t\xe9) Tj ET\n'
        b'BT /F1 10 Tf 214 601 Td (Association) Tj ET\n'
        b'BT /F1 10 Tf 50 565 Td (Num\xe9ro RG) Tj ET\n'
        b'BT /F1 14 Tf 50 800 Td (Formulaire fictif DOS-001) Tj ET\n')
    contenu = dessin + texte
    objets = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>',
        b'<< /Length %d >>\nstream\n' % len(contenu) + contenu + b'\nendstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
    ]
    sortie = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    positions = []
    for i, corps in enumerate(objets, 1):
        positions.append(len(sortie))
        sortie += _objet(i, corps)
    debut = len(sortie)
    sortie += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objets) + 1)
    for p in positions:
        sortie += b'%010d 00000 n \n' % p
    sortie += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objets) + 1, debut)
    return bytes(sortie)
