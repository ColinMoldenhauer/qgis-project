"""
Module to handle QGIS layer functionality.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import wraps
from typing import Any
import pickle

from qgis_project.style import MeshStyle, RasterStyle, VectorLabels, VectorStyle


# File extensions handled through GDAL's NetCDF driver, where a single file is
# a container of one or more named variables (subdatasets).
NETCDF_EXTENSIONS = (".nc", ".nc4", ".cdf", ".netcdf")

# Mesh-only formats read through QGIS's MDAL provider (unstructured/curvilinear
# grids). NetCDF is intentionally excluded: it is ambiguous — a rectilinear
# NetCDF is better as a GDAL raster — so mesh loading of NetCDF is opt-in via
# an explicit MeshLayer rather than extension sniffing.
MESH_EXTENSIONS = (".2dm", ".slf", ".sww", ".mesh")

# Key of the raster provider registered by the Datacube Viewer QGIS plugin
# (pip package `qgis-datacube-viewer`), which reads Zarr, Icechunk and NetCDF
# datacubes. See `DatacubeLayer`.
DATACUBE_PROVIDER = "datacube_viewer"

# `add_layer` keywords that only make sense for a `DatacubeLayer`.
DATACUBE_KEYWORDS = (
    "dataset",
    "indices",
    "ref",
    "pin_snapshot",
    "resampling",
    "level_strategy",
    "level_name",
    "composite",
    "subset",
)


def is_netcdf(file: str) -> bool:
    """Return True if *file* has a NetCDF extension (see `NETCDF_EXTENSIONS`)."""
    return os.path.splitext(str(file))[1].lower() in NETCDF_EXTENSIONS


def is_mesh_file(file: str) -> bool:
    """Return True if *file* has an unambiguous mesh extension (`MESH_EXTENSIONS`)."""
    return os.path.splitext(str(file))[1].lower() in MESH_EXTENSIONS


def gdal_raster_source(file: str, variable: str | None) -> str:
    """Build the GDAL source string for a raster.

    For a NetCDF variable (subdataset), returns the provider connection string
    ``NETCDF:"<file>":<variable>``. For a plain raster (``variable`` is None),
    returns the file path unchanged. A *variable* of ``"/forecast/humidity"``
    addresses a variable nested inside a NetCDF-4 group.
    """
    if variable is None:
        return str(file)
    return f'NETCDF:"{file}":{variable}'


def netcdf_name_and_group(file, token, group, name, multiple):
    """Derive the layer name and group path for one NetCDF variable.

    A variable *token* maps a NetCDF-4 group hierarchy onto the QGIS layer
    tree: ``"/forecast/humidity"`` places the layer in a ``forecast`` subgroup
    (appended to the user's *group*) named after the leaf variable. The display
    name defaults to ``"<file> : <variable>"`` so multiple variables from one
    file stay distinguishable; an explicit *name* is honored only when a single
    variable is selected (*multiple* is False), since reusing it across several
    layers would collide.
    """
    parts = [p for p in str(token).strip("/").split("/") if p]
    leaf = parts[-1] if parts else str(token)
    internal = parts[:-1]

    base = os.path.basename(str(file))
    layer_name = name if (name and not multiple) else f"{base} : {leaf}"

    g: list[str] = []
    if group is not None:
        g = [group] if isinstance(group, str) else list(group)
    g = g + internal
    return layer_name, (g or None)


class QgisLayerLinkError(Exception):
    def __init__(self):
        super().__init__(
            "Layer has not been linked with a low-level QGIS layer object."
        )


def assert_link(f):
    """
    Decorator to check if a QGIS layer has been linked. Some layer functionality requires access to low-level layer objects of the QGIS python API.

    Raise an exception if no low-level QGIS layer object has been linked to the layer.
    """

    @wraps(f)
    def wrapper(self, *args, **kwargs):
        if not hasattr(self, "qgis_layer"):
            raise QgisLayerLinkError()
        return f(self, *args, **kwargs)

    return wrapper


class _LayerMixin:
    """Shared interface methods for all layer types."""

    def get_path(self):
        """Get the layer's path in the layer tree."""
        if self.group is None:
            return self.get_layer_name()
        elif isinstance(self.group, str):
            return [self.group, self.get_layer_name()]
        else:
            return [*self.group, self.get_layer_name()]

    def set_qgis_layer(self, qgis_layer):
        self.qgis_layer = qgis_layer

    @assert_link
    def get_layer_extent(self):
        return self.qgis_layer.extent()


@dataclass
class Layer(_LayerMixin):
    """A local file-based layer (vector or raster).

    Parameters
    ----------
    file : str
        Path to the layer file (`".shp"`, `".geojson"`, `".gpkg"`,
        `".tif"`, `".tiff"`, `".img"`, `".nc"`).
    crs : str or int or None
        Override the layer CRS. Accepts an EPSG integer or authority string
        (e.g. `"EPSG:4326"`). If `None`, the layer's native CRS is used.
    visible : bool
        Whether the layer is visible when the project opens.
    group : str or list of str or None
        Layer group path. A plain string places the layer in a top-level group;
        a list creates a nested hierarchy, e.g. `["terrain", "raw"]`.
    name : str or None
        Display name in the layer tree. Defaults to the file's basename.
    overwrite_existing : bool
        If `True`, replace an existing layer at the same group path;
        if `False` (default), skip silently.
    style : VectorStyle or None
        Vector styling to apply (e.g. `VectorStyleSingleSymbol`,
        `VectorStyleCategorized`, `VectorStyleGraduated`). If `None`,
        the QGIS default symbol is used. Ignored for raster files.
    filter : str or None
        QGIS expression used as a subset filter (`QgsVectorLayer.setSubsetString`),
        e.g. `"population > 1000"`. Only the matching features are loaded,
        rendered, and included in extent/statistics calculations. Ignored for
        raster files.
    min_scale : float or None
        Most zoomed-out scale denominator at which the layer is still visible,
        e.g. `100000` for 1:100,000. Zooming out further (larger denominator)
        hides the layer. If `None`, no zoomed-out limit.
    max_scale : float or None
        Most zoomed-in scale denominator at which the layer is still visible,
        e.g. `1000` for 1:1,000. Zooming in further (smaller denominator)
        hides the layer. If `None`, no zoomed-in limit.
    labels : VectorLabels or None
        Attribute-based labels to show on the layer. Independent of `style`.
        Ignored for raster files.
    """

    file: str
    crs: str | int | None = None
    visible: bool = True

    group: str | list[str] | None = None
    name: str | None = None

    overwrite_existing: bool = False  # if layer is added, check whether to replace or ignore new layer on existing

    style: VectorStyle | None = None
    filter: str | None = None
    min_scale: float | None = None
    max_scale: float | None = None
    labels: VectorLabels | None = None

    # serialization methods (save/load)
    def save(self, filepath: str):
        with open(filepath, "wb") as f:
            pickle.dump(self, f)

    @classmethod
    def load(cls, filepath: str):
        with open(filepath, "rb") as f:
            return pickle.load(f)

    def get_layer_name(self):
        """Get the dataset's name as shown in the layer."""
        return self.name or os.path.basename(self.file)


@dataclass
class RasterLayer(Layer):
    # int for single-band styles (RasterStyleBW, RasterStyleSinglePseudocolor);
    # list of three band numbers [R, G, B] for RasterStyleMultiBandColor.
    slice: int | list[int] = 1

    # NetCDF/HDF variable (subdataset) selection. Only meaningful for container
    # formats like NetCDF, where one file holds several named variables:
    #   - None (default): every variable is added as its own layer.
    #   - str, e.g. "temperature" (or "/forecast/humidity" for a variable inside
    #     a NetCDF-4 group): add just that variable.
    #   - list[str]: add the named subset.
    # A variable carrying a time/Z dimension becomes a multi-band raster; use
    # slice to pick the step. Ignored for single-dataset rasters (.tif, ...).
    variable: str | list[str] | None = None

    style: RasterStyle = field(default_factory=RasterStyle)

    # Extra kwargs forwarded to QgsRasterDataProvider.bandStatistics(), e.g.
    # sampleSize=0 for exact stats (default), sampleSize=250000 for a fast
    # estimate, or extent=... to restrict the computed region.
    statistics_kwargs: dict = field(default_factory=dict)

    # QGIS raster data provider to read the file with, by key: "gdal", or one a
    # plugin registers, e.g. "datacube_viewer". `file` is then handed to that
    # provider as its data source, which may be a URL or a provider-specific
    # URI rather than a path. None (default): detect the format, trying a vector
    # layer first and then GDAL.
    provider: str | None = None

    # Value(s) to treat as nodata, on every band, in place of any nodata the
    # file declares itself. Masked pixels are transparent and left out of
    # statistics and stretches. A number or a list of numbers; an empty list
    # masks nothing, switching off a declared value you do not trust. None
    # (default): use the file's declared nodata. For a datacube the values are
    # in stored units, before scale_factor/add_offset, like `_FillValue`.
    nodata: float | list[float] | None = None

    @assert_link
    def get_layer_min(self, band: int | None = None):
        from qgis.core import QgsRasterBandStats

        band = band if band is not None else self.slice
        if not isinstance(band, int):
            raise ValueError("band must be specified explicitly when slice is a list")
        return (
            self.qgis_layer.dataProvider()
            .bandStatistics(band, QgsRasterBandStats.Min, **self.statistics_kwargs)
            .minimumValue
        )

    @assert_link
    def get_layer_max(self, band: int | None = None):
        from qgis.core import QgsRasterBandStats

        band = band if band is not None else self.slice
        if not isinstance(band, int):
            raise ValueError("band must be specified explicitly when slice is a list")
        return (
            self.qgis_layer.dataProvider()
            .bandStatistics(band, QgsRasterBandStats.Max, **self.statistics_kwargs)
            .maximumValue
        )

    def set_slice(self, value: int | list[int]):
        self.slice = value


@dataclass
class DatacubeLayer(RasterLayer):
    """A Zarr, Icechunk or NetCDF datacube, read through the raster provider of
    the Datacube Viewer QGIS plugin.

    The provider understands what GDAL does not: named dimensions in any
    order, multiscale pyramids (it switches level as you zoom), and Icechunk
    branches, tags and snapshots. Like a NetCDF file, a datacube is loaded as
    one single-band layer per variable, each stretched across the whole cube
    rather than one slice, so that stepping through time in the plugin's panel
    keeps the colours comparable. With `composite`, the variables instead become
    the bands of one layer, e.g. the red, green and blue of an image.

    The package `qgis-datacube-viewer` must be installed in the Python that
    runs QGIS (here, or the standalone QGIS in subprocess mode), and the saved
    project only displays in a QGIS that has the Datacube Viewer plugin
    installed and enabled.

    Parameters
    ----------
    file : str
        Store location: a Zarr or Icechunk directory, a NetCDF file, or a URL
        (`s3://`, `gs://`, `az://`, `https://`).
    variable : str or list of str or None
        Variable(s) to load, one layer each (or the bands of one layer, with
        `composite`). `None` (default) loads every variable in the dataset.
    dataset : str
        Group inside the store that holds the variables, e.g. `"utm32"`.
        Empty (default) takes the first georeferenced dataset.
    indices : dict of str to int
        Slice shown for each non-spatial dimension, e.g. `{"time": 3}`.
        Dimensions not listed show index 0, the first step of their
        `subset`, or its `"at"`. A dimension the variable does not have, or an index outside
        it or its subset, is an error: the layer is not added.
    subset : dict of str to selection
        Part of each non-spatial dimension the layer keeps, by coordinate
        value, as with xarray's `sel`. The plugin's sliders then step only
        through it, and the stretch across the cube spans only it. Per
        dimension, either a range, `{"from": "2020-01", "to": "2020-12"}`
        (both ends included, either one optional; `slice("2020-01",
        "2020-12")` is turned into this), or a list of values,
        `["AMSR2", "SMAP"]`, or one value. A range may also have an `"at"`:
        the step the layer opens on, the playhead of the plugin's subset
        slider, chosen by value like `indices` by position. It must lie in
        the range, and it cannot be given together with an `indices` entry
        for the same dimension. Dates may be partial: `"2020"` is
        the whole year. Numbers compare as numbers, names exactly, and a
        dimension without coordinate values is addressed by position. A value
        that is not on the dimension is an error: the layer is not added.
        Empty (default) keeps every step.
    ref : str or None
        Icechunk version: `"branch:main"`, `"tag:v1"`, `"snapshot:<id>"`, or a
        bare branch name. `None` follows branch `main`. Ignored by plain Zarr
        and NetCDF.
    pin_snapshot : bool
        Icechunk only: fix the layer to the snapshot `ref` points at when the
        project is built, so the saved project keeps showing exactly that,
        however the branch moves on. False (default) follows `ref`.
    resampling : str or None
        How pixels are combined when zoomed out: `"average"` (the provider's
        default), `"nearest"` (for categories) or `"bilinear"`.
    level_strategy : str or None
        Which pyramid level of a multiscale store to read: `"auto"` (default,
        the one matching the zoom), `"base"` (always full resolution),
        `"coarsest"`, or `"manual"` with `level_name`.
    level_name : str or None
        The pyramid level to always read, e.g. `"2"`; implies
        `level_strategy="manual"`.
    composite : bool
        Make the variables the bands of one layer, in the order given, rather
        than one layer each. Style it with `RasterStyleMultiBandColor`.
    crs
        As for every layer; for a datacube it also replaces the CRS found in
        the store, which is what the provider reads the grid in.
    """

    dataset: str = ""
    indices: dict[str, int] = field(default_factory=dict)
    ref: str | None = None
    pin_snapshot: bool = False
    resampling: str | None = None
    level_strategy: str | None = None
    level_name: str | None = None
    composite: bool = False
    subset: dict[str, Any] = field(default_factory=dict)
    provider: str | None = DATACUBE_PROVIDER

    def __post_init__(self):
        # Ranges as plain data, so the layer survives the JSON the subprocess
        # executor rebuilds it from: a slice would not, and a tuple would come
        # back as a list, which means a list of values.
        self.subset = {
            dim: _range_from_slice(dim, selection) for dim, selection in self.subset.items()
        }


def _range_from_slice(dim: str, selection):
    """A `slice` as the `{"from": ..., "to": ...}` range it means; anything else as is."""
    if not isinstance(selection, slice):
        return selection
    if selection.step is not None:
        raise ValueError(f"The subset of {dim!r} cannot have a step: {selection}.")
    bounds = {"from": selection.start, "to": selection.stop}
    return {key: value for key, value in bounds.items() if value is not None}


@dataclass
class MeshLayer(Layer):
    """A mesh layer — unstructured/curvilinear grids read via QGIS's MDAL
    provider (TELEMAC, UGRID/NetCDF, 2DM, ADCIRC, ...).

    A mesh file holds one or more *dataset groups* (the equivalent of variables,
    e.g. `"Bed Elevation"`, `"water depth"`, `"velocity"`), each of which may be
    scalar or vector and may carry a time dimension for animation. Unlike a
    raster, the whole file is a single layer; `variable` selects which
    group is rendered.

    Parameters
    ----------
    variable : str or int or None
        The dataset group to render, by name or index. If `None`, the first
        scalar group (or the first group) is used. A `MeshStyle` may override
        this per style.
    slice : int or None
        Index of the dataset within the group to render, i.e. the time step
        of a time-varying group. If `None`, QGIS's default (the first dataset)
        is used. Applies to both the scalar and the vector group. A `MeshStyle`
        may override this per style.
    style : MeshStyle or None
        Mesh styling (`MeshStyleScalar` for a colored scalar field,
        `MeshStyleVector` for arrows). If `None`, QGIS's default mesh
        rendering is used.
    """

    variable: str | int | None = None
    slice: int | None = None
    style: MeshStyle | None = None

    def get_variables(self):
        """Return the mesh's dataset group names (requires a linked QGIS layer)."""
        if not hasattr(self, "qgis_layer"):
            raise QgisLayerLinkError()
        from qgis.core import QgsMeshDatasetIndex

        return [
            self.qgis_layer.datasetGroupMetadata(QgsMeshDatasetIndex(i, 0)).name()
            for i in self.qgis_layer.datasetGroupsIndexes()
        ]


def layer_from_path(file: str, **kwargs) -> Layer:
    """Build a :class:`Layer`, :class:`RasterLayer`, :class:`MeshLayer` or
    :class:`DatacubeLayer` from a file path and kwargs.

    Chooses :class:`DatacubeLayer` for `provider="datacube_viewer"` or a
    datacube-specific keyword (see `DATACUBE_KEYWORDS`);
    :class:`MeshLayer` for a mesh-specific keyword (a :class:`MeshStyle`
    style) or an unambiguous mesh extension; :class:`RasterLayer`
    for a raster-specific keyword (a :class:`RasterStyle` style, `slice`,
    `statistics_kwargs`, `variable`, `provider`, `nodata`) or a NetCDF file. `variable` and
    `slice` mean the same for meshes and rasters, so they don't pick the class:
    pass a :class:`MeshStyle`, or build a :class:`MeshLayer` yourself, for a
    NetCDF mesh; otherwise a plain
    :class:`Layer`. This lets callers pass styling directly to `add_layer`
    without wrapping the path themselves.
    """
    if kwargs.get("provider") == DATACUBE_PROVIDER or any(
        key in kwargs for key in DATACUBE_KEYWORDS
    ):
        # TODO: is the DATACUBE_KEYWORDS approach safe?
        return DatacubeLayer(file, **kwargs)
    is_mesh = (
        isinstance(kwargs.get("style"), MeshStyle)
        or is_mesh_file(file)
    )
    is_raster = (
        isinstance(kwargs.get("style"), RasterStyle)
        or "slice" in kwargs
        or "statistics_kwargs" in kwargs
        or "variable" in kwargs
        or "provider" in kwargs
        or "nodata" in kwargs
        or is_netcdf(file)
    )
    if is_mesh:
        cls: type[Layer] = MeshLayer
    elif is_raster:
        cls = RasterLayer
    else:
        cls = Layer
    return cls(file, **kwargs)


@dataclass
class ProcessingOp:
    """A QGIS Processing algorithm to run, whose result is added to the project as a layer.

    Parameters
    ----------
    algorithm : str
        QGIS processing algorithm identifier, e.g. `"native:buffer"`.
    params : dict
        Algorithm parameters passed directly to `processing.run()`.
        Must include `"INPUT"` and, for most algorithms, `"OUTPUT"`.
        Set `"OUTPUT"` to `"memory:"` for an in-memory vector result,
        or a file path (e.g. `"/tmp/out.gpkg"`) for a persistent output.
    name : str
        Name for the result layer in the layer tree.
        Defaults to the algorithm identifier tail (e.g. `"buffer"`).
    group : str or list of str or None
        Layer group path, same syntax as :class:`Layer`.
    visible : bool
        Whether the result layer is visible when the project opens.
    """

    algorithm: str
    params: dict
    name: str = ""
    group: str | list[str] | None = None
    visible: bool = True


@dataclass
class WebLayer(_LayerMixin):
    """A layer sourced from a web service (XYZ tiles, WMS, WFS, etc.).

    Prefer the factory class methods over constructing directly:
        WebLayer.osm()
        WebLayer.xyz(url)
        WebLayer.wms(url, layers)
        WebLayer.wfs(url, typename)
    """

    uri: str
    provider: str = "wms"
    name: str = ""
    group: str | list[str] | None = None
    visible: bool = True
    crs: str | int | None = None
    overwrite_existing: bool = False

    def get_layer_name(self) -> str:
        return self.name or "Web Layer"

    @classmethod
    def xyz(
        cls, url: str, name: str = "XYZ", zmin: int = 0, zmax: int = 19, **kwargs
    ) -> "WebLayer":
        """XYZ/slippy-map tile layer."""
        uri = f"type=xyz&url={url}&zmin={zmin}&zmax={zmax}"
        return cls(uri=uri, provider="wms", name=name, **kwargs)

    @classmethod
    def osm(cls, **kwargs) -> "WebLayer":
        """OpenStreetMap tile layer."""
        kwargs.setdefault("name", "OpenStreetMap")
        return cls.xyz("https://tile.openstreetmap.org/{z}/{x}/{y}.png", **kwargs)

    @classmethod
    def wms(
        cls,
        url: str,
        layers: str,
        format: str = "image/png",
        crs: str = "EPSG:4326",
        name: str = "",
        **kwargs,
    ) -> "WebLayer":
        """OGC Web Map Service layer."""
        uri = f"url={url}&layers={layers}&styles=&format={format}&crs={crs}"
        return cls(uri=uri, provider="wms", name=name or layers, crs=crs, **kwargs)

    @classmethod
    def wfs(cls, url: str, typename: str, name: str = "", **kwargs) -> "WebLayer":
        """OGC Web Feature Service layer."""
        uri = f"url={url}&typename={typename}&version=auto"
        return cls(uri=uri, provider="WFS", name=name or typename, **kwargs)
