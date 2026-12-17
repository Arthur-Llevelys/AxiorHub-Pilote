"""Client MCP local optionnel. Pas de lancement du composant ni de fournisseur externe."""

from http.client import HTTPConnection
from itertools import count
import json
import re
from .common import Stop
from .mcp5614 import PROTOCOL, _messages


class FreefallLocal:
    """Transport HTTP du serveur séparé. Le secret provient du coffre local du poste."""

    def __init__(self, jeton):
        if not re.fullmatch(r'[A-Za-z0-9._~-]{32,256}', jeton):
            raise Stop('poste_jeton')
        self._jeton = jeton
        self._session = ''
        self._id = count(1)
        self._protocole = PROTOCOL
        init = self._rpc(
            'initialize',
            dict(
                protocolVersion=PROTOCOL,
                capabilities={},
                clientInfo=dict(name='AxiorHub-Pilote', version='5.6.123'),
            ),
        )
        if init.get('protocolVersion') not in {PROTOCOL, '2025-03-26', '2025-11-25'}:
            raise Stop('poste_protocole')
        self._protocole = init['protocolVersion']
        self._rpc('notifications/initialized', {}, notification=True)
        self.outils = {x['name'] for x in self._rpc('tools/list', {}).get('tools', [])}
        if not {'freefall_observe', 'freefall_act', 'freefall_stop'} <= self.outils:
            raise Stop('poste_outils_absents')

    def _rpc(self, methode, params, notification=False):
        demande = dict(jsonrpc='2.0', method=methode, params=params)
        if not notification:
            demande['id'] = next(self._id)
        headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json, text/event-stream',
            'MCP-Protocol-Version': self._protocole,
            'Authorization': 'Bearer ' + self._jeton,
            'Connection': 'close',
        }
        if self._session:
            headers['Mcp-Session-Id'] = self._session
        conn = HTTPConnection('127.0.0.1', 8766, timeout=3)
        try:
            conn.request('POST', '/mcp', json.dumps(demande).encode(), headers=headers)
            reponse = conn.getresponse()
            if reponse.status not in (200, 202, 204):
                raise Stop('poste_rpc')
            if methode == 'initialize':
                self._session = reponse.getheader('Mcp-Session-Id', '')
            if notification:
                return
            raw = reponse.read(6_000_001)
            if len(raw) > 6_000_000:
                raise Stop('poste_limite')
            ret = [
                x
                for x in _messages(raw)
                if x.get('id') == demande['id'] and 'result' in x and not x.get('error')
            ]
            if len(ret) != 1 or not isinstance(ret[0]['result'], dict):
                raise Stop('poste_rpc')
            return ret[0]['result']
        finally:
            conn.close()

    def __call__(self, outil, args):
        if outil == 'freefall_act':
            lines = args.get('lines')
            if (
                set(args) != {'lines'}
                or not isinstance(lines, list)
                or len(lines) != 1
                or not re.fullmatch(
                    r'(?:move \d{1,4} \d{1,4}|scroll \d{1,4} \d{1,4} 0 -2)', lines[0]
                )
            ):
                raise Stop('poste_commande')
        elif outil not in ('freefall_observe', 'freefall_stop') or args:
            raise Stop('poste_commande')
        resultat = self._rpc('tools/call', dict(name=outil, arguments=args))
        if resultat.get('isError'):
            raise Stop('poste_rpc')
        if outil != 'freefall_observe':
            return {'acquitte': True}
        from hashlib import sha256

        data = resultat.get('content', [])
        infos = [x.get('text') for x in data if x.get('type') == 'text']
        images = [x.get('data') for x in data if x.get('type') == 'image']
        if len(infos) != 1 or len(images) != 1 or not images[0]:
            raise Stop('poste_capture')
        # Seule une empreinte de la vue recadrée circule pour détecter les changements.
        meta = json.loads(infos[0])
        return dict(
            label=meta.get('label'),
            mode=meta.get('mode'),
            tasks=meta.get('tasks'),
            vue=sha256(images[0].encode()).hexdigest(),
        )
