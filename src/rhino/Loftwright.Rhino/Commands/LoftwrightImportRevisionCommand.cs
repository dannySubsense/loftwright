using Loftwright.Rhino.Geometry;
using Rhino;
using Rhino.Commands;
using Rhino.Input;
using Rhino.Input.Custom;

namespace Loftwright.Rhino.Commands;

public sealed class LoftwrightImportRevisionCommand : Command
{
    public override string EnglishName => "LoftwrightImportRevision";

    protected override Result RunCommand(RhinoDoc doc, RunMode mode)
    {
        var session = WorkbenchSession.Current;
        var store = session.StorePath;
        var revision = session.ActiveRevisionId ?? "";

        var getStore = new GetString();
        getStore.SetCommandPrompt("Revision store directory");
        if (!string.IsNullOrWhiteSpace(store))
        {
            getStore.SetDefaultString(store);
        }

        if (getStore.Get() != GetResult.String)
        {
            return Result.Cancel;
        }

        session.StorePath = getStore.StringResult().Trim();

        var getRevision = new GetString();
        getRevision.SetCommandPrompt("Revision id");
        if (!string.IsNullOrWhiteSpace(revision))
        {
            getRevision.SetDefaultString(revision);
        }

        if (getRevision.Get() != GetResult.String)
        {
            return Result.Cancel;
        }

        session.ActiveRevisionId = getRevision.StringResult().Trim();
        try
        {
            RevisionImporter.Import(doc, session, contracted: false);
            RhinoApp.WriteLine($"Imported Loftwright revision {session.ActiveRevisionId}.");
            return Result.Success;
        }
        catch (Exception ex)
        {
            session.LastError = ex.Message;
            session.HashVerified = false;
            RhinoApp.WriteLine($"Loftwright import failed: {ex.Message}");
            return Result.Failure;
        }
    }
}
