# ADR-001: Use an independent canonical geometry IR for the Rhino adapter

- Status: Proposed for adoption in Phase 1, based on the local Phase 0 spike
- Date: 28 December 2026 (Asia/Singapore)
- Scope: Danny Clarke's independent Rhino Hull Development Workbench

## Decision

Do **not** adopt Shipshape's `GeometryBackend` or `CadReader` as the core interface, and do not simply port that interface to RhinoCommon. Define our own versioned canonical geometry intermediate representation (IR), with separate readers and backends for headless rhino3dm and in-Rhino RhinoCommon. Keep the optional, thin Shipshape-compatible shim only as a comparison or interoperability boundary, and disable any actual integration with Shipshape until its license conflict is resolved.

Shipshape is pure Python, so the decision is not caused by Rust/Python FFI friction. A structural Python implementation of its protocols is possible and is demonstrated here. The reasons are semantic: its contract covers only solid hydrostatics, hard-codes one vessel convention, and lacks the surface, topology, identity and error information needed to develop a NURBS hull in Rhino.

## Context and inspected sources

The Phase 0 brief (Part I, sections 3, 4 and 6–9) calls for an original RhinoCommon C#/.NET workbench, explicit SI units and coordinate conventions, retained exact geometry in .3dm, separate tessellations with provenance, and Linux CI plus authorized Windows Rhino integration tests.

Inspected read-only, at the commits pinned in the brief:

| Repository | Commit | Location |
|---|---|---|
| shipshape-marine/shipshape | `aedce8178745debd6534cd16bc01006e6eed82b2` (v0.10.0) | `upstream/shipshape` |
| shipshape-marine/solar-proa | `72e98b6660767bfa8a43fbd749e1bf95af28b150` | `upstream/solar-proa` |

Upstream source was inspected statically. It was not imported, executed, copied into the spike, or modified.

### Shipshape geometry contract

`shipshape/src/shipshape/physics/geometry.py`:

- Lines 18–20: `Shape` and `Doc` are both `typing.Any`; shapes are backend-specific opaque objects.
- Lines 23–60: runtime-checkable `GeometryBackend(Protocol)`, described as the hot path called hundreds of times per solve. Methods:
  - `volume(shape)` returns mm³ (27–29).
  - `centroid(shape)` returns mm (31–33).
  - `bounding_box(shape)` returns six mm values (35–37).
  - `copy(shape)` deep-copies (39–41).
  - `transform(shape, matrix_4x4)` returns a new shape (43–45).
  - `translate(shape, dx, dy, dz)` mutates in place (47–49).
  - `intersect_with_box(shape, origin, size)` performs a Boolean intersection with an axis-aligned box and returns `None` for a null or negligible result (51–60).
- Lines 63–83: `CadReader(Protocol)` has `open`, `close`, and `get_objects`. Objects are untyped dictionaries with `label`, `has_shape`, a copied `shape`, and `global_cog`.
- Lines 90–129: a module-global registry. `_auto_detect` lazily imports FreeCAD; `set_backend` replaces both the backend and reader globally.

There is no Shipshape type for a hull surface, NURBS patch, mesh, section, surface normal, unit system, coordinate frame, revision, or watertightness report. The repository contains 18 Python files under `src/shipshape` and no test directory or lockfile. `pyproject.toml:23-25` declares only an unpinned `numpy` dependency.

### FreeCAD implementation

`shipshape/src/shipshape/physics/geometry_freecad.py`:

