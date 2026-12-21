import io, json, pathlib, sys, tempfile, unittest, urllib.error
from unittest.mock import patch
RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / 'nube'))
import datos_publicados as dp
import sala_productor as productor
from contenido_reglas import marca, solo_marca

PID = 'equipos-que-no-chocan-carrusel-nube-2026-12-16-34690f'


class Publicados(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raiz = pathlib.Path(self.tmp.name)
        (self.raiz / 'datos').mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def lector(self, ruta):
        if ruta in ('datos/piezas.json', 'datos/embudo.json'):
            return b'{"piezas": []}'
        if PID in ruta:
            return json.dumps({'pieza_slug': 'equipos-que-no-chocan-carrusel', 'laminas': [{'n': 1}]}).encode()
        raise urllib.error.HTTPError(ruta, 404, 'no', {}, io.BytesIO())

    def test_trae_la_tira_y_avisa_la_que_falta(self):
        n, avisos = dp.hidratar([PID, 'otra-nube-2026-12-16-aaaaaa', '../x'], self.lector, self.raiz, True)
        self.assertEqual((n, len(avisos)), (1, 1))
        self.assertTrue((self.raiz / 'datos/tiras' / (PID + '.json')).is_file())

    def test_fuera_de_gitlab_no_toca_la_red(self):
        with patch.dict('os.environ', {}, clear=True):
            self.assertEqual(dp.hidratar([PID], lambda r: self.fail('red')), (0, []))

    def test_una_falla_de_red_no_es_un_vacio(self):
        def cae(ruta):
            raise urllib.error.HTTPError(ruta, 500, 'x', {}, io.BytesIO())
        with self.assertRaises(OSError):
            dp.hidratar([PID], cae, self.raiz, True)

    def test_sin_tira_no_inventa_la_pieza(self):
        dia = {'propuestas': [{'id': PID, 'titulo': 'Equipos', 'laminas': ['laminas/x/L2-1.jpg']}],
               'decisiones': {'propuestas': {PID: {'laminas': ['si']}}}}
        with patch.object(productor, 'tira_de', return_value=None), \
                patch('sala_vigencia.registro_publicadas', return_value=set()):
            nuevos, diario = productor.planear(dia, [], {'escalera_activa': '0'}, {})
        self.assertEqual(nuevos, [])
        self.assertIn('no se encola a ciegas', ' '.join(diario))

    def test_la_marca_va_junta(self):
        self.assertEqual(marca('En Yo Desarrollo calculamos'), 'En Yodesarrollo calculamos')
        self.assertEqual(marca('YO DESARROLLO'), 'YODESARROLLO')
        for igual in ('Yodesarrollo', 'yo desarrollo terrenos', 'Yo desarrollo'):
            self.assertEqual(marca(igual), igual)

    def test_solo_marca_no_se_confunde_con_otra_correccion(self):
        self.assertTrue(solo_marca('La marca va en una sola palabra: Yodesarrollo. Conserva la misma idea y el mismo texto'))
        for otra in ('Más luz y el mismo texto', 'DICE YO DESARROLLO SEPARADO, cambia el texto', ''):
            self.assertFalse(solo_marca(otra))


if __name__ == '__main__':
    unittest.main()
