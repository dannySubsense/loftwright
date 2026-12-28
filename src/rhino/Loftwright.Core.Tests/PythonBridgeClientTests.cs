using Loftwright.Core;
using Loftwright.Core.Contracts;

namespace Loftwright.Core.Tests;

public class PythonBridgeClientTests
{
    private static PythonBridgeClient Client() =>
        new(FixturePaths.PythonExecutable, TimeSpan.FromSeconds(120), FixturePaths.RepoRoot);

    [Fact]
    public void Export_rabl_menu_round_trips()
    {
        var items = Client().ExportRablMenu();
        Assert.Equal(7, items.Count);
        Assert.Equal("rabl.diagonals_plan", items[0].ActionId);
    }

    [Fact]
    public void Inspect_propose_accept_and_rabl_lines_against_python_store()
    {
        var store = Path.Combine(Path.GetTempPath(), "loftwright-bridge-" + Guid.NewGuid().ToString("N"));
        CopyDirectory(FixturePaths.SampleStore, store);
        try
        {
            var client = Client();
            var inspection = client.Inspect(store, "base");
            Assert.True(inspection.Ok);
            Assert.True(inspection.Sha256Verified);
            Assert.Equal("base", inspection.Revision.RevisionId);
            Assert.True(inspection.Hydrostatics.DisplacementKg > 0);
            Assert.Equal("offshore_cruiser", inspection.Envelope.ClassName);
            Assert.True(inspection.Ratios.DlRatio > 0);

            var proposal = client.Propose(store, "base", "{\"beam_m\": 3.80}", "narrow the midship belly slightly");
            Assert.Equal(3.80, proposal.AfterParameters.BeamM, 6);
            Assert.NotEqual(proposal.BeforeHydrostatics.DisplacementKg, proposal.AfterHydrostatics.DisplacementKg);

            var proposalPath = Path.Combine(store, "proposal.json");
            File.WriteAllText(proposalPath, ContractJson.Serialize(proposal));
            var accepted = client.Accept(store, proposalPath);
            Assert.True(accepted.Ok);
            Assert.Equal("base", accepted.ParentRevisionId);
            Assert.NotEqual("base", accepted.RevisionId);

            var lines = client.RablLines(store, "base");
            Assert.True(lines.Ok);
            Assert.Equal(new[] { "D1", "D2", "D3", "D4" }, lines.DiagonalNames);
            Assert.NotEmpty(lines.Stations);
            Assert.NotEmpty(lines.Waterlines);
            Assert.NotEmpty(lines.Buttocks);
            Assert.NotEmpty(lines.Diagonals);

            var contracted = client.RablLines(store, "base", contracted: true);
            Assert.True(contracted.Contracted);
            Assert.Equal(0.5, contracted.XScale, 6);
        }
        finally
        {
            if (Directory.Exists(store))
            {
                Directory.Delete(store, recursive: true);
            }
        }
    }

    [Fact]
    public void Surfaces_structured_python_errors()
    {
        var client = Client();
        var ex = Assert.Throws<PythonBridgeException>(() => client.Inspect(FixturePaths.SampleStore, "missing"));
        Assert.Contains("missing", ex.Message, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public void Kills_child_when_stdout_exceeds_configured_cap()
    {
        var client = new PythonBridgeClient(
            FixturePaths.PythonExecutable,
            TimeSpan.FromSeconds(30),
            FixturePaths.RepoRoot,
            maxStdoutChars: 64,
            maxStderrChars: 64);
        var ex = Assert.Throws<PythonBridgeException>(
            () => client.RunPython(new[] { "-c", "print('x' * 4096)" }));
        Assert.Contains("stdout exceeded", ex.Message, StringComparison.OrdinalIgnoreCase);
        Assert.True(ex.Stdout.Length <= 64);
    }

    [Fact]
    public void Kills_child_when_newline_free_stdout_exceeds_cap()
    {
        var client = new PythonBridgeClient(
            FixturePaths.PythonExecutable,
            TimeSpan.FromSeconds(15),
            FixturePaths.RepoRoot,
            maxStdoutChars: 1024,
            maxStderrChars: 1024);
        var started = DateTime.UtcNow;
        var ex = Assert.Throws<PythonBridgeException>(
            () => client.RunPython(new[]
            {
                "-c",
                "import sys,time; sys.stdout.write('A' * 10485760); sys.stdout.flush(); time.sleep(30)",
            }));
        var elapsed = DateTime.UtcNow - started;
        Assert.Contains("stdout exceeded", ex.Message, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("1024", ex.Message);
        Assert.True(ex.Stdout.Length <= 1024);
        Assert.DoesNotContain("\n", ex.Stdout);
        Assert.True(elapsed < TimeSpan.FromSeconds(10), $"cap kill took {elapsed.TotalSeconds:0.00}s");
    }

    [Fact]
    public void Kills_child_when_newline_free_stderr_exceeds_cap()
    {
        var client = new PythonBridgeClient(
            FixturePaths.PythonExecutable,
            TimeSpan.FromSeconds(15),
            FixturePaths.RepoRoot,
            maxStdoutChars: 1024,
            maxStderrChars: 1024);
        var started = DateTime.UtcNow;
        var ex = Assert.Throws<PythonBridgeException>(
            () => client.RunPython(new[]
            {
                "-c",
                "import sys,time; sys.stderr.write('E' * 10485760); sys.stderr.flush(); time.sleep(30)",
            }));
        var elapsed = DateTime.UtcNow - started;
        Assert.Contains("stderr exceeded", ex.Message, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("1024", ex.Message);
        Assert.True(ex.Stderr.Length <= 1024);
        Assert.DoesNotContain("\n", ex.Stderr);
        Assert.True(elapsed < TimeSpan.FromSeconds(10), $"cap kill took {elapsed.TotalSeconds:0.00}s");
    }

    [Fact]
    public void Timeout_cleanup_returns_bounded_output_without_racing()
    {
        var client = new PythonBridgeClient(
            FixturePaths.PythonExecutable,
            TimeSpan.FromMilliseconds(400),
            FixturePaths.RepoRoot,
            maxStdoutChars: 128,
            maxStderrChars: 128);
        var ex = Assert.Throws<PythonBridgeException>(
            () => client.RunPython(new[] { "-c", "import sys,time; sys.stdout.write('partial\\n'); sys.stdout.flush(); time.sleep(30)" }));
        Assert.Contains("timed out", ex.Message, StringComparison.OrdinalIgnoreCase);
        Assert.True(ex.Stdout.Length <= 128);
        Assert.True(ex.Stderr.Length <= 128);
    }

    [Fact]
    public void Preserves_caller_supplied_pythonpath()
    {
        const string marker = "/tmp/custom-marker-path";
        var client = new PythonBridgeClient(
            FixturePaths.PythonExecutable,
            TimeSpan.FromSeconds(30),
            FixturePaths.RepoRoot,
            new Dictionary<string, string> { ["PYTHONPATH"] = marker });
        var result = client.RunPython(new[] { "-c", "import os; print(os.environ.get('PYTHONPATH',''))" });
        Assert.Equal(0, result.ExitCode);
        var src = Path.Combine(FixturePaths.RepoRoot, "src");
        Assert.Contains(src, result.Stdout);
        Assert.Contains(marker, result.Stdout);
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
}
