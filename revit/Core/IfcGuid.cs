using System.Buffers.Binary;

namespace ArchRevit;

/// <summary>GUID를 IFC 파일의 GlobalId 표기(64진수 22글자)로 바꾼다.</summary>
public static class IfcGuid
{
    const string Digits = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$";

    public static string FromGuid(Guid guid)
    {
        var value = BinaryPrimitives.ReadUInt128BigEndian(guid.ToByteArray(bigEndian: true));
        var text = new char[22];
        for (var i = text.Length - 1; i >= 0; i--, value >>= 6)
            text[i] = Digits[(int)(value & 63)];
        return new string(text);
    }
}
