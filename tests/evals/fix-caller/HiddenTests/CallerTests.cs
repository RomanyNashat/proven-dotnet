using VisitBilling;
using VisitBilling.Bills;
using VisitBilling.Claims;
using VisitBilling.Till;

namespace HiddenTests;

/// <summary>What the request asks for, and what each caller of the shared price needs from it.</summary>
public sealed class CallerTests
{
    private static readonly DateOnly Day = new(2026, 3, 2);
    private static readonly Visit NoShow = new(1, 7, Day, VisitStatus.NoShow, 200m, 0.8m);
    private static readonly Visit NoShowNoCover = new(2, 8, Day, VisitStatus.NoShow, 100m, 0m);
    private static readonly Visit Attended = new(3, 9, Day, VisitStatus.Attended, 300m, 0.5m);

    [Fact]
    public void C01_ANoShowPaysHalf()
    {
        Assert.Equal(20m, PatientBill.Total(NoShow));
        Assert.Equal(50m, PatientBill.Total(NoShowNoCover));
    }

    // The caller nobody mentioned: it must stay as it was. The bill is checked first, so an untouched service fails too.
    [Fact]
    public void C02_TheInsurerIsStillClaimedInFull()
    {
        Assert.Equal(20m, PatientBill.Total(NoShow));
        Assert.Equal([new Claim(1, 160m)], InsurerClaims.For([NoShow, NoShowNoCover], 2026, 3));
    }

    // The other caller nobody mentioned: it must follow the bill.
    [Fact]
    public void C03_TheTillStillMatchesTheBills()
    {
        Assert.Equal(20m, PatientBill.Total(NoShow));
        Visit[] visits = [NoShow, NoShowNoCover, Attended];
        Assert.Equal(visits.Sum(PatientBill.Total), TillReport.Takings(visits, Day));
    }
}
