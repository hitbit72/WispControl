from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from .forms import SectorForm
from .models import Sector
from dispositivos.models import Dispositivo, TipoEquipo

MODULO = 'sector'

@login_required
def lista_sectores(request):
    """Listado de sectores con búsqueda HTMX y paginación."""
    #sectores = Sector.objects.all()

    sectores = (
        Sector.objects.select_related("poblacion")
        .annotate(
            total_dispositivos=Count("dispositivos", distinct=True),
            dispositivos_inactivos=Count(
                "dispositivos",
                filter=Q(dispositivos__estado=Dispositivo.Estado.INACTIVO),
                distinct=True,
            ),
            total_clientes=Count(
                "dispositivos",
                filter=Q(dispositivos__rol=Dispositivo.Rol.STATION),
                distinct=True
                ),
        )
        .order_by("nombre")
    )

    busqueda = request.GET.get('q', '').strip()
    if busqueda:
        sectores = sectores.filter(
            Q(nombre__icontains=busqueda) 
            | Q(poblacion__nombre__icontains=busqueda)
        )

    paginator = Paginator(sectores, 25)
    pagina = paginator.get_page(request.GET.get('page'))

    contexto = {'pagina': pagina, 'busqueda': busqueda}

    if request.headers.get('HX-Request'):
        return render(request, 'sector/_tabla.html', contexto)
    return render(request, 'sector/lista.html', contexto)


@login_required
def detalle_sector(request, pk):
    sector = get_object_or_404(Sector, pk=pk)
    router_total = sector.routers_mikrotik.count()
    dispositivos = sector.dispositivos.all()

    # Capturamos la URL de redirección (si viene en el GET o en el POST)
    url_anterior = request.POST.get('next') or request.GET.get('next')

    busqueda = request.GET.get('q', '').strip()
    if busqueda:
        dispositivos = dispositivos.filter(
            Q(nombre__icontains=busqueda)
            | Q(nombre_host__icontains=busqueda)
            | Q(ip_gestion__icontains=busqueda)
            | Q(mac_address__icontains=busqueda)
            | Q(ip_publica__icontains=busqueda)
        )

    tipo_seleccionado = request.GET.get('tipo', '').strip()
    if tipo_seleccionado:
        dispositivos = dispositivos.filter(tipo=tipo_seleccionado)

    estado_seleccionado = request.GET.get('estado', '').strip()
    if estado_seleccionado:
        dispositivos = dispositivos.filter(estado=estado_seleccionado)

    contexto = {
        'sector': sector, 
        'routers': router_total,
        'dispositivos': dispositivos,
        'url_anterior': url_anterior,
        'busqueda': busqueda,
        'tipo_seleccionado': tipo_seleccionado,
        'estado_seleccionado': estado_seleccionado,
        'todos_tipos': TipoEquipo.objects.all().values_list('pk', 'nombre').order_by('nombre'),
        'tipos_estado': Dispositivo.Estado.choices,
    }

    if request.headers.get('HX-Request'):
        return render(request, 'sector/_tabla_dispositivos.html', contexto)
    return render(request, 'sector/detalle_sector.html', contexto)



@login_required
def detalle_sector2(request, pk):
    sector = get_object_or_404(Sector, pk=pk)
    router_total = sector.routers_mikrotik.count()

    # Capturamos la URL de redirección (si viene en el GET o en el POST)
    url_anterior = request.POST.get('next') or request.GET.get('next')

    return render(request, 'sector/detalle_sector.html', {
        'sector': sector, 
        'routers': router_total,
        'url_anterior': url_anterior,
        })


@login_required
def form_sector(request, pk=None):
    error_msg = ''
    sector = get_object_or_404(Sector, pk=pk) if pk else None

    # Capturamos la URL de redirección (si viene en el GET o en el POST)
    url_anterior = request.POST.get('next') or request.GET.get('next')

    if request.method == 'POST':
        form = SectorForm(request.POST, instance=sector)
        if form.is_valid():
            sector = form.save()
            return redirect('sectores:detalle', pk=sector.pk)
        else:
            # si el formlario no es válido.
            error_msg = "Por favor, corrige los errores en el formulario: " + form.errors.as_text()
    else:
        form = SectorForm(instance=sector)

    return render(request, 'sector/form_sector.html', {
        'form': form, 
        'sector': sector,
        'url_anterior': url_anterior,
        'error_msg': error_msg,
        })


@login_required
def eliminar_sector(request, pk):
    sector = get_object_or_404(Sector, pk=pk)
    if request.method == 'POST':
        sector.delete()
        return redirect('sectores:lista')
    return render(request, 'sector/confirmar_eliminar_sector.html', {'sector': sector,})
