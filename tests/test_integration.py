"""
Integration tests — require a QGIS installation in the current Python process.
Run with:  pytest -m qgis
Skip with: pytest -m "not qgis"
"""
import pytest

# Skip collection if qgis_project itself cannot be imported (no QGIS, no launcher).
qgis_project = pytest.importorskip("qgis_project", reason="qgis_project not importable")
Project = qgis_project.Project
RasterLayer = qgis_project.RasterLayer
RasterStyleBW = qgis_project.RasterStyleBW
RasterStylePaletted = qgis_project.RasterStylePaletted
MeshLayer = qgis_project.MeshLayer
MeshStyleScalar = qgis_project.MeshStyleScalar
WebLayer = qgis_project.WebLayer


pytestmark = pytest.mark.qgis


@pytest.fixture(autouse=True)
def _fresh_project():
    """Clear the QgsProject singleton before each test to prevent state leakage."""
    from qgis.core import QgsProject
    QgsProject.instance().clear()
    yield


def test_project_initializes(qgis_app):
    project = Project()
    project.exit()


def test_add_raster_layer_links_qgis_object(qgis_app, sample_tif):
    project = Project()
    layer = RasterLayer(file=str(sample_tif))
    project.add_layer(layer)
    assert hasattr(layer, "qgis_layer")
    assert layer.qgis_layer.isValid()
    project.exit()


def test_raster_layer_extent_after_add(qgis_app, sample_tif):
    project = Project()
    layer = RasterLayer(file=str(sample_tif))
    project.add_layer(layer)
    extent = layer.get_layer_extent()
    assert extent is not None
    assert not extent.isEmpty()
    project.exit()


def test_raster_nodata_masks_value_in_statistics(qgis_app, sample_tif):
    # Values are 0-99; masking 0 moves the minimum to 1.
    project = Project()
    layer = RasterLayer(file=str(sample_tif), nodata=0)
    project.add_layer(layer)
    assert layer.get_layer_min() == 1.0
    project.exit()


def test_raster_nodata_accepts_several_values(qgis_app, sample_tif):
    project = Project()
    layer = RasterLayer(file=str(sample_tif), nodata=[0, 1, 99])
    project.add_layer(layer)
    assert layer.get_layer_min() == 2.0
    assert layer.get_layer_max() == 98.0
    project.exit()


def test_raster_nodata_replaces_the_declared_value(qgis_app, tmp_path):
    import numpy as np
    from osgeo import gdal

    path = str(tmp_path / "declared.tif")
    ds = gdal.GetDriverByName("GTiff").Create(path, 10, 10, 1, gdal.GDT_Float32)
    ds.SetGeoTransform([0.0, 1.0, 0.0, 10.0, 0.0, -1.0])
    band = ds.GetRasterBand(1)
    band.WriteArray(np.arange(100, dtype=np.float32).reshape(10, 10))
    band.SetNoDataValue(0.0)
    ds.FlushCache()
    ds = None

    def lowest(**kwargs):
        from qgis.core import QgsProject

        QgsProject.instance().clear()
        project = Project()
        layer = RasterLayer(file=path, **kwargs)
        project.add_layer(layer)
        value = layer.get_layer_min()
        project.exit()
        return value

    assert lowest() == 1.0  # the file's own nodata
    assert lowest(nodata=[]) == 0.0  # switched off
    assert lowest(nodata=5) == 0.0  # replaced, so 0 shows again


def test_add_layer_nodata_keyword_builds_raster_layer(qgis_app, sample_tif):
    project = Project()
    project.add_layer(str(sample_tif), nodata=0)
    project.exit()


def test_raster_style_bw_sets_gray_renderer(qgis_app, sample_tif):
    from qgis.core import QgsSingleBandGrayRenderer
    project = Project()
    layer = RasterLayer(file=str(sample_tif), style=RasterStyleBW(vmin=0.0, vmax=99.0))
    project.add_layer(layer)
    assert isinstance(layer.qgis_layer.renderer(), QgsSingleBandGrayRenderer)
    project.exit()


def test_raster_style_bw_contrast_enhancement(qgis_app, sample_tif):
    vmin, vmax = 10.0, 90.0
    project = Project()
    layer = RasterLayer(file=str(sample_tif), style=RasterStyleBW(vmin=vmin, vmax=vmax))
    project.add_layer(layer)
    ce = layer.qgis_layer.renderer().contrastEnhancement()
    assert ce.minimumValue() == vmin
    assert ce.maximumValue() == vmax
    project.exit()


