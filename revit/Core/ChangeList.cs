using System.Text.Json;
using System.Text.Json.Serialization;

namespace ArchRevit;

/// <summary>승인된 창 폭 변경 하나. IfcGuid와 UniqueId 중 하나로 대상을 가리킨다.</summary>
public sealed record WidthChange(string? IfcGuid, string? UniqueId, double FromMm, double ToMm)
{
    [JsonIgnore]
    public string Target => UniqueId ?? IfcGuid ?? "";
}

public sealed record ChangeList(IReadOnlyList<WidthChange> Changes, bool AllowUpgrade)
{
    static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web)
    {
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
    };

    /// <summary>모르는 항목이 있거나 뜻이 분명하지 않으면 일부만 적용하지 않고 전체를 거절한다.</summary>
    public static ChangeList Parse(string json)
    {
        ChangeList? list;
        try
        {
            list = JsonSerializer.Deserialize<ChangeList>(json, Options);
        }
        catch (JsonException error)
        {
            throw new FormatException($"변경 목록을 읽을 수 없습니다: {error.Message}", error);
        }

        if (list?.Changes is not { Count: > 0 } changes)
            throw new FormatException("적용할 변경이 없습니다.");
        foreach (var change in changes)
        {
            if (change.Target == "")
                throw new FormatException("대상 창의 ifcGuid나 uniqueId가 없습니다.");
            if (!(change.FromMm > 0 && change.ToMm > 0))
                throw new FormatException($"{change.Target}: 폭은 0보다 커야 합니다.");
            if (change.FromMm == change.ToMm)
                throw new FormatException($"{change.Target}: 바꾸기 전과 후의 폭이 같습니다.");
        }
        if (changes.GroupBy(c => c.Target).FirstOrDefault(g => g.Count() > 1) is { } repeated)
            throw new FormatException($"{repeated.Key}: 같은 창이 두 번 나옵니다.");
        return list;
    }
}
