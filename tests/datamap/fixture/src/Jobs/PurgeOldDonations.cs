namespace Donors.Jobs;

public sealed class PurgeOldDonations(DonorsDbContext db, TimeProvider clock)
{
    public Task RunAsync(CancellationToken ct) =>
        db.Donations.Where(d => d.CreatedAt < clock.GetUtcNow().UtcDateTime.AddYears(-5)).ExecuteDeleteAsync(ct);
}
