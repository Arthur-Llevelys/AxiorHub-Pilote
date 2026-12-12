"""5.6.120 (demande de l'avocat) : icônes météo plus parlantes : « Petite pluie » et « Tempête » ; aucune grêle devinée.

Regroupement des créneaux de 3 heures d'OpenWeather en jours (``meteo5696.regrouper``) sur des données fictives ; aucun appel réseau."""
from datetime import date, datetime, timedelta, timezone
import unittest

from agent import meteo5696 as met

DEBUT = date(2026, 1, 5)


def creneau(jour, heure, code, vent=None, rafale=None):
    moment = datetime(DEBUT.year, DEBUT.month, DEBUT.day, heure, tzinfo=timezone.utc) + timedelta(days=jour)
    c = {'dt': int(moment.timestamp()), 'main': {'temp_min': 2.0, 'temp_max': 6.0}, 'weather': [{'id': code}]}
    if vent is not None or rafale is not None:
        c['wind'] = {k: v for k, v in (('speed', vent), ('gust', rafale)) if v is not None}
    return c


def jours(*par_jour):
    return met.regrouper({'list': [c for i, codes in enumerate(par_jour) for c in codes(i)]}, DEBUT, 'UTC')


class Icones(unittest.TestCase):
    def test_petite_pluie_et_pluie(self):
        out = jours(lambda i: [creneau(i, h, 500) for h in (9, 12, 15)], lambda i: [creneau(i, h, 501) for h in (9, 12, 15)],
                    lambda i: [creneau(i, h, 800) for h in (9, 12)], lambda i: [creneau(i, h, 600) for h in (9, 12)])
        self.assertEqual([j['icone'] for j in out], ['pluie_faible', 'pluie', 'soleil', 'neige'])
        self.assertEqual(out[0]['libelle'] != out[1]['libelle'], True)

    def test_tempete_par_le_vent_ou_les_rafales_sauf_orage(self):
        out = jours(lambda i: [creneau(i, 9, 803, vent=18.0), creneau(i, 12, 803)], lambda i: [creneau(i, 12, 803, rafale=26.0)],
                    lambda i: [creneau(i, 12, 211, vent=20.0)], lambda i: [creneau(i, 12, 803, vent=12.0, rafale=20.0)])
        self.assertEqual([j['icone'] for j in out], ['tempete', 'tempete', 'orage', 'nuages'])

    def test_vent_de_nuit_seulement_ne_fait_pas_une_tempete(self):
        out = jours(lambda i: [creneau(i, 3, 800, vent=25.0), creneau(i, 12, 800)], lambda i: [creneau(i, 12, 800)],
                    lambda i: [creneau(i, 12, 800)], lambda i: [creneau(i, 12, 800)])
        self.assertEqual(out[0]['icone'], 'soleil')

    def test_vent_illisible_ignore(self):
        out = jours(lambda i: [creneau(i, 12, 800, vent='fort')], lambda i: [creneau(i, 12, 800)],
                    lambda i: [creneau(i, 12, 800)], lambda i: [creneau(i, 12, 800)])
        self.assertEqual(out[0]['icone'], 'soleil')

    def test_aucune_grele_et_libelles_traduits(self):
        self.assertNotIn('grele', met.ICONES)
        from agent.i18n5631 import LANGS
        import json
        from pathlib import Path
        for lang in LANGS:
            cat = json.loads((Path(met.__file__).parent / 'locales' / ('%s.json' % lang)).read_text(encoding='utf-8'))
            for icone in met.ICONES:
                self.assertIn('f96.meteo.' + icone, cat, (lang, icone))
