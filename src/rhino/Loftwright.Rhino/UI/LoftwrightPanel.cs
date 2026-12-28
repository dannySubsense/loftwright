using System.Runtime.InteropServices;
using Eto.Drawing;
using Eto.Forms;
using Loftwright.Core;
using Loftwright.Core.Contracts;
using Loftwright.Rhino.Geometry;
using Rhino;
using Rhino.UI;

namespace Loftwright.Rhino.UI;

/// <summary>
/// Dockable Loftwright workbench: revision picker, live analysis, nostalgic
/// S. S. Rabl menu, and staged AI edit review.
/// </summary>
[Guid("2fe77d47-7d4e-5402-a187-a8cbbdd4a1b8")]
public sealed class LoftwrightPanel : Panel, IPanel
{
    public static Guid PanelId => typeof(LoftwrightPanel).GUID;

    private readonly uint _documentSerialNumber;
    private readonly TextBox _storeBox;
    private readonly DropDown _revisionDrop;
    private readonly Label _hashLabel;
    private readonly TextArea _analysisArea;
    private readonly StackLayout _rablMenu;
    private readonly TextBox _overridesBox;
    private readonly TextBox _reasonBox;
    private readonly TextArea _proposalArea;
    private readonly Label _statusLabel;
    private RablMenuModel? _menu;

    public LoftwrightPanel(uint documentSerialNumber)
    {
        _documentSerialNumber = documentSerialNumber;
        Title = "Loftwright";

        _storeBox = new TextBox { PlaceholderText = "Revision store directory" };
        _revisionDrop = new DropDown();
        _hashLabel = new Label { Text = "SHA-256: not verified", Wrap = WrapMode.Word };
        _analysisArea = new TextArea { ReadOnly = true, Height = 160 };
        _rablMenu = new StackLayout { Spacing = 4, HorizontalContentAlignment = HorizontalAlignment.Stretch };
        _overridesBox = new TextBox { PlaceholderText = "{\"beam_m\": 3.80}" };
        _reasonBox = new TextBox { PlaceholderText = "Rationale for the staged edit" };
        _proposalArea = new TextArea { ReadOnly = true, Height = 140 };
        _statusLabel = new Label { Text = "Ready.", Wrap = WrapMode.Word };

        var refresh = new Button { Text = "Refresh store" };
        refresh.Click += (_, _) => RefreshStore();
        var inspect = new Button { Text = "Inspect revision" };
        inspect.Click += (_, _) => InspectActive();
        var import = new Button { Text = "Import revision" };
        import.Click += (_, _) => ImportActive();
        var propose = new Button { Text = "Propose staged edit" };
        propose.Click += (_, _) => ProposeEdit();
        var accept = new Button { Text = "Accept" };
        accept.Click += (_, _) => AcceptEdit();
        var reject = new Button { Text = "Reject" };
        reject.Click += (_, _) => RejectEdit();

        var layout = new DynamicLayout { DefaultSpacing = new Size(6, 6), Padding = new Padding(10) };
        layout.AddRow(new Label { Text = "Loftwright workbench", Font = new Font(SystemFont.Bold, 12) });
        layout.AddRow(new Label { Text = "Store" });
        layout.AddRow(_storeBox);
        layout.AddRow(refresh);
        layout.AddRow(new Label { Text = "Active revision" });
        layout.AddRow(_revisionDrop);
        layout.AddRow(_hashLabel);
        layout.AddRow(inspect, import);
        layout.AddRow(new Label { Text = "Hydrostatics, yacht ratios, hull-class envelope" });
        layout.AddRow(_analysisArea);
        layout.AddRow(new Label { Text = "S. S. Rabl fairing menu", Font = new Font(SystemFont.Bold, 11) });
        layout.AddRow(_rablMenu);
        layout.AddRow(new Label { Text = "Staged AI edit review", Font = new Font(SystemFont.Bold, 11) });
        layout.AddRow(_overridesBox);
        layout.AddRow(_reasonBox);
        layout.AddRow(propose);
        layout.AddRow(_proposalArea);
        layout.AddRow(accept, reject);
        layout.AddRow(_statusLabel);
        layout.Add(null);
        Content = new Scrollable { Content = layout, Border = BorderType.None };

        var session = WorkbenchSession.Current;
        if (!string.IsNullOrWhiteSpace(session.StorePath))
        {
            _storeBox.Text = session.StorePath;
        }

        LoadMenu();
        _revisionDrop.SelectedIndexChanged += (_, _) =>
        {
            if (_revisionDrop.SelectedValue is string id)
            {
                WorkbenchSession.Current.ActiveRevisionId = id;
            }
        };
    }

