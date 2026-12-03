from fastapi import APIRouter, HTTPException, Query, status
from typing import List, Optional

from app.schemas.models import (
    ProductoItem,
    ProductoStockUpdate,
    VentaCreate,
    VentaResponse
)
from app.services.pos_service import process_venta
from app.db.postgres_db import get_connection

router = APIRouter(
    prefix="/pos",
    tags=["Minimarket POS & Inventario"]
)

CAMPOS = """
    id::text AS id,
    categoria_id,
    nombre,
    presentacion,
    precio_unitario,
    stock_actual,
    stock_minimo,
    imagen_url,
    CASE
        WHEN stock_actual <= stock_minimo THEN 'Stock Bajo'
        ELSE 'Disponible'
    END AS estado
"""


@router.get("/productos", response_model=List[ProductoItem])
def listar_productos(
    categoria: Optional[str] = Query(None),
    search: Optional[str] = Query(None)
):
    consulta = f"""
        SELECT {CAMPOS}
        FROM productos
        WHERE activo = TRUE
    """

    parametros = []

    if categoria and categoria.lower() != "todos":
        consulta += " AND LOWER(categoria_id) = %s"
        parametros.append(categoria.lower())

    if search:
        consulta += """
            AND (
                nombre ILIKE %s
                OR presentacion ILIKE %s
                OR categoria_id ILIKE %s
            )
        """
        parametros.extend([f"%{search}%"] * 3)

    consulta += " ORDER BY nombre"

    with get_connection() as conn:
        productos = conn.execute(
            consulta, parametros
        ).fetchall()

    return productos


@router.post(
    "/ventas",
    response_model=VentaResponse,
    status_code=status.HTTP_201_CREATED
)
def registrar_venta(venta_in: VentaCreate):
    try:
        return process_venta(venta_in)

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e)
        )


@router.patch(
    "/productos/{producto_id}/stock",
    response_model=ProductoItem
)
def ajustar_stock(
    producto_id: str,
    update: ProductoStockUpdate
):
    with get_connection() as conn:

        producto = conn.execute("""
            SELECT stock_actual
            FROM productos
            WHERE id::text = %s
            FOR UPDATE
        """, (producto_id,)).fetchone()

        if not producto:
            raise HTTPException(
                status_code=404,
                detail="Producto no encontrado"
            )

        nuevo_stock = (
            producto["stock_actual"]
            + update.cantidad_ajuste
        )

        if nuevo_stock < 0:
            raise HTTPException(
                status_code=400,
                detail="El stock no puede ser negativo"
            )

        actualizado = conn.execute(f"""
            UPDATE productos
            SET stock_actual = %s
            WHERE id::text = %s
            RETURNING {CAMPOS}
        """, (
            nuevo_stock,
            producto_id
        )).fetchone()

    return actualizado