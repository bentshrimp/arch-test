using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace ArchRevit;

/// <summary>Revit 추가 기능 메뉴의 명령. RVT를 고르면 같은 폴더의 changes.json을 적용해 새 파일로 저장한다.</summary>
[Transaction(TransactionMode.Manual)]
public sealed class ApplyCommand : IExternalCommand
{
    public Result Execute(ExternalCommandData data, ref string message, ElementSet elements)
    {
        using var dialog = new FileOpenDialog("Revit (*.rvt)|*.rvt");
        if (dialog.Show() != ItemSelectionDialogResult.Confirmed)
            return Result.Cancelled;

        var source = ModelPathUtils.ConvertModelPathToUserVisiblePath(dialog.GetSelectedModelPath());
        var changes = Path.Combine(Path.GetDirectoryName(source)!, "changes.json");
        if (!File.Exists(changes))
        {
            message = $"{changes} 파일이 없습니다.";
            return Result.Failed;
        }

        var output = Path.Combine(Path.GetDirectoryName(source)!, Path.GetFileNameWithoutExtension(source) + "-적용");
        var report = WidthApplier.Run(data.Application.Application, source, File.ReadAllText(changes), output + ".rvt");
        File.WriteAllText(output + ".json", report.ToJson());
        TaskDialog.Show("승인된 변경 적용", $"{report.Reason}\n\n{output}.json");
        return Result.Succeeded;
    }
}