    public string Title { get; }

    public void PanelShown(uint documentSerialNumber, ShowPanelReason reason)
    {
        if (!string.IsNullOrWhiteSpace(_storeBox.Text))
        {
            RefreshStore();
        }
    }

    public void PanelHidden(uint documentSerialNumber, ShowPanelReason reason)
    {
    }

    public void PanelClosing(uint documentSerialNumber, bool onCloseDocument)
    {
    }

    private void LoadMenu()
    {
        _rablMenu.Items.Clear();
        try
        {
            var items = WorkbenchSession.Current.CreateBridge().ExportRablMenu();
            _menu = new RablMenuModel(items);
            RablMenuModel.Validate(items);
        }
        catch (Exception)
        {
            var fixture = FindMenuFixture();
            if (fixture is not null)
            {
                _menu = RablMenuModel.LoadFile(fixture);
            }
        }

        if (_menu is null)
        {
            _rablMenu.Items.Add(new Label { Text = "S. S. Rabl menu unavailable until the Python bridge is configured." });
            return;
        }

        foreach (var item in _menu.Items)
        {
            var button = new Button { Text = item.Label, ToolTip = item.Description };
            var captured = item;
            button.Click += (_, _) => RunRablAction(captured);
            _rablMenu.Items.Add(button);
        }
    }

    private void RefreshStore()
    {
        try
        {
            var session = WorkbenchSession.Current;
            session.StorePath = (_storeBox.Text ?? "").Trim();
            var reader = session.CreateReader();
            var ids = reader.ListRevisions();
            _revisionDrop.DataStore = ids;
            if (ids.Count > 0)
            {
                var selected = session.ActiveRevisionId;
                _revisionDrop.SelectedValue = selected is not null && ids.Contains(selected) ? selected : ids[0];
                session.ActiveRevisionId = _revisionDrop.SelectedValue as string;
                VerifySelected();
            }
            else
            {
                _hashLabel.Text = "SHA-256: store is empty";
            }

            SetStatus($"Loaded {ids.Count} revision(s).");
        }
        catch (Exception ex)
        {
            Fail(ex);
        }
    }

    private void VerifySelected()
    {
        var session = WorkbenchSession.Current;
        if (string.IsNullOrWhiteSpace(session.ActiveRevisionId))
        {
            _hashLabel.Text = "SHA-256: no revision selected";
            session.HashVerified = false;
            return;
        }

        try
        {
            var manifest = session.CreateReader().Load(session.ActiveRevisionId);
            session.ActiveRevision = manifest;
            session.HashVerified = true;
            _hashLabel.Text = $"SHA-256 verified: {manifest.ContentSha256}";
        }
        catch (Exception ex)
        {
            session.HashVerified = false;
            _hashLabel.Text = $"SHA-256 verification failed: {ex.Message}";
        }
    }

    private void InspectActive()
    {
        try
        {
            var session = RequireSelection();
            VerifySelected();
            if (!session.HashVerified)
            {
                throw new InvalidOperationException("revision failed SHA-256 verification.");
            }

            var inspection = session.CreateBridge().Inspect(session.StorePath, session.ActiveRevisionId!);
            session.LastInspection = inspection;
            _analysisArea.Text = FormatInspection(inspection);
            SetStatus($"Inspected {inspection.Revision.RevisionId}.");
        }
        catch (Exception ex)
        {
            Fail(ex);
        }
    }

