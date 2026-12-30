using Loftwright.Core;
using Rhino.Geometry;
using Rhino.Geometry.Intersect;

namespace Loftwright.Rhino.Geometry;

/// <summary>
/// RhinoCommon trim, ribbon, and blend. This code is compiled in CI and run
/// only inside Rhino 8.
/// </summary>
public static class TrimBlendBowJoiner
{
    public static TrimBlendSideResult BuildSide(
        Brep hull,
        Curve cut,
        Curve stem,
        Brep reference,
        int side,
        double ribbonWidth,
        double bulgeTrimmed,
        double bulgeRibbon,
        double tolerance)
    {
        var pieces = hull.Split(new[] { cut }, tolerance);
        if (pieces is null || pieces.Length < 2)
        {
            throw new InvalidOperationException("cut curve did not split the hull.");
        }

        var trimmed = pieces.OrderBy(piece => piece.GetBoundingBox(true).Max.X).First();
        var cutEdge = FindEdgeNearest(trimmed, cut, tolerance)
            ?? throw new InvalidOperationException("trimmed hull has no edge on the cut curve.");
        var cutFace = FaceForEdge(trimmed, cutEdge);

        var ribbonEdgeCurve = stem.DuplicateCurve();
        ribbonEdgeCurve.Translate(0.0, side * ribbonWidth, 0.0);
        if (!Curve.DoDirectionsMatch(stem, ribbonEdgeCurve))
        {
            ribbonEdgeCurve.Reverse();
        }

        var ribbonParts = Brep.CreateFromLoft(
            new[] { stem, ribbonEdgeCurve },
            Point3d.Unset,
            Point3d.Unset,
            false,
            false,
            null,
            null,
            LoftType.Straight,
            false);
        if (ribbonParts is null || ribbonParts.Length == 0)
        {
            throw new InvalidOperationException("stem ribbon loft failed.");
        }

        var ribbon = ribbonParts[0];
        var ribbonEdge = OuterEdge(ribbon, side)
            ?? throw new InvalidOperationException("stem ribbon has no outer edge.");
        var ribbonFace = FaceForEdge(ribbon, ribbonEdge);

        var continuity = BlendContinuity.Curvature;
        var blends = Blend(cutFace, cutEdge, ribbonFace, ribbonEdge, continuity, bulgeTrimmed, bulgeRibbon, tolerance);
        if (blends is null || blends.Length == 0)
        {
            continuity = BlendContinuity.Tangency;
            blends = Blend(cutFace, cutEdge, ribbonFace, ribbonEdge, continuity, bulgeTrimmed, bulgeRibbon, tolerance);
        }

        if (blends is null || blends.Length == 0)
        {
            throw new InvalidOperationException("CreateBlendSurface failed at G2 and at G1.");
        }

        var joinInputs = new List<Brep> { trimmed, ribbon };
        joinInputs.AddRange(blends);
        var joined = Brep.JoinBreps(joinInputs, tolerance);
        if (joined is null || joined.Length != 1)
        {
            throw new InvalidOperationException("trimmed hull, blend, and stem ribbon did not join into one brep.");
        }

        var report = Measure(trimmed, blends[0], cutEdge, reference, cut, continuity, bulgeTrimmed, bulgeRibbon, tolerance);
        var sections = SectionCurves(blends[0], tolerance);
        return new TrimBlendSideResult(joined[0], sections, report);
    }

    private static Brep[]? Blend(
        BrepFace cutFace,
        BrepEdge cutEdge,
        BrepFace ribbonFace,
        BrepEdge ribbonEdge,
        BlendContinuity continuity,
        double bulgeTrimmed,
        double bulgeRibbon,
        double tolerance)
    {
        // RhinoCommon 8.36 exposes continuity on CreateBlendSurface. Bulge is
        // recorded by the command; this package has no BlendSurfaceOptions.
        _ = bulgeTrimmed;
        _ = bulgeRibbon;
        return Brep.CreateBlendSurface(
            cutFace,
            cutEdge,
            cutEdge.Domain,
            false,
            continuity,
            ribbonFace,
            ribbonEdge,
            ribbonEdge.Domain,
            false,
            continuity);
    }

