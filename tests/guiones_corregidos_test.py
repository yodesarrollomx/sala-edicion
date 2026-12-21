import copy, json, pathlib, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'nube'))
import guiones_corregidos as g
from contenido_reglas import exigir, prohibidas


class Guiones(unittest.TestCase):
    def test_todo_reemplazo_quita_la_ciudad_y_esta_en_alcance(self):
        for cambios in json.loads(g.ARCHIVO.read_text(encoding='utf-8')).values():
            for ruta, antes, despues in cambios:
                self.assertTrue(g.permitida(ruta) and prohibidas(antes) and not prohibidas(despues))

    def test_no_alcanza_texto_imagen_ni_estado_de_la_lamina(self):
        for campo in ('dice', 'src', 'estado', 'n'):
            with self.assertRaises(ValueError):
                g.corregir({}, [[['laminas', 0, campo], 'a', 'b']])

    def test_aplica_una_vez_y_conserva_lo_demas(self):
        with tempfile.TemporaryDirectory() as tmp:
            pid = 'dato-tres-opiniones-nube-2026-10-12-87ec1e'
            cambios = json.loads(g.ARCHIVO.read_text(encoding='utf-8'))[pid]
            t = {'promesa': cambios[0][1], 'laminas': [{'n': 1, 'dice': 'x', 'src': 's', 've': cambios[1][1]}],
                 'guion': [{'dice': 'x', 've': cambios[2][1]}]}
            f = pathlib.Path(tmp) / (pid + '.json')
            f.write_text(json.dumps(t), encoding='utf-8')
            self.assertEqual(g.aplicar(tmp), {pid: 3})
            nueva = json.loads(f.read_text(encoding='utf-8'))
            exigir(nueva)
            self.assertEqual({k: nueva['laminas'][0][k] for k in ('n', 'dice', 'src')}, {'n': 1, 'dice': 'x', 'src': 's'})
            self.assertEqual(g.aplicar(tmp), {})


if __name__ == '__main__':
    unittest.main()
