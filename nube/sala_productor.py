#!/usr/bin/env python3
"""El productor, en la nube: abre compuertas y ENCOLA. Nunca ejecuta.

Qué hace: lee las marcas del día y, lámina por lámina, escribe en la hoja COLA los trabajos
que quedaron habilitados. Es el `--planear` del productor de la Mac.

Qué NO hace, y por qué: **no ejecuta ninguna etapa**. Una escena cuesta ~17 minutos de
máquina con GPU; un runner de GitHub no tiene GPU. Pero además no debe: la invariante 54 dice
que el productor encola y que ejecutar lo enciende Alejandro desde el Sheet
(`productor_ejecuta_etapas`, vacía de fábrica). Encolar no destruye nada; por eso el estado de
fábrica es el seguro. En la nube ese seguro es además físico.

Las reglas que cuida:

  · INVIOLABLE 10 / PASO 0 — con una petición abierta no se abre ninguna compuerta nueva.
  · Invariante 51 — la compuerta se abre RAMA POR RAMA: un «sí» abre la escena y la voz de
    ESA lámina aunque sus hermanas sigan abiertas. El corte es la única de todo-o-nada.
  · Invariante 48 — el id de un trabajo es `pieza:etapa:item:version`, con `version` = huella
    del INSUMO, nunca un consecutivo. De ahí sale que correr esto diez veces no repita nada.
  · Invariante 53 — nunca dos productores a la vez. En la nube el candado de archivo no sirve
    (el runner es efímero): lo hace `concurrency:` en el workflow.
  · Invariante 10 del manual — el agente no decide. Sólo escribe COLA.
"""

import argparse
import hashlib
import json
import pathlib
import re
import sys

import sala_catalogo as catalogo
import datos_publicados
import sala_cliente as sala
import sala_produccion as produccion

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MANIFIESTO = RAIZ / 'datos' / 'manifiesto.json'

DEFAULTS = {
    'prospectos_por_rechazo': 2,
    'productor_silencio_desde': 23,
    'productor_silencio_hasta': 7,
    'productor_piezas': '',   # 27-sep: vacío = todas las piezas aprobadas (antes 'apodo' dejaba fuera los datos)
    'productor_ejecuta_etapas': '',
}


def regla(reglas, nombre):
    """Lee del Sheet y, si no está, del default de fábrica — dejando dicho de dónde salió.
    (Regla 46: ningún reporte puede decir «esto lo puso Alejandro» cuando es un default.)"""
    if nombre in reglas and str(reglas[nombre]).strip() != '':
        return reglas[nombre], 'Sheet'
    return DEFAULTS.get(nombre), 'default de fábrica'


def entero(v, si_falla):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return si_falla


def en_silencio(desde, hasta, hora):
    """Cruza la medianoche bien: 23→7 significa callado a las 23, 0, …, 6."""
    if desde == hasta:
        return False
    if desde < hasta:
        return desde <= hora < hasta
    return hora >= desde or hora < hasta


def huella_insumo(lam, cat=None):
    """La `version` del id. INVARIANTE 29: el número de lámina lo dice la TIRA, no el nombre
    del archivo, y la identidad de una lámina es su SERIAL + huella del CATÁLOGO — derivarla
    de una ruta del repo es justo lo que corrompió 8 seriales el 8-sep.

    Orden de preferencia, cada uno declarado en la evidencia del trabajo:
      1. catálogo (`sala_catalogo.huella_de`) — la fuente de verdad, Drive + Sheet.
      2. md5 del archivo en el repo — SÓLO si el catálogo no conoce esa ruta todavía (una
         lámina recién montada que aún no pasó por `accion:catalogar`). Declarado como
         respaldo, nunca como si fuera la identidad canónica.
      3. hash de `{src, dice}` de la tira — si ni el archivo existe (la imagen vive sólo en
         Drive y el catálogo tampoco la conoce todavía).
    """
    lam = normalizar_lamina(lam)
    src = str(lam.get('src') or '')
    if not src and not str(lam.get('dice') or '').strip():
        raise sala.SalaError('lámina sin insumo identificable')
    if src:
        d = catalogo.huella_de(src, cat)
        if d:
            return d['huella'][:8], 'catalogo:' + d['serial']
        p = RAIZ / src.lstrip('/')
        if p.is_file():
            return hashlib.md5(p.read_bytes()).hexdigest()[:8], 'archivo-sin-catalogar'
    semilla = json.dumps({'src': src, 'dice': (lam or {}).get('dice', '')},
                         sort_keys=True, ensure_ascii=False)
    return hashlib.md5(semilla.encode('utf-8')).hexdigest()[:8], 'tira-sin-imagen'


