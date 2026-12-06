import sys, tempfile, subprocess, json, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'nube'))
import sala_adaptativa as a
import sala_motores as m
from motores import escena_codigo as c
from motores._comun import MotorError

class AdaptativaTests(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(etapa='escena',motor='wan_hf',encendido=1,costo=0,tope_dia=2,orden=1)]
    def test_vetos_costos_y_locales(self):
        rows=self.rows+[dict(etapa='escena',motor='ltx_local',encendido=1,costo=0,orden=2)]
        self.assertEqual([],a.candidatos('escena',{'id':'x'},{'motores_vetados':'codigo,wan_hf'},rows,[])[0])
        rows[0]['costo']='pago'
        self.assertEqual(['codigo'],a.candidatos('escena',{'id':'x'},{},rows,[])[0])
    def test_reservas_cuentan_aunque_falle(self):
        q=[dict(etapa='escena',estado='fallo',evidencia={'usos_motores':{'2026-01-01':{'wan_hf':2}}})]
        with patch.object(m,'_hoy_prefijo',return_value='2026-01-01'):
            self.assertEqual(['codigo'],a.candidatos('escena',{'id':'x'},{},self.rows,q)[0])
    def test_exploracion_reproducible(self):
        with patch('sala_puntajes.leer',return_value={'etapas':{}}):
            resultados=[a.candidatos('escena',{'id':str(i)},{},self.rows,[])[0][0] for i in range(1000)]
            self.assertTrue(150<resultados.count('codigo')<250)
            self.assertEqual(a.candidatos('escena',{'id':'x'},{},self.rows,[]),a.candidatos('escena',{'id':'x'},{},self.rows,[]))
    def test_voz_durable_y_duracion(self):
        t={'id':'x:escena:1:h'}
        with self.assertRaises(MotorError):a.duracion_objetivo(t,[])
        self.assertEqual(8.99,a.duracion_objetivo(t,[{'id':'x:voz:1:h','estado':'hecho','evidencia':{'durable':True,'duracion_s':8.84}}]))
    def test_render_real_no_congelado(self):
        self.assertNotEqual(c.frame('Texto sintético',.1,1).tobytes(),c.frame('Texto sintético',.9,1).tobytes())
        with tempfile.TemporaryDirectory() as tmp, patch.object(c,'lamina_de',return_value={'dice':'Prueba sintética de animación.'}):
            p=c.producir({'id':'sintetico'}, {}, {}, tmp, 1.15)
            probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','json',str(p)]))
            self.assertGreaterEqual(float(probe['format']['duration']),1.15)
    def test_pago_apagado_por_omision_y_con_tope(self):
        with patch('sala_puntajes.leer',return_value={'etapas':{}}):
            for i in range(50):
                self.assertNotIn('omni_flash',a.candidatos('escena',{'id':str(i)},{},self.rows,[])[0])
                self.assertNotIn('omni_flash',a.candidatos('escena',{'id':str(i)},{'omni_flash_tope_dia':'no'},self.rows,[])[0])
                # Autorizado: gratis generativo primero, pago después, código al final.
                self.assertEqual(['wan_hf','omni_flash','codigo'],a.candidatos('escena',{'id':str(i)},{'omni_flash_tope_dia':'2'},self.rows,[])[0])
            r={'omni_flash_tope_dia':'2','motores_vetados':'omni_flash'}
            self.assertNotIn('omni_flash',a.candidatos('escena',{'id':'x'},r,self.rows,[])[0])
            # Una fila de MOTORES encendida no basta: sin la regla de Dirección no hay gasto.
            rows=self.rows+[dict(etapa='escena',motor='omni_flash',encendido=1,costo='pago',tope_dia=9,orden=3)]
            self.assertNotIn('omni_flash',a.candidatos('escena',{'id':'x'},{},rows,[])[0])
            q=[dict(etapa='escena',estado='fallo',evidencia={'usos_motores':{'2026-01-01':{'omni_flash':2}}})]
            with patch.object(m,'_hoy_prefijo',return_value='2026-01-01'):
                self.assertNotIn('omni_flash',a.candidatos('escena',{'id':'x'},{'omni_flash_tope_dia':'2'},self.rows,q)[0])
    def test_escena_voz_larga_usa_pago_y_respeta_15s(self):
        cola=lambda s:[{'id':'x:voz:1:h','estado':'hecho','evidencia':{'durable':True,'duracion_s':s}}]
        t={'id':'x:escena:1:h'}; r={'omni_flash_tope_dia':'2'}; usados=[]
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), patch('motores.escena_omni.producir',return_value='v.mp4') as omni:
            ruta,motor,extra=a.escena(t,r,self.rows,{},'/tmp',cola(8.84),usados.append)
            self.assertEqual(('v.mp4','omni_flash',['omni_flash']),(ruta,motor,usados))
            self.assertEqual(8.99,omni.call_args[0][4])
            self.assertTrue(extra['generativa']); self.assertEqual('video_generativo',extra['formato'])
            self.assertEqual('incompatible',extra['intentos_motores'][0]['estado'])
            self.assertIn('pago',extra['cuota'])
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), patch('motores.escena_omni.producir') as omni, patch('motores.escena_codigo.producir',return_value='c.mp4'):
            self.assertEqual('codigo',a.escena(t,r,self.rows,{},'/tmp',cola(20))[1])
            omni.assert_not_called()
    def test_omni_contrato_y_errores(self):
        import base64, io, urllib.error
        from motores import escena_omni as o
        self.assertEqual([3,9,15],[o.duracion(x) for x in (1.2,8.99,15)])
        video=base64.b64encode(b'mp4').decode()
        self.assertEqual(b'mp4',o.extraer_video({'steps':[{'type':'model_output','content':[{'type':'video','mime_type':'video/mp4','data':video}]}]},lambda u:b''))
        self.assertEqual(b'bajado',o.extraer_video({'steps':[{'content':[{'type':'video','uri':'files/abc'}]}]},lambda u:b'bajado' if u=='files/abc' else b''))
        with self.assertRaises(MotorError):o.extraer_video({'steps':[]},lambda u:b'')
        cuerpo=o.peticion(b'jpg','mueve',9,'gemini-omni-1.2-flash')
        self.assertEqual({'type':'video','duration':'9s','aspect_ratio':'9:16','resolution':'720p'},cuerpo['response_format'])
        self.assertEqual('image',cuerpo['input'][0]['type'])
        self.assertEqual('texto',o.peticion(None,'texto',15,'m')['input'])
        refs=o.peticion(None,'<IMAGE_REF_0> camina',15,'m',[b'a',b'b'])
        self.assertEqual(['image','image','text'],[x['type'] for x in refs['input']]); self.assertEqual('reference_to_video',refs['generation_config']['video_config']['task'])
        juntas=o.peticion(b'j','t',15,'m',[b'a',b'b'])                 # primer cuadro y referencias en la misma petición
        self.assertEqual(['image','image','image','text'],[x['type'] for x in juntas['input']])
        self.assertEqual(base64.b64encode(b'j').decode(),juntas['input'][0]['data'])       # el primer cuadro va primero
        self.assertNotIn('generation_config',juntas)                    # ahí el texto dice qué es cada imagen
        self.assertEqual('image_to_video',o.peticion(b'j','t',15,'m')['generation_config']['video_config']['task'])
        self.assertNotIn('generation_config',o.peticion(None,'texto',15,'m'))
        import piloto_omni as p
        u=json.loads(p.UNIVERSO.read_text(encoding='utf-8'))
        for hid,h in u['historias'].items():
            prompt,seg=p.armar(u,hid)
            self.assertEqual(15,seg); self.assertIn(h['dialogo'],prompt); self.assertIn(h['vertice'],u['vertices'])
            self.assertLessEqual(len(h['dialogo'].split()),38)   # cabe hablado en 15 s
            import contenido_reglas; self.assertEqual([],contenido_reglas.prohibidas(prompt))
        with patch.object(o,'generar') as g:
            self.assertEqual(0,p.main(['piloto-terreno','--simular'])); g.assert_not_called()
            self.assertEqual(2,p.main(['no-existe']))
        def http(code):
            return urllib.error.HTTPError('u',code,'x',{},io.BytesIO(json.dumps({'error':{'code':code,'message':'m AIzaSECRETO'}}).encode()))
        with patch.dict('os.environ',{'GEMINI_API_KEY':'AIzaSECRETO'}):
            with patch('urllib.request.urlopen',side_effect=http(429)), self.assertRaises(MotorError) as e:o.llamar('POST','interactions',{})
            self.assertTrue(e.exception.intermitente and e.exception.esperar)
            def http_texto(code,nombre):
                return urllib.error.HTTPError('u',code,'x',{},io.BytesIO(json.dumps({'error':{'code':nombre,'message':'m'}}).encode()))
            with patch('urllib.request.urlopen',side_effect=http_texto(429,'too_many_requests')), self.assertRaises(MotorError) as e:o.llamar('POST','interactions',{})
            self.assertTrue(e.exception.intermitente and e.exception.esperar and e.exception.http==429)   # así contestó Google el 9-nov
            with patch('urllib.request.urlopen',side_effect=http_texto(400,'invalid_request')), self.assertRaises(MotorError) as e:o.llamar('POST','interactions',{})
            self.assertEqual((False,400),(e.exception.intermitente,e.exception.http))
            with patch('urllib.request.urlopen',side_effect=http(400)), self.assertRaises(MotorError) as e:o.llamar('POST','interactions',{})
            self.assertFalse(e.exception.intermitente)
        with patch.dict('os.environ',{'GEMINI_API_KEY':''}), self.assertRaises(MotorError):o.llamar('POST','interactions',{})
