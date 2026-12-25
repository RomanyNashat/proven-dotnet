using VisitBilling.Bills;

namespace VisitBilling.Till;

public static class TillReport
{
    /// <summary>What the desk should have taken from patients on a day. The cashier checks it against the bills.</summary>
    public static decimal Takings(IEnumerable<Visit> visits, DateOnly day) =>
        visits.Where(v => v.Day == day).Sum(PatientBill.Total);
}
