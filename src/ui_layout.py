"""NiceGUI page layout: header, sidebar controls and per-tab image panels."""

import os

from nicegui import ui

from config import CONFIG
from handlers import (
    add_new_rgb_tab,
    add_new_tab,
    clear_all_with_confirm,
    close_tab,
    reprocess_all_labels,
    handle_wheel,
    import_prev_drawing,
    make_mouse_handler,
    nav_next,
    nav_prev,
    nav_to,
    redo,
    refresh_tabs_ui,
    save_annotations,
    set_active_tab,
    set_brightness,
    set_cmap,
    set_contrast,
    set_zoom,
    undo,
)
from persistence import (
    load_dataset_annotations,
    save_dataset_annotations,
)
from rendering import (
    load_and_process_image,
    load_image_for_tab,
    load_rgb_image_for_tab,
    update_svg,
    update_ui,
)
from state import TabState, state


# ---------------------------------------------------------------------------
# Client-side panning JS (middle-mouse drag, syncs all panels)
# ---------------------------------------------------------------------------

_PAN_JS = """
(function() {
    if (window._panListenersAttached) return;
    window._panListenersAttached = true;

    var panning = false;
    var panStartX = 0, panStartY = 0;
    var panScrollStarts = [];

    function getScrollContainers() {
        return Array.from(
            document.querySelectorAll('.img-scroll-area .q-scrollarea__container')
        );
    }

    document.addEventListener('mousedown', function(e) {
        if (e.button !== 1) return;
        e.preventDefault();
        panning = true;
        panStartX = e.clientX;
        panStartY = e.clientY;
        panScrollStarts = getScrollContainers().map(function(el) {
            return { el: el, left: el.scrollLeft, top: el.scrollTop };
        });
        document.body.style.cursor = 'grabbing';
    }, { passive: false });

    document.addEventListener('mousemove', function(e) {
        if (!panning) return;
        var dx = panStartX - e.clientX;
        var dy = panStartY - e.clientY;
        panScrollStarts.forEach(function(s) {
            s.el.scrollLeft = s.left + dx;
            s.el.scrollTop  = s.top  + dy;
        });
    });

    document.addEventListener('mouseup', function(e) {
        if (e.button !== 1) return;
        panning = false;
        document.body.style.cursor = '';
    });

    document.addEventListener('auxclick', function(e) {
        if (e.button === 1) e.preventDefault();
    }, { passive: false });

    // Prevent default page-scroll on wheel over image panels
    document.addEventListener('wheel', function(e) {
        if (e.target.closest('.img-scroll-area')) {
            e.preventDefault();
        }
    }, { passive: false });
})();
"""


# ---------------------------------------------------------------------------
# Per-tab panel
# ---------------------------------------------------------------------------


def _build_tab_panel(tab):
    """Build one vertical tab card for the side-by-side layout."""
    is_active = tab.id == state.active_tab_id
    header_bg = '#dbeafe' if is_active else '#e5e7eb'
    border_col = '#3b82f6' if is_active else '#9ca3af'

    with ui.column().classes('flex-1 h-full overflow-hidden') \
            .style('min-width: 220px; border-right: 1px solid #374151;'):

        # --- Header row ---
        with ui.row().classes('w-full items-center px-2 py-1 gap-1 shrink-0 flex-wrap') \
                .style(
                    f'background: {header_bg}; '
                    f'border-bottom: 2px solid {border_col}; cursor: pointer;'
                ) \
                .on('click', lambda _, tid=tab.id: set_active_tab(tid)):

            if tab.is_rgb:
                _build_rgb_header(tab)
            else:
                _build_attribute_header(tab)

            if len(state.tabs) > 1:
                ui.button(
                    icon='close',
                    on_click=lambda _, tid=tab.id: close_tab(tid),
                ).props('flat round dense size=xs color=negative').on('click.stop')

        # --- Image / scroll area ---
        with ui.scroll_area().classes('flex-grow w-full img-scroll-area'):
            with ui.element('div').classes('select-none p-2') as container:
                tab.container_ref = container
                if tab.zoom_level != 1.0:
                    container.style(
                        f'transform: scale({tab.zoom_level}); transform-origin: top left;'
                    )

                tab.image_ref = ui.interactive_image(
                    '',
                    on_mouse=make_mouse_handler(tab.id),
                    events=['mousedown', 'mouseup', 'mousemove'],
                    cross=True,
                    sanitize=False,
                ).style('cursor: crosshair; touch-action: none;') \
                 .classes('select-none') \
                 .props('draggable="false"') \
                 .on('dragstart.prevent') \
                 .on('contextmenu.prevent') \
                 .on('wheel', handle_wheel, ['deltaY'])

                if tab.display_image_base64:
                    tab.image_ref.set_source(tab.display_image_base64)
                    if state.original_width and state.original_height:
                        tab.image_ref.style(
                            f'width: {state.original_width}px; '
                            f'height: {state.original_height}px;'
                        )