    private static TrimBlendBuildReport Measure(
        Brep trimmed,
        Brep blend,
        BrepEdge cutEdge,
        Brep reference,
        Curve cut,
        BlendContinuity continuity,
        double bulgeTrimmed,
        double bulgeRibbon,
        double tolerance)
    {
        var maxAngle = 0.0;
        var maxCurvature = 0.0;
        var blendFace = blend.Faces[0];
        var hullFace = FaceForEdge(trimmed, cutEdge);
        for (var i = 0; i <= 16; i++)
        {
            var t = cutEdge.Domain.ParameterAt(i / 16.0);
            var point = cutEdge.PointAt(t);
            if (!hullFace.ClosestPoint(point, out var hu, out var hv) ||
                !blendFace.ClosestPoint(point, out var bu, out var bv))
            {
                continue;
            }

            var hullNormal = hullFace.NormalAt(hu, hv);
            var blendNormal = blendFace.NormalAt(bu, bv);
            if (hullNormal * blendNormal < 0.0)
            {
                blendNormal.Reverse();
            }

            var angle = global::Rhino.Geometry.Vector3d.VectorAngle(hullNormal, blendNormal) * 180.0 / Math.PI;
            maxAngle = Math.Max(maxAngle, angle);
            var hullCurvature = hullFace.CurvatureAt(hu, hv);
            var blendCurvature = blendFace.CurvatureAt(bu, bv);
            if (hullCurvature is not null && blendCurvature is not null)
            {
                maxCurvature = Math.Max(maxCurvature, Math.Abs(hullCurvature.Mean - blendCurvature.Mean));
            }
        }

        var maxDeviation = 0.0;
        var mesh = Mesh.CreateFromBrep(trimmed, MeshingParameters.FastRenderMesh);
        if (mesh is not null)
        {
            foreach (var piece in mesh)
            {
                foreach (var vertex in piece.Vertices)
                {
                    var point = new Point3d(vertex);
                    if (cut.ClosestPoint(point, out var cutT) && point.DistanceTo(cut.PointAt(cutT)) <= 5.0 * tolerance)
                    {
                        continue;
                    }

                    if (!reference.ClosestPoint(point, out var closest, out _, out _, out _, 0.0, out _))
                    {
                        continue;
                    }

                    maxDeviation = Math.Max(maxDeviation, point.DistanceTo(closest));
                }
            }
        }

        return new TrimBlendBuildReport(
            continuity.ToString(),
            bulgeTrimmed,
            bulgeRibbon,
            maxAngle,
            maxCurvature,
            maxDeviation);
    }

    private static List<Curve> SectionCurves(Brep blend, double tolerance)
    {
        var curves = new List<Curve>();
        var box = blend.GetBoundingBox(true);
        for (var i = 1; i <= 8; i++)
        {
            var z = box.Min.Z + (box.Max.Z - box.Min.Z) * i / 9.0;
            var plane = new Plane(new Point3d(0.0, 0.0, z), global::Rhino.Geometry.Vector3d.ZAxis);
            if (!Intersection.BrepPlane(blend, plane, tolerance, out var hits, out _) || hits is null)
            {
                continue;
            }

            curves.AddRange(hits);
        }

        return curves;
    }

    private static BrepEdge? FindEdgeNearest(Brep brep, Curve curve, double tolerance)
    {
        BrepEdge? best = null;
        var bestDistance = double.PositiveInfinity;
        foreach (var edge in brep.Edges)
        {
            var mid = edge.PointAtNormalizedLength(0.5);
            if (!curve.ClosestPoint(mid, out var t))
            {
                continue;
            }

            var distance = mid.DistanceTo(curve.PointAt(t));
            if (distance < bestDistance)
            {
                bestDistance = distance;
                best = edge;
            }
        }

        if (best is null || bestDistance > Math.Max(0.002, 20.0 * tolerance))
        {
            return null;
        }

        return best;
    }

    private static BrepEdge? OuterEdge(Brep ribbon, int side)
    {
        BrepEdge? best = null;
        var bestY = side > 0 ? double.NegativeInfinity : double.PositiveInfinity;
        foreach (var edge in ribbon.Edges)
        {
            var y = edge.PointAtNormalizedLength(0.5).Y;
            if (side > 0 && y > bestY)
            {
                bestY = y;
                best = edge;
            }
            else if (side < 0 && y < bestY)
            {
                bestY = y;
                best = edge;
            }
        }

        return best;
    }

    private static BrepFace FaceForEdge(Brep brep, BrepEdge edge)
    {
        var faces = edge.AdjacentFaces();
        if (faces is null || faces.Length == 0)
        {
            throw new InvalidOperationException("edge has no adjacent face.");
        }

        return brep.Faces[faces[0]];
    }
}

public sealed record TrimBlendSideResult(
    Brep Joined,
    IReadOnlyList<Curve> Sections,
    TrimBlendBuildReport Report);
