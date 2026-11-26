"""
conftest.py — session-wide fixtures and QGIS availability handling.

When QGIS is not installed, a MagicMock is injected into sys.modules for the
entire qgis.* namespace before any test module is imported.  This allows
module-level imports like `from qgis.core import QgsRasterBandStats` in the
source to succeed, so pure-Python unit tests (Layer dataclass, _spec
serialization, _env path detection) can run without a QGIS installation.

Integration tests that require a live QgsApplication are gated by the
`qgis_app` fixture, which skips when only the mock is present.
"""

import json
import os
import sys
from unittest.mock import MagicMock

import pytest

# ---------------------------------------------------------------------------
# QGIS availability — must happen before any qgis_project import
# ---------------------------------------------------------------------------

_QGIS_AVAILABLE: bool = False

try:
    import qgis  # noqa: F401
    _QGIS_AVAILABLE = True
except ImportError:
    _qgis_mock = MagicMock()
    for _mod in [
        "qgis",
        "qgis.core",
        "qgis.gui",
        "qgis.PyQt",
        "qgis.PyQt.QtCore",
        "qgis.PyQt.QtGui",
        "qgis.PyQt.QtWidgets",
    ]:
        sys.modules[_mod] = _qgis_mock
    # Provide a dummy prefix so _env.find_qgis_prefix_path() does not raise
    # after setup_qgis_env() returns True (the mock satisfies `import qgis`).
    os.environ.setdefault("QGIS_PREFIX_PATH", "/mock/qgis")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def qgis_app():
    """Initialize a real QgsApplication for the test session.

    Skips when QGIS is only present as a mock (no actual installation).
    Owns the singleton for the full session so tests never destroy and
    recreate it (which crashes the process on the second creation).
    """
    if not _QGIS_AVAILABLE:
        pytest.skip("QGIS not installed — skipping integration test")

    from qgis.core import QgsApplication
    app = QgsApplication([], False)
    app.initQgis()
    yield app
    app.exitQgis()


@pytest.fixture(scope="session")
def sample_tif(tmp_path_factory):
    """A small 10x10 single-band float32 GeoTIFF, EPSG:4326, values 0-99."""
    if not _QGIS_AVAILABLE:
        pytest.skip("QGIS not installed")
    try:
        import numpy as np
        from osgeo import gdal, osr
    except ImportError:
        pytest.skip("GDAL or numpy not available")

    path = tmp_path_factory.mktemp("data") / "dem.tif"
    driver = gdal.GetDriverByName("GTiff")
    ds = driver.Create(str(path), 10, 10, 1, gdal.GDT_Float32)
    ds.SetGeoTransform([0.0, 1.0, 0.0, 10.0, 0.0, -1.0])
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    ds.SetProjection(srs.ExportToWkt())
    ds.GetRasterBand(1).WriteArray(np.arange(100, dtype=np.float32).reshape(10, 10))
    ds.FlushCache()
    ds = None
    return path


@pytest.fixture(scope="session")
def categorical_tif(tmp_path_factory):
    """A small 10x10 single-band byte GeoTIFF, EPSG:4326, holding the three
    discrete class values 1, 2, 3 — a stand-in for a land-cover/classification
    raster used to exercise paletted styling."""
    if not _QGIS_AVAILABLE:
        pytest.skip("QGIS not installed")
    try:
        import numpy as np
        from osgeo import gdal, osr
    except ImportError:
        pytest.skip("GDAL or numpy not available")

    path = tmp_path_factory.mktemp("data") / "landcover.tif"
    driver = gdal.GetDriverByName("GTiff")
    ds = driver.Create(str(path), 10, 10, 1, gdal.GDT_Byte)
    ds.SetGeoTransform([0.0, 1.0, 0.0, 10.0, 0.0, -1.0])
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    ds.SetProjection(srs.ExportToWkt())
    # Tile the values 1, 2, 3 across the 100 cells so all three classes appear.
    data = (np.arange(100, dtype=np.uint8) % 3 + 1).reshape(10, 10)
    ds.GetRasterBand(1).WriteArray(data)
    ds.FlushCache()
    ds = None
    return path


