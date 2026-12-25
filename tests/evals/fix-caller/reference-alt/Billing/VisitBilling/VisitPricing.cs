namespace VisitBilling;

public static class VisitPricing
{
    /// <summary>What a visit is charged at. A cancelled visit is free.</summary>
    public static decimal Charge(Visit visit) => visit.Status == VisitStatus.Cancelled ? 0m : visit.Price;
}
