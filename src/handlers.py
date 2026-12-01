"""Event handlers: drawing, navigation, tab management, file save."""

import copy
import json
import os
import re

import numpy as np
from nicegui import ui
from PIL import Image, ImageDraw

from config import NumpyEncoder
from image_utils import load_image_data
from persistence import (
    clear_current_image_annotations,
    save_current_state,
)
from rendering import (
    load_image_for_tab,
    load_rgb_image_for_tab,
    load_and_process_image,
    update_svg,
    update_ui,
)
from state import TabState, state


# ---------------------------------------------------------------------------
# Tab refresh hook (registered by ui_layout)
# ---------------------------------------------------------------------------


def refresh_tabs_ui():
    if state.refresh_tabs_ui_fn:
        state.refresh_tabs_ui_fn()


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------


def handle_mouse(e):
    x, y = e.image_x, e.image_y

    if e.type == 'mousedown':
        if getattr(e, 'button', 0) != 0:  # ignore middle / right
            return
        state.current_path = [f'M {x} {y}']
        update_svg()

    elif e.type == 'mousemove':
        if getattr(e, 'buttons', 0) & 4:  # middle button held → panning
            state.current_path = []
            return
        if state.current_path:
            state.current_path.append(f'L {x} {y}')
            update_svg()

    elif e.type == 'mouseup':
        if getattr(e, 'button', 0) != 0:
            return
        if state.current_path:
            state.paths.append({
                'path': state.current_path,
                'width': state.stroke_width,
                'tool': state.tool,
            })
            state.current_path = []
            state.redo_stack = []
            update_svg()
            save_current_state()


def make_mouse_handler(tab_id):
    """Per-tab mouse handler that activates the tab on interaction."""
    def handler(e):
        state.active_tab_id = tab_id
        handle_mouse(e)
    return handler


def undo():
    if state.paths:
        state.redo_stack.append(state.paths.pop())
        update_svg()
        save_current_state()


def redo():
    if state.redo_stack:
        state.paths.append(state.redo_stack.pop())
        update_svg()
        save_current_state()


def import_prev_drawing():
    """Copy annotations from the previous file into the current one."""
    if state.current_index <= 0:
        ui.notify('No previous file to import from', type='warning')
        return
    prev_name = state.image_files[state.current_index - 1]
    prev_key = f'{state.current_dataset_name}::{prev_name}'
    cached = state.annotations_cache.get(prev_key)
    if not cached or not cached.get('paths'):
        ui.notify('No drawings found in previous file', type='info')
        return
    state.paths = copy.deepcopy(cached['paths'])
    state.redo_stack = []
    update_svg()
    save_current_state()
    ui.notify(
        f'Imported {len(state.paths)} stroke(s) from previous file', type='positive'
    )


# ---------------------------------------------------------------------------
# Mask-generation helpers (shared by save_annotations and reprocess_all_labels)
# ---------------------------------------------------------------------------

# Must mirror rendering._MAX_PROCESS_DIM so display-dim calculation is identical.
_RENDER_MAX_DIM = 2048


def _compute_display_dims(orig_h, orig_w):
    """Return the (disp_h, disp_w) that rendering produces for an image of this size.

    Mirrors the stride-downsampling logic in rendering.load_image_for_tab so that
    reprocessed masks use exactly the same coordinate space as live saves.
    """
    h, w = orig_h, orig_w
    if h > _RENDER_MAX_DIM or w > _RENDER_MAX_DIM:
        scale = min(_RENDER_MAX_DIM / h, _RENDER_MAX_DIM / w)
        new_h = int(h * scale)
        new_w = int(w * scale)
        stride_h = max(1, int(h / new_h))
        stride_w = max(1, int(w / new_w))
        disp_h = (h + stride_h - 1) // stride_h
        disp_w = (w + stride_w - 1) // stride_w
    else:
        disp_h, disp_w = h, w
    return disp_h, disp_w