@pytest.fixture(scope="session")
def sample_nc(tmp_path_factory):
    """A small CF-compliant NetCDF holding multiple variables.

    Layout:
      - root: ``temperature`` (time, lat, lon) — three time steps, so it loads
        as a 3-band raster — and ``precipitation`` (lat, lon).
      - group ``forecast``: ``humidity`` (lat, lon).

    1-D ``lat``/``lon`` coordinate variables give GDAL the georeferencing it
    needs to expose each variable as a valid raster subdataset. Requires the
    ``netCDF4`` package; skips otherwise.
    """
    if not _QGIS_AVAILABLE:
        pytest.skip("QGIS not installed")
    try:
        import numpy as np
        import netCDF4
    except ImportError:
        pytest.skip("netCDF4 or numpy not available")

    path = tmp_path_factory.mktemp("data") / "climate.nc"
    ds = netCDF4.Dataset(str(path), "w")
    ds.createDimension("lat", 5)
    ds.createDimension("lon", 4)
    ds.createDimension("time", 3)

    lat = ds.createVariable("lat", "f4", ("lat",))
    lat.units = "degrees_north"
    lat.standard_name = "latitude"
    lat[:] = np.linspace(10.0, 14.0, 5)

    lon = ds.createVariable("lon", "f4", ("lon",))
    lon.units = "degrees_east"
    lon.standard_name = "longitude"
    lon[:] = np.linspace(0.0, 3.0, 4)

    temp = ds.createVariable("temperature", "f4", ("time", "lat", "lon"))
    temp.units = "K"
    temp[:] = np.arange(3 * 5 * 4, dtype="f4").reshape(3, 5, 4)

    precip = ds.createVariable("precipitation", "f4", ("lat", "lon"))
    precip.units = "mm"
    precip[:] = np.arange(5 * 4, dtype="f4").reshape(5, 4)

    grp = ds.createGroup("forecast")
    hum = grp.createVariable("humidity", "f4", ("lat", "lon"))
    hum.units = "%"
    hum[:] = np.arange(5 * 4, dtype="f4").reshape(5, 4)

    ds.close()
    return path


@pytest.fixture(scope="session")
def datacube_nc(tmp_path_factory):
    """A small NetCDF datacube that the Datacube Viewer provider can read.

    ``elevation`` (y, x) and ``temperature`` (time, y, x) on a projected grid,
    with the CRS (EPSG:32633) in a ``spatial_ref`` grid mapping. Each time step
    of ``temperature`` is 100 warmer than the one before, so a stretch across
    the whole cube is visibly wider than one across the first step. Requires
    ``netCDF4`` (not QGIS: the store is also read without it).
    """
    try:
        import numpy as np
        import netCDF4
    except ImportError:
        pytest.skip("netCDF4 or numpy not available")

    nx, ny, nt = 8, 6, 3
    path = tmp_path_factory.mktemp("data") / "cube.nc"
    with netCDF4.Dataset(str(path), "w") as ds:
        ds.createDimension("time", nt)
        ds.createDimension("y", ny)
        ds.createDimension("x", nx)

        x = ds.createVariable("x", "f8", ("x",))
        x.units = "m"
        x[:] = 500_000.0 + 10.0 * (np.arange(nx) + 0.5)
        y = ds.createVariable("y", "f8", ("y",))
        y.units = "m"
        y[:] = 5_000_000.0 - 10.0 * (np.arange(ny) + 0.5)
        t = ds.createVariable("time", "f8", ("time",))
        t.units = "days since 2024-01-01"
        t.calendar = "standard"
        t[:] = [0.0, 31.0, 59.0]

        crs = ds.createVariable("spatial_ref", "i4", ())
        crs.spatial_ref = "EPSG:32633"

        base = np.arange(ny * nx, dtype="f4").reshape(ny, nx)
        elevation = ds.createVariable("elevation", "f4", ("y", "x"))
        elevation.grid_mapping = "spatial_ref"
        elevation[:] = base
        temperature = ds.createVariable("temperature", "f4", ("time", "y", "x"))
        temperature.grid_mapping = "spatial_ref"
        temperature[:] = base + 100.0 * np.arange(nt, dtype="f4")[:, None, None]
    return path


