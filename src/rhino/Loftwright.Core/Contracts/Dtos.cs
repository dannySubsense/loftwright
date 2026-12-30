using System.Text.Json;
using System.Text.Json.Serialization;

namespace Loftwright.Core.Contracts;

public sealed class SourceLicense
{
    [JsonPropertyName("origin")]
    public string Origin { get; set; } = "";

    [JsonPropertyName("license")]
    public string License { get; set; } = "";

    [JsonPropertyName("rights")]
    public string Rights { get; set; } = "";

    [JsonPropertyName("restricted_data")]
    public bool RestrictedData { get; set; }
}

public sealed class CoordinateFrame
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = "";

    [JsonPropertyName("handedness")]
    public string Handedness { get; set; } = "";

    [JsonPropertyName("x_positive")]
    public string XPositive { get; set; } = "";

    [JsonPropertyName("y_positive")]
    public string YPositive { get; set; } = "";

    [JsonPropertyName("z_positive")]
    public string ZPositive { get; set; } = "";

    [JsonPropertyName("positive_heel")]
    public string PositiveHeel { get; set; } = "";

    [JsonPropertyName("positive_trim")]
    public string PositiveTrim { get; set; } = "";

    [JsonPropertyName("heel_axis")]
    public string HeelAxis { get; set; } = "";

    [JsonPropertyName("trim_axis")]
    public string TrimAxis { get; set; } = "";
}

public sealed class HullParameters
{
    [JsonPropertyName("loa_m")]
    public double LoaM { get; set; }

    [JsonPropertyName("lwl_m")]
    public double LwlM { get; set; }

    [JsonPropertyName("beam_m")]
    public double BeamM { get; set; }

    [JsonPropertyName("draft_m")]
    public double DraftM { get; set; }

    [JsonPropertyName("freeboard_bow_m")]
    public double FreeboardBowM { get; set; }

    [JsonPropertyName("freeboard_mid_m")]
    public double FreeboardMidM { get; set; }

    [JsonPropertyName("freeboard_stern_m")]
    public double FreeboardSternM { get; set; }

    [JsonPropertyName("deadrise_mid_deg")]
    public double DeadriseMidDeg { get; set; }

    [JsonPropertyName("transom_beam_ratio")]
    public double TransomBeamRatio { get; set; }

    [JsonPropertyName("bow_entry_half_angle_deg")]
    public double BowEntryHalfAngleDeg { get; set; }

    [JsonPropertyName("rocker_bow_m")]
    public double RockerBowM { get; set; }

    [JsonPropertyName("rocker_stern_m")]
    public double RockerSternM { get; set; }

    [JsonPropertyName("prismatic_target")]
    public double PrismaticTarget { get; set; }

    [JsonPropertyName("midship_coeff_target")]
    public double MidshipCoeffTarget { get; set; }

    [JsonPropertyName("canoe_body_draft_m")]
    public double? CanoeBodyDraftM { get; set; }
}

public sealed class HullDefinition
{
    [JsonPropertyName("hull_id")]
    public string HullId { get; set; } = "";

    [JsonPropertyName("name")]
    public string Name { get; set; } = "";

    [JsonPropertyName("vessel_type")]
    public string VesselType { get; set; } = "";

    [JsonPropertyName("parameters")]
    public HullParameters Parameters { get; set; } = new();

    [JsonPropertyName("coordinate_frame")]
    public CoordinateFrame CoordinateFrame { get; set; } = new();

    [JsonPropertyName("provenance")]
    public SourceLicense Provenance { get; set; } = new();

    [JsonPropertyName("notes")]
    public string Notes { get; set; } = "";
}

public sealed class GeometryArtifact
{
    [JsonPropertyName("artifact_id")]
    public string ArtifactId { get; set; } = "";

    [JsonPropertyName("kind")]
    public string Kind { get; set; } = "";

    [JsonPropertyName("relative_path")]
    public string RelativePath { get; set; } = "";

    [JsonPropertyName("sha256")]
    public string Sha256 { get; set; } = "";

    [JsonPropertyName("unit_system")]
    public string UnitSystem { get; set; } = "";

    [JsonPropertyName("provenance")]
    public SourceLicense Provenance { get; set; } = new();

    [JsonPropertyName("meshing_tolerance_m")]
    public double? MeshingToleranceM { get; set; }

    [JsonPropertyName("source_sha256")]
    public string? SourceSha256 { get; set; }
}

public sealed class HydrostaticsSummary
{
    [JsonPropertyName("displacement_m3")]
    public double DisplacementM3 { get; set; }

    [JsonPropertyName("displacement_kg")]
    public double DisplacementKg { get; set; }