- Lines 11–18 import FreeCAD, `Part`, and FreeCAD `Base`. This is the only Shipshape module importing FreeCAD (line 3).
- Lines 25–70, `FreeCADBackend`: delegates to FreeCAD `Part.Shape` properties and methods. `intersect_with_box` builds `Part.makeBox` and calls `shape.common(box)` (54–70). Any exception during that Boolean is converted to `None` (64–67), and volumes below `1e-6` mm³ are also discarded (68–69). A caller therefore cannot distinguish a kernel failure from an empty intersection.
- Lines 77–84: `_get_all_objects` recursively walks FreeCAD groups.
- Lines 87–119: `_get_global_cog` applies the object's placement only when the bounding-box center is within 500 mm of the origin in X and Y (line 109). Otherwise it returns the local center of gravity. This is a Solar Proa-specific heuristic.
- Lines 122–143, `FreeCADReader`: opens a FreeCAD document and returns copies of `obj.Shape`.

### Hull representation, coordinates and consumers

`shipshape/src/shipshape/physics/center_of_buoyancy.py`:

- Lines 8–18: water plane is world z=0. **X is transverse, Y is longitudinal with the bow at positive Y, and Z is up.** Positive pitch raises the bow; positive roll lowers starboard. The rotation matrix at lines 113–119 moves a positive-X point downward for positive roll, so positive X is starboard. Both this frame and our canonical frame are right-handed.
- Lines 27–35 and 43–45: coordinates are millimetres; density is fixed at 1025 kg/m³ and gravity at 9.81 m/s².
- Lines 73–87: `DEFAULT_HULL_GROUPS` identifies buoyancy components by label substrings derived from Solar Proa parts (`ama_pipe`, `air_inside_vaka`, `hull`, etc.).
- Lines 121–161, `transform_shape`: copies, translates in place, rotates and translates again.
- Lines 164–223, `compute_submerged_volume`: intersects the posed hull with a box extending 1000 mm beyond its bounds and up to the water level. A `None` intersection becomes zero submerged volume (209–214), which hides the FreeCAD Boolean errors noted above.
- Lines 242–381, `load_hull`: selects hull components by case-insensitive label substring and silently skips duplicate labels (285–310). Lines 335–337 skip labels containing `"001"` when computing minimum z.
- Lines 407–557: sums component volumes without a union, so overlapping components would be counted twice. Combined results are rounded to 0.01 mm or mm³ (538–541).

Other consumers:

- `shipshape/src/shipshape/physics/center_of_mass.py:40-51, 72-120` and `shipshape/src/shipshape/mass/analyze.py:9-74` extract materials from labels and convert mm³ to m³ by dividing by `1e9`.
- `shipshape/src/shipshape/buoyancy/solve.py:133-169` evaluates central differences through `compute_center_of_buoyancy`; `shipshape/src/shipshape/gz/compute.py:172-251` and line 254 onward reuse the same buoyancy function for heel curves. Neither solver needs direct access to NURBS data.
- Errors are mostly exceptions, `None`, or result dictionaries containing an `"error"` key (`center_of_buoyancy.py:440-456`). `load_hull` closes the document on normal paths (316, 374), but does not use a `finally` block.

### Solar Proa consumption

- `solar-proa/requirements.txt:1-3` pins `shipshape==0.10.0`; NumPy and Matplotlib are unpinned.
- `solar-proa/Makefile:303` defines the design artifact as `artifact/...design.FCStd`. The Makefile invokes Shipshape as separate CLI processes: parameters at line 287, mass at 390, buoyancy at 460–465, and GZ at 480–487. No Solar Proa code references `GeometryBackend`, `CadReader`, or `set_backend`.
- `solar-proa/constant/hull_groups.json:1-4` supplies the ama and vaka label groups passed to the buoyancy CLI.
- `solar-proa/src/design/main.py:58-59, 155-178` creates FreeCAD documents and mirrors shapes across the XZ plane. `src/design/central.py:4-6, 84-147` builds the hull, bottom, sole and internal air volumes as FreeCAD `Part` solids using cuts and intersections. Lines 64–66 and 75 record workarounds for OCCT Boolean artifacts.
- `solar-proa/src/design/shapes.py:280-303`, `elliptical_cylinder`, extrudes an ellipse into a solid. The hull is therefore a collection of OCCT boundary-representation solids, not a single authored NURBS hull surface or a mesh.
- `solar-proa/src/parameter/compute.py:14-29` converts inch inputs to millimetres.
- Section generation is **outside** Shipshape. `solar-proa/src/lines/__main__.py:23-25, 172-183` calls FreeCAD `shape.slice(normal, position)` directly and prints a warning when slicing fails. It uses Y positions for transverse sections (185–198), Z for horizontal sections (148–156), and X for longitudinal profiles (662–664).