def _build_rgb_header(tab):
    ui.label('RGB').classes('font-bold text-sm shrink-0').style('color: #7c3aed;')

    _CH_COLORS = ['#dc2626', '#16a34a', '#2563eb']
    _CH_NAMES = ['R', 'G', 'B']
    _NONE_OPT = '—'
    _sfx_opts = [_NONE_OPT] + (state.suffixes or [])

    for _i in range(3):
        def _on_rgb(e, t=tab, idx=_i, _none=_NONE_OPT):
            t.rgb_suffixes[idx] = None if e.value == _none else e.value
            load_rgb_image_for_tab(t)
            update_ui()

        _raw = tab.rgb_suffixes[_i]
        if _raw not in (state.suffixes or []):
            tab.rgb_suffixes[_i] = None
            _raw = None
        _cur = _raw if _raw else _NONE_OPT
        ui.select(
            _sfx_opts,
            value=_cur,
            label=_CH_NAMES[_i],
            on_change=_on_rgb,
        ).props('dense outlined') \
         .style(f'min-width:80px; max-width:110px; color:{_CH_COLORS[_i]};') \
         .on('click.stop')


def _build_attribute_header(tab):
    label = tab.suffix if tab.suffix else 'Base'
    ui.label(label).classes('font-bold text-sm flex-grow truncate')

    if not state.suffixes:
        return

    def _on_attr(e, t=tab):
        t.suffix = e.value
        load_image_for_tab(t)
        update_ui()

    if tab.suffix not in state.suffixes:
        tab.suffix = state.suffixes[0]

    ui.select(
        state.suffixes,
        value=tab.suffix,
        on_change=_on_attr,
    ).props('dense outlined').style('min-width:90px; max-width:130px;') \
     .on('click.stop')


@ui.refreshable
def render_tabs_area():
    if not state.active_tab_id and state.tabs:
        state.active_tab_id = state.tabs[0].id

    with ui.row().classes('w-full h-full gap-0 p-0 overflow-auto'):
        for tab in state.tabs:
            _build_tab_panel(tab)

    # Trigger SVG update so drawings re-appear after a refresh
    ui.timer(0.1, update_svg, once=True)


# ---------------------------------------------------------------------------
# Dataset loading (sidebar callback)
# ---------------------------------------------------------------------------


