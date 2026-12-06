-- File System Tracking
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    content_hash TEXT NOT NULL,
    last_mtime REAL NOT NULL,
    last_size INTEGER NOT NULL,
    -- 0: Dirty (needs re-indexing), 1: Indexed
    indexing_status INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_files_path ON files(path);

-- Symbol Definitions
CREATE TABLE IF NOT EXISTS symbols (
    -- Stitcher Uniform Resource Identifier (SURI) -> py://<rel_path>#<fragment>
    id TEXT PRIMARY KEY,
    file_id INTEGER NOT NULL,
    name TEXT NOT NULL,

    -- The fully qualified name, unique within the project.
    -- e.g., my_pkg.utils.helper
    canonical_fqn TEXT,

    -- Relative logical path within the file, e.g., MyClass.my_method
    logical_path TEXT,
    kind TEXT NOT NULL,

    -- ALIAS-SPECIFIC FIELDS --
    -- The logical FQN this alias points to, extracted directly by the parser.
    -- e.g., "my_pkg.utils.helper" for "from my_pkg.utils import helper"
    alias_target_fqn TEXT,

    -- The resolved SURI of the target symbol (FK to symbols.id).
    -- This is populated by the Linker phase. Can be NULL if unresolved.
    alias_target_id TEXT,

    -- Lexical scope that contains this definition.
    scope_id TEXT,

    -- 1 when the symbol is imported by "*" or is public at module level.
    exported INTEGER NOT NULL DEFAULT 0,

    -- 1 when the definition only exists inside a TYPE_CHECKING branch.
    is_type_only INTEGER NOT NULL DEFAULT 0,

    -- 1 for @property; the symbol kind stays "method".
    is_property INTEGER NOT NULL DEFAULT 0,

    -- JSON list of additional declarations (e.g. @overload sites).
    declarations_json TEXT,

    -- Location in source file
    lineno INTEGER NOT NULL,
    col_offset INTEGER NOT NULL,
    end_lineno INTEGER NOT NULL,
    end_col_offset INTEGER NOT NULL,

    FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE,
    FOREIGN KEY (alias_target_id) REFERENCES symbols(id) ON DELETE SET NULL,
    FOREIGN KEY (scope_id) REFERENCES scopes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_symbols_file_id ON symbols(file_id);
CREATE INDEX IF NOT EXISTS idx_symbols_canonical_fqn ON symbols(canonical_fqn);
CREATE INDEX IF NOT EXISTS idx_symbols_scope_id ON symbols(scope_id);


-- Lexical Scopes
CREATE TABLE IF NOT EXISTS scopes (
    -- scope:<rel_path>:<kind>[:<logical_path>]
    id TEXT PRIMARY KEY,
    file_id INTEGER NOT NULL,
    parent_id TEXT,
    kind TEXT NOT NULL, -- module | class | function
    name TEXT,
    logical_path TEXT,

    lineno INTEGER NOT NULL DEFAULT 0,
    col_offset INTEGER NOT NULL DEFAULT 0,
    end_lineno INTEGER NOT NULL DEFAULT 0,
    end_col_offset INTEGER NOT NULL DEFAULT 0,

    FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE,
    FOREIGN KEY (parent_id) REFERENCES scopes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_scopes_file_id ON scopes(file_id);
CREATE INDEX IF NOT EXISTS idx_scopes_parent_id ON scopes(parent_id);


-- Name bindings per scope (imports, definitions, parameters, assignments)
CREATE TABLE IF NOT EXISTS scope_bindings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope_id TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL, -- import | definition | assignment | parameter
    target_fqn TEXT,
    target_id TEXT,
    module_specifier TEXT,
    imported_name TEXT,
    is_type_only INTEGER NOT NULL DEFAULT 0,
    lineno INTEGER NOT NULL DEFAULT 0,
    col_offset INTEGER NOT NULL DEFAULT 0,

    FOREIGN KEY (scope_id) REFERENCES scopes(id) ON DELETE CASCADE,
    FOREIGN KEY (target_id) REFERENCES symbols(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_scope_bindings_scope_id
    ON scope_bindings(scope_id);
CREATE INDEX IF NOT EXISTS idx_scope_bindings_name
    ON scope_bindings(name);


-- Symbol References
CREATE TABLE IF NOT EXISTS 'references' (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file_id INTEGER NOT NULL,

    -- The logical FQN of the target, extracted by the parser.
    -- e.g., "os.path.join"
    -- This can be NULL for references that are purely by ID.
    target_fqn TEXT,

    -- The resolved SURI of the target symbol (FK to symbols.id).
    -- This is populated by the Linker phase. Can be NULL if unresolved.
    target_id TEXT,

    kind TEXT NOT NULL, -- e.g., 'import', 'call', 'annotation'
    edge_kind TEXT,     -- map edge: references | imports | calls | inherits | type_ref
    scope_id TEXT,

    -- Import metadata, populated for import and imported-name references.
    module_specifier TEXT,
    -- Original specifier as written, including leading dots for relative imports.
    module_specifier_raw TEXT,
    -- Number of leading dots in a relative import; 0 for absolute imports.
    relative_level INTEGER NOT NULL DEFAULT 0,
    imported_name TEXT,
    local_name TEXT,
    is_type_only INTEGER NOT NULL DEFAULT 0,
    is_relative INTEGER NOT NULL DEFAULT 0,

    -- internal | external | unresolved | asset | internal-not-loaded
    resolution TEXT,

    -- Location of the reference in the source file
    lineno INTEGER NOT NULL,
    col_offset INTEGER NOT NULL,
    end_lineno INTEGER NOT NULL,
    end_col_offset INTEGER NOT NULL,

    FOREIGN KEY (source_file_id) REFERENCES files(id) ON DELETE CASCADE,
    FOREIGN KEY (target_id) REFERENCES symbols(id) ON DELETE SET NULL,
    FOREIGN KEY (scope_id) REFERENCES scopes(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_references_source_file_id ON 'references'(source_file_id);
CREATE INDEX IF NOT EXISTS idx_references_target_id ON 'references'(target_id);
CREATE INDEX IF NOT EXISTS idx_references_scope_id ON 'references'(scope_id);
