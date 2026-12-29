using System.Text.Encodings.Web;
using System.Text.Json;

namespace ArchRevit;

public sealed record AppliedChange(string Target, string Window, string OldType, string NewType, double FromMm, double ToMm, int OthersOnOldType);

/// <summary>적용 결과. Saved가 false면 원본도 결과 파일도 바뀌지 않았다.</summary>
public sealed record Report(
    bool Saved,
    string Reason,
    string SourceVersion,
    string EngineVersion,
    IReadOnlyList<AppliedChange> Applied,
    IReadOnlyList<Difference> SideEffects,
    IReadOnlyList<Difference> ExpectedChanges,
    IReadOnlyList<string> Warnings)
{
    static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web)
    {
        WriteIndented = true,
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    public string ToJson() => JsonSerializer.Serialize(this, Options);
}
