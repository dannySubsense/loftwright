using System.Diagnostics;
using System.Text.Json;
using Loftwright.Core;

namespace Loftwright.Core.Tests;

public sealed class TrimBlendBowTests
{
    [Fact]
    public void Cut_and_patch_samples_satisfy_the_headless_contract()
    {
        var payload = LoadLivePayload();
        var report = TrimBlendBowContract.Validate(payload);
        Assert.True(report.SetbackMonotone, "girth setback s(z) must be monotone");
        Assert.Equal(0, report.PlanHalfBreadthLocalMinima);
        Assert.True(report.StemHeadOnLoa, "stem head must stay on LOA");
        Assert.True(report.PatchReachesStemHead, "bow patch must reach the stem head");
        Assert.True(report.CutSampleCount >= 40);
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
