using Rhino.Geometry;

namespace Loftwright.Rhino.Geometry;

/// <summary>
/// Splits the hull with the trim-blend cut, drops the nose, and joins the
/// bow patch into one brep. BlendSrf is an optional cross-check.
/// </summary>
public static class TrimBlendBowJoiner
{
    public static Brep JoinTrimmedBow(
        Brep hull,
        Curve cut,
        Brep patch,
        double tolerance)
    {
        var pieces = hull.Split(new[] { cut }, tolerance);
        if (pieces is null || pieces.Length < 2)
        {
            throw new InvalidOperationException("cut curve did not split the hull.");
        }

        var kept = pieces
            .OrderBy(piece => piece.GetBoundingBox(true).Max.X)
            .First();
        var joined = Brep.JoinBreps(new[] { kept, patch }, tolerance);
        if (joined is null || joined.Length != 1)
        {
            throw new InvalidOperationException("trimmed hull and bow patch did not join into one brep.");
        }

        return joined[0];
    }

    public static double BlendSurfaceDeviation(
        BrepFace trimmedFace,
        BrepEdge trimmedEdge,
        BrepFace stemRibbon,
        BrepEdge stemEdge,
        Brep patch,
        double tolerance)
    {
        var blends = Brep.CreateBlendSurface(
            trimmedFace,
            trimmedEdge,
            trimmedEdge.Domain,
            false,
            BlendContinuity.Curvature,
            stemRibbon,
            stemEdge,
            stemEdge.Domain,
            false,
            BlendContinuity.Curvature);
        if (blends is null || blends.Length == 0)
        {
            throw new InvalidOperationException("CreateBlendSurface returned no surface.");
        }

        var worst = 0.0;
        foreach (var blend in blends)
        {
            var mesh = Mesh.CreateFromBrep(blend, MeshingParameters.FastRenderMesh);
            if (mesh is null)
            {
                continue;
            }

            foreach (var meshPiece in mesh)
            {
                foreach (var vertex in meshPiece.Vertices)
                {
                    var point = new Point3d(vertex);
                    if (!patch.ClosestPoint(point, out var closest, out _, out _, out _, 0.0, out _))
                    {
                        continue;
                    }

                    worst = Math.Max(worst, point.DistanceTo(closest));
                }
            }
        }

        return worst;
    }
}
