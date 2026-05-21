# ============================================================
# main.py — Integración EFISAT Viajes (Shell) — SHE
# - Lee Excel más reciente desde ./input
# - Extrae Patente desde Grouping y cruza con Vehiculo SHE (veh_Dominio) -> Departamento_vehiculo
# - Extrae DNI desde Conductor (texto del Excel) y cruza con Conductor SHE (SQL) -> Departamento_conductor
# - Validaciones: Verificacion + Verificacion doble (igual a tu primer script)
# - Exporta:
#     ./output/Viajes_Corregido_YYYYMMDD_HHMM.xlsx
#     ./output/Viajes_Corregido_LATEST.xlsx
# ============================================================

import os
import sys
import logging
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine


# =========================
# Configuración de rutas
# =========================
BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
LOGS_DIR = BASE_DIR / "logs"

INPUT_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)


# =========================
# Logging
# =========================
log_file = LOGS_DIR / "integracion_viajes.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(log_file, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("integracion_viajes")


# =========================
# Helpers
# =========================
def find_latest_excel(folder: Path) -> Path:
    files = list(folder.glob("*.xlsx")) + list(folder.glob("*.xls"))
    files = [f for f in files if not f.name.startswith("~$")]
    if not files:
        raise FileNotFoundError(f"No encontré Excel en: {folder}")
    return max(files, key=lambda f: f.stat().st_mtime)


def require_columns(df: pd.DataFrame, required: list[str], df_name: str) -> None:
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise KeyError(f"En '{df_name}' faltan columnas: {missing}")


def normalize_patente(s: pd.Series) -> pd.Series:
    # deja SOLO letras y números (A-Z0-9)
    return (
        s.astype(str)
        .str.upper()
        .str.replace(r"[^A-Z0-9]", "", regex=True)
        .str.strip()
    )


def split_conductor(raw):
    """Del script original: separa 'DNI - Nombre'."""
    if pd.isna(raw):
        return None, None
    s = str(raw).strip()
    if s == "" or s == "-----":
        return None, None
    dni_part, _, nombre_part = s.partition("-")
    dni = dni_part.strip()
    nombre = nombre_part.strip()
    return (dni if dni != "" else None), (nombre if nombre != "" else None)


def verificar_dni(dni_raw):
    """Del script original."""
    s = "" if pd.isna(dni_raw) else str(dni_raw).strip()
    if s == "" or s == "-----":
        return "Sin Loggeo"
    s = s.replace(" ", "").replace(".", "")
    if any(c.isalpha() for c in s) and any(c.isdigit() for c in s):
        return "Formato Erroneo"
    if s.isalpha():
        return "Formato Erroneo"
    digits = "".join(c for c in s if c.isdigit())
    if digits == "":
        return "Sin DNI"
    if len(digits) == 8:
        return "Ok"
    return "CUIL/DNI incorrecto"


def estado_conductor_flag(v):
    try:
        return "Activo" if int(v) == 1 else "Inactivo"
    except Exception:
        return None


