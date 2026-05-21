import os
import re
import time
from pathlib import Path
from datetime import datetime, timedelta

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError


# =========================
# Config
# =========================
TEMPLATE_NAME = "Informe Shell Argentina"
OBJECT_NAME = "[Todo Shell]"
INTERVAL_NAME = "Specified interval"

OUTPUT_FILENAME = "Viajes.xlsx"  # se guarda en ./input/

# Por defecto: AYER completo
def default_date_range():
    d = datetime.now() - timedelta(days=5)
    # El portal muestra "29 December 2025 00:00" (mes en inglés)
    date_from = d.strftime("%d %B %Y 00:00")
    date_to   = d.strftime("%d %B %Y 23:59")
    return date_from, date_to


# =========================
# Helpers
# =========================
def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def wait_heavy(page, seconds=3):
    """Pequeña espera extra para portales pesados."""
    page.wait_for_timeout(int(seconds * 1000))


def pick_combo_by_label(page, label_text: str, option_text: str, timeout=60000):
    """
    Abre un combo asociado a un label y selecciona una opción por texto.
    Funciona bien cuando el layout es: Label + control clickeable cerca.
    """
    # 1) encontrar el label
    label = page.get_by_text(label_text, exact=True)
    label.wait_for(timeout=timeout)

    # 2) Click en el contenedor cercano (subimos al padre y clickeamos)
    # Esto suele funcionar cuando el combo está en la misma fila del label.
    try:
        label.locator("..").click()
    except Exception:
        # fallback: click cerca del label
        label.click()

    # 3) elegir opción
    page.get_by_text(option_text, exact=True).click()


def fill_input_by_label(page, label_text: str, value: str, timeout=60000):
    """
    Encuentra el input asociado a un label (por cercanía) y hace fill.
    """
    label = page.get_by_text(label_text, exact=True)
    label.wait_for(timeout=timeout)

    # Buscar input en el mismo bloque/fila
    container = label.locator("..")
    inp = container.locator("input").first
    inp.wait_for(state="visible", timeout=timeout)
    inp.fill(value)


def wait_downloaded_file(download_dir: Path, timeout=120):
    """
    Espera a que aparezca un archivo descargado (evita temporales).
    """
    t0 = time.time()
    while time.time() - t0 < timeout:
        files = list(download_dir.glob("*"))
        # filtrar temporales comunes
        files = [
            f for f in files
            if f.is_file()
            and not f.name.endswith(".crdownload")
            and not f.name.endswith(".tmp")
            and not f.name.startswith("~$")
        ]
        if files:
            return max(files, key=lambda f: f.stat().st_mtime)
        time.sleep(1)
    raise TimeoutError("No apareció el archivo descargado en el tiempo esperado.")


# =========================
# MAIN
# =========================
def main():
    load_dotenv()

    # OJO: vos lo tenés en minúsculas, lo respeto:
    url  = os.getenv("logistics_url")
    user = os.getenv("logistics_user")
    pwd  = os.getenv("logistics_password")

    if not url or not user or not pwd:
        raise RuntimeError("Faltan logistics_url / logistics_user / logistics_password en el .env")

    base_dir = Path(__file__).resolve().parent
    input_dir = base_dir / "input"
    ensure_dir(input_dir)

    # Para que Playwright descargue directo acá
    download_dir = input_dir

    date_from, date_to = default_date_range()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()

        # -------------------------
        # LOGIN
        # -------------------------
        page.goto(url, wait_until="domcontentloaded")

        page.locator("#user").fill(user)

        pwd_box = page.locator('input[type="password"]:visible')
        pwd_box.wait_for(timeout=20000)
        pwd_box.fill(pwd)

        # Remember (si existe)
        try:
            page.get_by_label("Remember").check()
        except Exception:
            pass

        page.get_by_role("button", name="LOG IN").click()

        page.wait_for_selector("text=imseglog", timeout=120000)

        wait_heavy(page, 2)

        # -------------------------
        # IR A REPORTS (REAL)
        # -------------------------
        reports_btn = page.locator("#hb_mi_reports_ctl")

        # Esperar que exista y sea visible
        reports_btn.wait_for(state="visible", timeout=120000)

        # Asegurar que esté en viewport
        reports_btn.scroll_into_view_if_needed()
        wait_heavy(page, 1)

        # Click robusto (portal pesado + overlays)
        reports_btn.click(force=True)

        # Esperar que cargue el panel de Reports
        page.wait_for_selector("text=Report templates", timeout=120000)
        wait_heavy(page, 2)



        # -------------------------
        # CONFIGURAR REPORTE
        # -------------------------
        # -------------------------
        # TEMPLATE: Informe Shell Argentina
        # -------------------------
        tpl_filter = page.locator("#report_templates_filter_reports")
        tpl_filter.wait_for(state="visible", timeout=120000)
        tpl_filter.click()
        tpl_filter.fill(TEMPLATE_NAME)

        # Opción como "option" (mucho más estable que get_by_text exact)
        opt = page.locator('[role="option"]').filter(has_text=TEMPLATE_NAME).first
        opt.wait_for(state="visible", timeout=60000)
        opt.scroll_into_view_if_needed()
        opt.click(force=True)

        wait_heavy(page, 1)


        # -------------------------
        # OBJECT: [Todo Shell]
        # -------------------------
        obj_filter = page.locator("#report_templates_filter_units")
        obj_filter.wait_for(state="visible", timeout=120000)
        obj_filter.click()
        obj_filter.fill(OBJECT_NAME)

        page.get_by_text(OBJECT_NAME, exact=True).wait_for(timeout=60000)
        page.get_by_text(OBJECT_NAME, exact=True).click()
        wait_heavy(page, 1)

        # Fechas
        # En tu UI: "From:" y "To:"
        try:
            fill_input_by_label(page, "From:", date_from)
        except Exception:
            fill_input_by_label(page, "From", date_from)

        try:
            fill_input_by_label(page, "To:", date_to)
        except Exception:
            fill_input_by_label(page, "To", date_to)

        wait_heavy(page, 1)

        # -------------------------
        # EXECUTE
        # -------------------------
        page.get_by_role("button", name=re.compile(r"Execute", re.I)).click()

        # Esperar resultado (puede tardar)
        page.wait_for_selector("text=Report result", timeout=120000)
        wait_heavy(page, 2)

        # -------------------------
        # DESCARGAR XLSX
        # -------------------------
        # En tu screenshot hay un botón "XLSX" arriba a la derecha del grid.
        # Lo capturamos con expect_download.
        with page.expect_download(timeout=120000) as d:
            # Intento 1: botón con texto "XLSX"
            try:
                page.get_by_text("XLSX", exact=True).click()
            except Exception:
                # Intento 2: si es dropdown o icono, clickear cerca del texto
                page.get_by_text("XLSX").click()

        download = d.value

        # Guardar con nombre fijo en ./input
        out_path = download_dir / OUTPUT_FILENAME
        download.save_as(str(out_path))

        print(f"Descarga OK: {out_path}")

        browser.close()


if __name__ == "__main__":
    main()
