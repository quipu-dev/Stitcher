from stitcher.spec.index import SymbolRecord, ReferenceRecord


def test_file_lifecycle(store):
    # 1. Sync new file
    fid, changed = store.sync_file("src/main.py", "hash1", 100.0, 50)
    assert changed is True
    assert fid is not None

    rec = store.get_file_by_path("src/main.py")
    assert rec.indexing_status == 0  # Starts as dirty
    assert rec.content_hash == "hash1"

    # 2. Sync unchanged file
    fid2, changed = store.sync_file("src/main.py", "hash1", 101.0, 50)
    assert changed is False
    assert fid2 == fid

    # 3. Sync changed file
    fid3, changed = store.sync_file("src/main.py", "hash2", 102.0, 60)
    assert changed is True

    rec = store.get_file_by_path("src/main.py")
    assert rec.content_hash == "hash2"
    assert rec.indexing_status == 0


def test_analysis_update(store):
    fid, _ = store.sync_file("src/lib.py", "h1", 100, 10)

    symbols = [
        SymbolRecord(
            id="py://src/lib.py#User",
            name="User",
            kind="class",
            lineno=1,
            col_offset=0,
            end_lineno=5,
            end_col_offset=0,
            logical_path="lib.User",
        )
    ]

    references = [
        ReferenceRecord(
            target_fqn="src.other.func",
            target_id=None,  # This is the key change: Scan phase produces unresolved IDs.
            kind="import",
            lineno=6,
            col_offset=0,
            end_lineno=6,
            end_col_offset=15,
        )
    ]

    # Update
    store.update_analysis(fid, symbols, references)

    # Verify file is marked indexed
    rec = store.get_file_by_path("src/lib.py")
    assert rec.indexing_status == 1

    # Verify symbols
    saved_syms = store.get_symbols_by_file(fid)
    assert len(saved_syms) == 1
    assert saved_syms[0].name == "User"

    # Verify references
    saved_refs = store.get_references_by_file(fid)
    assert len(saved_refs) == 1
    assert saved_refs[0].target_fqn == "src.other.func"
    assert saved_refs[0].target_id is None  # Verify that the unresolved state was saved


def test_analysis_replacement(store):
    """Ensure old analysis data is wiped on update"""
    fid, _ = store.sync_file("src/lib.py", "h1", 100, 10)

    # First update
    store.update_analysis(
        fid,
        [
            SymbolRecord(
                id="s1",
                name="s1",
                kind="v",
                lineno=1,
                col_offset=0,
                end_lineno=1,
                end_col_offset=1,
            )
        ],
        [],
    )

    assert len(store.get_symbols_by_file(fid)) == 1

    # Second update (empty)
    store.update_analysis(fid, [], [])

    assert len(store.get_symbols_by_file(fid)) == 0


def test_linker_tie_break_is_deterministic(store):
    """Duplicate canonical FQNs must link to the smallest SURI, not row order."""
    file_b, _ = store.sync_file("b.py", "hb", 1, 1)
    file_a, _ = store.sync_file("a.py", "ha", 1, 1)
    source, _ = store.sync_file("consumer.py", "hc", 1, 1)

    def module_symbol(suri: str, file_id: int) -> SymbolRecord:
        return SymbolRecord(
            id=suri,
            name="pkg",
            kind="module",
            lineno=0,
            col_offset=0,
            end_lineno=0,
            end_col_offset=0,
            canonical_fqn="pkg",
            file_id=file_id,
        )

    # Insert the larger SURI first to prove ordering is by id, not row order.
    store.update_analysis(file_b, [module_symbol("py://b.py", file_b)], [])
    store.update_analysis(file_a, [module_symbol("py://a.py", file_a)], [])
    store.update_analysis(
        source,
        [],
        [
            ReferenceRecord(
                kind="import_path",
                target_fqn="pkg",
                lineno=1,
                col_offset=0,
                end_lineno=1,
                end_col_offset=3,
            )
        ],
    )

    store.resolve_missing_links()

    refs = store.get_references_by_file(source)
    assert refs[0].target_id == "py://a.py"


def test_linker_uses_source_package_context_for_ambiguous_modules(store):
    a_file, _ = store.sync_file("packages/a/src/pkg/__init__.py", "ha", 1, 1)
    b_file, _ = store.sync_file("packages/b/src/pkg/__init__.py", "hb", 1, 1)
    consumer, _ = store.sync_file("packages/a/tests/test_consumer.py", "hc", 1, 1)

    def module_symbol(suri: str, file_id: int) -> SymbolRecord:
        return SymbolRecord(
            id=suri,
            name="pkg",
            kind="module",
            lineno=1,
            col_offset=0,
            end_lineno=1,
            end_col_offset=0,
            canonical_fqn="pkg",
            file_id=file_id,
        )

    store.update_analysis(
        a_file, [module_symbol("py://packages/a/src/pkg/__init__.py", a_file)], []
    )
    store.update_analysis(
        b_file, [module_symbol("py://packages/b/src/pkg/__init__.py", b_file)], []
    )
    store.update_analysis(
        consumer,
        [],
        [
            ReferenceRecord(
                kind="import_path",
                target_fqn="pkg",
                lineno=1,
                col_offset=0,
                end_lineno=1,
                end_col_offset=3,
            )
        ],
    )

    store.resolve_missing_links()

    refs = store.get_references_by_file(consumer)
    assert refs[0].target_id == "py://packages/a/src/pkg/__init__.py"


def test_linker_follows_aliases_and_alias_members(store):
    core_file, _ = store.sync_file("src/pkg/core.py", "hc", 1, 1)
    init_file, _ = store.sync_file("src/pkg/__init__.py", "hi", 1, 1)
    consumer, _ = store.sync_file("src/pkg/consumer.py", "hu", 1, 1)

    def symbol(suri, name, kind, fqn, file_id, **kwargs):
        return SymbolRecord(
            id=suri,
            name=name,
            kind=kind,
            lineno=1,
            col_offset=0,
            end_lineno=1,
            end_col_offset=1,
            canonical_fqn=fqn,
            file_id=file_id,
            **kwargs,
        )

    store.update_analysis(
        core_file,
        [
            symbol(
                "py://src/pkg/core.py#Port",
                "Port",
                "class",
                "pkg.core.Port",
                core_file,
            ),
            symbol(
                "py://src/pkg/core.py#Port.Input",
                "Input",
                "method",
                "pkg.core.Port.Input",
                core_file,
            ),
        ],
        [],
    )
    store.update_analysis(
        init_file,
        [
            symbol(
                "py://src/pkg/__init__.py#Port",
                "Port",
                "alias",
                "pkg.Port",
                init_file,
                alias_target_fqn="pkg.core.Port",
            )
        ],
        [],
    )
    store.update_analysis(
        consumer,
        [],
        [
            ReferenceRecord(
                kind="symbol",
                target_fqn="pkg.Port",
                lineno=1,
                col_offset=0,
                end_lineno=1,
                end_col_offset=4,
            ),
            ReferenceRecord(
                kind="symbol",
                target_fqn="pkg.Port.Input",
                lineno=2,
                col_offset=0,
                end_lineno=2,
                end_col_offset=10,
            ),
        ],
    )

    store.resolve_missing_links()

    refs = {ref.target_fqn: ref for ref in store.get_references_by_file(consumer)}
    assert refs["pkg.Port"].target_id == "py://src/pkg/core.py#Port"
    assert refs["pkg.Port.Input"].target_id == "py://src/pkg/core.py#Port.Input"
