"""Pure-function image helpers (no app state, no UI)."""

import base64
import io
import os
import re

import matplotlib.pyplot as plt
import numpy as np
from PIL import Image


def _natural_key(s):
    """Sort key that orders embedded numbers numerically (e.g. file_2 < file_10)."""
    return [int(c) if c.isdigit() else c.lower() for c in re.split(r'(\d+)', s)]


def scan_images(path, suffixes=None):
    """Scan a directory for ``.npy`` / ``.npz`` files.

    If ``suffixes`` is non-empty, files are grouped by base name (everything
    before the matching suffix) and the unique base names are returned.
    Otherwise the full file paths are returned.
    """
    if not os.path.exists(path):
        return []

    all_files = [f for f in os.listdir(path) if f.endswith('.npy') or f.endswith('.npz')]

    if not suffixes:
        return sorted([os.path.join(path, f) for f in all_files], key=_natural_key)

    base_names = set()
    for f in all_files:
        name_no_ext = os.path.splitext(f)[0]
        for suffix in suffixes:
            if name_no_ext.endswith(suffix):
                base = name_no_ext[:-len(suffix)]
                if base:
                    base_names.add(base)
                break

    return sorted(list(base_names), key=_natural_key)


def load_image_data(path):
    """Load a NumPy array from ``.npy`` (mmap'd) or ``.npz`` file."""
    if path.endswith('.npy'):
        return np.load(path, mmap_mode='r')
    if path.endswith('.npz'):
        with np.load(path) as data:
            key = data.files[0]
            return data[key]
    return None


def apply_colormap(image, cmap_name, contrast=1.0, brightness=0.0):
    """Apply a matplotlib colormap with contrast/brightness.

    Any non-finite pixels (NaN / +/-Inf) are forced to the *lowest* colormap
    value AFTER contrast/brightness are applied, so they never brighten when
    the user pushes the brightness slider up.
    """
    if image is None or image.size == 0:
        return Image.fromarray(np.zeros((100, 100, 3), dtype=np.uint8))

    arr = np.asarray(image, dtype=float)
    invalid_mask = ~np.isfinite(arr)

    # Use finite values only for min/max to avoid NaN propagation
    if invalid_mask.all():
        norm_image = np.zeros_like(arr)
    else:
        finite = arr[~invalid_mask]
        min_val, max_val = float(finite.min()), float(finite.max())
        if min_val == max_val:
            norm_image = np.zeros_like(arr)
        else:
            # Replace invalid pixels with min_val so the normalisation step is
            # well-defined; we pin them to 0 after contrast/brightness anyway.
            safe = np.where(invalid_mask, min_val, arr)
            norm_image = (safe - min_val) / (max_val - min_val)

    # contrast multiplier (~0.5–3.0); brightness shift (~-1..1)
    norm_image = (norm_image - 0.5) * contrast + 0.5 + brightness
    norm_image = np.clip(norm_image, 0, 1)

    # Force invalid pixels to the lowest colormap value regardless of sliders
    if invalid_mask.any():
        norm_image = np.where(invalid_mask, 0.0, norm_image)

    colormap = plt.get_cmap(cmap_name)
    colored_image = colormap(norm_image)[:, :, :3]
    return Image.fromarray((colored_image * 255).astype(np.uint8))


def numpy_to_base64(pil_img):
    """Encode a PIL image as a JPEG data URL (smaller payload than PNG)."""
    buffered = io.BytesIO()
    if pil_img.mode == 'RGBA':
        pil_img = pil_img.convert('RGB')
    pil_img.save(buffered, format='JPEG', quality=70)
    b64_string = base64.b64encode(buffered.getvalue()).decode()
    return f'data:image/jpeg;base64,{b64_string}'
