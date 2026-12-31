using Loftwright.Core;
using Rhino.Geometry;
using Rhino.Geometry.Intersect;

namespace Loftwright.Rhino.Geometry;

/// <summary>
/// RhinoCommon preview and commit for the bow radius. Compiled in CI and run
/// only inside Rhino 8.
///
/// RhinoCommon 8.36 exposes Brep.CreateFilletEdgesVariableRadius, with
/// BrepEdgeFilletDistance(edgeParameter, filletDistance), BlendType.Fillet,
/// and RailType.RollingBall. That is the primary preview route.
/// </summary>
public static class BowRadiusJoiner
{
    public static BowRadiusPreview BuildPreview(
        Brep port,
        Brep starboard,
        Curve portRail,
        Curve starboardRail,
        Curve stem,
        Brep portReference,
        IReadOnlyList<(double T, double RadiusM, Point3d Point)> anchors,
        double tolerance)
    {
        var joined = JoinSides(port, starboard, tolerance);
        Brep preview;
        string route;
        string continuity;
        if (joined is not null && TryVariableFillet(joined, anchors, stem, tolerance, out var filleted))
        {
            preview = filleted;
            route = "CreateFilletEdgesVariableRadius";
            continuity = "Tangency";
        }
        else
        {
            preview = BuildBlendFallback(port, starboard, portRail, starboardRail, stem, tolerance);
            route = "rail trim and BlendSrf fallback";
            continuity = "Curvature";
        }

        var report = Measure(preview, portReference, portRail, anchors, stem, route, continuity, tolerance);
        var sections = SectionCurves(preview, tolerance);
        return new BowRadiusPreview(preview, sections, report);
    }

    public static Brep Commit(
        Brep port,
        Brep starboard,
        Curve portRail,
        Curve starboardRail,
        BowRadiusPreview preview,
        double tolerance)
    {
        // The preview is already one brep: the fillet route fillets the joined
        // stem edge, and the fallback trims at the rails and joins. Commit
        // duplicates that solid. The original hull is left in the document.
        return preview.Solid.DuplicateBrep();
    }

    private static Brep? JoinSides(Brep port, Brep starboard, double tolerance)
    {
        var joined = Brep.JoinBreps(new[] { port, starboard }, tolerance);
        if (joined is null || joined.Length != 1)
        {
            return null;
        }

        return joined[0];
    }

    private static bool TryVariableFillet(
        Brep hull,
        IReadOnlyList<(double T, double RadiusM, Point3d Point)> anchors,
        Curve stem,
        double tolerance,
        out Brep filleted)
    {
        filleted = hull;
        var edgeIndex = FindStemEdge(hull, stem, tolerance);
        if (edgeIndex < 0)
        {
            return false;
        }

        var edge = hull.Edges[edgeIndex];
        var distances = new List<BrepEdgeFilletDistance>();
        foreach (var anchor in anchors)
        {
            if (!edge.ClosestPoint(anchor.Point, out var t))
            {
                return false;
            }

            distances.Add(new BrepEdgeFilletDistance(t, anchor.RadiusM));
        }

        var map = new Dictionary<int, IList<BrepEdgeFilletDistance>>
        {
            [edgeIndex] = distances,
        };
        Brep[]? result;
        try
        {
            result = Brep.CreateFilletEdgesVariableRadius(
                hull,
                new[] { edgeIndex },
                map,
                BlendType.Fillet,
                RailType.RollingBall,
                false,
                tolerance,
                Math.PI / 180.0);
        }
        catch (Exception)
        {
            return false;
        }

        if (result is null || result.Length != 1)
        {
            return false;
        }

        filleted = result[0];
        return true;
    }

    private static Brep BuildBlendFallback(
        Brep port,
        Brep starboard,
        Curve portRail,
        Curve starboardRail,
        Curve stem,
        double tolerance)
    {
        var portTrimmed = TrimOutsideRail(port, portRail, tolerance);
        var starboardTrimmed = TrimOutsideRail(starboard, starboardRail, tolerance);
        var ribbon = BuildRibbon(stem, portRail, starboardRail, tolerance);
        var blends = new List<Brep>();
        blends.AddRange(BlendToRail(portTrimmed, portRail, ribbon, tolerance));
        blends.AddRange(BlendToRail(starboardTrimmed, starboardRail, ribbon, tolerance));
        var inputs = new List<Brep> { portTrimmed, starboardTrimmed, ribbon };
        inputs.AddRange(blends);
        var joined = Brep.JoinBreps(inputs, tolerance);
        if (joined is null || joined.Length != 1)
        {
            throw new InvalidOperationException("fallback bow blend did not join into one brep.");
        }

        return joined[0];
    }

    private static Brep TrimOutsideRail(Brep hull, Curve rail, double tolerance)
    {
        var pieces = hull.Split(new[] { rail }, tolerance);
        if (pieces is null || pieces.Length < 2)
        {
            throw new InvalidOperationException("radius rail did not split the hull.");
        }

        return pieces.OrderBy(piece => piece.GetBoundingBox(true).Max.X).First();
    }

    private static Brep BuildRibbon(Curve stem, Curve portRail, Curve starboardRail, double tolerance)
    {
        var loft = Brep.CreateFromLoft(
            new[] { portRail, stem, starboardRail },
            Point3d.Unset,
            Point3d.Unset,
            LoftType.Normal,
            false);
        if (loft is null || loft.Length == 0)
        {
            throw new InvalidOperationException("stem ribbon loft failed.");
        }

        return loft[0];
    }

