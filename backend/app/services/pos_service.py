from decimal import Decimal
from typing import List

from app.db.postgres_db import get_connection
from app.schemas.models import (
    VentaCreate,
    VentaResponse,
    VentaDetalleItem
)


def process_venta(venta_in: VentaCreate) -> VentaResponse:

    total = Decimal("0.00")
    detalles: List[VentaDetalleItem] = []

    if not venta_in.items:
        raise ValueError("La venta no contiene productos.")

    with get_connection() as conn:

        conn.execute("""
            LOCK TABLE ventas_minimarket
            IN SHARE ROW EXCLUSIVE MODE
        """)

        numero = conn.execute("""
            SELECT COALESCE(
                MAX(substring(numero_comprobante
                    from '^REC-([0-9]+)$')::bigint),
                0
            ) + 1 AS siguiente
            FROM ventas_minimarket
        """).fetchone()["siguiente"]

        nro_recibo = f"REC-{numero:03d}"

        venta = conn.execute("""
            INSERT INTO ventas_minimarket (
                numero_comprobante,
                total,
                metodo_pago
            )
            VALUES (%s, %s, %s)
            RETURNING id::text AS id, fecha_hora
        """, (
            nro_recibo,
            total,
            venta_in.metodo_pago
        )).fetchone()

        for item in venta_in.items:

            if item.cantidad <= 0:
                raise ValueError("Cantidad inválida.")

            prod = conn.execute("""
                SELECT *
                FROM productos
                WHERE id::text = %s
                FOR UPDATE
            """, (item.producto_id,)).fetchone()

            if not prod:
                raise ValueError("Producto no encontrado.")

            if prod["stock_actual"] < item.cantidad:
                raise ValueError(
                    f"Stock insuficiente para {prod['nombre']}"
                )

            subtotal = (
                prod["precio_unitario"] * item.cantidad
            ).quantize(Decimal("0.01"))

            total += subtotal

            conn.execute("""
                INSERT INTO detalle_ventas (
                    venta_id,
                    producto_id,
                    cantidad,
                    precio_unitario,
                    subtotal
                )
                VALUES (%s, %s, %s, %s, %s)
            """, (
                venta["id"],
                prod["id"],
                item.cantidad,
                prod["precio_unitario"],
                subtotal
            ))

            detalles.append(
                VentaDetalleItem(
                    producto_id=str(prod["id"]),
                    nombre=f"{prod['nombre']} {prod['presentacion']}",
                    cantidad=item.cantidad,
                    precio_unitario=float(prod["precio_unitario"]),
                    subtotal=float(subtotal)
                )
            )

        conn.execute("""
            UPDATE ventas_minimarket
            SET total = %s
            WHERE id = %s
        """, (total, venta["id"]))

        respuesta = VentaResponse(
            id=venta["id"],
            numero_comprobante=nro_recibo,
            fecha_hora=venta["fecha_hora"].isoformat(),
            total=float(total),
            metodo_pago=venta_in.metodo_pago,
            items=detalles
        )

    return respuesta