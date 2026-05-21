from pathlib import Path

import pandas as pd

from utils import require_columns


def normalize_patente(s: pd.Series) -> pd.Series:
    return (
        s.astype(str)
        .str.upper()
        .str.replace(r"[^A-Z0-9]", "", regex=True)
        .str.strip()
    )


def split_conductor(raw) -> tuple[str | None, str | None]:
    if pd.isna(raw):
        return None, None

    s = str(raw).strip()
    if s == "" or s == "-----":
        return None, None

    dni_part, _, nombre_part = s.partition("-")
    dni = dni_part.strip()
    nombre = nombre_part.strip()

    return (dni if dni != "" else None), (nombre if nombre != "" else None)


def verificar_dni(dni_raw) -> str:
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


def estado_conductor_flag(v) -> str | None:
    try:
        return "Activo" if int(v) == 1 else "Inactivo"
    except Exception:
        return None


def verificacion_doble(row) -> str:
    if row["Verificacion"] == "Ok":
        if pd.isna(row.get("Departamento_conductor")):
            return "Sin alta IMSEG"
        return "Ok"
    return row["Verificacion"]


def prepare_viajes_excel(ruta_viajes: Path) -> pd.DataFrame:
    viajes = pd.read_excel(ruta_viajes, sheet_name="Viajes")
    require_columns(viajes, ["Grouping", "Conductor"], "Viajes (Excel)")

    viajes["Patente"] = viajes["Grouping"].astype(str).str.split("-").str[-1]
    viajes["Patente"] = normalize_patente(viajes["Patente"])

    viajes["Grouping"] = viajes["Grouping"].astype(str).str.strip()
    viajes = viajes[
        (viajes["Grouping"].str.upper() != "TOTAL")
        & (viajes["Patente"].notna())
        & (viajes["Patente"] != "")
        & (viajes["Patente"].str.upper() != "TOTAL")
    ].copy()

    viajes["DNI"], viajes["Nombre_Conductor"] = zip(
        *viajes["Conductor"].apply(split_conductor)
    )
    viajes["Verificacion"] = viajes["DNI"].apply(verificar_dni)

    return viajes


def enrich_viajes_with_conductor_data(
    viajes: pd.DataFrame, conductores_slim: pd.DataFrame
) -> pd.DataFrame:
    viajes = viajes.merge(conductores_slim, on="DNI", how="left")
    viajes["Verificacion doble"] = viajes.apply(verificacion_doble, axis=1)
    return viajes


def enrich_viajes_with_vehiculo_data(
    viajes: pd.DataFrame, vehiculos_slim: pd.DataFrame
) -> pd.DataFrame:
    return (
        viajes.merge(
            vehiculos_slim,
            left_on="Patente",
            right_on="veh_Dominio",
            how="left",
        ).drop(columns=["veh_Dominio"])
    )


def summarize_verificacion_doble(viajes: pd.DataFrame) -> dict:
    return viajes["Verificacion doble"].value_counts(dropna=False).to_dict()