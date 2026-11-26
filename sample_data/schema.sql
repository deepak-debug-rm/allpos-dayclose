-- MySQL schema used by day_close.php (simplified)

CREATE TABLE stores (
  store_code   VARCHAR(10) PRIMARY KEY,
  store_name   VARCHAR(100)
);

CREATE TABLE bills (
  bill_no          VARCHAR(20) PRIMARY KEY,
  store_code       VARCHAR(10),
  bill_datetime    DATETIME,
  status           CHAR(1),        -- C = completed, H = held, V = voided
  bill_type        VARCHAR(10),    -- SALE or REFUND (refund amounts are stored as positive numbers)
  customer_mobile  VARCHAR(15),    -- empty if no loyalty customer
  net_amount       DECIMAL(12,2)   -- bill total, GST-inclusive
);

CREATE TABLE bill_items (
  bill_no   VARCHAR(20),
  sku       VARCHAR(20),
  qty       INT,
  mrp       DECIMAL(12,2),   -- per unit, GST-inclusive
  discount  DECIMAL(12,2),   -- rupee discount for the whole line
  gst_rate  DECIMAL(5,2)     -- percent, e.g. 5.00 or 12.00
);

CREATE TABLE bill_tenders (
  bill_no      VARCHAR(20),
  tender_type  VARCHAR(10),  -- CASH, CARD or UPI
  amount       DECIMAL(12,2)
);

CREATE TABLE loyalty (
  customer_mobile VARCHAR(15) PRIMARY KEY,
  points          INT
);

CREATE TABLE day_close (
  store_code          VARCHAR(10),
  business_date       DATE,
  closed_by           VARCHAR(50),
  closed_at           DATETIME,
  cash_total          DECIMAL(12,2),
  card_total          DECIMAL(12,2),
  upi_total           DECIMAL(12,2),
  machine_card_total  DECIMAL(12,2),
  variance            DECIMAL(12,2)
);

CREATE TABLE fin_interface (
  id             INT AUTO_INCREMENT PRIMARY KEY,
  store_code     VARCHAR(10),
  business_date  DATE,
  gl_type        VARCHAR(10),   -- CASH, CARD, UPI, SALES, GST
  amount         DECIMAL(12,2),
  created_at     DATETIME
);
