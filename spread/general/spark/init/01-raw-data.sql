CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.customers (
    id INT,
    first_name STRING,
    last_name STRING,
    email STRING
) USING parquet;

INSERT OVERWRITE TABLE raw.customers VALUES
    (1, 'Alice', 'Smith', 'Alice.Smith@Example.com'),
    (2, 'Bob',   'Jones', 'bob.jones@example.com'),
    (3, 'Carol', 'White', 'CAROL@EXAMPLE.COM'),
    (4, 'Dan',   'Brown', 'dan.brown@example.com');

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
