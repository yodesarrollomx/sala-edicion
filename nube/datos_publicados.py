"""El motor de GitLab trabaja con una copia del repo cuyas tiras se quedaron en el 29-nov.

Las tiras nuevas y el registro de publicadas viajan en el snapshot que sirve Pages. Sin ellas
el productor no sabía de qué pieza era una carta y encolaba «equipos», «mas» u «obra»
(12 y 21-dic). Aquí se traen antes de planear o ejecutar. Sólo escribe en el checkout de GitLab.
"""
import json
import os
import pathlib
import re
import urllib.error
import urllib.request

RAIZ = pathlib.Path(__file__).resolve().parents[1]
PAGES = 'https://yodesarrollomx.github.io/sala-edicion/'
PID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,180}')
TOPE = 8 * 1024 * 1024


def leer(ruta):
    req = urllib.request.Request(PAGES + ruta, headers={'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(req, timeout=30) as r:
        crudo = r.read(TOPE + 1)
    if len(crudo) > TOPE:
        raise ValueError('archivo publicado demasiado grande')
    return crudo


def hidratar(ids, lector=None, raiz=None, forzar=False):
    """(tiras traídas, avisos). Un 404 deja la pieza fuera; cualquier otra falla se propaga."""
    if not forzar and not os.environ.get('GITLAB_CI'):
        return 0, []
    lector, raiz = lector or leer, pathlib.Path(raiz or RAIZ)
    for ruta in ('datos/piezas.json', 'datos/embudo.json'):
        crudo = lector(ruta)
        if not isinstance(json.loads(crudo).get('piezas'), list):
            raise ValueError('%s publicado sin contrato' % ruta)
        (raiz / ruta).write_bytes(crudo)
    traidas, avisos = 0, []
    for pid in sorted({str(x or '') for x in ids}):
        destino = raiz / 'datos' / 'tiras' / (pid + '.json')
        if not PID.fullmatch(pid) or destino.is_file():
            continue
        try:
            crudo = lector('datos/tiras/%s.json' % pid)
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            avisos.append('%s: su tira no está publicada' % pid)
            continue
        tira = json.loads(crudo)
        if not (isinstance(tira, dict) and tira.get('pieza_slug') and tira.get('laminas')):
            avisos.append('%s: tira publicada sin contrato' % pid)
            continue
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(crudo)
        traidas += 1
    return traidas, avisos