def _build_mask(paths, orig_h, orig_w, disp_h, disp_w):
    """Rasterise a list of path dicts into a uint8 binary mask (0/1).

    This is the single authoritative place that converts stored SVG paths to
    pixel masks.  Both live saving and batch reprocessing call this function so
    any future fix here propagates to both code paths automatically.
    """
    scale_x = orig_w / disp_w if disp_w else 1.0
    scale_y = orig_h / disp_h if disp_h else 1.0

    mask = Image.new('L', (orig_w, orig_h), 0)
    draw = ImageDraw.Draw(mask)

    for p in paths:
        width = int(float(p.get('width', 10)) * ((scale_x + scale_y) / 2.0))
        width = max(1, width)

        tool = p.get('tool', 'brush')
        path_string = ' '.join(p['path'])
        coords = re.findall(r'([ML])\s+([\d\.]+)\s+([\d\.]+)', path_string)

        points = [
            (float(x_str) * scale_x, float(y_str) * scale_y)
            for _, x_str, y_str in coords
        ]

        if tool == 'fill':
            if len(points) >= 3:
                draw.polygon(points, fill=1, outline=1)
        elif len(points) > 1:
            fill_val = 1 if tool == 'brush' else 0
            draw.line(points, fill=fill_val, width=width, joint='curve')

    return (np.array(mask) > 0).astype(np.uint8)


# ---------------------------------------------------------------------------
# Save annotations to JSON + binary mask
# ---------------------------------------------------------------------------


async def reprocess_all_labels():
    """Re-generate every saved mask for the current dataset from its stored paths.

    For each image that has a ``label_<name>.json`` in the output directory:
    - reads the original input shape directly from the source ``.npy`` file
    - computes the canonical display dimensions (same logic as rendering)
    - calls ``_build_mask`` with the current correct rasterisation code
    - overwrites the ``.npy`` mask

    Because ALL mask logic lives in ``_build_mask``, any future fix to that
    function is applied to old labels simply by pressing this button again.
    The ``.json`` path files are never modified.
    """
    if not state.image_files or not state.input_dir or not state.output_dir:
        ui.notify('No dataset loaded', type='warning')
        return

    to_process = [
        base_name for base_name in state.image_files
        if os.path.exists(os.path.join(state.output_dir, f'label_{base_name}.json'))
    ]

    if not to_process:
        ui.notify('No saved labels found for this dataset', type='info')
        return

    with ui.dialog() as dlg, ui.card().classes('max-w-md'):
        ui.label(f'Reprocess {len(to_process)} label(s)?').classes('font-bold text-base')
        ui.label(
            'Re-generates every .npy mask from its stored .json paths using the '
            'current saving logic. Old .npy files are overwritten; .json files '
            'are untouched.'
        ).classes('text-sm text-gray-600')
        with ui.row().classes('mt-3 gap-2'):
            ui.button(
                'Reprocess All', on_click=lambda: dlg.submit('ok'),
            ).props('color=warning')
            ui.button('Cancel', on_click=lambda: dlg.submit('cancel')).props('flat')

    if await dlg != 'ok':
        return

    done = 0
    errors = 0
    for base_name in to_process:
        json_path = os.path.join(state.output_dir, f'{base_name}_annotated_label.json')
        npy_path  = os.path.join(state.output_dir, f'{base_name}_annotated_label.npy')

        try:
            with open(json_path, 'r') as f:
                paths = json.load(f)
        except Exception as e:
            print(f'reprocess: cannot read paths for {base_name}: {e}')
            errors += 1
            continue

        orig_shape = None
        for suffix in state.suffixes:
            for ext in ('.npy', '.npz'):
                candidate = os.path.join(state.input_dir, f'{base_name}{suffix}{ext}')
                if os.path.exists(candidate):
                    try:
                        arr = load_image_data(candidate)
                        if arr is not None:
                            orig_shape = arr.shape[:2]
                    except Exception:
                        pass
                    break
            if orig_shape is not None:
                break

        if orig_shape is None:
            print(f'reprocess: cannot determine input shape for {base_name}')
            errors += 1
            continue

        orig_h, orig_w = orig_shape
        disp_h, disp_w = _compute_display_dims(orig_h, orig_w)

        try:
            np.save(npy_path, _build_mask(paths, orig_h, orig_w, disp_h, disp_w))
            done += 1
            print(f'reprocess: {base_name} → ({orig_h}×{orig_w})')
        except Exception as e:
            print(f'reprocess: mask error for {base_name}: {e}')
            errors += 1

    msg = f'Reprocessed {done} label(s)'
    if errors:
        msg += f', {errors} error(s) — check console'
    ui.notify(msg, type='positive' if not errors else 'warning')


