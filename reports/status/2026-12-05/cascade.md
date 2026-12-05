# 代码库状态：Cascade

- 语言：`python`
- 生成时间：2026-12-05T10:17:20+00:00
- Schema：`stitcher.status.v1`

## 概览

| 指标 | 数值 |
|---|---|
| 文件 | 282 |
| 符号 | 3916 |
| 引用 | 10919 |
| 已解析引用 | 6266 |
| 解析率 | 57.4% |
| 测试文件 | 139 |
| 测试引用占比 | 43.4% |
| 环（全部边） | 0 |
| 环（value-only） | 0 |
| type/value 分边 | 否 |

## 发现

| 严重度 | 规则 | 对象 | 证据 | 建议 |
|---|---|---|---|---|
| warn | `god-file` | `packages/cascade-execution-graph/src/cascade/execution/graph/strategy.py` | `packages/cascade-execution-graph/src/cascade/execution/graph/strategy.py:1` | 文件承载的职责过多，考虑按职责拆分；当前 405 行 / 8 个行为符号。 |
| warn | `god-file` | `packages/cascade-test-utils/src/cascade/test_utils/helpers.py` | `packages/cascade-test-utils/src/cascade/test_utils/helpers.py:1` | 文件承载的职责过多，考虑按职责拆分；当前 269 行 / 37 个行为符号。 |
| warn | `god-file` | `scripts/generate_stubs.py` | `scripts/generate_stubs.py:1` | 文件承载的职责过多，考虑按职责拆分；当前 406 行 / 9 个行为符号。 |
| warn | `unstable-hub` | `packages/cascade-bus/src/cascade/bus/events.py` | `packages/cascade-bus/src/cascade/bus/events.py:1` | 同时具有高扇入和高扇出：考虑抽出稳定接口，或把部分依赖下沉到更小的模块。 |
| warn | `unstable-hub` | `packages/cascade-sdk/src/cascade/sdk.py` | `packages/cascade-sdk/src/cascade/sdk.py:1` | 同时具有高扇入和高扇出：考虑抽出稳定接口，或把部分依赖下沉到更小的模块。 |
| info | `test-heavy` | `workspace` | — | 测试引用占比超过 40%，状态指标可能被测试放大；默认已排除测试，可用 --include-tests 对比。 |

## 文件（按符号数）

| 文件 | 符号 | 行数 | 字节 |
|---|---|---|---|
| `packages/cascade-test-utils/src/cascade/test_utils/helpers.py` | 74 | 269 | 9097 |
| `packages/cascade-bus/src/cascade/bus/events.py` | 67 | 253 | 7022 |
| `packages/cascade-test-utils/src/cascade/test_utils/harness.py` | 59 | 195 | 7376 |
| `packages/cascade-runtime/src/cascade/runtime/strategies/vm.py` | 54 | 364 | 14615 |
| `packages/cascade-runtime/src/cascade/runtime/host/instance.py` | 52 | 268 | 9969 |
| `packages/cascade-application/src/cascade/app/__init__.py` | 51 | 292 | 10209 |
| `packages/cascade-connector-local/src/cascade/connectors/local/connector.py` | 49 | 268 | 9598 |
| `packages/cascade-execution-graph/src/cascade/execution/graph/model/model.py` | 49 | 106 | 2868 |
| `packages/cascade-spec/src/cascade/spec/dsl/fluent.py` | 47 | 117 | 4221 |
| `packages/cascade-execution-graph/src/cascade/execution/graph/strategy.py` | 43 | 405 | 16573 |

## 类（按成员数）

| 类 | 文件 | 成员数 |
|---|---|---|
| `PhysicalIdGenerator` | `packages/cascade-reflection/src/cascade/reflection/naming.py` | 16 |
| `IdentifierRefactorTransformer` | `scripts/refactor_hash_ids.py` | 14 |
| `LocalConnector` | `packages/cascade-connector-local/src/cascade/connectors/local/connector.py` | 13 |
| `ConstraintManager` | `packages/cascade-runtime/src/cascade/runtime/services/constraints/manager.py` | 11 |
| `HumanReadableLogSubscriber` | `packages/cascade-runtime/src/cascade/runtime/services/observability/subscribers.py` | 11 |
| `RawTerminalApp` | `observatory/visualization/raw_app.py` | 11 |
| `Fingerprint` | `packages/cascade-spec/src/cascade/spec/ir/fingerprint.py` | 10 |
| `LispTranspiler` | `packages/cascade-sdk/src/cascade/tools/lisp.py` | 10 |
| `EventDrivenRunner` | `packages/cascade-test-utils/src/cascade/test_utils/harness.py` | 9 |
| `GraphInspector` | `packages/cascade-compiler/src/cascade/compiler/utils/inspector.py` | 9 |

## Fan-in（文件）

| 文件 | 引用数 |
|---|---|
| `packages/cascade-connector-local/src/cascade/__init__.py` | 471 |
| `packages/cascade-spec/src/cascade/spec/__init__.py` | 336 |
| `packages/cascade-spec/src/cascade/spec/physical/nodes.py` | 314 |
| `packages/cascade-execution-graph/src/cascade/execution/graph/model/model.py` | 294 |
| `packages/cascade-spec/src/cascade/spec/runtime/interfaces.py` | 232 |
| `packages/cascade-bus/src/cascade/bus/events.py` | 217 |
| `packages/cascade-sdk/src/cascade/sdk.py` | 196 |
| `packages/cascade-spec/src/cascade/spec/physical/ports.py` | 149 |
| `packages/cascade-spec/src/cascade/spec/physics/__init__.py` | 148 |
| `packages/cascade-spec/src/cascade/spec/dsl/fluent.py` | 127 |

## Fan-in（符号）

| 符号 | 种类 | 文件 | 引用数 |
|---|---|---|---|
| `cascade.spec.physical.nodes.Token` | class | `packages/cascade-spec/src/cascade/spec/physical/nodes.py` | 130 |
| `cascade.execution.graph.model.model.Node` | class | `packages/cascade-execution-graph/src/cascade/execution/graph/model/model.py` | 90 |
| `cascade.spec.dsl.fluent.LazyResult` | class | `packages/cascade-spec/src/cascade/spec/dsl/fluent.py` | 63 |
| `cascade.spec.physical.nodes.PhysicsDataNode` | class | `packages/cascade-spec/src/cascade/spec/physical/nodes.py` | 58 |
| `cascade.spec.dsl.task.task` | function | `packages/cascade-spec/src/cascade/spec/dsl/task.py` | 57 |
| `cascade.spec.physical.ports.PortRole` | class | `packages/cascade-spec/src/cascade/spec/physical/ports.py` | 57 |
| `cascade.execution.graph.model.model.EdgeType` | class | `packages/cascade-execution-graph/src/cascade/execution/graph/model/model.py` | 49 |
| `cascade.spec.runtime.interfaces.LazyFactory` | class | `packages/cascade-spec/src/cascade/spec/runtime/interfaces.py` | 49 |
| `cascade.spec.physical.nodes.PhysicsFuncNode` | class | `packages/cascade-spec/src/cascade/spec/physical/nodes.py` | 46 |
| `cascade.spec.ir.graph.NodeIR` | class | `packages/cascade-spec/src/cascade/spec/ir/graph.py` | 45 |

## 说明

- 默认排除测试文件与测试引用；使用 `--include-tests` 可对比。
- Python 适配器当前不产生 type-only 边；`cycles_value` 与 `cycles_all` 相同。
- 路径均为仓库相对路径；报告不包含主机绝对路径。