def _make_load_dataset(dir_options):
    def load_dataset(name):
        print(f'DEBUG: load_dataset called for {name}')
        if not name or name not in dir_options:
            return

        is_reloading_active = name == state.current_dataset_name

        # Flush previous dataset's annotations before switching
        if state.current_dataset_name and not is_reloading_active:
            save_dataset_annotations()

        cfg = dir_options[name]
        state.current_dataset_name = name
        state.input_dir = os.path.join(CONFIG['project_root'], cfg['input'])
        state.output_dir = os.path.join(CONFIG['project_root'], cfg['output'])

        load_dataset_annotations(name)
        state.suffixes = CONFIG['suffixes']

        # Initialise tabs if none exist yet
        if not state.tabs:
            initial_suffix = state.suffixes[0] if state.suffixes else None
            state.tabs.append(TabState(suffix=initial_suffix))
            state.active_tab_id = state.tabs[0].id
            refresh_tabs_ui()

        from image_utils import scan_images
        state.image_files = scan_images(state.input_dir, state.suffixes)

        if not state.image_files:
            ui.notify(
                f'No files found in {state.input_dir} matching suffixes',
                type='warning',
            )
            return

        if not is_reloading_active:
            state.current_index = 0

        load_and_process_image()

    return load_dataset


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------


def _build_sidebar(load_dataset, dir_options, initial_value):
    with ui.column().classes(
        'w-80 p-4 bg-gray-100 space-y-4 overflow-y-auto h-full border-r'
    ):
        _build_dataset_card(load_dataset, dir_options, initial_value)
        _build_tools_card()
        _build_visualization_card()
        _build_actions_card()


def _build_dataset_card(load_dataset, dir_options, initial_value):
    with ui.card().classes('w-full'):
        ui.label('Dataset').classes('font-bold')

        ui.select(
            options=list(dir_options.keys()),
            label='Select Dataset',
            value=initial_value,
            on_change=lambda e: load_dataset(e.value),
        ).classes('w-full')

        ui.separator().classes('my-2')
        ui.label('Windows').classes('font-bold text-sm')
        with ui.row().classes('w-full gap-1'):
            ui.button('Add View', on_click=add_new_tab, icon='add') \
                .props('flat dense').classes('flex-grow')
            ui.button('Add RGB', on_click=add_new_rgb_tab, icon='palette') \
                .props('flat dense color=purple').classes('flex-grow')


def _build_tools_card():
    with ui.card().classes('w-full'):
        ui.label('Tools').classes('font-bold')

        size_slider = None

        def set_tool(t):
            state.tool = t
            # 'fill' uses the brush size; only the eraser keeps its own size
            state.stroke_width = state.eraser_size if t == 'eraser' else state.brush_size
            if size_slider:
                size_slider.set_value(state.stroke_width)

        with ui.row():
            ui.radio(
                ['brush', 'eraser', 'fill'],
                value=state.tool,
                on_change=lambda e: set_tool(e.value),
            ).props('inline')

        ui.label('Color (Brush Only)')
        ui.color_input(
            value=state.brush_color,
            on_change=lambda e: (
                setattr(state, 'brush_color', e.value),
                update_svg(),
            ),
        )

        ui.label('Opacity (Global)')
        ui.slider(
            min=0.1, max=1.0, value=state.opacity, step=0.1,
            on_change=lambda e: (
                setattr(state, 'opacity', e.value),
                update_svg(),
            ),
        )

        ui.label('Size')

        def update_size(val):
            state.stroke_width = val
            if state.tool == 'eraser':
                state.eraser_size = val
            else:  # 'brush' or 'fill' both share brush size
                state.brush_size = val

        size_slider = ui.slider(
            min=1, max=100, value=state.stroke_width, step=1,
            on_change=lambda e: update_size(e.value),
        )


def _build_visualization_card():
    with ui.card().classes('w-full'):
        ui.label('Visualization (Active Tab)').classes('font-bold')

        state.cmap_select = ui.select(
            ['gray', 'viridis', 'seismic', 'plasma', 'magma'],
            value='gray',
            label='Colormap',
            on_change=lambda e: set_cmap(e.value),
        )

        ui.label('Contrast')
        state.contrast_slider = ui.slider(
            min=0.5, max=3.0, value=1.0, step=0.1,
            on_change=lambda e: set_contrast(e.value),
        )

        ui.label('Brightness')
        state.brightness_slider = ui.slider(
            min=-1.0, max=1.0, value=0.0, step=0.1,
            on_change=lambda e: set_brightness(e.value),
        )

        ui.separator().classes('my-1')
        ui.label('Zoom (All Views)').classes('text-sm text-gray-600')
        state.zoom_slider = ui.slider(
            min=0.1, max=5.0, value=1.0, step=0.1,
            on_change=lambda e: set_zoom(e.value),
        ).classes('w-full')