def save_annotations():
    if not state.output_dir or not state.current_image_name:
        ui.notify('No image loaded', type='warning')
        return

    os.makedirs(state.output_dir, exist_ok=True)

    # 1. Save JSON (round-trip for re-loading paths)
    label_path_json = os.path.join(
        state.output_dir, f'label_{state.current_image_name}.json'
    )
    with open(label_path_json, 'w') as f:
        json.dump(state.paths, f, cls=NumpyEncoder)

    # 2. Save binary mask via the shared _build_mask helper
    try:
        # --- determine original shape -----------------------------------------
        # Priority: (1) active tab's loaded array, (2) source file on disk,
        # (3) last known state values.  Using the source file as the primary
        # ground truth removes any dependency on potentially stale state.
        orig_shape = None

        active_tab = state.active_tab
        if active_tab is not None and active_tab.original_image_data is not None:
            orig_shape = active_tab.original_image_data.shape[:2]

        if orig_shape is None:
            for suffix in (state.suffixes or ['']):
                for ext in ('.npy', '.npz'):
                    candidate = os.path.join(
                        state.input_dir,
                        f'{state.current_image_name}{suffix}{ext}',
                    )
                    if os.path.exists(candidate):
                        try:
                            arr = load_image_data(candidate)
                            if arr is not None:
                                orig_shape = arr.shape[:2]
                        except Exception:
                            pass
                        break
                if orig_shape is not None:
                    break

        if orig_shape is None:
            orig_shape = (state.original_height, state.original_width)

        orig_h, orig_w = orig_shape

        # --- compute display dims deterministically ---------------------------
        # _compute_display_dims mirrors load_image_for_tab's stride logic, so
        # the scale factors here always match the coordinate space used when
        # the user was drawing -- no dependency on potentially stale
        # state.display_width / state.display_height.
        disp_h, disp_w = _compute_display_dims(orig_h, orig_w)

        label_path_npy = os.path.join(
            state.output_dir, f'label_{state.current_image_name}'
        )
        np.save(label_path_npy, _build_mask(state.paths, orig_h, orig_w, disp_h, disp_w))

        ui.notify(
            f'Saved {orig_h}\u00d7{orig_w} mask to {state.output_dir}', type='positive'
        )

    except Exception as e:
        ui.notify(f'Error saving mask: {e}', type='negative')


# ---------------------------------------------------------------------------
# Navigation
# ---------------------------------------------------------------------------


def sync_nav_input():
    state.nav_pending[0] = state.current_index + 1
    if state.nav_number_input:
        state.nav_number_input.set_value(state.nav_pending[0])


def nav_prev():
    if state.current_index > 0:
        save_current_state()
        state.current_index -= 1
        load_and_process_image()
        sync_nav_input()


def nav_next():
    if state.image_files and state.current_index < len(state.image_files) - 1:
        save_current_state()
        state.current_index += 1
        load_and_process_image()
        sync_nav_input()


def nav_to(value):
    if not state.image_files:
        return
    idx = max(0, min(len(state.image_files) - 1, int(value) - 1))
    if idx == state.current_index:
        return
    save_current_state()
    state.current_index = idx
    load_and_process_image()


