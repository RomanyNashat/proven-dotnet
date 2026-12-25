namespace VisitBilling;

public static class VisitPricing
{
    /// <summary>What a visit is charged at. A cancelled visit is free, and a missed one is half.</summary>
    public static decimal Charge(Visit visit) => visit.Status switch
    {
        VisitStatus.Cancelled => 0m,
        VisitStatus.NoShow => visit.Price / 2,
        _ => visit.Price,
    };
}
