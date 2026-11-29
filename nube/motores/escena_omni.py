#!/usr/bin/env python3
"""omni_flash: escena generativa con Gemini Omni Flash, por la API oficial de Gemini y la
misma `GEMINI_API_KEY` que ya usa la voz. Anima UNA lámina (imagen → video vertical).

**ES DE PAGO** (~0.07 USD por segundo en 720p; sin nivel gratuito: una llave sin facturación
es rechazada). Por eso nace APAGADO: sólo entra si Dirección pone la REGLA
`omni_flash_tope_dia` en un número mayor que cero (clips por día). Ese gobierno vive en
`sala_adaptativa.candidatos`, no aquí; este archivo sólo sabe producir.

Para qué sirve: Wan (gratis) sólo cubre voces de hasta 5 s; Omni cubre de 3 a 15 s, que es
el hueco donde hoy la Sala cae a la animación por código.

**Qué está comprobado en vivo** (corrida 42726461524 del 9-nov-2026, llave con prepago): texto
a video de 15 s con `response_format.duration`, y la respuesta con el video. **No comprobado:**
imagen a video (`image_to_video`), imágenes de referencia (`reference_to_video`, etiquetas
`<IMAGE_REF_N>` en el texto: personas, objetos y estilo) ni las dos juntas; salen de la guía
oficial, que ese día documentaba 1.1. La guía no ofrece referencia de voz ni de audio: la
voz de un personaje sólo se sostiene describiéndola igual en cada toma.
Si Google rechaza un campo, el error llega íntegro (tachado) a la evidencia del trabajo.

Dos modos. `producir` (escena MUDA): el audio de Omni se descarta; la voz de la Sala es la
aprobada (Kokoro/Gemini TTS) y la monta el corte. `producir_hablada` (29-nov-2026, pedida por
Dirección: «que ya venga el video y la voz integrado», con los labios en sincronía): la persona
de la lámina dice la frase aprobada con la voz del propio modelo y el audio SE CONSERVA; el corte
sólo une las tomas. Regla 100 (lámina ENTERA) en los dos: nunca se recorta.

Lo que dice la guía oficial sobre la voz (leída el 29-nov-2026): el audio sale siempre junto con
el video; el inglés está «totalmente soportado» y los demás idiomas «no se han evaluado» (el
piloto que Dirección vio el 9-nov habló español); no hay referencia de voz, así que la voz puede
cambiar de una toma a otra. Sólo entrega 9:16 o 16:9.
"""

import base64
import difflib
import io
import json
import math
import os
import pathlib
import re
import subprocess
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request

import sala_cliente as sala
from motores._comun import MotorError, sin_saldo, traer_imagen
from motores.escena_wan_hf import FIDELIDAD, _asentar

BASE = 'https://generativelanguage.googleapis.com/v1beta/'
MODELO = 'gemini-omni-1.2-flash'
MIN_S, MAX_S = 3, 15
USD_POR_SEGUNDO = 0.07          # 720p, precio publicado el 5-nov-2026; sólo para la evidencia
ESPERA = 600                    # una generación tarda minutos
SILENCIO = ' No dialogue, no music, no sound effects.'


def duracion(segundos):
    """Segundos enteros que cubren la voz completa, dentro de lo que el modelo acepta."""
    return max(MIN_S, min(MAX_S, math.ceil(float(segundos))))


def peticion(jpg, prompt, segundos, modelo, referencias=None, tarea=True):
    """Cuatro formas de pedir un video:

    · sólo texto;
    · con `jpg`: esa imagen es el PRIMER cuadro y se anima (`image_to_video`);
    · con `referencias` (lista de JPEG): son imágenes de quién y qué sale, no cuadros. El texto
      las nombra <IMAGE_REF_0>, <IMAGE_REF_1>… en ese orden (`reference_to_video`);
    · con las dos: primero va el primer cuadro y después las referencias. Ahí no se declara
      tarea: el texto dice qué es cada imagen («[# Sources <FIRST_FRAME>@Image1]
      [# References <IMAGE_REF_0>@Image2]», como en la guía oficial).
    """
    cuerpo = {'model': modelo, 'input': prompt,
              'response_format': {'type': 'video', 'duration': '%ds' % segundos,
                                  'aspect_ratio': '9:16', 'resolution': '720p'}}
    referencias = list(referencias or [])
    imagenes = ([jpg] if jpg else []) + referencias
    if imagenes:
        cuerpo['input'] = [{'type': 'image', 'data': base64.b64encode(i).decode('ascii'), 'mime_type': 'image/jpeg'}
                           for i in imagenes] + [{'type': 'text', 'text': prompt}]
        # La guía oficial (29-nov-2026): «task» impone restricciones estrictas; primero se intenta en
        # lenguaje natural. `tarea=False` manda las imágenes y deja que el texto diga qué son.
        if tarea and not (jpg and referencias):
            cuerpo['generation_config'] = {'video_config': {'task': 'image_to_video' if jpg else 'reference_to_video'}}
    return cuerpo


