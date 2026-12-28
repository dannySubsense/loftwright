"""B08 controlled parameter-variation benchmark for the 39 ft generator."""

from __future__ import annotations

from loftwright.domain.hull import HullParameters
from loftwright.hull.generator import generate_hull
from loftwright.hydrostatics.solver import compute_hydrostatics


FAST = {"n_stations": 15, "n_points_per_half_station": 11}


def _hydro(params: HullParameters, **mesh_kw):
    generated = generate_hull(params, **mesh_kw)
    return compute_hydrostatics(generated.mesh)


def _mutate(**overrides: object) -> HullParameters:
    payload = HullParameters.reference_39ft().to_dict()
    payload.update(overrides)
    return HullParameters.from_dict(payload)


def test_b08_increasing_beam_increases_displacement_wpa_and_bmt():
    base = _hydro(HullParameters.reference_39ft(), **FAST)
    wider = _hydro(_mutate(beam_m=4.30), **FAST)
    assert wider.displacement_kg > base.displacement_kg
    assert wider.waterplane_area_m2 > base.waterplane_area_m2
    assert wider.bmt_m > base.bmt_m


def test_b08_increasing_draft_increases_displacement_and_lowers_vcb():
    base = _hydro(HullParameters.reference_39ft(), **FAST)
    deeper = _hydro(_mutate(canoe_body_draft_m=0.78), **FAST)
    assert deeper.displacement_kg > base.displacement_kg
    assert deeper.vcb_m < base.vcb_m


def test_b08_increasing_lwl_increases_displacement_and_bml():
    base = _hydro(HullParameters.reference_39ft(), **FAST)
    longer = _hydro(_mutate(lwl_m=11.20), **FAST)
    assert longer.displacement_kg > base.displacement_kg
    assert longer.bml_m > base.bml_m


def test_b08_increasing_deadrise_reduces_cm_and_displacement():
    base = _hydro(HullParameters.reference_39ft(), **FAST)
    sharper = _hydro(_mutate(deadrise_mid_deg=24.0), **FAST)
    assert sharper.cm < base.cm
    assert sharper.displacement_kg < base.displacement_kg


def test_b08_mesh_refinement_converges_displacement_and_bmt():
    params = HullParameters.reference_39ft()
    coarse = _hydro(params, n_stations=21, n_points_per_half_station=13)
    medium = _hydro(params, n_stations=31, n_points_per_half_station=19)
    fine = _hydro(params, n_stations=41, n_points_per_half_station=25)

    disp_coarse_medium = abs(coarse.displacement_m3 - medium.displacement_m3)
    disp_medium_fine = abs(medium.displacement_m3 - fine.displacement_m3)
    bmt_coarse_medium = abs(coarse.bmt_m - medium.bmt_m)
    bmt_medium_fine = abs(medium.bmt_m - fine.bmt_m)

    assert disp_medium_fine <= disp_coarse_medium + 1e-12
    assert bmt_medium_fine <= bmt_coarse_medium + 1e-12
    assert disp_medium_fine / fine.displacement_m3 < 0.005
    assert bmt_medium_fine / abs(fine.bmt_m) < 0.005
    assert abs(fine.tcb_m) < 1e-9
    assert abs(medium.tcb_m) < 1e-9
