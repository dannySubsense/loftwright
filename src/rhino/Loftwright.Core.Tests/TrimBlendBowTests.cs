using System.Diagnostics;
using System.Text.Json;
using Loftwright.Core;

namespace Loftwright.Core.Tests;

public sealed class TrimBlendBowTests
{
    [Fact]
    public void Cut_samples_satisfy_the_headless_contract()
    {
        var payload = LoadLivePayload();
        var report = TrimBlendBowContract.ValidateCut(payload);
        Assert.True(report.SetbackMonotone, "girth setback s(z) must be monotone");
        Assert.Equal(0, report.ForefootLocalMinima);
        Assert.Equal(0, report.ClosingRises);
        Assert.True(report.StemHeadOnLoa, "stem head must stay on LOA");
        Assert.True(report.CutSampleCount >= 40);
    }

    [Fact]
    public void Ribbon_inputs_leave_the_stem_normal_to_the_centreplane()
    {
        var stem = new (double X, double Y, double Z)[]
        {
            (11.70, 0.0, 1.10),
            (11.90, 0.0, 1.38),
        };
        var port = TrimBlendBowContract.RibbonInputs(stem, 0.020, 1);
        var starboard = TrimBlendBowContract.RibbonInputs(stem, 0.020, -1);
        Assert.Equal(0.020, port[0].EdgeY, 12);
        Assert.Equal(-0.020, starboard[1].EdgeY, 12);
        Assert.Equal(stem[1].X, port[1].EdgeX, 12);
        Assert.Equal(stem[1].Z, port[1].EdgeZ, 12);
    }

    [Fact]
    public void Report_text_names_the_three_measurements()
    {
        var text = TrimBlendBowContract.FormatReport(
            new TrimBlendBuildReport("Curvature", 1.0, 1.0, 0.25, 0.4, 0.0));
        Assert.Contains("max seam normal-angle jump deg: 0.25", text);
        Assert.Contains("max seam curvature mismatch 1/m: 0.4", text);
        Assert.Contains("max reference deviation outside cut m: 0", text);
        Assert.Contains("Not verified by CI", text);
        Assert.Contains("bulge applied: no", text);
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
                + "from loftwright.hull.trim_blend import apply_trim_blend, trim_blend_export_payload; "
                + "hull = generate_hull(HullParameters.reference_39ft()); "
                + "params = replace(HullParameters.reference_39ft(), bow_method='trim_blend'); "
                + "result = apply_trim_blend(params, hull.surfaces['port']); "
                + "print(json.dumps(trim_blend_export_payload(result)))",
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
