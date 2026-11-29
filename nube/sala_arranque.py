#!/usr/bin/env python3
"""El arranque y el semillero: lo que la ronda /sala hacía en la Mac y se perdió con la mudanza.

Dos trabajos, cada uno con su bandera (chinches #20 y #21 de Alejandro, 23-sep):

  --ideas    EL SEMILLERO. Por cada rama viva del árbol, 3 ideas nuevas de publicación (hoja IDEAS,
             estado `propuesta`) y, si hay menos de 5 ramas vivas, 1 premisa candidata (hoja ARBOL,
             nivel `premisa_candidata`). Él elige en el Árbol. Idempotente por día: si hoy ya se
             propusieron para una rama, no se repite.
  --arrancar EL ARRANQUE. Cada idea elegida (`elegida` / `en_produccion`) que todavía no tiene tira
             recibe su guion (una línea por lámina: dice / ve / entiende) y su PRIMERA lámina con 2
             tomas (cerebro → imagen → compositor, las mismas piezas que el montador de la mesa). La
             tira se escribe en datos/tiras y la carta queda en el plan.
  --montar   Monta en la mesa las cartas del plan (accion:proponer), después de publicar la tira.

Lo que NO hace: decidir por él (INVIOLABLE 3), borrar ideas, tocar piezas con tira o publicadas.
`--simular` dice lo que haría sin gastar ni escribir.
"""
import argparse
import hashlib
import json
import pathlib
import re
import sys
import unicodedata

import sala_cliente as sala
from motores import cerebro
from motores._comun import MotorError
from motores.estrategia import con_estrategia
from contenido_reglas import ContenidoVetado, exigir

RAIZ = pathlib.Path(__file__).resolve().parent.parent
DATOS = RAIZ / 'datos'
TIRAS = DATOS / 'tiras'
PLAN = RAIZ / 'nube' / '.producido' / 'plan-arranque.json'
N_LAMINAS = {'lámina': 1, 'lamina': 1, 'carrusel': 5, 'reel': 6}

INSTR_GUION = (
    'Eres guionista de piezas cortas para redes de Yo Desarrollo, una desarrolladora inmobiliaria '
    'que vende el Plan de Potencial de un terreno (qué puede llegar a ser, calculado, no opinado). '
    'La pieza es un relato con giro que termina en el Plan de Potencial Personalizado (ver ESTRATEGIA). '
    'Tono: cálido, directo, local, sin tecnicismos ni cifras de dinero, sin «gratis». Devuelve SOLO un '
    'JSON: {"promesa": "una frase", "laminas": [{"n": 1, "dice": "texto corto que va escrito en la '
    'lámina (máx 14 palabras)", "ve": "qué se ve en la ilustración, concreto: personas, lugar, luz", '
    '"entiende": "qué entiende quien la ve"}]}.')

INSTR_IDEAS = (
    'Eres editor de contenido de Yo Desarrollo (desarrolladora inmobiliaria; vende el Plan de '
    'Potencial de un terreno). Propón ideas de publicación NUEVAS, distintas de las que ya existen, que '
    'defiendan la premisa dada. Sin cifras de dinero ni «gratis». Devuelve SOLO un JSON: {"ideas": '
    '[{"titulo": "título corto y memorable", "bajada": "una frase: de qué trata", "formato": "Lámina" | '
    '"Carrusel" | "Reel"}]}.')

INSTR_PREMISA = (
    'Eres estratega de marca de Yo Desarrollo (Plan de Potencial de terrenos). Propón UNA '
    'premisa nueva —una afirmación que la marca pueda defender con varias publicaciones— distinta de las '
    'que ya existen. Devuelve SOLO un JSON: {"titulo": "la premisa en una frase", "bajada": "por qué '
    'importa, en una frase"}.')


def _leer(p, defecto=None):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return defecto


