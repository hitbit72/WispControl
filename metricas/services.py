"""
Servicio del módulo metricas: guarda la métrica capturada, sincroniza las
alarmas con las reglas detectadas y actualiza el estado del dispositivo.
"""

from django.conf import settings
from django.utils import timezone
from django.db.models import Q

from eventos.models import Evento
from eventos.services import registrar_evento

from dispositivos.models import Dispositivo, Interfaz, dispositivos_ap

from .models import Alarma, DeviceMetrics, DeviceMetricHistory, InterfaceMetricHistory
from .reglas import REGLA_NIVEL, evaluar
from telegram.services import enviar_alerta_telegram

MODULO = 'metricas'


def guardar_metrica(dispositivo,  guardar_historico=True, **datos):
    """ Crea la fila DeviceMetrics.
        Se actualiza siempre el mismo registro, ya que se refiere siempre al
        mismo dispositivo y no necesitamos datos a lo largo del tiempo.
        Usamos timescan solo para saber cuando se actualizó.

        DeviceMetricHistory: Actualiza el histórico de métricas.
    """

    metricas = DeviceMetrics.objects.update_or_create(
        device=dispositivo,
        defaults=datos
    )[0]

    historico = None
    if guardar_historico:
        # Lista de campos relevantes para el histórico, para evitar guardar metricas vacias
        campos_historico = [
            'cpu', 'ram', 'temperature', 'ccq', 'power', 
            'signal', 'noise', 'tx', 'rx'
        ]
        # Comprobamos si al menos una métrica viene en 'datos' con un valor distinto de None
        tiene_datos = any(datos.get(campo) is not None for campo in campos_historico)

        if tiene_datos:
            # Guardamos el hístórico general
            historico = DeviceMetricHistory.objects.create(
                device = dispositivo,
                timestamp = timezone.now(),
                cpu = datos.get('cpu', 0),
                ram = datos.get('ram', 0),
                temperature = datos.get('temperature', 0),
                ccq = datos.get('ccq', 0),
                power = datos.get('power', 0),
                signal = datos.get('signal', 0),
                noise = datos.get('noise',0 ),
                tx_capacity  = datos.get('tx', 0),
                rx_capacity = datos.get('rx', 0),
            )

    return metricas, historico




def guardar_puertos(dispositivo, guardar_historico=True, **datos):
    """
    Guarda o actualiza las interfaces/puertos recibidos en el diccionario de métricas.
    :param dispositivo: Instancia del modelo Dispositivo (o su objeto/ID)
    :param datos: Diccionario con los datos recopilados por SNMP
    """
    # Extraer la lista de puertos del diccionario (si no existe, usa lista vacía)
    puertos = datos.get("puertos", [])

    for puerto in puertos:
        # update_or_create busca por los kwargs principales (dispositivo + nombre)
        # y actualiza o establece los campos definidos en defaults.

        # Tipo por defecto
        puerto['tipo'] = Interfaz.Tipo.ETHERNET
        puerto['descripcion'] = ''

        # Tipo de interface según su nombre (802.1Q=trunk VLAN)
        if any(exclude.lower() in puerto['nombre'].lower() for exclude in ('ath', 'wifi', 'wlan')):
            puerto['tipo'] = Interfaz.Tipo.WIRELESS
        elif any(exclude.lower() in puerto['nombre'].lower() for exclude in ('ppp',)):
            puerto['tipo'] =  Interfaz.Tipo.PPPOE
        elif any(exclude.lower() in puerto['nombre'].lower() for exclude in ('pon', 'sfp')):
            puerto['tipo'] = Interfaz.Tipo.OPTICO


        # Buscamos el interface
        interfaz = Interfaz.objects.filter(
            dispositivo=dispositivo,
            nombre=puerto["nombre"]
            ).first()

        # Registramos el puero si no existe
        if not interfaz:
            if puerto["nombre"] == 'eth0':
                puerto["descripcion"]='LAN'

            interfaz = Interfaz.objects.create(
                dispositivo=dispositivo,
                nombre=puerto["nombre"],
                estado=puerto.get("estado", "down"),
                velocidad_mbps=puerto.get("speed", 0),
                tipo=puerto["tipo"],
                ip_address=puerto.get("ip_address", ''),
                mac_address=puerto.get("mac_address", ''),
                descripcion=puerto["descripcion"]
            )

        if interfaz:
            # Actualizamos el estado del puerto si es necesario
            velocidad = puerto.get("speed", 0)
            if interfaz.estado != puerto["estado"] or interfaz.velocidad_mbps != velocidad:
                interfaz.estado = puerto["estado"]
                interfaz.velocidad_mbps = velocidad
                interfaz.save(update_fields=['estado', 'velocidad_mbps'])

            if guardar_historico:
                # guardamos las metrcias históricas solo de dispositivos MAIN y MKT, 
                if dispositivo.rol != Dispositivo.Rol.STATION:
                    if interfaz.mostrar and puerto["estado"] == 'up':
                        InterfaceMetricHistory.objects.create(
                            interfaz = interfaz,
                            timestamp = timezone.now(),
                            rx = puerto.get("rx_counter", 0),
                            tx = puerto.get("tx_counter", 0),
                        )

	# Puertos especiales de la OLT ubiquiti, solo si es una consulta SNMP
    if datos.get("puertos_pon"):
        puertos = datos.get("puertos", [])
        for puerto in puertos:
            # update_or_create busca por los kwargs principales (dispositivo + nombre)
            # y actualiza o establece los campos definidos en defaults.

            # Buscamos el interface
            interfaz = Interfaz.objects.filter(
                dispositivo=dispositivo,
                nombre=puerto["nombre"]
                ).first()

            if not interfaz:
                # Registramos el puero si no existe
                interfaz = Interfaz.objects.create(
                    dispositivo=dispositivo,
                    nombre=puerto["nombre"],
                    estado=puerto["estado"],
                    velocidad_mbps=puerto["speed"]
                )

            if interfaz:
                # Actualizamos el estado del puerto si es necesario
                if interfaz.estado != puerto["estado"]:
                    interfaz.estado = puerto["estado"]
                    interfaz.save(update_fields=['estado'])


