using FluentAssertions;
using Xunit;

namespace SkillSamples.CrossService;

/// <summary>What a journey wrote on a shared environment is taken back, whatever happened to the journey.</summary>
public sealed class JourneyCleanupTests
{
    [Fact]
    public async Task DisposeAsync_TakesBackInReverseOrder()
    {
        var done = new List<string>();
        var cleanup = new JourneyCleanup();
        cleanup.Add("visit 1", _ => Record(done, "visit 1"));
        cleanup.Add("payment for visit 1", _ => Record(done, "payment for visit 1"));

        await cleanup.DisposeAsync();

        done.Should().Equal("payment for visit 1", "visit 1");
    }

    [Fact]
    public async Task DisposeAsync_OneUndoFails_TheRestStillRun_AndWhatWasLeftIsNamed()
    {
        var done = new List<string>();
        var cleanup = new JourneyCleanup();
        cleanup.Add("visit 1", _ => Record(done, "visit 1"));
        cleanup.Add("visit 2", _ => throw new HttpRequestException("503 from the visits service"));
        cleanup.Add("visit 3", _ => Record(done, "visit 3"));

        var act = async () => await cleanup.DisposeAsync();

        (await act.Should().ThrowAsync<InvalidOperationException>()).WithMessage("*visit 2*503 from the visits service*");
        done.Should().Equal("visit 3", "visit 1");
    }

    [Fact]
    public async Task DisposeAsync_AnUndoThatHangs_IsStoppedAtItsLimit_AndNamed()
    {
        var cleanup = new JourneyCleanup(perUndo: TimeSpan.FromMilliseconds(200));
        cleanup.Add("visit 1", ct => Task.Delay(Timeout.Infinite, ct));

        var act = async () => await cleanup.DisposeAsync();

        (await act.Should().ThrowAsync<InvalidOperationException>()).WithMessage("*visit 1*0.2 s*");
    }

    [Fact]
    public async Task DisposeAsync_Twice_TakesEachBackOnce()
    {
        var done = new List<string>();
        var cleanup = new JourneyCleanup();
        cleanup.Add("visit 1", _ => Record(done, "visit 1"));

        await cleanup.DisposeAsync();
        await cleanup.DisposeAsync();

        done.Should().ContainSingle();
    }

    [Fact]
    public async Task Add_AfterDispose_Refuses()
    {
        var cleanup = new JourneyCleanup();
        await cleanup.DisposeAsync();

        var act = () => cleanup.Add("visit 9", _ => Task.CompletedTask);

        act.Should().Throw<ObjectDisposedException>();
    }

    private static Task Record(List<string> done, string what)
    {
        done.Add(what);
        return Task.CompletedTask;
    }
}
