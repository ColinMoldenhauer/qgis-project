"""
Datacube layers, and raster layers read through a chosen provider.

The tests that build or serialize layer specs need neither QGIS nor the
datacube package. Reading a store needs the `qgis-datacube-viewer` package;
making QGIS layers (marked `qgis`) needs QGIS as well.
"""
import pytest

from qgis_project._spec import from_dict, from_json, to_dict, to_json
from qgis_project._subprocess import SubprocessProject
from qgis_project.layer import (
    DATACUBE_PROVIDER,
    DatacubeLayer,
    RasterLayer,
    layer_from_path,
)
from qgis_project.style import RasterStyleBW


# ---------------------------------------------------------------------------
# Choosing the layer class
# ---------------------------------------------------------------------------

def test_datacube_layer_defaults():
    layer = DatacubeLayer("cube.zarr")
    assert isinstance(layer, RasterLayer)
    assert layer.provider == DATACUBE_PROVIDER
    assert layer.variable is None
    assert layer.dataset == ""
    assert layer.indices == {}
    assert layer.ref is None

def test_raster_layer_detects_its_provider_by_default():
    assert RasterLayer("dem.tif").provider is None

def test_layer_from_path_datacube_provider_builds_datacube_layer():
    layer = layer_from_path("dem.zarr", provider=DATACUBE_PROVIDER)
    assert type(layer) is DatacubeLayer

def test_layer_from_path_netcdf_with_datacube_provider_is_a_datacube():
    layer = layer_from_path("cube.nc", provider=DATACUBE_PROVIDER, variable="temperature")
    assert type(layer) is DatacubeLayer
    assert layer.variable == "temperature"

@pytest.mark.parametrize(
    "keyword, value",
    [
        ("dataset", "utm32"),
        ("indices", {"time": 2}),
        ("ref", "tag:v1"),
        ("pin_snapshot", True),
        ("resampling", "nearest"),
        ("level_strategy", "base"),
        ("level_name", "2"),
        ("composite", True),
        ("subset", {"time": {"from": "2020"}}),
    ],
)
def test_layer_from_path_datacube_keyword_builds_datacube_layer(keyword, value):
    layer = layer_from_path("cube.zarr", **{keyword: value})
    assert type(layer) is DatacubeLayer
    assert getattr(layer, keyword) == value

def test_layer_from_path_other_provider_builds_raster_layer():
    layer = layer_from_path("dem.tif", provider="gdal")
    assert type(layer) is RasterLayer
    assert layer.provider == "gdal"


# ---------------------------------------------------------------------------
# Serialization (the subprocess executor rebuilds layers from JSON)
# ---------------------------------------------------------------------------

def test_datacube_layer_json_round_trip():
    layer = DatacubeLayer(
        "s3://bucket/cube.zarr",
        variable="temperature",
        dataset="utm32",
        indices={"time": 2},
        ref="tag:v1",
        style=RasterStyleBW(vmin=0, vmax=10),
        pin_snapshot=True,
        resampling="nearest",
        level_name="2",
        composite=True,
        crs=32633,
    )
    (restored,), _, _ = from_json(to_json([layer], "out.qgz"))
    assert restored == layer

def test_a_subset_round_trips_through_json():
    layer = DatacubeLayer(
        "cube.zarr",
        subset={"time": slice("2020-01", "2020-12"), "sensor": ["AMSR2", "SMAP"], "depth": 10},
    )
    (restored,), _, _ = from_json(to_json([layer], "out.qgz"))
    assert restored == layer
    assert restored.subset["time"] == {"from": "2020-01", "to": "2020-12"}

def test_a_slice_becomes_a_range():
    assert DatacubeLayer("c.zarr", subset={"t": slice(None, 5)}).subset == {"t": {"to": 5}}
    with pytest.raises(ValueError, match="cannot have a step"):
        DatacubeLayer("c.zarr", subset={"t": slice(0, 10, 2)})

def test_raster_layer_provider_round_trip():
    layer = RasterLayer("url=cube.zarr&bands=elevation", provider="some_provider")
    (restored,), _, _ = from_dict(to_dict([layer], "out.qgz"))
    assert restored == layer

