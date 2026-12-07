-- Add your schema here
CREATE TABLE IF NOT EXISTS accounts(
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name STRING NOT NULL,
  balance DECIMAL(10, 2) NOT NULL CHECK (balance >= 0.00),
  created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS transfers(
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  idempotency_key UUID NOT NULL UNIQUE,
  from_account_id UUID NOT NULL REFERENCES accounts(id),
  to_account_id UUID NOT NULL REFERENCES accounts(id),
  amount DECIMAL(10, 2) NOT NULL CHECK (amount > 0.00),
  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    check (from_account_id != to_account_id)
);

CREATE INDEX IF NOT EXISTS idx_transfers_from_account_id ON transfers(from_account_id);
CREATE INDEX IF NOT EXISTS idx_transfers_to_account_id ON transfers(to_account_id);