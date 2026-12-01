"""Application state container.

Holds the singleton ``state`` instance shared across all modules. UI widget
references (info label, sliders, etc.) are also stored here as attributes so
any module can read/write them without resorting to module-level ``global``
declarations.
"""

import uuid


class TabState:
    def __init__(self, suffix=None, is_rgb=False):
        self.id = str(uuid.uuid4())
        self.suffix = suffix
        self.cmap = 'gray'
        self.contrast = 1.0
        self.brightness = 0.0
        self.zoom_level = 1.0

        # RGB composite mode
        self.is_rgb = is_rgb
        self.rgb_suffixes = [None, None, None]  # [R, G, B]

        # Data & Display
        self.original_image_data = None
        self.processed_image_data = None
        self.display_image_base64 = None

        # UI References
        self.image_ref = None      # ui.interactive_image
        self.container_ref = None  # container div (for zoom)


class AppState:
    def __init__(self):
        # Image and Data
        self.image_files = []
        self.suffixes = []
        self.current_dataset_name = None

        # Multi-tab support
        self.tabs = []
        self.active_tab_id = None

        self.current_index = 0
        self.current_image_name = ''
        self.input_dir = ''
        self.output_dir = ''
        self.original_width = 0
        self.original_height = 0
        self.display_width = 0
        self.display_height = 0

        # Drawing and Annotation (Global across tabs)
        self.drawing_mode = 'freedraw'
        self.tool = 'brush'
        self.brush_color = '#FF0000'
        self.stroke_width = 10
        self.brush_size = 10
        self.eraser_size = 20
        self.opacity = 0.5
        self.paths = []
        self.current_path = []
        self.redo_stack = []

        # Per-dataset in-memory annotation cache (mirrored to disk on every save)
        self.annotations_cache = {}

        # Previous-visit timestamp captured at load time (for header indicator)
        self.previous_visit = None

        # Sidebar UI widget references (assigned in ui_layout)
        self.info_label = None
        self.visited_label = None
        self.cmap_select = None
        self.contrast_slider = None
        self.brightness_slider = None
        self.zoom_slider = None
        self.nav_number_input = None
        self.nav_pending = [1]  # mutable holder for pending nav input

        # Refresh hook for the tabs area, set by ui_layout
        self.refresh_tabs_ui_fn = None

    @property
    def active_tab(self):
        if not self.active_tab_id:
            return self.tabs[0] if self.tabs else None
        for t in self.tabs:
            if t.id == self.active_tab_id:
                return t
        return self.tabs[0] if self.tabs else None


# Singleton instance imported by every other module
state = AppState()
