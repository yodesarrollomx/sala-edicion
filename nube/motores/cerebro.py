#!/usr/bin/env python3
"""El cerebro: texto que la nube necesita pensar (por ahora, la receta de una candidata nueva
cuando el editor dijo «no» a una lámina). Cascada de costo:

1. Gemini (`cerebro_modelo`, de fábrica gemini-2.5-flash-lite) — cuota gratis diaria.
2. OpenAI (`cerebro_respaldo_modelo`, de fábrica gpt-4o-mini) — de pago, SÓLO si Gemini no
   contestó, y con tope: `cerebro_pago_tope_dia` llamadas al día (de fábrica 30 ≈ centavos,
   muy por debajo de 1 USD). El conteo vive en la COLA (evidencia.cerebro), no en memoria.

Si ninguno contesta, se usa la receta sin reescribir: un prospecto nunca se queda sin salir
por falta de cerebro — sólo sale menos pulido, y la evidencia lo dice.
"""

import json
import re
import hashlib
import os
import urllib.error
import urllib.request

import sala_cliente as sala
from motores._comun import MotorError
from motores.estrategia import con_estrategia
from contenido_reglas import ContenidoVetado, exigir

ESPERA = 60

INSTRUCCION = (
    'Eres director de arte de piezas publicitarias cortas de una desarrolladora inmobiliaria '
    'de Yo Desarrollo. Reescribe la receta de UNA ilustración para un generador de '
    'imágenes. Mantén el estilo de la receta base. Atiende la nota del editor al pie de la '
    'letra. Nada de texto dentro de la imagen, nada de cifras de dinero. Devuelve SOLO la '
    'receta, en inglés, en un párrafo de máximo 90 palabras.')


def _regla(reglas, nombre, defecto):
    v = str((reglas or {}).get(nombre) or '').strip()
    return v or defecto


def _post_json(url, cuerpo, cabeceras, quien):
    pet = urllib.request.Request(url, data=json.dumps(cuerpo).encode('utf-8'),
                                 headers=dict({'Content-Type': 'application/json'}, **cabeceras),
                                 method='POST')
    try:
        with urllib.request.urlopen(pet, timeout=ESPERA) as r:
            return json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        crudo = e.read().decode('utf-8', 'replace')
        raise MotorError('%s %s: %s' % (quien, e.code, sala.redactar(crudo[:200])),
                         intermitente=e.code in (429, 500, 502, 503))
    except urllib.error.URLError as e:
        raise MotorError('%s no contestó: %s' % (quien, sala.redactar(str(e))), intermitente=True)
    except (TimeoutError, OSError, ValueError) as e:
        # 24-sep: un «read operation timed out» (TimeoutError, no URLError) tumbaba la corrida entera del
        # arranque en vez de contar como un intento fallido del cerebro.
        raise MotorError('%s tardó demasiado o cortó la conexión: %s' % (quien, sala.redactar(str(e))),
                         intermitente=True)


def _gemini(texto, reglas, instruccion=None):
    clave = os.environ.get('GEMINI_API_KEY', '').strip()
    if not clave:
        raise MotorError('falta GEMINI_API_KEY', intermitente=True)
    # Configuración explícita primero; alias ligero vigente y modelo estable
    # comprobados mediante catálogo y respuesta sintética de la misma API.
    modelos = []
    for m in (_regla(reglas, 'cerebro_modelo', 'gemini-flash-lite-latest'),
              'gemini-flash-lite-latest', 'gemini-3.6-flash'):
        if m and m not in modelos:
            modelos.append(m)
    ultimo = None
    for modelo in modelos:
        url = ('https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s'
               % (modelo, clave))
        try:
            _trazar(reglas, 'gemini', modelo, texto, instruccion or con_estrategia(INSTRUCCION, reglas))
            r = _post_json(url, {'systemInstruction': {'parts': [{'text': instruccion or con_estrategia(INSTRUCCION, reglas)}]},
                                 'contents': [{'parts': [{'text': texto}]}]}, {}, 'Gemini ' + modelo)
            break
        except MotorError as e:
            ultimo = e
            if ' 404' not in str(e) and ' 400' not in str(e) and not e.intermitente:
                raise
    else:
        raise ultimo
    try:
        return ''.join(p.get('text', '') for p in r['candidates'][0]['content']['parts']
                       if not p.get('thought')).strip()
    except (KeyError, IndexError):
        raise MotorError('Gemini contestó sin texto', intermitente=True)