def _build_actions_card():
    with ui.card().classes('w-full'):
        ui.label('Actions').classes('font-bold')

        with ui.row().classes('w-full items-center gap-1'):
            ui.button(icon='undo', on_click=undo) \
                .props('flat dense').tooltip('Undo').classes('flex-grow')
            ui.button(icon='redo', on_click=redo) \
                .props('flat dense').tooltip('Redo').classes('flex-grow')

        ui.button(
            'Import Prev Drawing', on_click=import_prev_drawing, icon='content_copy',
        ).props('flat dense').classes('w-full text-xs') \
         .tooltip('Copy annotations from the previous file into this one')

        ui.button(
            'Clear All', on_click=clear_all_with_confirm, icon='delete_sweep',
        ).props('flat dense color=negative').classes('w-full text-xs') \
         .tooltip('Remove every drawing on this image (with confirmation)')

        ui.button(
            'Reprocess Labels', on_click=reprocess_all_labels, icon='refresh',
        ).props('flat dense color=warning').classes('w-full text-xs') \
         .tooltip('Re-generate all .npy masks from stored .json paths using the current save logic')

        with ui.row().classes('w-full items-center gap-1'):
            ui.button(icon='chevron_left', on_click=nav_prev) \
                .props('flat dense').classes('shrink-0')

            state.nav_pending[0] = state.current_index + 1
            state.nav_number_input = ui.number(
                value=state.current_index + 1,
                min=1,
                max=max(len(state.image_files), 1),
                step=1,
                format='%d',
                on_change=lambda e: state.nav_pending.__setitem__(0, int(e.value)) if e.value else None,
            ).props('dense outlined').classes('flex-grow').style('min-width:0')
            state.nav_number_input.on(
                'keydown.enter', lambda _: nav_to(state.nav_pending[0])
            )

            ui.button(icon='chevron_right', on_click=nav_next) \
                .props('flat dense').classes('shrink-0')

        ui.button('Save', on_click=save_annotations) \
            .classes('w-full mt-2 bg-green-600 text-white')


# ---------------------------------------------------------------------------
# Header + page wiring
# ---------------------------------------------------------------------------


def register_index_page():
    """Register the ``/`` route. Called once from app.py."""

    @ui.page('/')
    async def index():
        ui.colors(primary='#555')

        with ui.header().classes(
            'bg-gray-800 p-2 text-white flex items-center justify-between'
        ):
            ui.label('Seismic Annotator V2').classes('text-xl font-bold')
            with ui.row().classes('items-center gap-4'):
                state.info_label = ui.label('No Image Loaded')
                state.visited_label = ui.label('') \
                    .classes('text-sm').style('color: #9ca3af;')

        with ui.column().classes('w-full h-screen no-wrap p-0 m-0'):
            with ui.row().classes('w-full flex-grow no-wrap overflow-hidden'):

                dir_options = {cfg['name']: cfg for cfg in CONFIG['dir_configs']}
                load_dataset = _make_load_dataset(dir_options)

                # Determine initial selection
                if state.current_dataset_name and state.current_dataset_name in dir_options:
                    initial_value = state.current_dataset_name
                elif dir_options:
                    initial_value = next(iter(dir_options))
                else:
                    initial_value = None

                _build_sidebar(load_dataset, dir_options, initial_value)

                # Main canvas area
                with ui.column().classes(
                    'flex-grow h-full relative overflow-hidden bg-gray-500'
                ):
                    state.refresh_tabs_ui_fn = render_tabs_area.refresh
                    render_tabs_area()

        ui.run_javascript(_PAN_JS)

        if initial_value:
            ui.timer(0, lambda: load_dataset(initial_value), once=True)
