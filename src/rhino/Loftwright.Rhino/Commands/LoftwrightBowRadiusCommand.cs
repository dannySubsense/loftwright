using Loftwright.Core;
using Loftwright.Rhino.Geometry;
using Rhino;
using Rhino.Commands;
using Rhino.DocObjects;
using Rhino.Geometry;
using Rhino.Input.Custom;

namespace Loftwright.Rhino.Commands;

public sealed class LoftwrightBowRadiusCommand : Command
{
    public override string EnglishName => "LoftwrightBowRadius";

    protected override Result RunCommand(RhinoDoc doc, RunMode mode)
    {
        var commit = false;
        var options = new GetOption();
        options.SetCommandPrompt("Bow radius");
        options.AcceptNothing(true);
        var commitOption = new OptionToggle(false, "Preview", "Commit");
        options.AddOptionToggle("Commit", ref commitOption);
        options.Get();
        commit = commitOption.CurrentValue;

        var portHull = FindBrep(doc, "hull::port", "Port hull");
        var starboardHull = FindBrep(doc, "hull::starboard", "Starboard hull");
        var portRail = FindCurve(doc, "bow::rails", "Port radius rail");
        var starboardRail = FindCurve(doc, "bow::rails", "Starboard radius rail");
        var portReference = FindBrep(doc, "bow::reference_hull", "Reference port hull");
        var stem = FindCurve(doc, "bow::rails", "Stem edge");
        var anchors = ReadAnchors(doc);
        if (portHull is null || starboardHull is null || portRail is null || starboardRail is null ||
            portReference is null || stem is null || anchors.Count < 2)
        {
            RhinoApp.WriteLine("Open a bow-radius .3dm with hull sides, bow::rails, bow::anchors, and bow::reference_hull.");
            return Result.Failure;
        }

        BowRadiusPreview preview;
        try
        {
            preview = BowRadiusJoiner.BuildPreview(
                portHull,
                starboardHull,
                portRail,
                starboardRail,
                stem,
                portReference,
                anchors,
                doc.ModelAbsoluteTolerance);
        }
        catch (Exception ex)
        {
            RhinoApp.WriteLine(ex.Message);
            return Result.Failure;
        }

        ReplacePreview(doc, preview);
        RhinoApp.WriteLine(BowRadiusContract.FormatReport(preview.Report));
        if (!commit)
        {
            doc.Views.Redraw();
            return Result.Success;
        }

        try
        {
            var solid = BowRadiusJoiner.Commit(
                portHull,
                starboardHull,
                portRail,
                starboardRail,
                preview,
                doc.ModelAbsoluteTolerance);
            var layer = EnsureLayer(doc, "bow::result");
            var attrs = new ObjectAttributes { LayerIndex = layer, Name = "Bow radius hull" };
            doc.Objects.AddBrep(solid, attrs);
            doc.Views.Redraw();
            return Result.Success;
        }
        catch (Exception ex)
        {
            RhinoApp.WriteLine(ex.Message);
            return Result.Failure;
        }
    }

    private static void ReplacePreview(RhinoDoc doc, BowRadiusPreview preview)
    {
        var layer = EnsureLayer(doc, "bow::preview");
        var existing = doc.Objects.FindByLayer(doc.Layers[layer]);
        if (existing is not null)
        {
            foreach (var obj in existing)
            {
                doc.Objects.Delete(obj, true);
            }
        }

        var attrs = new ObjectAttributes { LayerIndex = layer, Name = "Bow radius preview" };
        doc.Objects.AddBrep(preview.Solid, attrs);
        foreach (var section in preview.Sections)
        {
            doc.Objects.AddCurve(section, new ObjectAttributes { LayerIndex = layer });
        }
    }

    private static List<(double T, double RadiusM, Point3d Point)> ReadAnchors(RhinoDoc doc)
    {
        var anchors = new List<(double T, double RadiusM, Point3d Point)>();
        foreach (var obj in doc.Objects)
        {
            if (doc.Layers[obj.Attributes.LayerIndex].Name != "bow::anchors")
            {
                continue;
            }

            if (obj.Geometry is not global::Rhino.Geometry.Point point)
            {
                continue;
            }

            var text = obj.Attributes.GetUserString("bow_radius") ?? "";
            if (!TryParseAnchor(text, out var t, out var radius))
            {
                continue;
            }

            anchors.Add((t, radius, point.Location));
        }

        anchors.Sort((a, b) => a.T.CompareTo(b.T));
        return anchors;
    }

    private static bool TryParseAnchor(string text, out double t, out double radius)
    {
        t = 0.0;
        radius = 0.0;
        double? parsedT = null;
        double? parsedR = null;
        foreach (var part in text.Split(';'))
        {
            var pair = part.Split('=');
            if (pair.Length != 2)
            {
                continue;
            }

            if (pair[0] == "t" && double.TryParse(pair[1], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var tValue))
            {
                parsedT = tValue;
            }

            if (pair[0] == "R" && double.TryParse(pair[1], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var rValue))
            {
                parsedR = rValue;
            }
        }

        if (parsedT is null || parsedR is null)
        {
            return false;
        }

        t = parsedT.Value;
        radius = parsedR.Value;
        return true;
    }

    private static Brep? FindBrep(RhinoDoc doc, string layer, string name)
    {
        foreach (var obj in doc.Objects)
        {
            if (obj.Attributes.Name == name && doc.Layers[obj.Attributes.LayerIndex].Name == layer)
            {
                return obj.Geometry as Brep ?? Brep.TryConvertBrep(obj.Geometry);
            }
        }

        return null;
    }

    private static Curve? FindCurve(RhinoDoc doc, string layer, string name)
    {
        foreach (var obj in doc.Objects)
        {
            if (obj.Attributes.Name == name && doc.Layers[obj.Attributes.LayerIndex].Name == layer)
            {
                return obj.Geometry as Curve;
            }
        }

        return null;
    }

    private static int EnsureLayer(RhinoDoc doc, string name)
    {
        var index = doc.Layers.FindByFullPath(name, -1);
        if (index >= 0)
        {
            return index;
        }

        return doc.Layers.Add(name, System.Drawing.Color.DarkSlateBlue);
    }
}
