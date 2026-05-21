import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv


def setup_logging(log_file: Path) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            RotatingFileHandler(
                log_file, maxBytes=5_000_000, backupCount=5, encoding="utf-8"
            ),
            logging.StreamHandler(sys.stdout),
        ],
        force=True,
    )


def find_latest_excel(folder: Path) -> Path:
    files = list(folder.glob("*.xlsx")) + list(folder.glob("*.xls"))
    files = [f for f in files if not f.name.startswith("~$")]
    if not files:
        raise FileNotFoundError(f"No encontre Excel en: {folder}")
    return max(files, key=lambda f: f.stat().st_mtime)


def require_columns(df: pd.DataFrame, required: list[str], df_name: str) -> None:
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise KeyError(f"En '{df_name}' faltan columnas: {missing}")


def get_env_credentials() -> tuple[str, str, str]:
    load_dotenv()
    remote_username = os.getenv("REMOTE_USERNAME")
    remote_password = os.getenv("REMOTE_PASSWORD")
    remote_url = os.getenv("REMOTE_URL")

    if not remote_username or not remote_password or not remote_url:
        raise EnvironmentError(
            "Faltan variables REMOTE_USERNAME / REMOTE_PASSWORD / REMOTE_URL"
        )

    return remote_username, remote_password, remote_url