"""NiceGUI page layout: header, sidebar controls and per-tab image panels."""

import os

from nicegui import ui

from config import CONFIG
from handlers import (
    add_new_rgb_tab,
    add_new_tab,
    clear_all_with_confirm,
    close_tab,
    reprocess_all_labels,
    handle_wheel,
    import_prev_drawing,
    make_mouse_handler,
    nav_next,
    nav_prev,
    nav_to,
    redo,
    refresh_tabs_ui,
    save_annotations,
    set_active_tab,
    set_brightness,
    set_cmap,
    set_contrast,
    set_zoom,
    undo,
)
from persistence import (
    load_dataset_annotations,
    save_dataset_annotations,
)
from rendering import (
    load_and_process_image,
    load_image_for_tab,
    load_rgb_image_for_tab,
    update_svg,
    update_ui,
)
from state import TabState, state


# ---------------------------------------------------------------------------
# Client-side panning JS (middle-mouse drag, syncs all panels)
# ---------------------------------------------------------------------------

_PAN_JS = """
(function() {
    if (window._panListenersAttached) return;
    window._panListenersAttached = true;

    var panning = false;
    var panStartX = 0, panStartY = 0;
    var panScrollStarts = [];

    function getScrollContainers() {
        return Array.from(
            document.querySelectorAll('.img-scroll-area .q-scrollarea__container')
        );
    }

    document.addEventListener('mousedown', function(e) {
        if (e.button !== 1) return;
        e.preventDefault();
        panning = true;
        panStartX = e.clientX;
        panStartY = e.clientY;
        panScrollStarts = getScrollContainers().map(function(el) {
            return { el: el, left: el.scrollLeft, top: el.scrollTop };
        });
        document.body.style.cursor = 'grabbing';
    }, { passive: false });

    document.addEventListener('mousemove', function(e) {
        if (!panning) return;
        var dx = panStartX - e.clientX;
        var dy = panStartY - e.clientY;
        panScrollStarts.forEach(function(s) {
            s.el.scrollLeft = s.left + dx;
            s.el.scrollTop  = s.top  + dy;
        });
    });

    document.addEventListener('mouseup', function(e) {
        if (e.button !== 1) return;
        panning = false;
        document.body.style.cursor = '';
    });

    document.addEventListener('auxclick', function(e) {
        if (e.button === 1) e.preventDefault();
    }, { passive: false });

    // Prevent default page-scroll on wheel over image panels
    document.addEventListener('wheel', function(e) {
        if (e.target.closest('.img-scroll-area')) {
            e.preventDefault();
        }
    }, { passive: false });
})();
"""


# ---------------------------------------------------------------------------
# Per-tab panel
# ---------------------------------------------------------------------------


def _build_tab_panel(tab):
    """Build one vertical tab card for the side-by-side layout."""
    is_active = tab.id == state.active_tab_id
    header_bg = '#dbeafe' if is_active else '#e5e7eb'
    border_col = '#3b82f6' if is_active else '#9ca3af'

    with ui.column().classes('flex-1 h-full overflow-hidden') \
            .style('min-width: 220px; border-right: 1px solid #374151;'):

        # --- Header row ---
        with ui.row().classes('w-full items-center px-2 py-1 gap-1 shrink-0 flex-wrap') \
                .style(
                    f'background: {header_bg}; '
                    f'border-bottom: 2px solid {border_col}; cursor: pointer;'
                ) \
                .on('click', lambda _, tid=tab.id: set_active_tab(tid)):

            if tab.is_rgb:
                _build_rgb_header(tab)
            else:
                _build_attribute_header(tab)

            if len(state.tabs) > 1:
                ui.button(
                    icon='close',
                    on_click=lambda _, tid=tab.id: close_tab(tid),
                ).props('flat round dense size=xs color=negative').on('click.stop')

        # --- Image / scroll area ---
        with ui.scroll_area().classes('flex-grow w-full img-scroll-area'):
            with ui.element('div').classes('select-none p-2') as container:
                tab.container_ref = container
                if tab.zoom_level != 1.0:
                    container.style(
                        f'transform: scale({tab.zoom_level}); transform-origin: top left;'
                    )

                tab.image_ref = ui.interactive_image(
                    '',
                    on_mouse=make_mouse_handler(tab.id),
                    events=['mousedown', 'mouseup', 'mousemove'],
                    cross=True,
                    sanitize=False,
                ).style('cursor: crosshair; touch-action: none;') \
                 .classes('select-none') \
                 .props('draggable="false"') \
                 .on('dragstart.prevent') \
                 .on('contextmenu.prevent') \
                 .on('wheel', handle_wheel, ['deltaY'])

                if tab.display_image_base64:
                    tab.image_ref.set_source(tab.display_image_base64)
                    if state.original_width and state.original_height:
                        tab.image_ref.style(
                            f'width: {state.original_width}px; '
                            f'height: {state.original_height}px;'
                        )