def test_subprocess_add_datacube_layer_accumulates():
    proj = SubprocessProject()
    proj.add_datacube_layer("cube.zarr", variable="temperature", indices={"time": 1})
    (layer,) = proj._layers
    assert type(layer) is DatacubeLayer
    assert layer.indices == {"time": 1}


# ---------------------------------------------------------------------------
# Reading stores (needs qgis-datacube-viewer, not QGIS)
# ---------------------------------------------------------------------------

def test_layer_uri_carries_every_field():
    pytest.importorskip("datacube_viewer.layeruri")
    from qgis_project._datacube import layer_uri

    uri = layer_uri(
        "C:/data/my cube & more.zarr",
        dataset="utm32",
        ref="tag:v1",
        variable="temperature",
        indices={"time": 2, "sensor": 1},
    )
    assert uri.store_uri == "C:/data/my cube & more.zarr"
    assert uri.dataset == "utm32"
    assert uri.ref.label == "tag:v1"
    assert uri.bands == ("temperature",)
    assert dict(uri.indices) == {"time": 2, "sensor": 1}

def test_layer_uri_carries_the_subset():
    layer_uri = _layer_uri_with_subsets()
    uri = layer_uri("cube.zarr", subset={"time": [3, 4, 5, 9], "sensor": (0,)})
    assert dict(uri.subset) == {"time": (3, 4, 5, 9), "sensor": (0,)}

def _layer_uri_with_subsets():
    layeruri = pytest.importorskip("datacube_viewer.layeruri")
    if not hasattr(layeruri, "decode_subset"):
        pytest.skip("qgis-datacube-viewer predates subsets")
    from qgis_project._datacube import layer_uri

    return layer_uri

def test_layer_uri_carries_the_rendering_options():
    pytest.importorskip("datacube_viewer.layeruri")
    from qgis_project._datacube import layer_uri

    uri = layer_uri(
        "cube.zarr", resampling="nearest", level_strategy="coarsest", crs=32633
    )
    assert uri.resampling == "nearest"
    assert uri.level_strategy == "coarsest"
    assert uri.crs_override == "EPSG:32633"

def test_a_level_name_alone_means_that_level():
    pytest.importorskip("datacube_viewer.layeruri")
    from qgis_project._datacube import layer_uri

    uri = layer_uri("cube.zarr", level_name="2")
    assert (uri.level_strategy, uri.level_name) == ("manual", "2")

@pytest.mark.parametrize(
    "option", [{"resampling": "cubic"}, {"level_strategy": "finest"}]
)
def test_layer_uri_refuses_an_unknown_rendering_option(option):
    pytest.importorskip("datacube_viewer.layeruri")
    from qgis_project._datacube import layer_uri

    with pytest.raises(ValueError, match="Unknown"):
        layer_uri("cube.zarr", **option)

@pytest.mark.parametrize(
    "nodata, expected",
    [(None, None), ([], ()), (-9999, (-9999.0,)), ([0, 1.5], (0.0, 1.5))],
)
def test_layer_uri_carries_the_nodata_override(nodata, expected):
    pytest.importorskip("datacube_viewer.layeruri")
    from qgis_project._datacube import layer_uri

    assert layer_uri("cube.zarr", nodata=nodata).nodata == expected

def test_layer_uri_follows_branch_main_by_default():
    pytest.importorskip("datacube_viewer.layeruri")
    from qgis_project._datacube import layer_uri

    uri = layer_uri("cube.zarr")
    assert uri.ref.label == "branch:main"
    assert uri.bands == ()

def _resolve_both(datacube_nc, subset):
    core = pytest.importorskip("datacube_viewer.core")
    if not hasattr(core, "select_opening"):
        pytest.skip("qgis-datacube-viewer predates choosing steps by value")
    from qgis_project._datacube import layer_uri, resolve_subset

    return resolve_subset(layer_uri(str(datacube_nc)), subset)

def _resolve(datacube_nc, subset):
    return _resolve_both(datacube_nc, subset)[0]

def _opening(datacube_nc, subset):
    return _resolve_both(datacube_nc, subset)[1]

@pytest.mark.parametrize(
    "subset, steps",
    [
        ({"from": "2024-02"}, (1, 2)),
        ({"to": "2024-02-01"}, (0, 1)),
        (["2024-02-29", "2024-01"], (0, 2)),
        ("2024", (0, 1, 2)),
    ],
)
def test_a_subset_is_chosen_by_date(datacube_nc, subset, steps):
    assert _resolve(datacube_nc, {"time": subset}) == {"time": steps}

