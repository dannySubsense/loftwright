"""Print a reproducible summary of the stored .3dm fixtures."""
from dataclasses import asdict
import json
from pathlib import Path

from .ir import Plane
from .reader import CanonicalBackend, Rhino3dmReader

ROOT = Path(__file__).resolve().parents[2]


def main():
    backend = CanonicalBackend()
    report = {}
    for path in sorted((ROOT/"fixtures").glob("*.3dm")):
        with Rhino3dmReader(subdivisions=8).open(str(path)) as doc:
            g = doc.artifacts()[0]
            item = {
                "name": g.name,
                "source_units": g.provenance.source_units,
                "source_frame": g.provenance.source_frame,
                "nurbs_patches": len(g.patches),
                "triangles": len(g.mesh.triangles),
                "bounds_m": backend.bounds(g),
                "source_brep_solid": g.source_brep_solid,
                "mesh_topology": asdict(g.topology),
                "station_x3_area_m2": backend.section(g, Plane.station(3.)).area_m2,
                "waterline_z0_7_area_m2": backend.section(g, Plane.waterline(.7)).area_m2,
            }
            if g.topology.valid_solid:
                item["mass_properties"] = asdict(backend.mass_properties(g))
                sub = backend.submerged(g, Plane.waterline(.7))
                item["submerged_z0_7"] = {"volume_m3": sub.volume_m3, "centroid_m": sub.centroid}
            report[path.name] = item
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