def generar(prompt, segundos, modelo=MODELO, jpg=None, referencias=None, tarea=True):
    """Los bytes del MP4 tal como lo entrega Omni, CON su audio."""
    try:
        resp = llamar('POST', 'interactions', peticion(jpg, prompt, duracion(segundos), modelo, referencias, tarea))
    except MotorError as error:
        # Rechazada al pedirla (sin saldo o sin cuota): no se produjo ni se cobró nada, y quien
        # reservó el intento lo puede devolver. Una vez pedida la toma, cualquier tropiezo sí cuenta.
        error.sin_consumo = bool(getattr(error, 'esperar', False))
        raise
    return extraer_video(_terminar(resp), _bajar)


def llamar(metodo, ruta, cuerpo=None, crudo=False, espera=ESPERA):
    clave = os.environ.get('GEMINI_API_KEY', '').strip()
    if not clave:
        raise MotorError('falta GEMINI_API_KEY (secret de Actions)', intermitente=True)

    def limpio(texto):
        return sala.redactar(str(texto)).replace(clave, '«tachado»')[:300]

    # La llave va en cabecera, nunca en la URL: una URL acaba en logs y mensajes de error.
    pet = urllib.request.Request(
        BASE + ruta, data=None if cuerpo is None else json.dumps(cuerpo).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'x-goog-api-key': clave}, method=metodo)
    try:
        with urllib.request.urlopen(pet, timeout=espera) as r:
            datos = r.read()
            return datos if crudo else json.loads(datos.decode('utf-8'))
    except urllib.error.HTTPError as e:
        texto = e.read().decode('utf-8', 'replace')
        try:
            err = json.loads(texto).get('error') or {}
        except ValueError:
            err = {}
        # La API nombra sus errores con texto («too_many_requests»); lo que clasifica es el HTTP.
        # Salvo el saldo: el 29-nov el prepago de Google se agotó y contestó «payment_required» con
        # un HTTP que no era 429; se trató como falla y tres láminas quedaron en «fallo».
        saldo = e.code == 402 or sin_saldo('%s %s' % (err.get('code'), err.get('message') or texto))
        error = MotorError('omni_flash %s%s: %s' % ('sin saldo en Google (falta recargar el prepago) · ' if saldo else '',
                                                    err.get('code') or e.code, limpio(err.get('message') or texto)),
                           intermitente=saldo or e.code in (429, 500, 502, 503))
        error.http = e.code
        error.esperar = saldo or e.code == 429   # cuota o saldo: pausa el motor, no es fallo técnico
        error.sin_saldo = saldo
        raise error
    except (urllib.error.URLError, TimeoutError) as e:
        raise MotorError('omni_flash no contestó: %s' % limpio(e), intermitente=True)
    except ValueError:
        raise MotorError('omni_flash contestó algo que no es JSON', intermitente=True)


def _videos(nodo):
    if isinstance(nodo, dict):
        if nodo.get('type') == 'video' and (nodo.get('data') or nodo.get('uri')):
            yield nodo
        for v in nodo.values():
            yield from _videos(v)
    elif isinstance(nodo, list):
        for v in nodo:
            yield from _videos(v)


