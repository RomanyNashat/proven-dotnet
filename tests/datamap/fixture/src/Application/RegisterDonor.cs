namespace Donors.Application;

public sealed class RegisterDonor(IDistributedCache cache, IProducer<int, string> producer, ILogger<RegisterDonor> logger)
{
    public async Task HandleAsync(Donor donor, CancellationToken ct)
    {
        logger.LogInformation("Registered donor {NationalId} from {City}", donor.NationalId, donor.City);
        await cache.SetStringAsync($"donor:{donor.Id}", JsonSerializer.Serialize(new { donor.FullName, donor.Mobile }),
            new DistributedCacheEntryOptions { AbsoluteExpirationRelativeToNow = TimeSpan.FromMinutes(30) }, ct);
        await producer.ProduceAsync("donor-registered", new Message<int, string>
        {
            Key = donor.Id,
            Value = JsonSerializer.Serialize(new DonorRegistered(donor.Id, donor.Mobile)),
        }, ct);
    }
}
