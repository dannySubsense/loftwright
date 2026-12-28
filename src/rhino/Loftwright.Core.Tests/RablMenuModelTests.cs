using System.Diagnostics;
using Loftwright.Core;
using Loftwright.Core.Contracts;

namespace Loftwright.Core.Tests;

public class RablMenuModelTests
{
    [Fact]
    public void Fixture_matches_required_python_action_ids()
    {
        var model = RablMenuModel.LoadFile(FixturePaths.RablMenu);
        Assert.Equal(RablMenuModel.RequiredActionIds, model.Items.Select(item => item.ActionId).ToArray());
        Assert.Contains(model.Items, item => item.Label == "Contracted view 2x" && item.Contracted);
        Assert.Contains(model.Items, item => item.Label == "Batten test");
        Assert.Contains(model.Items, item => item.Label == "Offset table");
    }

    [Fact]
    public void Fixture_matches_live_python_export()
    {
        var start = new ProcessStartInfo
        {
            FileName = FixturePaths.PythonExecutable,
            WorkingDirectory = FixturePaths.RepoRoot,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
        };
        start.ArgumentList.Add("-m");
        start.ArgumentList.Add("loftwright");
        start.ArgumentList.Add("export-rabl-menu");
        using var process = Process.Start(start)!;
        var stdout = process.StandardOutput.ReadToEnd();
        var stderr = process.StandardError.ReadToEnd();
        process.WaitForExit();
        Assert.True(process.ExitCode == 0, stderr);
        var live = RablMenuModel.Load(stdout);
        var fixture = RablMenuModel.LoadFile(FixturePaths.RablMenu);
        Assert.Equal(
            fixture.Items.Select(item => (item.ActionId, item.Label, item.Description, item.RequiresDiagonals, item.Contracted)),
            live.Items.Select(item => (item.ActionId, item.Label, item.Description, item.RequiresDiagonals, item.Contracted)));
    }

    [Fact]
    public void Rejects_reordered_menu()
    {
        var items = RablMenuModel.LoadFile(FixturePaths.RablMenu).Items.Reverse().ToList();
        Assert.Throws<InvalidOperationException>(() => RablMenuModel.Validate(items));
    }
}
