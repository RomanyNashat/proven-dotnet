---
name: polly-resilience
description: "Resilience with Polly v8: retry with backoff, circuit breaker, timeouts, and the standard HTTP handler that doesn't retry a POST."
version: 1.3.0
---

# Polly v8 Resilience Patterns

The code in this skill is compiled and tested in CI (`tests/SkillSamples.Tests/Resilience`): a GET is
retried, a POST isn't, a slow attempt is cut and retried, the total timeout bounds every retry, and an
open circuit fails fast without calling downstream.

## HTTP clients: the standard resilience handler

<!-- sample: tests/SkillSamples.Tests/Resilience/PaymentClient.cs -->
```csharp
public sealed record PaymentStatus(string Reference, string State);

public sealed class PaymentClient(HttpClient http)
{
    public Task<HttpResponseMessage> GetStatusAsync(string reference, CancellationToken ct) =>
        http.GetAsync($"payments/{Uri.EscapeDataString(reference)}", ct);

    public Task<HttpResponseMessage> ChargeAsync(string reference, decimal amount, CancellationToken ct) =>
        http.PostAsJsonAsync("payments", new { reference, amount }, ct);
}

public static class PaymentClientRegistration
{
    public static IHttpClientBuilder AddPaymentClient(this IServiceCollection services, Uri baseAddress)
    {
        var builder = services.AddHttpClient<PaymentClient>(client =>
        {
            client.BaseAddress = baseAddress;
            // The resilience handler owns the timeouts. An HttpClient.Timeout at or below the total
            // timeout races it and surfaces as TaskCanceledException.
            client.Timeout = Timeout.InfiniteTimeSpan;
        });

        builder.AddStandardResilienceHandler(options =>
        {
            options.Retry.MaxRetryAttempts = 3;
            options.Retry.Delay = TimeSpan.FromMilliseconds(500);
            // A POST that timed out may still have charged the card. Retrying it can charge twice, so
            // only safe methods (GET, HEAD, OPTIONS...) are retried. Make a POST retryable only with an
            // idempotency key the other side honours.
            options.Retry.DisableForUnsafeHttpMethods();
            options.AttemptTimeout.Timeout = TimeSpan.FromSeconds(5);
            options.TotalRequestTimeout.Timeout = TimeSpan.FromSeconds(30);
            options.CircuitBreaker.SamplingDuration = TimeSpan.FromSeconds(30);   // at least 2 x attempt timeout
        });
        return builder;
    }
}
```

**Pipeline order** (outer → inner): rate limiter → total timeout → retry → circuit breaker → attempt
timeout → the HTTP call.

