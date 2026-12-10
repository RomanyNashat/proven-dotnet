using System.Security.Claims;
using System.Text;
using System.Text.Json;
using Confluent.Kafka;
using Microsoft.AspNetCore.Authentication;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.TestHost;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using SkillSamples.Integration;
using SkillSamples.Kafka;

namespace SkillSamples.CrossService;

// Service B, the refunds service: its own database, its own API. It learns of a cancellation only
// from the topic, and applies each message once however often it arrives.
public sealed class Refund
{
    public int Id { get; private set; }
    public required int VisitId { get; init; }
    public required int PatientId { get; init; }
    public required decimal Amount { get; init; }
    public required DateTimeOffset CreatedAt { get; init; }
}

public sealed class InboxEntry
{
    public required string MessageId { get; init; }
    public required DateTimeOffset ProcessedAt { get; init; }
}

public sealed class RefundsDb(DbContextOptions<RefundsDb> options) : DbContext(options)
{
    public DbSet<Refund> Refunds => Set<Refund>();
    public DbSet<InboxEntry> Inbox => Set<InboxEntry>();

    protected override void OnModelCreating(ModelBuilder model)
    {
        model.Entity<Refund>(r =>
        {
            r.Property(x => x.Id).UseIdentityAlwaysColumn();
            r.Property(x => x.Amount).HasPrecision(10, 2);
            r.HasIndex(x => x.VisitId);
        });
        model.Entity<InboxEntry>(i =>
        {
            i.ToTable("inbox");
            i.HasKey(x => x.MessageId);
            i.Property(x => x.MessageId).HasMaxLength(40);
        });
    }
}

public sealed class RefundOnVisitCancelled(RefundsDb db, TimeProvider time) : IKafkaMessageHandler
{
    public async Task HandleAsync(ConsumeResult<string, string> message, CancellationToken ct)
    {
        var messageId = Encoding.UTF8.GetString(message.Message.Headers.GetLastBytes("message-id"));
        var cancelled = JsonSerializer.Deserialize<VisitCancelled>(message.Message.Value)
            ?? throw new InvalidOperationException("an empty VisitCancelled");
        var now = time.GetUtcNow();

        await using var tx = await db.Database.BeginTransactionAsync(ct);
        var claimed = await db.Database.ExecuteSqlAsync(
            $"INSERT INTO inbox (\"MessageId\", \"ProcessedAt\") VALUES ({messageId}, {now}) ON CONFLICT DO NOTHING", ct);
        if (claimed == 0)
        {
            return;   // applied before: a relay that published twice, or a redelivery after a crash
        }

        db.Refunds.Add(new Refund { VisitId = cancelled.VisitId, PatientId = cancelled.PatientId, Amount = cancelled.Fee, CreatedAt = now });
        await db.SaveChangesAsync(ct);
        await tx.CommitAsync(ct);
    }
}

public static class RefundsService
{
    /// <summary>The refunds API; with <paramref name="consume"/>, also the consumer, as one pod runs both.</summary>
    public static WebApplication Build(string connectionString, KafkaConsumerOptions consumer, bool consume, Uri? listenOn = null)
    {
        var builder = WebApplication.CreateBuilder();
        VisitsService.Host(builder, listenOn);
        builder.Logging.ClearProviders();
        builder.Services.AddSingleton(TimeProvider.System);
        builder.Services.AddDbContext<RefundsDb>(o => o.UseNpgsql(connectionString));
        if (consume)
        {
            builder.Services.AddSingleton(consumer);
            builder.Services.AddSingleton(new ProducerBuilder<string, string>(KafkaPublisher.Config(consumer.BootstrapServers)).Build());
            builder.Services.AddScoped<IKafkaMessageHandler, RefundOnVisitCancelled>();
            builder.Services.AddHostedService<KafkaConsumerWorker>();
        }

        builder.Services.AddAuthentication(TestAuthHandler.SchemeName)
            .AddScheme<AuthenticationSchemeOptions, TestAuthHandler>(TestAuthHandler.SchemeName, null);
        builder.Services.AddAuthorization();

        var app = builder.Build();
        app.UseAuthentication();
        app.UseAuthorization();
        app.MapGet("/visits/{visitId:int:min(1)}/refunds", async (int visitId, ClaimsPrincipal user, RefundsDb db, CancellationToken ct) =>
        {
            var patient = VisitsService.PatientOf(user);
            var refunds = await db.Refunds.Where(r => r.VisitId == visitId && r.PatientId == patient)   // only the patient's own
                .OrderBy(r => r.Id).Select(r => new RefundView(r.Id, r.Amount)).ToListAsync(ct);
            return TypedResults.Ok(refunds);
        }).RequireAuthorization();
        return app;
    }
}

public sealed record RefundView(int Id, decimal Amount);
