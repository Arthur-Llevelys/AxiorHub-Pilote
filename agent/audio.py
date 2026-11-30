"""Read-only health check for the local Vocal bridge."""
import json
import secrets
from .common import HTTP, Stop, read_secret

# 5.6.81 : la cause réelle plutôt qu'un code technique (« http 502 ») : le pont répond 502 quand le moteur Vocal n'a pas pu transcrire
DICTATION_ERRORS={'http_500':'transcription_locale_en_echec','http_502':'transcription_locale_en_echec','http_503':'transcription_locale_en_echec',
                  'connexion_http_indisponible':'pont_vocal_injoignable','delai_http_depasse':'transcription_trop_longue','http_429':'transcription_en_cours'}


def dictate(config,raw,content_type):
    from .dictee56110 import active as _poste56110   # 5.6.110 (lot D) : dictée sur ce poste (whisper.cpp, WAV) ; sinon la passerelle, inchangée
    if _poste56110(config):
        from .dictee56110 import dicter
        return dicter(config,raw,content_type)
    audio=config.get('audio',{})
    if not audio.get('enabled'):raise Stop('dictee_locale_non_configuree')
    if content_type not in ('audio/webm','audio/ogg','audio/mp4','audio/wav'):raise Stop('format_audio_refuse')
    if not raw or len(raw)>int(audio.get('max_dictation_bytes',8000000)):raise Stop('dictee_trop_volumineuse')
    extension={'audio/webm':'webm','audio/ogg':'ogg','audio/mp4':'m4a','audio/wav':'wav'}[content_type]
    boundary='axiorhub'+secrets.token_hex(20)
    body=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="dictation.{extension}"\r\nContent-Type: {content_type}\r\n\r\n').encode()+raw+f'\r\n--{boundary}--\r\n'.encode()
    # 5.6.114 (B10) : ancienne passerelle vocale encore activée dans une ancienne configuration, sans jeton (clé absente, vide ou
    # fichier illisible) : message clair et renvoi vers la dictée du poste, au lieu d'une erreur 500 (KeyError 'bridge_token_file').
    token_file=str(audio.get('bridge_token_file') or '').strip()
    if not token_file:raise Stop('dictee_non_configuree_poste')
    try:token=read_secret(token_file)
    except (Stop,OSError,ValueError):raise Stop('dictee_non_configuree_poste') from None
    client=HTTP(audio.get('bridge_base_url','http://127.0.0.1:9011'),local_only=True,local_hosts=audio.get('local_hosts',()),
                timeout=min(240,int(audio.get('dictation_timeout_seconds',180))))
    try:
        result=client.request('POST',client.base+'/v1/audio/transcriptions',body,
          {'Authorization':'Bearer '+token,
           'Content-Type':'multipart/form-data; boundary='+boundary},200000)
    except Stop as error:
        code=str(error).split(':')[0]
        if code in DICTATION_ERRORS:raise Stop(DICTATION_ERRORS[code]) from None
        raise
    try:text=json.loads(result)['text']
    except (ValueError,KeyError,TypeError):raise Stop('transcription_invalide') from None
    if not isinstance(text,str) or len(text)>30000:raise Stop('transcription_invalide')
    return {'text':text,'submitted':False}


def bridge_status(config):
    audio=config.get('audio',{})
    configured=bool(audio.get('enabled',False))
    result={'configured':configured,'reachable':False,
            'base_url':audio.get('bridge_base_url','http://127.0.0.1:9011')}
    if not configured:
        result['status']='disabled'
        return result
    try:
        health=HTTP(result['base_url'],local_only=True,
                    timeout=int(audio.get('health_timeout_seconds',5))).json('GET','/health')
        result.update({'reachable':health.get('status')=='ok','status':health.get('status','unknown'),
                       'model':health.get('model'),'language':health.get('language'),
                       'compute_type':health.get('compute_type'),'device':health.get('device')})
    except Stop:
        result['status']='unreachable'
    return result
