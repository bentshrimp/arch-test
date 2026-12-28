using Autodesk.Revit.ApplicationServices;
using Autodesk.Revit.DB;
using DesignAutomationFramework;

namespace ArchRevit;

/// <summary>Autodesk Automation API에서 실행되는 입구. 작업 폴더의 input.rvt와 changes.json을 읽는다.</summary>
public sealed class CloudApp : IExternalDBApplication
{
    public ExternalDBApplicationResult OnStartup(ControlledApplication application)
    {
        DesignAutomationBridge.DesignAutomationReadyEvent += OnReady;
        return ExternalDBApplicationResult.Succeeded;
    }

    public ExternalDBApplicationResult OnShutdown(ControlledApplication application) => ExternalDBApplicationResult.Succeeded;

    static void OnReady(object? sender, DesignAutomationReadyEventArgs e)
    {
        var folder = Directory.GetCurrentDirectory();
        var report = WidthApplier.Run(
            e.DesignAutomationData.RevitApp,
            Path.Combine(folder, "input.rvt"),
            File.ReadAllText(Path.Combine(folder, "changes.json")),
            Path.Combine(folder, "result.rvt"));
        File.WriteAllText(Path.Combine(folder, "report.json"), report.ToJson());
        Console.WriteLine(report.Reason);
        // 거절도 정상 결과다. 이유는 report.json으로 돌려준다.
        e.Succeeded = true;
    }
}