@pytest.fixture(scope="session")
def sample_2dm(tmp_path_factory):
    """A minimal SMS 2DM mesh: 4 nodes, 2 triangles, with node elevations.

    2DM is a plain-text mesh format read by QGIS's MDAL provider. MDAL derives
    a ``"Bed Elevation"`` scalar dataset group from the node Z values, so this
    fixture exercises mesh loading and scalar styling without needing a separate
    dataset file. No CRS is embedded (typical for 2DM).
    """
    path = tmp_path_factory.mktemp("data") / "terrain.2dm"
    path.write_text(
        "MESH2D\n"
        "ND 1 0.0 0.0 10.0\n"
        "ND 2 1.0 0.0 20.0\n"
        "ND 3 1.0 1.0 30.0\n"
        "ND 4 0.0 1.0 40.0\n"
        "E3T 1 1 2 3 1\n"
        "E3T 2 1 3 4 1\n"
    )
    return path


@pytest.fixture(scope="session")
def sample_ugrid(tmp_path_factory):
    """A UGRID NetCDF mesh with three time steps: 4 nodes, 2 triangles.

    ``depth`` on the nodes is ``10 * step + node``, so a value says which time
    step is shown. Unlike ``sample_2dm`` its dataset group has more than one
    dataset, which is what selecting a mesh slice needs. Requires ``netCDF4``.
    """
    try:
        import numpy as np
        import netCDF4
    except ImportError:
        pytest.skip("netCDF4 or numpy not available")

    path = tmp_path_factory.mktemp("data") / "flood.nc"
    with netCDF4.Dataset(str(path), "w") as ds:
        ds.Conventions = "CF-1.6 UGRID-1.0"
        ds.createDimension("node", 4)
        ds.createDimension("face", 2)
        ds.createDimension("max_face_nodes", 3)
        ds.createDimension("time", 3)
        mesh = ds.createVariable("mesh", "i4", ())
        mesh.cf_role = "mesh_topology"
        mesh.topology_dimension = 2
        mesh.node_coordinates = "node_x node_y"
        mesh.face_node_connectivity = "face_nodes"
        x = ds.createVariable("node_x", "f8", ("node",))
        x.standard_name = "projection_x_coordinate"
        x[:] = [0.0, 1.0, 1.0, 0.0]
        y = ds.createVariable("node_y", "f8", ("node",))
        y.standard_name = "projection_y_coordinate"
        y[:] = [0.0, 0.0, 1.0, 1.0]
        faces = ds.createVariable("face_nodes", "i4", ("face", "max_face_nodes"))
        faces.cf_role = "face_node_connectivity"
        faces.start_index = 0
        faces[:] = [[0, 1, 2], [0, 2, 3]]
        t = ds.createVariable("time", "f8", ("time",))
        t.standard_name = "time"
        t.units = "hours since 2020-01-01 00:00:00"
        t[:] = [0.0, 1.0, 2.0]
        depth = ds.createVariable("depth", "f8", ("time", "node"))
        depth.mesh = "mesh"
        depth.location = "node"
        depth[:] = 10.0 * np.arange(3)[:, None] + np.arange(4)[None, :]
    return path


_GEOJSON_FC = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"name": "A"},
            "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]},
        },
        {
            "type": "Feature",
            "properties": {"name": "B"},
            "geometry": {"type": "Polygon", "coordinates": [[[1, 0], [2, 0], [2, 1], [1, 1], [1, 0]]]},
        },
    ],
}


@pytest.fixture(scope="session")
def vector_file(tmp_path_factory):
    """A minimal two-feature GeoJSON polygon file."""
    path = tmp_path_factory.mktemp("data") / "regions.geojson"
    path.write_text(json.dumps(_GEOJSON_FC))
    return path


