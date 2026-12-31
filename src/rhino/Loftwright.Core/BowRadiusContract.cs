using System.Globalization;
using System.Text;
using System.Text.Json;

namespace Loftwright.Core;

/// <summary>
/// Headless checks for the bow-radius rails and the preview report text.
/// RhinoCommon cannot run on the CI agent, so the fillet itself is not
/// exercised here.
/// </summary>
public static class BowRadiusContract
{
    public static BowRadiusReport ValidateRails(JsonElement payload)
    {
        var loa = payload.GetProperty("loa_m").GetDouble();
        var setback = ReadDoubles(payload.GetProperty("setback_m"));
        var maxSurfaceDistance = payload.GetProperty("max_rail_surface_distance_m").GetDouble();
        var stemHead = ReadPoint(payload.GetProperty("stem_head"));
        var reportedDrop = payload.GetProperty("max_setback_drop_m").GetDouble();

        var running = setback[0];
        var maxDrop = 0.0;
        for (var i = 0; i < setback.Count; i++)
        {
            running = Math.Max(running, setback[i]);
            maxDrop = Math.Max(maxDrop, running - setback[i]);
        }

        if (maxSurfaceDistance > 1e-6)
        {
            throw new InvalidOperationException(
                $"rail sample is {maxSurfaceDistance} m off the hull surface");
        }

        if (Math.Abs(maxDrop - reportedDrop) > 1e-9)
        {
            throw new InvalidOperationException("reported setback drop does not match the rail samples");
        }

        var stemHeadOnLoa = Math.Abs(stemHead.X - loa) <= 1e-6 && Math.Abs(stemHead.Y) <= 1e-9;
        return new BowRadiusReport(
            maxDrop <= 1e-4,
            stemHeadOnLoa,
            setback.Count,
            maxDrop,
            maxSurfaceDistance);
    }

    public static string FormatReport(BowRadiusBuildReport report)
    {
        var text = new StringBuilder();
        text.AppendLine("Loftwright bow-radius report");
        text.AppendLine($"route: {report.Route}");
        text.AppendLine($"continuity: {report.Continuity}");
        text.AppendLine($"max seam normal-angle jump deg: {report.MaxSeamAngleDeg.ToString("0.###", CultureInfo.InvariantCulture)}");
        text.AppendLine($"max seam curvature mismatch 1/m: {report.MaxCurvatureMismatch.ToString("0.###", CultureInfo.InvariantCulture)}");
        text.AppendLine($"max reference deviation outside rails m: {report.MaxReferenceDeviationM.ToString("0.######", CultureInfo.InvariantCulture)}");
        foreach (var anchor in report.AnchorRadii)
        {
            text.AppendLine(
                $"anchor t={anchor.T.ToString("0.###", CultureInfo.InvariantCulture)} requested R m={anchor.RequestedM.ToString("0.######", CultureInfo.InvariantCulture)} built R m={anchor.BuiltM.ToString("0.######", CultureInfo.InvariantCulture)}");
        }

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

    private static (double X, double Y, double Z) ReadPoint(JsonElement point)
    {
        return (point[0].GetDouble(), point[1].GetDouble(), point[2].GetDouble());
    }
}

public sealed record BowRadiusReport(
    bool SetbackMonotone,
    bool StemHeadOnLoa,
    int RailSampleCount,
    double MaxSetbackDropM,
    double MaxRailSurfaceDistanceM);

public sealed record AnchorRadiusCheck(double T, double RequestedM, double BuiltM);

public sealed record BowRadiusBuildReport(
    string Route,
    string Continuity,
    double MaxSeamAngleDeg,
    double MaxCurvatureMismatch,
    double MaxReferenceDeviationM,
    IReadOnlyList<AnchorRadiusCheck> AnchorRadii);
