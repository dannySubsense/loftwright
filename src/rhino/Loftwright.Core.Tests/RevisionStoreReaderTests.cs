using System.Text.Json;
using System.Text.Json.Nodes;
using Loftwright.Core;
using Loftwright.Core.Contracts;

namespace Loftwright.Core.Tests;

public class RevisionStoreReaderTests
{
    [Fact]
    public void Loads_python_generated_revision_and_verifies_hash()
    {
        var reader = new RevisionStoreReader(FixturePaths.SampleStore);
        Assert.Contains("base", reader.ListRevisions());
        var manifest = reader.Load("base");
        Assert.Equal("loftwright.revision.v1", manifest.SchemaVersion);
        Assert.Equal("base", manifest.RevisionId);
        Assert.Equal(11.9, manifest.Hull.Parameters.LoaM, 6);
        Assert.NotNull(manifest.Hydrostatics);
        Assert.True(manifest.Hydrostatics!.DisplacementKg > 0);
        Assert.Equal(64, manifest.ContentSha256.Length);
        var artifact = Assert.Single(manifest.Artifacts, item => item.Kind == "exact_nurbs_3dm");
        Assert.True(File.Exists(reader.ResolveArtifactPath(manifest, artifact.RelativePath)));
        Assert.True(File.Exists(reader.VerifyArtifactFile(manifest, artifact)));
    }

    [Fact]
    public void VerifyArtifactFile_rejects_tampered_3dm_bytes()
    {
        var store = CopySampleStore();
        try
        {
            var reader = new RevisionStoreReader(store);
            var manifest = reader.Load("base");
            var artifact = Assert.Single(manifest.Artifacts, item => item.Kind == "exact_nurbs_3dm");
            var path = reader.ResolveArtifactPath(manifest, artifact.RelativePath);
            File.WriteAllText(path, "CORRUPTED_3DM_BYTES");
            var ex = Assert.Throws<RevisionStoreException>(() => reader.VerifyArtifactFile(manifest, artifact));
            Assert.Contains("sha256 mismatch", ex.Message, StringComparison.OrdinalIgnoreCase);
        }
        finally
        {
            Directory.Delete(store, recursive: true);
        }
    }

