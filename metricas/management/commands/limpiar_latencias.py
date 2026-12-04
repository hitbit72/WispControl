"""
    `manage.py limpiar_latencias`:
    borrar registros de DeviceLatencyHistory con más de 120 (default) días de antigüedad,
    calcula la fecha límite con timezone.now() - timedelta(days=120) y
    filtra con timestamp__lt=fecha_limite.

    Para ejecutarse cada minuto, planificar una tarea con el planificador del
    SO o el worker de fondo del proyecto.

    Automatización con cron:
        Puedes programarlo a diario en horas de bajo tráfico de red

        Ejemplo de crontab (a las 3 AM todos los días):
            0 3 * * * cd /ruta/wisp_portal && uv run manage.py limpiar_latencias >> /var/log/wispcontrol/limpiar_latencias.log 2>&1

        Ejemplo de cron (los dias 1 y 15 a las 3 am de cada mes):
            0 3 1,15 * * cd /ruta/wisp_portal && uv run manage.py limpiar_latencias >> /var/log/wispcontrol/limpiar_latencias.log 2>&1
       
Uso manual:

    Ejecución con valores por defecto (120 días, lotes de 5000):
        uv run manage.py limpiar_latencias
        python manage.py limpiar_latencias

    Personalizar retención y tamaño de lote:
        uv run manage.py limpiar_latencias --dias 90 --lote 2000
        python manage.py limpiar_latencias --dias 90 --lote 2000

    Probar antes de borrar (--dry-run):
        uv run manage.py limpiar_latencias --dias 120 --lote 5000 --dry-run
        python manage.py limpiar_latencias --dias 120 --dry-run

"""


from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from metricas.models import DeviceLatencyHistory


class Command(BaseCommand):
    help = (
        'Elimina registros antiguos de DeviceLatencyHistory según los días de'
        ' retención. (default 120)'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dias',
            type=int,
            default=120,
            help='Antigüedad mínima en días para eliminar registros (por defecto: 120).',
        )
        parser.add_argument(
            '--lote',
            type=int,
            default=5000,
            help='Cantidad máxima de registros eliminados por lote (por defecto: 5000).',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Muestra cuántos registros se eliminarían sin borrar nada.',
        )

    def handle(self, *args, **options):
        dias = options['dias']
        lote = options['lote']
        dry_run = options['dry_run']

        if dias <= 0:
            self.stderr.write(self.style.ERROR(f'[{timezone.localtime():%d/%m/%Y %H:%M:%S}] --dias debe ser mayor que 0.'))
            return

        if lote <= 0:
            self.stderr.write(self.style.ERROR(f'[{timezone.localtime():%d/%m/%Y %H:%M:%S}] --lote debe ser mayor que 0.'))
            return

        fecha_limite = timezone.now() - timedelta(days=dias)
        qs_antiguos = DeviceLatencyHistory.objects.filter(
            timestamp__lt=fecha_limite
        )

        if dry_run:
            total_candidatos = qs_antiguos.count()
            self.stdout.write(
                self.style.WARNING(
                    f'[{timezone.localtime():%d/%m/%Y %H:%M:%S}] [DRY-RUN] Se eliminarían {total_candidatos} registros anteriores a {fecha_limite.isoformat()}.'
                )
            )
            return

        total_eliminados = 0

        while True:
            ids_lote = list(qs_antiguos.values_list('pk', flat=True)[:lote])
            if not ids_lote:
                break

            eliminados, _ = DeviceLatencyHistory.objects.filter(
                pk__in=ids_lote
            ).delete()
            total_eliminados += eliminados

        self.stdout.write(
            self.style.SUCCESS(
                f'[{timezone.localtime():%d/%m/%Y %H:%M:%S}] limpieza completada: {total_eliminados} registros eliminados (anteriores a {dias} días).'
            )
        )