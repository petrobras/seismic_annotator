"""Static configuration loading and JSON helpers."""

import json
import os

import numpy as np


def _load_config():
    """Load directory configurations and suffixes from ``config.json``."""
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    config_path = os.path.join(project_root, 'config.json')
    print(f"loading config from {config_path}")
    if os.path.exists(config_path):
        with open(config_path, 'r') as f:
            data = json.load(f)
            dir_configs = data.get('directories', [])
            suffixes = data.get('suffixes', [])
    else:
        dir_configs = []
        suffixes = []
    return {
        'dir_configs': dir_configs,
        'suffixes': suffixes,
        'project_root': project_root,
    }


# Module-level config dict, loaded once on import
CONFIG = _load_config()


class NumpyEncoder(json.JSONEncoder):
    """JSONEncoder that knows how to serialise NumPy scalars / arrays."""

    def default(self, obj):
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.floating):
            return float(obj)
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        return super().default(obj)
