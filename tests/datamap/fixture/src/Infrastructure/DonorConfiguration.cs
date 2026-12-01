namespace Donors.Infrastructure;

internal sealed class DonorConfiguration : IEntityTypeConfiguration<Donor>
{
    public void Configure(EntityTypeBuilder<Donor> builder)
    {
        builder.ToTable("Donor");
        builder.Property(x => x.NationalId).HasMaxLength(10);
        builder.Property(x => x.Mobile).HasMaxLength(15);
    }
}
