using Loftwright.Rhino.UI;
using Rhino;
using Rhino.Commands;
using Rhino.UI;

namespace Loftwright.Rhino.Commands;

public sealed class LoftwrightWorkbenchCommand : Command
{
    public override string EnglishName => "LoftwrightWorkbench";

    protected override Result RunCommand(RhinoDoc doc, RunMode mode)
    {
        var panelId = LoftwrightPanel.PanelId;
        if (Panels.IsPanelVisible(panelId))
        {
            Panels.ClosePanel(panelId);
        }
        else
        {
            Panels.OpenPanel(panelId);
        }

        return Result.Success;
    }
}
