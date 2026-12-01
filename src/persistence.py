"""Per-dataset annotation persistence.

Each dataset's strokes are mirrored from the in-memory ``annotations_cache``
dict to a single ``annotations_<dataset>.json`` file at the project root.
There is no longer any session-state cache: window/tab layout, view settings
and the current image index are kept in memory only.
"""

import json
import os
import traceback
from datetime import datetime

from config import CONFIG, NumpyEncoder
from state import state


def get_annotations_file_path(dataset_name):
    """Returns the path for the dataset-specific annotations file."""
    sanitized = ''.join(x for x in dataset_name if x.isalnum() or x in ('-', '_'))
    return os.path.join(CONFIG['project_root'], f'annotations_{sanitized}.json')


def save_dataset_annotations():
    """Flush ``state.annotations_cache`` to the current dataset's JSON file."""
    if not state.current_dataset_name:
        return
    try:
        path = get_annotations_file_path(state.current_dataset_name)
        tmp = path + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(state.annotations_cache, f, cls=NumpyEncoder)
        os.replace(tmp, path)
    except Exception as e:
        print(f'Error saving annotations: {e}')
        traceback.print_exc()


def load_dataset_annotations(dataset_name):
    """Load ``annotations_<dataset>.json`` into ``state.annotations_cache``."""
    path = get_annotations_file_path(dataset_name)
    if not os.path.exists(path):
        state.annotations_cache = {}
        return
    try:
        with open(path, 'r') as f:
            state.annotations_cache = json.load(f)
    except Exception as e:
        print(f'Error loading annotations for {dataset_name}: {e}')
        state.annotations_cache = {}


def _current_key():
    return f'{state.current_dataset_name}::{state.current_image_name}'


def save_current_state():
    """Save the current image's strokes to the in-memory cache and disk."""
    if not (state.current_image_name and state.current_dataset_name):
        return
    key = _current_key()
    existing = state.annotations_cache.get(key, {})
    state.annotations_cache[key] = {
        'paths': state.paths.copy(),
        'redo_stack': state.redo_stack.copy(),
        'last_visited': existing.get('last_visited'),
    }
    save_dataset_annotations()


def clear_current_image_annotations():
    """Wipe all strokes/redo for the current image and persist."""
    state.paths = []
    state.redo_stack = []
    state.current_path = []
    save_current_state()


def mark_image_visited():
    """Stamp the current image with ``last_visited = now`` and persist."""
    if not (state.current_image_name and state.current_dataset_name):
        return
    key = _current_key()
    entry = state.annotations_cache.get(key) or {
        'paths': state.paths.copy(),
        'redo_stack': state.redo_stack.copy(),
    }
    entry['last_visited'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    state.annotations_cache[key] = entry
    save_dataset_annotations()


def get_current_last_visited():
    """Return the ``last_visited`` string for the current image, or ``None``."""
    if not (state.current_image_name and state.current_dataset_name):
        return None
    entry = state.annotations_cache.get(_current_key())
    return entry.get('last_visited') if entry else None
