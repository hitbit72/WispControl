from django.db import models

# Claves de TipoEquipo que se consideran AP (muestran sus estaciones asociadas)
dispositivos_ap = ['ap', 'nodo', 'ptp_main', 'ptp_station']
# Claves de TipoEquipo que se considera una Antena, tanto AP como estacion
dispositivos_antenas = ['ap', 'nodo', 'ptp_main', 'ptp_station', 'antena_cliente', 'st']
# Claves de TipoEquipo que se consideran AP para evaluar alertas
reglas_ap = ['ap', 'nodo', 'ptp_main', 'olt']



class Marca(models.Model):
    """ 
    Marcas y modelos para los dispositivos.
    Los OID selecioanan la marca tambien aqui
    """
    nombre = models.CharField(max_length=255)
    modelo = models.CharField(max_length=255, null=True, blank=True,
                              help_text='Modelo / Descripción de la Marca',)

    class Meta:
        verbose_name = 'Marca'
        verbose_name_plural = 'Marcas'
        ordering = ['nombre',]

    def __str__(self):
        return f'{self.nombre} {self.modelo}'


class TipoEquipo(models.Model):
    """ Tipos de dispositivos/equipos 
        Es obligatorio registrar los tipos dispositivos_ap y reglas_ap
    """
    nombre = models.CharField(max_length=100, unique=True, null=False,blank=False)
    clave = models.CharField(max_length=100, unique=True, null=False, blank=False, 
                             help_text='Clave identificativa (sin espacios ni caracteres especiales)',)

    class Meta:
        verbose_name = 'Tipo de equipo'
        verbose_name_plural = 'Tipos de equipos'
        ordering = ['nombre',]

    def __str__(self):
        return f'{self.nombre}'



class Dispositivo(models.Model):
    """
    Cualquier equipo de la red: nodo, router, switch, AP, OLT, ONU o antena de cliente.

    Se pueden crear OID específicos en 'atributos_extra'
    """

    class Estado(models.TextChoices):
        ACTIVO = 'activo', 'Activo'
        INACTIVO = 'inactivo', 'Inactivo'
        MANTENIMIENTO = 'mantenimiento', 'En mantenimiento',
        INSTALACION = 'instalacion', 'En instalación',
        RETIRADO = 'retirado', 'Retirado'
        DISCOVER = 'discover', 'Descubierto'
        BAJA = 'baja', 'Baja'

    # Permite identificar dispositivos principales o estaciones de clientes
    class Rol(models.TextChoices):
        MAIN = 'main', 'Principal'
        STATION = 'station', 'Estación'
        MKT = 'mkt', 'Mikrotik'

    # Modo de trabajo del dispositivo
    class Modo(models.TextChoices):
        ROUTER = 'router', 'Ruter'
        BRIDGE = 'bridge', 'Puente'
        PTP = 'ptp', 'Punto a Punto'
        SOHO = 'soho', 'Soho Ruter'

    # Modo en que extraremos las metricas de los dispositivos
    class Modulo_Scan(models.TextChoices):
        SNMP = 'snmp', 'Conexión SNMP'
        TPL1 = 'tpl1', 'TL-SG108E'
        OLT1 = 'uolt1', 'Ubiquiti OLT 4P'
        ONU1 = 'onu1', 'Ubiquiti ONU'
        SSH1 = 'ssh1', 'Conexión SSH'

    # nombre o SSID es unico
    nombre = models.CharField(max_length=100, null=False, blank=False, help_text='Nombre identificativo del eqipo',)
    # nombre host unico
    nombre_host = models.CharField(unique=True, max_length=100, null=False, blank=False, verbose_name='Nombre Host')
    marca = models.ForeignKey(Marca, null=False, blank=False, on_delete=models.PROTECT, 
                              verbose_name='Merca y modelo', related_name='dispositivos')
    tipo = models.ForeignKey(TipoEquipo, null=False, blank=False, on_delete=models.PROTECT, 
                             verbose_name='Tipo de equipo', related_name='dispositivos')
    rol = models.CharField(max_length=20, choices=Rol.choices, default=Rol.STATION, verbose_name='Modo trabajo')
    modo_red = models.CharField(max_length=20, choices=Modo.choices, default=Modo.ROUTER, verbose_name='Modo de red')

    sector = models.ForeignKey('sector.Sector', on_delete=models.SET_NULL, null=True, blank=True, 
                               related_name='dispositivos')
    cliente = models.ForeignKey('clientes.Cliente', on_delete=models.SET_NULL, null=True, blank=True, 
                                related_name='dispositivos',)
    onu_ref = models.CharField(max_length=100, unique=True, null=True, blank=True, verbose_name='Numero de Serie ONU', 
                               help_text='Identificador del equipo ONU',)

    frequency = models.FloatField(null=True, blank=True, verbose_name='Frecuencia (MHz)')
    center_frequency = models.FloatField(null=True, blank=True, verbose_name='Centro Frecuencia (MHz)')
    ip_gestion = models.GenericIPAddressField(unique=True, null=True, blank=True, verbose_name='IP de gestión')
    ip_publica = models.GenericIPAddressField(null=True, blank=True, verbose_name='IP pública')
    mac_address = models.CharField(max_length=17, blank=True, verbose_name='Dirección MAC')
    firmware_version = models.CharField(max_length=50, blank=True)
    snmp_community = models.CharField(max_length=100, default='public', blank=True, null=True, verbose_name='Comunidad SNMP', help_text='Solo aplica a dispositivos que soporten SNMP. Ej. "public"')
    password = models.CharField(max_length=100, blank=True, null=True, verbose_name='Contraseña')

    escanear = models.BooleanField(default=False, null=True, blank=True, verbose_name='Escanear SNMP')
    escanear_ap = models.BooleanField(default=False, null=True, blank=True, verbose_name='Escanear SNMP por AP')
    alarma = models.BooleanField(default=False, null=True, blank=True, verbose_name='Alarma SNMP')
    alarma_puerto = models.BooleanField(default=False, null=True, blank=True, verbose_name='Alarma puertos SNMP')
    ping = models.BooleanField(default=True, null=True, blank=True, verbose_name='Escanear PING')
    alarma_ping = models.BooleanField(default=True, null=True, blank=True, verbose_name='Alarma PING')
    modo_metrica = models.CharField(max_length=40, choices=Modulo_Scan.choices, default=Modulo_Scan.SNMP, verbose_name='Conexión para métricas')
    
    latitud = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    longitud = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    direccion = models.CharField(max_length=255, null=True, blank=True)
    zona_cobertura = models.CharField(max_length=250, null=True, blank=True, verbose_name='Zona cobertura')
    log_file = models.CharField(max_length=250, null=True, blank=True, verbose_name='Archivo log', help_text='Ruta al archivo de log del dispositivo, si aplica.')

    estado = models.CharField(max_length=40, choices=Estado.choices, default=Estado.ACTIVO)
    fecha_instalacion = models.DateField(null=True, blank=True)


    atributos_extra = models.JSONField(
        default=dict, blank=True, null=True,
        verbose_name='Atributos adicionales',
        help_text='OIDs específicos del dispositivo que no aplica a la marca/modelo.',
    )
    notas = models.TextField(blank=True)

    class Meta:
        verbose_name = 'Dispositivo'
        verbose_name_plural = 'Dispositivos'
        ordering = ['nombre']

    def __str__(self):
        return f'{self.nombre} · {self.ip_gestion} ({self.get_rol_display()} · {self.tipo.nombre})'



