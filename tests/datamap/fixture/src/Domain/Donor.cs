namespace Donors.Domain;

public sealed class Donor
{
    public int Id { get; private set; }
    public string NationalId { get; private set; } = "";
    public string Mobile { get; private set; } = "";
    public string FullName { get; private set; } = "";
    public DateOnly DateOfBirth { get; private set; }
    public string BloodType { get; private set; } = "";
    public string City { get; private set; } = "";
}