def _pagadas_hoy(cola):
    hoy = sala.hoy_hermosillo()
    n = 0
    for t in cola or []:
        ev = t.get('evidencia') or {}
        if ev.get('cerebro') == 'openai' and str(ev.get('fecha') or '').startswith(str(hoy)):
            n += 1
    return n


def _openai(texto, reglas, cola, instruccion=None):
    clave = os.environ.get('OPENAI_API_KEY', '').strip()
    if not clave:
        raise MotorError('sin OPENAI_API_KEY (respaldo de pago no configurado)', intermitente=True)
    tope = int(float(_regla(reglas, 'cerebro_pago_tope_dia', '30')))
    if _pagadas_hoy(cola) >= tope:
        raise MotorError('tope diario del respaldo de pago alcanzado (%d)' % tope,
                         intermitente=True)
    _trazar(reglas, 'openai', _regla(reglas, 'cerebro_respaldo_modelo', 'gpt-4o-mini'), texto, instruccion or con_estrategia(INSTRUCCION, reglas))
    r = _post_json('https://api.openai.com/v1/chat/completions',
                   {'model': _regla(reglas, 'cerebro_respaldo_modelo', 'gpt-4o-mini'),
                    'max_tokens': 220,
                    'messages': [{'role': 'system', 'content': instruccion or con_estrategia(INSTRUCCION, reglas)},
                                 {'role': 'user', 'content': texto}]},
                   {'Authorization': 'Bearer ' + clave}, 'OpenAI')
    try:
        return r['choices'][0]['message']['content'].strip()
    except (KeyError, IndexError):
        raise MotorError('OpenAI contestó sin texto', intermitente=True)


def receta(base, ve, dice, nota, reglas, cola, variante=1):
    """Devuelve (receta, cerebro_usado, avisos)."""
    pedido = ('RECETA BASE: %s\nLO QUE MUESTRA LA LÁMINA: %s\nLO QUE DICE: %s\n'
              'NOTA DEL EDITOR (motivo del rechazo): %s\nVARIANTE número %d: propón una '
              'composición distinta a las anteriores.'
              % (base or '(sin receta base)', ve or '-', dice or '-', nota or '(sin nota)', variante))
    avisos = []
    for nombre, fn in (('gemini', lambda: _gemini(pedido, reglas)),
                       ('openai', lambda: _openai(pedido, reglas, cola))):
        try:
            texto = fn()
            if texto:
                exigir(texto, reglas, 'receta')
                return texto, nombre, avisos
        except (MotorError, ContenidoVetado) as e:
            avisos.append(str(e))
    crudo = ' '.join(x for x in (base, ve, nota) if x).strip()
    if not crudo:
        raise MotorError('ni cerebro ni receta base para esta lámina', intermitente=True)
    try:
        exigir(crudo, reglas, 'receta base')
    except ContenidoVetado as e:
        raise MotorError(str(e)) from e
    return crudo, 'sin-cerebro', avisos



INSTRUCCION_LAMINA = (
    'Eres director creativo de piezas cortas (carrusel de Instagram) de una desarrolladora '
    'inmobiliaria de Yo Desarrollo. El editor RECHAZÓ una lámina y dejó una nota. Rehazla '
    'obedeciendo la nota al pie de la letra y la ESTRATEGIA de arriba. Reglas de la casa: el '
    'texto avanza el relato de la pieza (afirma; pregunta solo si es la lámina 1); una sola idea; '
    'máximo 14 palabras; nada de '
    'cifras de dinero, nada de «gratis», sin plazos ni garantías; áreas en m²; la pareja '
    'protagonista es de estatus medio-alto y ella 2-3 años más joven; la imagen tiene que '
    'sostener el texto (que se vea lo que dice). Si la nota NO pide cambiar el texto, deja el '
    'texto igual. Contesta SOLO un JSON: {"texto": "...", "receta": "...", "porque": "..."} '
    'donde receta es una descripción fotográfica en inglés de máximo 90 palabras, sin texto '
    'dentro de la imagen, y porque dice en una línea cómo atiende la nota.')