def slug(texto):
    t = unicodedata.normalize('NFD', str(texto or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', t).strip('-')[:40] or 'idea'


def pensar(texto, instruccion, reglas, cola):
    """Gemini primero; OpenAI con tope si Gemini no contesta (la misma cascada del cerebro)."""
    fallas = []
    # 23-sep: Gemini tardó >60 s y el TimeoutError (no es MotorError) tumbó toda la corrida.
    # Una red lenta es un intento fallido, no un choque: se reintenta Gemini una vez y se sigue.
    for nombre, f in (('gemini', lambda: cerebro._gemini(texto, reglas, con_estrategia(instruccion, reglas))),
                      ('gemini', lambda: cerebro._gemini(texto, reglas, con_estrategia(instruccion, reglas))),
                      ('openai', lambda: cerebro._openai(texto, reglas, cola or [], con_estrategia(instruccion, reglas)))):
        try:
            crudo = f()
        except (MotorError, OSError, ValueError) as e:   # OSError cubre TimeoutError y URLError
            fallas.append('%s: %s' % (nombre, e))
            continue
        d = cerebro._json_de(crudo)
        if d:
            try:
                exigir(d, reglas, 'salida')
                if instruccion == INSTR_GUION:
                    for lam in d.get('laminas') or []:
                        cerebro.validar_texto_nuevo(lam.get('dice'))
            except (ContenidoVetado, MotorError) as e:
                fallas.append('%s: %s' % (nombre, e))
                continue
            return d
        fallas.append('%s contestó sin JSON: «%s»' % (nombre, re.sub(r'\s+', ' ', str(crudo))[:160]))
    raise MotorError('el cerebro no contestó con un JSON (%s)' % ' | '.join(fallas), intermitente=True)


def leer_hoja(recurso, clave, respaldo):
    try:
        r = sala.get(recurso) or {}
        v = r.get(clave)
        if isinstance(v, list):
            return v, 'sheet'
    except sala.SalaError as e:
        sala.avisar('⚠ no leí %s del Sheet (%s): uso la copia del repo' % (recurso, e))
    return (_leer(DATOS / respaldo, {}) or {}).get(clave) or [], 'copia'


def slugs_con_tira():
    out = set()
    for tid in _leer(TIRAS / 'index.json', []) or []:
        t = _leer(TIRAS / (tid + '.json'), {}) or {}
        for s in (t.get('pieza_slug'), slug(t.get('pieza')), str(tid).split('-')[0]):
            if s:
                out.add(slug(s))
    return out


# ───────────────────────────── el semillero (#20) ─────────────────────────────
def semillero_en_pausa(reglas):
    """9-nov-2026 · Sala corta. Dirección pausó el generador de ideas: había 641 guardadas, unas 26
    elegidas, y seguían naciendo unas 11 al día. REGLAS `semillero_activo` = 0 lo calla, lo lance
    quien lo lance (horario, botón o recuperación). Sin la regla, o con 1, sigue sembrando."""
    return str((reglas or {}).get('semillero_activo', '1')).strip().lower() in ('0', 'no', 'false', 'pausa')


def listas_en_el_monton(expedientes):
    """Piezas con paquete armado que todavía no se publican: lo que «Te toca» enseña como el montón."""
    from sala_salida import es_publicada
    return sum(1 for e in (expedientes or {}).values()
               if isinstance(e, dict) and isinstance(e.get('paquete'), dict) and not es_publicada(e))


def monton_suficiente(reglas, leer=None):
    """28-nov-2026 · semillero por demanda. Con REGLAS `semillero_minimo_monton` = N (mayor que 0) sólo se
    proponen ideas si el montón tiene menos de N piezas listas; 0, vacía o ilegible = sin condición.
    Devuelve (True, motivo) cuando NO hay que sembrar. Si el Sheet no entrega los expedientes no se
    supone un montón vacío (INVIOLABLE 4): no se siembra y se dice por qué."""
    try:
        minimo = int(float(str((reglas or {}).get('semillero_minimo_monton') or 0)))
    except ValueError:
        minimo = 0
    if minimo <= 0:
        return False, ''
    try:
        if leer is None:
            from sala_salida import leer_expedientes as leer
        listas = listas_en_el_monton(leer())
    except Exception as e:                           # noqa: BLE001 — sin lectura no se decide a ciegas
        return True, 'no pude leer el montón (%s); no se proponen ideas a ciegas' % sala.redactar(str(e))[:120]
    if listas >= minimo:
        return True, 'el montón tiene %d piezas listas (mínimo %d): no hacen falta ideas nuevas' % (listas, minimo)
    return False, 'el montón tiene %d piezas listas, menos de %d: se proponen ideas' % (listas, minimo)


def semillero(simular, reglas, cola):
    if semillero_en_pausa(reglas):
        sala.avisar('· semillero en pausa (REGLAS semillero_activo = 0): no se proponen ideas ni premisas')
        return 0
    sobra, motivo = monton_suficiente(reglas)
    if motivo:
        sala.avisar('· semillero por demanda (REGLAS semillero_minimo_monton): %s' % motivo)
    if sobra:
        return 0
    nodos, _ = leer_hoja('arbol', 'nodos', 'arbol.json')
    ideas, fuente = leer_hoja('ideas', 'ideas', 'ideas.json')
    hoy = sala.hoy_hermosillo()
    temas = [n for n in nodos if n.get('nivel') == 'tema' and 'cortada' not in str(n.get('estado') or '')]
    existentes = {slug(i.get('titulo')) for i in ideas} | {i.get('id') for i in ideas}
    nuevas = []
    for tm in temas:
        de_hoy = [i for i in ideas if i.get('premisa') == tm.get('id') and str(i.get('creada')) == hoy]
        if len(de_hoy) >= 3:
            sala.avisar('· %s: ya tiene sus 3 ideas de hoy' % tm.get('titulo'))
            continue
        ya = [i.get('titulo') for i in ideas if i.get('premisa') == tm.get('id')]
        if simular:
            sala.avisar('  — simulación — 3 ideas para «%s»' % tm.get('titulo'))
            continue
        try:
            d = pensar('Premisa: %s\nPor qué: %s\nIdeas que YA existen (no repitas): %s\nPropón 3.'
                       % (tm.get('titulo'), tm.get('bajada') or '', '; '.join(ya[:30]) or 'ninguna'),
                       INSTR_IDEAS, reglas, cola)
        except MotorError as e:
            sala.avisar('  ✗ %s: %s' % (tm.get('titulo'), e))
            continue
        for x in (d.get('ideas') or [])[:3]:
            iid = slug(x.get('titulo'))
            if not x.get('titulo') or iid in existentes:
                continue
            existentes.add(iid)
            fmt = str(x.get('formato') or 'Lámina').strip().capitalize()
            if escalera_activa(reglas):
                fmt = 'Lámina'                       # toda semilla empieza en el primer peldaño
            nuevas.append({'premisa': tm.get('id'), 'id': iid, 'titulo': x['titulo'][:90],
                           'bajada': str(x.get('bajada') or '')[:200],
                           'formato': fmt if fmt.lower() in N_LAMINAS else 'Lámina',
                           'estado': 'propuesta', 'creada': hoy, 'nota': 'propuesta por el semillero'})
    if nuevas:
        sala.post('ideas', forzar=1, filas=nuevas)
    sala.avisar('ideas nuevas: %d%s' % (len(nuevas), '' if fuente == 'sheet' else ' (leí la copia)'))

    vivas = len(temas)
    ya_cand = [n for n in nodos if n.get('nivel') == 'premisa_candidata' and n.get('estado') == 'candidata']
    if vivas < 5 and not ya_cand and not simular:
        try:
            p = pensar('Premisas vivas: %s' % '; '.join(t.get('titulo') or '' for t in temas),
                       INSTR_PREMISA, reglas, cola)
            fila = {'nivel': 'premisa_candidata', 'id': 'cand-' + slug(p.get('titulo')), 'padre': 'ppp',
                    'titulo': str(p.get('titulo') or '')[:120], 'bajada': str(p.get('bajada') or '')[:200],
                    'orden': 99, 'estado': 'candidata', 'nota': 'propuesta por el semillero ' + hoy}
            if fila['titulo']:
                sala.post('arbol', forzar=1, filas=[fila])
                sala.avisar('premisa candidata: «%s»' % fila['titulo'])
        except MotorError as e:
            sala.avisar('  ✗ premisa candidata: %s' % e)
    return 0


# ───────────────────────────── la escalera (28-nov-2026) ─────────────────────────────
# Dirección: «todo sigue desde la misma semilla». Una idea ya no nace con su formato sorteado:
# nace como LÁMINA; cuando esa lámina queda aprobada y empacada, la MISMA idea sube a CARRUSEL
# (cinco láminas, como historieta). El tercer peldaño es el video: con el video encendido (REGLAS
# `nube_ejecuta_etapas` con escena y corte) el carrusel aprobado sube a reel. `escalera_activa` = 1 la enciende.
SUBE = {'lámina': 'Carrusel', 'lamina': 'Carrusel'}
SUBE_VIDEO = {'carrusel': 'Reel'}                     # tercer peldaño: sólo con el video encendido
ESCALERA_POR_CORRIDA = 2                              # peldaños nuevos por corrida: no vaciar el cupo de imágenes


def escalera_activa(reglas):
    return str((reglas or {}).get('escalera_activa', '0')).strip().lower() in ('1', 'si', 'sí', 'true')


def peldanos(tiras, expedientes, ideas, con_tira, hoy, tope=ESCALERA_POR_CORRIDA, video=False, vetado=None):
    """Las ideas que suben un peldaño: filas listas para IDEAS. No escribe ni llama a nadie.

    Sube la pieza cuyo formato tiene peldaño siguiente y que ya tiene paquete (todas sus láminas
    aprobadas por el consejo o los editores, y su texto). No sube dos veces: si la idea del
    peldaño ya existe o ya tiene tira, se salta."""
    ideas = [i for i in (ideas or []) if isinstance(i, dict)]
    ids = {slug(i.get('id')) for i in ideas} | {slug(i.get('titulo')) for i in ideas}
    por_slug = {slug(i.get('id')): i for i in ideas}
    out, vistos = [], set()
    for t in tiras or []:
        if not isinstance(t, dict):
            continue
        fmt = str(t.get('formato') or '').strip().lower()
        destino = SUBE.get(fmt) or (SUBE_VIDEO.get(fmt) if video else None)
        nombre = str(t.get('pieza') or '').strip()
        s = slug(t.get('pieza_slug') or nombre)
        if not destino or not nombre or s in vistos:
            continue
        vistos.add(s)
        exp = (expedientes or {}).get(nombre)
        if not (isinstance(exp, dict) and isinstance(exp.get('paquete'), dict)):
            continue
        sufijo = '-' + slug(destino)
        base = s[:-len('-carrusel')] if s.endswith('-carrusel') else s     # misma semilla, no «-carrusel-reel»
        nuevo = base[:40 - len(sufijo)].strip('-') + sufijo
        if nuevo in ids or nuevo in (con_tira or ()):
            continue
        dice = next((str(l.get('dice')) for l in (t.get('guion') or t.get('laminas') or [])
                     if isinstance(l, dict) and l.get('dice')), '') or str(t.get('promesa') or '')
        madre = por_slug.get(s) or {}
        ids.add(nuevo)
        out.append({'premisa': madre.get('premisa') or '', 'id': nuevo,
                    'titulo': '%s · %s' % (re.sub(r'\s*·\s*carrusel$', '', nombre)[:76], destino.lower()),
                    'bajada': (('La misma historieta ya aprobada, ahora en seis escenas para video: «%s»' if destino == 'Reel' else
                                'La misma idea de la lámina ya aprobada, contada en cinco como historieta: «%s»') % dice)[:200],
                    'formato': destino, 'estado': 'elegida', 'creada': hoy,
                    'nota': 'sube por la escalera desde %s' % s})
        # 28-nov-2026: la cita de una lámina vieja traía una ubicación vetada y el Sheet rechazaba
        # el envío ENTERO en cada corrida: ningún reel subía. Se cita sólo lo que pasa el veto.
        if vetado and vetado(out[-1]):
            out[-1]['bajada'] = ('La misma historieta ya aprobada, ahora en seis escenas para video.' if destino == 'Reel'
                                 else 'La misma idea de la lámina ya aprobada, contada en cinco como historieta.')
            if vetado(out[-1]):
                out.pop()                             # el título mismo trae el veto: no sube
                continue
        if len(out) >= max(0, tope):
            break
    return out


def subir_escalera(ideas, con_tira, hoy, simular, reglas=None):
    """Anota en IDEAS los peldaños que tocan y los devuelve para arrancarlos en esta misma corrida.
    Sin lectura confiable del montón no sube nada (INVIOLABLE 4)."""
    try:
        from sala_salida import leer_expedientes
        expedientes = leer_expedientes()
    except Exception as e:                           # noqa: BLE001
        sala.avisar('· escalera: no pude leer el montón (%s); nada sube a ciegas' % sala.redactar(str(e))[:120])
        return []
    tiras = [_leer(TIRAS / (tid + '.json'), {}) for tid in (_leer(TIRAS / 'index.json', []) or [])]
    from sala_salida import video_en_pausa
    from contenido_reglas import revisar
    candidatas = peldanos(tiras, expedientes, ideas, con_tira, hoy, video=not video_en_pausa(reglas or {}),
                          vetado=lambda fila: bool(revisar(fila, reglas or {}, 'ideas')))
    nuevas = []
    for n in candidatas:                              # una por una: un rechazo no detiene a las demás
        try:
            if not simular:
                sala.post('ideas', forzar=1, filas=[n])
        except sala.SalaError as e:
            sala.avisar('· escalera: «%s» no subió (%s)' % (n['titulo'], sala.redactar(str(e))[:120]))
            continue
        nuevas.append(n)
        sala.avisar('· escalera: «%s» sube a %s' % (n['titulo'], n['formato']))
    if not nuevas:
        sala.avisar('· escalera: ninguna lámina aprobada espera subir')
    return nuevas


# ───────────────────────────── el arranque (#21) ─────────────────────────────
def arranque(simular, reglas, cola, tope):
    from sala_mesa import producir_tomas, guardia, vetadas
    ideas, _ = leer_hoja('ideas', 'ideas', 'ideas.json')
    hoy = sala.hoy_hermosillo()
    con_tira = slugs_con_tira()
    n_tomas = int(float(str(reglas.get('mesa_tomas_por_lamina') or 2)))
    if escalera_activa(reglas):
        try:
            ideas = list(ideas) + subir_escalera(ideas, con_tira, hoy, simular, reglas)
        except sala.SalaError as e:
            sala.avisar('· escalera: el Sheet no guardó el peldaño (%s); se reintenta' % sala.redactar(str(e))[:120])
    pend = [i for i in ideas if re.search(r'elegida|produccion', str(i.get('estado') or ''))
            and slug(i.get('id')) not in con_tira and slug(i.get('titulo')) not in con_tira]
    sala.avisar('ideas elegidas sin arrancar: %d' % len(pend))
    plan = []
    bitacora = []   # 23-sep: lo que la Sala le dice a él de cada idea (datos/arranque.json, repo público)

    def apunta(nombre, resultado, motivo=''):
        m = re.sub(r'key=[^&\s"]+', 'key=***', str(motivo or ''))
        if ' 401' in m or 'invalid authentication' in m:
            m = 'Google rechazó la llave de Gemini (401): hay que renovar GEMINI_API_KEY'
        elif ' 503' in m or 'high demand' in m or 'overloaded' in m.lower():
            m = 'Gemini estaba saturado (503, es de Google y pasa solo); se reintenta en la próxima corrida'
        elif 'timed out' in m:
            m = 'Gemini tardó demasiado en contestar; se reintenta en la próxima corrida'
        elif 'OPENAI' in m and 'gemini' not in m.lower():
            m = 'sin cerebro disponible (Gemini no contestó y no hay respaldo de pago)'
        bitacora.append({'pieza': nombre, 'resultado': resultado, 'motivo': m[:160]})

    for i in pend[:tope]:
        s, nombre = slug(i.get('id') or i.get('titulo')), str(i.get('titulo') or i.get('id'))
        n = N_LAMINAS.get(str(i.get('formato') or '').lower(), 1)
        sala.avisar('▶ %s (%s, %d lámina%s)' % (nombre, i.get('formato'), n, '' if n == 1 else 's'))
        if simular:
            continue
        veto = vetadas(s)
        try:
            pedido_guion = 'Pieza: %s\nDe qué trata: %s\nFormato: %s de %d lámina(s).\nPalabras prohibidas: %s' % (nombre, i.get('bajada') or '', i.get('formato'), n, ', '.join(veto) or 'ninguna')
            if __import__('os').environ.get('SALA_RECIBOS_PRIVADOS') == '1':
                from sala_recibos import Recibos, digest, canonical
                from snapshots_online import OnlineError
                source = {'idea': i.get('id'), 'pedido': pedido_guion,
                          'instruccion': con_estrategia(INSTR_GUION, reglas)}
                rid = digest(canonical({'etapa': 'guion', **source}))
                recibos = Recibos(rid)
                try:
                    previo = recibos.get('plan.zip')
                    if previo:
                        g = previo[0]['guion']
                    else:
                        r_guion = dict(reglas, _cerebro_traza=[])
                        g = pensar(pedido_guion, INSTR_GUION, r_guion, cola)
                        recibos.put('plan.zip', {'entradas': source, 'guion': g,
                                                'cerebro_llamadas': r_guion['_cerebro_traza']})
                except OnlineError:
                    raise MotorError('Guion privado sin confirmar; se conserva pendiente', intermitente=True) from None
            else:
                g = pensar(pedido_guion, INSTR_GUION, reglas, cola)
        except MotorError as e:
            sala.avisar('  ✗ sin guion: %s' % e)
            apunta(nombre, 'sin guion', e)
            continue
        lams = [l for l in (g.get('laminas') or []) if l.get('dice')][:n]
        if not lams:
            sala.avisar('  ✗ el guion vino vacío')
            apunta(nombre, 'sin guion', 'el cerebro devolvió un guion vacío')
            continue
        for k, l in enumerate(lams, 1):
            l['n'] = k
            if guardia(str(l.get('dice')), veto):
                l['dice'] = ''
        lam1 = dict(lams[0])
        if not lam1.get('dice'):
            sala.avisar('  ✗ el texto de la lámina 1 trae algo prohibido; no se arranca')
            apunta(nombre, 'sin lámina', 'el texto traía una palabra vetada; se reintenta')
            continue
        t = {'_fuente_recibo': 'idea:' + str(i.get('id') or s), 'pieza': nombre, 'pieza_slug': s, 'promesa': g.get('promesa') or i.get('bajada') or '',
             'laminas': [lam1]}
        try:
            exigir(dict(t, titulo=nombre, guion=lams), reglas, 'arranque')
        except ContenidoVetado as e:
            apunta(nombre, 'sin guion', e)
            continue
        carpeta = RAIZ / 'laminas' / ('%s-a%s' % (s, hoy))
        tomas, avisos = producir_tomas(s, t, lam1, '', reglas, cola, carpeta, n_tomas)
        for a in avisos:
            sala.avisar('     ⚠ %s' % a)
        if not tomas:
            sala.avisar('  ✗ sin tomas para la lámina 1: se intenta en la próxima corrida')
            apunta(nombre, 'sin lámina', '; '.join(avisos) or 'el motor de imagen no devolvió tomas')
            continue
        lam1.update({'src': tomas[0]['src'], 'estado': 'propuesta', 'version': 1, 'fecha': hoy,
                     'candidatas': tomas, 'dice': tomas[0].get('dice') or lam1['dice']})
        tid = '%s-arranque-%s-%s' % (s, hoy, hashlib.md5(json.dumps(lams, ensure_ascii=False).encode()).hexdigest()[:6])
        tira = {'pieza': nombre, 'pieza_slug': s, 'promesa': t['promesa'], 'formato': i.get('formato'),
                'laminas': [lam1], 'guion': lams, 'decidir': [1], 'mapa': {'1': 1}, 'fecha': hoy,
                'titulo': '%s · arranque: guion y lámina 1' % nombre,
                'nota': ('Idea elegida en el Árbol. Aquí va el guion completo y la PRIMERA lámina con %d tomas: '
                         'elige una con «Ésta». Cuando la apruebes, las demás se hacen a su semejanza.' % len(tomas)),
                'origen': 'arranque-de idea %s' % i.get('id'), 'base': None}
        (TIRAS / (tid + '.json')).write_text(json.dumps(tira, ensure_ascii=False, indent=1), encoding='utf-8')
        idx = _leer(TIRAS / 'index.json', []) or []
        if tid not in idx:
            (TIRAS / 'index.json').write_text(json.dumps([tid] + idx, ensure_ascii=False), encoding='utf-8')
        plan.append({'familia': s, 'tira_id': tid, 'carta': {
            'id': tid, 'titulo': tira['titulo'], 'tipo': 'laminas', 'laminas': [lam1['src']],
            'opciones': [], 'video': None, 'origen': tira['origen']}})
        apunta(nombre, 'arrancada', 'guion de %d lámina(s) y lámina 1 con %d tomas en tu mesa' % (len(lams), len(tomas)))
        sala.avisar('  ✓ guion de %d lámina(s) y %d tomas de la lámina 1 · tira %s' % (len(lams), len(tomas), tid))
    if not simular:
        PLAN.parent.mkdir(parents=True, exist_ok=True)
        PLAN.write_text(json.dumps({'fecha': hoy, 'cartas': plan}, ensure_ascii=False, indent=1), encoding='utf-8')
        import datetime
        (DATOS / 'arranque.json').write_text(json.dumps({'corrida': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),
            'piezas': bitacora}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    sala.avisar('resumen: %d pieza(s) arrancadas' % len(plan))
    return 0


def montar():
    plan = _leer(PLAN, None)
    if not plan or not plan.get('cartas'):
        sala.avisar('nada que montar')
        return 0
    import os
    if os.environ.get('SALA_PUBLICADOR_MODO') == 'snapshots':
        from sala_mesa import _snapshot_publicado
        for c in plan['cartas']:
            rutas = list((c.get('carta') or {}).get('laminas') or [])
            rutas.append('datos/tiras/' + c['tira_id'] + '.json')
            if not all(_snapshot_publicado(ruta) for ruta in rutas):
                raise sala.SalaError('Arranque sin versión pública confirmada; no se monta')
    for c in plan['cartas']:
        tira = _leer(TIRAS / (c['tira_id'] + '.json'), None)
        if not isinstance(tira, dict):
            raise sala.SalaError('no se monta una carta sin su tira')
        try:
            exigir(tira, ruta='tira')
        except ContenidoVetado as e:
            raise sala.SalaError(str(e)) from e
        respuesta = sala.post('proponer', fecha=plan['fecha'], propuestas=[c['carta']], familia=c['familia'])
        if not isinstance(respuesta, dict) or not respuesta.get('ok'):
            raise sala.SalaError('GAS no confirmó el arranque; conservar plan')
        sala.avisar('✓ en tu mesa: %s' % c['tira_id'])
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ideas', action='store_true')
    ap.add_argument('--arrancar', action='store_true')
    ap.add_argument('--montar', action='store_true')
    ap.add_argument('--simular', action='store_true')
    ap.add_argument('--tope', type=int, default=4)
    args = ap.parse_args()
    sala.enmascarar_en_actions()
    if args.montar:
        return montar()
    try:
        reglas = (sala.get('reglas') or {}).get('reglas') or {}
        cola = (sala.get('cola') or {}).get('cola') or []
    except sala.SalaError as e:
        sala.avisar('✗ no pude leer REGLAS/COLA: %s' % e)
        return 2
    rc = 0
    if args.ideas:
        rc |= semillero(args.simular, reglas, cola)
    if args.arrancar:
        rc |= arranque(args.simular, reglas, cola, args.tope)
    return rc


if __name__ == '__main__':
    sys.exit(main())
