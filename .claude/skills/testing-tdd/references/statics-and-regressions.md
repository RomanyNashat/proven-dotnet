# testing-tdd: statics and finding the commit that broke it

Part of the `testing-tdd` skill, kept here so the skill itself stays whole after a compact.

## Code a test can't control: statics

A static call reaches the clock, the disk or the network, and no test can set it. Before writing tests
for existing code, find them. It's a symbol question: `find_references` in `proven-roslyn` on
`System.DateTime.UtcNow` lists the real calls, not comments or a `UtcNowish` helper. Text search is the
fallback when the server isn't loaded.

| Static | Why the test can't control it | The seam |
|---|---|---|
| `DateTime.Now`/`UtcNow`/`Today`, `DateTimeOffset.UtcNow`, `Stopwatch` | the real clock | inject `TimeProvider`; `time.GetUtcNow()`, `time.GetTimestamp()` and `GetElapsedTime`; `FakeTimeProvider` in tests |
| `Task.Delay(x)`, `Thread.Sleep`, a `PeriodicTimer` without a provider | real waiting | `Task.Delay(x, time)`, `new PeriodicTimer(x, time)` |
| `Random.Shared`, `new Random()` | unseeded | inject `Random`; seed it in tests |
| `Guid.NewGuid()`, `Guid.CreateVersion7()` | new every run | usually fine: assert the shape, not the value. When the value matters (an idempotency key), take it as a parameter |
| `Environment.GetEnvironmentVariable` | process-wide | `IOptions<T>` bound from configuration |
| `File.*`, `Directory.*` | the real disk | a small interface for what the code does with files (`IReportStore`), or a temp folder in an integration test |
| `new HttpClient()` | the real network | a typed client from `IHttpClientFactory`; a stub `HttpMessageHandler` in tests |
| a static field used as a cache or a `.Instance` singleton | shared by every test | an instance registered as a DI singleton |

Moving a call behind a seam is a refactor: pin today's behaviour with a characterization test first
(`remediation-parity`), then change it.

Don't generate a wrapper for every static (`IFileSystem`, `IDateTime`, `IEnvironment`). .NET already
ships the seam for the clock, timers, configuration and HTTP, and a wrapper that mirrors `File` has
dozens of methods to fake. Where there is no built-in seam, write the small interface for what this code
does (`IReportStore.SaveAsync`), which says more and fakes in one line.

## A regression: which commit broke it

A test that passed last month fails today, and the diff since is long. Write (or pick) the test that shows
the failure first; it is the judge. Then let git find the commit:

```bash
python ~/.claude/skills/testing-tdd/scripts/bisect_regression.py --good v0.4.2 \
  --build "dotnet build --nologo -v q" -- dotnet test --no-build --filter "FullyQualifiedName~RefundTests"
```

It runs `git bisect` in a throwaway worktree, so the branch, the working tree and any uncommitted change
stay where they are, and the worktree goes when it ends. A commit whose build fails is skipped, not blamed;
when skipped commits sit right before the break, it names every commit the break could be in rather than
guess. It checks first that the test fails on the bad commit and passes on the good one: a test that
doesn't is the wrong judge.

The commit it names says where to look, not what to do: the fix is still test-first, with the same test.
