"""Seismic Annotator V2 – application entry point.

This module is intentionally tiny. Its only responsibilities are:
    1. Configure crash logging.
    2. Load the persisted session pointer from disk.
    3. Register the ``/`` page (defined in :mod:`ui_layout`).
    4. Start the NiceGUI server.

All real logic lives in topic-specific modules:
    * :mod:`state`        – application state container (singleton)
    * :mod:`config`       – static config + JSON helpers
    * :mod:`image_utils`  – pure-function image helpers
    * :mod:`persistence`  – session / annotation cache I/O
    * :mod:`rendering`    – per-tab image loading + UI sync
    * :mod:`handlers`     – mouse, navigation, tab and save handlers
    * :mod:`ui_layout`    – NiceGUI page composition
"""

import logging
import os
import sys
from datetime import datetime

from nicegui import ui

# Make ``src/`` importable as a flat package (matches original layout).
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from ui_layout import register_index_page


# --- Crash logging --------------------------------------------------------

def _setup_logging():
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'logs')
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(
        log_dir, f'app_log_{datetime.now().strftime("%Y%m%d")}.txt'
    )
    logging.basicConfig(
        filename=log_file,
        level=logging.ERROR,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    )

    def handle_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        logging.error(
            'Uncaught exception', exc_info=(exc_type, exc_value, exc_traceback)
        )
        sys.__excepthook__(exc_type, exc_value, exc_traceback)

    sys.excepthook = handle_exception


# --- Bootstrap ------------------------------------------------------------

_setup_logging()
register_index_page()

ui.run(title='Seismic Annotator V2', host='0.0.0.0', port=8085, reload=False)
