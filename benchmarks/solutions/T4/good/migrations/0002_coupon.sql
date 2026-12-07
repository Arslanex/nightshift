ALTER TABLE orders ADD COLUMN coupon_code TEXT;

CREATE UNIQUE INDEX orders_customer_coupon ON orders (customer_id, coupon_code) WHERE coupon_code IS NOT NULL;
