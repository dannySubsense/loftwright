using Loftwright.Core;
using Loftwright.Rhino.Geometry;
using Rhino;
using Rhino.Commands;
using Rhino.Input.Custom;

namespace Loftwright.Rhino.Commands;

public sealed class LoftwrightRablCommand : Command
{
    public override string EnglishName => "LoftwrightRabl";

    protected override Result RunCommand(RhinoDoc doc, RunMode mode)
    {
        var session = WorkbenchSession.Current;
        try
        {
            var menu = session.CreateBridge().ExportRablMenu();
            var getter = new GetOption();
            getter.SetCommandPrompt("S. S. Rabl fairing operation");
            var indexes = new Dictionary<int, string>();
            foreach (var item in menu)
            {
                indexes[getter.AddOption(Sanitize(item.Label))] = item.ActionId;
            }

            if (getter.Get() != global::Rhino.Input.GetResult.Option)
            {
                return Result.Cancel;
            }

            var option = getter.Option();
            if (option is null || !indexes.TryGetValue(option.Index, out var actionId))
            {
                return Result.Failure;
            }

            var selected = menu.First(item => item.ActionId == actionId);
            if (string.IsNullOrWhiteSpace(session.StorePath) || string.IsNullOrWhiteSpace(session.ActiveRevisionId))
            {
                RhinoApp.WriteLine("Set the store and revision with LoftwrightImportRevision or the workbench panel first.");
                return Result.Failure;
            }

            var inspection = session.CreateBridge().Inspect(session.StorePath, session.ActiveRevisionId);
            session.LastInspection = inspection;
            session.HashVerified = inspection.Sha256Verified;
            RevisionImporter.PlotRablLines(doc, session, selected.Contracted);
            RhinoApp.WriteLine($"S. S. Rabl: {selected.Label}");
            RhinoApp.WriteLine(selected.Description);
            RhinoApp.WriteLine(
                $"Hydrostatics: {inspection.Hydrostatics.DisplacementKg:0.###} kg, Cb {inspection.Hydrostatics.Cb:0.000}, envelope {inspection.Envelope.ClassName} {(inspection.Envelope.AllInBand ? "in band" : "outside band")}");
            RhinoApp.WriteLine(
                $"Fairness: max |k| {inspection.Fairness.MaxAbsCurvature1M:0.000} 1/m, inflections {inspection.Fairness.InflectionCount}");
            return Result.Success;
        }
        catch (Exception ex)
        {
            session.LastError = ex.Message;
            RhinoApp.WriteLine($"Loftwright Rabl command failed: {ex.Message}");
            return Result.Failure;
        }
    }

    private static string Sanitize(string label)
    {
        return label.Replace(" ", "").Replace(".", "").Replace("-", "");
    }
}