def guarda_staciones_wifi(dispositivo, guardar_historico=True, **datos):
    """ 
    Guarda los datos básicos de los dispositivos 'Antena de cliente'.
    Pone en activo la estación
    Registra el puerto Wifi-AP para metricas historicas, enlace de la estación con su AP
    """
    # Extraer la lista de estaciones del diccionario (si no existe, usa lista vacía)
    estaciones = datos.get("estaciones", [])
    ssid = datos.get('ssid')
    frequency = datos.get('frequency')

    ultima_ip = None
    ultimo_host = None

    for estacion in estaciones:
        # buscamos la IP de la estación
        ip = estacion.get('ip')
        host = estacion.get('host')
        if not ip:
            continue

        # Evitar duplicados en estaciones
        if ultima_ip == ip:
            ultima_ip = None
            continue

        # Evitar duplicados en estaciones
        if ultimo_host == host:
            ultimo_host = None
            continue

        ultima_ip = ip
        ultimo_host = host

        # Obtenemos la INSTANCIA única del dispositivo por su IP
        #estacion_dev = Dispositivo.objects.filter(ip_gestion=ip).first()

        # Busca el dispositivo si coincide la IP de gestión O la IP pública
        estacion_dev = Dispositivo.objects.filter(
            Q(ip_gestion=ip) | Q(ip_publica=ip)
        ).first()

        if not estacion_dev and host:
            # Si no la encontramos, puede ser que la IP que recibimos es la pública y no la tenemos registrada.
            # Buscar la estación por su host
            estacion_dev = Dispositivo.objects.filter(nombre_host=host).first()

            if estacion_dev:
                # Si la encontramos, actualizamos su ip pública, si procede
                if ip and ip != '0.0.0.0':
                    estacion_dev.ip_publica = ip
                    estacion_dev.save(update_fields=['ip_publica'])  # update_fields optimiza la consulta SQL


       
        if estacion_dev:

            # Actualización de datos estáticos (no métrica). Se tiene que usar las keys del modelo y de OID
            uData = {
                'ccq': estacion.get('ccq'),
                'noise': estacion.get('noise'),
                'signal': estacion.get('signal'),
                'rx': estacion.get('rx_rate'),
                'tx': estacion.get('tx_rate'),
                'distancia': estacion.get('distancia'),
                'uptime': estacion.get('uptime'),
                'ssid': ssid,
                'frequency': frequency,
                'timescan': timezone.now(),
            }
            # Guardamos la metrica estática
            st, created = DeviceMetrics.objects.update_or_create(
                device=estacion_dev,
                defaults=uData,
            )


            # ------- Si no se puede escanear la estacion directamente, usamos las métricas
            #         proporcionadas por sl AP
            #    Se debe actualiar datos generales a partir del AP
            if estacion_dev.escanear_ap:

                if guardar_historico:
                    #    Lista de campos relevantes para el histórico, para evitar guardar metricas vacias
                    campos_historico = ['ccq', 'signal', 'noise', 'tx_rate', 'rx_rate']
                    #    Comprobamos si al menos una métrica viene en 'estacion' con un valor distinto de None
                    tiene_datos = any(estacion.get(campo) is not None for campo in campos_historico)

                    if tiene_datos:
                        #    Guardamos el hístórico general
                        DeviceMetricHistory.objects.create(
                            device = estacion_dev,
                            timestamp = timezone.now(),
                            cpu = 0,
                            ram = 0,
                            temperature = 0,
                            ccq = estacion.get('ccq', 0),
                            power = 0,
                            signal = estacion.get('signal', 0),
                            noise = estacion.get('noise',0 ),
                            tx_capacity  = estacion.get('tx_rate', 0),
                            rx_capacity = estacion.get('rx_rate', 0),
                        )

            # -------- METRICA PUERTOS DE LA ESTACIÓN PROPORCIONADA POR EL AP
            # Guardamos esta métrica porque se proporciona con Counter64, más fiable
            
            # ----- SI NO ES MAIN saltamos.
            #  MAIN es el dispositivo que proporciona los datos. Las estaciones no pasan de aqui
            if dispositivo.rol != Dispositivo.Rol.MAIN:
                continue

            # Puerto enlace AP
            interfaz = Interfaz.objects.filter(
                dispositivo=estacion_dev,
                nombre='Wifi-AP'
                ).first()

            if not interfaz:
                # Creamos la interfaz Enlace-ap de las estacion
                interfaz = Interfaz.objects.create(
                    dispositivo=estacion_dev,
                    nombre='Wifi-AP',
                    tipo=Interfaz.Tipo.WIRELESS,
                    estado=Interfaz.Estado.ARRIBA,
                    descripcion='Enlace con AP',
                )

            if guardar_historico:
                if interfaz:
                    # guardamos las metrcias históricas
                    InterfaceMetricHistory.objects.create(
                        interfaz = interfaz,
                        timestamp = timezone.now(),
                        rx = estacion.get('rx_counter', 0),
                        tx = estacion.get('tx_counter', 0),
                    )


        # Si el dispositivo no existe, se puede crear cómo Discover. (Queda pendiente)