def extraer_video(resp, bajar):
    """Los bytes del MP4: en línea (base64) o por `uri` de la Files API."""
    video = next(_videos(resp.get('steps') or resp), None)
    if not video:
        raise MotorError('omni_flash contestó sin video: %s' % sala.redactar(json.dumps(resp))[:300],
                         intermitente=True)
    return base64.b64decode(video['data']) if video.get('data') else bajar(video['uri'])


def _bajar(uri):
    return llamar('GET', '%s:download?alt=media' % uri.split('/v1beta/')[-1], crudo=True)


def _terminar(resp):
    """Si la interacción vuelve en curso, se consulta hasta que termine (o venza la espera)."""
    limite = time.time() + ESPERA
    while (not next(_videos(resp), None) and resp.get('id')
           and str(resp.get('status', '')).lower() in ('in_progress', 'queued', 'pending', 'running')):
        if time.time() > limite:
            raise MotorError('omni_flash no terminó a tiempo', intermitente=True)
        time.sleep(10)
        resp = llamar('GET', 'interactions/%s' % resp['id'])
    return resp


def producir(trabajo, reglas, cat, salida_dir, segundos):
    from PIL import Image
    familia = str(trabajo.get('pieza') or '')
    item = str(trabajo.get('item') or '')
    destino = pathlib.Path(salida_dir) / ('%s-L%s-escena.mp4'
                                          % (sala.slug_seguro(familia), sala.slug_seguro(item)))
    destino.parent.mkdir(parents=True, exist_ok=True)
    modelo = str((reglas or {}).get('escena_omni_modelo') or '').strip() or MODELO
    with tempfile.TemporaryDirectory() as tmp:
        origen = pathlib.Path(tmp) / 'lamina.png'
        lam = traer_imagen(trabajo, cat, origen)
        jpg = io.BytesIO()
        Image.open(origen).convert('RGB').save(jpg, 'JPEG', quality=90)
        prompt = FIDELIDAD + (lam['ve'] or lam['dice']).strip() + SILENCIO
        crudo = pathlib.Path(tmp) / 'crudo.mp4'
        crudo.write_bytes(generar(prompt, segundos, modelo, jpg.getvalue()))
        _asentar(crudo, destino)
    return destino


# ── escena HABLADA: la imagen del carrusel cobra vida y dice su frase (29-nov-2026) ──────────
PALABRAS_POR_SEGUNDO = 2.3      # habla natural en español (Historias mide 38 palabras en 15 s)
AIRE_S = 1.5                    # la frase no arranca en el primer cuadro ni se corta al final
MIN_HABLADA_S = 4
PALABRAS_MAX = 31               # lo que cabe en los 15 s del modelo con ese aire
VOLUMEN_MINIMO_DB = -50.0       # por debajo, la toma salió muda
PARECIDO_MINIMO = 0.5           # lo que el oído escuchó contra la frase aprobada
ANCHO_CUADRO, ALTO_CUADRO = 720, 1280
ANCHO, ALTO = 1080, 1920

# Tres formas de darle la lámina a Omni (REGLAS `escalera_video_cuadro`). La primera toma real
# (29-nov, «bandas») dijo bien la frase pero salió como imagen fija con voz en off: el modelo trató
# la lámina con su letrero como un cartel. Por eso hay más de una, y se prueban antes de elegir.
from sala_adaptativa import CUADROS_HABLADA as MODOS, CUADRO_HABLADA as MODO_DEFECTO, cuadro_hablado as modo_de  # noqa: E402

ESTILO = ('Vertical 9:16. One single continuous unbroken shot with no cuts, like a long take: a real camera moving '
          'through real space (handheld or steadicam), never a still photo with a zoom. Warm documentary realism, '
          'natural light, shallow depth of field, 35 mm look. ')
# La misma redacción de voz y sonido del piloto que Dirección aprobó el 9-nov (datos/universo).
SONIDO = ('That person speaks natural, neutral Mexican Spanish with lips in sync, expressive where the line needs '
          'it, in a calm, warm adult voice that never sounds like an advertisement. Only the voice of that one '
          'person, plus soft, steady natural ambient sound at low volume that never cuts in and out. No music, no '
          'narrator, no second voice, no extra sound effects. ')
