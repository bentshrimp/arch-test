namespace ArchRevit;

/// <summary>창 폭을 바꾸면 함께 바뀌는 것이 당연한 범위. 이 밖의 차이는 사람이 봐야 한다.</summary>
public sealed class ApprovedScope
{
    public const string Position = "위치";
    public const string Shape = "형상";

    public HashSet<string> Windows { get; } = [];
    public HashSet<string> HostWalls { get; } = [];
    public HashSet<string> NewTypes { get; } = [];

    /// <summary>폭을 바꿔도 창에서 그대로여야 하는 값(높이, 창턱 높이, 층).</summary>
    public HashSet<string> FixedWindowKeys { get; } = [Position];

    /// <summary>개구부가 달라지면 벽에서 따라 바뀌는 값(면적, 부피).</summary>
    public HashSet<string> DerivedWallKeys { get; } = [Shape];

    public bool Contains(string uniqueId, string key) =>
        Windows.Contains(uniqueId) ? key != Comparison.Deleted && !FixedWindowKeys.Contains(key)
        : HostWalls.Contains(uniqueId) ? DerivedWallKeys.Contains(key)
        : NewTypes.Contains(uniqueId) && key == Comparison.Added;
}
