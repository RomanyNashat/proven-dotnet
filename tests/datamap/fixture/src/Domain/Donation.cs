namespace Donors.Domain;

public sealed class Donation
{
    public int Id { get; private set; }
    public int DonorId { get; private set; }
    public string BloodType { get; private set; } = "";
    public DateTime CreatedAt { get; private set; }
}
