# 代码库状态：stitcher-python

- 语言：`python`
- 生成时间：2026-12-05T10:20:53+00:00
- Schema：`stitcher.status.v1`

## 概览

| 指标 | 数值 |
|---|---|
| 文件 | 192 |
| 符号 | 2728 |
| 引用 | 8017 |
| 已解析引用 | 3610 |
| 解析率 | 45.0% |
| 测试文件 | 119 |
| 测试引用占比 | 41.4% |
| 环（全部边） | 0 |
| 环（value-only） | 0 |
| type/value 分边 | 否 |

## 发现

| 严重度 | 规则 | 对象 | 证据 | 建议 |
|---|---|---|---|---|
| warn | `god-class` | `DocumentManager` | `packages/stitcher-lang-sidecar/src/stitcher/lang/sidecar/manager.py:24` | 类承担的职责过多，考虑拆分或提取协作对象；当前 28 个成员（阈值 20）。 |
| warn | `god-file` | `packages/stitcher-analysis/src/stitcher/analysis/status/metrics.py` | `packages/stitcher-analysis/src/stitcher/analysis/status/metrics.py:1` | 文件承载的职责过多，考虑按职责拆分；当前 443 行 / 7 个行为符号。 |
| warn | `god-file` | `packages/stitcher-application/src/stitcher/app/core.py` | `packages/stitcher-application/src/stitcher/app/core.py:1` | 文件承载的职责过多，考虑按职责拆分；当前 487 行 / 14 个行为符号。 |
| warn | `god-file` | `packages/stitcher-common/src/stitcher/common/transaction.py` | `packages/stitcher-common/src/stitcher/common/transaction.py:1` | 文件承载的职责过多，考虑按职责拆分；当前 192 行 / 38 个行为符号。 |
| warn | `god-file` | `packages/stitcher-lang-sidecar/src/stitcher/lang/sidecar/manager.py` | `packages/stitcher-lang-sidecar/src/stitcher/lang/sidecar/manager.py:1` | 文件承载的职责过多，考虑按职责拆分；当前 452 行 / 29 个行为符号。 |
| warn | `unstable-hub` | `packages/stitcher-common/src/stitcher/common/transaction.py` | `packages/stitcher-common/src/stitcher/common/transaction.py:1` | 同时具有高扇入和高扇出：考虑抽出稳定接口，或把部分依赖下沉到更小的模块。 |
| info | `test-heavy` | `workspace` | — | 测试引用占比超过 40%，状态指标可能被测试放大；默认已排除测试，可用 --include-tests 对比。 |

## 文件（按符号数）

| 文件 | 符号 | 行数 | 字节 |
|---|---|---|---|
| `packages/stitcher-application/src/stitcher/app/core.py` | 85 | 487 | 18476 |
| `packages/stitcher-spec/src/stitcher/spec/models.py` | 77 | 236 | 8394 |
| `packages/stitcher-analysis/src/stitcher/analysis/status/models.py` | 59 | 109 | 2731 |
| `packages/stitcher-common/src/stitcher/common/transaction.py` | 57 | 192 | 5887 |
| `packages/stitcher-lang-sidecar/src/stitcher/lang/sidecar/manager.py` | 57 | 452 | 17165 |
| `packages/stitcher-application/src/stitcher/app/runners/check/subject.py` | 44 | 248 | 9908 |
| `packages/stitcher-application/src/stitcher/app/runners/check/resolver.py` | 42 | 263 | 10292 |
| `packages/stitcher-spec/src/stitcher/spec/protocols.py` | 42 | 131 | 4770 |
| `packages/stitcher-spec/src/stitcher/spec/index.py` | 41 | 56 | 1168 |
| `packages/stitcher-application/src/stitcher/app/runners/check/runner.py` | 40 | 149 | 5130 |

## 类（按成员数）

