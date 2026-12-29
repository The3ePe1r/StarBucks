CREATE TABLE starbucks.product_images (
  name varchar(200) PRIMARY KEY,
  content bytea NOT NULL CHECK(octet_length(content) <= 2097152)
);
ALTER TABLE starbucks.product_images ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON starbucks.product_images FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON starbucks.product_images TO starbucks_app;
CREATE POLICY app_access ON starbucks.product_images FOR ALL TO starbucks_app USING (true) WITH CHECK (true);