Solar Proa consequently assumes that every analysis component is a closed FreeCAD/OCCT solid, already expressed in millimetres in the Shipshape frame, and named according to its labeling convention.

## Evaluation of alternatives

| Option | Assessment |
|---|---|
| Adopt Shipshape directly | Technically feasible in Python, but makes the Rhino C# application and browser client depend on an Alpha Python library (0.10.0; `src/shipshape/__init__.py:3` still says 0.2.0). It inherits millimetre/+Y-bow conventions, label-based selection, mutable global state, ambiguous errors, and the unresolved license. It cannot express hull editing, exact surface evaluation, normals, stations or waterlines. |
| Adapt Shipshape's interface into our own Rhino contract | Preserves a useful separation between file reading and geometry operations, but the seven solid operations would still need to be extended substantially. Starting from that interface would carry its mutation and error semantics into our design. |
| **Canonical geometry IR (chosen)** | Separates exact source geometry, derived meshes and analysis results. The same versioned records can serve RhinoCommon, headless Linux workers and the browser. External solvers, including Shipshape, connect through explicit conversion shims. |

The useful ideas retained from Shipshape are the separation of reading from computation, returning independent geometry from a reader, and making backend capabilities replaceable. Our contract adds typed data and fails with explicit errors.

## Spike and observed results

All spike code is original and local. Fixtures are original analytic geometry written as Rhino 8-format .3dm files.

- `src/batten_spike/ir.py`: immutable canonical records and protocols.
- `src/batten_spike/reader.py`: `Rhino3dmReader` and `CanonicalBackend`.
- `src/batten_spike/meshops.py`: welding, topology checks, integration, plane sections and half-space clipping.
- `src/batten_spike/compat.py`: optional `ShipshapeCompatibleBackend` and `ShipshapeCompatibleReader`.
- `src/batten_spike/fixtures.py`: fixture generator.
- `tests/test_adapter.py`: **48 passed, 0 failed, 0 skipped** with pytest 9.2.0, Python 3.13.5 and rhino3dm 9.2.0. Log: `evidence/pytest-results.txt`.

Observed results (`evidence/demo-results.json`, 8 subdivisions per knot span):

| Fixture | Result |
|---|---|
| Barge, 10 × 3 × 2 m, Brep | 60 m³; centroid (5, 0, 1) m; closed and outward. Station at x=3 m: 6 m². Waterline at z=0.7 m: 30 m². Submerged volume: 21 m³. |
| Same barge stored in millimetres in the Shipshape frame | Normalizes to the same canonical bounds, volume and sections. |
| Barge stored as a mesh | Same volume; double-precision vertices survive the round trip. |
| Tapered parabolic NURBS hull | Exact full volume 48 m³; mesh volume 47.25 m³ (1.5625% low). Error decreases by a factor of about 4 when subdivisions double. At z=0.7 m, submerged mesh volume is 9.513 m³ versus 9.939 m³ exact (4.29% low); at 16 subdivisions the error is about 1.14%. |
| Rational quarter-cylinder | Weights persist; evaluated points lie on the exact radius of 2 m. |
| Open or inverted hull | Reported as open or inward; volume and submergence calculations raise errors. |
| Trimmed disk | Rejected without a cached mesh; imported when an analysis mesh is attached. |

The compatibility test compares shim method signatures with the pinned Shipshape source using Python's AST parser, without importing Shipshape. No end-to-end run inside Shipshape was performed.

### Spike limitations