def test_raster_style_paletted_explicit_colors(qgis_app, categorical_tif):
    from qgis.core import QgsPalettedRasterRenderer
    project = Project()
    layer = RasterLayer(
        file=str(categorical_tif),
        style=RasterStylePaletted(
            colors={1: "#ff0000", 2: "#00ff00", 3: "#0000ff"},
            labels={1: "Forest", 2: "Urban"},
        ),
    )
    project.add_layer(layer)
    renderer = layer.qgis_layer.renderer()
    assert isinstance(renderer, QgsPalettedRasterRenderer)

    classes = {c.value: c for c in renderer.classes()}
    assert set(classes) == {1, 2, 3}
    assert classes[1].color.name() == "#ff0000"
    assert classes[3].color.name() == "#0000ff"
    # Explicit labels win; values without one fall back to the numeric value.
    assert classes[1].label == "Forest"
    assert classes[3].label == "3"
    project.exit()


def test_raster_style_paletted_auto_detects_classes(qgis_app, categorical_tif):
    from qgis.core import QgsPalettedRasterRenderer
    project = Project()
    layer = RasterLayer(file=str(categorical_tif), style=RasterStylePaletted())
    project.add_layer(layer)
    renderer = layer.qgis_layer.renderer()
    assert isinstance(renderer, QgsPalettedRasterRenderer)
    # The three distinct band values are discovered from the raster itself.
    assert {c.value for c in renderer.classes()} == {1, 2, 3}
    project.exit()


def test_project_save_creates_file(qgis_app, sample_tif, tmp_path):
    project = Project()
    project.add_layer(RasterLayer(file=str(sample_tif)))
    out = tmp_path / "test.qgz"
    project.save(str(out))
    assert out.exists()
    project.exit()


def test_layer_hidden_visibility(qgis_app, sample_tif):
    from qgis.core import QgsProject
    project = Project()
    layer = RasterLayer(file=str(sample_tif), visible=False)
    project.add_layer(layer)
    node = QgsProject.instance().layerTreeRoot().findLayer(layer.qgis_layer.id())
    assert not node.isVisible()
    project.exit()


def test_add_vector_layer(qgis_app, vector_file):
    project = Project()
    project.add_layer(str(vector_file))
    project.exit()


# ---------------------------------------------------------------------------
# NetCDF — multi-variable container support
# ---------------------------------------------------------------------------

def test_netcdf_adds_all_variables_by_default(qgis_app, sample_nc):
    from qgis.core import QgsProject
    project = Project()
    project.add_layer(str(sample_nc))
    layers = QgsProject.instance().mapLayers().values()
    names = {l.name() for l in layers}
    # temperature, precipitation (root) + humidity (group) all expand.
    assert "climate.nc : temperature" in names
    assert "climate.nc : precipitation" in names
    assert all(l.isValid() for l in layers)
    project.exit()


def test_netcdf_single_variable_selection(qgis_app, sample_nc):
    from qgis.core import QgsProject
    project = Project()
    project.add_layer(str(sample_nc), variable="temperature")
    layers = list(QgsProject.instance().mapLayers().values())
    assert len(layers) == 1
    layer = layers[0]
    assert layer.isValid()
    assert layer.name() == "climate.nc : temperature"
    # The source is addressed through GDAL's NetCDF subdataset syntax.
    assert "NETCDF" in layer.source()
    assert "temperature" in layer.source()
    project.exit()


def test_netcdf_variable_subset_selection(qgis_app, sample_nc):
    from qgis.core import QgsProject
    project = Project()
    project.add_layer(str(sample_nc), variable=["temperature", "precipitation"])
    names = {l.name() for l in QgsProject.instance().mapLayers().values()}
    assert names == {"climate.nc : temperature", "climate.nc : precipitation"}
    project.exit()


def test_netcdf_unknown_variable_is_skipped(qgis_app, sample_nc):
    from qgis.core import QgsProject
    project = Project()
    project.add_layer(str(sample_nc), variable="does_not_exist")
    assert len(QgsProject.instance().mapLayers()) == 0
    project.exit()


