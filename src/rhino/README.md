# Loftwright Rhino 8 workbench

This folder holds the Phase 1 Unit 4 Rhino 8 plug-in. Geometry, hydrostatics,
fairing, and revision integrity stay in the Python package. The C# projects
read those contracts and call `python -m loftwright`.

## Projects

- `Loftwright.Core` targets `net7.0` and has no Rhino runtime dependency.
- `Loftwright.Rhino` is the RhinoCommon + Eto.Forms plug-in (`.rhp`).
- `Loftwright.Core.Tests` is the xUnit suite for the Core library.

## Build

Install the .NET 8 SDK (it can target `net7.0`) and a Python 3.11+ environment
with Loftwright installed:

```sh
python3 -m pip install -e ".[dev]"
dotnet build src/rhino/Loftwright.sln
dotnet test src/rhino/Loftwright.Core.Tests
```

Headless Linux CI compiles `Loftwright.Rhino` against the official
`RhinoCommon` 8.x NuGet package. A live Rhino 8 install is required only to
load the plug-in.

## Load in Rhino 8 (Windows and macOS)

1. Build `Loftwright.Rhino`. The plug-in is
   `src/rhino/Loftwright.Rhino/bin/Debug/Loftwright.Rhino.rhp` together with
   `Loftwright.Core.dll`.
2. Point the process at Python and this repository:

   ```sh
   export LOFTWRIGHT_PYTHON=/path/to/python
   export LOFTWRIGHT_ROOT=/path/to/loftwright
   export LOFTWRIGHT_STORE=/path/to/revision-store
   ```

   On Windows, set the same variables in the environment that launches Rhino.

3. In Rhino, run `PlugInManager`, choose **Install**, and select
   `Loftwright.Rhino.rhp`.
4. Run `LoftwrightWorkbench` to open or close the dockable panel.
5. Run `LoftwrightImportRevision` to import a verified revision `.3dm` and plot
   S. S. Rabl curves onto:
   - `Loftwright::Hull`
   - `Loftwright::Rabl::Stations`
   - `Loftwright::Rabl::Waterlines`
   - `Loftwright::Rabl::Buttocks`
   - `Loftwright::Rabl::Diagonals`
6. Run `LoftwrightRabl` for command-line access to the nostalgic
   **S. S. Rabl** menu.

The panel verifies `content_sha256` before import, shows hydrostatics, yacht
ratios, and hull-class envelopes, and routes staged **Accept** / **Reject**
through the Python bridge. Accept is the only path that writes a new revision.
