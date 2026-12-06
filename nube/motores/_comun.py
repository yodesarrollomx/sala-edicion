"""Lo que comparten los motores: el error tipado y cómo encontrar la lámina de un trabajo."""

import json
import pathlib
import shutil

RAIZ = pathlib.Path(__file__).resolve().parent.parent.parent
TIRAS = RAIZ / 'datos' / 'tiras'


class MotorError(RuntimeError):
    """El motor no pudo producir. Quien llama decide si eso dice `pendiente` (inténtalo
    después, o que lo haga la Mac) o `fallo` (algo está mal de verdad) — el motor nunca
    decide por sí mismo cuál de los dos es: sólo reporta qué pasó."""

    def __init__(self, mensaje, intermitente=False):
        super().__init__(mensaje)
        # intermitente=True: «no me tocó esta vez» (cuota, servicio ocupado) — sala_ejecutor
        # lo deja 'pendiente' para la Mac o para el siguiente intento, NUNCA 'fallo'.
        self.intermitente = intermitente


def sin_saldo(texto):
    """El proveedor de pago rechazó por saldo (29-nov: Google contestó «payment_required», prepago
    agotado). No es una falla de la toma ni del motor: se espera a que Dirección recargue."""
    texto = str(texto or '').lower()
    return any(x in texto for x in ('payment_required', 'prepayment credits', 'sin saldo en google'))


def lamina_de(trabajo):
    """{src, dice, ve, nota} de la lámina de un trabajo. Primero la evidencia; si le falta
    `src` (los trabajos encolados antes del 23-sep no la traían), la tira `datos/tiras/<de>.json`.
    El número sale de `evidencia.lamina` (la tira manda, invariante 29), no del nombre."""
    ev = trabajo.get('evidencia') or {}
    datos = {k: str(ev.get(k) or '') for k in ('src', 'dice', 've', 'nota')}
    if datos['src'] and not toma_elegida(datos['nota']):
        return datos
    datos['src'] = ''
    n = str(ev.get('lamina') or trabajo.get('item') or '').split('-')[0]
    de = str(ev.get('de') or '')
    if not de:
        # Trabajo que perdió su evidencia (el ejecutor la pisaba antes del 23-sep): su pieza
        # y su `item` (número real) bastan para hallarlo en la tira viva de la pieza.
        try:
            from sala_mesa import tiras_por_pieza
            de = (tiras_por_pieza().get(str(trabajo.get('pieza'))) or ('', None))[0] or ''
            ev = dict(ev, n_real=True)
        except Exception:
            de = ''
    ruta = TIRAS / ('%s.json' % de)
    if not n or not ruta.is_file():
        return datos
    try:
        tira = json.loads(ruta.read_text(encoding='utf-8'))
    except ValueError:
        return datos
    mapa = tira.get('mapa') or {}
    if de.find('-nube-') > 0 and not ev.get('n_real'):
        n = str(mapa.get(n, n))   # trabajos viejos: traían el número de la carta, no el real
    for i, lam in enumerate(tira.get('laminas') or []):
        if isinstance(lam, dict) and str(lam.get('n') or i + 1) == n:
            for k in datos:
                datos[k] = datos[k] or str(lam.get(k) or '')
            elegida = toma_elegida(datos['nota'] or str(ev.get('nota') or ''))
            tomas = lam.get('candidatas') or []
            if not ev.get('de') and not elegida and any(c.get('motor') for c in tomas):
                # Sin evidencia no se sabe qué toma eligió el editor: mejor no producir que
                # animar la versión vieja (14-sep).
                datos['src'] = ''
                break
            if elegida and 0 < elegida <= len(tomas):
                # 14-sep: se animó la foto vieja porque nadie siguió la toma elegida. La
                # toma manda: su original (png) y su texto sustituyen a la versión anterior.
                t = tomas[elegida - 1]
                datos['src'] = str(t.get('original') or t.get('src') or datos['src'])
                datos['dice'] = str(t.get('dice') or datos['dice'])
            break
    return datos


def toma_elegida(nota):
    """«[toma elegida: 2]» (lo que escribe la Sala al tocar «Ésta», en base 1) → 2."""
    import re
    m = re.search(r'\[toma elegida:\s*(\d+)\]', nota or '')
    return int(m.group(1)) if m else 0


def traer_imagen(trabajo, cat, destino):
    """Deja la imagen de la lámina en `destino`: del repo si el archivo está en el checkout,
    si no de Drive vía catálogo. Sin ninguna de las dos, intermitente (falta catalogar)."""
    import sala_catalogo as catalogo
    import sala_drive as drive
    lam = lamina_de(trabajo)
    src = lam['src']
    from motores.politica_imagen import fuente_retirada
    if fuente_retirada(src):
        raise MotorError('fuente de imagen retirada por Dirección; espera su reemplazo y revisión', intermitente=True)
    if not src:
        raise MotorError('el trabajo %s no dice qué lámina es (ni evidencia.src ni tira)'
                         % trabajo.get('id'), intermitente=True)
    local = RAIZ / src.lstrip('/')
    if local.is_file():
        shutil.copyfile(local, destino)
        return lam
    d = catalogo.drive_de(src, cat)
    if not d or not d.get('original'):
        raise MotorError('la lámina %s no está en el repo ni en el catálogo de Drive '
                         '(accion:catalogar)' % src, intermitente=True)
    drive.bajar(d['original'], destino)
    return lam
