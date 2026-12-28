using System.Runtime.InteropServices;
using Loftwright.Rhino.UI;
using Rhino.PlugIns;
using Rhino.UI;

[assembly: Guid("a528e4d3-a28e-5f2d-8874-608b115f4785")]
[assembly: PlugInDescription(DescriptionType.Organization, "Loftwright")]
[assembly: PlugInDescription(DescriptionType.Email, "danny@loftwright.invalid")]
[assembly: PlugInDescription(DescriptionType.WebSite, "https://github.com/dannySubsense/loftwright")]
[assembly: PlugInDescription(DescriptionType.Address, "Independent ship hull development software")]
[assembly: PlugInDescription(DescriptionType.Country, "US")]

namespace Loftwright.Rhino;

/// <summary>
/// Rhino 8 plug-in entry point. Registers the dockable Eto workbench panel.
/// </summary>
[Guid("a528e4d3-a28e-5f2d-8874-608b115f4785")]
public sealed class LoftwrightPlugin : PlugIn
{
    public LoftwrightPlugin()
    {
        Instance = this;
    }

    public static LoftwrightPlugin? Instance { get; private set; }

    public override PlugInLoadTime LoadTime => PlugInLoadTime.AtStartup;

    protected override LoadReturnCode OnLoad(ref string errorMessage)
    {
        try
        {
            Panels.RegisterPanel(this, typeof(LoftwrightPanel), "Loftwright", (System.Drawing.Icon?)null);
            return LoadReturnCode.Success;
        }
        catch (Exception ex)
        {
            errorMessage = ex.Message;
            return LoadReturnCode.ErrorShowDialog;
        }
    }
}
