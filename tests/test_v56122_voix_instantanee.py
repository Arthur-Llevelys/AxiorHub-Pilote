"""5.6.122 : carte vocale d'Aujourd'hui et mode instantané (demande de l'avocat du 2026-12-14), ouverture de la fenêtre sur Aujourd'hui.

- clic sur l'avatar : toute la conversation s'arrête (inchangé) ; clic sur le micro du témoin : l'ÉCOUTE seulement est coupée ou reprise,
  la demande déjà envoyée se poursuit et sa réponse est lue ;
- mode instantané : en discussion, une question générale part en réponse rapide (flux, sans mission ni file) et se lit phrase par phrase ;
  une question sur les données du cabinet garde la mission ; réponse rapide indisponible ou modèle occupé : chemin habituel ;
- la fenêtre du poste s'ouvre sur Aujourd'hui (« / » est l'ancien tableau de la messagerie).
Lecture des fichiers seulement : aucun service, aucun réseau.
"""
import json
from pathlib import Path
import re
import sys
import unittest

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
STATIC = RACINE / 'agent' / 'static'


class Micro(unittest.TestCase):
    def setUp(self):
        self.voix = (STATIC / 'v568.js').read_text(encoding='utf-8')
        self.carte = (STATIC / 'v56120-avatar.js').read_text(encoding='utf-8')

    def test_couper_l_ecoute_sans_arreter_la_demande(self):
        v = self.voix
        self.assertIn('couperEcoute:()=>{if(!running)return false;ecoutePause=true;', v)
        debut = v.index('couperEcoute:')
        couper = v[debut:v.index('reprendreEcoute:', debut)]
        for interdit in ('stopSession', 'controller?.abort', 'generation++', 'stopSpeech'):
            self.assertNotIn(interdit, couper)                       # la demande et la lecture en cours continuent
        self.assertIn('rec.skipTranscript=true', couper)             # la parole en cours d'enregistrement n'est pas envoyée
        self.assertIn('t.enabled=false', couper)                     # micro réellement muet
        self.assertIn('if(!running||processing||!stream||ecoutePause)return;', v)   # aucun nouveau tour d'écoute
        self.assertIn('if(!running||!analyser||ecoutePause)return;', v)             # ni détection de parole
        self.assertIn('reprendreEcoute:()=>{if(!running)return false;ecoutePause=false;', v)
        self.assertIn('ecoute:running&&!ecoutePause', v)                            # état transmis à la carte
        self.assertIn('function stopSession(){ecoutePause=false;', v)

    def test_carte_avatar_arrete_tout_micro_coupe_l_ecoute(self):
        c = self.carte
        self.assertIn("const micro = carte.querySelector('[data-f120-micro]');", c)
        self.assertIn('if (V.ecouteCoupee()) V.reprendreEcoute(); else V.couperEcoute();', c)
        self.assertIn("ev.stopPropagation();", c)
        self.assertIn('V.arreter();', c)                                             # avatar : arrêt complet, comme avant
        self.assertIn('temoinActif(true, d.ecoute !== false);', c)

    def test_bouton_du_micro_dans_la_carte(self):
        from agent import avatar_accueil56120 as A
        self.assertIn('micro', A.MESSAGES)
        source = (RACINE / 'agent' / 'avatar_accueil56120.py').read_text(encoding='utf-8')
        self.assertIn('<button type="button" class="f120-av-micro-bouton" data-f120-micro ', source)
        css = (STATIC / 'v56120-avatar.css').read_text(encoding='utf-8')
        self.assertIn('.f120-av-micro-bouton:focus-visible', css)
        for langue in ('en', 'de', 'es'):
            d = json.loads((RACINE / 'agent' / 'locales' / ('ecrans_%s.json' % langue)).read_text(encoding='utf-8'))
            self.assertIn(A.MESSAGES['micro'], d, langue)


class Instantane(unittest.TestCase):
    def setUp(self):
        self.v = (STATIC / 'v568.js').read_text(encoding='utf-8')

    def test_question_generale_en_reponse_rapide_lue_phrase_par_phrase(self):
        v = self.v
        self.assertIn("if(mode.value==='conversation'&&!lastPayload&&!DONNEES_CABINET.test(sansAccents(text))){", v)
        self.assertIn("rapideAppel('demarrer',{question:text,dossier:scope},signal)", v)
        self.assertIn("rapideAppel('suivre?id='+encodeURIComponent(v.id)+'&depuis='+depuis,undefined,signal)", v)
        self.assertIn('await read(plain(morceau),g);', v)                            # lecture par morceaux de phrases complètes
        self.assertIn("rapideAppel('arreter',{id:v.id})", v)                         # arrêt : le modèle est coupé côté serveur

    def test_donnees_du_cabinet_gardent_la_mission(self):
        m = re.search(r'const DONNEES_CABINET=/(.+?)/;', self.v)
        rx = re.compile(m.group(1))
        for question in ("qu'ai-je a l'agenda demain", 'resume mes courriels', 'quelles echeances cette semaine', 'liste les pieces du dossier'):
            self.assertTrue(rx.search(question), question)
        for question in ('quelle est la difference entre nullite relative et absolue', 'explique la prescription biennale'):
            self.assertFalse(rx.search(question), question)

    def test_repli_sur_le_chemin_habituel(self):
        v = self.v
        self.assertIn('x.repli=!!(v.indisponible||v.occupe)||r.status===403||r.status===404;', v)
        self.assertIn("if(e.name!=='AbortError'&&e.repli)return false;", v)
        self.assertIn('if(g!==generation)return;      // repli : chemin habituel ci-dessous', v)


class Ouverture(unittest.TestCase):
    def test_fenetre_du_poste_ouverte_sur_aujourd_hui(self):
        source = (RACINE / 'poste.py').read_text(encoding='utf-8')
        self.assertIn("return '/premiers-pas' if first_run(p) else '/aujourdhui'", source)


if __name__ == '__main__':
    unittest.main()