@pytest.mark.parametrize(
    "subset, opening",
    [
        ({"time": {"from": "2024-02", "at": "2024-02-29"}}, {"time": 2}),
        ({"time": {"at": "2024-02"}}, {"time": 1}),
        ({"time": {"from": "2024-02"}}, {}),
    ],
)
def test_at_chooses_the_opening_step(datacube_nc, subset, opening):
    assert _opening(datacube_nc, subset) == opening

def test_an_at_outside_the_range_says_why(datacube_nc):
    with pytest.raises(ValueError, match="opens at '2024-01-01', which lies outside it"):
        _opening(datacube_nc, {"time": {"from": "2024-02", "at": "2024-01-01"}})

@pytest.mark.parametrize(
    "subset, message",
    [
        ({"tiem": "2024"}, "No dimension 'tiem'.*Its dimensions: time"),
        ({"time": "2025"}, "'2025' is not on axis 'time'"),
        ({"time": {"from": "2030"}}, "Nothing on 'time'"),
    ],
)
def test_a_subset_off_the_cube_says_why(datacube_nc, subset, message):
    with pytest.raises(ValueError, match=message):
        _resolve(datacube_nc, subset)

def test_a_subset_of_an_unreadable_store_is_a_value_error(tmp_path):
    with pytest.raises(ValueError):
        _resolve(tmp_path / "missing.zarr", {"time": "2024"})

def test_list_datacube_variables(datacube_nc):
    pytest.importorskip("datacube_viewer.core")
    from qgis_project import list_datacube_variables

    assert sorted(list_datacube_variables(str(datacube_nc))) == ["elevation", "temperature"]

def test_list_datacube_variables_unknown_dataset(datacube_nc):
    pytest.importorskip("datacube_viewer.core")
    from qgis_project import list_datacube_variables

    with pytest.raises(ValueError, match="No dataset"):
        list_datacube_variables(str(datacube_nc), dataset="nope")


# ---------------------------------------------------------------------------
# Choosing the provider in QGIS (needs QGIS)
# ---------------------------------------------------------------------------

def _layers_by_name():
    from qgis.core import QgsProject

    return {layer.name(): layer for layer in QgsProject.instance().mapLayers().values()}

@pytest.fixture
def project(qgis_app):
    from qgis.core import QgsProject
    from qgis_project import Project

    QgsProject.instance().clear()
    return Project()

@pytest.mark.qgis
def test_forced_gdal_provider(project, sample_tif):
    project.add_layer(str(sample_tif), provider="gdal")
    (qgis_layer,) = _layers_by_name().values()
    assert qgis_layer.isValid()
    assert qgis_layer.providerType() == "gdal"

@pytest.mark.qgis
def test_unknown_provider_adds_nothing(project, sample_tif):
    layer = RasterLayer(str(sample_tif), provider="no_such_provider")
    project.add_layer(layer)
    assert not hasattr(layer, "qgis_layer")
    assert _layers_by_name() == {}

@pytest.mark.qgis
def test_ensure_provider_knows_qgis_own_providers(qgis_app):
    from qgis_project.utils import ensure_provider

    assert ensure_provider("gdal")

@pytest.mark.qgis
def test_ensure_provider_registers_through_entry_points(qgis_app, monkeypatch):
    from qgis_project import utils

    calls = []

    class FakeEntryPoint:
        name = "qgis_project_test_provider"
        value = "tests:register"

        def load(self):
            return lambda: calls.append(self.name)

    monkeypatch.setattr(utils, "_provider_entry_points", lambda: [FakeEntryPoint()])
    # The fake registers nothing, so the provider is still missing afterwards.
    assert utils.ensure_provider("qgis_project_test_provider") is False
    assert calls == ["qgis_project_test_provider"]


# ---------------------------------------------------------------------------
# Datacube layers in QGIS (needs QGIS and qgis-datacube-viewer)
# ---------------------------------------------------------------------------

@pytest.fixture
def datacube_project(project):
    pytest.importorskip("datacube_viewer.provider")
    return project

