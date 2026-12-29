using ArchRevit;
using Xunit;

public class ChangeListTests
{
    [Fact]
    public void Reads_a_width_change()
    {
        var list = ChangeList.Parse("""{"changes":[{"ifcGuid":"abc","fromMm":1500,"toMm":1800}]}""");

        Assert.Equal(new WidthChange("abc", null, 1500, 1800), Assert.Single(list.Changes));
        Assert.False(list.AllowUpgrade);
    }

    [Fact]
    public void Reads_the_upgrade_permission() =>
        Assert.True(ChangeList.Parse("""{"allowUpgrade":true,"changes":[{"uniqueId":"u","fromMm":1,"toMm":2}]}""").AllowUpgrade);

    [Theory]
    [InlineData("""{"changes":[]}""", "변경이 없습니다")]
    [InlineData("""{}""", "변경이 없습니다")]
    [InlineData("""{"changes":[{"fromMm":1500,"toMm":1800}]}""", "ifcGuid나 uniqueId")]
    [InlineData("""{"changes":[{"uniqueId":"u","toMm":1800}]}""", "0보다 커야")]
    [InlineData("""{"changes":[{"uniqueId":"u","fromMm":1500,"toMm":-1}]}""", "0보다 커야")]
    [InlineData("""{"changes":[{"uniqueId":"u","fromMm":1500,"toMm":1500}]}""", "같습니다")]
    [InlineData("""{"changes":[{"uniqueId":"u","fromMm":1,"toMm":2},{"uniqueId":"u","fromMm":1,"toMm":3}]}""", "두 번")]
    [InlineData("""{"changes":[{"uniqueId":"u","fromMm":1500,"toMm":1800,"heightMm":2}]}""", "heightMm")]
    public void Refuses_a_list_it_cannot_apply_exactly(string json, string reason)
    {
        var error = Assert.Throws<FormatException>(() => ChangeList.Parse(json));
        Assert.Contains(reason, error.Message);
    }
}
