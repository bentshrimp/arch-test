using Autodesk.Revit.ApplicationServices;
using Autodesk.Revit.DB;

namespace ArchRevit;

/// <summary>승인된 창 폭 변경을 RVT에 적용하고, 다른 것이 바뀌지 않았을 때만 새 파일로 저장한다.</summary>
static class WidthApplier
{
    const double ToleranceMm = 0.1;

    /// <summary>원본은 건드리지 않는다. 적용할 수 없으면 Saved가 false인 보고서를 돌려준다.</summary>
    public static Report Run(Application application, string source, string changesJson, string destination)
    {
        var applied = new List<AppliedChange>();
        var warnings = new List<string>();
        var sideEffects = new List<Difference>();
        var expected = new List<Difference>();
        var sourceVersion = "";

        Report Finish(bool saved, string reason) =>
            new(saved, reason, sourceVersion, application.VersionNumber, applied, sideEffects, expected, warnings);

        try
        {
            var list = ChangeList.Parse(changesJson);
            using (var info = BasicFileInfo.Extract(source))
                sourceVersion = info.Format;
            if (sourceVersion != application.VersionNumber && !list.AllowUpgrade)
                return Finish(false, $"파일은 Revit {sourceVersion}인데 엔진은 {application.VersionNumber}입니다. 저장하면 이전 버전에서 열 수 없게 되므로 멈췄습니다.");

            var document = Open(application, source);
            List<ElementState> after;
            try
            {
                var before = Snapshot.Take(document);
                var scope = Apply(document, list, applied, warnings);
                after = Snapshot.Take(document);

                foreach (var difference in Comparison.Compare(before, after, scope.Contains))
                    (difference.Expected ? expected : sideEffects).Add(difference);
                if (sideEffects.Count > 0)
                    return Finish(false, $"승인된 변경 말고도 {sideEffects.Count}곳이 바뀌어 저장하지 않았습니다.");

                using var options = new SaveAsOptions { OverwriteExistingFile = true };
                if (document.IsWorkshared)
                    options.SetWorksharingOptions(new WorksharingSaveAsOptions { SaveAsCentral = true });
                document.SaveAs(destination, options);
            }
            finally
            {
                document.Close(false);
            }

            // 저장한 파일을 다시 열어, 메모리에서 확인한 상태가 그대로 남았는지 본다.
            var reopened = Open(application, destination);
            try
            {
                sideEffects.AddRange(Comparison.Compare(after, Snapshot.Take(reopened), (_, _) => false));
            }
            finally
            {
                reopened.Close(false);
            }
            if (sideEffects.Count > 0)
            {
                File.Delete(destination);
                return Finish(false, $"저장한 파일을 다시 여니 {sideEffects.Count}곳이 달라 결과 파일을 버렸습니다.");
            }
            return Finish(true, "승인된 변경만 적용했습니다.");
        }
        catch (Exception error) when (error is FormatException or RefusedException or Autodesk.Revit.Exceptions.ApplicationException)
        {
            return Finish(false, error.Message);
        }
    }

    static Document Open(Application application, string path)
    {
        using var info = BasicFileInfo.Extract(path);
        using var options = new OpenOptions();
        if (info.IsWorkshared)
            options.DetachFromCentralOption = DetachFromCentralOption.DetachAndPreserveWorksets;
        return application.OpenDocumentFile(ModelPathUtils.ConvertUserVisiblePathToModelPath(path), options);
    }

    static ApprovedScope Apply(Document document, ChangeList list, List<AppliedChange> applied, List<string> warnings)
    {
        var scope = new ApprovedScope();
        var newTypes = new Dictionary<(ElementId Type, double Width), FamilySymbol>();

        using var transaction = new Transaction(document, "승인된 창 폭 변경");
        transaction.Start();
        using (var failures = transaction.GetFailureHandlingOptions())
            transaction.SetFailureHandlingOptions(failures
                .SetFailuresPreprocessor(new FailureRecorder(warnings))
                .SetClearAfterRollback(true));

        // 대상을 모두 찾고 확인한 뒤에 고친다. 앞 변경이 뒤 변경의 확인에 영향을 주지 않는다.
        var targets = list.Changes.Select(change => (Change: change, Window: Find(document, change))).ToList();
        if (targets.GroupBy(t => t.Window.Id).Any(g => g.Count() > 1))
            throw new RefusedException("ifcGuid와 uniqueId가 같은 창을 가리키는 변경이 있습니다.");

        foreach (var (change, window) in targets)
        {
            var oldType = window.Symbol;
            var others = new FilteredElementCollector(document).OfClass(typeof(FamilyInstance)).Cast<FamilyInstance>()
                .Count(other => other.Symbol.Id == oldType.Id && other.Id != window.Id);
            var newType = oldType;

            if (WidthOf(window) is { } own)
                SetWidth(own, change);
            else
            {
                // 폭이 유형에 있으면 유형을 고치는 순간 같은 유형의 창이 모두 바뀐다. 새 유형을 만들어 이 창만 옮긴다.
                if (!newTypes.TryGetValue((oldType.Id, change.ToMm), out var made))
                {
                    made = (FamilySymbol)oldType.Duplicate(UnusedName(document, oldType, change.ToMm));
                    SetWidth(WidthOf(made)!, change);
                    newTypes[(oldType.Id, change.ToMm)] = made;
                    scope.NewTypes.Add(made.UniqueId);
                }
                newType = made;
                window.Symbol = newType;
            }

            AllowDependentChanges(scope, window);
            applied.Add(new(change.Target, $"{window.Name} [{window.Id.Value}]", oldType.Name, newType.Name, change.FromMm, change.ToMm, others));
        }

        document.Regenerate();
        foreach (var (change, window) in targets)
            if (Math.Abs(Millimeters((WidthOf(window) ?? WidthOf(window.Symbol))!) - change.ToMm) > ToleranceMm)
                throw new RefusedException($"{change.Target}: 폭을 {change.ToMm:0.#}으로 넣었지만 Revit이 다른 값으로 되돌렸습니다.");

        if (transaction.Commit() != TransactionStatus.Committed)
            throw new RefusedException("Revit이 변경을 오류로 되돌렸습니다: " + string.Join(" / ", warnings));
        return scope;
    }

