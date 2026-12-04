CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.customers (
    id INT,
    first_name STRING,
    last_name STRING,
    email STRING,
    created_at TIMESTAMP
) USING parquet;

INSERT OVERWRITE TABLE raw.customers VALUES
    (1, 'Alice', 'Smith', 'Alice.Smith@Example.com', TIMESTAMP '2023-12-01 10:00:00'),
    (2, 'Bob',   'Jones', 'bob.jones@example.com',   TIMESTAMP '2023-12-15 12:30:00'),
    (3, 'Carol', 'White', 'CAROL@EXAMPLE.COM',       TIMESTAMP '2024-01-02 09:15:00'),
    (4, 'Dan',   'Brown', 'dan.brown@example.com',   TIMESTAMP '2024-02-20 16:45:00');

CREATE TABLE IF NOT EXISTS raw.orders (
    id INT,
    customer_id INT,
    order_date STRING,
    status STRING,
    amount_cents INT
) USING parquet;

INSERT OVERWRITE TABLE raw.orders VALUES
    (1, 1, '2024-01-05', 'completed',  1500),
    (2, 1, '2024-02-10', 'completed',  2550),
    (3, 1, '2024-03-01', 'returned',    999),
    (4, 2, '2024-01-20', 'completed', 10000),
    (5, 2, '2024-02-14', 'pending',    4200),
    (6, 3, '2024-03-03', 'cancelled',   700);
