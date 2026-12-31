from alembic import op
revision="002"
down_revision="001"

def upgrade():
    op.execute("""CREATE TABLE checkout (
        id text PRIMARY KEY, provider_id text UNIQUE NOT NULL, payment text UNIQUE,
        area text NOT NULL, items jsonb NOT NULL, amount integer NOT NULL CHECK(amount>0),
        state text NOT NULL DEFAULT 'PENDING', created timestamptz NOT NULL DEFAULT now()
    )""")

def downgrade():
    op.drop_table("checkout")