if __name__=='__main__':unittest.main()


class EscenaHabladaTests(unittest.TestCase):
    """29-nov-2026 · Dirección: el video trae su voz integrada, con los labios en sincronía (Omni)."""
    def setUp(self):
        self.rows=[dict(etapa='escena',motor='wan_hf',encendido=1,costo=0,tope_dia=2,orden=1)]
        self.t={'id':'x:escena:1:abcdef12','pieza':'x','item':'1','evidencia':{'voz':'integrada','dice':'Hola a todos.'}}
        self.r={'omni_flash_tope_dia':'2'}
    def test_solo_omni_sin_esperar_voz_y_reserva_antes_de_gastar(self):
        usados=[]
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), \
             patch('motores.escena_omni.producir_hablada',return_value=('h.mp4',{'segundos_pedidos':6,'volumen_db':-20.0})) as omni, \
             patch('motores.escena_wan_hf.producir') as wan, patch('motores.escena_codigo.producir') as codigo:
            ruta,motor,extra=a.escena(self.t,self.r,self.rows,{},'/tmp',[],usados.append)
        self.assertEqual(('h.mp4','omni_flash',['omni_flash']),(ruta,motor,usados))
        self.assertEqual(('video_hablado','integrada',True),(extra['formato'],extra['voz'],extra['generativa']))
        self.assertEqual(6,extra['segundos_pedidos']); self.assertIn('pago',extra['cuota'])
        omni.assert_called_once(); wan.assert_not_called(); codigo.assert_not_called()
        self.assertEqual('bandas',omni.call_args[0][4],'un trabajo del 29-nov, sin forma anotada, se hace como se planeó')
        con_forma=dict(self.t,evidencia=dict(self.t['evidencia'],cuadro='referencia'))
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), \
             patch('motores.escena_omni.producir_hablada',return_value=('h.mp4',{})) as omni:
            a.escena(con_forma,dict(self.r,escalera_video_cuadro='primer_cuadro'),self.rows,{},'/tmp',[])
        self.assertEqual('referencia',omni.call_args[0][4],'manda la forma con la que se planeó el trabajo, no la regla de hoy')
        self.assertEqual(('referencia','bandas','referencia'),(a.cuadro_hablado({}),a.cuadro_hablado({'escalera_video_cuadro':'BANDAS'}),a.cuadro_hablado({'escalera_video_cuadro':'x'})))
    def test_sin_permiso_o_con_el_tope_gastado_espera_sin_gastar(self):
        usados=[]
        gastado=[dict(etapa='escena',estado='hecho',evidencia={'usos_motores':{'2026-01-01':{'omni_flash':2}}})]
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), patch('motores.escena_omni.producir_hablada') as omni, \
             patch('motores.escena_codigo.producir') as codigo, patch.object(m,'_hoy_prefijo',return_value='2026-01-01'):
            for reglas,cola in (({},[]),({'omni_flash_tope_dia':'2','motores_vetados':'omni_flash'},[]),(self.r,gastado)):
                with self.assertRaises(MotorError) as e:a.escena(self.t,reglas,self.rows,{},'/tmp',cola,usados.append)
                self.assertTrue(e.exception.intermitente)
        self.assertEqual([],usados); omni.assert_not_called(); codigo.assert_not_called()
    def test_una_lamina_que_falla_tres_veces_deja_de_reintentarse_y_la_cuota_siempre_espera(self):
        fallo=lambda:{'motor':'omni_flash','estado':'fallo'}
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), \
             patch('motores.escena_omni.producir_hablada',side_effect=MotorError('toma muda',intermitente=True)):
            with self.assertRaises(MotorError) as e:a.escena(self.t,self.r,self.rows,{},'/tmp',[])
            self.assertTrue(e.exception.intermitente); self.assertEqual('fallo',e.exception.intentos[0]['estado'])
            t=dict(self.t,evidencia=dict(self.t['evidencia'],intentos_motores=[fallo(),fallo()]))
            with self.assertRaises(MotorError) as e:a.escena(t,self.r,self.rows,{},'/tmp',[])
            self.assertFalse(e.exception.intermitente,'a la tercera queda en fallo, a la vista')
        cuota=MotorError('sin saldo',intermitente=True); cuota.esperar=True
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), patch('motores.escena_omni.producir_hablada',side_effect=cuota):
            with self.assertRaises(MotorError) as e:a.escena(t,self.r,self.rows,{},'/tmp',[])
            self.assertTrue(e.exception.intermitente); self.assertEqual('cuota',e.exception.intentos[0]['estado'])
        rechazo=MotorError('omni_flash 400: imagen rechazada')
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), patch('motores.escena_omni.producir_hablada',side_effect=rechazo):
            with self.assertRaises(MotorError) as e:a.escena(self.t,self.r,self.rows,{},'/tmp',[])
            self.assertFalse(e.exception.intermitente,'un rechazo de Google no se reintenta solo')
    def test_una_toma_fija_o_con_el_letrero_copiado_se_repite_y_a_la_tercera_se_acepta_anotada(self):
        from motores import escena_omni as o
        self.assertEqual(['salió como imagen fija con voz encima','copió el letrero de la lámina'],
                         o.pegas({'movimiento_real':False,'texto_en_pantalla':True},'referencia'))
        self.assertEqual([],o.pegas({'movimiento_real':True,'texto_en_pantalla':True},'primer_cuadro'),'ahí el letrero es de la lámina')
        self.assertEqual([],o.pegas({'labios_en_sincronia':False},'referencia'),'los labios se anotan, no se exigen')
        self.assertEqual([],o.pegas(None,'referencia'))
        pega=MotorError('la toma dijo la frase pero salió como imagen fija con voz encima; se repite',intermitente=True); pega.revision=True
        con=lambda n:dict(self.t,evidencia=dict(self.t['evidencia'],intentos_motores=[{'motor':'omni_flash','estado':'revision'}]*n))
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), patch('motores.escena_omni.producir_hablada',side_effect=pega) as omni:
            for n in (0,1):
                with self.assertRaises(MotorError) as e:a.escena(con(n),self.r,self.rows,{},'/tmp',[])
                self.assertTrue(e.exception.intermitente); self.assertEqual('revision',e.exception.intentos[0]['estado'])
                self.assertTrue(omni.call_args[1]['exigente'])
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), \
             patch('motores.escena_omni.producir_hablada',return_value=('h.mp4',{'pegas':['copió el letrero de la lámina']})) as omni:
            ruta,motor,extra=a.escena(con(2),self.r,self.rows,{},'/tmp',[])
        self.assertFalse(omni.call_args[1]['exigente'],'el tercer intento ya no exige')
        self.assertEqual(('h.mp4',['copió el letrero de la lámina']),(ruta,extra['pegas']))
        # una toma por repetir no es un motor que falla: no lo saca de la selección
        cola=[dict(etapa='escena',evidencia={'intentos_motores':[{'motor':'omni_flash','estado':'revision','ts':__import__('time').time()}]*5})]
        with patch('sala_puntajes.leer',return_value={'etapas':{}}):
            self.assertIn('omni_flash',a.candidatos('escena',{'id':'x'},self.r,self.rows,cola)[0])
    def test_sin_saldo_en_google_espera_sin_quemar_intentos_ni_tope(self):
        """29-nov: Google contestó «payment_required» (prepago agotado) y tres láminas quedaron en
        «fallo», con un intento y una toma del tope gastados sin que se produjera nada."""
        import io, urllib.error
        from motores import escena_omni as o
        razon='omni_flash payment_required: Your prepayment credits are depleted.'
        cuerpo=json.dumps({'error':{'code':'payment_required','message':'Your prepayment credits are depleted.'}}).encode()
        http=lambda codigo:urllib.error.HTTPError('u',codigo,'x',{},io.BytesIO(cuerpo))
        with patch.dict('os.environ',{'GEMINI_API_KEY':'k'}):
            for codigo in (402,400,403):                      # lo que clasifica es el nombre del error, no el HTTP
                with patch('urllib.request.urlopen',side_effect=http(codigo)), self.assertRaises(MotorError) as e:o.llamar('POST','interactions',{})
                self.assertTrue(e.exception.intermitente and e.exception.esperar and e.exception.sin_saldo)
                self.assertIn('sin saldo',str(e.exception)); self.assertIn('payment_required',str(e.exception))
            with patch('urllib.request.urlopen',side_effect=http(402)), self.assertRaises(MotorError) as e:o.generar('p',6)
            self.assertTrue(e.exception.sin_consumo,'rechazada al pedirla: no se produjo ni se cobró')
        ocupado=MotorError('omni_flash 429: m',intermitente=True); ocupado.esperar=True
        with patch.object(o,'llamar',side_effect=[{'id':'i','status':'in_progress'},ocupado]), patch('time.sleep'), self.assertRaises(MotorError) as e:o.generar('p',6)
        self.assertFalse(getattr(e.exception,'sin_consumo',False),'la toma ya estaba pedida: ese intento sí cuenta')
        saldo=MotorError(razon,intermitente=True); saldo.esperar=True; saldo.sin_consumo=True
        usados=[]; devueltos=[]
        def reservar(nombre):usados.append(nombre)
        reservar.devolver=devueltos.append
        t=dict(self.t,evidencia=dict(self.t['evidencia'],intentos_motores=[{'motor':'omni_flash','estado':'fallo','razon':razon}]*2))
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), patch('motores.escena_omni.producir_hablada',side_effect=saldo) as omni:
            with self.assertRaises(MotorError) as e:a.escena(t,self.r,self.rows,{},'/tmp',[],reservar)
        self.assertTrue(e.exception.intermitente); self.assertEqual('cuota',e.exception.intentos[0]['estado'])
        self.assertEqual((['omni_flash'],['omni_flash']),(usados,devueltos),'la reserva se devuelve: no se gastó')
        self.assertTrue(omni.call_args[1]['exigente'],'los rechazos por saldo no son intentos de la lámina')
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), \
             patch('motores.escena_omni.producir_hablada',side_effect=MotorError('toma muda',intermitente=True)):
            with self.assertRaises(MotorError):a.escena(self.t,self.r,self.rows,{},'/tmp',[],reservar)
        self.assertEqual(['omni_flash'],devueltos,'una toma que salió mal sí gastó: su reserva se queda')
        self.assertEqual({'usos_motores':{'d':{'omni_flash':0}}},a.sin_reserva({'usos_motores':{'d':{'omni_flash':1}}},'d','omni_flash'))
        self.assertEqual({'voz':'integrada'},a.sin_reserva({'voz':'integrada'},'d','omni_flash'))
    def test_lo_que_quedo_en_fallo_por_saldo_se_reabre_solo_y_ese_intento_no_cuenta(self):
        razon='omni_flash payment_required: Your prepayment credits are depleted.'
        cola=[{'id':'a','estado':'fallo','evidencia':{'voz':'integrada','error':razon,'usos_motores':{'2026-01-01':{'omni_flash':1}},
                    'intentos_motores':[{'motor':'omni_flash','estado':'fallo','razon':razon,'ts':1}]}},
              {'id':'b','estado':'fallo','evidencia':{'error':'omni_flash 400: imagen rechazada',
                    'intentos_motores':[{'motor':'omni_flash','estado':'fallo','razon':'omni_flash 400: imagen rechazada'}]}},
              {'id':'c','estado':'hecho','evidencia':{'error':razon}},
              {'id':'d','estado':'fallo','evidencia':'{"error": "payment_required"}'}]
        filas=a.reabrir_sin_saldo(cola,'2026-01-01')
        self.assertEqual(['a'],[f['id'] for f in filas])
        ev=filas[0]['evidencia']
        self.assertEqual(('pendiente',0,'cuota'),(filas[0]['estado'],ev['usos_motores']['2026-01-01']['omni_flash'],ev['intentos_motores'][0]['estado']))
        self.assertNotIn('error',ev); self.assertEqual(('pendiente','integrada'),(cola[0]['estado'],cola[0]['evidencia']['voz']))
        self.assertEqual('fallo',cola[1]['estado'],'un rechazo de verdad no se reabre')
        self.assertEqual([],a.reabrir_sin_saldo(cola,'2026-01-01'),'no se reabre dos veces')
        with patch('sala_puntajes.leer',return_value={'etapas':{}}), patch.object(m,'_hoy_prefijo',return_value='2026-01-01'):
            self.assertIn('omni_flash',a.candidatos('escena',{'id':'x'},self.r,self.rows,[dict(cola[0],etapa='escena')])[0],
                          'ya no cuenta para el tope del día (el intento es viejo: tampoco pausa el motor)')
    def test_una_evidencia_en_texto_no_es_hablada_ni_tumba(self):
        for ev in ('{"voz": "integrada"}', None, ['voz'], {}):
            self.assertFalse(a.hablada({'id':'x','evidencia':ev}))
        self.assertTrue(a.hablada(self.t))
    def test_frase_segundos_parecido_y_texto_del_pedido(self):
        from motores import escena_omni as o
        self.assertEqual([4,7,8,15],[o.segundos_de_frase(' '.join(['p']*n)) for n in (3,11,14,31)])
        for malo in ('',' '.join(['p']*32)):
            with self.assertRaises(MotorError):o.segundos_de_frase(malo)
        self.assertEqual(1.0,o.parecido('cuantas versiones caben en una sobremesa','¿Cuántas versiones caben en una sobremesa?'))
        self.assertLess(o.parecido('hola mundo','¿Cuántas versiones caben en una sobremesa?'),o.PARECIDO_MINIMO)
        lam={'ve':'Una familia en la mesa.','dice':'Hola a todos.'}; nota={'escalera_video_direccion':'Voz de mujer.'}
        propio={'referencia':('ONLY a reference','No on-screen text','never a still photo with a zoom','Do not reproduce any of that text'),
                'primer_cuadro':('first frame','caption text printed on the image stays'),
                'bandas':('first frame','blurred areas above and below')}
        for modo in o.MODOS:
            texto=o.prompt_hablado(lam,nota,modo)
            for trozo in propio[modo]+('«Hola a todos.»','lips in sync','Mexican Spanish','No music','Una familia en la mesa.','DIRECTOR NOTE: Voz de mujer.'):
                self.assertIn(trozo,texto,modo)
            self.assertNotIn('No dialogue',texto); self.assertNotIn('<FIRST_FRAME>',texto)
        self.assertNotIn('No on-screen text',o.prompt_hablado(lam,{},'primer_cuadro'),'ahí el letrero de la lámina se queda')
        self.assertEqual(o.prompt_hablado(lam,{}),o.prompt_hablado(lam,{},o.MODO_DEFECTO))
        self.assertEqual(('referencia','bandas','referencia'),(o.modo_de({}),o.modo_de({'escalera_video_cuadro':' Bandas '}),o.modo_de({'escalera_video_cuadro':'otra'})))
        sin_tarea=o.peticion(None,'p',6,'m',[b'j'],tarea=False)
        self.assertNotIn('generation_config',sin_tarea); self.assertEqual(['image','text'],[x['type'] for x in sin_tarea['input']])
        self.assertEqual('reference_to_video',o.peticion(None,'p',6,'m',[b'j'])['generation_config']['video_config']['task'])
    def test_cuadro_vertical_lleva_la_lamina_entera(self):
        import io
        from PIL import Image
        from motores import escena_omni as o
        with tempfile.TemporaryDirectory() as tmp:
            origen=Path(tmp)/'l.png'; im=Image.new('RGB',(720,900),(10,200,30))
            for x in range(720):
                for y in (0,1,2,3,896,897,898,899): im.putpixel((x,y),(255,0,0))
            im.save(origen)
            cuadro=Image.open(io.BytesIO(o.cuadro_vertical(origen)))
        self.assertEqual((720,1280),cuadro.size)
        for y in (191,1088):
            r,g,b=cuadro.getpixel((360,y)); self.assertTrue(r>180 and g<90,'los bordes de la lámina están enteros, sin recortar')
        r,g,b=cuadro.getpixel((360,640)); self.assertTrue(g>170 and r<60)
    @unittest.skipUnless(__import__('shutil').which('ffmpeg'),'ffmpeg no disponible')
    def test_la_toma_conserva_su_voz_y_una_muda_o_que_no_dice_la_frase_no_pasa(self):
        from motores import escena_omni as o
        def clip(audio):
            with tempfile.TemporaryDirectory() as d:
                ruta=Path(d)/'c.mp4'
                subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc=s=72x128:r=24:d=1','-f','lavfi','-i',audio,
                                '-shortest','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(ruta)],check=True)
                return ruta.read_bytes()
        con_voz=clip('sine=frequency=440:duration=1'); muda=clip('anullsrc=r=48000:cl=stereo:d=1')
        lam={'src':'laminas/b.png','dice':'Hola a todos.','ve':'Una mesa.','nota':''}
        def traer(trabajo,cat,destino):
            from PIL import Image
            Image.new('RGB',(72,90),(9,9,9)).save(destino); return lam
        with tempfile.TemporaryDirectory() as tmp, patch.object(o,'traer_imagen',side_effect=traer), \
             patch.object(o,'ANCHO',72), patch.object(o,'ALTO',128):
            with patch.object(o,'generar',return_value=con_voz) as gen, patch.object(o,'oir',return_value={'transcripcion':'hola a todos','labios_en_sincronia':True,'modelo':'x'}):
                ruta,datos=o.producir_hablada(self.t,{},{},tmp)
            self.assertEqual(4,gen.call_args[0][1]); self.assertIn('«Hola a todos.»',gen.call_args[0][0])
            flujos=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=codec_type,width,height','-of','json',str(ruta)]))['streams']
            self.assertEqual({'video','audio'},{f['codec_type'] for f in flujos})
            self.assertEqual((72,128),next((f['width'],f['height']) for f in flujos if f['codec_type']=='video'))
            self.assertEqual((4,1.0,True,0.28),(datos['segundos_pedidos'],datos['oido']['parecido'],datos['oido']['labios_en_sincronia'],datos['costo_usd_aprox']))
            with patch.object(o,'generar',return_value=con_voz), patch.object(o,'oir',return_value=None):
                self.assertNotIn('oido',o.producir_hablada(self.t,{},{},tmp)[1],'sin oído la toma sigue su camino')
            # cada forma manda la lámina de otra manera, y la REGLA escalera_video_cuadro elige
            from PIL import Image
            import io
            for modo,reglas in (('referencia',{}),('primer_cuadro',{'escalera_video_cuadro':'primer_cuadro'}),('bandas',{'escalera_video_cuadro':'bandas'})):
                with patch.object(o,'generar',return_value=con_voz) as gen, patch.object(o,'oir',return_value=None):
                    datos=o.producir_hablada(self.t,reglas,{},tmp)[1]
                self.assertEqual(modo,datos['cuadro'])
                args,kw=gen.call_args
                if modo=='referencia':
                    self.assertEqual((3,False),(len(args),kw['tarea']),'sin primer cuadro: la lámina va de referencia y en lenguaje natural')
                    self.assertEqual((72,90),Image.open(io.BytesIO(kw['referencias'][0])).size)
                elif modo=='primer_cuadro':
                    self.assertEqual(False,kw['tarea']); self.assertEqual((72,90),Image.open(io.BytesIO(args[3])).size,'la lámina tal cual')
                else:
                    self.assertNotIn('tarea',kw); self.assertEqual((720,1280),Image.open(io.BytesIO(args[3])).size)
            with patch.object(o,'generar',return_value=con_voz) as gen, patch.object(o,'oir',return_value=None):
                self.assertEqual('bandas',o.producir_hablada(self.t,{},{},tmp,'bandas')[1]['cuadro'],'el modo pedido manda sobre la regla')
            with patch.object(o,'generar',return_value=muda), patch.object(o,'oir') as oido:
                with self.assertRaises(MotorError) as e:o.producir_hablada(self.t,{},{},tmp)
                self.assertIn('muda',str(e.exception)); oido.assert_not_called()
            with patch.object(o,'generar',return_value=con_voz), patch.object(o,'oir',return_value={'transcripcion':'otra cosa distinta'}):
                with self.assertRaises(MotorError) as e:o.producir_hablada(self.t,{},{},tmp)
                self.assertIn('no dijo la frase',str(e.exception))
            fija={'transcripcion':'hola a todos','movimiento_real':False,'texto_en_pantalla':True}
            with patch.object(o,'generar',return_value=con_voz), patch.object(o,'oir',return_value=fija):
                self.assertEqual(['salió como imagen fija con voz encima','copió el letrero de la lámina'],
                                 o.producir_hablada(self.t,{},{},tmp)[1]['pegas'],'sin exigir, pasa con sus pegas anotadas')
                with self.assertRaises(MotorError) as e:o.producir_hablada(self.t,{},{},tmp,exigente=True)
                self.assertTrue(e.exception.revision and e.exception.intermitente); self.assertIn('se repite',str(e.exception))