    [Fact]
    public void List_and_load_reject_symlinked_revision_directory()
    {
        var store = Path.Combine(Path.GetTempPath(), "lw-store-" + Guid.NewGuid().ToString("N"));
        var outside = Path.Combine(Path.GetTempPath(), "lw-outside-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(store);
        CopyDirectory(Path.Combine(FixturePaths.SampleStore, "base"), outside);
        Directory.CreateSymbolicLink(Path.Combine(store, "sym_dir"), outside);
        try
        {
            var reader = new RevisionStoreReader(store);
            Assert.DoesNotContain("sym_dir", reader.ListRevisions());
            Assert.Throws<RevisionStoreException>(() => reader.Load("sym_dir"));
        }
        finally
        {
            Directory.Delete(store, recursive: true);
            Directory.Delete(outside, recursive: true);
        }
    }

    [Fact]
    public void Load_rejects_symlinked_revision_json()
    {
        var store = CopySampleStore();
        var outside = Path.Combine(Path.GetTempPath(), "lw-json-" + Guid.NewGuid().ToString("N") + ".json");
        try
        {
            var revisionJson = Path.Combine(store, "base", "revision.json");
            File.Copy(revisionJson, outside);
            File.Delete(revisionJson);
            File.CreateSymbolicLink(revisionJson, outside);
            var reader = new RevisionStoreReader(store);
            Assert.DoesNotContain("base", reader.ListRevisions());
            Assert.Throws<RevisionStoreException>(() => reader.Load("base"));
        }
        finally
        {
            Directory.Delete(store, recursive: true);
            if (File.Exists(outside))
            {
                File.Delete(outside);
            }
        }
    }

    [Fact]
    public void ResolveArtifactPath_rejects_symlinked_parent_and_file()
    {
        var store = CopySampleStore();
        var outsideDir = Path.Combine(Path.GetTempPath(), "lw-geom-" + Guid.NewGuid().ToString("N"));
        var outsideFile = Path.Combine(Path.GetTempPath(), "lw-art-" + Guid.NewGuid().ToString("N") + ".3dm");
        Directory.CreateDirectory(outsideDir);
        File.WriteAllText(Path.Combine(outsideDir, "hull.3dm"), "outside");
        File.WriteAllText(outsideFile, "outside-file");
        try
        {
            var reader = new RevisionStoreReader(store);
            var manifest = reader.Load("base");
            var geometry = Path.Combine(store, "base", "geometry");
            var artifact = Path.Combine(geometry, "hull.3dm");

            File.Delete(artifact);
            File.CreateSymbolicLink(artifact, outsideFile);
            Assert.Throws<RevisionStoreException>(() => reader.ResolveArtifactPath(manifest, "geometry/hull.3dm"));

            File.Delete(artifact);
            Directory.Delete(geometry);
            Directory.CreateSymbolicLink(geometry, outsideDir);
            Assert.Throws<RevisionStoreException>(() => reader.ResolveArtifactPath(manifest, "geometry/hull.3dm"));
        }
        finally
        {
            Directory.Delete(store, recursive: true);
            Directory.Delete(outsideDir, recursive: true);
            if (File.Exists(outsideFile))
            {
                File.Delete(outsideFile);
            }
        }
    }

    [Theory]
    [InlineData(".")]
    [InlineData("./")]
    [InlineData("geometry/.")]
    [InlineData("geometry/")]
    public void ResolveArtifactPath_rejects_dot_and_directory_paths(string relativePath)
    {
        var reader = new RevisionStoreReader(FixturePaths.SampleStore);
        var manifest = reader.Load("base");
        Assert.Throws<RevisionStoreException>(() => reader.ResolveArtifactPath(manifest, relativePath));
    }

    private static string CopySampleStore()
    {
        var store = Path.Combine(Path.GetTempPath(), "lw-store-" + Guid.NewGuid().ToString("N"));
        CopyDirectory(FixturePaths.SampleStore, store);
        return store;
    }

    private static void CopyDirectory(string source, string destination)
    {
        Directory.CreateDirectory(destination);
        foreach (var directory in Directory.GetDirectories(source, "*", SearchOption.AllDirectories))
        {
            Directory.CreateDirectory(Path.Combine(destination, Path.GetRelativePath(source, directory)));
        }

        foreach (var file in Directory.GetFiles(source, "*", SearchOption.AllDirectories))
        {
            var target = Path.Combine(destination, Path.GetRelativePath(source, file));
            Directory.CreateDirectory(Path.GetDirectoryName(target)!);
            File.Copy(file, target, overwrite: true);
        }
    }

    [Fact]
    public void Rejects_tampered_content_sha256()
    {
        var source = Path.Combine(FixturePaths.SampleStore, "base", "revision.json");
        var node = JsonNode.Parse(File.ReadAllText(source))!.AsObject();
        node["name"] = "tampered";
        var reader = new RevisionStoreReader(FixturePaths.SampleStore);
        var ex = Assert.Throws<RevisionStoreException>(() => reader.ParseAndVerify(node.ToJsonString(), "base"));
        Assert.Contains("content_sha256", ex.Message, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public void Rejects_missing_required_fields()
    {
        var reader = new RevisionStoreReader(FixturePaths.SampleStore);
        var ex = Assert.Throws<RevisionStoreException>(() => reader.ParseAndVerify("{\"revision_id\":\"base\"}"));
        Assert.Contains("schema_version", ex.Message);
    }

    [Fact]
    public void Round_trips_revision_manifest_dto()
    {
        var reader = new RevisionStoreReader(FixturePaths.SampleStore);
        var manifest = reader.Load("base");
        var json = ContractJson.Serialize(manifest);
        var restored = ContractJson.Deserialize<RevisionManifest>(json);
        Assert.Equal(manifest.RevisionId, restored.RevisionId);
        Assert.Equal(manifest.ContentSha256, restored.ContentSha256);
        Assert.Equal(manifest.Hull.Parameters.BeamM, restored.Hull.Parameters.BeamM);
        Assert.Equal(manifest.Hydrostatics!.Cb, restored.Hydrostatics!.Cb);
        Assert.Equal(manifest.Fairness!.InflectionCount, restored.Fairness!.InflectionCount);
    }
}