class Interfaz(models.Model):
    """Interfaz de red de un dispositivo (puerto físico, radio, VLAN, etc.)."""

    class Tipo(models.TextChoices):
        ETHERNET = 'ethernet', 'Ethernet'
        WIRELESS = 'wireless', 'Inalámbrica'
        PPPOE = 'pppoe', 'PPPoE'
        VLAN = 'vlan', 'VLAN'
        OPTICO = 'opt', 'OPTICO'
        OTRO = 'otro', 'Otro'
        TRONCAL = 'trunk', 'Troncal'

    class Estado(models.TextChoices):
        ARRIBA = 'up', 'Conectado'
        ABAJO = 'down', 'Off line'
        DESCONOCIDO = 'desconocido', 'Desconocido'

    dispositivo = models.ForeignKey(Dispositivo, on_delete=models.CASCADE, related_name='interfaces')
    nombre = models.CharField(max_length=100, help_text="Ej. 'eth1', 'wlan0', 'eth1.100'")
    nombre2 = models.CharField(max_length=200, null=True, blank=True, help_text="Nombre alternativo")
    descripcion = models.CharField(max_length=200, null=True, blank=True)
    tipo = models.CharField(max_length=20, choices=Tipo.choices, default=Tipo.ETHERNET)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.DESCONOCIDO)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    mac_address = models.CharField(max_length=17, blank=True)
    velocidad_mbps = models.PositiveIntegerField(null=True, blank=True)
    mostrar = models.BooleanField(default=True, verbose_name='Guardar métrica')
    alarma_cambio = models.BooleanField(default=False, verbose_name='Alarma')

    class Meta:
        verbose_name = 'Interfaz'
        verbose_name_plural = 'Interfaces'
        unique_together = ('dispositivo', 'nombre')
        ordering = ['id',]

    def __str__(self):
        return f'{self.dispositivo.nombre} · {self.nombre}'



class Enlace(models.Model):
    """
    Conexión lógica entre dos dispositivos (backbone, acceso o radioenlace).
    Sirve como base para, más adelante, dibujar el mapa de topología de red.
    """

    class Tipo(models.TextChoices):
        BACKBONE = 'backbone', 'Backbone'
        ACCESO = 'acceso', 'Acceso'
        RADIOENLACE = 'radioenlace', 'Radioenlace',
        TORNCAL = 'torncal', 'Torncal'

    dispositivo_origen = models.ForeignKey(
        Dispositivo, on_delete=models.CASCADE, related_name='enlaces_origen',
    )
    dispositivo_destino = models.ForeignKey(
        Dispositivo, on_delete=models.CASCADE, related_name='enlaces_destino',
    )
    interfaz_origen = models.ForeignKey(
        Interfaz, on_delete=models.SET_NULL, null=True, blank=True, related_name='enlaces_como_origen',
    )
    interfaz_destino = models.ForeignKey(
        Interfaz, on_delete=models.SET_NULL, null=True, blank=True, related_name='enlaces_como_destino',
    )
    tipo = models.CharField(max_length=20, choices=Tipo.choices, default=Tipo.ACCESO)
    ancho_banda_mbps = models.PositiveIntegerField(null=True, blank=True)
    distancia_km = models.DecimalField(max_digits=6, decimal_places=3, null=True, blank=True)
    frecuencia_ghz = models.DecimalField(
        max_digits=6, decimal_places=3, null=True, blank=True,
        help_text='Solo aplica a radioenlaces.',
    )
    notas = models.TextField(blank=True)

    class Meta:
        verbose_name = 'Enlace'
        verbose_name_plural = 'Enlaces'

    def __str__(self):
        return f'{self.dispositivo_origen.nombre} → {self.dispositivo_destino.nombre}'
