from fastapi import APIRouter, HTTPException, Query, status
from typing import List, Optional

from app.schemas.models import (
    ReservaCreate,
    ReservaResponse,
    TarifaCalculateRequest,
    TarifaCalculationResponse
)
from app.services.booking_service import (
    calculate_tarifa,
    check_time_conflict
)
from app.db.postgres_db import get_connection

router = APIRouter(prefix="/reservas", tags=["Reservas"])

CAMPOS = """
    id::text AS id,
    zona_id AS zona,
    cliente_nombre,
    cliente_telefono,
    cliente_empresa,
    tipo_evento,
    fecha::text AS fecha,
    LEFT(hora_inicio::text, 5) AS hora_inicio,
    LEFT(hora_fin::text, 5) AS hora_fin,
    tipo_tarifa,
    monto_total,
    adelanto,
    saldo_pendiente,
    estado,
    metodo_pago_adelanto AS metodo_pago,
    es_recurrente
"""

@router.post(
    "/calcular-tarifa",
    response_model=TarifaCalculationResponse
)
def calcular_tarifa_endpoint(payload: TarifaCalculateRequest):
    return calculate_tarifa(payload)


@router.get("", response_model=List[ReservaResponse])
def listar_reservas(
    fecha: Optional[str] = Query(None),
    zona: Optional[str] = Query(None)
):
    consulta = f"SELECT {CAMPOS} FROM reservas WHERE TRUE"
    parametros = []

    if fecha:
        consulta += " AND fecha = %s"
        parametros.append(fecha)

    if zona:
        consulta += " AND zona_id = %s"
        parametros.append(zona.upper())

    consulta += " ORDER BY fecha, hora_inicio"

    with get_connection() as conn:
        reservas = conn.execute(
            consulta, parametros
        ).fetchall()

    return reservas


@router.post(
    "",
    response_model=ReservaResponse,
    status_code=status.HTTP_201_CREATED
)
def crear_reserva(reserva_in: ReservaCreate):

    with get_connection() as conn:

        conn.execute(
            "LOCK TABLE reservas IN SHARE ROW EXCLUSIVE MODE"
        )

        existentes = conn.execute(
            f"SELECT {CAMPOS} FROM reservas"
        ).fetchall()

        conflicto = check_time_conflict(
            zona=reserva_in.zona,
            fecha=reserva_in.fecha,
            hora_inicio=reserva_in.hora_inicio,
            hora_fin=reserva_in.hora_fin,
            existing_reservas=existentes
        )

        if conflicto:
            raise HTTPException(
                status_code=409,
                detail="El horario no está disponible"
            )

        reserva = conn.execute(f"""
            INSERT INTO reservas (
                zona_id, cliente_nombre,
                cliente_telefono, cliente_empresa,
                tipo_evento, fecha, hora_inicio,
                hora_fin, tipo_tarifa, monto_total,
                adelanto, saldo_pendiente, estado,
                metodo_pago_adelanto, es_recurrente
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s
            )
            ON CONFLICT (zona_id, fecha, hora_inicio)
            DO NOTHING
            RETURNING {CAMPOS}
        """, (
            reserva_in.zona.upper(),
            reserva_in.cliente_nombre,
            reserva_in.cliente_telefono or "",
            reserva_in.cliente_empresa,
            reserva_in.tipo_evento or "Reserva",
            reserva_in.fecha,
            reserva_in.hora_inicio,
            reserva_in.hora_fin,
            reserva_in.tipo_tarifa or "DIURNA",
            reserva_in.monto_total,
            reserva_in.adelanto,
            reserva_in.saldo_pendiente,
            "CONFIRMADA",
            reserva_in.metodo_pago or "EFECTIVO",
            reserva_in.es_recurrente or False
        )).fetchone()

        if not reserva:
            raise HTTPException(
                status_code=409,
                detail="El horario ya está registrado"
            )

    return reserva


@router.delete(
    "/{reserva_id}",
    status_code=status.HTTP_204_NO_CONTENT
)
def cancelar_reserva(reserva_id: str):

    with get_connection() as conn:
        resultado = conn.execute("""
            UPDATE reservas
            SET estado = 'CANCELADA'
            WHERE id::text = %s
        """, (reserva_id,))

        if resultado.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail="Reserva no encontrada"
            )

    return None