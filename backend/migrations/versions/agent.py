from alembic import op
revision = "003"
down_revision = "002"

def upgrade():
    op.execute("""CREATE TABLE agent_plan (
        id integer PRIMARY KEY CHECK (id=1), data jsonb NOT NULL);
        INSERT INTO agent_plan VALUES (1,'{}');
        CREATE TABLE agent_run (
          day date PRIMARY KEY, data jsonb NOT NULL);
        CREATE TABLE demo_capture (
          attempt text PRIMARY KEY, amount integer NOT NULL);""")

def downgrade():
    op.execute("DROP TABLE demo_capture, agent_run, agent_plan")
