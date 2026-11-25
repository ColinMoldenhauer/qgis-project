<p align="center">
  <img src="https://raw.githubusercontent.com/ColinMoldenhauer/qgis-project/main/docs/assets/logo-text.png" alt="qgis-project" width="400"/>
</p>

# qgis-project

[![PyPI version](https://img.shields.io/pypi/v/qgis-project)](https://pypi.org/project/qgis-project/)
[![Python versions](https://img.shields.io/pypi/pyversions/qgis-project)](https://pypi.org/project/qgis-project/)
[![Tests](https://github.com/ColinMoldenhauer/qgis-project/actions/workflows/tests.yml/badge.svg?event=push)](https://github.com/ColinMoldenhauer/qgis-project/actions/workflows/tests.yml)
[![Docs](https://readthedocs.org/projects/qgis-project/badge/?version=latest)](https://qgis-project.readthedocs.io/en/latest/)
[![License](https://img.shields.io/github/license/ColinMoldenhauer/qgis-project)](LICENSE.txt)

Create QGIS projects programmatically using Python.

**This package is** a thin wrapper around QGIS's most essential functions:
loading layers (vector/raster, local/web), basic visualization, and basic
processing.

**This package is not** a tool for advanced or complex visual analysis or
cartographic mapping — for that, use QGIS itself or a dedicated mapping
library.

```python
from qgis_project import Project, RasterStyleBW

proj = Project()
proj.add_layer("dem.tif")                                    # raster, auto-detected
proj.add_layer("boundaries.geojson")                         # vector, auto-detected
proj.add_layer("dem.tif", style=RasterStyleBW(vmin=0, vmax=3000))  # style a path directly
proj.save("output.qgz")
proj.open()     # launch QGIS for visual inspection
```


## Installation

`qgis-project` is pure Python with no runtime dependencies. The real work
is done by QGIS's Python API (PyQGIS), which is **not on PyPI** and must be
available separately. The package supports three ways to reach it and picks one
automatically:

| | Approach | Pros | Cons | Use when… |
|---|---|---|---|---|
| **A**&nbsp;✅ | Local QGIS desktop install, driven via subprocess | Least overhead: installs into any venv/conda/uv env, one QGIS install, no version conflicts | No live QGIS objects (e.g. no `snapshot()`) | You already have the QGIS desktop app |
| **B**&nbsp;✅ | `qgis` from conda-forge, in-process | Conventional, live QGIS objects | Large env (>1 GB), possibly duplicate QGIS installs | You work in notebooks / need live objects, or have no desktop QGIS |
| **C**&nbsp;⚠️ | Local QGIS desktop install, imported in-process | One install *and* live objects | Python version must match QGIS's exactly; fragile | Advanced cases only — prefer A or B |

The full rationale behind each approach, and how to force one with
`QGIS_PROJECT_LAUNCH_MODE`, is in
[**How qgis-project connects to QGIS**](https://qgis-project.readthedocs.io/en/latest/standalone/).

<details>
<summary><b>Option A — drive a local QGIS install (recommended with the desktop app)</b></summary>

The package **auto-discovers** your QGIS desktop install and runs your project
through QGIS's own **bundled Python** in a child process. This is the option
with the **least overhead**: install `qgis-project` into **any** Python
environment you already have at hand (venv, conda, uv, system) — the `qgis`
conda package is **not** required.

```bash
pip install qgis-project
# …and have a standalone QGIS desktop install on the machine (auto-discovered)
```

- ✅ Tiny environment, a single QGIS install, and no QGIS/Python version conflicts.
- ⚠️ Slightly hacky: execution runs in a separate process, so there are no live
  QGIS objects (e.g. no `snapshot()`). Sandboxed Linux installs (snap, flatpak,
  AppImage) can't be driven this way — use B.

Ready-made env: [`environments/qgis-project-local.yml`](environments/qgis-project-local.yml).

</details>

<details>
<summary><b>Option B — install QGIS from conda-forge (recommended for interactive use)</b></summary>

Create a conda environment that includes the `qgis` package; that environment's
Python interpreter then runs your script directly, in-process.

```bash
conda env create -f environments/qgis-project-env.yml
conda activate qgis-project-env
```

Or add QGIS to an existing environment:

```bash
conda install -c conda-forge qgis
pip install qgis-project
```

- ✅ Clean, conventional, with full access to live QGIS objects.
- ⚠️ Larger environment (the QGIS stack is >1 GB), and if you also have the
  desktop app you end up with multiple QGIS installs.

</details>

<details>
<summary><b>Option C — import a local QGIS install in-process (advanced)</b></summary>

The package sets up paths and native libraries so that your own interpreter can
`import qgis` straight from a QGIS desktop install — no subprocess, no conda
`qgis`.

- ✅ A single QGIS install (like A) with live in-process objects (like B).
- ⚠️ Your Python version must match QGIS's bundled Python **exactly** (the
  bindings are ABI-locked), and conflicting packages can break the import. On a
  version mismatch the package falls back to A automatically.

Ready-made env: [`environments/qgis-project-standalone.yml`](environments/qgis-project-standalone.yml).

</details>


## Usage

### Basic project

```python
from qgis_project import Project

proj = Project()
proj.add_layer("dem.tif")
proj.add_layer("roads.geojson")
proj.save("my_project.qgz")
proj.exit()
```

Building and saving a project needs no display, so this also runs over SSH or
in CI: without a display, Qt runs offscreen unless `QT_QPA_PLATFORM` says
otherwise.

### Layer groups

```python
proj.add_layer(RasterLayer("dem.tif", group="terrain"))
proj.add_layer(RasterLayer("slope.tif", group=["terrain", "derived"]))
```

### Raster styling

| Class | Effect |
|---|---|
| `RasterStyleBW` | Grayscale with contrast stretch |
| `RasterStyleSinglePseudocolor` | Single-band color ramp |
| `RasterStyleMultiBandColor` | Multi-band RGB/false-color composite |
| `RasterStylePaletted` | Paletted / unique-value colors for categorical rasters |

```python
from qgis_project import RasterLayer, RasterStyleBW

layer = RasterLayer(
    file="dem.tif",
    name="Elevation",
    group="terrain",
    style=RasterStyleBW(vmin=0, vmax=3000),
)
proj.add_layer(layer)
```

You can also pass a path and styling straight to `add_layer` without
constructing a `RasterLayer` yourself — a `RasterLayer` is built automatically
when a raster-specific keyword (a `RasterStyle`, `slice`, or
`statistics_kwargs`) is given:

```python
proj.add_layer("dem.tif", name="Elevation", group="terrain",
               style=RasterStyleBW(vmin=0, vmax=3000))
```

If `vmin`/`vmax` are omitted they are computed from the layer data.

`RasterStyleMultiBandColor` requires `slice` to be a list of three band
numbers `[R, G, B]`:

```python
from qgis_project import RasterStyleMultiBandColor

layer = RasterLayer(
    file="rgb.tif",
    slice=[1, 2, 3],
    style=RasterStyleMultiBandColor(),
)
proj.add_layer(layer)
```

`RasterStylePaletted` colors a categorical raster (land cover, classification
mask) with one fixed color per discrete band value — no interpolation. Pass an
explicit `colors` mapping (with optional `labels`), or omit it to auto-detect
the distinct values and color them from `colormap`:

```python
from qgis_project import RasterStylePaletted

layer = RasterLayer(
    file="landcover.tif",
    style=RasterStylePaletted(
        colors={1: "#1b9e77", 2: "#d95f02", 3: "#7570b3"},
        labels={1: "Forest", 2: "Urban", 3: "Water"},
    ),
)
proj.add_layer(layer)
```

### NetCDF and other multi-variable rasters

A NetCDF (`.nc`) file is a container of one or more named *variables*. Adding
the file with no further arguments loads **every** variable as its own layer,
named `"<file> : <variable>"`:

```python
proj.add_layer("climate.nc")        # one layer per variable
```

Select a single variable, or a subset, with the `variable` argument:

```python
proj.add_layer("climate.nc", variable="temperature")
proj.add_layer("climate.nc", variable=["temperature", "precipitation"])
```

Variables nested inside NetCDF-4 groups are addressed by their full path, and
the group hierarchy is mirrored in the QGIS layer tree (here `humidity` lands in
a `forecast` group):

```python
proj.add_layer("climate.nc", variable="/forecast/humidity")
```

A variable with a time (or Z) dimension loads as a multi-band raster — one band
per step — so `slice` selects the step, and any `RasterStyle` applies as
usual. NetCDF often lacks an embedded CRS; set it with `crs=...` if needed.

List the variables in a file without loading it (requires GDAL in the current
environment):

```python
from qgis_project import list_raster_variables

list_raster_variables("climate.nc")   # ['temperature', 'precipitation', '/forecast/humidity']
```

### Mesh layers

Unstructured or curvilinear grids — hydrodynamic/ocean models, UGRID, TELEMAC,
ADCIRC, 2DM, and CF-mesh NetCDF — are loaded as **mesh layers** through QGIS's
MDAL provider with `MeshLayer`. A mesh holds one or more *dataset groups* (its
variables, e.g. `"Bed Elevation"`, `"water depth"`, `"velocity"`), each scalar
or vector and optionally carrying a time dimension for animation.

**Raster vs. mesh for NetCDF.** A `.nc` file defaults to a *raster* (see above),
which is the right choice for a regular rectilinear grid. Reach for `MeshLayer`
when the data is unstructured/curvilinear, has vector datasets, or you want
temporal animation — cases a raster cannot represent. Mesh loading of NetCDF is
opt-in precisely because the file extension alone is ambiguous:

```python
from qgis_project import MeshLayer, MeshStyleScalar, MeshStyleVector

# Colour a scalar dataset group with a ramp (min/max auto-detected if omitted)
proj.add_layer(MeshLayer(
    "flood.nc",
    style=MeshStyleScalar(variable="water depth", colormap="Blues", vmin=0, vmax=5),
))

# Draw a vector dataset group as arrows
proj.add_layer(MeshLayer(
    "currents.nc",
    style=MeshStyleVector(variable="velocity", color="white", line_width=0.4),
))

# 2DM and other mesh-only extensions are detected automatically
proj.add_layer("terrain.2dm")
```

| Class | Effect |
|---|---|
| `MeshStyleScalar` | Colour a scalar dataset group with a continuous ramp |
| `MeshStyleVector` | Render a vector dataset group as arrows |

`variable` selects the group by name or index; set it on the `MeshLayer`
(applies with QGIS's default rendering) or on the style (overrides, per style).
If omitted, the first scalar/vector group is used. `slice` on the `MeshLayer` picks
the dataset (time step) within the group by index; out of range, it logs a
warning and keeps the first. List a file's groups without
loading it (requires QGIS in the current environment):

```python
from qgis_project import list_mesh_variables

list_mesh_variables("flood.nc")   # ['Bed Elevation', 'water depth', 'velocity']
```

### Datacubes (Zarr, Icechunk, NetCDF)

GDAL reads a datacube as flat bands. The [Datacube Viewer](https://github.com/TUW-GEO/qgis-datacube-viewer)
QGIS plugin brings its own raster provider that understands named dimensions,
multiscale pyramids, and Icechunk branches, tags and snapshots. `DatacubeLayer`
loads data through it, one layer per variable, each stretched across the whole
cube so that stepping through time in the plugin keeps the colours comparable:

```python
proj.add_datacube_layer("cube.zarr")                     # every variable
proj.add_datacube_layer("cube.zarr", variable="temperature", indices={"time": 3})
proj.add_datacube_layer("s3://bucket/repo", ref="tag:v1", dataset="utm32")
proj.add_layer("cube.nc", provider="datacube_viewer")    # the same, via add_layer
```

`variable`, `dataset` (a group in the store), `indices` (the slice shown for
each non-spatial dimension) and `ref` (an Icechunk version) are fields of
`DatacubeLayer`; every `RasterLayer` option, styles included, works as well.
`list_datacube_variables("cube.zarr")` lists the variables. An `indices` entry
for a dimension the variable does not have, or past its end, is an error: the
layer is not added, and the log says which dimensions there are.

More fields choose how the provider reads the cube:

```python
proj.add_datacube_layer("s3://bucket/repo", pin_snapshot=True)  # freeze today's main
proj.add_datacube_layer("cube.zarr", variable="land_cover", resampling="nearest")
proj.add_datacube_layer("cube.zarr", level_name="2")            # always pyramid level 2
proj.add_datacube_layer("scene.zarr", variable=["red", "green", "blue"],
                        composite=True, style=RasterStyleMultiBandColor())
```

`subset` (needs qgis-datacube-viewer 0.5 or newer) keeps part of each
non-spatial dimension, chosen by coordinate value as with xarray's `sel`. The plugin's sliders then step only through it, and the
stretch spans only it:

```python
proj.add_datacube_layer("cube.zarr", subset={
    "time": {"from": "2020-03", "to": "2020-09"},  # a range, both ends included
    "sensor": ["AMSR2", "SMAP"],                    # a list of values
    "depth": 10,                                    # one value
})
proj.add_datacube_layer("cube.zarr", subset={"time": slice("2020", None)})  # 2020 on
proj.add_datacube_layer("cube.zarr", subset={
    "time": {"from": "2020-03", "to": "2020-09", "at": "2020-06"},  # opens in June
})
```

Either end of a range may be left out. Dates may be partial: `"2020"` is the
whole year, and `"to": "2020-09"` takes all of September. Numbers compare as
numbers and names exactly; a dimension without coordinate values is addressed
by position. A range's `"at"` is the step the layer opens on, the playhead of
the plugin's subset slider, matched like the other values (`"2020-06"` is the
first step in June); it must lie in the range. Without it the layer opens on
the first step of the subset, unless `indices` says otherwise; `indices` and
`"at"` for the same dimension are an error. A value the dimension does not have is an error: the layer is
not added, and the log says what the dimension holds. A dimension that only
some of the variables have applies to those.

`pin_snapshot` fixes the layer to the snapshot `ref` points at when the project
is built, so the project keeps showing that version as the branch moves on.
`resampling` is `"average"` (default), `"nearest"` or `"bilinear"`;
`level_strategy` is `"auto"` (default, by zoom), `"base"`, `"coarsest"` or
`"manual"` with `level_name`. `composite` makes the variables the bands of one
layer instead of one layer each. A layer `crs` replaces the CRS found in the
store.

Two installs are needed. Making the layers needs the `qgis-datacube-viewer`
package in the Python that runs QGIS; in local mode that is the standalone
QGIS's Python, not yours. Until the package is on PyPI, install it from GitHub:

```bash
pip install "qgis-datacube-viewer[all] @ git+https://github.com/TUW-GEO/qgis-datacube-viewer"
```

Displaying the saved project needs the Datacube Viewer plugin, installed and
enabled in QGIS.

Any other raster provider can be chosen the same way with
`RasterLayer(source, provider="<key>")`, where `source` is whatever that
provider expects. A provider that is not built into QGIS is registered from the
`qgis_project.providers` entry point of the package that offers it.

### Vector styling

| Class | Effect |
|---|---|
| `VectorStyleSingleSymbol` | Uniform fill/line/marker color and outline |
| `VectorStyleCategorized` | One color per unique attribute value |
| `VectorStyleGraduated` | Equal-interval color classes (choropleth) for a numeric attribute |

```python
from qgis_project import Layer, VectorStyleSingleSymbol

layer = Layer(
    file="regions.geojson",
    style=VectorStyleSingleSymbol(color="red", outline_color="black", outline_width=1.0),
)
proj.add_layer(layer)
```

`VectorStyleCategorized` and `VectorStyleGraduated` work on point, line, and
polygon layers alike:

```python
from qgis_project import VectorStyleCategorized, VectorStyleGraduated

layer = Layer("regions.geojson", style=VectorStyleCategorized(field="class", colormap="Spectral"))
layer = Layer("regions.geojson", style=VectorStyleGraduated(field="value", num_classes=5, colormap="Viridis"))
```

If `vmin`/`vmax` are omitted from `VectorStyleGraduated`, they are computed
from the field's data. `outline_color`/`outline_width` on
`VectorStyleSingleSymbol` have no effect on line layers (a line has no
separate outline). For point layers, `VectorStyleSingleSymbol` also accepts
`size` (marker size in mm) and `marker_shape` (e.g. `"circle"`, `"square"`,
`"triangle"`, `"star"`).

### Filtering, labels, and scale-based visibility

`Layer.filter` restricts a vector layer to features matching a QGIS
expression (`QgsVectorLayer.setSubsetString`):

```python
layer = Layer("regions.geojson", filter="population > 1000")
```

`Layer.labels` adds attribute-based labels, independent of `style`:

```python
from qgis_project import VectorLabels

layer = Layer("regions.geojson", labels=VectorLabels(field="name", size=12, color="black"))
```

`Layer.min_scale`/`Layer.max_scale` set scale-dependent visibility (scale
denominators). `min_scale` is the most zoomed-out scale at which the layer
is still visible; `max_scale` is the most zoomed-in scale at which it's
still visible:

```python
layer = Layer("regions.geojson", max_scale=50000)  # hidden once zoomed in past 1:50,000
```

### Open in QGIS

```python
proj.open("output.qgz")      # saves and launches QGIS
proj.print_layer_tree()      # inspect the layer tree in the terminal
```


## Development

Create the full development environment (QGIS from conda-forge, test + docs +
Jupyter tooling, editable install):

```bash
conda env create -f environments/qgis-project-dev.yml
conda activate qgis-project-dev
```

Or, in an environment that already has QGIS available, just add the dev deps:

```bash
pip install -e ".[dev]"
```

Run unit tests (no QGIS required):

```bash
pytest -m "not qgis"
```

Run integration tests (QGIS environment required):

```bash
pytest -m qgis
```

Run the manual visual test:

```bash
python scripts/manual_test.py
```