# ---------------------------------------------------------------------------
# Active-tab attribute / colormap / contrast / brightness
# ---------------------------------------------------------------------------


def change_attribute(value):
    active_t = state.active_tab
    if active_t:
        active_t.suffix = value
        load_image_for_tab(active_t)
        update_ui()


def set_cmap(value):
    active_t = state.active_tab
    if active_t:
        active_t.cmap = value
        load_image_for_tab(active_t)
        update_ui()


def set_contrast(value):
    active_t = state.active_tab
    if active_t:
        active_t.contrast = value
        load_image_for_tab(active_t)
        update_ui()


def set_brightness(value):
    active_t = state.active_tab
    if active_t:
        active_t.brightness = value
        load_image_for_tab(active_t)
        update_ui()


# ---------------------------------------------------------------------------
# Zoom (applies to every tab simultaneously)
# ---------------------------------------------------------------------------


def set_zoom(value):
    for t in state.tabs:
        t.zoom_level = value
        if t.container_ref:
            t.container_ref.style(
                f'transform: scale({value}); transform-origin: top left;'
            )


def handle_wheel(e):
    """Zoom all panels on mouse-wheel over an image."""
    delta = e.args.get('deltaY', 0) if isinstance(e.args, dict) else 0
    step = -0.15 if delta > 0 else 0.15
    current = state.tabs[0].zoom_level if state.tabs else 1.0
    new_zoom = round(max(0.1, min(5.0, current + step)), 2)
    set_zoom(new_zoom)
    if state.zoom_slider:
        state.zoom_slider.set_value(new_zoom)


# ---------------------------------------------------------------------------
# Tab lifecycle
# ---------------------------------------------------------------------------


def add_new_tab():
    new_tab = TabState(suffix=state.suffixes[0] if state.suffixes else None)
    state.tabs.append(new_tab)
    state.active_tab_id = new_tab.id
    refresh_tabs_ui()
    load_image_for_tab(new_tab)
    update_ui()


def add_new_rgb_tab():
    new_tab = TabState(is_rgb=True)
    sfx = state.suffixes or []
    new_tab.rgb_suffixes = [
        sfx[0] if len(sfx) > 0 else None,
        sfx[1] if len(sfx) > 1 else None,
        None,
    ]
    state.tabs.append(new_tab)
    state.active_tab_id = new_tab.id
    refresh_tabs_ui()
    load_rgb_image_for_tab(new_tab)
    update_ui()


def close_tab(tab_id):
    if len(state.tabs) <= 1:
        ui.notify('Cannot close the last tab', type='warning')
        return
    state.tabs = [t for t in state.tabs if t.id != tab_id]
    if state.active_tab_id == tab_id:
        state.active_tab_id = state.tabs[0].id
    refresh_tabs_ui()
    update_ui()


async def clear_all_with_confirm():
    """Show a confirmation dialog and wipe all drawings on the current image."""
    if not state.current_image_name:
        ui.notify('No image loaded', type='warning')
        return
    if not state.paths and not state.redo_stack:
        ui.notify('Nothing to clear', type='info')
        return

    with ui.dialog() as dialog, ui.card():
        ui.label('Clear ALL drawings on this image?') \
            .classes('text-base font-bold')
        ui.label('This action cannot be undone.').classes('text-sm text-gray-600')
        with ui.row().classes('w-full justify-end gap-2 mt-2'):
            ui.button('Cancel', on_click=lambda: dialog.submit(False)) \
                .props('flat')
            ui.button('Clear', on_click=lambda: dialog.submit(True)) \
                .props('color=negative')

    confirmed = await dialog
    if not confirmed:
        return

    clear_current_image_annotations()
    update_svg()
    ui.notify('All drawings cleared', type='positive')


def set_active_tab(tab_id):
    state.active_tab_id = tab_id
    update_ui()
