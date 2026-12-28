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