def _build_rgb_header(tab):
    ui.label('RGB').classes('font-bold text-sm shrink-0').style('color: #7c3aed;')

    _CH_COLORS = ['#dc2626', '#16a34a', '#2563eb']
    _CH_NAMES = ['R', 'G', 'B']
    _NONE_OPT = '—'
    _sfx_opts = [_NONE_OPT] + (state.suffixes or [])

    for _i in range(3):
        def _on_rgb(e, t=tab, idx=_i, _none=_NONE_OPT):
            t.rgb_suffixes[idx] = None if e.value == _none else e.value
            load_rgb_image_for_tab(t)
            update_ui()

        _raw = tab.rgb_suffixes[_i]
        if _raw not in (state.suffixes or []):
            tab.rgb_suffixes[_i] = None
            _raw = None
        _cur = _raw if _raw else _NONE_OPT
        ui.select(
            _sfx_opts,
            value=_cur,
            label=_CH_NAMES[_i],
            on_change=_on_rgb,
        ).props('dense outlined') \
         .style(f'min-width:80px; max-width:110px; color:{_CH_COLORS[_i]};') \
         .on('click.stop')


def _build_attribute_header(tab):
    label = tab.suffix if tab.suffix else 'Base'
    ui.label(label).classes('font-bold text-sm flex-grow truncate')

    if not state.suffixes:
        return

    def _on_attr(e, t=tab):
        t.suffix = e.value
        load_image_for_tab(t)
        update_ui()

    if tab.suffix not in state.suffixes:
        tab.suffix = state.suffixes[0]

    ui.select(
        state.suffixes,
        value=tab.suffix,
        on_change=_on_attr,
    ).props('dense outlined').style('min-width:90px; max-width:130px;') \
     .on('click.stop')


@ui.refreshable
def render_tabs_area():
    if not state.active_tab_id and state.tabs:
        state.active_tab_id = state.tabs[0].id

    with ui.row().classes('w-full h-full gap-0 p-0 overflow-auto'):
        for tab in state.tabs:
            _build_tab_panel(tab)

    # Trigger SVG update so drawings re-appear after a refresh
    ui.timer(0.1, update_svg, once=True)


# ---------------------------------------------------------------------------
# Dataset loading (sidebar callback)
# ---------------------------------------------------------------------------


def _make_load_dataset(dir_options):
    def load_dataset(name):
        print(f'DEBUG: load_dataset called for {name}')
        if not name or name not in dir_options:
            return

        is_reloading_active = name == state.current_dataset_name

        # Flush previous dataset's annotations before switching
        if state.current_dataset_name and not is_reloading_active:
            save_dataset_annotations()

        cfg = dir_options[name]
        state.current_dataset_name = name
        state.input_dir = os.path.join(CONFIG['project_root'], cfg['input'])
        state.output_dir = os.path.join(CONFIG['project_root'], cfg['output'])

        load_dataset_annotations(name)
        state.suffixes = CONFIG['suffixes']

        # Initialise tabs if none exist yet
        if not state.tabs:
            initial_suffix = state.suffixes[0] if state.suffixes else None
            state.tabs.append(TabState(suffix=initial_suffix))
            state.active_tab_id = state.tabs[0].id
            refresh_tabs_ui()

        from image_utils import scan_images
        state.image_files = scan_images(state.input_dir, state.suffixes)

        if not state.image_files:
            ui.notify(
                f'No files found in {state.input_dir} matching suffixes',
                type='warning',
            )
            return

        if not is_reloading_active:
            state.current_index = 0

        load_and_process_image()

    return load_dataset


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------


