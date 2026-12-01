namespace Donors.Infrastructure;

public sealed class DonorsDbContext(DbContextOptions<DonorsDbContext> options) : DbContext(options)
{
    public DbSet<Donor> Donors => Set<Donor>();
    public DbSet<Donation> Donations => Set<Donation>();
}
