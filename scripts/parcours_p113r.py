"""5.6.113 (lot 9) : parcours P113r du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

P113r — page « Réunions », style « Épuré » :
- micro simulé dans la page (oscillateur du navigateur à la place de ``getUserMedia``, segments de 2,5 s au lieu de 60 s) ; transcription
  simulée dans le processus du banc (``agent.audio.dictate`` remplacé : aucun moteur) ; compte rendu par le faux modèle local du banc ;
- 1920 × 1080 : nouvelle réunion rattachée à DOS-001, enregistrement réel (MediaRecorder, conversion WAV 16 kHz, morceaux envoyés), note
  horodatée, « Terminer », transcription et compte rendu en tâche de fond, compte rendu corrigé puis validé, rangé dans le dossier (fichier
  Word présent une seule fois), « Supprimer l'audio » ;
- 390 × 844, clair et sombre : la page s'affiche sans défilement horizontal ; aucune requête externe, aucune erreur JavaScript ni CSP.
"""
import json

FAUX_MICRO = """(() => {
  window.axh113SegmentMs = 2500;
  const md = navigator.mediaDevices || (navigator.mediaDevices = {});
  md.getUserMedia = async () => {
    const ctx = new AudioContext(), osc = ctx.createOscillator(), dest = ctx.createMediaStreamDestination();
    osc.frequency.value = 440; osc.connect(dest); osc.start();
    window.__axh113micro = (window.__axh113micro || 0) + 1;
    return dest.stream;
  };
})();"""
COMPTE_RENDU = {'resume': 'Réunion fictive du banc avec DURAND : calendrier convenu.', 'decisions': ['Préparer une mise en demeure'],
                'actions': [{'texte': 'Rédiger la mise en demeure', 'qui': 'DURAND', 'echeance': '2026-12-15'}], 'echeances': [{'date': '2026-12-20', 'objet': 'Réponse du bailleur'}]}
TAILLES = """() => {
  const px = sel => { const n = document.querySelector(sel); return n ? parseFloat(getComputedStyle(n).fontSize) : null; };
  return {bandeau: px('.r113-local'), etat: px('.r113-etat-moteur'), libelle: px('.r113-form label'), legende: px('.r113-sources legend'),
          case: px('.r113-case span'), champ: px('.r113-form input[name=titre]'), bouton: px('[data-r113-commencer]'), liste_meta: px('.r113-meta, .r113-vide')};
}"""
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'


def _nav():
    import __main__ as nav
    return nav