# =========================
# MAIN
# =========================
def main():
    logger.info("=== INICIO PROCESO ===")

    # --------------------------------------------
    # ENV
    # --------------------------------------------
    load_dotenv()
    remote_username = os.getenv("REMOTE_USERNAME")
    remote_password = os.getenv("REMOTE_PASSWORD")
    remote_url = os.getenv("REMOTE_URL")
    if not remote_username or not remote_password or not remote_url:
        raise EnvironmentError("Faltan variables REMOTE_USERNAME / REMOTE_PASSWORD / REMOTE_URL")

    # --------------------------------------------
    # SQL Server
    # --------------------------------------------
    logger.info("Conectando a SQL Server...")
    remote_db = create_engine(f"mssql+pyodbc://{remote_username}:{remote_password}@{remote_url}")

    # --------------------------------------------
    # Vehículos SHE (Departamento_vehiculo)
    # --------------------------------------------
    logger.info("Leyendo vehículos (SHE)...")
    vehiculos = pd.read_sql(
        """
        SELECT
            v.veh_Dominio,
            d.dep_Descripcion AS Departamento_vehiculo
        FROM dbo.Vehiculo AS v
        LEFT JOIN dbo.Departamento AS d
            ON v.veh_dep_idDepartamento = d.dep_idDepartamento
        WHERE v.veh_emp_IdEmpresa = 'SHE'
        """,
        remote_db,
    )
    require_columns(vehiculos, ["veh_Dominio", "Departamento_vehiculo"], "Vehiculos")
    vehiculos["veh_Dominio"] = normalize_patente(vehiculos["veh_Dominio"])
    vehiculos_slim = vehiculos.drop_duplicates(subset=["veh_Dominio"])[["veh_Dominio", "Departamento_vehiculo"]].copy()

    # --------------------------------------------
    # Conductores SHE (Departamento_conductor)
    # --------------------------------------------
    logger.info("Leyendo conductores (SHE)...")
    conductores = pd.read_sql(
        """
        SELECT
            c.con_NroDocumento,
            c.con_Activo,
            d.dep_Descripcion AS Departamento_conductor
        FROM dbo.Conductor AS c
        LEFT JOIN dbo.Departamento AS d
            ON c.con_dep_idDepartamento = d.dep_idDepartamento
        WHERE c.con_emp_idEmpresa = 'SHE';
        """,
        remote_db,
    )
    require_columns(conductores, ["con_NroDocumento", "con_Activo", "Departamento_conductor"], "Conductores")

    conductores["Estado_conductor"] = conductores["con_Activo"].apply(estado_conductor_flag)
    conductores["DNI"] = (
        conductores["con_NroDocumento"]
        .astype(str)
        .str.replace(".", "", regex=False)
        .str.replace(" ", "", regex=False)
        .str.strip()
    )

    conductores_validos = conductores[conductores["DNI"].notna() & (conductores["DNI"] != "")].copy()
    conductores_orden = conductores_validos.sort_values(by=["Estado_conductor"], ascending=False)

    conductores_slim = (
        conductores_orden
            .drop_duplicates(subset=["DNI"])[["DNI", "Departamento_conductor", "Estado_conductor"]]
            .copy()
    )

    # --------------------------------------------
    # Leer Excel de Viajes
    # --------------------------------------------
    ruta_viajes = find_latest_excel(INPUT_DIR)
    logger.info(f"Usando archivo: {ruta_viajes.name}")

    viajes = pd.read_excel(ruta_viajes, sheet_name="Viajes")
    require_columns(viajes, ["Grouping", "Conductor"], "Viajes (Excel)")

    # --------------------------------------------
    # Patente desde Grouping (vehículo)
    # --------------------------------------------
    viajes["Patente"] = (
        viajes["Grouping"]
        .astype(str)
        .str.split("-")
        .str[-1]
    )
    viajes["Patente"] = normalize_patente(viajes["Patente"])

    # Filtrar filas agregadas tipo Total
    viajes["Grouping"] = viajes["Grouping"].astype(str).str.strip()
    viajes = viajes[
        (viajes["Grouping"].str.upper() != "TOTAL") &
        (viajes["Patente"].notna()) &
        (viajes["Patente"] != "") &
        (viajes["Patente"].str.upper() != "TOTAL")
    ].copy()

    # --------------------------------------------
    # DNI desde columna Conductor del Excel + Verificacion (original)
    # --------------------------------------------
    viajes["DNI"], viajes["Nombre_Conductor"] = zip(*viajes["Conductor"].apply(split_conductor))
    viajes["Verificacion"] = viajes["DNI"].apply(verificar_dni)

    # --------------------------------------------
    # Merge por DNI (Departamento_conductor + Estado_conductor)
    # --------------------------------------------
    viajes = viajes.merge(conductores_slim, on="DNI", how="left")

    # --------------------------------------------
    # Verificacion doble (exacta a tu regla)
    # Si Verificacion == Ok y NO hay Departamento_conductor => Sin alta IMSEG
    # --------------------------------------------
    def verificacion_doble(row):
        if row["Verificacion"] == "Ok":
            if pd.isna(row.get("Departamento_conductor")):
                return "Sin alta IMSEG"
            return "Ok"
        return row["Verificacion"]

    viajes["Verificacion doble"] = viajes.apply(verificacion_doble, axis=1)

    # --------------------------------------------
    # Merge por Patente (Departamento_vehiculo)
    # --------------------------------------------
    viajes = (
        viajes.merge(
            vehiculos_slim,
            left_on="Patente",
            right_on="veh_Dominio",
            how="left"
        )
        .drop(columns=["veh_Dominio"])
    )

    # --------------------------------------------
    # Exportar
    # --------------------------------------------
    ts = pd.Timestamp.now()
    out_hist = OUTPUT_DIR / f"Viajes_Corregido_{ts:%Y%m%d_%H%M}.xlsx"
    out_latest = OUTPUT_DIR / "Viajes_Corregido_LATEST.xlsx"

    viajes.to_excel(out_hist, index=False)
    viajes.to_excel(out_latest, index=False)

    logger.info(f"Exportado histórico: {out_hist.name}")
    logger.info("Actualizado: Viajes_Corregido_LATEST.xlsx")

    logger.info("Resumen Verificacion doble:")
    for k, v in viajes["Verificacion doble"].value_counts(dropna=False).items():
        logger.info(f"  - {k}: {v}")

    logger.info("=== FIN OK ===")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logger.exception(f"ERROR: {e}")
        raise
