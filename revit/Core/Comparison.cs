namespace ArchRevit;

/// <summary>한 객체에서 읽은 값들. 변경 전후로 떠서 비교한다.</summary>
public sealed record ElementState(string UniqueId, string Label, IReadOnlyDictionary<string, string> Values);

public sealed record Difference(string UniqueId, string Label, string Key, string? Before, string? After, bool Expected);

public static class Comparison
{
    public const string Added = "추가";
    public const string Deleted = "삭제";

    /// <param name="isExpected">객체의 UniqueId와 값 이름을 받아, 승인된 변경에 따르는 차이인지 답한다.</param>
    public static List<Difference> Compare(
        IEnumerable<ElementState> before, IEnumerable<ElementState> after, Func<string, string, bool> isExpected)
    {
        var old = before.ToDictionary(e => e.UniqueId);
        var now = after.ToDictionary(e => e.UniqueId);
        var found = new List<Difference>();

        void Report(ElementState element, string key, string? from, string? to) =>
            found.Add(new(element.UniqueId, element.Label, key, from, to, isExpected(element.UniqueId, key)));

        foreach (var element in old.Values.Where(e => !now.ContainsKey(e.UniqueId)))
            Report(element, Deleted, element.Label, null);
        foreach (var element in now.Values)
        {
            if (!old.TryGetValue(element.UniqueId, out var previous))
            {
                Report(element, Added, null, element.Label);
                continue;
            }
            foreach (var key in previous.Values.Keys.Union(element.Values.Keys))
            {
                var from = previous.Values.GetValueOrDefault(key);
                var to = element.Values.GetValueOrDefault(key);
                if (from != to)
                    Report(element, key, from, to);
            }
        }
        return found;
    }
}
