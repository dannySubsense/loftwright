## Environment and provenance

- Platform: {{PLATFORM}}. Core environment: .venv-bench, Python 3.13.
- NavalToolbox: PyPI prebuilt wheel navaltoolbox-0.10.0-cp313-cp313-manylinux_2_28_x86_64.whl, installed in the separate environment /tmp/batten-bench-venv. Wheel SHA-256: d11317426c2831727223c2600087c9722cd4528c4a3dc5b2cf96676024aed231. The installed extension binary matches this wheel. The upstream annotated tag v0.10.0 resolves to the pinned commit 6802d75ae8a977ec6c503c6464b8a1bd2fce858c. The published binary was not independently proven to be bit-for-bit identical to a build of that commit.
- Building NavalToolbox from the pinned source failed because the box has no C++ compiler. A retry with a local Zig compiler failed at linking because -lstdc++ is unavailable. See logs/navaltoolbox_build_initial_failure.log, logs/navaltoolbox_build_zig_initial_failure.log, and logs/navaltoolbox_build.log.
- NavalToolbox is AGPL-3.0-or-later and ran only as an external subprocess exchanging JSON files. The core reference and schema packages do not import it. Process separation alone does not settle licensing obligations for a distributed product.
- FreeCAD: no system freecad or freecadcmd was installed, and Docker, Conda, and Flatpak were unavailable. The official FreeCAD 26.3 Linux x86_64 AppImage was downloaded and extracted to /tmp/batten-bench-venv/freecad-runtime/ without sudo or FUSE. Its SHA-256 matched the GitHub release digest: e2028091b1e4168ce75f62f49e9a6694932f7865911a712efed1368ee96c39b2.
- FreeCAD Ship commit 8ddc63c726779d339680ad9e42cee2be0bd2e1a9 (LGPL-2.1-or-later) ran unmodified in that headless runtime. The runner loaded the numerical modules without executing the workbench's GUI package initializers and supplied simple ship and weight objects. FreeCAD Ship hydrostatics depends on FreeCAD Part and document objects; it was not run as standalone pure Python.
- All fixtures are original analytic geometry. No Island or ORC data were used.

## Conventions and tolerances

+x is forward, +y is port, +z is up, and the keel is z=0. Units are SI. Positive heel lowers starboard; positive trim lowers the bow. Buoyancy and flotation centers are reported in the canonical body frame. KB is the body-frame VCB above z=0, and KM = KB + BM; this reporting convention is also used for inclined cases. Waterplane second moments are centroidal and measured in the waterplane.

The Phase 0 brief does not specify numerical tolerances and requires a naval architect to establish them. These provisional tolerances were set before the runs:

- Planar bodies: absolute error ≤ max(2×10⁻⁵ × |reference|, 2×10⁻⁵ × (1 m)^p), allowing for NavalToolbox's float32 STL input.
- Curved bodies: absolute error ≤ max(0.5% × |reference|, 0.002 × (1 m)^p).
- p is the length dimension of the quantity. Relative error is undefined and shown as — when the reference is zero.
- B04 convergence gate: final observed volume-error order between 1.5 and 2.5.

Some reported quantities are algebraic derivatives of solver outputs, such as inertia = BM × volume, or the righting arm at a fixed waterplane from the solver's center of buoyancy. The JSON records the source of every value. Constant-volume GZ uses each external solver's own stability routine. NavalToolbox does not expose the transverse flotation center, and its longitudinal flotation center was not reconstructed for heeled cases; those entries are unsupported.

The reference is closed-form for upright polyhedra and uses exact clipping of the analytic polyhedron for inclined polyhedra. Ellipsoid volume, centers, and waterplane properties are closed-form; only the general ellipsoid's wetted area uses high-order quadrature. Constant-volume references solve for the waterline by bisection.

## Findings

### NavalToolbox

- **Waterlines through mesh vertices:** NavalToolbox rejected valid closed meshes with a waterline clipping error stating that a cut loop did not close, including the nominal B01 barge. The default planar mesh has two divisions per edge, placing vertices at z=1 m. The clean-room baseline solved the same meshes exactly.
- **Supplementary tessellation check:** {{SUPPLEMENT}} failed planar fixtures passed when the same polyhedron was supplied with one division per edge. These supplementary results do not change the primary outcomes.
- **Constant-volume accuracy:** in B02_wedge_gz, NavalToolbox returned 15.0009155 m³ instead of 15 m³, a relative error of 6.10×10⁻⁵, above the 2×10⁻⁵ planar tolerance.
- **90° heel:** on the canonical two-division barge, the 90° case failed at the hydrostatics evaluation following the stability calculation. In a supplementary check, NavalToolbox returned GZ=0 for 2 and 4 divisions and GZ=0.2 m for 1 and 3 divisions. The analytic value is 0.2 m.
- **Invalid geometry:** it accepted disconnected shells, overlapping shells, a closed self-intersecting shell, and the near-tangent case. Disconnected multihulls can be intentional in a general naval solver, but the single-hull fixture policy rejects them.
- **Repeatability:** some repeated results differed at floating-point roundoff level. The nominal barge clipping error message also changed between runs, although both runs raised the same error.

### FreeCAD Ship

- **Transverse metacentric radius at heel:** BMT() has no roll argument and divides the heeled waterplane inertia by the volume at zero roll. Every tested fixed case with nonzero heel returned an incorrect transverse BM. Longitudinal BM, volume, and buoyancy centers were otherwise consistent.
- **Density:** FreeCAD Ship assumes 1025 kg/m³. The fresh-water displacement reported here is the FreeCAD volume multiplied by the fixture density.
- **GZ trim:** the GZ routine supports free trim or zero trim only. The fixed nonzero-trim GZ case is marked unsupported.
- **Ellipsoid construction:** applying an affine transform to a whole sphere in FreeCAD 26.3 produced a defective B-spline solid and inaccurate hydrostatics. The final runs use a native sphere for the sphere fixture and eight separately transformed and fused octants for the ellipsoid, which removed this conversion error.
- **Invalid geometry:** FreeCAD Ship returned numerical results for inverted normals, a flipped face, disconnected and overlapping shells, one degenerate-triangle case, and tangent or near-tangent waterplanes. For the tangent case, its fallback randomly perturbs the free surface, so repeated runs returned different volumes.
- **Empty mesh:** the empty-mesh rejection in the FreeCAD column was raised by the benchmark adapter before calling FreeCAD Ship.