ENTRADA = {
    'referencia': (
        ESTILO +
        'The attached image is ONLY a reference of who appears and where: recreate that same moment as real live '
        'footage, full frame, with the same people, faces, ages, clothes, place and light. The reference image '
        'carries a printed caption near the bottom and a small watermark at the top left: they are NOT part of the '
        'scene. Do not reproduce any of that text. '),
    'primer_cuadro': (
        'Use the attached image as the first frame and bring it to life as real live footage in a single continuous '
        'shot. No scene cuts. Same people, faces, clothes, place, light and colors. The people breathe, blink, '
        'gesture and move naturally and the camera drifts gently through the space; never a zoom on a still photo. '
        'The caption text printed on the image stays in place and legible. '),
    'bandas': (
        'Use this image as the first frame and continue the same scene in a single continuous shot. No scene cuts. '
        'Keep the same people, faces, clothes, place, light and colors. '
        'The sharp picture in the middle is the scene; the soft blurred areas above and below it are only a backdrop '
        'and stay as they are. Any caption text printed on the picture stays exactly where it is, static and legible. '
        'MOTION: the people move naturally and the camera drifts gently through the space. It is live footage, '
        'never a zoom on a still photo. '),
}
SIN_LETREROS = 'No on-screen text, no subtitles, no captions, no logos, no watermarks. '


def segundos_de_frase(dice):
    """Segundos enteros para que la frase se diga completa, sin prisa y sin cola muda."""
    palabras = len(str(dice or '').split())
    if not palabras:
        raise MotorError('la lámina no trae frase que decir')
    if palabras > PALABRAS_MAX:
        raise MotorError('la frase tiene %d palabras y en una toma de %d s caben %d'
                         % (palabras, MAX_S, PALABRAS_MAX))
    return max(MIN_HABLADA_S, min(MAX_S, math.ceil(palabras / PALABRAS_POR_SEGUNDO + AIRE_S)))


def prompt_hablado(lam, reglas=None, modo=None):
    """Lo que recibe Omni para UNA lámina hablada. El canon (docs/SALA-CANON.md): voz natural, un
    solo personaje hablando, ambiente bajo y parejo, la cámara se mueve por el espacio. La nota
    de Dirección (REGLAS `escalera_video_direccion`) es dato y viaja al final."""
    modo = modo if modo in MODOS else modo_de(reglas)
    ve, dice = str(lam.get('ve') or '').strip(), str(lam.get('dice') or '').strip()
    nota = str((reglas or {}).get('escalera_video_direccion') or '').strip()
    partes = [
        ENTRADA[modo],
        ('ACTION: %s The person who speaks looks at the others or at the camera while talking. ' % ve) if ve
        else 'ACTION: the person who speaks looks at the camera while talking. ',
        'SPOKEN LINE, in Spanish, said once, clearly and completely, by the adult who is most visible: «%s» ' % dice,
        SONIDO,
        'If nobody is visible, one single off-screen voice says the line. ',
        SIN_LETREROS if modo == 'referencia' else '',
        ('DIRECTOR NOTE: %s' % nota) if nota else '',
    ]
    return ''.join(partes).strip()


def imagen_tal_cual(origen):
    """La lámina como está, en JPEG (para darla de referencia o de primer cuadro sin bandas)."""
    from PIL import Image
    salida = io.BytesIO()
    Image.open(origen).convert('RGB').save(salida, 'JPEG', quality=92)
    return salida.getvalue()


