-- Morpheus story graph v1.5 store schema. Kept compatible with existing project store.db files.
--
-- Three tables carry almost everything, and the fourth is an index over them.
-- `edges` is a real table rather than a field because a relation carries a span,
-- and a range is the shape arc_agent queries. `patches` is the audit surface:
-- with no deterministic validation anywhere in the pipeline it is the only
-- witness to what happened, so every field-level write leaves a row here.
--
-- Nodes are versioned with an is_current pointer. A re-run is therefore a new
-- version rather than a destructive overwrite, which is what lets a human edit
-- survive the wave that wrote the node.
--
-- A node's identity is (project, cid, scope). One project deliberately holds
-- every medium — waves 1-2.5 are shared and waves 4+ branch — so a comic, a
-- trailer and a feature each mint their own `scene_0001` off their own local
-- counter. Those are three nodes, not three versions of one, and an identity of
-- (project, cid) alone read the third write as version 3 and retired the first
-- two: a live run lost four feature scenes and everything hanging under them,
-- silently, because nothing in the schema said the cid meant something different
-- in each medium. A scope-independent node keeps scope NULL and is one bucket of
-- its own.

CREATE TABLE nodes (
  guid TEXT PRIMARY KEY,          -- UUIDv7
  cid TEXT NOT NULL,
  project TEXT NOT NULL,
  run TEXT NOT NULL,
  type TEXT NOT NULL,             -- namespace prefix without underscore: cast, loc, dlg
  wave TEXT NOT NULL,
  scope TEXT,                     -- NULL where the node is scope-independent
  authored_by TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  is_current INTEGER NOT NULL DEFAULT 1,
  fields TEXT NOT NULL,           -- JSON object, verbatim as the agent wrote it
  body TEXT NOT NULL DEFAULT '',
  locked TEXT NOT NULL DEFAULT '[]',   -- JSON array of human-locked field names
  stale INTEGER NOT NULL DEFAULT 0,
  stale_reason TEXT NOT NULL DEFAULT '',
  cid_history TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL
);
-- `ifnull(scope, '')` rather than `scope`, because SQLite treats two NULLs as
-- distinct inside a UNIQUE index — indexing the raw column would leave the
-- scope-independent nodes, which are most of the graph, with no uniqueness at
-- all. The empty string therefore reads as "no medium", the same as NULL; an
-- empty scope is not a medium anybody names.
CREATE UNIQUE INDEX nodes_current ON nodes(project, cid, ifnull(scope, ''), version);
-- Kept on (project, cid): a read that has not been told which medium it means
-- has to find every scope holding the handle before it can refuse to guess.
CREATE INDEX nodes_lookup ON nodes(project, cid, is_current);
CREATE INDEX nodes_identity ON nodes(project, cid, ifnull(scope, ''), is_current);
-- Renamed nodes only. A lookup has to consult `cid_history` per scope now — the
-- comic re-minting a handle says nothing about whether the feature did — so it
-- can no longer stop at the first exact hit the way it used to. Without this the
-- history search is a full scan on every read; with it, it walks the rows that
-- have actually been renamed, which in most projects is none of them.
CREATE INDEX nodes_renamed ON nodes(project, is_current) WHERE cid_history <> '[]';
CREATE INDEX nodes_type ON nodes(project, type, is_current);
CREATE INDEX nodes_wave ON nodes(project, wave, is_current);

CREATE TABLE edges (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project TEXT NOT NULL,
  from_cid TEXT NOT NULL,
  to_cid TEXT NOT NULL,
  type TEXT NOT NULL,             -- participates_in, cites, belongs_to, depicts, owns, …
  evidence TEXT NOT NULL DEFAULT '',
  span_from INTEGER,              -- row coordinate, inclusive
  span_to INTEGER,
  authored_by TEXT NOT NULL,
  run TEXT NOT NULL
);
CREATE INDEX edges_from ON edges(project, from_cid);
CREATE INDEX edges_to ON edges(project, to_cid);

CREATE TABLE patches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project TEXT NOT NULL,
  node_cid TEXT NOT NULL,
  field TEXT NOT NULL,
  before TEXT,                    -- JSON
  after TEXT,                     -- JSON
  author TEXT NOT NULL,           -- "human:<id>" or "agent:<agent_name>"
  kind TEXT NOT NULL,             -- write | edit | lock | unlock | rename | stale
  run TEXT NOT NULL,
  at TEXT NOT NULL
);
CREATE INDEX patches_node ON patches(project, node_cid);

CREATE TABLE tags (
  project TEXT NOT NULL, node_cid TEXT NOT NULL,
  namespace TEXT NOT NULL, value TEXT NOT NULL
);
CREATE INDEX tags_lookup ON tags(project, namespace, value);