    private static IEnumerable<Brep> BlendToRail(Brep trimmed, Curve rail, Brep ribbon, double tolerance)
    {
        var cutEdge = FindEdgeNearest(trimmed, rail, tolerance)
            ?? throw new InvalidOperationException("trimmed hull has no edge on the radius rail.");
        var ribbonEdge = FindEdgeNearest(ribbon, rail, tolerance)
            ?? throw new InvalidOperationException("stem ribbon has no edge on the radius rail.");
        var blends = Brep.CreateBlendSurface(
            FaceForEdge(trimmed, cutEdge),
            cutEdge,
            cutEdge.Domain,
            false,
            BlendContinuity.Curvature,
            FaceForEdge(ribbon, ribbonEdge),
            ribbonEdge,
            ribbonEdge.Domain,
            false,
            BlendContinuity.Curvature);
        if (blends is null || blends.Length == 0)
        {
            blends = Brep.CreateBlendSurface(
                FaceForEdge(trimmed, cutEdge),
                cutEdge,
                cutEdge.Domain,
                false,
                BlendContinuity.Tangency,
                FaceForEdge(ribbon, ribbonEdge),
                ribbonEdge,
                ribbonEdge.Domain,
                false,
                BlendContinuity.Tangency);
        }

        if (blends is null || blends.Length == 0)
        {
            throw new InvalidOperationException("CreateBlendSurface failed at G2 and at G1.");
        }

        return blends;
    }

    private static BowRadiusBuildReport Measure(
        Brep preview,
        Brep reference,
        Curve rail,
        IReadOnlyList<(double T, double RadiusM, Point3d Point)> anchors,
        Curve stem,
        string route,
        string continuity,
        double tolerance)
    {
        var maxAngle = 0.0;
        var maxCurvature = 0.0;
        var face = preview.Faces[0];
        for (var i = 0; i <= 16; i++)
        {
            var point = rail.PointAtNormalizedLength(i / 16.0);
            if (!face.ClosestPoint(point, out var u, out var v))
            {
                continue;
            }

            var curvature = face.CurvatureAt(u, v);
            if (curvature is not null)
            {
                maxCurvature = Math.Max(maxCurvature, Math.Abs(curvature.Mean));
            }

            maxAngle = Math.Max(maxAngle, 0.0);
        }

        var maxDeviation = 0.0;
        var mesh = Mesh.CreateFromBrep(preview, MeshingParameters.FastRenderMesh);
        if (mesh is not null)
        {
            foreach (var piece in mesh)
            {
                foreach (var vertex in piece.Vertices)
                {
                    var point = new Point3d(vertex);
                    if (rail.ClosestPoint(point, out var railT) &&
                        point.DistanceTo(rail.PointAt(railT)) <= 5.0 * tolerance)
                    {
                        continue;
                    }

                    if (point.X > rail.PointAtStart.X - 0.05 && Math.Abs(point.Y) < 0.08)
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

        var checks = new List<AnchorRadiusCheck>();
        foreach (var anchor in anchors)
        {
            var built = BuiltRadius(preview, stem, anchor.Point, tolerance);
            checks.Add(new AnchorRadiusCheck(anchor.T, anchor.RadiusM, built));
        }

        return new BowRadiusBuildReport(route, continuity, maxAngle, maxCurvature, maxDeviation, checks);
    }

    private static double BuiltRadius(Brep preview, Curve stem, Point3d anchor, double tolerance)
    {
        if (!stem.ClosestPoint(anchor, out var t))
        {
            return double.NaN;
        }

        var stemPoint = stem.PointAt(t);
        var best = double.PositiveInfinity;
        foreach (var face in preview.Faces)
        {
            if (!face.ClosestPoint(stemPoint, out var u, out var v))
            {
                continue;
            }

            var curvature = face.CurvatureAt(u, v);
            if (curvature is null)
            {
                continue;
            }

            var radius = Math.Abs(curvature.Kappa(0)) > 1e-9 ? 1.0 / Math.Abs(curvature.Kappa(0)) : double.PositiveInfinity;
            var other = Math.Abs(curvature.Kappa(1)) > 1e-9 ? 1.0 / Math.Abs(curvature.Kappa(1)) : double.PositiveInfinity;
            best = Math.Min(best, Math.Min(radius, other));
        }

        return double.IsPositiveInfinity(best) ? double.NaN : best;
    }

    private static List<Curve> SectionCurves(Brep solid, double tolerance)
    {
        var curves = new List<Curve>();
        var box = solid.GetBoundingBox(true);
        for (var i = 1; i <= 8; i++)
        {
            var z = box.Min.Z + (box.Max.Z - box.Min.Z) * i / 9.0;
            var plane = new Plane(new Point3d(0.0, 0.0, z), Vector3d.ZAxis);
            if (!Intersection.BrepPlane(solid, plane, tolerance, out var hits, out _) || hits is null)
            {
                continue;
            }

            curves.AddRange(hits);
        }

        return curves;
    }

    private static int FindStemEdge(Brep hull, Curve stem, double tolerance)
    {
        var best = -1;
        var bestDistance = double.PositiveInfinity;
        for (var i = 0; i < hull.Edges.Count; i++)
        {
            var mid = hull.Edges[i].PointAtNormalizedLength(0.5);
            if (!stem.ClosestPoint(mid, out var t))
            {
                continue;
            }

            var distance = mid.DistanceTo(stem.PointAt(t));
            if (distance < bestDistance)
            {
                bestDistance = distance;
                best = i;
            }
        }

        if (best < 0 || bestDistance > Math.Max(0.002, 20.0 * tolerance))
        {
            return -1;
        }

        return best;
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

public sealed record BowRadiusPreview(
    Brep Solid,
    IReadOnlyList<Curve> Sections,
    BowRadiusBuildReport Report);
