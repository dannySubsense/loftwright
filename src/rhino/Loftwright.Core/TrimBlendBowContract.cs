using System.Text.Json;

namespace Loftwright.Core;

/// <summary>
/// Headless checks for the trim-blend cut and patch samples.
/// RhinoCommon trimming cannot run in the CI agent, so this contract is
/// what the dotnet job actually exercises.
/// </summary>
public static class TrimBlendBowContract
{
    public static TrimBlendBowReport Validate(JsonElement payload)
    {
        var loa = payload.GetProperty("loa_m").GetDouble();
        var setback = ReadDoubles(payload.GetProperty("setback_s_m"));
        var cut = ReadPoints(payload.GetProperty("cut_port"));
        var stemHead = ReadPoint(payload.GetProperty("stem_head"));
        var patch = payload.GetProperty("patch_port");

        var setbackMonotone = true;
        for (var i = 1; i < setback.Count; i++)
        {
            if (setback[i] + 1e-9 < setback[i - 1])
            {
                setbackMonotone = false;
            }
        }

        var localMinima = 0;
        for (var i = 1; i < cut.Count - 1; i++)
        {
            if (cut[i].Y < cut[i - 1].Y - 2e-4 && cut[i].Y < cut[i + 1].Y - 2e-4)
            {
                localMinima++;
            }
        }

        var patchMaxX = double.NegativeInfinity;
        var patchMaxZ = double.NegativeInfinity;
        foreach (var row in patch.EnumerateArray())
        {
            foreach (var point in row.EnumerateArray())
            {
                var xyz = ReadPoint(point);
                patchMaxX = Math.Max(patchMaxX, xyz.X);
                patchMaxZ = Math.Max(patchMaxZ, xyz.Z);
            }
        }

        var stemHeadOnLoa = Math.Abs(stemHead.X - loa) <= 1e-6 && Math.Abs(stemHead.Y) <= 1e-9;
        var patchReachesStemHead = patchMaxX + 1e-4 >= loa;
        return new TrimBlendBowReport(
            setbackMonotone,
            localMinima,
            stemHeadOnLoa,
            patchReachesStemHead,
            patchMaxX,
            patchMaxZ,
            cut.Count);
    }

    private static List<double> ReadDoubles(JsonElement array)
    {
        var values = new List<double>();
        foreach (var item in array.EnumerateArray())
        {
            values.Add(item.GetDouble());
        }

        return values;
    }

    private static List<(double X, double Y, double Z)> ReadPoints(JsonElement array)
    {
        var points = new List<(double X, double Y, double Z)>();
        foreach (var item in array.EnumerateArray())
        {
            points.Add(ReadPoint(item));
        }

        return points;
    }

    private static (double X, double Y, double Z) ReadPoint(JsonElement point)
    {
        if (point.ValueKind == JsonValueKind.Array)
        {
            return (point[0].GetDouble(), point[1].GetDouble(), point[2].GetDouble());
        }

        return (
            point.GetProperty("x").GetDouble(),
            point.GetProperty("y").GetDouble(),
            point.GetProperty("z").GetDouble());
    }
}

public sealed record TrimBlendBowReport(
    bool SetbackMonotone,
    int PlanHalfBreadthLocalMinima,
    bool StemHeadOnLoa,
    bool PatchReachesStemHead,
    double PatchMaxX,
    double PatchMaxZ,
    int CutSampleCount);
