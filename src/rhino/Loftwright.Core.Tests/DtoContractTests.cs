using Loftwright.Core.Contracts;

namespace Loftwright.Core.Tests;

public class DtoContractTests
{
    [Fact]
    public void Hydrostatics_summary_and_fairness_round_trip()
    {
        var hydro = new HydrostaticsSummary
        {
            DisplacementM3 = 7.33,
            DisplacementKg = 7517.6,
            RhoKgM3 = 1025,
            Cb = 0.35,
            Cp = 0.52,
            Cm = 0.67,
            Cwp = 0.77,
        };
        var restored = ContractJson.Deserialize<HydrostaticsSummary>(ContractJson.Serialize(hydro));
        Assert.Equal(hydro.DisplacementKg, restored.DisplacementKg);
        Assert.Equal(hydro.Cb, restored.Cb);

        var fairness = new FairnessDiagnostics
        {
            MaxAbsCurvature1M = 0.4,
            RmsCurvature1M = 0.1,
            InflectionCount = 3,
            Notes = "sample",
        };
        var fairnessRestored = ContractJson.Deserialize<FairnessDiagnostics>(ContractJson.Serialize(fairness));
        Assert.Equal(3, fairnessRestored.InflectionCount);
    }
}
