"""5.6.122 (lot CJ1, cahier 5.6.122 « Cahier joint du 2026-12-13 », § 40) : témoins des anomalies B01 à B13 et essais du routage.

Témoins repris du kit du cahier joint (tests/regressions.py, routage.py, modeles.py), sans réseau : bases SQLite en mémoire, clé de
signature d'essai générée en mémoire, données fictives. Chaque anomalie reproduite sur la 5.6.121 (13 écarts) doit rester corrigée.
"""
import base64
import contextlib
import hashlib
import io
import json
import pathlib
import runpy
import sqlite3
import struct
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agent import packs56121 as P, cadrage56121 as C, juridiction56120 as J, selection_sources5697 as S
from agent import competences5632 as K, registre5634 as R, banque56121 as B, fiscal_pack56121 as F
from agent.common import Stop

Path = pathlib.Path
ICI = Path(__file__).resolve().parent


def field(x): return struct.pack('>I',len(x))+x
def signer(dest):
    key=Ed25519PrivateKey.generate()
    pub=key.public_key().public_bytes(serialization.Encoding.OpenSSH,serialization.PublicFormat.OpenSSH)
    dest.write_bytes(b'axiorhub-pilote '+pub+b'\n')
    def sign(raw):
        header=field(b'axiorhub-release')+field(b'')+field(b'sha512')
        msg=b'SSHSIG'+header+field(hashlib.sha512(raw).digest())
        s=b'SSHSIG'+struct.pack('>I',1)+field(base64.b64decode(pub.split()[1]))+header+field(field(b'ssh-ed25519')+field(key.sign(msg)))
        return b'-----BEGIN SSH SIGNATURE-----\n'+base64.encodebytes(s)+b'-----END SSH SIGNATURE-----\n'
    return sign

class Desk:
    def __init__(self):
        self.db=sqlite3.connect(':memory:')
        self.c={}
        self._schema_key=object()
        self.db.executescript('CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT);'+J.SCHEMA+P.SCHEMA+C.SCHEMA)
    def settings(self,k,d=None):
        row=self.db.execute('select value from settings where key=?',(k,)).fetchone()
        return json.loads(row[0]) if row else d
    def audit(self,*a): pass
    def setting(self,k,v): self.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(k,json.dumps(v)))
def archive(code='FR',missing=False):
    data,_=P._lire_dossier(P.RACINE/code)
    meta=json.loads(data['pack.json'])
    meta['version']+=1
    for name in ('cadrage.json','profil.json','playbook.json','metier.json'):
        d=json.loads(data[name])
        d['version']=meta['version']
        if name=='cadrage.json':d['droit']='Version TEST importée du droit. '+d['droit']
        data[name]=json.dumps(d,ensure_ascii=False).encode()
        meta['empreintes'][name]=P.empreinte_piece(data[name])
    data['pack.json']=json.dumps(meta).encode()
    if missing:del data['cadrage.json']
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for name,value in data.items():z.writestr(name,value)
    return buf.getvalue()
