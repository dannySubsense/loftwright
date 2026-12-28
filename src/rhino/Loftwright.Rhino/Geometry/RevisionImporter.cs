using Loftwright.Core;
using Loftwright.Core.Contracts;
using Rhino;
using Rhino.DocObjects;
using Rhino.FileIO;
using Rhino.Geometry;

namespace Loftwright.Rhino.Geometry;

internal static class RevisionImporter
{
    public const string HullLayer = "Loftwright::Hull";
    public const string StationsLayer = "Loftwright::Rabl::Stations";
    public const string WaterlinesLayer = "Loftwright::Rabl::Waterlines";
    public const string ButtocksLayer = "Loftwright::Rabl::Buttocks";
    public const string DiagonalsLayer = "Loftwright::Rabl::Diagonals";

    public static void Import(RhinoDoc doc, WorkbenchSession session, bool contracted)
    {
        if (string.IsNullOrWhiteSpace(session.ActiveRevisionId))
        {
            throw new InvalidOperationException("Select a revision before importing.");
        }

        var reader = session.CreateReader();
        var manifest = reader.Load(session.ActiveRevisionId);
        session.ActiveRevision = manifest;
        session.HashVerified = true;

        var artifact = manifest.Artifacts.FirstOrDefault(item => item.Kind == "exact_nurbs_3dm")
            ?? throw new InvalidOperationException("revision has no exact_nurbs_3dm artifact.");
        var path3dm = reader.ResolveArtifactPath(manifest, artifact.RelativePath);
        if (!File.Exists(path3dm))
        {
            throw new FileNotFoundException("revision .3dm artifact is missing.", path3dm);
        }

        var model = File3dm.Read(path3dm) ?? throw new InvalidOperationException("failed to read revision .3dm.");
        var hullLayer = EnsureLayer(doc, HullLayer);
        foreach (var obj in model.Objects)
        {
            if (obj.Geometry is null)
            {
                continue;
            }

            var attributes = obj.Attributes?.Duplicate() ?? new ObjectAttributes();
            attributes.LayerIndex = hullLayer;
            attributes.SetUserString("loftwright.revision_id", manifest.RevisionId);
            attributes.SetUserString("loftwright.content_sha256", manifest.ContentSha256);
            doc.Objects.Add(obj.Geometry, attributes);
        }

        var lines = session.CreateBridge().RablLines(session.StorePath, manifest.RevisionId, contracted);
        PlotCurves(doc, lines, StationsLayer, lines.Stations);
        PlotCurves(doc, lines, WaterlinesLayer, lines.Waterlines);
        PlotCurves(doc, lines, ButtocksLayer, lines.Buttocks);
        PlotDiagonals(doc, lines);

        doc.Strings.SetString("loftwright.revision_id", manifest.RevisionId);
        doc.Strings.SetString("loftwright.content_sha256", manifest.ContentSha256);
        doc.Strings.SetString("loftwright.schema_version", manifest.SchemaVersion);
        doc.Strings.SetString("loftwright.contracted", contracted ? "true" : "false");
        doc.Views.Redraw();
    }

    public static void PlotRablLines(RhinoDoc doc, WorkbenchSession session, bool contracted)
    {
        if (string.IsNullOrWhiteSpace(session.ActiveRevisionId))
        {
            throw new InvalidOperationException("Select a revision before plotting Rabl lines.");
        }

        var reader = session.CreateReader();
        var manifest = reader.Load(session.ActiveRevisionId);
        session.ActiveRevision = manifest;
        session.HashVerified = true;
        var lines = session.CreateBridge().RablLines(session.StorePath, manifest.RevisionId, contracted);
        PlotCurves(doc, lines, StationsLayer, lines.Stations);
        PlotCurves(doc, lines, WaterlinesLayer, lines.Waterlines);
        PlotCurves(doc, lines, ButtocksLayer, lines.Buttocks);
        PlotDiagonals(doc, lines);
        doc.Strings.SetString("loftwright.revision_id", manifest.RevisionId);
        doc.Strings.SetString("loftwright.content_sha256", manifest.ContentSha256);
        doc.Views.Redraw();
    }

    private static void PlotCurves(RhinoDoc doc, RablLinesBundle bundle, string layerName, IEnumerable<CurvePolyline> curves)
    {
        var layer = EnsureLayer(doc, layerName);
        foreach (var curve in curves)
        {
            var polyline = ToPolyline(curve.Points);
            if (polyline is null)
            {
                continue;
            }

            var attributes = new ObjectAttributes { LayerIndex = layer };
            attributes.SetUserString("loftwright.revision_id", bundle.RevisionId);
            attributes.SetUserString("loftwright.content_sha256", bundle.ContentSha256);
            attributes.SetUserString("loftwright.kind", curve.Kind);
            attributes.SetUserString("loftwright.side", curve.Side);
            doc.Objects.AddCurve(polyline, attributes);
        }
    }

    private static void PlotDiagonals(RhinoDoc doc, RablLinesBundle bundle)
    {
        var layer = EnsureLayer(doc, DiagonalsLayer);
        foreach (var curve in bundle.Diagonals)
        {
            var points = curve.Points
                .Where(point => point.Xyz is { Length: >= 3 })
                .Select(point => new Point3d(point.Xyz[0], point.Xyz[1], point.Xyz[2]))
                .ToList();
            if (points.Count < 2)
            {
                continue;
            }

            var attributes = new ObjectAttributes { LayerIndex = layer };
            attributes.SetUserString("loftwright.revision_id", bundle.RevisionId);
            attributes.SetUserString("loftwright.content_sha256", bundle.ContentSha256);
            attributes.SetUserString("loftwright.diagonal", curve.Name);
            attributes.SetUserString("loftwright.side", curve.Side);
            doc.Objects.AddCurve(new PolylineCurve(points), attributes);
        }
    }

    private static PolylineCurve? ToPolyline(IEnumerable<double[]> points)
    {
        var converted = points
            .Where(point => point is { Length: >= 3 })
            .Select(point => new Point3d(point[0], point[1], point[2]))
            .ToList();
        return converted.Count < 2 ? null : new PolylineCurve(converted);
    }

    private static int EnsureLayer(RhinoDoc doc, string fullPath)
    {
        var existing = doc.Layers.FindByFullPath(fullPath, -1);
        if (existing >= 0)
        {
            return existing;
        }

        var parts = fullPath.Split(new[] { "::" }, StringSplitOptions.None);
        var parent = -1;
        var built = "";
        foreach (var part in parts)
        {
            built = string.IsNullOrEmpty(built) ? part : built + "::" + part;
            var index = doc.Layers.FindByFullPath(built, -1);
            if (index < 0)
            {
                var layer = new Layer { Name = part };
                if (parent >= 0)
                {
                    layer.ParentLayerId = doc.Layers[parent].Id;
                }

                index = doc.Layers.Add(layer);
            }

            parent = index;
        }

        return parent;
    }
}
