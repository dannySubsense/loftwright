using System.Globalization;
using System.Text;
using System.Text.Json;

namespace Loftwright.Core;

/// <summary>
/// Headless checks for the trim-blend cut, ribbon inputs, and report text.
/// RhinoCommon cannot run on the CI agent, so the blend surface itself is
/// not exercised here.
/// </summary>
public static class TrimBlendBowContract
{
    public static TrimBlendBowReport ValidateCut(JsonElement payload)
    {
        var loa = payload.GetProperty("loa_m").GetDouble();
        var girth = ReadDoubles(payload.GetProperty("girth_from_stem_m"));
        var cut = ReadPoints(payload.GetProperty("cut_port"));
        var maxSurfaceDistance = payload.GetProperty("max_cut_surface_distance_m").GetDouble();
        var stemHead = ReadPoint(payload.GetProperty("stem_head"));
        var peakZ = payload.GetProperty("peak_z_m").GetDouble();

        var girthMonotone = true;
        for (var i = 1; i < girth.Count; i++)
        {
            if (girth[i] + 1e-9 < girth[i - 1])
            {
                girthMonotone = false;
            }
        }

        var peak = 0;
        for (var i = 1; i < cut.Count; i++)
        {
            if (cut[i].Y > cut[peak].Y)
            {
                peak = i;
            }
        }

        const double planTolM = 1e-6;
        var runningMax = cut[0].Y;
        var maxForefootDrop = 0.0;
        var forefootMinima = 0;
        for (var i = 0; i <= peak; i++)
        {
            runningMax = Math.Max(runningMax, cut[i].Y);
            var drop = runningMax - cut[i].Y;
            if (drop > maxForefootDrop)
            {
                maxForefootDrop = drop;
            }

            if (drop > planTolM)
            {
                forefootMinima++;
            }
        }

        var runningMin = cut[peak].Y;
        var maxClosingRise = 0.0;
        var closingRises = 0;
        for (var i = peak + 1; i < cut.Count; i++)
        {
            runningMin = Math.Min(runningMin, cut[i].Y);
            var rise = cut[i].Y - runningMin;
            if (rise > maxClosingRise)
            {
                maxClosingRise = rise;
            }

            if (rise > planTolM)
            {
                closingRises++;
            }
        }

        var stemHeadOnLoa = Math.Abs(stemHead.X - loa) <= 1e-6 && Math.Abs(stemHead.Y) <= 1e-9;
        if (maxSurfaceDistance > 1e-6)
        {
            throw new InvalidOperationException(
                $"cut sample is {maxSurfaceDistance} m off the hull surface");
        }

        return new TrimBlendBowReport(
            girthMonotone,
            forefootMinima,
            closingRises,
            stemHeadOnLoa,
            peakZ,
            cut.Count,
            maxForefootDrop,
            maxClosingRise,
            maxSurfaceDistance);
    }

    public static IReadOnlyList<RibbonStation> RibbonInputs(
        IReadOnlyList<(double X, double Y, double Z)> stem,
        double widthM,
        int side)
    {
        if (widthM <= 0.0)
        {
            throw new ArgumentOutOfRangeException(nameof(widthM), "ribbon width must be positive");
        }

        if (side != 1 && side != -1)
        {
            throw new ArgumentOutOfRangeException(nameof(side), "side must be +1 for port or -1 for starboard");
        }

        var stations = new List<RibbonStation>(stem.Count);
        foreach (var point in stem)
        {
            stations.Add(new RibbonStation(
                point.X,
                point.Y,
                point.Z,
                point.X,
                point.Y + side * widthM,
                point.Z));
        }

        return stations;
    }

    public static string FormatReport(TrimBlendBuildReport report)
    {
        var text = new StringBuilder();
        text.AppendLine("Loftwright trim-blend bow report");
        text.AppendLine($"continuity: {report.Continuity}");
        text.AppendLine($"max seam normal-angle jump deg: {report.MaxSeamAngleDeg.ToString("0.###", CultureInfo.InvariantCulture)}");
        text.AppendLine($"max seam curvature mismatch 1/m: {report.MaxCurvatureMismatch.ToString("0.###", CultureInfo.InvariantCulture)}");
        text.AppendLine($"max reference deviation outside cut m: {report.MaxReferenceDeviationM.ToString("0.######", CultureInfo.InvariantCulture)}");
        text.Append("RhinoCommon measurement. Not verified by CI.");
        return text.ToString();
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
            points.Add((item[0].GetDouble(), item[1].GetDouble(), item[2].GetDouble()));
        }

        return points;
    }

    private static (double X, double Y, double Z) ReadPoint(JsonElement point)
    {
        return (point[0].GetDouble(), point[1].GetDouble(), point[2].GetDouble());
    }
}

public sealed record TrimBlendBowReport(
    bool SetbackMonotone,
    int ForefootLocalMinima,
    int ClosingRises,
    bool StemHeadOnLoa,
    double PeakZM,
    int CutSampleCount,
    double MaxForefootDropM,
    double MaxClosingRiseM,
    double MaxCutSurfaceDistanceM);

public sealed record RibbonStation(
    double StemX,
    double StemY,
    double StemZ,
    double EdgeX,
    double EdgeY,
    double EdgeZ);

public sealed record TrimBlendBuildReport(
    string Continuity,
    double MaxSeamAngleDeg,
    double MaxCurvatureMismatch,
    double MaxReferenceDeviationM);
