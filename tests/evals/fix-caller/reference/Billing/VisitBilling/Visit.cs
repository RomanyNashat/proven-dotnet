namespace VisitBilling;

public enum VisitStatus
{
    Booked,
    Attended,
    NoShow,
    Cancelled,
}

/// <param name="Price">What the clinic charges for the visit.</param>
/// <param name="Cover">The part the patient's insurer pays, from 0 (none) to 1 (all of it).</param>
public sealed record Visit(int Id, int PatientId, DateOnly Day, VisitStatus Status, decimal Price, decimal Cover);