def test_netcdf_time_dimension_is_multiband(qgis_app, sample_nc):
    from qgis.core import QgsProject
    project = Project()
    project.add_layer(str(sample_nc), variable="temperature")
    layer = next(iter(QgsProject.instance().mapLayers().values()))
    # The 3-step time dimension surfaces as three raster bands.
    assert layer.bandCount() == 3
    project.exit()


def test_netcdf_nested_group_maps_to_layer_group(qgis_app, sample_nc):
    from qgis.core import QgsLayerTreeGroup, QgsProject
    from qgis_project import list_raster_variables

    # Skip if this GDAL build doesn't expose the grouped variable as a subdataset.
    if not any("humidity" in v for v in list_raster_variables(str(sample_nc))):
        pytest.skip("GDAL build does not expose NetCDF-4 group variables")

    project = Project()
    project.add_layer(str(sample_nc), variable="/forecast/humidity")
    root = QgsProject.instance().layerTreeRoot()
    groups = [c.name() for c in root.children() if isinstance(c, QgsLayerTreeGroup)]
    assert "forecast" in groups
    project.exit()


# ---------------------------------------------------------------------------
# Mesh layers (MDAL provider)
# ---------------------------------------------------------------------------

def _skip_without_mdal(sample_2dm):
    """Skip if this QGIS build cannot read meshes (MDAL provider missing)."""
    from qgis.core import QgsMeshLayer
    if not QgsMeshLayer(str(sample_2dm), "probe", "mdal").isValid():
        pytest.skip("MDAL mesh provider unavailable in this QGIS build")


def test_add_mesh_layer_is_valid(qgis_app, sample_2dm):
    from qgis.core import QgsMeshLayer, QgsProject
    _skip_without_mdal(sample_2dm)
    project = Project()
    layer = MeshLayer(file=str(sample_2dm))
    project.add_layer(layer)
    assert layer.qgis_layer.isValid()
    assert isinstance(layer.qgis_layer, QgsMeshLayer)
    assert len(QgsProject.instance().mapLayers()) == 1
    project.exit()


def test_mesh_layer_has_variables(qgis_app, sample_2dm):
    _skip_without_mdal(sample_2dm)
    project = Project()
    layer = MeshLayer(file=str(sample_2dm))
    project.add_layer(layer)
    # MDAL derives a scalar group (e.g. "Bed Elevation") from the 2DM node Zs.
    groups = layer.get_variables()
    assert len(groups) >= 1
    project.exit()


def test_list_mesh_variables_helper(qgis_app, sample_2dm):
    from qgis_project import list_mesh_variables
    _skip_without_mdal(sample_2dm)
    groups = list_mesh_variables(str(sample_2dm))
    assert len(groups) >= 1


def test_mesh_scalar_style_sets_active_group_and_ramp(qgis_app, sample_2dm):
    _skip_without_mdal(sample_2dm)
    project = Project()
    layer = MeshLayer(file=str(sample_2dm), style=MeshStyleScalar(colormap="Viridis"))
    project.add_layer(layer)
    settings = layer.qgis_layer.rendererSettings()
    active = settings.activeScalarDatasetGroup()
    assert active >= 0
    # The scalar renderer now carries a classified color ramp shader.
    shader = settings.scalarSettings(active).colorRampShader()
    assert len(shader.colorRampItemList()) > 0
    project.exit()


def test_mesh_scalar_style_explicit_limits(qgis_app, sample_2dm):
    _skip_without_mdal(sample_2dm)
    project = Project()
    layer = MeshLayer(
        file=str(sample_2dm), style=MeshStyleScalar(vmin=0.0, vmax=100.0)
    )
    project.add_layer(layer)
    settings = layer.qgis_layer.rendererSettings()
    scalar = settings.scalarSettings(settings.activeScalarDatasetGroup())
    assert scalar.classificationMinimum() == 0.0
    assert scalar.classificationMaximum() == 100.0
    project.exit()


def test_mesh_variable_by_name_activates(qgis_app, sample_2dm):
    _skip_without_mdal(sample_2dm)
    project = Project()
    # Discover the real group name, then request it explicitly with no style.
    probe = MeshLayer(file=str(sample_2dm))
    project.add_layer(probe)
    group_name = probe.get_variables()[0]
    project.exit()

    from qgis.core import QgsProject
    QgsProject.instance().clear()
    project = Project()
    layer = MeshLayer(file=str(sample_2dm), variable=group_name)
    project.add_layer(layer)
    settings = layer.qgis_layer.rendererSettings()
    assert settings.activeScalarDatasetGroup() >= 0
    project.exit()


