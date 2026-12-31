using System.Diagnostics;
using System.Text.Json;
using Loftwright.Core;

namespace Loftwright.Core.Tests;

public sealed class BowRadiusTests
{
    [Fact]
    public void Rail_samples_satisfy_the_headless_contract()
    {
        var payload = LoadLivePayload();
        var report = BowRadiusContract.ValidateRails(payload);
        Assert.True(report.StemHeadOnLoa, "stem head must stay on LOA");
        Assert.True(report.MaxRailSurfaceDistanceM <= 1e-6, "rail samples must lie on the hull surface");
        Assert.True(report.RailSampleCount >= 40);
        Assert.False(report.SetbackMonotone);
        Assert.True(report.MaxSetbackDropM > 0.001);
    }

    [Fact]
    public void Setback_drop_uses_the_running_maximum()
    {
        var setback = new[] { 0.0, 0.010, 0.018, 0.004, 0.006 };
        var payload = JsonSerializer.SerializeToElement(new Dictionary<string, object>
        {
            ["loa_m"] = 11.90,
            ["setback_m"] = setback,
            ["max_rail_surface_distance_m"] = 0.0,
            ["max_setback_drop_m"] = 0.014,
            ["stem_head"] = new[] { 11.90, 0.0, 1.38 },
        });
        var report = BowRadiusContract.ValidateRails(payload);
        Assert.Equal(0.014, report.MaxSetbackDropM, 9);
        Assert.False(report.SetbackMonotone);
    }

    [Fact]
    public void Report_text_names_the_radius_measurements()
    {
        var text = BowRadiusContract.FormatReport(
            new BowRadiusBuildReport(
                "CreateFilletEdgesVariableRadius",
                "Tangency",
                0.25,
                0.4,
                0.0,
                new[] { new AnchorRadiusCheck(1.0, 0.040, 0.038) }));
        Assert.Contains("max seam normal-angle jump deg: 0.25", text);
        Assert.Contains("max seam curvature mismatch 1/m: 0.4", text);
        Assert.Contains("max reference deviation outside rails m: 0", text);
        Assert.Contains("requested R m=0.04", text);
        Assert.Contains("built R m=0.038", text);
        Assert.Contains("Not verified by CI", text);
    }

    private static JsonElement LoadLivePayload()
    {
        var start = new ProcessStartInfo
        {
            FileName = FixturePaths.PythonExecutable,
            ArgumentList =
            {
                "-c",
                "from dataclasses import replace; import json; "
                + "from loftwright.domain.hull import HullParameters; "
                + "from loftwright.hull.generator import generate_hull; "
                + "from loftwright.hull.bow_radius import apply_bow_radius, bow_radius_export_payload; "
                + "hull = generate_hull(HullParameters.reference_39ft()); "
                + "params = replace(HullParameters.reference_39ft(), bow_method='radius'); "
                + "result = apply_bow_radius(params, hull.surfaces['port'], hull.surfaces['starboard']); "
                + "print(json.dumps(bow_radius_export_payload(result)))",
            },
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            WorkingDirectory = FixturePaths.RepoRoot,
        };
        start.Environment["PYTHONPATH"] = Path.Combine(FixturePaths.RepoRoot, "src");
        using var process = Process.Start(start) ?? throw new InvalidOperationException("python did not start");
        var stdout = process.StandardOutput.ReadToEnd();
        var stderr = process.StandardError.ReadToEnd();
        process.WaitForExit();
        if (process.ExitCode != 0)
        {
            throw new InvalidOperationException(stderr);
        }

        using var document = JsonDocument.Parse(stdout);
        return document.RootElement.Clone();
    }
}
