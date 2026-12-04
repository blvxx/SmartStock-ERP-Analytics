-- Reference DDL for PostgreSQL. The demo ETL can create tables via pandas/SQLAlchemy.
CREATE TABLE IF NOT EXISTS dim_product (
  product_id VARCHAR(50) PRIMARY KEY,
  product_name VARCHAR(255) NOT NULL,
  category VARCHAR(100),
  unit VARCHAR(20),
  unit_cost NUMERIC(15,2),
  lead_time_days INTEGER
);
CREATE TABLE IF NOT EXISTS dim_warehouse (
  warehouse_id VARCHAR(50) PRIMARY KEY,
  warehouse_name VARCHAR(100) NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_sales (
  source_document_id VARCHAR(100) NOT NULL,
  source_line_number INTEGER NOT NULL,
  sale_date DATE NOT NULL,
  product_id VARCHAR(50) NOT NULL REFERENCES dim_product(product_id),
  warehouse_id VARCHAR(50) NOT NULL REFERENCES dim_warehouse(warehouse_id),
  quantity NUMERIC(15,3) NOT NULL,
  revenue NUMERIC(15,2) NOT NULL,
  cost NUMERIC(15,2) NOT NULL,
  operation_type VARCHAR(10) NOT NULL,
  PRIMARY KEY (source_document_id, source_line_number),
  CHECK (operation_type IN ('SALE','RETURN'))
);
CREATE INDEX IF NOT EXISTS ix_fact_sales_date ON fact_sales(sale_date);
CREATE INDEX IF NOT EXISTS ix_fact_sales_product_date ON fact_sales(product_id, sale_date);
