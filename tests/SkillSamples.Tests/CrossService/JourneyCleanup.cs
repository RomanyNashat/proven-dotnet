using System.Globalization;

namespace SkillSamples.CrossService;

/// <summary>
/// What a journey wrote on a shared test environment, and how to take each back. Disposed, it takes them back
/// newest first, each within its limit; one that fails doesn't stop the rest, and what is left behind is
/// named in one error. Own it in the test class's DisposeAsync rather than an <c>await using</c> in the test,
/// so a red journey keeps its own failure and the leftovers are reported beside it.
/// </summary>
public sealed class JourneyCleanup(TimeSpan? perUndo = null) : IAsyncDisposable
{
    private readonly TimeSpan _limit = perUndo ?? TimeSpan.FromSeconds(30);
    private readonly Stack<(string What, Func<CancellationToken, Task> Undo)> _undos = new();
    private bool _disposed;

    public void Add(string what, Func<CancellationToken, Task> undo)
    {
        ObjectDisposedException.ThrowIf(_disposed, this);
        _undos.Push((what, undo));
    }

    public async ValueTask DisposeAsync()
    {
        if (_disposed)
        {
            return;
        }

        _disposed = true;
        var left = new List<string>();
        while (_undos.TryPop(out var step))
        {
            using var limit = new CancellationTokenSource(_limit);
            try
            {
                await step.Undo(limit.Token);
            }
            catch (OperationCanceledException) when (limit.IsCancellationRequested)
            {
                left.Add($"{step.What}: no answer within {_limit.TotalSeconds.ToString("0.#", CultureInfo.InvariantCulture)} s");
            }
            catch (Exception problem)
            {
                left.Add($"{step.What}: {problem.Message}");
            }
        }

        if (left.Count > 0)
        {
            throw new InvalidOperationException("Left on the environment, take it back by hand: " + string.Join("; ", left));
        }
    }
}
