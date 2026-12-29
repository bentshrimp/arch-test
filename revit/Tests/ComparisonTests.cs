using ArchRevit;
using Xunit;

public class ComparisonTests
{
    static ElementState Element(string id, params (string Key, string Value)[] values) =>
        new(id, "이름-" + id, values.ToDictionary(v => v.Key, v => v.Value));

    static List<Difference> Compare(ElementState[] before, ElementState[] after, Func<string, string, bool>? expected = null) =>
        Comparison.Compare(before, after, expected ?? ((_, _) => false));

    [Fact]
    public void Unchanged_elements_give_no_difference() =>
        Assert.Empty(Compare([Element("a", ("폭", "1500"))], [Element("a", ("폭", "1500"))]));

    [Fact]
    public void Reports_the_value_that_changed() =>
        Assert.Equal(
            new Difference("a", "이름-a", "폭", "1500", "1800", false),
            Assert.Single(Compare([Element("a", ("폭", "1500"), ("높이", "900"))], [Element("a", ("폭", "1800"), ("높이", "900"))])));

    [Fact]
    public void Reports_values_that_appear_or_disappear()
    {
        var found = Compare([Element("a", ("x", "1"))], [Element("a", ("y", "2"))]);
        Assert.Contains(found, d => d is { Key: "x", Before: "1", After: null });
        Assert.Contains(found, d => d is { Key: "y", Before: null, After: "2" });
    }

    [Fact]
    public void Reports_added_and_deleted_elements_once()
    {
        var found = Compare([Element("a", ("x", "1"))], [Element("b", ("x", "1"))]);
        Assert.Equal([("a", "삭제"), ("b", "추가")], found.Select(d => (d.UniqueId, d.Key)).Order());
    }

    [Fact]
    public void Separates_side_effects_from_the_approved_change()
    {
        var found = Compare(
            [Element("window", ("폭", "1500"), ("위치", "0")), Element("other", ("폭", "1500"))],
            [Element("window", ("폭", "1800"), ("위치", "5")), Element("other", ("폭", "1800"))],
            (id, key) => id == "window" && key == "폭");
        Assert.Equal([("other", "폭"), ("window", "위치")], found.Where(d => !d.Expected).Select(d => (d.UniqueId, d.Key)).Order());
    }
}