- Tessellation uses a fixed number of subdivisions per knot span, not a chordal-tolerance mesher. The fixed quad diagonal also produces a small port/starboard asymmetry in curved-mesh results.
- Trimmed faces are supported only through cached meshes. The IR retains the underlying NURBS and a trimmed flag, but not the full trim curves.
- Clipping caps are algebraic fans intended for volume integration, not necessarily clean display meshes. The compatibility shim rejects clipped results that are not valid closed manifolds and does not support intersecting an already clipped shape again.
- Block instances, SubD and other unsupported selected objects are rejected.
- Topology checks cover edge and vertex manifoldness, orientation and signed volume. Self-intersections and overlaps between separate components are not checked.
- No test was run inside desktop Rhino or Rhino.Compute.

## Capability matrix: rhino3dm on headless Linux vs RhinoCommon

Evidence: `evidence/probe_capabilities.py`, `evidence/capabilities-rhino3dm-8.35.0.json`, `evidence/capabilities-rhino3dm-9.2.0.json`, and the adapter tests. Both versions read the Rhino 8-format fixtures. The adapter itself targets **rhino3dm 9.2.0 only**; version 8 has different collection and API conventions and was used only for the comparison probe.

| Operation | rhino3dm 8.35.0, Linux | rhino3dm 9.2.0, Linux | RhinoCommon in desktop Rhino / Rhino.Compute |
|---|---|---|---|
| Read/write .3dm, units, object IDs, user strings | Reads all four probed fixture types | Read and write verified, including units and metadata | Supported; also provides live document access |
| NURBS construction and evaluation | Read rational surface and evaluated a point | Create, read/write, `PointAt`, `NormalAt`, derivatives via `Evaluate` verified | Supported |
| Brep construction | Read Brep, checked solidity, evaluated face point and normal | Creates boxes, spheres, cylinders and surfaces; reads faces, loops and trims; `Brep.Append` does not join faces | Full creation and joining, e.g. `Brep.JoinBreps`, `Brep.CapPlanarHoles` |
| Mesh read/write | Read mesh and checked closure | Read/write, double-precision vertices, quads and triangles verified | Supported |
| Tessellate arbitrary or trimmed Breps | No general Brep mesher found; can read/store cached face meshes | Same; `BrepFace.GetMesh` / `SetMesh` verified | `Mesh.CreateFromBrep` with meshing parameters |
| Brep–plane intersection | Not exposed | Not exposed | `Rhino.Geometry.Intersect.Intersection.BrepPlane` |
| Primitive intersections | 10 functions listed under `Intersection` | 13 functions, adding arc/circle cases | Full intersection API |
| Boolean operations | Not exposed | Not exposed | `Brep.CreateBooleanIntersection`, union and difference |
| Surface trimming and splitting | `Brep.CreateTrimmedPlane`; curve trim/split | Same, plus low-level trim editing | General Brep trim, split and untrim operations |
| Lofting, sweeping, surface fairing | Not exposed as general modeling operations | Not exposed as general modeling operations | Use RhinoCommon modeling APIs or Rhino commands; exact fairing workflow still needs an in-Rhino test |
| Volume and centroid | No native mass-properties operation found | No native mass-properties operation found | `VolumeMassProperties.Compute` |

"Not exposed" means the inspected public API of that installed package did not contain the operation. It does not mean another open-source kernel could never perform it headlessly. The RhinoCommon column is based on McNeel's documented API and has not been executed here.

Our own code fills part of the headless gap: it samples untrimmed NURBS faces, welds the result, checks mesh topology, cuts triangle meshes with planes, and clips closed meshes for volume integration. These are mesh approximations and are labeled as such.

Additional observations from rhino3dm 9.2.0:

- A newly created file defaults to millimetres. Assigning `UnitSystem.Unset` or `CustomUnits` in the probe resulted in metres, so absence of a meaningful unit cannot always be detected from the file. Phase 1 should record units explicitly in our own metadata as well.
- `Brep.SolidOrientation` returned `Unknown` even for a valid closed box. The adapter computes signed volume from the derived mesh instead.
- `BrepFace.NormalAt` already accounts for face reversal. A native mirror transform of a box left inward-facing normals, so orientation must be rechecked after reflection.
- Mesh vertices default to single precision; the fixtures enable `UseDoublePrecisionVertices`.
- A freshly created Brep has no cached render mesh.

## License and rights

At the pinned Shipshape commit:

- `LICENSE:1-3` is the Apache License, Version 2.0.
- `README.md:86-88` says Apache 2.0.
- `pyproject.toml:10` says `license = "MIT"`, and line 19 declares the MIT classifier.
- There is no NOTICE file. The conflict exists from the first packaged release (`99a73e7`) through the pinned commit.

Both licenses are permissive, but they are not identical. Apache 2.0 includes an express patent license and patent-termination terms, and requires preservation of license, attribution and change notices when redistributing. MIT is shorter and has no express patent grant. The repository does not state that users may choose either license, so this must not be treated as dual licensing. Treat Shipshape as **unapproved for vendoring, copying, translating, or distributing as a dependency** until the maintainers clarify the license in writing for a specific commit. If reuse is later approved, comply with the clarified terms; applying Apache 2.0 obligations as well is a conservative option, but it does not replace clarification.

Solar Proa's root `LICENSE` is Apache 2.0. Its vessel geometry and downloadable assets were not used. rhino3dm 9.2.0 includes an MIT license from Robert McNeel & Associates; retain that notice if redistributing it. Rhino itself remains a separately licensed proprietary host.

Clean-room boundary:

- Keep upstream repositories outside product source, pinned and unmodified.
- The spike was written independently using standard geometric mathematics, but its author had inspected Shipshape. It is therefore an **independent implementation, not a formal two-team clean-room process**. For production, a separate implementer should work from the Phase 1 contract below and public mathematical references, without copying Shipshape code.
- Do not copy or translate Shipshape implementation, naming heuristics, or Solar Proa geometry into the product.
- If Shipshape is later cleared, run it as an optional external comparator behind the shim or a file/process boundary, with explicit unit and axis conversion.
- No Island assets or restricted ORC data were used.

## Phase 1 Rhino adapter contract

### Types and conventions

- `Vec3`: three finite float64 values. `Matrix4`: finite affine 4×4 matrix acting on column vectors.
- Canonical coordinates: **SI metres**, right-handed, **+X forward toward the bow, +Y to port, +Z up**. Origin is the vessel datum recorded with the design; fixtures use the aft baseline point on the centerplane. Angles are radians. Positive heel lowers starboard (right-handed rotation about +X); positive trim raises the bow (negative right-handed rotation about +Y).
- Phase 0 hydrostatics benchmarks use a different reporting convention: angles in degrees, and positive trim lowers the bow. Convert at the adapter boundary before comparing Phase 1 results with those benchmarks.
- Shipshape conversion, confined to the shim: `X_s = -1000 Y_c`, `Y_s = 1000 X_c`, `Z_s = 1000 Z_c`.
- `GeometryRef`: stable object UUID, design revision, and SHA-256 of the authoritative geometry.
- `NurbsPatch`: orders, Euclidean control points, positive weights, knot vectors with an explicit knot convention, parameter domains, face orientation, and trim loops.
- `TriangleMesh`: float64 vertices, oriented triangles, and a triangle-to-face map.
- `Plane`: normalized normal `n` and offset `d`, defining `n·p = d`. The submerged half-space is `n·p <= d`.
- `TopologyReport`: source Brep validity and solidity, derived-mesh closure, boundary and non-manifold edges, orientation consistency, component count, signed volume, and whether self-intersection was checked.
- `Provenance`: source artifact hash, object ID, revision, source units and frame, local-to-world transform, backend and version, meshing method, tolerances, and rights/license record.
- `GeometryArtifact`: schema version, identity, semantic role, exact geometry reference and NURBS data, optional derived mesh, topology report, and provenance.
- `Result<T>`: value or typed error, plus backend, revision, units, approximation status and estimated error where available.