def _json_de(texto):
    import re
    m = re.search(r'\{.*\}', texto or '', re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


def edita_texto(nota):
    """Permiso conservador: una prohibición explícita domina una frase ambigua."""
    nota = str(nota or '')
    prohibe = (r'\b(?:no|sin)\s+(?:(?:quiero|pido|necesito)\s+que\s+)?(?:(?:me|lo|le)\s+)?(?:cambi\w*|modifi\w*|reescri\w*|toqu\w*|tocar|alter\w*)[^.;!\n]*\b(?:texto|caption|frase|mensaje)\b'
               r'|\b(?:conserv\w*|mant[eé]n\w*|deja)\b[^.;!\n]*\b(?:texto|caption|frase|mensaje)\b'
               r'|\b(?:texto|caption|frase|mensaje)\b[^.;!\n]*\b(?:igual|intacto|sin cambios|no (?:se )?(?:cambi\w*|toqu\w*))')
    if re.search(prohibe, nota, re.I):
        return False
    return bool(re.search(r'\b(?:cambi\w*|modifi\w*|reescri\w*)[^.;!\n]*\b(?:texto|caption|frase|mensaje)\b'
                          r'|texto no engancha|texto m[aá]s concreto|\bque diga\b|quita[^.;!\n]*pregunta', nota, re.I))


def validar_texto_nuevo(texto):
    # Palabras separadas por espacios; nunca truncar ni revisar texto histórico intacto.
    if not isinstance(texto, str) or not texto.strip() or len(texto.split()) > 14:
        raise MotorError('Texto nuevo inválido: requiere entre 1 y 14 palabras', intermitente=True)
    return texto.strip()


def _trazar(reglas, motor, modelo, texto, instruccion):
    if isinstance(reglas, dict) and isinstance(reglas.get('_cerebro_traza'), list):
        reglas['_cerebro_traza'].append({'motor': motor, 'modelo': modelo,
            'entrada': texto, 'instruccion': instruccion,
            'instruccion_sha256': hashlib.sha256(instruccion.encode()).hexdigest()})


def lamina(pieza, promesa, dice, ve, nota, vetadas, reglas, cola=None, variante=1, referencia='', numero=None):
    """Devuelve ({texto, receta, porque}, cerebro_usado, avisos). Sin cerebro: el texto se
    queda y la receta sale de lo que la lámina ya mostraba + la nota."""
    pedido = ('LÁMINA NÚMERO: %s\n' % (numero or '?')) + ('PIEZA: %s\nPROMESA DE LA PIEZA: %s\nTEXTO ACTUAL: %s\nLO QUE MOSTRABA: %s\n'
              'NOTA DEL EDITOR: %s\nPALABRAS VETADAS (nunca las uses): %s\n'
              'REFERENCIA VISUAL (mismos personajes, lugar y luz; descríbelos igual en la receta): %s\n'
              'VARIANTE %d: propón una composición distinta a las anteriores.'
              % (pieza, promesa or '-', dice or '-', ve or '-', nota or '(sin nota)',
                 ', '.join(vetadas) or '-', referencia or '-', variante))
    pedido += ('\nRELACIÓN TEXTO/IMAGEN: muestra una acción y un objeto concretos que demuestren '
               'el mensaje de esta lámina. Una pareja posando o un atardecer genérico no bastan. '
               'La referencia conserva estilo, personajes y luz, pero la acción y el encuadre '
               'deben avanzar lo que dice el texto actual. Ubicación/terreno: plano, mapa sin letras '
               'o límites del terreno; cálculo/potencial: análisis visible del sitio; expertos: '
               'trabajo sobre un plano. Evita cuerpos superpuestos, caras duplicadas y manos deformadas. '
               'Si la nota sólo rechaza la imagen, conserva exactamente el TEXTO ACTUAL.')
    avisos = []
    for nombre, fn in (('gemini', lambda: _gemini(pedido, reglas, con_estrategia(INSTRUCCION_LAMINA, reglas))),
                       ('openai', lambda: _openai(pedido, reglas, cola, con_estrategia(INSTRUCCION_LAMINA, reglas)))):
        try:
            d = _json_de(fn())
            if d and d.get('receta'):
                d['texto'] = validar_texto_nuevo(d.get('texto')) if edita_texto(nota) or not str(dice or '').strip() else str(dice or '')
                exigir(d, reglas, 'candidata')
                return d, nombre, avisos
            avisos.append('%s contestó sin JSON útil' % nombre)
        except (MotorError, ContenidoVetado) as e:
            avisos.append(str(e))
    # Sin cerebro NO se inventa receta: el 23-sep una receta cruda (la nota en español)
    # hizo que FLUX dibujara hojas con letras sin sentido. Mejor no producir que producir basura.
    raise MotorError('sin cerebro disponible (%s): la lámina espera a la próxima corrida'
                     % ' · '.join(avisos)[:300], intermitente=True)


def fotografia_guion(dice, ve, nota, referencia, reglas, variante=1):
    """Foto sin caption: Gemini gratuito si responde; descripción visual local si no.
    Nunca llama al respaldo de pago ni copia la frase que compone la casa.
    """
    import re
    context = str(ve or '').strip()[:800]
    caption = str(dice or '').strip()
    cambia_texto = edita_texto(nota)
    # El guion explica la intención al traductor; el caption nunca se manda al generador.
    pedido = json.dumps({'visual': context, 'intencion': caption,
                         'correccion_visual': str(nota or '')[:600], 'referencia': referencia,
                         'variante': variante}, ensure_ascii=False)
    instruction = ('Describe ONE literal architectural editorial photograph in English, under 100 words. '
                   'Show the specific action and physical objects in visual. Use intention only to choose '
                   'the scene, NEVER repeat or translate its caption as visible writing. Preserve the '
                   'reference characters, natural light and location. For variant change framing. '
                   'No typography, no text, no words, labels, signs, money or watermarks. '
                   'Return only JSON {"scene":"..."}; never include caption text.')
    if cambia_texto:
        instruction += (' The editor explicitly asks for a caption change. Also return texto: the corrected Spanish caption, '
                        'one idea, at most14 words, no money, locations or promises. Only change what the note requests. '
                        'Never put texto into scene.')
    avisos = []
    try:
        d = _json_de(_gemini(pedido, reglas, instruction))
        scene = str((d or {}).get('scene') or '').strip()
        if scene and (not caption or caption.casefold() not in scene.casefold()):
            exigir(scene, reglas, 'escena fotográfica')
            return {'texto': validar_texto_nuevo(d.get('texto')) if cambia_texto else caption, 'receta': scene, 'porque': 'Fotografía desde la acción del guion; texto compuesto por separado.'}, 'gemini', avisos
    except (MotorError, ContenidoVetado) as e:
        avisos.append(str(e))
    # 28-nov-2026: el motivo del traductor se perdía y la corrida sólo decía «sin traductor». Ya viene redactado.
    porque = ' (%s)' % (sala.redactar(avisos[-1])[:160] if avisos else 'el traductor contestó algo que no sirve')
    if cambia_texto:
        raise MotorError('Corrección explícita de texto pendiente: no respondió el traductor gratuito' + porque, intermitente=True)
    if str(nota or '').strip():
        raise MotorError('Corrección visual pendiente: sin traductor no se aplica la nota' + porque, intermitente=True)
    # La descripción visual del guion es la fuente; no se sustituye por una pareja posando.
    visual = re.sub(r'["“”].*?["“”]', '', context)
    visual = re.sub(r'\b(texto|caption|t[ií]tulo|letrero|tipograf[ií]a)\s*:.*', '', visual, flags=re.I)
    if caption:
        visual = visual.replace(caption, '')
    if not visual.strip():
        raise MotorError('HiDream: falta descripción visual del guion; espera corrección', intermitente=True)
    scene = ('High-end architectural documentary photograph. Concrete action and physical objects '
             'from this scene description: ' + visual.strip() + '. ' +
             ('Approved character and lighting reference: ' + str(referencia or '')[:400] + '. ' if referencia else '') +
             ('Different close-up composition. ' if variante % 2 == 0 else 'Natural medium-wide composition. ') +
             'Professional 35mm photography, natural warm daylight, realistic anatomy, beige and terracotta palette. '
             'Leave the lower central area clear for a separate overlay. No printed text, signs, lettering or logos.')
    exigir(scene, reglas, 'escena visual')
    return {'texto': caption, 'receta': scene, 'porque': 'Descripción visual vigente; conserva el texto separado.'}, 'guion-visual', avisos