def _build_sidebar(load_dataset, dir_options, initial_value):
    with ui.column().classes(
        'w-80 p-4 bg-gray-100 space-y-4 overflow-y-auto h-full border-r'
    ):
        _build_dataset_card(load_dataset, dir_options, initial_value)
        _build_tools_card()
        _build_visualization_card()
        _build_actions_card()


def _build_dataset_card(load_dataset, dir_options, initial_value):
    with ui.card().classes('w-full'):
        ui.label('Dataset').classes('font-bold')

        ui.select(
            options=list(dir_options.keys()),
            label='Select Dataset',
            value=initial_value,
            on_change=lambda e: load_dataset(e.value),
        ).classes('w-full')

        ui.separator().classes('my-2')
        ui.label('Windows').classes('font-bold text-sm')
        with ui.row().classes('w-full gap-1'):
            ui.button('Add View', on_click=add_new_tab, icon='add') \
                .props('flat dense').classes('flex-grow')
            ui.button('Add RGB', on_click=add_new_rgb_tab, icon='palette') \
                .props('flat dense color=purple').classes('flex-grow')


def _build_tools_card():
    with ui.card().classes('w-full'):
        ui.label('Tools').classes('font-bold')

        size_slider = None

        def set_tool(t):
            state.tool = t
            # 'fill' uses the brush size; only the eraser keeps its own size
            state.stroke_width = state.eraser_size if t == 'eraser' else state.brush_size
            if size_slider:
                size_slider.set_value(state.stroke_width)

        with ui.row():
            ui.radio(
                ['brush', 'eraser', 'fill'],
                value=state.tool,
                on_change=lambda e: set_tool(e.value),
            ).props('inline')

        ui.label('Color (Brush Only)')
        ui.color_input(
            value=state.brush_color,
            on_change=lambda e: (
                setattr(state, 'brush_color', e.value),
                update_svg(),
            ),
        )

        ui.label('Opacity (Global)')
        ui.slider(
            min=0.1, max=1.0, value=state.opacity, step=0.1,
            on_change=lambda e: (
                setattr(state, 'opacity', e.value),
                update_svg(),
            ),
        )

        ui.label('Size')

        def update_size(val):
            state.stroke_width = val
            if state.tool == 'eraser':
                state.eraser_size = val
            else:  # 'brush' or 'fill' both share brush size
                state.brush_size = val

        size_slider = ui.slider(
            min=1, max=100, value=state.stroke_width, step=1,
            on_change=lambda e: update_size(e.value),
        )


def _build_visualization_card():
    with ui.card().classes('w-full'):
        ui.label('Visualization (Active Tab)').classes('font-bold')

        state.cmap_select = ui.select(
            ['gray', 'viridis', 'seismic', 'plasma', 'magma'],
            value='gray',
            label='Colormap',
            on_change=lambda e: set_cmap(e.value),
        )

        ui.label('Contrast')
        state.contrast_slider = ui.slider(
            min=0.5, max=3.0, value=1.0, step=0.1,
            on_change=lambda e: set_contrast(e.value),
        )

        ui.label('Brightness')
        state.brightness_slider = ui.slider(
            min=-1.0, max=1.0, value=0.0, step=0.1,
            on_change=lambda e: set_brightness(e.value),
        )

        ui.separator().classes('my-1')
        ui.label('Zoom (All Views)').classes('text-sm text-gray-600')
        state.zoom_slider = ui.slider(
            min=0.1, max=5.0, value=1.0, step=0.1,
            on_change=lambda e: set_zoom(e.value),
        ).classes('w-full')