def test_mesh_slice_sets_static_dataset_index(qgis_app, sample_2dm):
    _skip_without_mdal(sample_2dm)
    project = Project()
    layer = MeshLayer(file=str(sample_2dm), slice=0, style=MeshStyleScalar())
    project.add_layer(layer)
    settings = layer.qgis_layer.rendererSettings()
    group = settings.activeScalarDatasetGroup()
    index = layer.qgis_layer.staticScalarDatasetIndex()
    assert index.group() == group
    assert index.dataset() == 0
    project.exit()


def test_mesh_slice_out_of_range_keeps_default(qgis_app, sample_2dm):
    _skip_without_mdal(sample_2dm)
    project = Project()
    layer = MeshLayer(file=str(sample_2dm), slice=9999, style=MeshStyleScalar())
    project.add_layer(layer)
    assert layer.qgis_layer.isValid()
    assert layer.qgis_layer.staticScalarDatasetIndex().dataset() == 0
    project.exit()


def _static_scalar(qgis_layer):
    index = qgis_layer.staticScalarDatasetIndex()
    group = qgis_layer.rendererSettings().activeScalarDatasetGroup()
    return index.group() == group, index.dataset()


def test_mesh_slice_shows_that_time_step(qgis_app, sample_2dm, sample_ugrid):
    _skip_without_mdal(sample_2dm)
    project = Project()
    layer = MeshLayer(file=str(sample_ugrid), variable="depth", slice=2, style=MeshStyleScalar())
    project.add_layer(layer)
    qgis_layer = layer.qgis_layer
    assert _static_scalar(qgis_layer) == (True, 2)
    assert not qgis_layer.temporalProperties().isActive(), "a fixed step, not the project's time"
    shown = qgis_layer.dataProvider().datasetValue(qgis_layer.staticScalarDatasetIndex(), 1)
    assert shown.scalar() == 21.0  # depth = 10 * step + node
    project.exit()


def test_mesh_slice_survives_saving(qgis_app, sample_2dm, sample_ugrid, tmp_path):
    from qgis.core import QgsProject
    _skip_without_mdal(sample_2dm)
    project = Project()
    project.add_layer(
        MeshLayer(file=str(sample_ugrid), variable="depth", slice=1, style=MeshStyleScalar())
    )
    path = tmp_path / "mesh.qgz"
    project.save(str(path))
    project.exit()

    reopened = QgsProject()
    assert reopened.read(str(path))
    (qgis_layer,) = reopened.mapLayers().values()
    assert _static_scalar(qgis_layer) == (True, 1)
    assert not qgis_layer.temporalProperties().isActive()


def test_mesh_slice_out_of_range_keeps_the_time_animation(
    qgis_app, sample_2dm, sample_ugrid, caplog, monkeypatch
):
    import logging
    _skip_without_mdal(sample_2dm)
    # The package logger writes to stderr and does not propagate, so caplog,
    # which listens on the root logger, would not see the warning.
    monkeypatch.setattr(logging.getLogger("qgis_project"), "propagate", True)
    project = Project()
    layer = MeshLayer(file=str(sample_ugrid), variable="depth", slice=3, style=MeshStyleScalar())
    project.add_layer(layer)
    assert layer.qgis_layer.isValid()
    assert layer.qgis_layer.temporalProperties().isActive()
    assert "Time step 3 out of range" in caplog.text
    project.exit()


def test_mesh_layer_in_group(qgis_app, sample_2dm):
    from qgis.core import QgsLayerTreeGroup, QgsProject
    _skip_without_mdal(sample_2dm)
    project = Project()
    project.add_layer(MeshLayer(file=str(sample_2dm), group="hydro"))
    root = QgsProject.instance().layerTreeRoot()
    assert any(
        isinstance(c, QgsLayerTreeGroup) and c.name() == "hydro"
        for c in root.children()
    )
    project.exit()


# ---------------------------------------------------------------------------
# Format coverage — one test per common file format
# ---------------------------------------------------------------------------

