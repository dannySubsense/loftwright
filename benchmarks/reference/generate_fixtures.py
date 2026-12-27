"""Generate the versioned B01-B05 fixture corpus."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from schema.fixture import ROOT, UNITS, UNIT_TO_M, Fixture
from reference import analytic
from reference.mesh import Mesh, combine, file_hash, generate, save_mesh

DIMS = {"length": 10.0, "beam": 3.0, "depth": 2.0}
DEFINITIONS = {
    "barge": "Closed box: |x|<=L/2, |y|<=B/2, 0<=z<=D.",
    "wedge": "Closed vertical-sided triangular prism: stern x=-L/2 has width B; bow point x=L/2; |y|<=B/2*(L/2-x)/L; 0<=z<=D.",
    "vwedge": "Closed V-bottom prism: |x|<=L/2, 0<=z<=D, |y|<=B/2*z/D.",
    "ellipsoid": "Closed ellipsoid: (x/(L/2))^2+(y/(B/2))^2+((z-D/2)/(D/2))^2<=1.",
}
SOURCE = {
    "origin": "Original analytic geometry created for Danny Clarke's independent Batten Phase 0 program; definitions from handoff-2026-12-28 Part I section 5.",
    "license": "Original project fixture; no third-party geometry or restricted data.",
    "rights": "Personally owned independent R&D fixture.",
    "restricted_data": False,
}


def yaw(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    # Remove roundoff for cardinal angles.
    c = 0.0 if abs(c) < 1e-15 else c
    s = 0.0 if abs(s) < 1e-15 else s
    return [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]


def tolerance(shape):
    if shape == "ellipsoid":
        return {"relative": 0.005, "absolute_scale": 0.002, "characteristic_length_m": 1.0}
    return {"relative": 2e-5, "absolute_scale": 2e-5, "characteristic_length_m": 1.0}


def star_prism():
    """Closed, consistently oriented extrusion of a self-intersecting pentagram."""
    angles = [math.radians(k*144) for k in range(5)]
    ring = [(3.0*math.cos(a), 1.4*math.sin(a)) for a in angles]
    v = []
    for z in (0.0, 2.0):
        v.extend([[x, y, z] for x, y in ring])
        v.append([0.0, 0.0, z])
    faces = []
    for i in range(5):
        j = (i+1) % 5
        faces += [[i, j, j+6], [i, j+6, i+6]]
        faces += [[5, j, i], [11, 6+i, 6+j]]
    return Mesh(np.array(v), np.array(faces))


def build():
    fixtures = []
    mesh_dir = ROOT/"fixtures"/"meshes"
    mesh_dir.mkdir(parents=True, exist_ok=True)

    def add(fid, description, shape="barge", draft=1.0, heel=0.0, trim=0.0,
            density=1025.0, cog=(0.0, 0.0, 0.8), refinement=None,
            gz_volume=None, transform=None, base=None, compare=None,
            mesh_override=None, rejection=None, dims=None):
        dims = dict(DIMS if dims is None else dims)
        if refinement is None:
            refinement = 5 if shape == "ellipsoid" else 2
        tr = transform or {"linear": yaw(0), "translation_m": [0., 0., 0.], "input_unit": "m", "mode": "identity"}
        m = generate(shape, dims, refinement) if mesh_override is None else mesh_override
        a = np.asarray(tr["linear"], dtype=float)
        stored = m.copy()
        stored.vertices = (m.vertices @ a.T + np.asarray(tr["translation_m"]))/UNIT_TO_M[tr["input_unit"]]
        if np.linalg.det(a) < 0:
            stored.faces = stored.faces[:, [0, 2, 1]]

        # Keep STL for all but the largest meshes to limit corpus size; the
        # harness can regenerate STL deterministically when needed.
        files = save_mesh(stored, mesh_dir/fid, ROOT, stl=len(stored.faces) <= 6000)

        calc = "fixed_waterplane"
        if rejection:
            expected = {}
            method = "Invalid input; expected deterministic rejection without repair."
        else:
            if gz_volume is not None:
                calc = "constant_volume_gz"
                draft, expected = analytic.constant_volume(shape, dims, gz_volume, heel, trim, density, cog)
                expected["equilibrium_draft"] = draft
                method = "Exact analytic geometry; bisection for constant displaced volume at fixed heel and trim."
            else:
                expected = analytic.solve(shape, dims, draft, heel, trim, density, cog)
                if shape == "ellipsoid":
                    method = "Affine mapping of a spherical cap; closed-form volume, moments and waterplane."
                    if dims["length"] == dims["beam"] == dims["depth"]:
                        method += " Exact spherical-zone wetted area."
                    else:
                        method += " Wetted area only: tensor Gauss-Legendre quadrature (96 x 192)."
                elif heel == 0 and trim == 0:
                    method = "Elementary closed-form upright hydrostatics."
                else:
                    method = "Exact clipping of the analytic convex polyhedron by the waterplane; no mesh discretization."

        deviation = 0.0
        if shape == "ellipsoid" and len(m.faces):
            # Upper bound on radial deviation: each planar triangle lies inside
            # the ellipsoid; estimate with edge midpoints and centroids.
            axes = np.array([dims["length"]/2, dims["beam"]/2, dims["depth"]/2])
            center = np.array([0., 0., axes[2]])
            t = m.vertices[m.faces]
            samples = np.concatenate([(t[:, 0]+t[:, 1])/2, (t[:, 1]+t[:, 2])/2,
                                      (t[:, 2]+t[:, 0])/2, t.mean(axis=1)])
            q = (samples-center)/axes
            radial = samples.copy()
            norm = np.linalg.norm(q, axis=1)
            radial = center+(samples-center)/norm[:, None]
            deviation = float(np.max(np.linalg.norm(radial-samples, axis=1)))

        data = {
            "id": fid,
            "benchmark": fid[:3],
            "description": description,
            "source": SOURCE,
            "hull": {"shape": shape, "parameters": dims, "definition": DEFINITIONS[shape]},
            "geometry": {
                "refinement": refinement,
                "vertices": len(stored.vertices),
                "triangles": len(stored.faces),
                "geometry_sha256": stored.digest(),
                "files": files,
                "max_vertex_deviation_m": deviation,
                "tolerance_note": (
                    "Exact planar tessellation." if shape != "ellipsoid"
                    else "Sampled deviation at edge midpoints and triangle centroids; not a certified Hausdorff bound."
                ),
            },
            "waterplane": {"draft_m": float(draft), "heel_deg": float(heel), "trim_deg": float(trim)},
            "loading": {"density_kg_m3": density, "cog_m": list(cog), "target_volume_m3": gz_volume},
            "transform": tr,
            "calculation": calc,
            "expected": expected,
            "expected_units": {k: UNITS[k] for k in expected},
            "tolerance": tolerance(shape),
            "reference_method": method,
            "base_fixture": base,
            "compare_metrics": compare,
        }
        if rejection:
            data["expected_rejection"] = {"code": rejection[0], "defect": rejection[1]}
        if fid == "B01_barge_gz_90":
            # At 90 degrees the waterplane is vertical in body coordinates;
            # its intersection with the body z axis is undefined.
            data["compare_metrics"] = [k for k in data["expected"] if k != "equilibrium_draft"]
        f = Fixture.model_validate(data)
        fixtures.append(f)
        return f

    add("B01_barge_nominal", "Nominal B01 barge from the Phase 0 brief.")
    add("B01_barge_shallow_fresh", "Shallow draft in fresh water.", draft=0.4, density=1000.0)
    add("B01_barge_deep", "Deep draft in seawater.", draft=1.6)
    add("B01_barge_heel_pos", "Fixed waterplane, positive heel.", heel=10.0)
    add("B01_barge_heel_neg", "Fixed waterplane, negative heel.", heel=-10.0)
    add("B01_barge_trim_pos", "Fixed waterplane, bow-down trim.", trim=3.0)
    add("B01_barge_trim_neg", "Fixed waterplane, bow-up trim.", trim=-3.0)
    add("B01_barge_combined", "Combined heel and trim with offset center of gravity.",
        heel=8.0, trim=-2.0, cog=(0.4, -0.15, 0.9))
    add("B01_barge_large_heel", "Large heel exposing the bilge and immersing the deck edge.",
        draft=1.0, heel=40.0)
    for angle in [-60, -20, -10, 0, 10, 20, 60, 90]:
        label = ("m" + str(abs(angle))) if angle < 0 else str(angle)
        add(f"B01_barge_gz_{label}", f"Constant-displacement barge righting arm at {angle} degrees heel.",
            heel=float(angle), gz_volume=30.0)
    add("B01_barge_gz_offset", "Constant-displacement righting arm with transverse offset loading.",
        heel=10.0, gz_volume=30.0, cog=(0.0, -0.2, 0.8))
    add("B01_barge_gz_trim", "Constant-displacement righting arm at fixed nonzero trim.",
        heel=15.0, trim=2.0, gz_volume=30.0)

    add("B02_wedge_upright", "Triangular waterplane wedge, upright.", shape="wedge")
    add("B02_wedge_combined", "Triangular wedge under combined heel and trim.", shape="wedge",
        heel=8.0, trim=2.0, cog=(-10/6, 0.0, 0.8))
    add("B02_wedge_gz", "Constant-displacement wedge righting arm.", shape="wedge",
        heel=15.0, gz_volume=15.0, cog=(-10/6, 0.0, 0.8))
    add("B02_vwedge_upright", "V-bottom wedge, upright.", shape="vwedge")
    add("B02_vwedge_combined", "V-bottom wedge under combined heel and trim.", shape="vwedge",
        heel=-12.0, trim=3.0)
    add("B02_ellipsoid_half", "Ellipsoid immersed to its midplane.", shape="ellipsoid")
    add("B02_ellipsoid_shallow", "Ellipsoid at shallow immersion.", shape="ellipsoid", draft=0.6)
    add("B02_ellipsoid_combined", "Ellipsoid under combined heel and trim.", shape="ellipsoid",
        draft=1.3, heel=12.0, trim=-3.0)
    add("B02_ellipsoid_gz", "Constant-displacement ellipsoid righting arm.", shape="ellipsoid",
        heel=20.0, gz_volume=18.0)
    add("B02_sphere", "Sphere with exact spherical-zone wetted area.", shape="ellipsoid",
        dims={"length": 2.0, "beam": 2.0, "depth": 2.0}, draft=0.8)

    def tr(linear=None, translation=(0., 0., 0.), unit="m", mode="native"):
        return {"linear": yaw(0) if linear is None else linear,
                "translation_m": list(translation), "input_unit": unit, "mode": mode}

    invariant = ["volume", "displacement", "lcb", "tcb", "vcb", "waterplane_area",
                 "lcf", "tcf", "kb", "wetted_surface", "gz", "longitudinal_arm"]
    mirror = [[1., 0., 0.], [0., -1., 0.], [0., 0., 1.]]
    reverse_x = [[-1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]

    add("B03_barge_translation", "Translate barge in all three axes.", transform=tr(translation=(12., -7., 3.)),
        base="B01_barge_nominal")
    add("B03_wedge_translation_tilted", "Translate tilted wedge.", shape="wedge", heel=8., trim=2.,
        cog=(-10/6, 0., .8), transform=tr(translation=(-8., 6., -2.)), base="B02_wedge_combined")
    add("B03_wedge_yaw180", "Reverse both horizontal axes by 180 degree yaw.", shape="wedge",
        heel=8., trim=2., cog=(-10/6, 0., .8), transform=tr(yaw(180)), base="B02_wedge_combined")
    add("B03_wedge_mirror_y", "Mirror transverse axis and reverse face winding.", shape="wedge",
        heel=8., trim=2., cog=(-10/6, 0., .8), transform=tr(mirror), base="B02_wedge_combined")
    add("B03_wedge_mirror_x", "Mirror longitudinal axis and reverse face winding.", shape="wedge",
        heel=8., trim=2., cog=(-10/6, 0., .8), transform=tr(reverse_x), base="B02_wedge_combined")
    add("B03_barge_yaw90", "Yaw upright barge by 90 degrees; interchange longitudinal and transverse moments.",
        transform=tr(yaw(90)), base="B01_barge_nominal")
    add("B03_wedge_yaw37", "Arbitrary yaw of upright wedge; compare coordinate-independent quantities.",
        shape="wedge", transform=tr(yaw(37)), base="B02_wedge_upright", compare=invariant)
    add("B03_wedge_yaw37_normalized", "Arbitrary yaw and translation normalized to canonical frame by the adapter.",
        shape="wedge", heel=8., trim=2., cog=(-10/6, 0., .8),
        transform=tr(yaw(37), (4., 5., 1.), mode="normalize"), base="B02_wedge_combined")
    for unit in ["mm", "cm", "ft"]:
        add(f"B03_barge_unit_{unit}", f"Input stored in {unit}; convert to SI before solving.",
            transform=tr(unit=unit, mode="native"), base="B01_barge_nominal")
    add("B03_ellipsoid_translation", "Translate ellipsoid.", shape="ellipsoid", draft=1.3,
        heel=12., trim=-3., transform=tr(translation=(3., -4., 2.)), base="B02_ellipsoid_combined")
    add("B03_barge_scale2", "Physical similarity: double every dimension and draft; density unchanged.",
        dims={k: 2*v for k, v in DIMS.items()}, draft=2., cog=(0., 0., 1.6), base="B01_barge_nominal")
    add("B03_barge_gz_translation", "Constant-displacement righting arm after translation.",
        heel=10., gz_volume=30., transform=tr(translation=(12., -7., 3.)), base="B01_barge_gz_10")

    for level in range(1, 6):
        add(f"B04_ellipsoid_level_{level}", f"Icosphere refinement level {level}, ellipsoid at 1.3 m draft.",
            shape="ellipsoid", draft=1.3, refinement=level)
    add("B04_ellipsoid_level_6", "Finest icosphere refinement level.", shape="ellipsoid", draft=1.3, refinement=6)
    for level in [1, 2, 4]:
        add(f"B04_barge_level_{level}", f"Planar barge refinement with {level} divisions per edge.",
            shape="barge", refinement=level)

    base = generate("barge", DIMS, 1)
    # Identify faces by their original coordinates.
    def face_mask(m, axis, value):
        return np.all(np.isclose(m.vertices[m.faces][:, :, axis], value), axis=1)

    opened = Mesh(base.vertices.copy(), base.faces[~face_mask(base, 2, 2.0)])
    add("B05_open_deck", "Remove the entire deck.", refinement=1, mesh_override=opened,
        rejection=("OPEN", "Missing deck."))

    hole = base.copy()
    bottom = int(np.flatnonzero(face_mask(base, 2, 0.0))[0])
    hole.faces = np.delete(hole.faces, bottom, axis=0)
    add("B05_open_bottom", "Remove one bottom triangle.", refinement=1, mesh_override=hole,
        rejection=("OPEN", "Missing submerged bottom triangle."))

    inv = base.copy()
    inv.faces = inv.faces[:, [0, 2, 1]]
    add("B05_inverted", "Reverse all face orientations.", refinement=1, mesh_override=inv,
        rejection=("INVERTED", "All normals point inward."))

    flip = base.copy()
    flip.faces[0] = flip.faces[0, [0, 2, 1]]
    add("B05_flipped_face", "Reverse one face orientation.", refinement=1, mesh_override=flip,
        rejection=("INCONSISTENT_ORIENTATION", "One locally reversed triangle."))

    deg = base.copy()
    deg.faces = np.vstack([deg.faces, [0, 0, 1]])
    add("B05_degenerate_repeated", "Add a triangle with a repeated vertex.", refinement=1, mesh_override=deg,
        rejection=("DEGENERATE", "Repeated-index zero-area triangle."))

    coll = base.copy()
    p0, p1 = coll.vertices[0], coll.vertices[1]
    # Choose two distinct vertices on an existing edge.
    e0, e1 = [int(x) for x in base.faces[0, :2]]
    midpoint = (coll.vertices[e0]+coll.vertices[e1])/2
    coll.vertices = np.vstack([coll.vertices, midpoint])
    coll.faces = np.vstack([coll.faces, [e0, len(coll.vertices)-1, e1]])
    add("B05_degenerate_collinear", "Add a collinear zero-area triangle.", refinement=1, mesh_override=coll,
        rejection=("DEGENERATE", "Collinear zero-area triangle."))

    add("B05_self_intersecting", "Single closed shell extruded from a self-intersecting pentagram.",
        refinement=1, mesh_override=star_prism(),
        rejection=("SELF_INTERSECTION", "Closed shell whose boundary crosses itself."))

    sep = base.copy()
    sep.vertices += np.array([0., 5., 0.])
    add("B05_disconnected", "Two separated closed barges in one single-hull input.", refinement=1,
        mesh_override=combine(base, sep), rejection=("DISCONNECTED", "Two disjoint shells."))

    ov = base.copy()
    ov.vertices += np.array([2., 1., .2])
    add("B05_overlapping", "Two overlapping closed barges.", refinement=1,
        mesh_override=combine(base, ov), rejection=("DISCONNECTED", "Two overlapping shells."))

    dup = base.copy()
    dup.faces = np.vstack([dup.faces, dup.faces[0]])
    add("B05_duplicate_face", "Duplicate one triangle.", refinement=1, mesh_override=dup,
        rejection=("NONMANIFOLD", "Duplicate face creates nonmanifold edges."))

    add("B05_tangent_bottom", "Waterplane tangent to the bottom of an ellipsoid.", shape="ellipsoid",
        draft=0., refinement=3, rejection=("DRY_OR_TANGENT", "Tangent waterplane with no immersed volume."))
    add("B05_near_tangent", "Waterplane 0.5 mm above the bottom of an ellipsoid.", shape="ellipsoid",
        draft=.0005, refinement=3,
        rejection=("NEAR_TANGENT", "Near-tangent immersion; project policy rejects immersion below 0.1% of body extent."))
    add("B05_empty", "Empty mesh.", refinement=1,
        mesh_override=Mesh(np.empty((0, 3)), np.empty((0, 3), dtype=int)),
        rejection=("EMPTY", "No geometry."))

    for old in (ROOT/"fixtures").glob("B0*.json"):
        old.unlink()
    for f in fixtures:
        (ROOT/"fixtures"/f"{f.id}.json").write_text(f.model_dump_json(indent=2)+"\n")
    (ROOT/"schema"/"fixture.schema.json").write_text(json.dumps(Fixture.model_json_schema(), indent=2)+"\n")
    index = {
        "schema_version": "1.0.0",
        "fixtures": {f.id: file_hash(ROOT/"fixtures"/f"{f.id}.json") for f in fixtures},
    }
    (ROOT/"fixtures"/"index.json").write_text(json.dumps(index, indent=2)+"\n")
    print(f"Generated {len(fixtures)} fixtures")


if __name__ == "__main__":
    build()
