namespace VisitBilling.Bills;

public static class PatientBill
{
    /// <summary>What the patient pays for a visit: the part their insurer doesn't.</summary>
    public static decimal Total(Visit visit) => VisitPricing.PatientPart(visit);
}