@pytest.mark.qgis
def test_add_datacube_layer_adds_one_layer_per_variable(datacube_project, datacube_nc):
    datacube_project.add_datacube_layer(str(datacube_nc))
    layers = _layers_by_name()
    assert sorted(layers) == ["cube.nc : elevation", "cube.nc : temperature"]
    for qgis_layer in layers.values():
        assert qgis_layer.isValid()
        assert qgis_layer.providerType() == DATACUBE_PROVIDER
        assert qgis_layer.bandCount() == 1

@pytest.mark.qgis
def test_datacube_variable_name_and_slice(datacube_project, datacube_nc):
    datacube_project.add_layer(
        DatacubeLayer(
            str(datacube_nc), variable="temperature", indices={"time": 2}, name="March"
        )
    )
    (qgis_layer,) = _layers_by_name().values()
    assert qgis_layer.name() == "March"
    assert qgis_layer.dataProvider().indices() == {"time": 2}

@pytest.mark.qgis
def test_add_layer_with_datacube_provider_key(datacube_project, datacube_nc):
    datacube_project.add_layer(str(datacube_nc), provider=DATACUBE_PROVIDER, variable="elevation")
    (qgis_layer,) = _layers_by_name().values()
    assert qgis_layer.isValid()
    assert qgis_layer.providerType() == DATACUBE_PROVIDER

@pytest.mark.qgis
def test_raster_layer_with_provider_uri(datacube_project, datacube_nc):
    """The generic route: any provider, with its own source string."""
    uri = f"url={datacube_nc.as_posix()}&bands=elevation"
    datacube_project.add_layer(RasterLayer(uri, name="dem", provider=DATACUBE_PROVIDER))
    assert _layers_by_name()["dem"].isValid()

@pytest.mark.qgis
def test_datacube_nodata_override_reaches_the_provider(datacube_project, datacube_nc):
    datacube_project.add_datacube_layer(
        str(datacube_nc), variable="elevation", nodata=[0, 1]
    )
    (qgis_layer,) = _layers_by_name().values()
    assert "nodata=0%2C1" in qgis_layer.dataProvider().dataSourceUri()

@pytest.mark.qgis
def test_datacube_stretch_spans_the_whole_cube(datacube_project, datacube_nc):
    datacube_project.add_datacube_layer(str(datacube_nc), variable="temperature")
    (qgis_layer,) = _layers_by_name().values()
    enhancement = qgis_layer.renderer().contrastEnhancement()
    # The first time step alone runs from 0 to 47; the whole cube to 247.
    assert enhancement.minimumValue() == pytest.approx(0)
    assert enhancement.maximumValue() == pytest.approx(247)

@pytest.mark.qgis
def test_a_subset_reaches_the_provider_and_the_stretch(datacube_project, datacube_nc):
    pytest.importorskip("datacube_viewer.core").select_opening  # noqa: B018
    datacube_project.add_datacube_layer(
        str(datacube_nc), variable="temperature", subset={"time": {"from": "2024-02"}}
    )
    (qgis_layer,) = _layers_by_name().values()
    context = qgis_layer.dataProvider().context
    assert dict(context.uri.subset) == {"time": (1, 2)}
    assert context.view().indices == {"time": 1}, "opens on the subset's first step"
    enhancement = qgis_layer.renderer().contrastEnhancement()
    # Time steps 1 and 2 run from 100 to 247; the first step is left out.
    assert enhancement.minimumValue() == pytest.approx(100)
    assert enhancement.maximumValue() == pytest.approx(247)

@pytest.mark.qgis
def test_a_layer_opens_at_the_subsets_at(datacube_project, datacube_nc):
    pytest.importorskip("datacube_viewer.core").select_opening  # noqa: B018
    datacube_project.add_datacube_layer(
        str(datacube_nc),
        variable="temperature",
        subset={"time": {"from": "2024-02", "at": "2024-02-29"}},
    )
    (qgis_layer,) = _layers_by_name().values()
    context = qgis_layer.dataProvider().context
    assert dict(context.uri.subset) == {"time": (1, 2)}
    assert context.view().indices == {"time": 2}

@pytest.mark.qgis
def test_indices_and_at_for_one_dimension_add_nothing(datacube_project, datacube_nc, caplog):
    pytest.importorskip("datacube_viewer.core").select_opening  # noqa: B018
    datacube_project.add_datacube_layer(
        str(datacube_nc),
        variable="temperature",
        indices={"time": 1},
        subset={"time": {"at": "2024-02-29"}},
    )
    assert _layers_by_name() == {}
    assert "give only one" in caplog.text