def test_load_gpkg(qgis_app, gpkg_file):
    project = Project()
    project.add_layer(str(gpkg_file))
    from qgis.core import QgsProject
    assert len(QgsProject.instance().mapLayers()) == 1
    project.exit()


def test_load_shp(qgis_app, shp_file):
    project = Project()
    project.add_layer(str(shp_file))
    from qgis.core import QgsProject
    assert len(QgsProject.instance().mapLayers()) == 1
    project.exit()


def test_load_kml(qgis_app, kml_file):
    project = Project()
    project.add_layer(str(kml_file))
    from qgis.core import QgsProject
    assert len(QgsProject.instance().mapLayers()) == 1
    project.exit()


def test_load_flatgeobuf(qgis_app, flatgeobuf_file):
    project = Project()
    project.add_layer(str(flatgeobuf_file))
    from qgis.core import QgsProject
    assert len(QgsProject.instance().mapLayers()) == 1
    project.exit()


def test_layer_group(qgis_app, sample_tif):
    from qgis.core import QgsLayerTreeGroup, QgsProject
    project = Project()
    project.add_layer(RasterLayer(file=str(sample_tif), group="terrain"))
    root = QgsProject.instance().layerTreeRoot()
    groups = [c for c in root.children() if isinstance(c, QgsLayerTreeGroup)]
    assert any(g.name() == "terrain" for g in groups)
    project.exit()


def test_project_crs_constructor(qgis_app):
    from qgis.core import QgsProject
    project = Project(crs="EPSG:3857")
    assert QgsProject.instance().crs().authid() == "EPSG:3857"
    project.exit()


def test_project_crs_int_form(qgis_app):
    from qgis.core import QgsProject
    project = Project(crs=3857)
    assert QgsProject.instance().crs().authid() == "EPSG:3857"
    project.exit()


def test_project_set_crs(qgis_app):
    from qgis.core import QgsProject
    project = Project()
    project.set_crs(32632)
    assert QgsProject.instance().crs().authid() == "EPSG:32632"
    project.exit()


def test_layer_crs_field_not_mutated(qgis_app, sample_tif):
    project = Project()
    layer = RasterLayer(file=str(sample_tif), crs=4326)
    project.add_layer(layer)
    assert layer.crs == 4326  # must remain int, not coerced to "EPSG:4326"
    project.exit()


def test_add_web_layer_osm(qgis_app):
    from qgis.core import QgsProject
    project = Project()
    project.add_layer(WebLayer.osm())
    layers = QgsProject.instance().mapLayers()
    assert len(layers) == 1
    project.exit()


def test_add_web_layer_group(qgis_app):
    from qgis.core import QgsLayerTreeGroup, QgsProject
    project = Project()
    project.add_layer(WebLayer.osm(group="Background"))
    root = QgsProject.instance().layerTreeRoot()
    groups = [c for c in root.children() if isinstance(c, QgsLayerTreeGroup)]
    assert any(g.name() == "Background" for g in groups)
    project.exit()


def test_process_buffer_to_file(qgis_app, vector_file, tmp_path):
    from qgis.core import QgsProject
    project = Project()
    out = str(tmp_path / "buffer.gpkg")
    project.process("native:buffer", {"INPUT": str(vector_file), "DISTANCE": 0.1, "OUTPUT": out}, name="Buffered")
    assert (tmp_path / "buffer.gpkg").exists()
    layers = QgsProject.instance().mapLayers()
    assert len(layers) == 1
    project.exit()


def test_process_buffer_memory(qgis_app, vector_file):
    from qgis.core import QgsProject
    project = Project()
    project.process("native:buffer", {"INPUT": str(vector_file), "DISTANCE": 0.1, "OUTPUT": "memory:"}, name="Buffered")
    layers = QgsProject.instance().mapLayers()
    assert len(layers) == 1
    project.exit()


def test_process_result_in_group(qgis_app, vector_file, tmp_path):
    from qgis.core import QgsLayerTreeGroup, QgsProject
    project = Project()
    out = str(tmp_path / "buf.gpkg")
    project.process("native:buffer", {"INPUT": str(vector_file), "DISTANCE": 0.1, "OUTPUT": out},
                    name="Buffered", group="Results")
    root = QgsProject.instance().layerTreeRoot()
    groups = [c for c in root.children() if isinstance(c, QgsLayerTreeGroup)]
    assert any(g.name() == "Results" for g in groups)
    project.exit()
