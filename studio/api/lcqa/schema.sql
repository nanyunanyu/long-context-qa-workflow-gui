CREATE TABLE IF NOT EXISTS kv (key text PRIMARY KEY,val jsonb NOT NULL);
CREATE TABLE IF NOT EXISTS batches (
 id text PRIMARY KEY, title text NOT NULL, cfg jsonb NOT NULL,
 status text DEFAULT 'running', reason text DEFAULT '', priority int DEFAULT 2,
 created timestamptz DEFAULT now(), started timestamptz DEFAULT now(), elapsed float DEFAULT 0,
 served float DEFAULT 0, empty_rounds int DEFAULT 0, next_round int DEFAULT 0,
 no_refill boolean DEFAULT false, wake timestamptz
);
CREATE TABLE IF NOT EXISTS materials (
 id text PRIMARY KEY, name text NOT NULL, url text NOT NULL DEFAULT '',
 raw text NOT NULL, body text NOT NULL, tokens int NOT NULL, meta jsonb DEFAULT '{}',
 created timestamptz DEFAULT now()
);
CREATE TABLE IF NOT EXISTS items (
 id text PRIMARY KEY, batch text REFERENCES batches, seq int NOT NULL,
 stage text NOT NULL DEFAULT 'collect', docs text[] DEFAULT '{}', payload jsonb DEFAULT '{}',
 reason text DEFAULT '', lease timestamptz, owner text, created timestamptz DEFAULT now(),
 updated timestamptz DEFAULT now(), unique(batch,seq)
);
CREATE INDEX IF NOT EXISTS item_stage ON items(batch,stage);
CREATE TABLE IF NOT EXISTS calls (
 id bigserial PRIMARY KEY, batch text, item text, key text, role text, provider text, model text,
 status text DEFAULT 'running', created timestamptz DEFAULT now(), ended timestamptz,
 input int DEFAULT 0, output int DEFAULT 0, cost float, reserved float DEFAULT 0, result jsonb,
 error text DEFAULT ''
);
ALTER TABLE calls ADD COLUMN IF NOT EXISTS attempt int DEFAULT 1;
ALTER TABLE calls ADD COLUMN IF NOT EXISTS backup boolean DEFAULT false;
ALTER TABLE batches ADD COLUMN IF NOT EXISTS exam_config jsonb;
ALTER TABLE batches ADD COLUMN IF NOT EXISTS failures int DEFAULT 0;
CREATE INDEX IF NOT EXISTS call_history ON calls(batch,item,key);
CREATE INDEX IF NOT EXISTS call_state ON calls(provider,created) WHERE status='running';
CREATE TABLE IF NOT EXISTS events (
 id bigserial PRIMARY KEY,batch text,note text,created timestamptz DEFAULT now()
);
CREATE INDEX IF NOT EXISTS batch_events ON events(batch,id DESC);
CREATE TABLE IF NOT EXISTS circuits (
 provider text PRIMARY KEY, until_at timestamptz, failures int DEFAULT 0, recovery timestamptz
);
CREATE TABLE IF NOT EXISTS inventory (
 batch text, doc text, primary key(batch,doc)
);
