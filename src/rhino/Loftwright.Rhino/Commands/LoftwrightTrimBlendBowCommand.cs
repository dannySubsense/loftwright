using Loftwright.Core;
using Loftwright.Rhino.Geometry;
using Rhino;
using Rhino.Commands;
using Rhino.DocObjects;
using Rhino.Geometry;
using Rhino.Input.Custom;

namespace Loftwright.Rhino.Commands;

public sealed class LoftwrightTrimBlendBowCommand : Command
{
    public override string EnglishName => "LoftwrightTrimBlendBow";

    protected override Result RunCommand(RhinoDoc doc, RunMode mode)
    {
        var bulgeTrimmed = 1.0;
        var bulgeRibbon = 1.0;
        var ribbonWidth = 0.020;
        var options = new GetOption();
        options.SetCommandPrompt("Trim-blend bow options");
        options.AcceptNothing(true);
        var bulge0 = new OptionDouble(bulgeTrimmed, 0.05, 5.0);
        var bulge1 = new OptionDouble(bulgeRibbon, 0.05, 5.0);
        var width = new OptionDouble(ribbonWidth, 0.005, 0.080);
        options.AddOptionDouble("BulgeTrimmed", ref bulge0);
        options.AddOptionDouble("BulgeRibbon", ref bulge1);
        options.AddOptionDouble("RibbonWidth", ref width);
        options.Get();
        bulgeTrimmed = bulge0.CurrentValue;
        bulgeRibbon = bulge1.CurrentValue;
        ribbonWidth = width.CurrentValue;

        var portHull = FindBrep(doc, "bow::trimmed_hull", "Port hull for trim");
        var starboardHull = FindBrep(doc, "bow::trimmed_hull", "Starboard hull for trim");
        var portCut = FindCurve(doc, "bow::cut", "Port cut curve");
        var starboardCut = FindCurve(doc, "bow::cut", "Starboard cut curve");
        var stem = FindCurve(doc, "bow::cut", "Stem centreline");
        var portReference = FindBrep(doc, "bow::reference_hull", "Reference port hull");
        var starboardReference = FindBrep(doc, "bow::reference_hull", "Reference starboard hull");
        if (portHull is null || starboardHull is null || portCut is null || starboardCut is null ||
            stem is null || portReference is null || starboardReference is null)
        {
            RhinoApp.WriteLine("Open a trim-blend .3dm with bow::trimmed_hull, bow::cut, and bow::reference_hull.");
            return Result.Failure;
        }

        try
        {
            var resultLayer = EnsureLayer(doc, "bow::result");
            var sectionLayer = EnsureLayer(doc, "bow::sections");
            BuildOne(doc, portHull, portCut, stem, portReference, 1, ribbonWidth, bulgeTrimmed, bulgeRibbon, resultLayer, sectionLayer);
            BuildOne(doc, starboardHull, starboardCut, stem, starboardReference, -1, ribbonWidth, bulgeTrimmed, bulgeRibbon, resultLayer, sectionLayer);
            doc.Views.Redraw();
            return Result.Success;
        }
        catch (Exception ex)
        {
            RhinoApp.WriteLine(ex.Message);
            return Result.Failure;
        }
    }

    private static void BuildOne(
        RhinoDoc doc,
        Brep hull,
        Curve cut,
        Curve stem,
        Brep reference,
        int side,
        double ribbonWidth,
        double bulgeTrimmed,
        double bulgeRibbon,
        int resultLayer,
        int sectionLayer)
    {
        var built = TrimBlendBowJoiner.BuildSide(
            hull,
            cut,
            stem,
            reference,
            side,
            ribbonWidth,
            bulgeTrimmed,
            bulgeRibbon,
            doc.ModelAbsoluteTolerance);
        var attrs = new ObjectAttributes { LayerIndex = resultLayer, Name = side > 0 ? "Port trim-blend bow" : "Starboard trim-blend bow" };
        doc.Objects.AddBrep(built.Joined, attrs);
        foreach (var section in built.Sections)
        {
            var sectionAttrs = new ObjectAttributes { LayerIndex = sectionLayer };
            doc.Objects.AddCurve(section, sectionAttrs);
        }

        RhinoApp.WriteLine(side > 0 ? "Port" : "Starboard");
        RhinoApp.WriteLine(TrimBlendBowContract.FormatReport(built.Report));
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
