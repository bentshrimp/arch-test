using System.Globalization;
using Autodesk.Revit.DB;

namespace ArchRevit;

/// <summary>문서의 모든 객체와 유형에서 매개변수, 위치, 형상 요약을 읽는다.</summary>
static class Snapshot
{
    public static List<ElementState> Take(Document document) =>
        new FilteredElementCollector(document)
            .WherePasses(new LogicalOrFilter(new ElementIsElementTypeFilter(false), new ElementIsElementTypeFilter(true)))
            .Select(Read)
            .ToList();

    public static string Key(Parameter parameter) => $"{parameter.Definition.Name} #{parameter.Id.Value}";

    static ElementState Read(Element element)
    {
        var values = new Dictionary<string, string>();
        foreach (Parameter parameter in element.Parameters)
            if (parameter.HasValue)
                values[Key(parameter)] = parameter.StorageType switch
                {
                    StorageType.Double => Number(parameter.AsDouble()),
                    StorageType.Integer => parameter.AsInteger().ToString(CultureInfo.InvariantCulture),
                    StorageType.ElementId => parameter.AsElementId().Value.ToString(CultureInfo.InvariantCulture),
                    _ => parameter.AsString() ?? "",
                };

        if (Position(element.Location) is { } position)
            values[ApprovedScope.Position] = position;
        if (element is not (ElementType or View) && element.Category?.CategoryType == CategoryType.Model
            && Shape(element) is { } shape)
            values[ApprovedScope.Shape] = shape;

        return new(element.UniqueId, $"{element.Category?.Name ?? element.GetType().Name} {element.Name} [{element.Id.Value}]", values);
    }

    static string? Position(Location? location) => location switch
    {
        LocationPoint point => Point(point.Point),
        LocationCurve { Curve: { IsBound: true } curve } => $"{Point(curve.GetEndPoint(0))} ~ {Point(curve.GetEndPoint(1))}",
        _ => null,
    };

    static string? Shape(Element element)
    {
        using var options = new Options { DetailLevel = ViewDetailLevel.Fine };
        if (element.get_Geometry(options) is not { } geometry)
            return null;
        double volume = 0, area = 0;
        foreach (var solid in Solids(geometry))
        {
            volume += solid.Volume;
            area += solid.SurfaceArea;
        }
        var box = element.get_BoundingBox(null);
        return $"부피 {Number(volume)}, 겉넓이 {Number(area)}" + (box is null ? "" : $", 범위 {Point(box.Min)} ~ {Point(box.Max)}");
    }

    static IEnumerable<Solid> Solids(GeometryElement geometry) => geometry.SelectMany(part => part switch
    {
        Solid solid => [solid],
        GeometryInstance instance => Solids(instance.GetInstanceGeometry()),
        _ => Enumerable.Empty<Solid>(),
    });

    static string Point(XYZ point) => $"({Number(point.X)}, {Number(point.Y)}, {Number(point.Z)})";

    // 단위는 피트. 소수 다섯째 자리는 약 0.003mm로, 다시 계산할 때 생기는 오차를 거른다.
    static string Number(double value) => (Math.Round(value, 5) + 0.0).ToString("0.#####", CultureInfo.InvariantCulture);
}
