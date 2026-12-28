using ArchRevit;
using Xunit;

public class ApprovedScopeTests
{
    readonly ApprovedScope scope = new()
    {
        Windows = { "window" },
        HostWalls = { "wall" },
        NewTypes = { "type" },
        FixedWindowKeys = { "창턱" },
        DerivedWallKeys = { "면적" },
    };

    [Theory]
    [InlineData("window", "폭", true)]
    [InlineData("window", ApprovedScope.Shape, true)]
    [InlineData("window", ApprovedScope.Position, false)]
    [InlineData("window", "창턱", false)]
    [InlineData("window", Comparison.Deleted, false)]
    [InlineData("wall", ApprovedScope.Shape, true)]
    [InlineData("wall", "면적", true)]
    [InlineData("wall", "길이", false)]
    [InlineData("type", Comparison.Added, true)]
    [InlineData("other", "폭", false)]
    [InlineData("other", Comparison.Added, false)]
    public void Covers_only_what_a_wider_window_must_change(string id, string key, bool expected) =>
        Assert.Equal(expected, scope.Contains(id, key));
}