def _build_actions_card():
    with ui.card().classes('w-full'):
        ui.label('Actions').classes('font-bold')

        with ui.row().classes('w-full items-center gap-1'):
            ui.button(icon='undo', on_click=undo) \
                .props('flat dense').tooltip('Undo').classes('flex-grow')
            ui.button(icon='redo', on_click=redo) \
                .props('flat dense').tooltip('Redo').classes('flex-grow')

        ui.button(
            'Import Prev Drawing', on_click=import_prev_drawing, icon='content_copy',
        ).props('flat dense').classes('w-full text-xs') \
         .tooltip('Copy annotations from the previous file into this one')

        ui.button(
            'Clear All', on_click=clear_all_with_confirm, icon='delete_sweep',
        ).props('flat dense color=negative').classes('w-full text-xs') \
         .tooltip('Remove every drawing on this image (with confirmation)')

        ui.button(
            'Reprocess Labels', on_click=reprocess_all_labels, icon='refresh',
        ).props('flat dense color=warning').classes('w-full text-xs') \
         .tooltip('Re-generate all .npy masks from stored .json paths using the current save logic')

        with ui.row().classes('w-full items-center gap-1'):
            ui.button(icon='chevron_left', on_click=nav_prev) \
                .props('flat dense').classes('shrink-0')

            state.nav_pending[0] = state.current_index + 1
            state.nav_number_input = ui.number(
                value=state.current_index + 1,
                min=1,
                max=max(len(state.image_files), 1),
                step=1,
                format='%d',
                on_change=lambda e: state.nav_pending.__setitem__(0, int(e.value)) if e.value else None,
            ).props('dense outlined').classes('flex-grow').style('min-width:0')
            state.nav_number_input.on(
                'keydown.enter', lambda _: nav_to(state.nav_pending[0])
            )

            ui.button(icon='chevron_right', on_click=nav_next) \
                .props('flat dense').classes('shrink-0')

        ui.button('Save', on_click=save_annotations) \
            .classes('w-full mt-2 bg-green-600 text-white')


# ---------------------------------------------------------------------------
# Header + page wiring
# ---------------------------------------------------------------------------


def register_index_page():
    """Register the ``/`` route. Called once from app.py."""

    @ui.page('/')
    async def index():
        ui.colors(primary='#555')

        with ui.header().classes(
            'bg-gray-800 p-2 text-white flex items-center justify-between'
        ):
            ui.label('Seismic Annotator V2').classes('text-xl font-bold')
            with ui.row().classes('items-center gap-4'):
                state.info_label = ui.label('No Image Loaded')
                state.visited_label = ui.label('') \
                    .classes('text-sm').style('color: #9ca3af;')

        with ui.column().classes('w-full h-screen no-wrap p-0 m-0'):
            with ui.row().classes('w-full flex-grow no-wrap overflow-hidden'):

                dir_options = {cfg['name']: cfg for cfg in CONFIG['dir_configs']}
                load_dataset = _make_load_dataset(dir_options)

                # Determine initial selection
                if state.current_dataset_name and state.current_dataset_name in dir_options:
                    initial_value = state.current_dataset_name
                elif dir_options:
                    initial_value = next(iter(dir_options))
                else:
                    initial_value = None

                _build_sidebar(load_dataset, dir_options, initial_value)

                # Main canvas area
                with ui.column().classes(
                    'flex-grow h-full relative overflow-hidden bg-gray-500'
                ):
                    state.refresh_tabs_ui_fn = render_tabs_area.refresh
                    render_tabs_area()

        ui.run_javascript(_PAN_JS)

        if initial_value:
            ui.timer(0, lambda: load_dataset(initial_value), once=True)
