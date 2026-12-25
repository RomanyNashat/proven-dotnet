namespace VisitBilling.Claims;

public sealed record Claim(int VisitId, decimal Amount);

public static class InsurerClaims
{
    /// <summary>
    /// The month's claims. The insurers' contract pays their part of the visit's price for every visit the clinic
    /// held a slot for, whether the patient came or not.
    /// </summary>
    public static IReadOnlyList<Claim> For(IEnumerable<Visit> visits, int year, int month) =>
    [
        .. visits
            .Where(v => v.Day.Year == year && v.Day.Month == month && v.Cover > 0 && v.Status != VisitStatus.Cancelled)
            .Select(v => new Claim(v.Id, VisitPricing.Charge(v) * v.Cover)),
    ];
}
