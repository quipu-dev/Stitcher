# 代码库状态：FormSight

- 语言：`typescript`
- 生成时间：2026-12-05T10:17:23+00:00
- Schema：`stitcher.status.v1`

## 概览

| 指标 | 数值 |
|---|---|
| 文件 | 284 |
| 符号 | 2966 |
| 引用 | 6396 |
| 已解析引用 | 5081 |
| 解析率 | 79.4% |
| 测试文件 | 46 |
| 测试引用占比 | 14.8% |
| 环（全部边） | 2 |
| 环（value-only） | 1 |
| type/value 分边 | 是 |

## 发现

| 严重度 | 规则 | 对象 | 证据 | 建议 |
|---|---|---|---|---|
| error | `cycle` | 环（11 文件） | `src/core/analytics/difficultyPlateauView.tsx:1` | 包含运行时依赖环，优先处理 value 边：先断开最短的一条边，或引入接口反转。 |
| warn | `cycle` | 环（2 文件） | `src/components/modals/SessionSummaryModal.tsx:1` | 仅类型依赖环：可用 import type / 类型下沉消除。 |
| warn | `god-class` | `SystemRepository` | `src/storage/repository.ts:50` | 类承担的职责过多，考虑拆分或提取协作对象；当前 30 个成员（阈值 20）。 |
| warn | `god-file` | `src/components/plan/editor/PlanStageList.tsx` | `src/components/plan/editor/PlanStageList.tsx:1` | 文件承载的职责过多，考虑按职责拆分；当前 502 行 / 1 个行为符号。 |
| warn | `god-file` | `src/components/training/TrainingShell.tsx` | `src/components/training/TrainingShell.tsx:1` | 文件承载的职责过多，考虑按职责拆分；当前 460 行 / 1 个行为符号。 |
| warn | `god-file` | `src/hooks/useTrainingSession.ts` | `src/hooks/useTrainingSession.ts:1` | 文件承载的职责过多，考虑按职责拆分；当前 423 行 / 1 个行为符号。 |
| warn | `god-file` | `src/storage/db/importExport.ts` | `src/storage/db/importExport.ts:1` | 文件承载的职责过多，考虑按职责拆分；当前 565 行 / 20 个行为符号。 |
| warn | `unstable-hub` | `src/core/cardContract.ts` | `src/core/cardContract.ts:1` | 同时具有高扇入和高扇出：考虑抽出稳定接口，或把部分依赖下沉到更小的模块。 |
| warn | `unstable-hub` | `src/core/registry.ts` | `src/core/registry.ts:1` | 同时具有高扇入和高扇出：考虑抽出稳定接口，或把部分依赖下沉到更小的模块。 |
| warn | `unstable-hub` | `src/storage/db/importExport.ts` | `src/storage/db/importExport.ts:1` | 同时具有高扇入和高扇出：考虑抽出稳定接口，或把部分依赖下沉到更小的模块。 |
| info | `god-interface` | `HitResult` | `src/cards/abs_gesture_axis/types.ts:14` | 数据契约字段过多，考虑拆分或组合；当前 112 个字段（阈值 40）。 |
| info | `god-interface` | `QuestionData` | `src/cards/abs_gesture_axis/types.ts:2` | 数据契约字段过多，考虑拆分或组合；当前 182 个字段（阈值 40）。 |
| info | `orphan-export` | `workspace` | `src/calibration/repository.ts:90` | 确认这些公开符号是否仍被使用；若无外部使用，考虑删除或降级为私有。 |

## 文件（按符号数）

| 文件 | 符号 | 行数 | 字节 |
|---|---|---|---|
| `src/storage/db/schema.ts` | 79 | 277 | 8112 |
| `src/storage/settings.ts` | 52 | 226 | 6339 |
| `src/components/training/TrainingShell.tsx` | 46 | 460 | 17734 |
| `src/storage/repository.ts` | 38 | 117 | 3359 |
| `src/core/cardContract.ts` | 37 | 106 | 3253 |
| `src/types/plan.ts` | 36 | 57 | 1381 |
| `src/workers/compute.worker.ts` | 35 | 225 | 6280 |
| `src/storage/db/importExport.ts` | 34 | 565 | 19014 |
| `src/types/card.ts` | 32 | 74 | 2309 |
| `src/core/registry.ts` | 31 | 346 | 10273 |

## 类（按成员数）

| 类 | 文件 | 成员数 |
|---|---|---|
| `SystemRepository` | `src/storage/repository.ts` | 30 |
| `AdaptiveEngine` | `src/core/engine/adaptiveEngine.ts` | 15 |
| `I18nManager` | `src/core/i18n.ts` | 15 |
| `InvertedCardIndex` | `src/core/registry.ts` | 14 |
| `SystemDomainRegistry` | `src/core/registry.ts` | 12 |
| `ComputeWorkerClient` | `src/core/worker/workerClient.ts` | 10 |
| `Vec3` | `src/cards/spatial_fractal/utils/generator.ts` | 8 |
| `MemoryStorage` | `src/test/setup.ts` | 7 |
| `OfficialPlanRegistry` | `src/config/plans/registry.ts` | 7 |
| `DuplicateTrialRecordError` | `src/storage/db/queries.ts` | 2 |

## 接口（按字段数）