    [JsonPropertyName("rho_kg_m3")]
    public double RhoKgM3 { get; set; }

    [JsonPropertyName("lcb_m")]
    public double LcbM { get; set; }

    [JsonPropertyName("tcb_m")]
    public double TcbM { get; set; }

    [JsonPropertyName("vcb_m")]
    public double VcbM { get; set; }

    [JsonPropertyName("waterplane_area_m2")]
    public double WaterplaneAreaM2 { get; set; }

    [JsonPropertyName("lcf_m")]
    public double LcfM { get; set; }

    [JsonPropertyName("bmt_m")]
    public double BmtM { get; set; }

    [JsonPropertyName("bml_m")]
    public double BmlM { get; set; }

    [JsonPropertyName("kmt_m")]
    public double KmtM { get; set; }

    [JsonPropertyName("kml_m")]
    public double KmlM { get; set; }

    [JsonPropertyName("cb")]
    public double Cb { get; set; }

    [JsonPropertyName("cp")]
    public double Cp { get; set; }

    [JsonPropertyName("cm")]
    public double Cm { get; set; }

    [JsonPropertyName("cwp")]
    public double Cwp { get; set; }

    [JsonPropertyName("heel_deg")]
    public double HeelDeg { get; set; }

    [JsonPropertyName("trim_deg")]
    public double TrimDeg { get; set; }

    [JsonPropertyName("waterline_z_m")]
    public double WaterlineZM { get; set; }
}

public sealed class FairnessDiagnostics
{
    [JsonPropertyName("max_abs_curvature_1_m")]
    public double MaxAbsCurvature1M { get; set; }

    [JsonPropertyName("rms_curvature_1_m")]
    public double RmsCurvature1M { get; set; }

    [JsonPropertyName("inflection_count")]
    public int InflectionCount { get; set; }

    [JsonPropertyName("notes")]
    public string Notes { get; set; } = "";
}

public sealed class YachtRatios
{
    [JsonPropertyName("dl_ratio")]
    public double DlRatio { get; set; }

    [JsonPropertyName("volume_over_lwl_cubed")]
    public double VolumeOverLwlCubed { get; set; }

    [JsonPropertyName("lwl_to_bwl")]
    public double LwlToBwl { get; set; }

    [JsonPropertyName("bwl_to_canoe_draft")]
    public double BwlToCanoeDraft { get; set; }

    [JsonPropertyName("lcb_pct_lwl")]
    public double LcbPctLwl { get; set; }

    [JsonPropertyName("lcf_pct_lwl")]
    public double LcfPctLwl { get; set; }

    [JsonPropertyName("lcb_minus_lcf_pct_lwl")]
    public double LcbMinusLcfPctLwl { get; set; }

    [JsonPropertyName("wetted_surface_m2")]
    public double WettedSurfaceM2 { get; set; }

    [JsonPropertyName("wetted_surface_ratio")]
    public double WettedSurfaceRatio { get; set; }

    [JsonPropertyName("sectional_area_x_m")]
    public List<double> SectionalAreaXM { get; set; } = new();

    [JsonPropertyName("sectional_area_m2")]
    public List<double> SectionalAreaM2 { get; set; } = new();

    [JsonPropertyName("sectional_area_x_norm")]
    public List<double> SectionalAreaXNorm { get; set; } = new();

    [JsonPropertyName("cb")]
    public double Cb { get; set; }

    [JsonPropertyName("cp")]
    public double Cp { get; set; }

    [JsonPropertyName("cm")]
    public double Cm { get; set; }

    [JsonPropertyName("cwp")]
    public double Cwp { get; set; }

    [JsonPropertyName("lwl_m")]
    public double LwlM { get; set; }

    [JsonPropertyName("bwl_m")]
    public double BwlM { get; set; }

    [JsonPropertyName("canoe_draft_m")]
    public double CanoeDraftM { get; set; }
}

public sealed class MetricComparison
{
    [JsonPropertyName("name")]
    public string Name { get; set; } = "";

    [JsonPropertyName("value")]
    public double Value { get; set; }

    [JsonPropertyName("low")]
    public double Low { get; set; }

    [JsonPropertyName("high")]
    public double High { get; set; }

    [JsonPropertyName("status")]
    public string Status { get; set; } = "";

    [JsonPropertyName("delta_to_nearest_bound")]
    public double DeltaToNearestBound { get; set; }
}

public sealed class EnvelopeComparison
{
    [JsonPropertyName("class_name")]
    public string ClassName { get; set; } = "";

    [JsonPropertyName("metrics")]
    public List<MetricComparison> Metrics { get; set; } = new();

    [JsonPropertyName("n_in_band")]
    public int NInBand { get; set; }