@pytest.mark.qgis
def test_a_subset_skips_variables_without_that_dimension(datacube_project, datacube_nc):
    pytest.importorskip("datacube_viewer.core").select_opening  # noqa: B018
    datacube_project.add_datacube_layer(str(datacube_nc), subset={"time": "2024-02-29"})
    layers = _layers_by_name()
    assert sorted(layers) == ["cube.nc : elevation", "cube.nc : temperature"]
    assert all(layer.isValid() for layer in layers.values())

@pytest.mark.qgis
def test_a_subset_off_the_cube_adds_nothing(datacube_project, datacube_nc, caplog):
    pytest.importorskip("datacube_viewer.core").select_opening  # noqa: B018
    datacube_project.add_datacube_layer(
        str(datacube_nc), variable="temperature", subset={"time": "2030"}
    )
    assert _layers_by_name() == {}
    assert "'2030' is not on axis 'time'" in caplog.text

@pytest.mark.qgis
def test_datacube_explicit_limits_are_kept(datacube_project, datacube_nc):
    datacube_project.add_datacube_layer(
        str(datacube_nc), variable="temperature", style=RasterStyleBW(vmin=0, vmax=10)
    )
    (qgis_layer,) = _layers_by_name().values()
    assert qgis_layer.renderer().contrastEnhancement().maximumValue() == pytest.approx(10)

@pytest.mark.qgis
def test_unreadable_datacube_adds_nothing(datacube_project, tmp_path):
    datacube_project.add_datacube_layer(str(tmp_path / "missing.zarr"))
    assert _layers_by_name() == {}

@pytest.mark.qgis
def test_saved_datacube_project_reopens(datacube_project, datacube_nc, tmp_path):
    from qgis.core import QgsProject

    datacube_project.add_datacube_layer(str(datacube_nc))
    path = tmp_path / "cube.qgz"
    datacube_project.save(str(path))

    reopened = QgsProject()
    assert reopened.read(str(path))
    layers = list(reopened.mapLayers().values())
    assert len(layers) == 2
    assert all(layer.isValid() for layer in layers)
    assert {layer.providerType() for layer in layers} == {DATACUBE_PROVIDER}

@pytest.mark.qgis
def test_a_composite_is_one_layer_with_a_band_per_variable(datacube_project, datacube_nc):
    datacube_project.add_datacube_layer(
        str(datacube_nc), variable=["temperature", "elevation"], composite=True
    )
    (qgis_layer,) = _layers_by_name().values()
    assert qgis_layer.isValid()
    assert qgis_layer.name() == "cube.nc : temperature, elevation"
    assert qgis_layer.bandCount() == 2
    assert qgis_layer.dataProvider().context.uri.bands == ("temperature", "elevation")

@pytest.mark.qgis
def test_rendering_options_reach_the_provider(datacube_project, datacube_nc):
    datacube_project.add_datacube_layer(
        str(datacube_nc),
        variable="temperature",
        resampling="nearest",
        level_strategy="base",
        crs=32633,
    )
    (qgis_layer,) = _layers_by_name().values()
    uri = qgis_layer.dataProvider().context.uri
    assert (uri.resampling, uri.level_strategy, uri.crs_override) == (
        "nearest",
        "base",
        "EPSG:32633",
    )

@pytest.mark.qgis
def test_pinning_a_store_without_versions_still_adds_it(datacube_project, datacube_nc, caplog):
    datacube_project.add_datacube_layer(
        str(datacube_nc), variable="temperature", pin_snapshot=True
    )
    assert len(_layers_by_name()) == 1
    assert "no versions" in caplog.text

@pytest.mark.qgis
@pytest.mark.parametrize("indices", [{"tiem": 1}, {"time": 3}])
def test_a_slice_the_cube_does_not_have_adds_nothing(
    datacube_project, datacube_nc, indices, caplog
):
    """A typo must not quietly show the first slice."""
    datacube_project.add_datacube_layer(
        str(datacube_nc), variable="temperature", indices=indices
    )
    assert _layers_by_name() == {}
    assert "could not open" in caplog.text
