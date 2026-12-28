using ArchRevit;
using Xunit;

public class ReportTests
{
    [Fact]
    public void Writes_readable_korean_json()
    {
        var json = new Report(false, "이유", "2026", "2027", [], [new("u", "벽", "길이", "1", "2", false)], [], []).ToJson();
        Assert.Contains("\"reason\": \"이유\"", json);
        Assert.Contains("\"key\": \"길이\"", json);
    }
}