    [JsonPropertyName("n_below")]
    public int NBelow { get; set; }

    [JsonPropertyName("n_above")]
    public int NAbove { get; set; }

    [JsonPropertyName("all_in_band")]
    public bool AllInBand { get; set; }
}

public sealed class RevisionManifest
{
    [JsonPropertyName("schema_version")]
    public string SchemaVersion { get; set; } = "";

    [JsonPropertyName("revision_id")]
    public string RevisionId { get; set; } = "";

    [JsonPropertyName("name")]
    public string Name { get; set; } = "";

    [JsonPropertyName("parent_revision_id")]
    public string? ParentRevisionId { get; set; }

    [JsonPropertyName("created_at_utc")]
    public string CreatedAtUtc { get; set; } = "";

    [JsonPropertyName("author")]
    public string Author { get; set; } = "";

    [JsonPropertyName("message")]
    public string Message { get; set; } = "";

    [JsonPropertyName("hull")]
    public HullDefinition Hull { get; set; } = new();

    [JsonPropertyName("artifacts")]
    public List<GeometryArtifact> Artifacts { get; set; } = new();

    [JsonPropertyName("hydrostatics")]
    public HydrostaticsSummary? Hydrostatics { get; set; }

    [JsonPropertyName("fairness")]
    public FairnessDiagnostics? Fairness { get; set; }

    [JsonPropertyName("content_sha256")]
    public string ContentSha256 { get; set; } = "";
}

public sealed class RablMenuItem
{
    [JsonPropertyName("action_id")]
    public string ActionId { get; set; } = "";

    [JsonPropertyName("label")]
    public string Label { get; set; } = "";

    [JsonPropertyName("description")]
    public string Description { get; set; } = "";

    [JsonPropertyName("requires_diagonals")]
    public bool RequiresDiagonals { get; set; }

    [JsonPropertyName("contracted")]
    public bool Contracted { get; set; }
}

public sealed class StagedProposal
{
    [JsonPropertyName("ok")]
    public bool Ok { get; set; } = true;

    [JsonPropertyName("schema")]
    public string Schema { get; set; } = "loftwright.staged_proposal.v1";

    [JsonPropertyName("proposal_id")]
    public string ProposalId { get; set; } = "";

    [JsonPropertyName("base_revision_id")]
    public string BaseRevisionId { get; set; } = "";

    [JsonPropertyName("rationale")]
    public string Rationale { get; set; } = "";

    [JsonPropertyName("param_overrides")]
    public Dictionary<string, JsonElement> ParamOverrides { get; set; } = new();

    [JsonPropertyName("before_parameters")]
    public HullParameters BeforeParameters { get; set; } = new();

    [JsonPropertyName("after_parameters")]
    public HullParameters AfterParameters { get; set; } = new();

    [JsonPropertyName("before_hydrostatics")]
    public HydrostaticsSummary BeforeHydrostatics { get; set; } = new();

    [JsonPropertyName("after_hydrostatics")]
    public HydrostaticsSummary AfterHydrostatics { get; set; } = new();

    [JsonPropertyName("before_ratios")]
    public YachtRatios BeforeRatios { get; set; } = new();

    [JsonPropertyName("after_ratios")]
    public YachtRatios AfterRatios { get; set; } = new();

    [JsonPropertyName("before_fairness")]
    public FairnessDiagnostics BeforeFairness { get; set; } = new();

    [JsonPropertyName("after_fairness")]
    public FairnessDiagnostics AfterFairness { get; set; } = new();

    [JsonPropertyName("before_envelope")]
    public EnvelopeComparison BeforeEnvelope { get; set; } = new();

    [JsonPropertyName("after_envelope")]
    public EnvelopeComparison AfterEnvelope { get; set; } = new();

    [JsonPropertyName("proposal_sha256")]
    public string ProposalSha256 { get; set; } = "";

    [JsonPropertyName("base_content_sha256")]
    public string BaseContentSha256 { get; set; } = "";
}

public sealed class InspectionResult
{
    [JsonPropertyName("ok")]
    public bool Ok { get; set; }

    [JsonPropertyName("revision")]
    public RevisionManifest Revision { get; set; } = new();

    [JsonPropertyName("parameters")]
    public HullParameters Parameters { get; set; } = new();

    [JsonPropertyName("hydrostatics")]
    public HydrostaticsSummary Hydrostatics { get; set; } = new();

    [JsonPropertyName("ratios")]
    public YachtRatios Ratios { get; set; } = new();

    [JsonPropertyName("fairness")]
    public FairnessDiagnostics Fairness { get; set; } = new();

    [JsonPropertyName("envelope")]
    public EnvelopeComparison Envelope { get; set; } = new();