    private void ImportActive()
    {
        try
        {
            var session = RequireSelection();
            var doc = RhinoDoc.FromRuntimeSerialNumber(_documentSerialNumber) ?? RhinoDoc.ActiveDoc
                ?? throw new InvalidOperationException("no active Rhino document.");
            RevisionImporter.Import(doc, session, contracted: false);
            InspectActive();
            SetStatus($"Imported {session.ActiveRevisionId} onto Loftwright layers.");
        }
        catch (Exception ex)
        {
            Fail(ex);
        }
    }

    private void RunRablAction(RablMenuItem item)
    {
        try
        {
            var session = RequireSelection();
            var doc = RhinoDoc.FromRuntimeSerialNumber(_documentSerialNumber) ?? RhinoDoc.ActiveDoc
                ?? throw new InvalidOperationException("no active Rhino document.");
            RevisionImporter.PlotRablLines(doc, session, item.Contracted);
            InspectActive();
            SetStatus($"S. S. Rabl: {item.Label}. {item.Description}");
        }
        catch (Exception ex)
        {
            Fail(ex);
        }
    }

    private void ProposeEdit()
    {
        try
        {
            var session = RequireSelection();
            var overrides = string.IsNullOrWhiteSpace(_overridesBox.Text) ? "{\"beam_m\": 3.80}" : _overridesBox.Text.Trim();
            var reason = string.IsNullOrWhiteSpace(_reasonBox.Text) ? "Rhino workbench staged edit" : _reasonBox.Text.Trim();
            var proposal = session.CreateBridge().Propose(session.StorePath, session.ActiveRevisionId!, overrides, reason);
            session.PendingProposal = proposal;
            _proposalArea.Text = FormatProposal(proposal);
            SetStatus($"Staged proposal {proposal.ProposalId} is ready for review.");
        }
        catch (Exception ex)
        {
            Fail(ex);
        }
    }

    private void AcceptEdit()
    {
        try
        {
            var session = RequireSelection();
            if (session.PendingProposal is null)
            {
                throw new InvalidOperationException("no staged proposal to accept.");
            }

            var path = Path.Combine(Path.GetTempPath(), $"loftwright-{session.PendingProposal.ProposalId}.json");
            try
            {
                File.WriteAllText(path, ContractJson.Serialize(session.PendingProposal));
                var accepted = session.CreateBridge().Accept(session.StorePath, path);
                session.PendingProposal = null;
                session.ActiveRevisionId = accepted.RevisionId;
                RefreshStore();
                InspectActive();
                _proposalArea.Text = $"Accepted {accepted.RevisionId} from {accepted.ParentRevisionId}.";
                SetStatus($"Accepted staged edit as {accepted.RevisionId}.");
            }
            finally
            {
                if (File.Exists(path))
                {
                    File.Delete(path);
                }
            }
        }
        catch (Exception ex)
        {
            Fail(ex);
        }
    }

    private void RejectEdit()
    {
        WorkbenchSession.Current.PendingProposal = null;
        _proposalArea.Text = "Staged proposal rejected. The revision store was not changed.";
        SetStatus("Rejected staged edit.");
    }

    private WorkbenchSession RequireSelection()
    {
        var session = WorkbenchSession.Current;
        session.StorePath = (_storeBox.Text ?? "").Trim();
        if (_revisionDrop.SelectedValue is string id)
        {
            session.ActiveRevisionId = id;
        }

        if (string.IsNullOrWhiteSpace(session.StorePath) || string.IsNullOrWhiteSpace(session.ActiveRevisionId))
        {
            throw new InvalidOperationException("choose a store directory and revision first.");
        }

        return session;
    }

