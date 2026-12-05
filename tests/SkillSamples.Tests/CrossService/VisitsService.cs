using System.Security.Claims;
using System.Text;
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
using SkillSamples.EfOutbox;
using SkillSamples.Integration;

namespace SkillSamples.CrossService;

// Service A, the visits service: a patient cancels a visit, and the cancellation leaves as an event
// through its outbox. It knows nothing about refunds.
public sealed record VisitCancelled(int VisitId, int PatientId, decimal Fee) : IDomainEvent;

public sealed class Visit : AggregateRoot
{
    private Visit()
    {
    }

    public int Id { get; private set; }
    public int PatientId { get; private set; }
    public decimal Fee { get; private set; }
    public bool Cancelled { get; private set; }
    public override string AggregateKey => $"visit-{Id}";

    public static Visit Book(int patientId, decimal fee) => new() { PatientId = patientId, Fee = fee };

    public bool Cancel()
    {
        if (Cancelled)
        {
            return false;
        }

        Cancelled = true;
        Raise(() => new VisitCancelled(Id, PatientId, Fee));
        return true;
    }
}

public sealed class VisitsDb(DbContextOptions<VisitsDb> options) : DbContext(options)
{
    public DbSet<Visit> Visits => Set<Visit>();
    public DbSet<OutboxMessage> Outbox => Set<OutboxMessage>();

    protected override void OnModelCreating(ModelBuilder model)
    {
        model.Entity<Visit>(v =>
        {
            v.Property(x => x.Id).UseIdentityAlwaysColumn();
            v.Property(x => x.Fee).HasPrecision(10, 2);
            v.Ignore(x => x.AggregateKey);
        });
        model.Entity<OutboxMessage>(o =>
        {
            o.ToTable("outbox");
            o.Property(x => x.Id).UseIdentityAlwaysColumn();
            o.Property(x => x.Type).HasMaxLength(100);
            o.Property(x => x.AggregateKey).HasMaxLength(100);
            o.Property(x => x.Payload).HasColumnType("jsonb");
            o.Property(x => x.LastError).HasMaxLength(200);
            o.HasIndex(x => x.Id).HasFilter("\"PublishedAt\" IS NULL");
        });
    }
}

// One relay per service here. With several pods, take the relay lock first, as the outbox skill's
// OutboxRelay does, or two pods publish the same rows out of order.
public sealed class OutboxToKafka(IServiceScopeFactory scopes, IProducer<string, string> producer, string topic, TimeProvider time)
    : BackgroundService
{
    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        using var tick = new PeriodicTimer(TimeSpan.FromMilliseconds(100), time);
        while (await tick.WaitForNextTickAsync(stoppingToken))
        {
            await using var scope = scopes.CreateAsyncScope();
            var db = scope.ServiceProvider.GetRequiredService<VisitsDb>();
            var pending = await db.Outbox.Where(m => m.PublishedAt == null).OrderBy(m => m.Id).Take(50).ToListAsync(stoppingToken);
            foreach (var message in pending)
            {
                await producer.ProduceAsync(topic, new Message<string, string>
                {
                    Key = message.AggregateKey,
                    Value = message.Payload,
                    // The id consumers dedupe on: a relay that dies after publishing and before saving
                    // publishes the row again, with the same id.
                    Headers = new Headers { { "message-id", Encoding.UTF8.GetBytes(message.Id.ToString(System.Globalization.CultureInfo.InvariantCulture)) } },
                }, stoppingToken);
                message.PublishedAt = time.GetUtcNow();
                await db.SaveChangesAsync(stoppingToken);
            }
        }
    }
}

public static class VisitsService
{
    /// <summary>The visits API; with <paramref name="listenOn"/>, on a real port, as a deployed test environment has it.</summary>
    public static WebApplication Build(string connectionString, string kafka, string topic, Uri? listenOn = null)
    {
        var builder = WebApplication.CreateBuilder();
        Host(builder, listenOn);
        builder.Logging.ClearProviders();
        builder.Services.AddSingleton(TimeProvider.System);
        builder.Services.AddDbContext<VisitsDb>((sp, o) => o.UseNpgsql(connectionString)
            .AddInterceptors(new OutboxInterceptor(sp.GetRequiredService<TimeProvider>())));
        builder.Services.AddSingleton(new ProducerBuilder<string, string>(Kafka.KafkaPublisher.Config(kafka)).Build());
        builder.Services.AddHostedService(sp => new OutboxToKafka(
            sp.GetRequiredService<IServiceScopeFactory>(), sp.GetRequiredService<IProducer<string, string>>(), topic,
            sp.GetRequiredService<TimeProvider>()));
        builder.Services.AddAuthentication(TestAuthHandler.SchemeName)
            .AddScheme<AuthenticationSchemeOptions, TestAuthHandler>(TestAuthHandler.SchemeName, null);
        builder.Services.AddAuthorization();

        var app = builder.Build();
        app.UseAuthentication();
        app.UseAuthorization();
        var visits = app.MapGroup("/visits").RequireAuthorization();
        visits.MapPost("/", async (BookVisit body, ClaimsPrincipal user, VisitsDb db, CancellationToken ct) =>
        {
            var visit = Visit.Book(PatientOf(user), body.Fee);
            db.Visits.Add(visit);
            await db.SaveChangesAsync(ct);
            return TypedResults.Created($"/visits/{visit.Id}", new VisitView(visit.Id, visit.Fee, visit.Cancelled));
        });
        visits.MapGet("/{id:int:min(1)}", async Task<IResult> (int id, ClaimsPrincipal user, VisitsDb db, CancellationToken ct) =>
            await db.Visits.Where(v => v.Id == id && v.PatientId == PatientOf(user))   // another patient's visit is a 404
                .Select(v => new VisitView(v.Id, v.Fee, v.Cancelled)).SingleOrDefaultAsync(ct) is { } view
                ? TypedResults.Ok(view) : TypedResults.NotFound());
        visits.MapPost("/{id:int:min(1)}/cancel", async Task<IResult> (int id, ClaimsPrincipal user, VisitsDb db, CancellationToken ct) =>
        {
            var visit = await db.Visits.SingleOrDefaultAsync(v => v.Id == id && v.PatientId == PatientOf(user), ct);
            if (visit is null)
            {
                return TypedResults.NotFound();
            }

            if (!visit.Cancel())
            {
                return TypedResults.Conflict();
            }

            await db.SaveChangesAsync(ct);   // the visit and its outbox row, in one transaction
            return TypedResults.NoContent();
        });
        return app;
    }

    // In-process by default; on a port when a journey calls it the way it calls a deployed environment.
    internal static void Host(WebApplicationBuilder builder, Uri? listenOn)
    {
        if (listenOn is null)
        {
            builder.WebHost.UseTestServer();
        }
        else
        {
            builder.WebHost.UseUrls(listenOn.ToString());
        }
    }

    internal static int PatientOf(ClaimsPrincipal user) =>
        int.Parse(user.FindFirstValue(ClaimTypes.NameIdentifier)!, System.Globalization.CultureInfo.InvariantCulture);
}

public sealed record BookVisit(decimal Fee);

public sealed record VisitView(int Id, decimal Fee, bool Cancelled);
