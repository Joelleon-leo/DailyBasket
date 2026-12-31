from alembic import op
revision = '001'
down_revision = None

def upgrade():
    op.execute("""
    CREATE TABLE product (
      id text PRIMARY KEY, brand text NOT NULL, name text NOT NULL,
      category text NOT NULL, icon text NOT NULL
    );
    CREATE TABLE variant (
      sku text PRIMARY KEY, product text REFERENCES product NOT NULL,
      amount integer NOT NULL CHECK(amount>0), unit text NOT NULL
    );
    CREATE TABLE offer (
      sku text REFERENCES variant, area text, price integer NOT NULL CHECK(price>0),
      stock integer NOT NULL CHECK(stock>=0), PRIMARY KEY(sku,area)
    )
    """)

def downgrade():
    op.execute('DROP TABLE offer, variant, product')
