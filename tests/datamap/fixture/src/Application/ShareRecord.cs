namespace Donors.Application;

public sealed class ShareRecord(IConsentStore consents, HospitalClient hospital)
{
    public async Task<bool> ShareAsync(Donor donor, int hospitalId, CancellationToken ct)
    {
        if (!await consents.HasConsentAsync(donor.Id, ConsentPurpose.ShareWithHospital, ct))
            return false;
        await hospital.PostAsJsonAsync("records", new { donor.NationalId, donor.BloodType }, ct);
        return true;
    }

    public async Task NotifyAsync(Donor donor, CancellationToken ct)
    {
        // A send with no consent check in this method: the map should say so.
        await hospital.PostAsJsonAsync("notify", new { donor.Mobile, donor.FullName }, ct);
    }
}