### Methods

```text
GeometryReader.open(source, ReadOptions) -> Result<GeometryDocument>
GeometryDocument.list_objects() -> ObjectSummary[]
GeometryDocument.read(object_id, TessellationOptions) -> Result<GeometryArtifact>
GeometryDocument.close() -> void

HullGeometryBackend.capabilities() -> CapabilitySet
HullGeometryBackend.bounds(artifact) -> Result<Bounds>
HullGeometryBackend.evaluate(artifact, face_id, u, v, derivatives) -> Result<SurfaceSample>
HullGeometryBackend.transform(artifact, Matrix4) -> Result<GeometryArtifact>
HullGeometryBackend.tessellate(artifact, TessellationOptions) -> Result<GeometryArtifact>
HullGeometryBackend.section(artifact, Plane, method) -> Result<Section>
HullGeometryBackend.mass_properties(artifact, method) -> Result<MassProperties>
HullGeometryBackend.submerge(artifact, Plane, closure_policy) -> Result<SubmergedGeometry>

RhinoModelingBackend.join_and_close(artifacts, tolerance) -> Result<GeometryArtifact>
RhinoModelingBackend.boolean(a, b, operation, tolerance) -> Result<GeometryArtifact[]>
RhinoModelingBackend.trim(artifact, cutters, tolerance) -> Result<GeometryArtifact[]>
RhinoModelingBackend.fairness(artifact, options) -> Result<FairnessReport>
```

Implement the common reader and backend twice: a headless Python/rhino3dm version for Linux CI and a C# RhinoCommon version for the desktop plug-in and Rhino.Compute worker. Both exchange the same serialized IR. Modeling operations are available only through the RhinoCommon implementation unless another kernel is explicitly approved.

### Invariants

1. The authoritative exact geometry remains in the original .3dm or a validated neutral CAD file. Derived meshes never overwrite it.
2. Every input declares units, coordinate frame and local-to-world transform. Convert once at import. Reject missing or conflicting metadata; never infer placement from object position.
3. Identify hull components by stable IDs and explicit semantic roles, not by name substrings. Duplicate display names are allowed.
4. Artifacts are immutable. Transforms return a new artifact. Reject singular or non-finite matrices. Reflections reverse triangle winding and surface orientation; normals transform by the inverse transpose.
5. Surface normals are unit length and point outward for closed solids. Singular points return a typed error or an explicitly undefined normal.
6. Volume, centroid and submerged-volume calculations require a closed, consistently oriented, outward solid. Open hulls require an explicit, recorded closure operation before analysis. Never silently repair or flip geometry.
7. A derived mesh records its source hash and tolerances. If the source revision changes, the mesh and all dependent analyses are stale.
8. Sections and submerged results state whether they are exact Brep results or mesh approximations. Phase 1 acceptance requires convergence against analytic fixtures: propose relative volume error ≤ 0.1% for baseline hydrostatics, with the tolerance recorded per request.
9. Empty intersection is a successful empty result. Kernel failure, unsupported capability, invalid geometry and cancellation are distinct errors. No failure is converted into zero volume.
10. Reads do not modify the Rhino document. Authoritative writes require a staged change and explicit confirmation. Backend instances hold no process-global geometry state.
11. CAD metadata is untrusted data and must not be executed or treated as agent instructions.
12. The same analytic fixture suite must pass on headless Linux and on an authorized Rhino host before either backend is accepted.

## Consequences

Phase 1 starts with a small amount of additional schema and conversion work, but Rhino, Linux CI and browser clients share one definition of geometry. Shipshape remains usable as a reference for which hydrostatic operations are needed, without becoming a dependency of the workbench.
