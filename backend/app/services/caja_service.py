from datetime import datetime, date, timezone, timedelta

from app.db.postgres_db import get_connection
from app.schemas.models import (
    CierreCajaResponse,
    DesgloseMetodos,
    DashboardMetricsResponse
)

MESES = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12
}


def fecha_actual():
    return datetime.now(
        timezone(timedelta(hours=-5))
    ).date()


def obtener_periodo(periodo):

    periodo = periodo.strip().lower()

    if periodo == "hoy":
        inicio = fecha_actual()
        return inicio, inicio + timedelta(days=1)

    try:
        inicio = date.fromisoformat(periodo)
        return inicio, inicio + timedelta(days=1)
    except ValueError:
        pass

    if len(periodo) == 7 and "-" in periodo:
        anio, mes = map(int, periodo.split("-"))
    else:
        nombre_mes, anio = periodo.split()
        mes = MESES[nombre_mes]
        anio = int(anio)

    inicio = date(anio, mes, 1)

    fin = date(
        anio + (mes == 12),
        1 if mes == 12 else mes + 1,
        1
    )

    return inicio, fin


def generar_desglose(filas):

    montos = {
        fila["metodo"]: float(fila["total"])
        for fila in filas
    }

    return DesgloseMetodos(
        efectivo=montos.get("EFECTIVO", 0),
        yape_plin=montos.get("YAPE_PLIN", 0),
        transferencia=montos.get("TRANSFERENCIA", 0),
        total=round(sum(montos.values()), 2)
    )


def get_cierre_caja(
    periodo: str = "Mayo 2026"
) -> CierreCajaResponse:

    from fastapi import HTTPException

    try:
        inicio, fin = obtener_periodo(periodo)
    except (ValueError, KeyError):
        raise HTTPException(
            status_code=400,
            detail="Periodo inválido"
        )

    with get_connection() as conn:

        alquileres = conn.execute("""
            SELECT metodo_pago_adelanto AS metodo,
                   SUM(
                       CASE
                           WHEN estado = 'PAGADA'
                           THEN monto_total
                           ELSE adelanto
                       END
                   ) AS total
            FROM reservas
            WHERE fecha >= %s
              AND fecha < %s
              AND estado != 'CANCELADA'
            GROUP BY metodo_pago_adelanto
        """, (inicio, fin)).fetchall()

        ventas = conn.execute("""
            SELECT metodo_pago AS metodo,
                   SUM(total) AS total
            FROM ventas_minimarket
            WHERE (fecha_hora AT TIME ZONE
                   'America/Lima')::date >= %s
              AND (fecha_hora AT TIME ZONE
                   'America/Lima')::date < %s
            GROUP BY metodo_pago
        """, (inicio, fin)).fetchall()

    alquileres = generar_desglose(alquileres)
    minimarket = generar_desglose(ventas)

    return CierreCajaResponse(
        periodo=periodo,
        fecha_consulta=fecha_actual().isoformat(),
        alquileres=alquileres,
        minimarket=minimarket,
        total_general=round(
            alquileres.total + minimarket.total, 2
        )
    )


def get_dashboard_metrics() -> DashboardMetricsResponse:

    hoy = fecha_actual()

    cierre = get_cierre_caja(hoy.isoformat())

    with get_connection() as conn:

        reservas = conn.execute("""
            SELECT COUNT(*) AS cantidad
            FROM reservas
            WHERE fecha = %s
              AND estado != 'CANCELADA'
        """, (hoy,)).fetchone()

    return DashboardMetricsResponse(
        reservas_hoy_count=reservas["cantidad"],
        ventas_pos_hoy=cierre.minimarket.total,
        ingresos_totales_hoy=cierre.total_general
    )