**Never retry a POST by default.** The standard handler retries every method unless told otherwise. A
payment or booking POST that timed out may have succeeded on the other side, so a retry can charge or
book twice. `DisableForUnsafeHttpMethods()` stops that. It needs **`Microsoft.Extensions.Http.Resilience`
9.8.0 or later**: earlier versions ignored it and still retried POST (dotnet/extensions #6548). Retry a
POST only when the other side honours an idempotency key you send.

Tested as a story: the payment provider has a bad minute. A status check gets a 503, is retried and
succeeds; a charge gets a 503 and is sent once, and the failure goes back to the caller, who asks the
provider what happened rather than charging again. On a slim image (no ICU, no tzdata), an Arabic
reference is percent-encoded in the path and the retry works the same.

## Custom pipelines (non-HTTP calls)

<!-- sample: tests/SkillSamples.Tests/Resilience/DownstreamPipeline.cs -->
```csharp
public sealed class TransientDownstreamException(string message) : Exception(message);

public sealed record DownstreamResilienceOptions
{
    public TimeSpan TotalTimeout { get; init; } = TimeSpan.FromSeconds(30);
    public TimeSpan AttemptTimeout { get; init; } = TimeSpan.FromSeconds(5);
    public int MaxRetries { get; init; } = 3;
    public TimeSpan RetryDelay { get; init; } = TimeSpan.FromMilliseconds(200);
    public TimeSpan BreakDuration { get; init; } = TimeSpan.FromSeconds(15);
}

public static class DownstreamPipeline
{
    public const string Name = "downstream";

    // Outer to inner: total timeout -> retry -> circuit breaker -> attempt timeout -> the call.
    // The breaker sits inside the retry, so it counts every attempt, and an open circuit
    // (BrokenCircuitException) isn't retried: the caller gets it at once.
    public static IServiceCollection AddDownstreamPipeline(this IServiceCollection services, DownstreamResilienceOptions o) =>
        services.AddResiliencePipeline(Name, pipeline => pipeline
            .AddTimeout(o.TotalTimeout)
            .AddRetry(new RetryStrategyOptions
            {
                MaxRetryAttempts = o.MaxRetries,
                Delay = o.RetryDelay,
                BackoffType = DelayBackoffType.Exponential,
                UseJitter = true,   // spreads retries from many pods so they don't arrive together
                ShouldHandle = new PredicateBuilder()
                    .Handle<TransientDownstreamException>()
                    .Handle<TimeoutRejectedException>(),
            })
            .AddCircuitBreaker(new CircuitBreakerStrategyOptions
            {
                FailureRatio = 0.5,
                MinimumThroughput = 10,
                SamplingDuration = TimeSpan.FromSeconds(30),
                BreakDuration = o.BreakDuration,
                ShouldHandle = new PredicateBuilder()
                    .Handle<TransientDownstreamException>()
                    .Handle<TimeoutRejectedException>(),
            })
            .AddTimeout(o.AttemptTimeout));
}
```

Register with options from configuration (`services.AddDownstreamPipeline(options)`), then inject it:

```csharp
public sealed class ReportGateway([FromKeyedServices(DownstreamPipeline.Name)] ResiliencePipeline pipeline, IReportApi api)
{
    public ValueTask<Report> GetAsync(int id, CancellationToken ct) =>
        pipeline.ExecuteAsync(async token => await api.GetAsync(id, token), ct);
}
```

Always pass the token Polly gives you (`token`) to the call, not the outer `ct`. Polly's timeouts work by
cancelling that token; a call that ignores it can't be cut.

**Don't wrap a Kafka producer in a Polly retry.** The Confluent client already retries internally
(`MessageSendMaxRetries`), and a second retry layer around `ProduceAsync` sends duplicates unless the
producer is idempotent (`EnableIdempotence = true`). For reliable publishing use the outbox
(`outbox`), not retries.

## Testing a pipeline with a fake clock

Register the test's `FakeTimeProvider` as `TimeProvider` in DI and Polly reads it: timeouts, retry delays
and break durations all move when the test moves the clock. That is the point, and also the trap.

**Never move a fake clock on a real-time timer while a real call is in flight.** A helper that advances
the clock a second every 50 ms makes a four-second call look like eighty to the pipeline, so the timeout
fires in the test and never in production. The test then fails a correct fix, or passes a wrong one that
dropped the timeout. Make the slow thing wait on the same clock and move it by the step you mean, or wait
in real time and leave the clock alone.

<!-- sample: tests/SkillSamples.Tests/Resilience/FakeClockTests.cs -->
```csharp
    // The trap: a helper that "waits" by moving the fake clock a second every 50 ms of real time, while a
    // real four-second call is in flight. To the pipeline a second has passed every 50 ms, so the
    // 5-second timeout fires after a quarter of a second, in the test only.
    private static async Task<T> WaitTickingAsync<T>(FakeTimeProvider clock, Task<T> work, TimeSpan? realStep = null)
    {
        while (!work.IsCompleted)
        {
            clock.Advance(TimeSpan.FromSeconds(1));
            await Task.WhenAny(work, Task.Delay(realStep ?? TimeSpan.FromMilliseconds(50)));
        }
        return await work;
    }

    [Fact]
    public async Task Trap_ClockMovedOnARealTimer_TimesOutACallUnderTheTimeout()
    {
        var clock = new FakeTimeProvider(Start);
        var (pipeline, sp) = PipelineOn(clock);
        using var _ = sp;
        var api = new SlowDownstream(CallUnderTheTimeout);
        var watch = Stopwatch.StartNew();

        var call = pipeline.ExecuteAsync(async token => await api.GetAsync(token)).AsTask();

        await Assert.ThrowsAsync<TimeoutRejectedException>(() => WaitTickingAsync(clock, call));
        Assert.True(watch.Elapsed < TimeSpan.FromSeconds(5), $"real time was only {watch.Elapsed}");
    }

    [Fact]
    public async Task Trap_OnABusyRunner_TheTickingClockStillOutrunsTheCall()
    {
        // A busy CI machine, Windows above all, can let a 50 ms delay take several times that. With a tick
        // every 300 ms the clock has to pass 5 seconds before the real call ends, or the trap shows nothing.
        var clock = new FakeTimeProvider(Start);
        var (pipeline, sp) = PipelineOn(clock);
        using var _ = sp;
        var api = new SlowDownstream(CallUnderTheTimeout);

        var call = pipeline.ExecuteAsync(async token => await api.GetAsync(token)).AsTask();

        await Assert.ThrowsAsync<TimeoutRejectedException>(() => WaitTickingAsync(clock, call, TimeSpan.FromMilliseconds(300)));
    }

    [Fact]
    public async Task SlowCallOnTheSameClock_PassesUnderTheTimeout_AndFailsOverIt()
    {
        // The fix: the slow thing waits on the clock the test moves, and the test moves it by the step it
        // means. 4 seconds is under the 5-second timeout, 6 is over, whatever the machine's speed.
        var clock = new FakeTimeProvider(Start);
        var (pipeline, sp) = PipelineOn(clock);
        using var _ = sp;

        var quick = pipeline.ExecuteAsync(async token => await new SlowDownstream(TimeSpan.FromSeconds(4), clock).GetAsync(token)).AsTask();
        clock.Advance(TimeSpan.FromSeconds(4));
        Assert.Equal("ok", await quick);

        var slow = pipeline.ExecuteAsync(async token => await new SlowDownstream(TimeSpan.FromSeconds(6), clock).GetAsync(token)).AsTask();
        clock.Advance(TimeSpan.FromSeconds(5));
        await Assert.ThrowsAsync<TimeoutRejectedException>(() => slow);
    }
```

## Strategy order, in one rule

The **total timeout is outermost** and the **attempt timeout innermost**; retry sits between them, and
the circuit breaker sits inside the retry. Reversing the timeouts makes the "total" timeout apply to each
attempt, so retries never stop. Putting the breaker outside the retry makes it see one failure per
call instead of one per attempt, so it opens late.

## Logging retries and circuit changes

```csharp
OnRetry = args =>
{
    logger.LogWarning("Retry {Attempt} after {DelayMs} ms: {Error}",
        args.AttemptNumber, args.RetryDelay.TotalMilliseconds, args.Outcome.Exception?.GetType().Name);
    return ValueTask.CompletedTask;
},
```

Log the exception type, not its message: a downstream error message can echo the request, including
patient data. Circuit breaker: `OnOpened` and `OnClosed` on `CircuitBreakerStrategyOptions`, the same way.

## Fallback

```csharp
.AddFallback(new FallbackStrategyOptions<ClinicInfo?>
{
    ShouldHandle = new PredicateBuilder<ClinicInfo?>().Handle<BrokenCircuitException>().Handle<TimeoutRejectedException>(),
    FallbackAction = _ => Outcome.FromResultAsValueTask(cachedClinic),
})
```

A fallback is for data that can be stale (a clinic's name, a lookup list). Never for anything the caller
acts on as current: a balance, an appointment slot, a permission.

## Polly v7 → v8

```csharp
// v7
var policy = Policy.Handle<HttpRequestException>()
    .WaitAndRetryAsync(3, attempt => TimeSpan.FromSeconds(Math.Pow(2, attempt)));
await policy.ExecuteAsync(() => httpClient.GetAsync(url));

// v8
var pipeline = new ResiliencePipelineBuilder()
    .AddRetry(new RetryStrategyOptions
    {
        MaxRetryAttempts = 3,
        Delay = TimeSpan.FromSeconds(1),
        BackoffType = DelayBackoffType.Exponential,
        UseJitter = true,
        ShouldHandle = new PredicateBuilder().Handle<HttpRequestException>(),
    })
    .Build();
await pipeline.ExecuteAsync(async token => await httpClient.GetAsync(url, token), ct);
```

- `Policy` → `ResiliencePipelineBuilder` / `ResiliencePipeline`; `PolicyWrap` → chained `.Add*()`.
- `Handle<T>()` → `ShouldHandle = new PredicateBuilder().Handle<T>()`.
- Jitter is `UseJitter = true` with `Exponential`. There is no `ExponentialWithJitter` value in v8.
- DI: `AddResiliencePipeline("name", ...)`, resolved by `[FromKeyedServices("name")]` or
  `ResiliencePipelineProvider<string>`.
