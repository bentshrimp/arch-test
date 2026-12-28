# RVT 원본에 승인된 변경 적용하기 (시험용)

PR에서 승인된 창 폭 변경을 Revit 엔진으로 RVT에 적용하고, **그 창과 창에 딸린 것만 바뀌었을 때만** 새 RVT로 저장합니다. 원본 파일은 건드리지 않습니다.

> **아직 Revit에서 실행해 보지 않았습니다.** 확인한 것은 빌드와, Revit 없이 도는 부분(목록 읽기, 전후 비교, 허용 범위, ID 변환)의 시험입니다.

## 입력과 결과

`changes.json`:

```json
{
  "allowUpgrade": false,
  "changes": [{ "ifcGuid": "2vrSC4nbr48vzSSOTHS460", "fromMm": 1500, "toMm": 1800 }]
}
```

- 창은 IFC의 GlobalId(`ifcGuid`)나 Revit의 `uniqueId`로 가리킵니다.
- `fromMm`은 승인할 때의 폭입니다. 지금 파일의 폭과 다르면 적용하지 않습니다.
- 파일보다 새 Revit으로 저장하면 이전 버전에서 열 수 없게 됩니다. 그래도 되면 `allowUpgrade`를 켭니다.

결과는 새 RVT와 보고서(JSON)입니다. 보고서에는 적용한 것, 따라 바뀐 것, 승인 밖에서 바뀐 것, Revit의 경고가 들어 있습니다.

## 적용 방식

1. 창의 폭은 대개 창이 아니라 **유형**에 있어서, 유형을 고치면 같은 유형의 창이 모두 바뀝니다. 그래서 유형을 복제해 폭을 바꾸고 그 창만 새 유형으로 옮깁니다. 폭이 창마다 따로 있으면 그 값만 바꿉니다.
2. 모든 객체와 유형의 매개변수, 위치, 형상(부피, 겉넓이, 범위)을 전후로 비교합니다. 대상 창, 벽의 면적·부피·형상, 새 유형 말고 다른 것이 바뀌면 저장하지 않습니다. 창의 위치, 높이, 창턱 높이, 층이 바뀌어도 저장하지 않습니다.
3. 저장한 파일을 다시 열어 같은지 확인합니다.

그룹에 든 창과 폭을 고칠 수 없는 패밀리는 이유를 적고 거절합니다.

## ID 짝짓기

Revit의 UniqueId에서 내보내기 GUID를 계산하면 IFC의 GlobalId가 됩니다. 공개 견본 두 개에서 Revit이 직접 내보낸 IFC와 비교했습니다(2026-12-28, Revit 없이 [rvt](https://pypi.org/project/rvt/) 0.31.0으로 UniqueId를 읽음).

| 견본 | IFC 객체 | GlobalId 일치 |
| --- | --- | --- |
| [2024_Core_Interior](https://github.com/magnetar-io/revit-test-datasets) | 854 | 854 |
| [RE1-Architecture](https://github.com/Drshelden/IFC-ECS) | 73 | 73 |

객체에 `IfcGUID` 값을 직접 넣어 둔 모델은 그 값을 먼저 씁니다. 지웠다가 다시 그린 객체는 새 ID가 됩니다.

## 만들기

.NET 10 SDK가 필요합니다. Windows가 아니어도 빌드됩니다.

```sh
dotnet test revit/Tests
revit/package.sh 2027   # 또는 2026. out/에 압축 파일 두 개가 생김
```

- `ArchRevit-desktop-*.zip`: Revit이 깔린 Windows용. `%AppData%\Autodesk\Revit\Addins\2027`에 풀고 Revit을 켜면 `추가 기능 > 외부 도구 > 승인된 변경 적용`이 생깁니다. RVT를 고르면 같은 폴더의 `changes.json`을 적용합니다.
- `ArchRevit-cloud-*.zip`: [Autodesk Automation API](https://aps.autodesk.com/automation-apis)용 AppBundle. 작업 폴더의 `input.rvt`, `changes.json`을 읽고 `result.rvt`, `report.json`을 씁니다.
