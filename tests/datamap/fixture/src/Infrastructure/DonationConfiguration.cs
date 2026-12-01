namespace Donors.Infrastructure;

internal sealed class DonationConfiguration : IEntityTypeConfiguration<Donation>
{
    public void Configure(EntityTypeBuilder<Donation> builder) => builder.ToTable("Donation");
}
