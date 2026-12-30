using Loftwright.Rhino.Geometry;
using Rhino;
using Rhino.Commands;
using Rhino.DocObjects;
using Rhino.Geometry;
using Rhino.Input;
using Rhino.Input.Custom;

namespace Loftwright.Rhino.Commands;

public sealed class LoftwrightTrimBlendBowCommand : Command
{
    public override string EnglishName => "LoftwrightTrimBlendBow";

    protected override Result RunCommand(RhinoDoc doc, RunMode mode)
    {
        var hull = PickBrep(doc, "Hull brep to trim");
        var cut = PickCurve(doc, "Port or starboard cut curve");
        var patch = PickBrep(doc, "Bow patch brep");
        if (hull is null || cut is null || patch is null)
        {
            return Result.Cancel;
        }

        try
        {
            var joined = TrimBlendBowJoiner.JoinTrimmedBow(hull, cut, patch, doc.ModelAbsoluteTolerance);
            doc.Objects.AddBrep(joined);
            doc.Views.Redraw();

            var check = new GetOption();
            check.SetCommandPrompt("Run BlendSrf cross-check");
            check.AddOption("No");
            check.AddOption("Yes");
            check.Get();
            if (check.Result() == GetResult.Option && check.Option().EnglishName == "Yes")
            {
                RhinoApp.WriteLine(
                    "BlendSrf cross-check needs the trimmed face and a stem ribbon. "
                    + "Select those in Rhino after the join; the joiner reports max deviation from the lofted patch.");
            }

            return Result.Success;
        }
        catch (Exception ex)
        {
            RhinoApp.WriteLine(ex.Message);
            return Result.Failure;
        }
    }

    private static Brep? PickBrep(RhinoDoc doc, string prompt)
    {
        var getter = new GetObject();
        getter.SetCommandPrompt(prompt);
        getter.GeometryFilter = ObjectType.Brep | ObjectType.Surface;
        getter.Get();
        if (getter.CommandResult() != Result.Success)
        {
            return null;
        }

        return getter.Object(0).Brep();
    }

    private static Curve? PickCurve(RhinoDoc doc, string prompt)
    {
        var getter = new GetObject();
        getter.SetCommandPrompt(prompt);
        getter.GeometryFilter = ObjectType.Curve;
        getter.Get();
        if (getter.CommandResult() != Result.Success)
        {
            return null;
        }

        return getter.Object(0).Curve();
    }
}