admin=('demo','administrateur')
def tests(folder):
    desk=Desk()
    trust=folder/'allowed_signers'
    sign=signer(trust)
    raw=archive()
    proposal=P.proposer_import(desk,admin,raw,sign(raw),signataires=trust)
    P.decider_import(desk,admin,proposal['id'],True,True)
    assert 'Version TEST' in P.piece(desk,'FR','cadrage.json')['droit']
    yield 1,'Version TEST' in C.couches(desk,droit='FR')['texte_droit'],'cadrage actif après import'
    try: result=C.couches(None,droit='CA')['droit']
    except Stop:result='bloqué'
    yield 2,result=='bloqué','droit CA ambigu, résultat '+result
    zone=S.choisir_famille('Rédige en anglais une assignation en référé expertise',droit='FR')[:2]
    yield 3,zone==('france','FR'),'langue de sortie, famille '+repr(zone)
    f=S.familles_de(R.catalog()['pappers_mcp'],'CA-QC')
    yield 4,f==[('registres','FR')],'Pappers sous CA-QC '+repr(f)
    row={'id':'fiscal-es','version':1,'enabled':True,'missing':[],'manifest':json.dumps({'jurisdictions':['ES'],'situations':['expertise']})}
    with patch.object(K,'available_capabilities',return_value=[]),patch.object(K,'listing',return_value=[row]),patch.object(K,'_row',return_value=row):
        chosen=K.resolve(desk,'assignation en référé expertise',auto=True)
    yield 5,not chosen,'compétence ES candidate sous FR '+str([x['id'] for x in chosen])
    fam=S.choisir_famille('Dispute',droit='US')[:2]
    yield 6,fam==S.familles_de({'territories':['US']},'US')[0],'famille par défaut US '+repr(fam)
    rows=B.lire_csv('Relevé de compte\nDate,Description,Amount\n10/12/2026,Facture,125.00')
    yield 7,len(rows)==1 and rows[0]['montant_cents']==12500,'CSV avec préambule, lignes '+str(len(rows))
    def tx(x):
        return F.calculer(desk,{'fiscal':{'taxe_pack_reglee': True,'taxe_libelle':'Tax','taxe_taux':'19'}},{'choix_fiscal':{'taux':x}},[])[0]['taux']
    both=tx(0),tx('0')
    yield 8,both==('0','0'),'taux numérique puis texte '+str(both)
    met=P.piece(None,'DE','metier.json')
    met['feries']['regles']=[{'type':'fixe','nom':'Essai fictif','mois':2,'jour':29}]
    errors=P.valider_metier(met,'DE')
    ok=bool(errors)
    if not errors:
        with patch.object(P,'piece',return_value=met):
            try:ok=P.feries('DE',2027)==[]
            except ValueError:ok=False
    yield 9,ok,'29 février en année commune, filtre ou calcul correct'
    meta=P.piece(None,'FR','profil.json')
    meta['version']=True
    yield 10,bool(P.valider_cj(meta,'FR','profil.json')),'version booléenne rejetée par le validateur de profil'
    desk.setting(J.SETTING,dict(droit='FR',version=2,cle='essai-0001',modifie_par='demo'))
    try:
        J.enregistrer_droit_cabinet(desk,'demo','administrateur',dict(droit='DE',cle='essai-0001',version=1,confirme=True))
        ok=False
    except Stop:ok=True
    yield 11,ok,'réemploi de la clé avec droit différent rejeté'
    raw=archive('DE',True)
    try:
        pp=P.proposer_import(desk,admin,raw,sign(raw),signataires=trust)
        P.decider_import(desk,admin,pp['id'],True,True)
        ok=False
    except Stop:ok=True
    yield 12,ok,'mise à jour sans cadrage annoncé refusée'
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        f=P._lire_dossier(P.RACINE/'DE')[0]
        doc=json.loads(f['cadrage.json'])
        doc['droit']='Origine modifiée en attente de recalcul. '+doc['droit']
        f['cadrage.json']=json.dumps(doc).encode()
        (root/'DE').mkdir()
        for k,v in f.items():
            (root/'DE'/k).parent.mkdir(exist_ok=True,parents=True)
            (root/'DE'/k).write_bytes(v)
        with patch.object(P,'RACINE',root),patch.object(C,'DOSSIER_PACKS',root),patch.object(C,'_PIECES',{}):
            assert P.piece(None,'DE','cadrage.json') is None
            yield 13,C.lire_piece('DE','cadrage') is None,'pièce écartée par le lecteur commun également écartée par le cadrage'
    desk.db.close()


class Temoins(unittest.TestCase):
    def test_B01_a_B13_corriges(self):
        with tempfile.TemporaryDirectory() as t:
            resultats = list(tests(Path(t)))
        self.assertEqual(len(resultats), 13)
        for i, ok, message in resultats:
            with self.subTest(anomalie='B%02d' % i):
                self.assertTrue(ok, 'B%02d : %s' % (i, message))


class Routage(unittest.TestCase):
    def _lancer(self, nom):
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            runpy.run_path(str(ICI / nom), run_name='__essai__')
        return sortie.getvalue()

    def test_scenarios_de_routage_cession_et_mcp_local(self):
        texte = self._lancer('essai_routage56122.py')
        self.assertIn('177 scénarios de routage réussis', texte)
        self.assertIn('MCP stdio local', texte)

    def test_choix_du_modele(self):
        self.assertIn('20 tests de choix du modèle réussis', self._lancer('essai_modeles56122.py'))


if __name__ == '__main__':
    unittest.main()
