"""5.6.121 (lot P12, SG6) : validation d'un jeton d'horodatage RFC 3161 par pyHanko, appelable de deux façons.

- **Dans le processus d'AxiorHub** (postes Windows et macOS, image Docker) : ``horodatage56121.verifier_pyhanko`` appelle ``valider``.
- **Dans l'environnement séparé du serveur Linux** (``/opt/axiorhub-mail-agent/pyhanko56121``, installé par le paquet Debian ; Ubuntu fournit
  une cryptography trop ancienne pour pyHanko et le Python du système n'est jamais modifié) : ce fichier est exécuté par le Python de cet
  environnement, en mode isolé (``python -I -B pyhanko_aide56121.py``), sans rien importer d'AxiorHub. Entrée sur l'entrée standard :
  ``{"jeton": base64, "empreinte": base64, "ancres": [base64 DER, ...]}`` ; sortie : une ligne JSON, le même verdict que ``valider``.

Aucune recherche en ligne (``allow_fetching=False``) : ni révocation ni certificat téléchargés ; aucune donnée ne sort.
"""
import asyncio
import base64
import json
import sys

ENTREE_MAX = 4 * 1024 * 1024


def _version(module, distribution):
    """``__version__`` du module, sinon la version de la distribution installée (pyHanko 0.34 n'expose pas ``__version__``)."""
    v = getattr(module, '__version__', '')
    if v:
        return str(v)
    try:
        from importlib.metadata import version
        return version(distribution)
    except Exception:   # noqa: BLE001
        return ''


def valider(jeton, empreinte, ancres=()):
    """Verdict de pyHanko : {'disponible', 'version', 'intact', 'valide', 'confiance'} ; ``{'disponible': True, 'erreur': ...}`` si la
    validation n'a pas pu se faire (le contrôle propre d'AxiorHub reste, dans tous les cas)."""
    try:
        import pyhanko
        from asn1crypto import cms, x509 as ax
        from pyhanko_certvalidator import ValidationContext
        from pyhanko.sign.validation.generic_cms import validate_tst_signed_data
        from pyhanko.sign.validation.status import TimestampSignatureStatus
        sd = cms.ContentInfo.load(bytes(jeton))['content']
        vc = ValidationContext(trust_roots=[ax.Certificate.load(bytes(x)) for x in ancres or ()], allow_fetching=False)
        kw = asyncio.run(validate_tst_signed_data(sd, vc, bytes(empreinte)))
        st = TimestampSignatureStatus(**kw)
        return {'disponible': True, 'version': _version(pyhanko, 'pyhanko'), 'intact': bool(st.intact), 'valide': bool(st.valid),
                'confiance': getattr(st, 'trust_problem_indic', None) is None and getattr(st, 'validation_path', None) is not None}
    except Exception as ex:   # noqa: BLE001 — verdict de pyHanko indisponible : le contrôle d'AxiorHub reste
        return {'disponible': True, 'erreur': type(ex).__name__}


def versions():
    """Versions présentes dans l'environnement (contrôle après installation)."""
    import cryptography
    import pyhanko
    import pyhanko_certvalidator
    from pyhanko.sign.validation.generic_cms import validate_tst_signed_data   # noqa: F401 — la validation s'importe
    return {'pyhanko': _version(pyhanko, 'pyhanko'), 'certvalidator': _version(pyhanko_certvalidator, 'pyhanko-certvalidator'),
            'cryptography': _version(cryptography, 'cryptography'), 'python': '%d.%d.%d' % sys.version_info[:3]}


def _b64(valeur):
    return base64.b64decode(str(valeur or '').encode('ascii'), validate=True)


def main():
    if sys.argv[1:] == ['--versions']:
        try:
            sys.stdout.write(json.dumps(versions()) + '\n')
            return 0
        except Exception as ex:   # noqa: BLE001
            sys.stdout.write(json.dumps({'erreur': type(ex).__name__}) + '\n')
            return 1
    try:
        brut = sys.stdin.buffer.read(ENTREE_MAX + 1)
        if len(brut) > ENTREE_MAX:
            raise ValueError('entree_trop_longue')
        d = json.loads(brut.decode('utf-8'))
        jeton, empreinte = _b64(d['jeton']), _b64(d['empreinte'])
        ancres = [_b64(x) for x in d.get('ancres') or []][:20]
    except (ValueError, KeyError, TypeError, UnicodeError):
        sys.stdout.write(json.dumps({'disponible': True, 'erreur': 'entree_invalide'}) + '\n')
        return 2
    sys.stdout.write(json.dumps(valider(jeton, empreinte, ancres)) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