def guarda_estaciones_onu(dispositivo, guardar_historico=True, **datos):
    """ 
        Guarda los datos básicos de los dispositivos 'onu' de ubiquiti.
        Estos dispositivos no tiene servicio SNMP, los extraemos de la OLT.
    """

    # Extraer la lista de estaciones (si no existe, usa lista vacía)
    onus = datos.get("onus", [])

    for onu in onus:
        # buscamos el serial de al ONU, ya que no disponemos de la IP
        serial = onu.get('serial')
        if not serial:
            continue

        # Se tiene que relacionar las keys de OID con el modelo.
        uData = {
            'cpu': onu.get('cpu', 0),
            'ram': onu.get('ram', 0),
            'temperature': onu.get('temperature', 0),
            'signal': onu.get('signal', 0),
            'power': onu.get('power', 0),
            'ssid': onu.get('ssid',''),
            'puerto_pon': onu.get("puerto_pon", 0),
            'distancia': onu.get('distancia', 0),
            'uptime': onu.get('uptime', 0),
            'version': onu.get('version', ''),
            'puertos': onu.get("puertos", []),
            'timescan': timezone.now()
        }

        # Guarda las metricas en cada estacion ONU, los dispotivos Ubiquiti no tienen SNMP
        # Obtenemos la INSTANCIA única del dispositivo por su serial, ya que la OLT no da las IPs
        estacion_dev = Dispositivo.objects.filter(onu_ref=serial).first()

        if estacion_dev:
            st, created = DeviceMetrics.objects.update_or_create(
                device=estacion_dev,
                defaults=uData,
            )

            if guardar_historico:
                # Guardamos la metricas históricas
                DeviceMetricHistory.objects.create(
                    device = estacion_dev,
                    timestamp = timezone.now(),
                    cpu = uData['cpu'],
                    ram = uData['ram'],
                    temperature = uData['temperature'],
                    power = uData['power'],
                    signal = uData['signal'],
                    noise = 0,
                )

            # -------- METRICA PUERTOS DE LA ONU PROPORCIONADA POR POR LA OLT
            # -------- SI NO ES MAIN saltamos.
            #  MAIN es el dispositivo OLT.
            #  Las ONT no pasan de aqui
            if dispositivo.rol != Dispositivo.Rol.MAIN:
                continue

            # IP capturado
            _IP = onu.get("ip", "")

            # Actualizamos la IP de gestión de la ONU si es necesario
            if _IP != "" and estacion_dev.ip_gestion != _IP:
                estacion_dev.ip_gestion = _IP
                estacion_dev.ip_publica = _IP
                estacion_dev.save(update_fields=['ip_gestion', 'ip_publica'])
                print(f'IP ONU actualizada {estacion_dev.nombre}: {_IP}')


            # Puerto optico que conecta la ONU con la OLT
            interfaz = Interfaz.objects.filter(
                dispositivo=estacion_dev,
                nombre='PON1'
                ).first()

            if not interfaz:
                # Creamos la interfaz Enlace-olt de la ont, Puerto WAN
                interfaz = Interfaz.objects.create(
                    dispositivo=estacion_dev,
                    nombre='PON1',
                    tipo=Interfaz.Tipo.OPTICO,
                    estado=Interfaz.Estado.ARRIBA,
                    ip_address=_IP,
                    mac_address=onu.get("mac", ""),
                    descripcion='Enlace con OLT',
                )

            # Actualizar  IP si es necesario
            if _IP != "" and interfaz.ip_address != _IP:
                interfaz.ip_address = _IP
                interfaz.save(update_fields=['ip_address'])
                print(f'IP PON1 actualizada {estacion_dev.nombre}: {_IP}')

            if guardar_historico:
                if interfaz:
                    # guardamos las metrcias históricas
                    InterfaceMetricHistory.objects.create(
                        interfaz = interfaz,
                        timestamp = timezone.now(),
                        rx = onu.get('rx_counter', 0),
                        tx = onu.get('tx_counter', 0),
                    )

            try:
                # Gauardar o actualizar puertos LAN
                puertos = onu.get("puertos", [])
                for puerto in puertos:
                    nombre = puerto.get("nombre", None)
                    if nombre:
                        interfaz, created = Interfaz.objects.update_or_create(
                                    dispositivo=estacion_dev,
                                    nombre=nombre.strip(),
                                    defaults={
                                        "estado": puerto.get("estado", "down"),
                                        "velocidad_mbps": puerto.get("speed", 0),
                                    }
                                )
            except Exception as e:
                print(f'services(guarda_estaciones_onu) * Error al guardar: puerto duplicado {nombre}, {estacion_dev.ip_gestion}\n{e}')