def p113r_reunions(banc, s):
    nav = _nav()
    verifier, p, sortie = nav.verifier, s.page, banc.sortie
    from agent import audio, dictee56110
    appels = []

    def dicter(config, raw, content_type):
        dictee56110.lire_wav(raw)                                    # vrai WAV 16 kHz mono, comme le moteur l'exige
        appels.append(len(raw))
        return {'text': 'Texte simulé du morceau %d.' % len(appels), 'submitted': False}
    anciens = (audio.dictate, dictee56110.audio_actif, banc.modele.reponse)
    audio.dictate, dictee56110.audio_actif = dicter, (lambda config: True)
    defaut = banc.modele.reponse
    banc.modele.reponse = lambda corps: (json.dumps(COMPTE_RENDU, ensure_ascii=False)
                                         if 'transcription_et_notes' in json.dumps(corps, ensure_ascii=False) else defaut(corps))
    try:
        banc.poser_style('epure')
        s.context.add_init_script(FAUX_MICRO)
        s.connecter()
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/reunions')
        verifier(p.locator('[data-r113-moteur=pret]').count() == 1, 'transcription locale annoncée absente')
        tailles = p.evaluate(TAILLES)                                    # style « Épuré » : texte courant 14 px au plus, métadonnées 12-13 px
        print('    tailles Réunions (Épuré) : %s' % tailles)
        trop = {k: v for k, v in tailles.items() if v and v > 14.01}
        verifier(not trop, 'Réunions en Épuré : texte plus grand que 14 px : %s' % trop)
        p.fill('.r113-form input[name=titre]', 'Rendez-vous DURAND (banc)')
        p.fill('.r113-form input[type=search]', 'DOS-001')
        p.wait_for_function("() => [...document.querySelectorAll('.r113-form select option')].some(o => o.value === 'DOS-001')", timeout=10000)
        p.select_option('.r113-form select', 'DOS-001')
        verifier(p.is_disabled('[data-r113-commencer]'), 'P113r : « Enregistrer » actif sans « participants informés »')   # 5.6.113 (RGPD)
        verifier('226-1' in p.text_content('.r113-rappel'), 'P113r : rappel de l’article 226-1 absent')
        p.check('.r113-form input[name=informes]')
        p.click('[data-r113-commencer]')
        p.wait_for_selector('.r113-enregistrement', timeout=10000)
        p.wait_for_timeout(2000)
        p.fill('.r113-enregistrement textarea', 'Accord sur le calendrier')
        p.click('.r113-enregistrement button:has-text("Noter")')
        p.wait_for_selector('.r113-enregistrement .r113-notes li', timeout=10000)
        p.wait_for_function("() => /Morceaux envoyés : [2-9]/.test(document.querySelector('.r113-recus').textContent)", timeout=20000)
        s.capture(sortie / 'P113r-1920-enregistrement.png')
        p.click('.r113-enregistrement button:has-text("Terminer")')
        p.wait_for_function("() => /transcription se fait sur le serveur/.test(document.querySelector('[data-r113-statut]').textContent)", timeout=30000)
        verifier(p.evaluate('() => window.__axh113micro') == 1, 'micro simulé non demandé')
        pris = banc.travailler()
        verifier(pris >= 2, 'transcription et compte rendu non exécutés (%d travail(aux))' % pris)
        verifier(len(appels) >= 2, 'transcription : %d morceau(x) seulement' % len(appels))
        s.aller('/reunions')
        p.click('.r113-liste .r113-lien')
        p.wait_for_selector('.r113-cr textarea', timeout=10000)
        texte = p.inner_text('.r113-fiche')
        verifier('Accord sur le calendrier' in texte, 'note horodatée absente du compte rendu')
        verifier('Texte simulé du morceau 1.' in p.evaluate("() => document.querySelector('.r113-transcription').textContent"), 'transcription absente')
        resume = p.locator('.r113-cr textarea').first
        verifier('calendrier convenu' in resume.input_value(), 'compte rendu proposé absent')
        resume.fill('Résumé corrigé dans le banc : calendrier convenu.')
        s.capture(sortie / 'P113r-1920-compte-rendu.png')
        with p.expect_response(lambda r: '/reunions/valider' in r.url) as rep:
            p.click('.r113-cr button:has-text("Valider le compte rendu")')
        verifier(rep.value.ok, 'validation refusée (HTTP %d)' % rep.value.status)
        p.wait_for_selector('[data-r113-ranger]:not([disabled])', timeout=10000)
        with p.expect_response(lambda r: '/reunions/ranger' in r.url) as rep:
            p.click('[data-r113-ranger]')
        verifier(rep.value.ok, 'rangement refusé (HTTP %d : %s)' % (rep.value.status, rep.value.text()[:200]))
        p.wait_for_selector('.r113-chemin', timeout=10000)
        fichiers = [f for f in banc.cloud.rglob('*.docx') if 'Compte rendu de réunion' in f.name]
        verifier(len(fichiers) == 1 and 'DOS-001' in str(fichiers[0]), 'document rangé : %s' % [str(f) for f in fichiers])
        p.once('dialog', lambda d: d.accept())
        with p.expect_response(lambda r: '/reunions/supprimer-audio' in r.url) as rep:
            p.click('.r113-actions button:has-text("Supprimer l’audio")')
        verifier(rep.value.ok, 'suppression de l’audio refusée')
        p.wait_for_selector('.r113-actions p:has-text("Audio supprimé.")', timeout=10000)
        verifier(p.evaluate("() => document.documentElement.dataset.style") == 'epure', 'page Réunions sans le style « Épuré »')
        s.capture(sortie / 'P113r-1920-range.png')
        s.propre('Réunions, 1920 px')
        for schema in ('light', 'dark'):
            p.emulate_media(color_scheme=schema)
            p.set_viewport_size({'width': 390, 'height': 844})
            s.aller('/reunions')
            verifier(p.evaluate(SANS_DEFILEMENT), 'Réunions : défilement horizontal à 390 px (%s)' % schema)
            s.capture(sortie / ('P113r-390-%s.png' % ('clair' if schema == 'light' else 'sombre')))
            s.propre('Réunions, 390 px, %s' % schema)
        p.emulate_media(color_scheme='light')
        print('    %d morceau(x) transcrit(s), compte rendu validé et rangé, audio supprimé' % len(appels))
    finally:
        audio.dictate, dictee56110.audio_actif, banc.modele.reponse = anciens


PARCOURS = (('P113r', 'Réunions : enregistrement (micro simulé), note, transcription locale, compte rendu validé, rangé, audio supprimé, 390 px', p113r_reunions),)
