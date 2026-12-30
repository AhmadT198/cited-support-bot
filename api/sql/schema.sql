-- Everything lives in its own schema, so the database can be shared with other projects.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS cited;

-- The shop itself, or one visitor's private copy of it.
CREATE TABLE IF NOT EXISTS cited.workspaces (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind       text NOT NULL CHECK (kind IN ('shop', 'sandbox')),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz,
    CHECK ((kind = 'sandbox') = (expires_at IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_shop ON cited.workspaces (kind) WHERE kind = 'shop';

CREATE TABLE IF NOT EXISTS cited.documents (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id   uuid NOT NULL REFERENCES cited.workspaces ON DELETE CASCADE,
    title          text NOT NULL,
    active_version integer NOT NULL,   -- the only version that is searched
    UNIQUE (workspace_id, title)
);

-- Old versions stay readable, because older answers still point at them.
CREATE TABLE IF NOT EXISTS cited.versions (
    document_id uuid NOT NULL REFERENCES cited.documents ON DELETE CASCADE,
    version     integer NOT NULL,
    source      text NOT NULL,         -- file name or web address
    pages       integer,               -- NULL for formats without pages
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (document_id, version)
);

CREATE TABLE IF NOT EXISTS cited.passages (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id uuid NOT NULL,
    version     integer NOT NULL,
    idx         integer NOT NULL,
    heading     text NOT NULL,
    page        integer,
    last_page   integer,
    content     text NOT NULL,         -- title + heading + text: what is searched and sent
    text        text NOT NULL,         -- the document's own words: what is highlighted
    embedding   vector(768) NOT NULL,
    UNIQUE (document_id, version, idx),
    FOREIGN KEY (document_id, version) REFERENCES cited.versions ON DELETE CASCADE
);
-- No vector index on purpose: a workspace has at most a few hundred passages, so comparing all
-- of them is fast and exact. An approximate index filters afterwards and can miss some.

CREATE TABLE IF NOT EXISTS cited.orders (
    order_no text PRIMARY KEY,
    email    text NOT NULL,
    status   text NOT NULL,
    expected text NOT NULL,
    items    text NOT NULL
);

CREATE TABLE IF NOT EXISTS cited.conversations (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id uuid NOT NULL REFERENCES cited.workspaces ON DELETE CASCADE,
    channel      text NOT NULL CHECK (channel IN ('web', 'telegram')),
    waiting_for  text CHECK (waiting_for IN ('order_no', 'email')),
    order_no     text,
    failed_lookups integer NOT NULL DEFAULT 0,
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS cited.messages (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES cited.conversations ON DELETE CASCADE,
    role            text NOT NULL CHECK (role IN ('customer', 'bot')),
    text            text NOT NULL,     -- email addresses are masked before saving
    kind            text,
    reason          text,              -- why the bot couldn't answer
    draft           text,              -- a rejected model answer, for debugging only
    model           text,
    confidence      real,
    citations       jsonb NOT NULL DEFAULT '[]',
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_conversation ON cited.messages (conversation_id, id);

CREATE TABLE IF NOT EXISTS cited.handoffs (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id uuid NOT NULL UNIQUE REFERENCES cited.conversations ON DELETE CASCADE,
    contact         text,
    delivered_at    timestamptz,       -- NULL until the support group has it
    created_at      timestamptz NOT NULL DEFAULT now()
);

-- Telegram. A chat has one conversation at a time; /start begins a new one.
ALTER TABLE cited.conversations ADD COLUMN IF NOT EXISTS chat_id bigint;
CREATE INDEX IF NOT EXISTS conversations_chat ON cited.conversations (chat_id, created_at)
    WHERE chat_id IS NOT NULL;

-- Telegram repeats an update until it gets a 200, so each one is written down first.
CREATE TABLE IF NOT EXISTS cited.telegram_updates (
    update_id  bigint PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    claimed_at timestamptz NOT NULL DEFAULT now(),
    attempts   integer NOT NULL DEFAULT 1,
    outbox     jsonb,                  -- finished replies, kept so a retry doesn't ask the AI again
    sent       integer NOT NULL DEFAULT 0,
    done_at    timestamptz
);

-- How often each visitor (a scrambled address, never the real one) or AI model was used.
CREATE TABLE IF NOT EXISTS cited.usage (
    key       text NOT NULL,
    starts_at timestamptz NOT NULL,    -- of the hour or day
    used      integer NOT NULL,
    PRIMARY KEY (key, starts_at)
);

-- Documents that come from a Google Drive folder. drive_stamp changes when the file does.
ALTER TABLE cited.documents ADD COLUMN IF NOT EXISTS drive_id text;
ALTER TABLE cited.documents ADD COLUMN IF NOT EXISTS drive_stamp text;
ALTER TABLE cited.documents ADD COLUMN IF NOT EXISTS drive_checked_at timestamptz;
CREATE UNIQUE INDEX IF NOT EXISTS one_drive_file ON cited.documents (workspace_id, drive_id);

-- One row: the state of the Drive sync. busy_until keeps two from running at once.
CREATE TABLE IF NOT EXISTS cited.drive_sync (
    one         boolean PRIMARY KEY DEFAULT true CHECK (one),
    busy_until  timestamptz NOT NULL,
    ended_at    timestamptz,
    result      jsonb,
    answers_due boolean NOT NULL DEFAULT false
);

-- Answers to the suggested questions, made after a document in Drive changed. See saved.py.
CREATE TABLE IF NOT EXISTS cited.saved_answers (
    fingerprint text PRIMARY KEY,
    question    text NOT NULL,
    model       text NOT NULL,
    text        text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