def evaluar_y_aplicar(dispositivo, metrica, metrica_anterior, historico, historico_anterior):
    """Evalúa las reglas sobre la métrica recién creada y aplica alarmas y
    estado. Devuelve dict {nuevas, resueltas} con las alarmas tocadas."""

    resultados =[]

    activas = evaluar(dispositivo, metrica, metrica_anterior, historico, historico_anterior, settings.METRICAS_ALARMAS)
    if dispositivo.alarma:
        resultados = _sincronizar_alarmas(dispositivo, activas)
    return resultados


def _sincronizar_alarmas(dispositivo, detectadas):
    """ Alta de las reglas nuevas, resolución de las que ya no se cumplen. regla='sin_respuesta_snmp' """
    
    activas = Alarma.objects.filter(
        device=dispositivo, 
        tipo=Alarma.Tipo.SNMP,
        estado=Alarma.Estado.ACTIVA
    )

    reglas_activas = dict(activas.values_list('regla', 'pk'))
    detectadas = {a['regla']: a for a in detectadas}
    resultados = {'nuevas': [], 'resueltas': []}

    for regla, pk in reglas_activas.items():
        #print(f'{regla} - {pk}')
        if regla in detectadas:
            #print('regla sigue activa')
            continue
        
        alarma = Alarma.objects.get(pk=pk)
        alarma.estado = Alarma.Estado.RESUELTA
        alarma.resuelta_en = timezone.now()
        alarma.nivel = Alarma.Nivel.NOTICE,
        alarma.save(update_fields=['estado', 'resuelta_en'])
        registrar_evento(
            MODULO,
            f'Alarma resuelta: {alarma.titulo}',
            f'{alarma.texto}',
            nivel=Evento.Nivel.NOTICE,
            id_dispositivo=dispositivo.pk,
        )
        # Enviar Telegram (async)
        enviar_alerta_telegram(dispositivo, alarma, 'resuelta')
        resultados['resueltas'].append(alarma)

    for regla, datos in detectadas.items():
        if regla in reglas_activas:
            continue

        nivel=REGLA_NIVEL.get(regla, Alarma.Nivel.WARNING)
        alarma, creada = Alarma.objects.get_or_create(
            device=dispositivo,
            regla=regla,
            tipo=Alarma.Tipo.SNMP,
            estado=Alarma.Estado.ACTIVA,
            nivel=nivel,
            defaults={'titulo': datos['titulo'], 'texto': datos['texto']},
        )
        if not creada:
            continue
        
        registrar_evento(
            MODULO, alarma.titulo,
            f'{alarma.texto}',
            nivel=nivel,
            id_dispositivo=dispositivo.pk,
        )
        # Enviar Telegram (async)
        enviar_alerta_telegram(dispositivo, alarma, 'nueva')
        resultados['nuevas'].append(alarma)
    return resultados
