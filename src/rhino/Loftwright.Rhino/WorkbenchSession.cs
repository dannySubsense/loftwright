using Loftwright.Core;
using Loftwright.Core.Contracts;

namespace Loftwright.Rhino;

/// <summary>
/// Shared workbench state for commands and the Eto panel.
/// </summary>
public sealed class WorkbenchSession
{
    public static WorkbenchSession Current { get; } = new();

    public string StorePath { get; set; } =
        Environment.GetEnvironmentVariable("LOFTWRIGHT_STORE") ?? "";

    public string? ActiveRevisionId { get; set; }

    public RevisionManifest? ActiveRevision { get; set; }

    public InspectionResult? LastInspection { get; set; }

    public StagedProposal? PendingProposal { get; set; }

    public string? LastError { get; set; }

    public bool HashVerified { get; set; }

    public PythonBridgeClient CreateBridge()
    {
        var root = Environment.GetEnvironmentVariable("LOFTWRIGHT_ROOT");
        return new PythonBridgeClient(workingDirectory: string.IsNullOrWhiteSpace(root) ? null : root);
    }

    public RevisionStoreReader CreateReader()
    {
        if (string.IsNullOrWhiteSpace(StorePath))
        {
            throw new InvalidOperationException("Set a Loftwright revision store directory first.");
        }

        return new RevisionStoreReader(StorePath);
    }
}
