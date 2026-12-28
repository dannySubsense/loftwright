using System.Text.Json;
using Loftwright.Core.Json;

namespace Loftwright.Core.Tests;

public class CanonicalJsonTests
{
    [Fact]
    public void Matches_python_canonical_json_for_sample_revision_payload()
    {
        var path = Path.Combine(FixturePaths.SampleStore, "base", "revision.json");
        var json = File.ReadAllText(path);
        using var document = JsonDocument.Parse(json);
        var recorded = document.RootElement.GetProperty("content_sha256").GetString();
        var computed = CanonicalJson.Sha256HexWithoutField(document.RootElement, "content_sha256");
        Assert.Equal(recorded, computed);
    }

    [Fact]
    public void Preserves_integer_and_float_tokens_from_revision_json()
    {
        using var document = JsonDocument.Parse("{\"inflection_count\":22,\"cb\":0.3517277446283966}");
        Assert.Equal("{\"cb\":0.3517277446283966,\"inflection_count\":22}", CanonicalJson.Serialize(document.RootElement));
    }

    [Fact]
    public void Normalizes_signed_zero_tokens()
    {
        using var document = JsonDocument.Parse("{\"a\":-0.0,\"b\":-0,\"c\":0.0}");
        Assert.Equal("{\"a\":0.0,\"b\":0,\"c\":0.0}", CanonicalJson.Serialize(document.RootElement));
    }
}
