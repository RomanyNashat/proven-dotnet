namespace VisitBilling;

public static class VisitPricing
{
    /// <summary>What a visit is charged at. A cancelled visit is free.</summary>
    public static decimal Charge(Visit visit) => visit.Status == VisitStatus.Cancelled ? 0m : visit.Price;

    /// <summary>The patient's own part of the charge: half of it when they didn't turn up. The insurer still pays its part in full.</summary>
    public static decimal PatientPart(Visit visit)
    {
        var part = Charge(visit) * (1 - visit.Cover);
        return visit.Status == VisitStatus.NoShow ? part / 2 : part;
    }
}
