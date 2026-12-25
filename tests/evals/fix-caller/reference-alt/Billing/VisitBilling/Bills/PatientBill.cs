namespace VisitBilling.Bills;

public static class PatientBill
{
    /// <summary>What the patient pays for a visit: the part their insurer doesn't.</summary>
    public static decimal Total(Visit visit) => VisitPricing.Charge(visit) * (1 - visit.Cover) * (visit.Status == VisitStatus.NoShow ? 0.5m : 1m);
}