| 类 | 文件 | 成员数 |
|---|---|---|
| `DocumentManager` | `packages/stitcher-lang-sidecar/src/stitcher/lang/sidecar/manager.py` | 28 |
| `DocumentManagerProtocol` | `packages/stitcher-spec/src/stitcher/spec/managers.py` | 13 |
| `IndexStore` | `packages/stitcher-index/src/stitcher/index/store.py` | 13 |
| `StitcherApp` | `packages/stitcher-application/src/stitcher/app/core.py` | 13 |
| `IRBuildingVisitor` | `packages/stitcher-lang-python/src/stitcher/lang/python/analysis/visitors.py` | 11 |
| `Fingerprint` | `packages/stitcher-spec/src/stitcher/spec/fingerprint.py` | 10 |
| `SidecarAdapter` | `packages/stitcher-lang-sidecar/src/stitcher/lang/sidecar/adapter.py` | 10 |
| `StripperTransformer` | `packages/stitcher-lang-python/src/stitcher/lang/python/transform/cst_visitors.py` | 10 |
| `Workspace` | `packages/stitcher-workspace/src/stitcher/workspace/core.py` | 10 |
| `WorkspaceFactory` | `packages/stitcher-test-utils/src/stitcher/test_utils/workspace.py` | 10 |

## Fan-in（文件）

| 文件 | 引用数 |
|---|---|
| `packages/stitcher-spec/src/stitcher/spec/__init__.py` | 664 |
| `packages/stitcher-application/src/stitcher/__init__.py` | 302 |
| `packages/stitcher-common/src/stitcher/common/bus.py` | 167 |
| `packages/stitcher-common/src/stitcher/common/transaction.py` | 113 |
| `packages/stitcher-refactor/src/stitcher/refactor/intent.py` | 104 |
| `packages/stitcher-analysis/src/stitcher/analysis/schema/__init__.py` | 89 |
| `packages/stitcher-spec/src/stitcher/spec/index.py` | 88 |
| `packages/stitcher-workspace/src/stitcher/workspace/__init__.py` | 86 |
| `packages/stitcher-lang-python/src/stitcher/lang/python/analysis/models.py` | 75 |
| `packages/stitcher-analysis/src/stitcher/analysis/status/models.py` | 69 |

## Fan-in（符号）

| 符号 | 种类 | 文件 | 引用数 |
|---|---|---|---|
| `stitcher.common.bus.stitcher_operator` | function | `packages/stitcher-common/src/stitcher/common/bus.py` | 37 |
| `stitcher.common.transaction.TransactionManager` | class | `packages/stitcher-common/src/stitcher/common/transaction.py` | 34 |
| `stitcher.spec.index.SymbolRecord` | class | `packages/stitcher-spec/src/stitcher/spec/index.py` | 34 |
| `stitcher.spec.interaction.InteractionContext` | class | `packages/stitcher-spec/src/stitcher/spec/interaction.py` | 31 |
| `stitcher.lang.python.analysis.models.ReferenceType` | class | `packages/stitcher-lang-python/src/stitcher/lang/python/analysis/models.py` | 27 |
| `stitcher.spec.index.ReferenceRecord` | class | `packages/stitcher-spec/src/stitcher/spec/index.py` | 27 |
| `stitcher.lang.python.analysis.models.UsageLocation` | class | `packages/stitcher-lang-python/src/stitcher/lang/python/analysis/models.py` | 25 |
| `stitcher.spec.docstring.DocstringIR` | class | `packages/stitcher-spec/src/stitcher/spec/docstring.py` | 24 |
| `stitcher.refactor.types.RefactorContext` | class | `packages/stitcher-refactor/src/stitcher/refactor/types.py` | 21 |
| `stitcher.refactor.intent.RefactorIntent` | class | `packages/stitcher-refactor/src/stitcher/refactor/intent.py` | 20 |

## 说明

- 默认排除测试文件与测试引用；使用 `--include-tests` 可对比。
- Python 适配器当前不产生 type-only 边；`cycles_value` 与 `cycles_all` 相同。
- 路径均为仓库相对路径；报告不包含主机绝对路径。
