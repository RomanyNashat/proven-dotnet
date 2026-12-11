using System.Transactions;
using Dapper;
using Microsoft.Data.SqlClient;
using Microsoft.EntityFrameworkCore;
using SkillSamples.Production;
using Xunit;

namespace SkillSamples.MsSql;

// A TransactionScope that opens a second SQL Server connection is promoted to a distributed transaction,
// which .NET doesn't run on Linux. Code that writes with EF and with Dapper in one scope opens two:
// always when the strings differ (EF Core 10 adds its own Application Name to a string that has none),
// and sometimes even when they match, because SqlClient doesn't promise to hand the second open the
// connection the transaction already holds. The write that stays local opens EF's connection once and
// gives the same one to Dapper.
public sealed class SharedTransactionTests(SqlDatabase database) : IClassFixture<SqlDatabase>
{
    private sealed class Visit
    {
        public int Id { get; set; }
        public required string Note { get; set; }
    }

    private sealed class VisitsContext(DbContextOptions<VisitsContext> options) : DbContext(options)
    {
        public DbSet<Visit> Visits => Set<Visit>();

        protected override void OnModelCreating(ModelBuilder model) =>
            model.Entity<Visit>(visit =>
            {
                visit.ToTable("Visit");
                visit.Property(v => v.Note).HasMaxLength(100);
            });
    }

    private async Task CreateTablesAsync() => await database.ExecuteAsync("""
        IF OBJECT_ID('Visit') IS NULL CREATE TABLE Visit (Id int IDENTITY PRIMARY KEY, Note nvarchar(100) NOT NULL);
        IF OBJECT_ID('VisitAudit') IS NULL CREATE TABLE VisitAudit (Id int IDENTITY PRIMARY KEY, VisitId int NOT NULL);
        """);

    // The service's write: the visit through EF, its audit row through Dapper, both or neither, on one
    // connection. EF leaves a connection it didn't open itself open after SaveChanges.
    private static async Task BookAsync(string setting, string note)
    {
        using var scope = new TransactionScope(TransactionScopeAsyncFlowOption.Enabled);
        await using (var context = new VisitsContext(new DbContextOptionsBuilder<VisitsContext>().UseSqlServer(setting).Options))
        {
            await context.Database.OpenConnectionAsync();
            var visit = new Visit { Note = note };
            context.Visits.Add(visit);
            await context.SaveChangesAsync();
            var connection = context.Database.GetDbConnection();
            await connection.ExecuteAsync("INSERT INTO VisitAudit (VisitId) VALUES (@Id)", new { visit.Id });
        }
        scope.Complete();
    }

    // The same write as it is often first written: Dapper opens its own connection from the setting.
    private static async Task BookOnTwoConnectionsAsync(string setting, string note)
    {
        using var scope = new TransactionScope(TransactionScopeAsyncFlowOption.Enabled);
        await using (var context = new VisitsContext(new DbContextOptionsBuilder<VisitsContext>().UseSqlServer(setting).Options))
        {
            var visit = new Visit { Note = note };
            context.Visits.Add(visit);
            await context.SaveChangesAsync();
            await using var connection = new SqlConnection(setting);
            await connection.ExecuteAsync("INSERT INTO VisitAudit (VisitId) VALUES (@Id)", new { visit.Id });
        }
        scope.Complete();
    }

    [Fact]
    public async Task Trap_NoApplicationName_EfAndDapperOnTwoConnections_NeedADistributedTransaction()
    {
        await CreateTablesAsync();

        var booking = await Record.ExceptionAsync(() => BookOnTwoConnectionsAsync(database.ConnectionString, "no name"));

        Assert.NotNull(booking);
        Assert.Contains("distributed", booking.ToString(), StringComparison.OrdinalIgnoreCase);
        Assert.Equal(0, await database.ScalarAsync<int>("SELECT COUNT(*) FROM Visit WHERE Note = 'no name'"));
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Story)]
    public async Task Story_TheSettingNamesTheService_SoEfAndDapperShareOneConnection()
    {
        // Given: the connection string setting names the service, as the upgrade skill says
        await CreateTablesAsync();
        var setting = new SqlConnectionStringBuilder(database.ConnectionString) { ApplicationName = "visits-api" }.ConnectionString;

        // When: a visit is booked with its audit row in one scope, on EF's one connection, on EF Core 10
        await BookAsync(setting, "named");

        // Then: both rows are there, in one local transaction
        Assert.Equal(1, await database.ScalarAsync<int>("SELECT COUNT(*) FROM Visit WHERE Note = 'named'"));
        Assert.Equal(1, await database.ScalarAsync<int>(
            "SELECT COUNT(*) FROM VisitAudit a JOIN Visit v ON v.Id = a.VisitId WHERE v.Note = 'named'"));
    }

    [Fact]
    [Trait(ProductionConditions.Trait, ProductionConditions.Story)]
    public async Task Story_ThePoolHandsDapperAnotherConnection_TheBookingStillStaysLocal()
    {
        // Given: a pool that doesn't hand the transaction's connection back. SqlClient doesn't promise it
        // does, and under load it sometimes doesn't; with pooling off it never does
        await CreateTablesAsync();
        var setting = new SqlConnectionStringBuilder(database.ConnectionString) { ApplicationName = "visits-api", Pooling = false }.ConnectionString;

        // When: a visit is booked with its audit row in one scope
        await BookAsync(setting, "unpooled");

        // Then: both rows are there, without a distributed transaction
        Assert.Equal(1, await database.ScalarAsync<int>(
            "SELECT COUNT(*) FROM VisitAudit a JOIN Visit v ON v.Id = a.VisitId WHERE v.Note = 'unpooled'"));
    }
}
