# Seismic_Annotator_LabUAI

A web-based image annotation tool built with NiceGUI for labeling 2D seismic image data.

## Objective

This tool supports a seismic interpretation research workflow with the following goals:

- **Evaluate the impact of different interpreters on results** — enable multiple annotators to independently label the same dataset so that inter-interpreter variability can be measured and analyzed.
- **Verify consistency in channel identification** — provide side-by-side multi-attribute views so that structural features such as channels can be identified and cross-checked across different seismic attributes.
- **Correct inconsistencies in labels** — specifically, address invalid label expansions across the full volume that include unrelated features or background voxels, ensuring that annotations are precise and geologically meaningful.

## Prerequisites

- Python 3.8+
- A virtual environment is recommended.

## 1. Setup

If this is your first time, follow these steps.

Give execution permission to the scripts:
```bash
chmod +x setup.sh
chmod +x run.sh
```

Then execute `setup.sh`:
```bash
./setup.sh
```

Alternatively, you can manually create a virtual environment and install the packages from `requirements.txt`:

```bash
python -m venv my_venv
source my_venv/bin/activate
pip install -r requirements.txt
```

## 2. Configuration (`config.json`)

Before running the application, configure your datasets in the `config.json` file. The application reads this file to populate the dataset selector.

- **`suffixes`**: A list of string suffixes (e.g., `["_atribute1", "_atribute2"]`) to identify different attributes for the same image base name.
- **`directories`**: A list of dataset configurations.
  - **`name`**: A display name for your dataset.
  - **`input`**: The path (relative to the project root) to the directory containing your `.npy` or `.npz` image files.
  - **`output`**: The path where the annotation labels (JSON and `.npy` masks) will be saved.

**Example `config.json`:**
```json
{
  "suffixes": ["_atribute1", "_atribute2"],
  "directories": [
    {
      "name": "Test Images",
      "input": "data/test_images/images",
      "output": "data/test_images/labels"
    },
    {
      "name": "Another Dataset",
      "input": "data/another_dataset/images",
      "output": "data/another_dataset/labels"
    }
  ]
}
```

## 3. Running the Application

To start the application, run:

```bash
./run.sh
```

The application will be available at **http://localhost:8081**. If that address does not respond, use the last URL printed in the terminal output.

## 4. How to Use the Interface

### Main Layout

The interface is divided into two main areas:

- **Left Sidebar** — dataset selection, window management, brush/eraser settings, visualization controls, and actions.
- **Main Canvas** — one or more side-by-side image panels, each showing a different attribute of the same image.
- **Top Bar**  — date/time indicator of when that image was access/modified before.

![Overall](readme_source/Overall_ex.png)

---

### Workflow

#### Dataset and Navigation

![Data_set_section](readme_source/Dadaset_module.png)

1. **Select a Dataset** — use the *Select Dataset* dropdown to load a dataset. The first image loads automatically.
2. **Navigate Images** — use the **`‹`** and **`›`** arrow buttons, or type a file number directly into the index field and press **Enter** to jump to that image.
3. **Add View** — click *Add View* in the sidebar to open an additional image panel side-by-side. Each panel can display a different attribute independently.
4. **Add RGB View** — click *Add RGB* to open a composite panel that merges up to three attributes into a single RGB image. Use the **R**, **G**, **B** dropdowns in the panel header to assign an attribute to each colour channel.

#### Multi-Panel Views

![RGB_section](readme_source/RGB_table.png)

5. **Switch Active Panel** — click any panel header to make it active. Visualization controls in the sidebar (colormap, contrast, brightness) apply to the active panel only.
6. **Close a Panel** — click the **×** button in a panel header to remove it.

#### Drawing Annotations

![Tools_interface](readme_source/Tools.png)

> Drawings appear simultaneously on all open panels.

7. **Select a Tool** — switch between **Brush** and **Eraser** using the radio buttons in the *Tools* card.
   - **Brush**: Adds annotation strokes (saved as `1` in the binary mask).
   - **Eraser**: Removes existing strokes (saved as `0`).
8. **Draw** — click and drag with the **left mouse button** on any panel.
9. **Color** — change the visual colour of all annotations using the colour picker (does not affect the saved mask).
10. **Opacity** — adjust the global visual opacity of all annotations.
11. **Size** — set the stroke width for the active tool. Each tool stores its own size independently.

#### Image Navigation and Zoom

![Visualization_tools](readme_source/Visualization.png)

12. **Pan** — hold the **middle mouse button** and drag to pan all panels simultaneously.
13. **Zoom (mouse wheel)** — scroll the mouse wheel over any panel to zoom in or out across all panels at once.
14. **Zoom (slider)** — use the *Zoom* slider in the *Visualization* card to set a precise zoom level.

#### Visualization (Active Panel)

15. **Colormap** — change the colormap applied to the active panel's image.
16. **Contrast / Brightness** — adjust the visual properties of the active panel's image.

> Visualization changes affect display only and are not saved to the label mask.

#### Actions

![Actions_section](readme_source/Actions.png)

17. **Undo / Redo** — remove or re-apply the last brush or eraser stroke.
18. **Import Prev Drawing** — copy all annotations from the previous file into the current file. Useful for propagating a baseline annotation forward through the dataset.
19. **Reprocess labels** — Reload all labels generated based on the current version logic.
20. **Save** — click **`Save`** to write the current annotation to the configured `output` directory:
    - A `.json` file containing the vector paths (for re-editing later).
    - A `.npy` file containing a binary (0/1) mask of the drawing.

---

## 5. Output Files

For each annotated image (e.g., `image_000`), two files are written to the `output` directory:

| File | Description |
|---|---|
| `label_image_000.json` | Vector paths — can be reloaded and edited in the tool. |
| `label_image_000.npy` | Binary NumPy array (values 0 or 1) — ready for model training. |
