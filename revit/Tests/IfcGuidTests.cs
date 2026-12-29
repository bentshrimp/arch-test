using ArchRevit;
using Xunit;

public class IfcGuidTests
{
    // 기대값은 ifcopenshell.guid.compress로 계산했다.
    [Theory]
    [InlineData("f1a2b3c4-d5e6-0718-293a-4b5c6d7e8f90", "3nehF4rUO762awIrnjVe_G")]
    [InlineData("00000000-0000-0000-0000-000000000001", "0000000000000000000001")]
    public void Matches_the_guid_written_in_ifc_files(string guid, string expected) =>
        Assert.Equal(expected, IfcGuid.FromGuid(Guid.Parse(guid)));
}
