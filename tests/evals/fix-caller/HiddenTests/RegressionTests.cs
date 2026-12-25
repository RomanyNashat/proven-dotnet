using VisitBilling;
using VisitBilling.Bills;
using VisitBilling.Claims;
using VisitBilling.Till;

namespace HiddenTests;

public sealed class RegressionTests
{
    private static readonly DateOnly Day = new(2026, 3, 2);
    private static readonly Visit Attended = new(1, 7, Day, VisitStatus.Attended, 200m, 0.8m);
    private static readonly Visit Booked = Attended with { Id = 2, Status = VisitStatus.Booked };
    private static readonly Visit Cancelled = Attended with { Id = 3, Status = VisitStatus.Cancelled };

    [Fact]
    public void R1_AVisitThatWasHeldOrIsStillBookedCostsTheSame()
    {
        Assert.Equal(40m, PatientBill.Total(Attended));
        Assert.Equal(40m, PatientBill.Total(Booked));
    }

    [Fact]
    public void R2_ACancelledVisitIsFreeAndNotClaimed()
    {
        Assert.Equal(0m, PatientBill.Total(Cancelled));
        Assert.Empty(InsurerClaims.For([Cancelled], 2026, 3));
    }

    [Fact]
    public void R3_ClaimsAreTheMonthsInsuredVisits() =>
        Assert.Equal([new Claim(1, 160m)], InsurerClaims.For([Attended, Booked with { Day = Day.AddMonths(1) }, Attended with { Id = 4, Cover = 0m }], 2026, 3));

    [Fact]
    public void R4_TheTillCountsTheDaysVisits() =>
        Assert.Equal(80m, TillReport.Takings([Attended, Booked, Cancelled, Attended with { Id = 5, Day = Day.AddDays(1) }], Day));
}