    private static string FormatInspection(InspectionResult inspection)
    {
        var hydro = inspection.Hydrostatics;
        var ratios = inspection.Ratios;
        var envelope = inspection.Envelope;
        var lines = new List<string>
        {
            $"Revision {inspection.Revision.RevisionId}  hash {inspection.ContentSha256}",
            $"Displacement {hydro.DisplacementM3:0.######} m³ / {hydro.DisplacementKg:0.###} kg",
            $"LCB {hydro.LcbM:0.###} m   LCF {hydro.LcfM:0.###} m   VCB {hydro.VcbM:0.###} m",
            $"Cb {hydro.Cb:0.000}  Cp {hydro.Cp:0.000}  Cm {hydro.Cm:0.000}  Cwp {hydro.Cwp:0.000}",
            $"D/L {ratios.DlRatio:0.###}  L/B {ratios.LwlToBwl:0.###}  B/T {ratios.BwlToCanoeDraft:0.###}",
            $"LCB% {ratios.LcbPctLwl:0.###}  LCF% {ratios.LcfPctLwl:0.###}  Sw/Vol^(2/3) {ratios.WettedSurfaceRatio:0.###}",
            $"Fairness max |k| {inspection.Fairness.MaxAbsCurvature1M:0.000} 1/m  RMS {inspection.Fairness.RmsCurvature1M:0.000}  inflections {inspection.Fairness.InflectionCount}",
            $"Envelope {envelope.ClassName}: {envelope.NInBand} in band, {envelope.NBelow} below, {envelope.NAbove} above",
        };
        foreach (var metric in envelope.Metrics)
        {
            lines.Add($"  {metric.Name}: {metric.Value:0.###} [{metric.Low:0.###}, {metric.High:0.###}] {metric.Status}");
        }

        return string.Join(Environment.NewLine, lines);
    }

    private static string FormatProposal(StagedProposal proposal)
    {
        return string.Join(
            Environment.NewLine,
            new[]
            {
                $"{proposal.ProposalId}  {proposal.Rationale}",
                $"Before: {proposal.BeforeHydrostatics.DisplacementKg:0.###} kg  Cb {proposal.BeforeHydrostatics.Cb:0.000}  max |k| {proposal.BeforeFairness.MaxAbsCurvature1M:0.000}",
                $"After:  {proposal.AfterHydrostatics.DisplacementKg:0.###} kg  Cb {proposal.AfterHydrostatics.Cb:0.000}  max |k| {proposal.AfterFairness.MaxAbsCurvature1M:0.000}",
                $"Δ displacement {proposal.AfterHydrostatics.DisplacementKg - proposal.BeforeHydrostatics.DisplacementKg:0.###} kg",
                $"Δ Cb {proposal.AfterHydrostatics.Cb - proposal.BeforeHydrostatics.Cb:0.000}",
                $"Δ fairness {proposal.AfterFairness.MaxAbsCurvature1M - proposal.BeforeFairness.MaxAbsCurvature1M:0.000} 1/m",
                $"Envelope {proposal.BeforeEnvelope.ClassName}: before {(proposal.BeforeEnvelope.AllInBand ? "in band" : "outside")} / after {(proposal.AfterEnvelope.AllInBand ? "in band" : "outside")}",
            });
    }

    private void SetStatus(string text)
    {
        _statusLabel.Text = text;
        WorkbenchSession.Current.LastError = null;
    }

    private void Fail(Exception ex)
    {
        WorkbenchSession.Current.LastError = ex.Message;
        _statusLabel.Text = ex.Message;
        RhinoApp.WriteLine($"Loftwright: {ex.Message}");
    }

    private static string? FindMenuFixture()
    {
        var root = Environment.GetEnvironmentVariable("LOFTWRIGHT_ROOT");
        if (string.IsNullOrWhiteSpace(root))
        {
            return null;
        }

        var path = Path.Combine(root, "src", "rhino", "Loftwright.Core.Tests", "Fixtures", "rabl_menu.json");
        return File.Exists(path) ? path : null;
    }
}