| 接口 | 文件 | 字段数 |
|---|---|---|
| `QuestionData` | `src/cards/abs_gesture_axis/types.ts` | 182 |
| `HitResult` | `src/cards/abs_gesture_axis/types.ts` | 112 |
| `UseTrainingSessionOptions` | `src/hooks/useTrainingSession.ts` | 23 |
| `HsvTrackSliderProps` | `src/components/common/HsvTrackSlider.tsx` | 20 |
| `GenericTrainingViewProps` | `src/views/GenericTrainingView.tsx` | 18 |
| `PlanEditorHeaderProps` | `src/components/plan/editor/PlanEditorHeader.tsx` | 18 |
| `TrainingSessionHandle` | `src/components/training/TrainingShell.tsx` | 18 |
| `CardAnalyticsView` | `src/core/cardContract.ts` | 16 |
| `SliderTrackProps` | `src/components/common/SliderTrack.tsx` | 15 |
| `LineSegment` | `src/cards/angle_comparison_2afc/types.ts` | 14 |

## Fan-in（文件）

| 文件 | 引用数 |
|---|---|
| `src/core/i18n.ts` | 326 |
| `src/types/index.ts` | 288 |
| `src/storage/settings.ts` | 267 |
| `src/components/ui/button.tsx` | 193 |
| `src/storage/db/schema.ts` | 179 |
| `src/types/card.ts` | 171 |
| `src/types/plan.ts` | 160 |
| `src/core/color/colorUtils.ts` | 122 |
| `src/utils/theme.ts` | 121 |
| `src/core/color/oklchUtils.ts` | 115 |

## Fan-in（符号）

| 符号 | 种类 | 文件 | 引用数 |
|---|---|---|---|
| `src/types/index#Point` | interface | `src/types/index.ts` | 283 |
| `src/components/ui/button#Button` | function | `src/components/ui/button.tsx` | 189 |
| `src/core/i18n#useCardTranslation` | function | `src/core/i18n.ts` | 99 |
| `src/components/ui/badge#Badge` | function | `src/components/ui/badge.tsx` | 80 |
| `src/core/i18n#useTranslation` | function | `src/core/i18n.ts` | 77 |
| `src/core/cardContract#CardManifest` | interface | `src/core/cardContract.ts` | 74 |
| `src/storage/settings#BaseModuleSettings` | interface | `src/storage/settings.ts` | 72 |
| `src/types/plan#TrainingPlan` | interface | `src/types/plan.ts` | 68 |
| `src/components/common/QuestionCardShell#QuestionCardShell` | function | `src/components/common/QuestionCardShell.tsx` | 67 |
| `src/core/color/colorUtils#hsvToHex` | function | `src/core/color/colorUtils.ts` | 65 |

## 环

- (mixed, 11 文件) `src/core/analytics/difficultyPlateauView.tsx` → `src/core/analytics/speedAccuracyView.tsx` → `src/core/analytics/universalViews.tsx` → `src/core/canvas/hidpi.ts` → `src/core/cardContract.ts` → `src/core/contracts.ts` → `src/core/registry.ts` → `src/storage/db/queries.ts` → `src/storage/db/schema.ts` → `src/storage/settings.ts` → `src/utils/theme.ts`
- (type, 2 文件) `src/components/modals/SessionSummaryModal.tsx` → `src/core/canvas/charts/drawTrendChart.ts`

## 无引用的公开符号（Top 20）

| 符号 | 文件 | 行 |
|---|---|---|
| `src/calibration/repository#abortCalibrationRun` | `src/calibration/repository.ts` | 90 |
| `src/calibration/repository#deleteCalibrationRun` | `src/calibration/repository.ts` | 99 |
| `src/calibration/sequence#getScheduledLevel` | `src/calibration/sequence.ts` | 41 |
| `src/calibration/sequence#getRemainingSequence` | `src/calibration/sequence.ts` | 45 |
| `src/calibration/sequence#formatLevelWindow` | `src/calibration/sequence.ts` | 49 |
| `src/components/ui/card#Card` | `src/components/ui/card.tsx` | 8 |
| `src/components/ui/card#CardHeader` | `src/components/ui/card.tsx` | 22 |
| `src/components/ui/card#CardTitle` | `src/components/ui/card.tsx` | 30 |
| `src/components/ui/card#CardDescription` | `src/components/ui/card.tsx` | 42 |
| `src/components/ui/card#CardContent` | `src/components/ui/card.tsx` | 54 |
| `src/components/ui/card#CardFooter` | `src/components/ui/card.tsx` | 62 |
| `src/hooks/useCardFilter#useCardFilter` | `src/hooks/useCardFilter.ts` | 19 |
| `src/hooks/useTodayStats#useTodayStats` | `src/hooks/useTodayStats.ts` | 4 |
| `src/storage/repository#SystemRepository` | `src/storage/repository.ts` | 50 |
| `src/stores/planStore#resetPlansAction` | `src/stores/planStore.ts` | 88 |
| `src/stores/settingsStore#updateGlobalSettings` | `src/stores/settingsStore.ts` | 74 |

## 说明

- 默认排除测试文件与测试引用；使用 `--include-tests` 可对比。
- 路径均为仓库相对路径；报告不包含主机绝对路径。