def tira_de(pid):
    try:
        return json.loads((RAIZ / 'datos' / 'tiras' / ('%s.json' % pid)).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def lamina_tira(tira, n):
    return next((l for l in (tira or {}).get('laminas') or [] if str(l.get('n')) == str(n)), None)


def normalizar_lamina(lam):
    return {'src': lam} if isinstance(lam, str) else (lam if isinstance(lam, dict) else {})


def datos_lamina(lam):
    """Lo que un motor necesita para trabajar sin volver a preguntarle al día: qué imagen es
    y qué dice/muestra. Antes la evidencia no llevaba `src` y ninguna escena podía encontrar
    su lámina (se quedaban `pendiente` para siempre con «sin id de Drive»)."""
    lam = normalizar_lamina(lam)
    return {k: str(lam.get(k) or '') for k in ('src', 'dice', 've') if lam.get(k)}


def nota_de(dia, pid, i):
    """La nota que el editor dejó junto a su «no» en esa lámina: el prospecto la tiene que
    atender (LA-LEY §2: la nota persigue a la lámina)."""
    dec = ((dia.get('decisiones') or {}).get('propuestas') or {}).get(pid) or {}
    notas = dec.get('notas') or dec.get('notas_laminas') or []
    if isinstance(notas, list) and i < len(notas):
        return str(notas[i] or '')
    return str(dec.get('nota') or '')


def marcas_de(dia, pid):
    dec = (dia.get('decisiones') or {}).get('propuestas') or {}
    return ((dec.get(pid) or {}).get('laminas')) or []


# ── la escalera, tercer peldaño (28-nov-2026) ───────────────────────────────────────────────
# Dirección: «todo sigue desde la misma semilla» y que el video sea «la historieta animada».
# Un carrusel aprobado y ya empacado sube a video con SUS MISMAS imágenes: el productor abre la
# escena y la voz de cada lámina aprobada y, al final, el corte. No se escribe otro guion ni se
# generan imágenes nuevas. Lo gobiernan REGLAS `escalera_activa` y `nube_ejecuta_etapas`
# (con escena y corte), y `escalera_video_a_la_vez` limita cuántos carruseles van a la vez.
FORMATOS_CARRUSEL = {'carrusel'}
ESCALERA_VIDEO_A_LA_VEZ = 2


def escalera_video(reglas):
    reglas = reglas or {}
    activa = str(reglas.get('escalera_activa', '0')).strip().lower() in ('1', 'si', 'sí', 'true')
    etapas = {x.strip() for x in str(reglas.get('nube_ejecuta_etapas') or '').split(',') if x.strip()}
    return activa and {'escena', 'corte'} <= etapas


def video_hablado(reglas):
    """29-nov-2026 · Dirección: «un modelo donde se vea que se mueven los labios en sincronía, que
    ya venga el video y la voz integrado». El video de la escalera sale así cuando Dirección lo
    pide (REGLAS `escalera_video_hablado`) Y autoriza el gasto de Omni (`omni_flash_tope_dia` > 0,
    sin veto). Si falta cualquiera de las dos, sigue el camino de voz aparte."""
    reglas = reglas or {}
    if not escalera_video(reglas):
        return False
    if str(reglas.get('escalera_video_hablado', '0')).strip().lower() not in ('1', 'si', 'sí', 'true'):
        return False
    import sala_adaptativa
    vetos = {x.strip() for x in str(reglas.get('motores_vetados', '')).split(',')}
    return 'omni_flash' not in vetos and sala_adaptativa.tope_pago(reglas, 'omni_flash') > 0


def version_hablada(ver, cuadro='bandas'):
    """La versión de una escena HABLADA de esa misma imagen: otra identidad en la COLA, para que
    no se confunda con la escena muda ya hecha de la lámina (y el corte, que se deriva de ellas,
    también sea otro). Parte de la huella del catálogo; no la sustituye. La forma de darle la
    lámina a Omni (`cuadro`) también cuenta: cambiarla abre trabajos nuevos y una pieza nunca
    mezcla dos formas. «bandas» conserva la identidad de los primeros trabajos del 29-nov."""
    semilla = '%s:voz-integrada' % ver if cuadro == 'bandas' else '%s:voz-integrada:%s' % (ver, cuadro)
    return hashlib.md5(semilla.encode('utf-8')).hexdigest()[:8]


def paquetes_del_monton(leer=None):
    """Nombres de las piezas con paquete armado. Sin lectura confiable se lanza la excepción: quien
    llama decide no subir nada a ciegas (INVIOLABLE 4)."""
    if leer is None:
        from sala_salida import leer_expedientes as leer
    return {str(nombre).strip() for nombre, e in (leer() or {}).items()
            if isinstance(e, dict) and isinstance(e.get('paquete'), dict)}


def motivo_no_sube(tira, reglas, paquetes, cruda=None):
    """'' si este carrusel ya puede animarse; si no, por qué. 'formato' quiere decir que no es
    cosa de la escalera (no es carrusel, la escalera o el video están apagados, o aún no está
    aprobado y empacado): sigue en Mesa como siempre.

    Lo demás son carruseles ya empacados que NO deben gastar voces ni escenas porque su corte no
    llegaría a ningún lado: guion heredado en texto (nunca abre corte) o un guion con una
    ubicación vetada (el ejecutor valida la tira entera antes de cortar y lo rechaza: el 28-nov
    cuatro carruseles viejos gastaron diez voces así). `cruda` es la tira como está guardada,
    que es la que valida el ejecutor."""
    if not escalera_video(reglas) or not isinstance(tira, dict):
        return 'formato'
    if str(tira.get('formato') or '').strip().lower() not in FORMATOS_CARRUSEL:
        return 'formato'
    if str(tira.get('pieza') or '').strip() not in (paquetes or ()):
        return 'formato'
    if not isinstance(tira.get('guion'), list):
        return 'su guion es texto heredado y nunca abre corte'
    from contenido_reglas import revisar
    if revisar(cruda if isinstance(cruda, dict) else tira, reglas, 'corte'):
        return 'su guion trae una ubicación vetada y el corte lo rechazaría; hay que reescribirlo'
    return ''


def sube_a_video(tira, reglas, paquetes, cruda=None):
    return not motivo_no_sube(tira, reglas, paquetes, cruda)


def trabajos_a_retirar(cola, retiradas):
    """Escena, voz y corte que siguen PENDIENTES de un carrusel que ya no sube a video: se cierran
    con su motivo para no gastar el cupo diario de voces en un video que no va a salir."""
    return [{'id': t.get('id'), 'estado': 'fallo',
             'bloqueado_por': ('escalera: ' + str(retiradas[str(t.get('pieza'))]))[:200]}
            for t in cola if t.get('id') and str(t.get('pieza')) in (retiradas or {})
            and t.get('estado') == 'pendiente' and t.get('etapa') in ('escena', 'voz', 'corte')]


def _evidencia(t):
    """La evidencia de una fila de COLA como diccionario. El Sheet la devuelve como TEXTO JSON
    (el ejecutor la convierte al leer; el productor nunca la había necesitado): el 29-nov tratarla
    como diccionario tumbó la corrida. Lo ilegible cuenta como vacío."""
    ev = t.get('evidencia') if isinstance(t, dict) else None
    if isinstance(ev, str):
        try:
            ev = json.loads(ev or '{}')
        except ValueError:
            ev = None
    return ev if isinstance(ev, dict) else {}


def trabajos_sustituidos(cola, subidas, hablado, cuadro=None):
    """Escena, voz y corte PENDIENTES de un carrusel de la escalera que quedaron de OTRA forma de
    animarlo: de voz aparte cuando ya va con voz integrada (o al revés), o de voz integrada con
    otra forma de darle la lámina a Omni. Se cierran para no gastar en un video que ya no se va
    a armar así. Lo hecho, lo que corre y las correcciones pedidas por un editor no se tocan."""
    import sala_adaptativa

    def de_otra_forma(ev):
        integrada = ev.get('voz') == 'integrada'
        if integrada != bool(hablado):
            return True
        return bool(hablado and cuadro and str(ev.get('cuadro') or sala_adaptativa.CUADRO_SIN_ANOTAR) != cuadro)

    return [{'id': t.get('id'), 'estado': 'fallo',
             'bloqueado_por': 'escalera: lo sustituye el video con voz %s' % ('integrada' if hablado else 'aparte')}
            for t in cola if isinstance(t, dict) and t.get('id') and str(t.get('pieza')) in (subidas or ())
            and t.get('estado') == 'pendiente' and t.get('etapa') in ('escena', 'voz', 'corte')
            and not _evidencia(t).get('correccion') and de_otra_forma(_evidencia(t))]


def limitar_escalera(nuevos, cola, subidas, tope):
    """A lo más `tope` carruseles de la escalera con video sin terminar a la vez. Lo que tiene
    trabajos abiertos termina; lo nuevo espera su turno (no se pierde: la siguiente corrida lo
    vuelve a planear). Devuelve (trabajos que sí se encolan, familias que esperan).

    «Empezado» es tener trabajos ABIERTOS hoy, no haber pasado alguna vez por la COLA: el
    28-nov, en su primera corrida, tres piezas con filas viejas de octubre contaron como
    empezadas y entraron cinco carruseles de golpe en vez de dos."""
    if not subidas:
        return nuevos, []
    de = lambda t: str(t.get('pieza') or '')
    abiertas = {de(t) for t in cola if de(t) in subidas and t.get('estado') in ('pendiente', 'corriendo')}
    permitidas = set(abiertas)
    espera = []
    for t in nuevos:
        f = de(t)
        if f not in subidas or f in permitidas or f in espera:
            continue
        if len(abiertas) < tope:
            permitidas.add(f)
            abiertas.add(f)
        else:
            espera.append(f)
    return [t for t in nuevos if de(t) not in espera], espera


def planear(dia, cola, reglas, cat=None, *, incluir_revisiones=True, paquetes=None, subidas=None, retiradas=None):
    """Devuelve (trabajos_nuevos, bitácora_de_lo_decidido). `cat` es el catálogo ya cargado
    (sala_catalogo.cargar()) — se pasa una vez para no releerlo por cada lámina.

    `paquetes` son los nombres de las piezas ya empacadas (para la escalera); si no se pasan y la
    escalera a video está encendida se leen aquí, igual para quien planea y para quien entrega.
    `subidas`, si se pasa un conjunto, recibe las familias que suben por la escalera;
    `retiradas`, si se pasa un diccionario, las que ya empacadas NO suben, con su motivo."""
    piezas_txt, _ = regla(reglas, 'productor_piezas')
    vigiladas = [x.strip() for x in str(piezas_txt or '').split(',') if x.strip()]
    prospectos = entero(regla(reglas, 'prospectos_por_rechazo')[0], 2)

    ya = {t.get('id') for t in cola}
    nuevos, diario = [], []
    if paquetes is None and escalera_video(reglas):
        try:
            paquetes = paquetes_del_monton()
        except Exception as e:                       # noqa: BLE001 — sin lectura no sube nada a ciegas
            paquetes = set()
            diario.append('escalera: no pude leer el montón (%s); ningún carrusel sube a video a ciegas'
                          % type(e).__name__)
    from sala_vigencia import publicada, registro_publicadas
    publicadas = registro_publicadas()

    for p in (dia.get('propuestas') or []):
        pid = str(p.get('id') or '')
        # 23-sep: la pieza la dice su tira (`mesa-vacia`, no `mesa`), y el número real de cada
        # lámina lo dice su mapa: la carta «lámina 1 de 1» del Apodo es la L6, no la L1.
        tira = tira_de(pid)
        if publicada(p, tira, publicadas):
            diario.append('pieza ya publicada: no se vuelve a encolar')
            continue
        if not tira and re.search(r'-(?:nube|arranque)-\d{4}-\d{2}-\d{2}-', pid):
            # Sin su tira no se sabe qué pieza es: «equipos-que-no-chocan…» acababa en «equipos».
            diario.append('%s: su tira no está a la mano; no se encola a ciegas' % pid)
            continue
        mapa = (tira or {}).get('mapa') or {}
        familia = str((tira or {}).get('pieza_slug') or (pid.split('-')[0] if pid else ''))
        if vigiladas and familia not in vigiladas and '-nube-' not in pid:
            diario.append('%s no se vigila (REGLA productor_piezas = %s)' % (pid, ','.join(vigiladas)))
            continue
        laminas = p.get('laminas') or []
        if not isinstance(laminas, list) or not laminas:
            continue
        marcas = marcas_de(dia, pid)
        cruda = tira
        hablado = False
        if tira:
            try:
                tira = produccion.resolver_tira(tira,
                    ((dia.get('decisiones') or {}).get('propuestas') or {}).get(pid), p)
            except sala.SalaError:
                diario.append('propuesta sin toma/identidad confirmada; no se encola')
                continue
            if not produccion.es_video(tira):
                motivo = motivo_no_sube(tira, reglas, paquetes, cruda)
                if motivo == 'formato':
                    diario.append('formato de imágenes: continúa en Mesa, sin trabajos de video')
                    continue
                if motivo:
                    if retiradas is not None:
                        retiradas[familia] = motivo
                    diario.append('escalera: %s no sube a video: %s' % (familia, motivo))
                    continue
                if subidas is not None:
                    subidas.add(familia)
                hablado = video_hablado(reglas)
                diario.append('escalera: el carrusel %s ya está aprobado y empacado; sube a video sin guion ni imágenes nuevas%s'
                              % (familia, ' y con la voz integrada (Omni)' if hablado else ''))
        # Con voz integrada cada lámina es UNA toma que ya habla: no se abre voz aparte, y la
        # versión es otra para no pisar la escena muda que la lámina pudo tener.
        etapas = ('escena',) if hablado else ('escena', 'voz')
        if hablado:
            import sala_adaptativa
            cuadro = sala_adaptativa.cuadro_hablado(reglas)
            marca_voz = {'voz': 'integrada', 'cuadro': cuadro}
            ver_de = lambda v, c=cuadro: version_hablada(v, c)
        else:
            marca_voz, ver_de = {}, (lambda v: v)
        estados = []

        for i, lam in enumerate(laminas):
            marca = str(marcas[i]) if i < len(marcas) else ''
            estados.append(marca or 'pendiente')
            item = str(mapa.get(str(i + 1), i + 1)) if tira else str(i + 1)
            lam_t = lamina_tira(tira, item) if tira else None
            try:
                ver, de_donde = huella_insumo(lam_t or lam, cat)
            except sala.SalaError:
                estados[-1] = 'pendiente'
                diario.append('lámina sin insumo identificable; no se encola')
                continue
            ver = ver_de(ver)
            extra = {'n_real': True, **datos_lamina(lam_t)} if lam_t else datos_lamina(lam)
            extra.update(marca_voz)

            if lam_t and lam_t.get('reemplazo_modelo'):
                estados[-1] = 'pendiente'
                diario.append('lámina %s: fuente retirada por Dirección; espera nueva toma y revisión' % item)
                continue
            if marca == 'si':
                # Invariante 51: se abre ESTA rama, sin esperar a las hermanas.
                for etapa in etapas:
                    tid = '%s:%s:%s:%s' % (familia, etapa, item, ver)
                    if tid in ya:
                        continue
                    nuevos.append({'id': tid, 'pieza': familia, 'etapa': etapa, 'item': item,
                                   'estado': 'pendiente', 'prioridad': 5, 'pidio': 'productor-nube',
                                   'evidencia': {'de': pid, 'lamina': item, 'insumo': de_donde,
                                                 'nota': nota_de(dia, pid, i), **extra}})
                    diario.append('abre %s de la lámina %s de %s' % (etapa, item, pid))

            elif marca == 'no' and '-nube-' in pid:
                # Las cartas del montador las rehace el propio montador (05:40): tomas nuevas
                # con esta nota, compuestas y MONTADAS. Un prospecto aquí sólo gastaría cuota
                # en imágenes que nadie ve.
                diario.append('lámina %s de %s: la rehace el montador de la mesa con tu nota' % (item, pid))

            elif marca == 'no':
                # Un «no» abre candidatas, y sólo si no existen ya para ESA lámina en ESA
                # versión — que es justo lo que el id garantiza.
                for k in range(1, prospectos + 1):
                    tid = '%s:prospecto:%s-%d:%s' % (familia, item, k, ver)
                    if tid in ya:
                        continue
                    nuevos.append({'id': tid, 'pieza': familia, 'etapa': 'prospecto',
                                   'item': '%s-%d' % (item, k), 'estado': 'pendiente',
                                   'prioridad': 3, 'pidio': 'productor-nube',
                                   'evidencia': {'de': pid, 'lamina': item, 'insumo': de_donde,
                                                 'nota': nota_de(dia, pid, i), **extra}})
                    diario.append('abre candidata %d de la lámina %s de %s (por un «no»)'
                                  % (k, item, pid))
            # 'pendiente' → nada. Eso le toca al editor, no al productor.

        # El corte es la ÚNICA compuerta de todo-o-nada: todas aprobadas.
        if tira:
            # 23-sep: con tira, «todas» es la PIEZA entera, no la carta (que sólo trae lo que
            # faltaba decidir). Antes una carta de 1 lámina abría el corte de un video de 1 escena.
            nuevos_ids = {x['id'] for x in nuevos}
            por_n = {str(mapa.get(str(i + 1), i + 1)): e for i, e in enumerate(estados)}
            listas, faltan = [], []
            for lt in tira.get('laminas') or []:
                n = str(lt.get('n'))
                ok = not lt.get('reemplazo_modelo') and (por_n.get(n) == 'si' or (n not in por_n and lt.get('estado') == 'aprobada'))
                (listas if ok else faltan).append(lt)
            # Toda rama aprobada avanza, incluso fuera de la tarjeta actual.
            for lt in listas:
                n, h = str(lt.get('n')), ver_de(huella_insumo(lt, cat)[0])
                for etapa in etapas:
                    tid = '%s:%s:%s:%s' % (familia, etapa, n, h)
                    if tid in ya or tid in nuevos_ids:
                        continue
                    nuevos.append({'id': tid, 'pieza': familia, 'etapa': etapa, 'item': n,
                                   'estado': 'pendiente', 'prioridad': 5, 'pidio': 'productor-nube',
                                   'evidencia': {'de': pid, 'lamina': n, 'n_real': True,
                                                 **datos_lamina(lt), **marca_voz}})
                    nuevos_ids.add(tid)
            if isinstance(tira.get('guion'), str):
                diario.append('el corte de %s NO se abre: guion heredado sin lista visual confirmada' % familia)
                continue
            ausentes = produccion.guion_faltante(tira)
            if faltan or ausentes:
                diario.append('el corte de %s NO se abre: %d sin aprobar, %d por producir'
                              % (familia, len(faltan), len(ausentes)))
                continue
            lam_ev = []
            for lt in listas:
                n, h = str(lt.get('n')), ver_de(huella_insumo(lt, cat)[0])
                lam_ev.append({'item': n, 'huella': h})
                for etapa in etapas:   # lo aprobado antes que aún no tiene escena/voz
                    tid = '%s:%s:%s:%s' % (familia, etapa, n, h)
                    if tid in ya or tid in nuevos_ids:
                        continue
                    nuevos.append({'id': tid, 'pieza': familia, 'etapa': etapa, 'item': n,
                                   'estado': 'pendiente', 'prioridad': 5, 'pidio': 'productor-nube',
                                   'evidencia': {'de': pid, 'lamina': n, 'n_real': True,
                                                 **datos_lamina(lt), **marca_voz}})
                    nuevos_ids.add(tid)
            ver_pieza = hashlib.md5(json.dumps(lam_ev, sort_keys=True).encode()).hexdigest()[:8]
            tid = '%s:corte:completo:%s' % (familia, ver_pieza)
            if tid not in ya:
                nuevos.append({'id': tid, 'pieza': familia, 'etapa': 'corte', 'item': 'completo',
                               'estado': 'pendiente', 'prioridad': 7, 'pidio': 'productor-nube',
                               'evidencia': {'de': pid, 'laminas': lam_ev, **marca_voz}})
                diario.append('abre el corte de %s (las %d láminas de la pieza)' % (familia, len(lam_ev)))
            continue
        todas_si = bool(estados) and all(e == 'si' for e in estados)
        if todas_si:
            ver_pieza = hashlib.md5(
                json.dumps([huella_insumo(l, cat)[0]
                            for l in laminas], sort_keys=True).encode()).hexdigest()[:8]
            tid = '%s:corte:completo:%s' % (familia, ver_pieza)
            if tid not in ya:
                # El corte se ensambla en un runner distinto (o mucho después) del que abrió
                # escena/voz de cada lámina — nunca se puede asumir que `.producido/` local
                # sigue ahí. Por eso la evidencia lleva TODO lo que el montador necesita para
                # reconstruir, sin volver a preguntarle al día: la lista de láminas con su
                # `item` y su huella (la misma `ver` que ya identifica sus trabajos de escena
                # y voz en la COLA).
                lam_ev = [{'item': str(i + 1),
                          'huella': huella_insumo(l, cat)[0]}
                         for i, l in enumerate(laminas)]
                nuevos.append({'id': tid, 'pieza': familia, 'etapa': 'corte', 'item': 'completo',
                               'estado': 'pendiente', 'prioridad': 7, 'pidio': 'productor-nube',
                               'evidencia': {'de': pid, 'laminas': lam_ev}})
                diario.append('abre el corte de %s (las %d láminas aprobadas)' % (pid, len(laminas)))
        elif estados:
            abiertas = [i + 1 for i, e in enumerate(estados) if e != 'si']
            diario.append('el corte de %s NO se abre: láminas sin aprobar %s' % (pid, abiertas))

    if incluir_revisiones and reglas.get('video_revision_piezas'):
        from revision_video import planear as planear_revisiones
        base, _ = planear(dia, [], reglas, cat, incluir_revisiones=False, paquetes=paquetes if paquetes is not None else set())
        revisiones, notas_revision = planear_revisiones(dia, cola, reglas, cat, base)
        nuevos.extend(revisiones)
        diario.extend(notas_revision)
    from cola_identidad import consolidar_plan
    nuevos, ambiguos = consolidar_plan(nuevos)
    if ambiguos:
        diario.append('%d identidad(es) con contenido o notas contradictorias: no se encolan' % len(ambiguos))
    return nuevos, diario


def main():
    ap = argparse.ArgumentParser(description='El productor de la Sala: planea y encola.')
    ap.add_argument('--planear', action='store_true', default=True,
                    help='(único modo que existe en la nube)')
    ap.add_argument('--simular', action='store_true', help='dice qué encolaría y no escribe')
    ap.add_argument('--ignorar-silencio', action='store_true',
                    help='sólo para pruebas a mano; los crons nunca lo usan')
    args = ap.parse_args()

    sala.enmascarar_en_actions()

    # PASO 0 — INVIOLABLE 10. Esto va ANTES de la red: si hay una petición abierta, no se
    # abre ninguna compuerta, punto.
    if MANIFIESTO.exists():
        try:
            pet = json.loads(MANIFIESTO.read_text(encoding='utf-8')).get('peticiones') or []
        except ValueError:
            pet = []
        abiertas = [x for x in pet if isinstance(x, dict) and x.get('estado') != 'cumplida']
        if abiertas:
            sala.avisar('PASO 0 · hay %d petición(es) abierta(s). No se abre ninguna compuerta '
                        'nueva (INVIOLABLE 10).' % len(abiertas))
            for x in abiertas:
                sala.avisar('   · %s' % str(x.get('pedido'))[:120])
            return 0
        sala.avisar('PASO 0 · sin peticiones abiertas: se puede planear.')

    try:
        reglas_resp = sala.get('reglas')
        reglas = reglas_resp.get('reglas') or {}
    except sala.SalaError as e:
        sala.avisar('✗ no pude leer REGLAS: %s' % e)
        return 2

    desde = entero(regla(reglas, 'productor_silencio_desde')[0], 23)
    hasta = entero(regla(reglas, 'productor_silencio_hasta')[0], 7)
    hora = sala.hora_hermosillo()
    if en_silencio(desde, hasta, hora) and not args.ignorar_silencio:
        sala.avisar('son las %d h en Hermosillo y el horario quieto va de %d a %d. '
                    'El productor se calla.' % (hora, desde, hasta))
        return 0

    ejecuta, de_donde = regla(reglas, 'productor_ejecuta_etapas')
    if str(ejecuta or '').strip():
        sala.avisar('⚠ productor_ejecuta_etapas = «%s» (viene del %s), pero la nube NO ejecuta '
                    'ninguna etapa: no hay GPU en un runner, y ejecutar lo enciende Alejandro '
                    'para la Mac (invariante 54). Aquí sólo se encola.' % (ejecuta, de_donde))

    try:
        dia = produccion.cargar()
        cola = (sala.get('cola') or {}).get('cola') or []
    except sala.SalaError as e:
        sala.avisar('✗ no pude leer el día o la COLA: %s' % e)
        sala.avisar('  No se encola nada. «No contestó» no es «no hay nada» (INVIOLABLE 4).')
        return 2

    try:
        traidas, avisos = datos_publicados.hidratar(
            p.get('id') for p in dia.get('propuestas') or [] if p.get('laminas'))
    except (OSError, ValueError) as e:
        sala.avisar('✗ no pude traer las tiras publicadas (%s). No se encola nada.' % type(e).__name__)
        return 2
    if traidas or avisos:
        sala.avisar('tiras publicadas: %d traídas; %s' % (traidas, '; '.join(avisos) or 'sin faltantes'))

    try:
        cat = catalogo.cargar()
    except sala.SalaError as e:
        # El catálogo (Sheet + respaldo del repo) fallaron los DOS. No es lo mismo que una
        # lámina que el catálogo simplemente no conoce todavía (eso ya lo maneja
        # huella_insumo con su respaldo declarado) — esto es no tener con qué verificar NADA,
        # así que no se encola con identidades adivinadas.
        sala.avisar('✗ no pude leer el catálogo (ni Sheet ni respaldo): %s' % e)
        sala.avisar('  No se encola nada: sin catálogo, la identidad de cada trabajo se '
                    'basaría en puro nombre de archivo (invariante 29 — así se corrompieron '
                    '8 seriales el 8-sep).')
        return 2

    resumen_fuente = dia.get('_produccion') or {}
    sala.avisar('lectura de producción: alcance=%s, cuenta_historial=%s; %d fuentes observadas, '
                '%d históricas, %d sin acreditar; %d sí y %d no observados'
                % (resumen_fuente.get('alcance', 'no_confirmado'), resumen_fuente.get('cuenta_historial', 'no_confirmada'),
                   *tuple(resumen_fuente.get(k, 0) for k in
                          ('visibles', 'recuperadas', 'fuentes_sin_acreditar', 'si', 'no'))))
    subidas, retiradas = set(), {}
    nuevos, diario = planear(dia, cola, reglas, cat, subidas=subidas, retiradas=retiradas)
    sala.avisar('día %s · %d propuesta(s) · COLA con %d trabajo(s)'
                % (dia.get('fecha'), len(dia.get('propuestas') or []), len(cola)))
    for linea in diario:
        sala.avisar('   · %s' % linea)
    nuevos, en_espera = limitar_escalera(nuevos, cola, subidas,
                                         max(1, entero(reglas.get('escalera_video_a_la_vez'), ESCALERA_VIDEO_A_LA_VEZ)))
    for f in en_espera:
        sala.avisar('   · escalera: %s espera su turno para video (REGLAS escalera_video_a_la_vez)' % f)
    sobrantes = trabajos_a_retirar(cola, retiradas)
    import sala_adaptativa
    sustituidos = trabajos_sustituidos(cola, subidas, video_hablado(reglas), sala_adaptativa.cuadro_hablado(reglas))
    if sustituidos:
        sala.avisar('   · escalera: %d trabajo(s) pendientes quedaron de la otra forma de animar (voz aparte / integrada) y se cierran'
                    % len(sustituidos))
        sobrantes += sustituidos
    if sobrantes:
        if args.simular:
            sala.avisar('— simulación — cerraría %d trabajo(s) de carruseles que ya no suben a video' % len(sobrantes))
        else:
            r = sala.post('cola', op='estado', filas=sobrantes)
            sala.avisar('✓ COLA: %s trabajo(s) cerrados de carruseles que ya no suben a video (no gastan voces)'
                        % r.get('actualizadas'))

    if not nuevos:
        sala.avisar('✓ sin trabajos nuevos para las fuentes vigentes; revisar correcciones y compuertas en Mesa.')
        return 0

    if args.simular:
        sala.avisar('— simulación — encolaría %d trabajo(s):' % len(nuevos))
        for t in nuevos:
            sala.avisar('     %s' % t['id'])
        return 0

    r = sala.post('cola', op='upsert', filas=nuevos)
    sala.avisar('✓ COLA: %s nueva(s), %s actualizada(s)'
                % (r.get('creadas'), r.get('actualizadas')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
