using System.Text.Json;
using System.Text.RegularExpressions;
using Loftwright.Core.Contracts;
using Loftwright.Core.Json;

namespace Loftwright.Core;

public sealed class RevisionStoreException : Exception
{
    public RevisionStoreException(string message) : base(message)
    {
    }
}

/// <summary>
/// Reads <c>revision.json</c> from a Loftwright store and verifies the
/// canonical <c>content_sha256</c> plus required ADR-001 fields.
/// </summary>
public sealed class RevisionStoreReader
{
    public const string SchemaVersion = "loftwright.revision.v1";
    private static readonly Regex Sha256Pattern = new("^[0-9a-f]{64}$", RegexOptions.CultureInvariant);
    private static readonly Regex IdPattern = new("^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$", RegexOptions.CultureInvariant);

    public RevisionStoreReader(string storeRoot)
    {
        if (string.IsNullOrWhiteSpace(storeRoot))
        {
            throw new ArgumentException("store root is required.", nameof(storeRoot));
        }

        StoreRoot = Path.GetFullPath(storeRoot);
    }

    public string StoreRoot { get; }

    public IReadOnlyList<string> ListRevisions()
    {
        if (!Directory.Exists(StoreRoot))
        {
            return Array.Empty<string>();
        }

        var found = new List<string>();
        foreach (var directory in Directory.EnumerateDirectories(StoreRoot))
        {
            var name = Path.GetFileName(directory);
            if (!IdPattern.IsMatch(name) || name.StartsWith(".", StringComparison.Ordinal))
            {
                continue;
            }

            var revisionFile = Path.Combine(directory, "revision.json");
            if (File.Exists(revisionFile))
            {
                found.Add(name);
            }
        }

        found.Sort(StringComparer.Ordinal);
        return found;
    }

    public RevisionManifest Load(string revisionId)
    {
        ValidateRevisionId(revisionId);
        var revisionDir = Path.GetFullPath(Path.Combine(StoreRoot, revisionId));
        if (!IsContained(StoreRoot, revisionDir))
        {
            throw new RevisionStoreException("revision directory resolves outside the store root.");
        }

        var path = Path.Combine(revisionDir, "revision.json");
        if (!File.Exists(path))
        {
            throw new RevisionStoreException($"revision_id {revisionId} was not found.");
        }

        var json = File.ReadAllText(path);
        return ParseAndVerify(json, revisionId);
    }

    public RevisionManifest ParseAndVerify(string json, string? expectedRevisionId = null)
    {
        JsonDocument document;
        try
        {
            document = JsonDocument.Parse(json);
        }
        catch (JsonException ex)
        {
            throw new RevisionStoreException($"revision is not valid JSON: {ex.Message}");
        }

        using (document)
        {
            var root = document.RootElement;
            if (root.ValueKind != JsonValueKind.Object)
            {
                throw new RevisionStoreException("revision.json must contain a JSON object.");
            }

            RequireString(root, "schema_version");
            RequireString(root, "revision_id");
            RequireString(root, "name");
            RequireString(root, "created_at_utc");
            RequireString(root, "author");
            RequireString(root, "message");
            RequireString(root, "content_sha256");
            if (!root.TryGetProperty("hull", out var hull) || hull.ValueKind != JsonValueKind.Object)
            {
                throw new RevisionStoreException("revision is missing required field hull.");
            }

            if (!root.TryGetProperty("artifacts", out var artifacts) || artifacts.ValueKind != JsonValueKind.Array)
            {
                throw new RevisionStoreException("revision is missing required field artifacts.");
            }

            var schema = root.GetProperty("schema_version").GetString();
            if (!string.Equals(schema, SchemaVersion, StringComparison.Ordinal))
            {
                throw new RevisionStoreException($"unsupported schema_version {schema}; expected {SchemaVersion}.");
            }

            var revisionId = root.GetProperty("revision_id").GetString() ?? "";
            ValidateRevisionId(revisionId);
            if (expectedRevisionId is not null && !string.Equals(revisionId, expectedRevisionId, StringComparison.Ordinal))
            {
                throw new RevisionStoreException(
                    $"stored revision_id {revisionId} does not match directory {expectedRevisionId}.");
            }

            var recorded = root.GetProperty("content_sha256").GetString() ?? "";
            if (!Sha256Pattern.IsMatch(recorded))
            {
                throw new RevisionStoreException("content_sha256 must be a lowercase 64-character hex digest.");
            }

            var expected = CanonicalJson.Sha256HexWithoutField(root, "content_sha256");
            if (!string.Equals(recorded, expected, StringComparison.Ordinal))
            {
                throw new RevisionStoreException(
                    $"content_sha256 mismatch for {revisionId}: expected {expected}, got {recorded}.");
            }

            RevisionManifest manifest;
            try
            {
                manifest = ContractJson.Deserialize<RevisionManifest>(root.GetRawText());
            }
            catch (JsonException ex)
            {
                throw new RevisionStoreException($"revision failed validation: {ex.Message}");
            }

            ValidateManifest(manifest);
            return manifest;
        }
    }

    public string ResolveArtifactPath(RevisionManifest manifest, string relativePath)
    {
        if (string.IsNullOrWhiteSpace(relativePath) || relativePath.Contains("..", StringComparison.Ordinal))
        {
            throw new RevisionStoreException("artifact path is not a safe relative path.");
        }

        var revisionDir = Path.GetFullPath(Path.Combine(StoreRoot, manifest.RevisionId));
        var full = Path.GetFullPath(Path.Combine(revisionDir, relativePath.Replace('/', Path.DirectorySeparatorChar)));
        if (!IsContained(revisionDir, full))
        {
            throw new RevisionStoreException("artifact path resolves outside the revision directory.");
        }

        return full;
    }

    private static void ValidateManifest(RevisionManifest manifest)
    {
        if (manifest.Hull.Parameters is null)
        {
            throw new RevisionStoreException("hull.parameters is required.");
        }

        if (manifest.Hull.Parameters.LoaM <= 0 || manifest.Hull.Parameters.BeamM <= 0)
        {
            throw new RevisionStoreException("hull parameters must include positive loa_m and beam_m.");
        }

        foreach (var artifact in manifest.Artifacts)
        {
            if (string.IsNullOrWhiteSpace(artifact.ArtifactId) || string.IsNullOrWhiteSpace(artifact.RelativePath))
            {
                throw new RevisionStoreException("each artifact requires artifact_id and relative_path.");
            }

            if (!Sha256Pattern.IsMatch(artifact.Sha256))
            {
                throw new RevisionStoreException($"artifact {artifact.ArtifactId} has an invalid sha256.");
            }
        }
    }

    private static void RequireString(JsonElement root, string name)
    {
        if (!root.TryGetProperty(name, out var value) || value.ValueKind != JsonValueKind.String || string.IsNullOrWhiteSpace(value.GetString()))
        {
            throw new RevisionStoreException($"revision is missing required field {name}.");
        }
    }

    private static void ValidateRevisionId(string revisionId)
    {
        if (string.IsNullOrWhiteSpace(revisionId) || !IdPattern.IsMatch(revisionId) || revisionId.StartsWith(".", StringComparison.Ordinal))
        {
            throw new RevisionStoreException($"revision_id is unsafe: {revisionId}.");
        }
    }

    private static bool IsContained(string root, string path)
    {
        var normalizedRoot = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        var normalizedPath = Path.GetFullPath(path);
        return normalizedPath.StartsWith(normalizedRoot, StringComparison.Ordinal) ||
               string.Equals(Path.GetFullPath(root), normalizedPath, StringComparison.Ordinal);
    }
}