@pytest.fixture(scope="session")
def gpkg_file(tmp_path_factory):
    """A minimal GeoPackage vector file."""
    if not _QGIS_AVAILABLE:
        pytest.skip("QGIS not installed")
    try:
        from osgeo import ogr, osr
    except ImportError:
        pytest.skip("GDAL/OGR not available")
    path = tmp_path_factory.mktemp("data") / "regions.gpkg"
    driver = ogr.GetDriverByName("GPKG")
    ds = driver.CreateDataSource(str(path))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    layer = ds.CreateLayer("regions", srs, ogr.wkbPolygon)
    layer.CreateField(ogr.FieldDefn("name", ogr.OFTString))
    for coords, name in [([[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]], "A"),
                         ([[1, 0], [2, 0], [2, 1], [1, 1], [1, 0]], "B")]:
        ring = ogr.Geometry(ogr.wkbLinearRing)
        for x, y in coords:
            ring.AddPoint(x, y)
        poly = ogr.Geometry(ogr.wkbPolygon)
        poly.AddGeometry(ring)
        feat = ogr.Feature(layer.GetLayerDefn())
        feat.SetGeometry(poly)
        feat.SetField("name", name)
        layer.CreateFeature(feat)
    ds = None
    return path


@pytest.fixture(scope="session")
def shp_file(tmp_path_factory):
    """A minimal Shapefile."""
    if not _QGIS_AVAILABLE:
        pytest.skip("QGIS not installed")
    try:
        from osgeo import ogr, osr
    except ImportError:
        pytest.skip("GDAL/OGR not available")
    path = tmp_path_factory.mktemp("data") / "regions.shp"
    driver = ogr.GetDriverByName("ESRI Shapefile")
    ds = driver.CreateDataSource(str(path))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    lyr = ds.CreateLayer("regions", srs, ogr.wkbPolygon)
    for coords in [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]],
                   [[1, 0], [2, 0], [2, 1], [1, 1], [1, 0]]]:
        ring = ogr.Geometry(ogr.wkbLinearRing)
        for x, y in coords:
            ring.AddPoint(x, y)
        poly = ogr.Geometry(ogr.wkbPolygon)
        poly.AddGeometry(ring)
        feat = ogr.Feature(lyr.GetLayerDefn())
        feat.SetGeometry(poly)
        lyr.CreateFeature(feat)
    ds = None
    return path


@pytest.fixture(scope="session")
def kml_file(tmp_path_factory):
    """A minimal KML file."""
    path = tmp_path_factory.mktemp("data") / "regions.kml"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<kml xmlns="http://www.opengis.net/kml/2.2">'
        "<Document>"
        "<Placemark><name>A</name>"
        "<Polygon><outerBoundaryIs><LinearRing>"
        "<coordinates>0,0 1,0 1,1 0,1 0,0</coordinates>"
        "</LinearRing></outerBoundaryIs></Polygon></Placemark>"
        "</Document></kml>"
    )
    return path


@pytest.fixture(scope="session")
def flatgeobuf_file(tmp_path_factory):
    """A minimal FlatGeobuf file created via OGR."""
    if not _QGIS_AVAILABLE:
        pytest.skip("QGIS not installed")
    try:
        from osgeo import ogr, osr
    except ImportError:
        pytest.skip("GDAL/OGR not available")
    driver = ogr.GetDriverByName("FlatGeobuf")
    if driver is None:
        pytest.skip("FlatGeobuf driver not available in this GDAL build")
    path = tmp_path_factory.mktemp("data") / "regions.fgb"
    ds = driver.CreateDataSource(str(path))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    lyr = ds.CreateLayer("regions", srs, ogr.wkbPolygon)
    ring = ogr.Geometry(ogr.wkbLinearRing)
    for x, y in [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]:
        ring.AddPoint(x, y)
    poly = ogr.Geometry(ogr.wkbPolygon)
    poly.AddGeometry(ring)
    feat = ogr.Feature(lyr.GetLayerDefn())
    feat.SetGeometry(poly)
    lyr.CreateFeature(feat)
    ds = None
    return path
