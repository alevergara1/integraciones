import logging
from urllib.parse import quote_plus

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from transforms import estado_conductor_flag, normalize_patente
from utils import require_columns


logger = logging.getLogger("integracion_viajes")


def create_remote_engine(remote_username: str, remote_password: str, remote_url: str) -> Engine:
    """
    Construye el engine a partir de un remote_url con formato:
        host[:port]/database[?driver=...]
    """
    if "?" in remote_url:
        host_db, _ = remote_url.split("?", 1)
    else:
        host_db = remote_url

    if "/" not in host_db:
        raise ValueError(f"REMOTE_URL invalido (esperado 'host/db'): {remote_url}")

    server, database = host_db.split("/", 1)

    odbc_str = (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={server};"
        f"DATABASE={database};"
        f"UID={remote_username};"
        f"PWD={remote_password};"
        "Encrypt=yes;"
        "TrustServerCertificate=yes;"
        "Connection Timeout=30;"
    )

    return create_engine(
        f"mssql+pyodbc:///?odbc_connect={quote_plus(odbc_str)}",
        pool_pre_ping=True,
        pool_recycle=3600,
    )


def load_vehiculos_she(engine: Engine) -> pd.DataFrame:
    vehiculos = pd.read_sql(
        """
        SELECT
            v.veh_Dominio,
            d.dep_Descripcion AS Departamento_vehiculo
        FROM dbo.Vehiculo AS v
        LEFT JOIN dbo.Departamento AS d
            ON v.veh_dep_idDepartamento = d.dep_idDepartamento
        WHERE v.veh_emp_IdEmpresa = 'PPE'
        """,
        engine,
    )
    require_columns(vehiculos, ["veh_Dominio", "Departamento_vehiculo"], "Vehiculos")

    vehiculos["veh_Dominio"] = normalize_patente(vehiculos["veh_Dominio"])
    vehiculos_slim = vehiculos.drop_duplicates(subset=["veh_Dominio"])[
        ["veh_Dominio", "Departamento_vehiculo"]
    ].copy()

    logger.info(f"Vehiculos cargados: {len(vehiculos_slim)}")
    return vehiculos_slim


def load_conductores_she(engine: Engine) -> pd.DataFrame:
    conductores = pd.read_sql(
        """
        SELECT
            c.con_NroDocumento,
            c.con_Activo,
            d.dep_Descripcion AS Departamento_conductor
        FROM dbo.Conductor AS c
        LEFT JOIN dbo.Departamento AS d
            ON c.con_dep_idDepartamento = d.dep_idDepartamento
        WHERE c.con_emp_idEmpresa = 'PPE';
        """,
        engine,
    )
    require_columns(
        conductores,
        ["con_NroDocumento", "con_Activo", "Departamento_conductor"],
        "Conductores",
    )

    conductores["Estado_conductor"] = conductores["con_Activo"].apply(estado_conductor_flag)
    conductores["DNI"] = (
        conductores["con_NroDocumento"]
        .astype(str)
        .str.replace(".", "", regex=False)
        .str.replace(" ", "", regex=False)
        .str.strip()
    )

    conductores_validos = conductores[
        conductores["DNI"].notna() & (conductores["DNI"] != "")
    ].copy()
    conductores_orden = conductores_validos.sort_values(
        by=["Estado_conductor"], ascending=False
    )

    conductores_slim = (
        conductores_orden.drop_duplicates(subset=["DNI"])[
            ["DNI", "Departamento_conductor", "Estado_conductor"]
        ].copy()
    )

    activos = (conductores_slim["Estado_conductor"] == "Activo").sum()
    logger.info(f"Conductores cargados: {len(conductores_slim)} (activos: {activos})")
    return conductores_slim