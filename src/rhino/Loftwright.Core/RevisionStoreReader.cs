using System.Security.Cryptography;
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
        RejectReparsePoint(StoreRoot, "store root");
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

            try
            {
                RejectReparsePoint(directory, "revision directory");
                WalkAndReject(StoreRoot, directory);
                var revisionFile = Path.Combine(directory, "revision.json");
                if (!File.Exists(revisionFile))
                {
                    continue;
                }

                RejectReparsePoint(revisionFile, "revision.json");
                WalkAndReject(StoreRoot, revisionFile);
                if (!IsStrictlyContained(StoreRoot, directory) || !IsStrictlyContained(directory, revisionFile))
                {
                    continue;
                }
            }
            catch (RevisionStoreException)
            {
                continue;
            }
            catch (IOException)
            {
                continue;
            }

            found.Add(name);
        }

        found.Sort(StringComparer.Ordinal);
        return found;
    }

    public RevisionManifest Load(string revisionId)
    {
        ValidateRevisionId(revisionId);
        var revisionDir = Path.Combine(StoreRoot, revisionId);
        RejectReparsePoint(revisionDir, "revision directory");
        WalkAndReject(StoreRoot, revisionDir);
        if (!Directory.Exists(revisionDir) || !IsStrictlyContained(StoreRoot, revisionDir))
        {
            throw new RevisionStoreException($"revision_id {revisionId} was not found.");
        }

        var path = Path.Combine(revisionDir, "revision.json");
        RejectReparsePoint(path, "revision.json");
        WalkAndReject(StoreRoot, path);
        if (!File.Exists(path) || !IsRegularFile(path) || !IsStrictlyContained(revisionDir, path))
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
        ValidateRevisionId(manifest.RevisionId);
        if (!IsSafeArtifactRelativePath(relativePath))
        {
            throw new RevisionStoreException("artifact path is not a safe relative file path.");
        }

        var revisionDir = Path.Combine(StoreRoot, manifest.RevisionId);
        RejectReparsePoint(revisionDir, "revision directory");
        WalkAndReject(StoreRoot, revisionDir);
        if (!Directory.Exists(revisionDir) || !IsStrictlyContained(StoreRoot, revisionDir))
        {
            throw new RevisionStoreException($"revision_id {manifest.RevisionId} was not found.");
        }

        var combined = revisionDir;
        foreach (var part in relativePath.Split('/'))
        {
            combined = Path.Combine(combined, part);
            RejectReparsePoint(combined, "artifact path");
        }

        WalkAndReject(revisionDir, combined);
        var full = Path.GetFullPath(combined);
        if (!IsStrictlyContained(revisionDir, full))
        {
            throw new RevisionStoreException("artifact path resolves outside the revision directory.");
        }

        if (!IsRegularFile(full))
        {
            throw new RevisionStoreException("artifact path must be a regular file inside the revision directory.");
        }

        return full;
    }

    public string VerifyArtifactFile(RevisionManifest manifest, GeometryArtifact artifact)
    {
        if (artifact is null)
        {
            throw new ArgumentNullException(nameof(artifact));
        }

        if (!Sha256Pattern.IsMatch(artifact.Sha256))
        {
            throw new RevisionStoreException($"artifact {artifact.ArtifactId} has an invalid sha256.");
        }

        var path = ResolveArtifactPath(manifest, artifact.RelativePath);
        string digest;
        using (var stream = File.OpenRead(path))
        {
            digest = Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant();
        }

        if (!string.Equals(digest, artifact.Sha256, StringComparison.OrdinalIgnoreCase))
        {
            throw new RevisionStoreException(
                $"artifact {artifact.ArtifactId} sha256 mismatch: expected {artifact.Sha256}, got {digest}.");
        }

        return path;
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

    private static bool IsSafeArtifactRelativePath(string relativePath)
    {
        if (string.IsNullOrWhiteSpace(relativePath))
        {
            return false;
        }

        if (relativePath.StartsWith("/", StringComparison.Ordinal) ||
            relativePath.StartsWith("\\", StringComparison.Ordinal) ||
            relativePath.EndsWith("/", StringComparison.Ordinal) ||
            relativePath.EndsWith("\\", StringComparison.Ordinal) ||
            relativePath.Contains('\\', StringComparison.Ordinal) ||
            relativePath.Contains("..", StringComparison.Ordinal))
        {
            return false;
        }

        var parts = relativePath.Split('/');
        return parts.Length > 0 && parts.All(part => part.Length > 0 && part != "." && part != "..");
    }

    private static bool IsStrictlyContained(string root, string path)
    {
        var normalizedRoot = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar)
            + Path.DirectorySeparatorChar;
        var normalizedPath = Path.GetFullPath(path);
        return normalizedPath.StartsWith(normalizedRoot, StringComparison.Ordinal);
    }

    private static bool IsRegularFile(string path)
    {
        if (!File.Exists(path) || Directory.Exists(path))
        {
            return false;
        }

        try
        {
            RejectReparsePoint(path, "artifact path");
            return true;
        }
        catch (RevisionStoreException)
        {
            return false;
        }
    }

    private static void WalkAndReject(string root, string target)
    {
        var rootFull = Path.GetFullPath(root);
        var targetFull = Path.GetFullPath(target);
        if (!string.Equals(rootFull, targetFull, StringComparison.Ordinal) && !IsStrictlyContained(rootFull, targetFull))
        {
            throw new RevisionStoreException("path resolves outside the allowed root.");
        }

        RejectReparsePoint(rootFull, "path root");
        if (string.Equals(rootFull, targetFull, StringComparison.Ordinal))
        {
            return;
        }

        var relative = Path.GetRelativePath(rootFull, targetFull);
        var current = rootFull;
        foreach (var part in relative.Split(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar))
        {
            if (string.IsNullOrEmpty(part) || part == ".")
            {
                continue;
            }

            if (part == "..")
            {
                throw new RevisionStoreException("path resolves outside the allowed root.");
            }

            current = Path.Combine(current, part);
            RejectReparsePoint(current, "path component");
        }
    }

    private static void RejectReparsePoint(string path, string label)
    {
        if (!File.Exists(path) && !Directory.Exists(path))
        {
            return;
        }

        FileAttributes attributes;
        try
        {
            attributes = File.GetAttributes(path);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            throw new RevisionStoreException($"{label} could not be inspected: {path}.");
        }

        if ((attributes & FileAttributes.ReparsePoint) != 0)
        {
            throw new RevisionStoreException($"{label} must not be a symlink or reparse point: {path}.");
        }

        FileSystemInfo info = (attributes & FileAttributes.Directory) != 0
            ? new DirectoryInfo(path)
            : new FileInfo(path);
        if (info.LinkTarget is not null)
        {
            throw new RevisionStoreException($"{label} must not be a symlink or reparse point: {path}.");
        }
    }
}