class PruebaHabladaTests(unittest.TestCase):
    """La prueba a mano: mismas funciones que producción, sin tocar la COLA, con el permiso de gasto."""
    def setUp(self):
        import prueba_hablada as p
        self.p=p
        self.fila={'id':'x:escena:1:abcdef12','pieza':'x','etapa':'escena','item':'1',
                   'evidencia':json.dumps({'voz':'integrada','dice':'Hola a todos.','ve':'Una mesa.','src':'laminas/b.png'})}
    def correr(self,args,reglas,producir=None):
        def get(recurso,**kw):
            return {'reglas':reglas} if recurso=='reglas' else {'cola':[self.fila,'rota']}
        avisos=[]
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.p.sala,'get',side_effect=get), \
             patch.object(self.p.sala,'avisar',side_effect=avisos.append), patch.object(self.p.sala,'enmascarar_en_actions'), \
             patch.object(self.p.sala,'post') as post, patch.object(self.p.catalogo,'cargar',return_value={}), \
             patch.object(self.p.escena_omni,'producir_hablada',side_effect=producir) as prod:
            self.tmp=Path(tmp)
            codigo=self.p.main(args+['--salida',tmp])
            post.assert_not_called()
            return codigo,avisos,prod
    def test_formas_validas_sin_repetir_y_a_lo_mas_tres(self):
        self.assertEqual(['referencia','bandas'],self.p.formas('referencia, BANDAS ,otra,referencia'))
        self.assertEqual(3,len(self.p.formas('bandas,primer_cuadro,referencia,bandas')))
        self.assertEqual([],self.p.formas('nada'))
    def test_simular_no_gasta_y_ensena_lo_que_pediria(self):
        codigo,avisos,prod=self.correr(['x:escena:1:abcdef12','--formas','referencia,primer_cuadro','--simular'],{})
        self.assertEqual(0,codigo); prod.assert_not_called()
        self.assertTrue(any('ONLY a reference' in a for a in avisos) and any('first frame' in a for a in avisos))
    def test_sin_permiso_de_gasto_no_prueba_y_un_id_que_no_existe_tampoco(self):
        codigo,avisos,prod=self.correr(['x:escena:1:abcdef12'],{'omni_flash_tope_dia':'0'})
        self.assertEqual(5,codigo); prod.assert_not_called()
        codigo,avisos,prod=self.correr(['x:escena:9:nada'],{'omni_flash_tope_dia':'3'})
        self.assertEqual(2,codigo); prod.assert_not_called()
        codigo,avisos,prod=self.correr(['x:escena:1:abcdef12','--formas','ninguna'],{'omni_flash_tope_dia':'3'})
        self.assertEqual(2,codigo); prod.assert_not_called()
    def test_un_texto_vetado_no_se_prueba(self):
        self.fila['evidencia']=json.dumps({'dice':'Visítanos en Hermosillo','src':'laminas/b.png'})
        codigo,avisos,prod=self.correr(['x:escena:1:abcdef12'],{'omni_flash_tope_dia':'3','contenido_ubicaciones_vetadas':'Hermosillo'})
        self.assertEqual(4,codigo); prod.assert_not_called()
    def test_cada_forma_deja_su_video_y_la_que_no_pasa_tambien_se_guarda(self):
        def producir(trabajo,reglas,cat,salida,modo):
            ruta=Path(salida)/'x-L1-hablada.mp4'; ruta.parent.mkdir(parents=True,exist_ok=True); ruta.write_bytes(modo.encode())
            if modo=='primer_cuadro': raise MotorError('omni_flash no dijo la frase aprobada',intermitente=True)
            return ruta,{'cuadro':modo}
        codigo,avisos,prod=self.correr(['x:escena:1:abcdef12','--formas','referencia,primer_cuadro'],{'omni_flash_tope_dia':'3'},producir)
        self.assertEqual(0,codigo); self.assertEqual(2,prod.call_count)
        self.assertEqual(['referencia','primer_cuadro'],[c[0][4] for c in prod.call_args_list])
        self.assertEqual({'voz':'integrada','dice':'Hola a todos.','ve':'Una mesa.','src':'laminas/b.png'},prod.call_args_list[0][0][0]['evidencia'])
        self.assertTrue(any(a.startswith('✓ x-L1-referencia.mp4') for a in avisos) and any(a.startswith('✗ primer_cuadro') for a in avisos))
        self.assertTrue(any('1 de 2' in a for a in avisos))
