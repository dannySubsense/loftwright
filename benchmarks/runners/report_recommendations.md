## Recommendations

1. Keep the independent analytic fixtures and the clean-room validator as regression gates. Validate every imported hull before sending it to an external solver, and require explicit handling of multihulls.
2. FreeCAD Ship is suitable as an external exact-geometry reference for upright hydrostatics and zero-trim GZ, provided ellipsoid construction is checked. Do not use its BMT() result for heeled waterplanes without correcting the volume used.
3. NavalToolbox agrees closely with the clean-room mesh solver when its clipping succeeds, but it needs a fix or a controlled preprocessing step for waterlines that pass through mesh vertices. Do not silently perturb the waterline without recording the change.
4. Control mesh refinement for curved hulls. The ellipsoid volume error was about 0.78% at 1,280 triangles and 0.049% at 20,480 triangles.
5. Have a naval architect approve tolerances before treating any result as an accuracy claim. No result here establishes safety or regulatory compliance.

## Reproduction

    cd /workspace/batten-phase0/benchmarks
    .venv-bench/bin/python -m reference.generate_fixtures
    .venv-bench/bin/python -m runners.run_suite
    /tmp/batten-bench-venv/bin/python runners/naval_supplement.py
    .venv-bench/bin/python -m pytest -q tests
    .venv-bench/bin/python -m runners.write_report
