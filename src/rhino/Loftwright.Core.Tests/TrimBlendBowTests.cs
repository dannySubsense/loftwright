using System.Diagnostics;
using System.Linq;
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
        Assert.Equal(0.0, report.MaxForefootDropM, 6);
        Assert.Equal(0, report.ForefootLocalMinima);
        Assert.Equal(0.0, report.MaxClosingRiseM, 6);
        Assert.Equal(0, report.ClosingRises);
        Assert.True(report.StemHeadOnLoa, "stem head must stay on LOA");
        Assert.True(report.MaxCutSurfaceDistanceM <= 1e-6, "cut samples must lie on the hull surface");
        Assert.True(report.CutSampleCount >= 40);
    }

    [Fact]
    public void Plan_gate_measures_drop_below_the_running_maximum()
    {
        var ys = new List<double>();
        ys.AddRange(Ramp(0.00600, 0.01401));
        ys.AddRange(Ramp(0.01401, 0.01100).Skip(1));
        ys.AddRange(Ramp(0.01100, 0.02979).Skip(1));
        ys.AddRange(Ramp(0.02979, 0.01400).Skip(1));
        var zs = Linspace(-0.16, 1.38, ys.Count);
        var cut = new List<double[]>();
        var setback = new List<double>();
        for (var i = 0; i < ys.Count; i++)
        {
            cut.Add(new[] { 0.0, ys[i], zs[i] });
            setback.Add(0.0);
        }

        var peak = 0;
        for (var i = 1; i < ys.Count; i++)
        {
            if (ys[i] > ys[peak])
            {
                peak = i;
            }
        }

        var payload = JsonSerializer.SerializeToElement(new Dictionary<string, object>
        {
            ["loa_m"] = 11.90,
            ["girth_from_stem_m"] = setback,
            ["max_cut_surface_distance_m"] = 0.0,
            ["cut_port"] = cut,
            ["stem_head"] = new[] { 11.90, 0.0, 1.38 },
            ["peak_z_m"] = zs[peak],
        });
        var report = TrimBlendBowContract.ValidateCut(payload);
        var step = 0.0;
        var fallEnd = Ramp(0.00600, 0.01401).Count + Ramp(0.01401, 0.01100).Count - 1;
        for (var i = 1; i < fallEnd; i++)
        {
            step = Math.Max(step, Math.Abs(ys[i] - ys[i - 1]));
        }

        Assert.True(step < 1e-4, "the synthetic dip must use steps smaller than the old per-step tolerance");
        Assert.Equal(0.00301, report.MaxForefootDropM, 5);
        Assert.True(report.ForefootLocalMinima > 0);
    }

    private static List<double> Ramp(double start, double end)
    {
        var count = (int)Math.Ceiling(Math.Abs(end - start) / 7.0e-5) + 1;
        return Linspace(start, end, count);
    }

    private static List<double> Linspace(double start, double end, int count)
    {
        var values = new List<double>(count);
        for (var i = 0; i < count; i++)
        {
            var t = count == 1 ? 0.0 : (double)i / (count - 1);
            values.Add(start + (end - start) * t);
        }

        return values;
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
            new TrimBlendBuildReport("Curvature", 0.25, 0.4, 0.0));
        Assert.Contains("max seam normal-angle jump deg: 0.25", text);
        Assert.Contains("max seam curvature mismatch 1/m: 0.4", text);
        Assert.Contains("max reference deviation outside cut m: 0", text);
        Assert.Contains("Not verified by CI", text);
        Assert.DoesNotContain("bulge", text);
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