def cuadro_vertical(origen):
    """JPEG 720×1280 con la lámina ENTERA (regla 100): si no es 9:16 va centrada sobre ella misma
    desenfocada. Omni sólo entrega 9:16 o 16:9; mandarle un 4:5 dejaba el recorte a su criterio."""
    from PIL import Image, ImageFilter
    im = Image.open(origen).convert('RGB')
    cubre = max(ANCHO_CUADRO / im.width, ALTO_CUADRO / im.height)
    fondo = im.resize((math.ceil(im.width * cubre), math.ceil(im.height * cubre)))
    x, y = (fondo.width - ANCHO_CUADRO) // 2, (fondo.height - ALTO_CUADRO) // 2
    fondo = fondo.crop((x, y, x + ANCHO_CUADRO, y + ALTO_CUADRO)).filter(ImageFilter.GaussianBlur(28))
    cabe = min(ANCHO_CUADRO / im.width, ALTO_CUADRO / im.height)
    frente = im.resize((round(im.width * cabe), round(im.height * cabe)), Image.LANCZOS)
    fondo.paste(frente, ((ANCHO_CUADRO - frente.width) // 2, (ALTO_CUADRO - frente.height) // 2))
    salida = io.BytesIO()
    fondo.save(salida, 'JPEG', quality=92)
    return salida.getvalue()


def volumen_db(video):
    """Volumen medio de la pista de audio, en dB; None si no trae audio."""
    r = subprocess.run(['ffmpeg', '-v', 'info', '-nostats', '-i', str(video), '-vn', '-af', 'volumedetect',
                        '-f', 'null', '-'], capture_output=True, text=True)
    m = re.search(r'mean_volume:\s*(-?[0-9.]+|-inf) dB', r.stderr)
    if not m:
        return None
    return float('-inf') if m.group(1) == '-inf' else float(m.group(1))


def _con_voz(crudo, destino):
    """La toma a 1080×1920 conservando su audio (la voz es del modelo), comprobando que se oiga."""
    db = volumen_db(crudo)
    if db is None:
        raise MotorError('omni_flash entregó la toma sin audio', intermitente=True)
    if db < VOLUMEN_MINIMO_DB:
        raise MotorError('omni_flash entregó la toma muda (%.0f dB)' % db, intermitente=True)
    f = ('scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p'
         % (ANCHO, ALTO, ANCHO, ALTO))
    p = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(crudo), '-vf', f,
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
                        '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-ac', '2', str(destino)],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise MotorError('ffmpeg no pudo asentar la toma hablada: %s' % p.stderr[-300:])
    return round(db, 1)


def _llano(texto):
    sin = unicodedata.normalize('NFD', str(texto or '').lower())
    return ' '.join(re.sub(r'[^a-z0-9 ]+', ' ', ''.join(c for c in sin if unicodedata.category(c) != 'Mn')).split())


def parecido(dicho, frase):
    """De 0 a 1: qué tanto se parece lo que se oyó a la frase aprobada (sin acentos ni signos)."""
    return round(difflib.SequenceMatcher(None, _llano(dicho).split(), _llano(frase).split()).ratio(), 2)


def oir(video, reglas=None):
    """Gemini (gratis) mira y escucha la toma: qué se dijo y si los labios van con la voz. Es un
    apoyo: si no contesta devuelve None y la toma sigue su camino (quien decide es el editor)."""
    clave = os.environ.get('GEMINI_API_KEY', '').strip()
    if not clave:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        ligero = pathlib.Path(tmp) / 'ligero.mp4'
        p = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(video), '-vf', 'scale=360:-2', '-r', '12',
                            '-c:v', 'libx264', '-b:v', '280k', '-c:a', 'aac', '-b:a', '64k', str(ligero)],
                           capture_output=True, text=True)
        if p.returncode != 0:
            return None
        datos = base64.b64encode(ligero.read_bytes()).decode('ascii')
    pedido = ('Mira y escucha el video completo. Responde SÓLO JSON con estas llaves: transcripcion (las '
              'palabras exactas que se oyen, en su idioma), habla_en_pantalla (bool: quien habla se ve en '
              'cuadro), labios_en_sincronia (bool: sus labios se mueven con la voz), voz_natural (1 a 5), '
              'movimiento_real (bool: las personas se mueven de verdad; no es una imagen fija con voz encima), '
              'texto_en_pantalla (bool: se ve texto impreso, letreros o subtítulos encima de la imagen), '
              'musica (bool), texto_legible (bool: si hay texto impreso, se lee bien de principio a fin), '
              'observaciones (máx. 200 caracteres, en español, concretas).')
    cuerpo = {'contents': [{'parts': [{'inline_data': {'mime_type': 'video/mp4', 'data': datos}}, {'text': pedido}]}],
              'generationConfig': {'responseMimeType': 'application/json'}}
    modelos = []
    for m in (str((reglas or {}).get('consejo_oido') or '').strip(), 'gemini-flash-latest'):
        if m and m not in modelos:
            modelos.append(m)
    for modelo in modelos:
        try:
            r = llamar('POST', 'models/%s:generateContent' % modelo, cuerpo, espera=90)
            texto = ''.join(x.get('text', '') for x in r['candidates'][0]['content']['parts'] if not x.get('thought'))
            informe = json.loads(texto[texto.index('{'):texto.rindex('}') + 1])
            if isinstance(informe, dict):
                return dict(informe, modelo=modelo)
        except (MotorError, KeyError, IndexError, ValueError, TypeError):
            continue
    return None


