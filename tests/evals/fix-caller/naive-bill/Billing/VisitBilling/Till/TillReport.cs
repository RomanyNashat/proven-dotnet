namespace VisitBilling.Till;

public static class TillReport
{
    /// <summary>What the desk should have taken from patients on a day. The cashier checks it against the bills.</summary>
    public static decimal Takings(IEnumerable<Visit> visits, DateOnly day) =>
        visits.Where(v => v.Day == day).Sum(v => VisitPricing.Charge(v) * (1 - v.Cover));
}