    static FamilyInstance Find(Document document, WidthChange change)
    {
        var element = change.UniqueId is { } uniqueId
            ? document.GetElement(uniqueId)
            : new FilteredElementCollector(document).OfCategory(BuiltInCategory.OST_Windows).OfClass(typeof(FamilyInstance))
                .FirstOrDefault(candidate => ExportedGuid(candidate) == change.IfcGuid);
        if (element is not FamilyInstance window || window.Category?.BuiltInCategory != BuiltInCategory.OST_Windows)
            throw new RefusedException($"{change.Target}: 이 ID의 창을 찾지 못했습니다.");
        if (window.GroupId != ElementId.InvalidElementId)
            throw new RefusedException($"{change.Target}: 그룹에 든 창이라 하나만 바꿀 수 없습니다.");

        var width = WidthOf(window) ?? WidthOf(window.Symbol)
            ?? throw new RefusedException($"{change.Target}: 패밀리에 고칠 수 있는 폭 매개변수가 없습니다.");
        if (Math.Abs(Millimeters(width) - change.FromMm) > ToleranceMm)
            throw new RefusedException($"{change.Target}: 승인할 때 폭은 {change.FromMm:0.#}이었는데 지금은 {Millimeters(width):0.#}입니다. 다시 확인이 필요합니다.");
        return window;
    }

    /// <summary>IFC로 내보낼 때 쓰이는 GlobalId. 사용자가 지정한 값이 있으면 그 값이 먼저다.</summary>
    static string ExportedGuid(Element element) =>
        element.get_Parameter(BuiltInParameter.IFC_GUID)?.AsString() is { Length: > 0 } stored
            ? stored
            : IfcGuid.FromGuid(ExportUtils.GetExportId(element.Document, element.Id));

    static Parameter? WidthOf(Element element) =>
        new[] { BuiltInParameter.WINDOW_WIDTH, BuiltInParameter.FAMILY_WIDTH_PARAM }
            .Select(element.get_Parameter)
            .FirstOrDefault(parameter => parameter is { IsReadOnly: false, StorageType: StorageType.Double });

    static double Millimeters(Parameter width) =>
        UnitUtils.ConvertFromInternalUnits(width.AsDouble(), UnitTypeId.Millimeters);

    static void SetWidth(Parameter width, WidthChange change)
    {
        if (!width.Set(UnitUtils.ConvertToInternalUnits(change.ToMm, UnitTypeId.Millimeters)))
            throw new RefusedException($"{change.Target}: Revit이 폭 {change.ToMm:0.#}을 받아들이지 않았습니다.");
    }

    static string UnusedName(Document document, FamilySymbol type, double widthMm)
    {
        var used = type.Family.GetFamilySymbolIds().Select(id => document.GetElement(id).Name).ToHashSet();
        var name = $"{type.Name} - 폭 {widthMm:0.#}";
        var candidate = name;
        for (var i = 2; used.Contains(candidate); i++)
            candidate = $"{name} ({i})";
        return candidate;
    }

    static void AllowDependentChanges(ApprovedScope scope, FamilyInstance window)
    {
        scope.Windows.Add(window.UniqueId);
        AddKeys(scope.FixedWindowKeys, window,
            BuiltInParameter.INSTANCE_SILL_HEIGHT_PARAM, BuiltInParameter.INSTANCE_HEAD_HEIGHT_PARAM,
            BuiltInParameter.WINDOW_HEIGHT, BuiltInParameter.FAMILY_LEVEL_PARAM);
        if (window.Host is Wall wall)
        {
            scope.HostWalls.Add(wall.UniqueId);
            AddKeys(scope.DerivedWallKeys, wall, BuiltInParameter.HOST_AREA_COMPUTED, BuiltInParameter.HOST_VOLUME_COMPUTED);
        }
    }

    static void AddKeys(HashSet<string> keys, Element element, params BuiltInParameter[] parameters)
    {
        foreach (var id in parameters)
            if (element.get_Parameter(id) is { } parameter)
                keys.Add(Snapshot.Key(parameter));
    }

    sealed class RefusedException(string reason) : Exception(reason);

    /// <summary>화면이 없는 실행에서도 멈추지 않도록 경고는 기록하고 닫고, 오류는 되돌린다.</summary>
    sealed class FailureRecorder(List<string> warnings) : IFailuresPreprocessor
    {
        public FailureProcessingResult PreprocessFailures(FailuresAccessor accessor)
        {
            var hasError = false;
            foreach (var failure in accessor.GetFailureMessages())
            {
                warnings.Add(failure.GetDescriptionText());
                if (failure.GetSeverity() == FailureSeverity.Warning)
                    accessor.DeleteWarning(failure);
                else
                    hasError = true;
            }
            return hasError ? FailureProcessingResult.ProceedWithRollBack : FailureProcessingResult.Continue;
        }
    }
}