    [JsonPropertyName("hull_3dm")]
    public string? Hull3dm { get; set; }

    [JsonPropertyName("content_sha256")]
    public string ContentSha256 { get; set; } = "";

    [JsonPropertyName("sha256_verified")]
    public bool Sha256Verified { get; set; }

    [JsonPropertyName("warnings")]
    public List<BowHandleWarning> Warnings { get; set; } = new();
}

public sealed class BowHandleWarning
{
    [JsonPropertyName("parameter")]
    public string Parameter { get; set; } = "";

    [JsonPropertyName("requested")]
    public double Requested { get; set; }

    [JsonPropertyName("used")]
    public double Used { get; set; }

    [JsonPropertyName("reason")]
    public string Reason { get; set; } = "";

    [JsonPropertyName("message")]
    public string Message { get; set; } = "";
}

public sealed class CurvePolyline
{
    [JsonPropertyName("kind")]
    public string Kind { get; set; } = "";

    [JsonPropertyName("offset_m")]
    public double OffsetM { get; set; }

    [JsonPropertyName("side")]
    public string Side { get; set; } = "";

    [JsonPropertyName("points")]
    public List<double[]> Points { get; set; } = new();
}

public sealed class DiagonalPolyline
{
    [JsonPropertyName("name")]
    public string Name { get; set; } = "";

    [JsonPropertyName("z0_m")]
    public double Z0M { get; set; }

    [JsonPropertyName("angle_deg")]
    public double AngleDeg { get; set; }

    [JsonPropertyName("side")]
    public string Side { get; set; } = "";

    [JsonPropertyName("points")]
    public List<DiagonalPoint> Points { get; set; } = new();
}

public sealed class DiagonalPoint
{
    [JsonPropertyName("station_x_m")]
    public double StationXM { get; set; }

    [JsonPropertyName("y_m")]
    public double YM { get; set; }

    [JsonPropertyName("z_m")]
    public double ZM { get; set; }

    [JsonPropertyName("s_m")]
    public double SM { get; set; }

    [JsonPropertyName("xyz")]
    public double[] Xyz { get; set; } = Array.Empty<double>();
}

public sealed class RablLinesBundle
{
    [JsonPropertyName("ok")]
    public bool Ok { get; set; }

    [JsonPropertyName("revision_id")]
    public string RevisionId { get; set; } = "";

    [JsonPropertyName("content_sha256")]
    public string ContentSha256 { get; set; } = "";

    [JsonPropertyName("contracted")]
    public bool Contracted { get; set; }

    [JsonPropertyName("x_scale")]
    public double XScale { get; set; }

    [JsonPropertyName("diagonal_names")]
    public List<string> DiagonalNames { get; set; } = new();

    [JsonPropertyName("stations")]
    public List<CurvePolyline> Stations { get; set; } = new();

    [JsonPropertyName("waterlines")]
    public List<CurvePolyline> Waterlines { get; set; } = new();

    [JsonPropertyName("buttocks")]
    public List<CurvePolyline> Buttocks { get; set; } = new();

    [JsonPropertyName("diagonals")]
    public List<DiagonalPolyline> Diagonals { get; set; } = new();

    [JsonPropertyName("hull_3dm")]
    public string? Hull3dm { get; set; }
}

public sealed class AcceptResult
{
    [JsonPropertyName("ok")]
    public bool Ok { get; set; }

    [JsonPropertyName("revision")]
    public RevisionManifest Revision { get; set; } = new();

    [JsonPropertyName("revision_id")]
    public string RevisionId { get; set; } = "";

    [JsonPropertyName("parent_revision_id")]
    public string? ParentRevisionId { get; set; }

    [JsonPropertyName("content_sha256")]
    public string ContentSha256 { get; set; } = "";
}

public sealed class CliErrorPayload
{
    [JsonPropertyName("ok")]
    public bool Ok { get; set; }

    [JsonPropertyName("error")]
    public string Error { get; set; } = "";

    [JsonPropertyName("error_type")]
    public string ErrorType { get; set; } = "";
}

public static class ContractJson
{
    public static readonly JsonSerializerOptions Options = new()
    {
        PropertyNameCaseInsensitive = false,
        ReadCommentHandling = JsonCommentHandling.Disallow,
        AllowTrailingCommas = false,
        DefaultIgnoreCondition = JsonIgnoreCondition.Never,
    };

    public static T Deserialize<T>(string json)
    {
        var value = JsonSerializer.Deserialize<T>(json, Options);
        if (value is null)
        {
            throw new InvalidOperationException($"JSON deserialized to null for {typeof(T).Name}.");
        }

        return value;
    }

    public static string Serialize<T>(T value) => JsonSerializer.Serialize(value, Options);
}
