"""29-nov-2026 · el corte de tomas que ya traen su voz: se unen, no se mezcla nada."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "nube"))
import sala_montador as m


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg no disponible")
class CorteHabladoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.job = {"pieza": "prueba", "evidencia": {"voz": "integrada", "laminas": [
            {"item": "1", "huella": "aaaaaaaa"}, {"item": "2", "huella": "bbbbbbbb"}]}}
        self.queue = []
        for n, dur, huella, tono in (("1", .6, "aaaaaaaa", 440), ("2", .4, "bbbbbbbb", 880)):
            toma = self.clip(n + ".mp4", dur, "sine=frequency=%d:duration=%s" % (tono, dur))
            self.queue.append({"id": "prueba:escena:%s:%s" % (n, huella), "estado": "hecho",
                               "evidencia": {"ruta_local": str(toma), "formato": "video_hablado", "dice": "Texto"}})

    def tearDown(self):
        self.tmp.cleanup()

    def clip(self, nombre, dur, audio=None):
        ruta = self.root / nombre
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=36x64:r=24:d=%s" % dur]
        if audio:
            cmd += ["-f", "lavfi", "-i", audio, "-shortest", "-c:a", "aac"]
        subprocess.run(cmd + ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(ruta)], check=True)
        return ruta

    def armar(self, job=None, queue=None):
        with patch.object(m, "ANCHO", 72), patch.object(m, "ALTO", 128), \
             patch("motores._comun.lamina_de", return_value={"dice": "Texto sintético", "src": "laminas/a.png"}):
            return m.ensamblar(job or self.job, {}, {}, self.root, self.queue if queue is None else queue)

    def test_une_las_tomas_en_orden_con_su_propio_sonido(self):
        path = self.armar()
        flujos = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                            "stream=codec_type,width,height", "-of", "json", str(path)]))["streams"]
        self.assertEqual({"video", "audio"}, {f["codec_type"] for f in flujos})
        self.assertEqual((72, 128), next((f["width"], f["height"]) for f in flujos if f["codec_type"] == "video"))
        self.assertAlmostEqual(m._duracion(path), 1.0, delta=.12, msg="sin silencios añadidos: dura lo que suman las tomas")
        ruido = subprocess.run(["ffmpeg", "-v", "info", "-nostats", "-i", str(path), "-vn", "-af", "volumedetect",
                                "-f", "null", "-"], capture_output=True, text=True).stderr
        self.assertNotIn("mean_volume: -inf", ruido)
        self.assertNotIn("mean_volume: -91", ruido, "el audio de las tomas llegó al corte")

    def test_no_se_arma_incompleto_ni_con_una_toma_muda_o_sin_voz_integrada(self):
        pendiente = [dict(self.queue[0]), dict(self.queue[1], estado="pendiente")]
        with self.assertRaisesRegex(m.MontadorError, "le falta su escena hablada"):
            self.armar(queue=pendiente)
        with self.assertRaisesRegex(m.MontadorError, "le falta su escena hablada"):
            self.armar(queue=self.queue[:1])
        muda = self.clip("muda.mp4", .3)
        sin_audio = [self.queue[0], dict(self.queue[1], evidencia=dict(self.queue[1]["evidencia"], ruta_local=str(muda)))]
        with self.assertRaisesRegex(m.MontadorError, "sin audio"):
            self.armar(queue=sin_audio)
        vieja = [self.queue[0], dict(self.queue[1], evidencia=dict(self.queue[1]["evidencia"], formato="animacion_codigo"))]
        with self.assertRaisesRegex(m.MontadorError, "no trae voz integrada"):
            self.armar(queue=vieja)

    def test_un_texto_vetado_o_una_fuente_retirada_frenan_el_corte(self):
        with patch.object(m, "ANCHO", 72), patch.object(m, "ALTO", 128), \
             patch("motores._comun.lamina_de", return_value={"dice": "Visítanos en Hermosillo", "src": "laminas/a.png"}):
            with self.assertRaises(m.MontadorError):
                m.ensamblar(self.job, {"contenido_ubicaciones_vetadas": "Hermosillo"}, {}, self.root, self.queue)
        with patch("motores._comun.lamina_de", return_value={"dice": "Texto", "src": "laminas/a.png"}), \
             patch("motores.politica_imagen.fuente_retirada", return_value=True):
            with self.assertRaisesRegex(m.MontadorError, "fuente de imagen retirada"):
                m.ensamblar(self.job, {}, {}, self.root, self.queue)

    def test_un_corte_de_voz_aparte_sigue_por_el_camino_de_siempre(self):
        aparte = {"pieza": "prueba", "evidencia": {"laminas": self.job["evidencia"]["laminas"]}}
        with self.assertRaisesRegex(m.MontadorError, "le falta voz"):
            self.armar(job=aparte)


if __name__ == "__main__":
    unittest.main()
