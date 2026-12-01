"""Image loading + on-screen rendering (display strings, SVG overlay)."""

import json
import os

import numpy as np
from PIL import Image, ImageColor

from image_utils import (
    apply_colormap,
    load_image_data,
    numpy_to_base64,
)
from persistence import get_current_last_visited, mark_image_visited
from state import state

# ---------------------------------------------------------------------------
# Per-tab image loading
# ---------------------------------------------------------------------------

_MAX_PROCESS_DIM = 2048
_MAX_DISPLAY_DIM = 4096
_RGB_MAX_DIM = 2048


def _resolve_attribute_path(base_name, suffix):
    """Return path to ``<base><suffix>.npy`` or ``.npz`` (or ``None``)."""
    base_path = os.path.join(state.input_dir, f'{base_name}{suffix}')
    if os.path.exists(base_path + '.npy'):
        return base_path + '.npy'
    if os.path.exists(base_path + '.npz'):
        return base_path + '.npz'
    return None


def load_rgb_image_for_tab(tab):
    """Load up to 3 attribute suffixes and blend them as R/G/B channels."""
    if not state.image_files:
        return

    base_name = state.image_files[state.current_index]
    channels = []
    for suffix in tab.rgb_suffixes:
        if not suffix:
            channels.append(None)
            continue

        path = _resolve_attribute_path(base_name, suffix)
        if not path:
            channels.append(None)
            continue

        try:
            raw = load_image_data(path)
            arr = np.asarray(raw, dtype=float)
            invalid = ~np.isfinite(arr)

            if invalid.all():
                norm = np.zeros_like(arr)
            else:
                finite = arr[~invalid]
                mn, mx = float(finite.min()), float(finite.max())
                if mn == mx:
                    norm = np.zeros_like(arr)
                else:
                    safe = np.where(invalid, mn, arr)
                    norm = (safe - mn) / (mx - mn)

            norm = (norm - 0.5) * tab.contrast + 0.5 + tab.brightness
            norm = np.clip(norm, 0, 1)
            # Keep NaN pixels black regardless of brightness/contrast
            if invalid.any():
                norm = np.where(invalid, 0.0, norm)
            channels.append((norm * 255).astype(np.uint8))
        except Exception as e:
            print(f'Error loading RGB channel {suffix}: {e}')
            channels.append(None)

    if all(c is None for c in channels):
        tab.display_image_base64 = None
        return

    ref = next(c for c in channels if c is not None)
    h, w = ref.shape

    # Downsample if too large
    if h > _RGB_MAX_DIM or w > _RGB_MAX_DIM:
        scale = min(_RGB_MAX_DIM / h, _RGB_MAX_DIM / w)
        sh = max(1, int(h / (h * scale)))
        sw = max(1, int(w / (w * scale)))
        channels = [c[::sh, ::sw] if c is not None else None for c in channels]
        ref = next(c for c in channels if c is not None)
        h, w = ref.shape

    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    for i, ch in enumerate(channels):
        if ch is not None:
            rgb[:, :, i] = ch

    tab.display_image_base64 = numpy_to_base64(Image.fromarray(rgb))


def load_image_for_tab(tab):
    """Load and process the image array for a single tab."""
    if tab.is_rgb:
        load_rgb_image_for_tab(tab)
        return

    if not state.image_files:
        return

    # Resolve full file path
    if state.suffixes and tab.suffix:
        base_name = state.image_files[state.current_index]
        path = _resolve_attribute_path(base_name, tab.suffix)
        if not path:
            tab.display_image_base64 = None
            return
    else:
        path = state.image_files[state.current_index]

    try:
        data = load_image_data(path)
        if data is None:
            raise ValueError(f'Could not load data from {path}')
        tab.original_image_data = data

        if tab.id == state.active_tab_id:
            state.original_height, state.original_width = tab.original_image_data.shape[:2]
    except Exception as e:
        print(f'Error loading image for tab {tab.id}: {e}')
        return

    tab.processed_image_data = tab.original_image_data
    display_data = tab.processed_image_data

    # Stride-downsample huge arrays before colormapping
    h, w = display_data.shape
    if h > _MAX_PROCESS_DIM or w > _MAX_PROCESS_DIM:
        scale = min(_MAX_PROCESS_DIM / h, _MAX_PROCESS_DIM / w)
        new_h, new_w = int(h * scale), int(w * scale)
        stride_h = max(1, int(h / new_h))
        stride_w = max(1, int(w / new_w))
        display_data = display_data[::stride_h, ::stride_w]

    base_image_pil = apply_colormap(display_data, tab.cmap, tab.contrast, tab.brightness)

    if base_image_pil.width > _MAX_DISPLAY_DIM or base_image_pil.height > _MAX_DISPLAY_DIM:
        base_image_pil.thumbnail((_MAX_DISPLAY_DIM, _MAX_DISPLAY_DIM))

    tab.display_image_base64 = numpy_to_base64(base_image_pil)

    if tab.id == state.active_tab_id:
        state.display_width = base_image_pil.width
        state.display_height = base_image_pil.height


# ---------------------------------------------------------------------------
# Annotations & top-level orchestration
# ---------------------------------------------------------------------------