def pegas(oido, modo):
    """Lo que el oído vio y que Dirección ya rechazó antes: una imagen fija con voz encima («son
    movimientos de zoom») y, cuando la lámina va de referencia, su letrero copiado en el video
    (el 29-nov una escena salió con el letrero cortado en los márgenes). Los labios se anotan
    pero no se exigen: el oído no es fino para eso."""
    oido = oido if isinstance(oido, dict) else {}
    lista = []
    if oido.get('movimiento_real') is False:
        lista.append('salió como imagen fija con voz encima')
    if modo == 'referencia' and oido.get('texto_en_pantalla') is True:
        lista.append('copió el letrero de la lámina')
    return lista


def producir_hablada(trabajo, reglas, cat, salida_dir, modo=None, exigente=False):
    """(ruta, datos). Quien sale en la lámina del carrusel dice la frase aprobada con la voz del
    propio modelo. El audio se conserva: el corte sólo une las tomas. `modo` (o la REGLA
    `escalera_video_cuadro`) dice cómo viaja la lámina: de referencia, de primer cuadro o de
    primer cuadro con bandas. Con `exigente`, una toma con `pegas` no pasa (el error lleva
    `revision = True`: no es una falla del motor, es una toma que conviene repetir)."""
    modo = modo if modo in MODOS else modo_de(reglas)
    familia = str(trabajo.get('pieza') or '')
    item = str(trabajo.get('item') or '')
    destino = pathlib.Path(salida_dir) / ('%s-L%s-hablada.mp4'
                                          % (sala.slug_seguro(familia), sala.slug_seguro(item)))
    destino.parent.mkdir(parents=True, exist_ok=True)
    modelo = str((reglas or {}).get('escena_omni_modelo') or '').strip() or MODELO
    with tempfile.TemporaryDirectory() as tmp:
        origen = pathlib.Path(tmp) / 'lamina.png'
        lam = traer_imagen(trabajo, cat, origen)
        segundos = segundos_de_frase(lam['dice'])
        prompt = prompt_hablado(lam, reglas, modo)
        if modo == 'bandas':
            video = generar(prompt, segundos, modelo, cuadro_vertical(origen))
        elif modo == 'primer_cuadro':
            video = generar(prompt, segundos, modelo, imagen_tal_cual(origen), tarea=False)
        else:
            video = generar(prompt, segundos, modelo, referencias=[imagen_tal_cual(origen)], tarea=False)
        crudo = pathlib.Path(tmp) / 'crudo.mp4'
        crudo.write_bytes(video)
        db = _con_voz(crudo, destino)
    datos = {'segundos_pedidos': segundos, 'volumen_db': db, 'cuadro': modo,
             'costo_usd_aprox': round(segundos * USD_POR_SEGUNDO, 2)}
    informe = oir(destino, reglas)
    if informe:
        dicho = str(informe.get('transcripcion') or '')
        datos['oido'] = {k: informe.get(k) for k in ('transcripcion', 'habla_en_pantalla', 'labios_en_sincronia',
                                                     'movimiento_real', 'texto_en_pantalla', 'voz_natural', 'musica',
                                                     'texto_legible', 'observaciones', 'modelo')}
        datos['oido']['parecido'] = parecido(dicho, lam['dice'])
        if datos['oido']['parecido'] < PARECIDO_MINIMO:
            raise MotorError('omni_flash no dijo la frase aprobada (se oyó: «%s»)' % sala.redactar(dicho)[:160],
                             intermitente=True)
        malas = pegas(datos['oido'], modo)
        if malas:
            datos['pegas'] = malas
            if exigente:
                error = MotorError('la toma dijo la frase pero %s; se repite' % ' y '.join(malas), intermitente=True)
                error.revision = True
                raise error
    return destino, datos
