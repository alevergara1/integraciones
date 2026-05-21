import logging
from pathlib import Path

import pandas as pd

from db import create_remote_engine, load_conductores_she, load_vehiculos_she
from transforms import (
    enrich_viajes_with_conductor_data,
    enrich_viajes_with_vehiculo_data,
    prepare_viajes_excel,
    summarize_verificacion_doble,
)
from utils import find_latest_excel, get_env_credentials, setup_logging


BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
LOGS_DIR = BASE_DIR / "logs"

INPUT_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)


logger = logging.getLogger("integracion_viajes")


def export_outputs(viajes: pd.DataFrame, output_dir: Path) -> tuple[Path, Path]:
    ts = pd.Timestamp.now()
    out_hist = output_dir / f"Viajes_Corregido_{ts:%Y%m%d_%H%M}.xlsx"
    out_latest = output_dir / "Viajes_Corregido_LATEST.xlsx"

    viajes.to_excel(out_hist, index=False)
    viajes.to_excel(out_latest, index=False)
    return out_hist, out_latest


def main() -> None:
    setup_logging(LOGS_DIR / "integracion_viajes.log")
    logger.info("=== INICIO PROCESO ===")

    remote_username, remote_password, remote_url = get_env_credentials()
    logger.info("Conectando a SQL Server...")
    remote_db = create_remote_engine(remote_username, remote_password, remote_url)

    logger.info("Leyendo vehiculos (SHE)...")
    vehiculos_slim = load_vehiculos_she(remote_db)

    logger.info("Leyendo conductores (SHE)...")
    conductores_slim = load_conductores_she(remote_db)

    ruta_viajes = find_latest_excel(INPUT_DIR)
    logger.info(f"Usando archivo: {ruta_viajes.name}")

    viajes = prepare_viajes_excel(ruta_viajes)
    logger.info(f"Viajes leidos: {len(viajes)}")

    viajes = enrich_viajes_with_conductor_data(viajes, conductores_slim)
    viajes = enrich_viajes_with_vehiculo_data(viajes, vehiculos_slim)

    match_cond = viajes["Departamento_conductor"].notna().sum()
    match_veh = viajes["Departamento_vehiculo"].notna().sum()
    logger.info(f"Match conductor: {match_cond}/{len(viajes)}")
    logger.info(f"Match vehiculo:  {match_veh}/{len(viajes)}")

    out_hist, out_latest = export_outputs(viajes, OUTPUT_DIR)

    logger.info(f"Exportado historico: {out_hist.name}")
    logger.info(f"Actualizado: {out_latest.name}")

    logger.info("Resumen Verificacion doble:")
    for categoria, cantidad in summarize_verificacion_doble(viajes).items():
        logger.info(f"  - {categoria}: {cantidad}")

    logger.info("=== FIN OK ===")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logger.exception(f"ERROR: {e}")
        raise