def load_annotations():
    """Load annotations for the current image (shared across tabs)."""
    if not state.image_files:
        return

    state.paths = []
    state.redo_stack = []

    base_name = state.image_files[state.current_index]
    state.current_image_name = base_name

    cache_key = f'{state.current_dataset_name}::{state.current_image_name}'

    if cache_key in state.annotations_cache:
        cached = state.annotations_cache[cache_key]
        state.paths = cached['paths'].copy()
        state.redo_stack = cached['redo_stack'].copy()
        print(f'DEBUG: Loaded from cache for {cache_key}')
        return

    if state.output_dir:
        label_path_json = os.path.join(
            state.output_dir, f'label_{state.current_image_name}.json'
        )
        if os.path.exists(label_path_json):
            try:
                with open(label_path_json, 'r') as f:
                    loaded_paths = json.load(f)
                for p in loaded_paths:
                    if isinstance(p, dict) and 'path' in p:
                        state.paths.append({
                            'path': p['path'],
                            'width': p.get('width', 10),
                            'tool': p.get('tool', 'brush'),
                        })
            except Exception as e:
                print(f'Error loading annotations: {e}')


def load_and_process_image():
    """Reload annotations and image data for every tab, then refresh UI."""
    if not state.image_files:
        return

    load_annotations()
    # Snapshot the prior visit time so the header can show "last visited BEFORE now"
    state.previous_visit = get_current_last_visited()
    mark_image_visited()

    for tab in state.tabs:
        load_image_for_tab(tab)

    update_ui()


# ---------------------------------------------------------------------------
# UI sync helpers
# ---------------------------------------------------------------------------


def update_ui():
    """Push current image / annotations to all tab widgets and the sidebar."""
    print(f'DEBUG: update_ui() called. Active Tab: {state.active_tab_id}')

    for tab in state.tabs:
        if not tab.image_ref:
            continue
        if tab.display_image_base64:
            tab.image_ref.set_source(tab.display_image_base64)
            tab.image_ref.style(
                f'width: {state.original_width}px; height: {state.original_height}px;'
            )
        else:
            tab.image_ref.set_source('')
            tab.image_ref.set_content('')

    active_t = state.active_tab
    if active_t:
        if state.cmap_select:
            state.cmap_select.value = active_t.cmap
        if state.contrast_slider:
            state.contrast_slider.value = active_t.contrast
        if state.brightness_slider:
            state.brightness_slider.value = active_t.brightness

    if state.info_label:
        state.info_label.set_text(
            f'Image {state.current_index + 1}/{len(state.image_files)}: '
            f'{state.current_image_name}'
        )

    if state.visited_label:
        if state.previous_visit:
            state.visited_label.set_text(f'● Last visited: {state.previous_visit}')
            state.visited_label.style('color: #86efac;')  # green
        else:
            state.visited_label.set_text('○ First visit')
            state.visited_label.style('color: #9ca3af;')  # gray

    update_svg()


def _render_path(p, color):
    d = ' '.join(p['path'])
    if p.get('tool') == 'fill':
        # Auto-close the shape and fill its interior; ignore stroke width.
        return f'<path d="{d} Z" fill="{color}" stroke="none" />'
    width = p.get('width', 10)
    return (
        f'<path d="{d}" stroke="{color}" stroke-width="{width}" '
        f'fill="none" stroke-linecap="round" stroke-linejoin="round" />'
    )


def update_svg():
    """Build the SVG overlay (brush strokes + eraser masks) for all tabs."""
    all_paths = state.paths.copy()
    if state.current_path:
        all_paths.append({
            'path': state.current_path,
            'width': state.stroke_width,
            'tool': state.tool,
        })

    if not all_paths:
        for tab in state.tabs:
            if tab.image_ref:
                tab.image_ref.set_content('')
        return

    # Group into runs of (brushes-so-far, erasers-after-them)
    ops = []
    current_brushes, current_erasers = [], []
    for p in all_paths:
        tool = p.get('tool', 'brush')
        if tool == 'eraser':
            current_erasers.append(p)
        else:  # 'brush' or 'fill'
            if current_erasers:
                ops.append((current_brushes, current_erasers))
                current_brushes, current_erasers = [], []
            current_brushes.append(p)
    ops.append((current_brushes, current_erasers))

    try:
        r, g, b = ImageColor.getrgb(state.brush_color)
        brush_color = f'rgba({r},{g},{b},{state.opacity})'
    except Exception:
        brush_color = state.brush_color

    defs = '<defs>'
    body = ''
    mask_counter = 0

    for brushes, erasers in ops:
        for p in brushes:
            body += _render_path(p, brush_color)

        if erasers:
            mask_id = f'mask-{mask_counter}'
            mask_counter += 1
            mask_def = f'<mask id="{mask_id}" maskUnits="userSpaceOnUse">'
            mask_def += (
                f'<rect x="0" y="0" width="{state.original_width}" '
                f'height="{state.original_height}" fill="white" />'
            )
            for p in erasers:
                mask_def += _render_path(p, 'black')
            mask_def += '</mask>'
            defs += mask_def
            body = f'<g mask="url(#{mask_id})">{body}</g>'

    defs += '</defs>'
    final_content = defs + body

    for tab in state.tabs:
        if tab.image_ref:
            tab.image_ref.set_content(final_content)
